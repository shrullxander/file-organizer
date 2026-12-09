#!/usr/bin/env python3
"""file-organizer: sort a folder's files into subfolders by type.

SAFETY FIRST
------------
* Dry-run is the DEFAULT: without --apply, this script only prints the
  moves it *would* make and moves nothing.
* Real moves happen only with an explicit --apply flag.
* Never overwrites: if the destination filename already exists, the file
  is renamed with a numeric suffix (e.g. photo-1.jpg, photo-2.jpg), and
  the run ends with a "Renamed to avoid overwriting" report listing every
  file that was renamed (dry-run shows it too).
* Never moves dotfiles (names starting with ".") or the script itself.
* Never moves files inside a hidden directory (.git, .venv, .hidden/):
  in --recursive mode the walk descends into them, and a file like
  .git/config is not itself a dotfile, so it needs its own guard —
  moving files out of .git would corrupt a repository.
* Never moves symlinks: a symlink is left exactly where it is, because
  moving it into a subfolder can break a relative target (the linked
  file itself is organized normally). Skipped symlinks are reported.
* Never moves a file that is already inside one of the category folders.
* Files are only moved, never deleted. Directories are never moved.
  (With --flatten, directories left empty by the move are removed.)

Python 3.10+, standard library only.

Usage:
    python organize.py <folder>            # dry-run (default)
    python organize.py <folder> --apply    # actually move files
    python organize.py <folder> --apply --recursive
    python organize.py <folder> --apply --by-date
    python organize.py <folder> --apply --by-extension  # category/ext/ subfolders
    python organize.py <folder> --apply --by-date --by-extension
    python organize.py <folder> --apply --by-size       # tiny/small/medium/large
    python organize.py <folder> --apply --by-size --by-extension
    python organize.py <folder> --undo     # reverse the last --apply run
    python organize.py <folder> --undo --log /path/to/log.json
    python organize.py <folder> --apply --only-images   # only image files
    python organize.py <folder> --apply --only-docs     # only documents
    python organize.py <folder> --apply --only-images --only-docs  # images OR docs
    python organize.py <folder> --apply --exclude "*.tmp" --exclude "backup*"
    python organize.py <folder> --apply --flatten       # pull files out of subfolders to the root

--flatten moves every file sitting in a subfolder (at any depth) up to
the folder's top level, renaming on collision exactly like the category
sort (photo.jpg -> photo-1.jpg), and removes the directories left empty
afterwards — deepest first, and only directories that actually lost
files: a pre-existing empty directory unrelated to the move is left
alone, and a directory that still holds an excluded file, a dotfile, a
symlink, or a file whose move failed is kept. It composes with dry-run
(the plan lists the moves and the directories that would be removed),
--recursive (accepted; flattening is inherently recursive, so the flag
changes nothing), --exclude, and the --only-* filters, and every
--apply run writes the same undo log, so --undo puts each file back in
the subfolder it came from. It cannot be combined with --by-date.

--exclude PATTERN (repeatable) leaves matching files exactly where they
are: a pattern is matched case-insensitively against the file's name
(*.tmp, backup*) and against its path relative to the folder, so
sub/*.jpg excludes only the jpgs under sub/. It composes with --only-*,
--by-date, --recursive and dry-run; with --undo it is ignored, like the
--only-* filters, because undo reverses whatever the log records.

--only-images / --only-docs filter which files are organized at all: only
files whose extension is in the images/docs category set are collected,
everything else is left exactly where it is. The filter composes with
--by-date (filtered files are sorted into YYYY/MM by mtime), --recursive
(filtering applies at every level) and --dry-run (the plan lists only
matching files). Passing both flags allows the union: images OR docs.
With --undo the filter is ignored — undo reverses whatever the logged
--apply run actually moved, and a filtered run's log only holds the
filtered moves anyway.

--by-date sorts by file modification date instead of by type: each file
goes to <folder>/YYYY/MM/ (year/month of its mtime, local time).
Category mode is the default. Both modes record the same undo log, so
--undo reverses a --by-date run exactly like a category run.

--by-size sorts by file size instead of by type: each file goes to a
size bucket — <folder>/tiny/ (under 100 KiB), <folder>/small/ (under
1 MiB), <folder>/medium/ (under 10 MiB) or <folder>/large/ (10 MiB
and up). It composes with --by-extension (bucket/ext/ subfolders),
--recursive, --exclude, the --only-* filters and dry-run, and every
--apply run writes the same undo log, so --undo reverses a --by-size
run exactly like a category run. It cannot be combined with --by-date
(both choose the sort mode) or --flatten (flattening pulls files to
the top level, which leaves no folder to bucket by). Re-runs are
still no-ops for files already sorted: a file in tiny/ is already in
its destination, just as a file in images/ was.

--by-extension adds one more level inside the destination folder: each
file goes to <category>/<ext>/ (or <YYYY>/<MM>/<ext>/ with --by-date),
where <ext> is the file's extension without the dot, lowercase
("jpg", "pdf"); files with no extension go to "no-extension". It
composes with --by-date, --recursive, --exclude, the --only-* filters
and dry-run, and every --apply run writes the same undo log. It cannot
be combined with --flatten (flattening pulls files to the top level,
which leaves no folder to subdivide by extension). Re-runs are still
no-ops for files already sorted: a file in images/jpg/ is already in
its destination, just as a file in images/ was.

Every --apply run records its moves in <folder>/.organize-undo.json
(or the path given with --log). --undo reads that log and moves each
file back to where it came from.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

__version__ = "1.8.0"

# Extension -> category. Extensions are matched case-insensitively.
CATEGORIES: dict[str, set[str]] = {
    "images": {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg",
        ".tif", ".tiff", ".heic", ".ico", ".raw",
    },
    "docs": {
        ".pdf", ".doc", ".docx", ".txt", ".md", ".rtf", ".odt",
        ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".odp", ".ods",
        ".epub", ".pages", ".numbers", ".key",
    },
    "audio": {
        ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma",
        ".aiff", ".opus",
    },
    "video": {
        ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm",
        ".m4v", ".mpg", ".mpeg", ".3gp",
    },
    "archives": {
        ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
        ".tgz", ".tbz2",
    },
    "code": {
        ".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".yaml",
        ".yml", ".sh", ".c", ".cpp", ".h", ".java", ".go", ".rs",
        ".rb", ".php", ".sql", ".ipynb", ".toml", ".ini", ".cfg",
    },
}
FALLBACK_CATEGORY = "other"

# Name of the undo log written into the organized folder after each
# successful --apply run. It is a dotfile, so the organizer itself
# never tries to move it.
DEFAULT_LOG_NAME = ".organize-undo.json"


def category_for(path: Path) -> str:
    """Return the category folder name for a file, based on its extension."""
    ext = path.suffix.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return FALLBACK_CATEGORY


def extension_folder(path: Path) -> str:
    """Subfolder name for --by-extension: the file's extension without
    the dot, lowercase ("jpg", "pdf"). Files with no extension go to
    "no-extension" so they still get their own subfolder instead of
    landing loose in the category folder."""
    ext = path.suffix.lower().lstrip(".")
    return ext if ext else "no-extension"


def date_parts(path: Path) -> tuple[str, str]:
    """Return the (year, month) folder names for a file, from its mtime.

    Uses the file's last-modification time in local time, e.g.
    ("2024", "03") for a file modified in March 2024.
    """
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    return f"{mtime.year:04d}", f"{mtime.month:02d}"


def is_date_folder_name(year: str, month: str) -> bool:
    """True if (year, month) look like a YYYY/MM date folder pair."""
    return (
        len(year) == 4
        and year.isdigit()
        and len(month) == 2
        and month.isdigit()
        and 1 <= int(month) <= 12
    )


# Size buckets for --by-size: (upper bound in bytes, folder name).
# A file goes to the first bucket whose bound it is under; anything
# 10 MiB and up lands in "large".
SIZE_BUCKETS: tuple[tuple[int, str], ...] = (
    (100 * 1024, "tiny"),        # under 100 KiB
    (1024 * 1024, "small"),      # under 1 MiB
    (10 * 1024 * 1024, "medium"),  # under 10 MiB
)
SIZE_BUCKET_LARGE = "large"
SIZE_BUCKET_NAMES = frozenset(
    [name for _bound, name in SIZE_BUCKETS] + [SIZE_BUCKET_LARGE])


def size_bucket(path: Path) -> str:
    """Return the --by-size bucket folder name for a file, from its size."""
    size = path.stat().st_size
    for bound, name in SIZE_BUCKETS:
        if size < bound:
            return name
    return SIZE_BUCKET_LARGE


def unique_destination(dest: Path, taken: set[Path] | frozenset[Path] = frozenset()) -> Path:
    """Return a destination path that does not overwrite an existing file.

    If ``dest`` already exists (on disk, or already claimed by an earlier
    move in this run via ``taken``), append a numeric suffix before the
    extension: photo.jpg -> photo-1.jpg -> photo-2.jpg ...
    """
    if not dest.exists() and dest not in taken:
        return dest
    stem = dest.stem
    suffix = dest.suffix
    counter = 1
    while True:
        candidate = dest.with_name(f"{stem}-{counter}{suffix}")
        if not candidate.exists() and candidate not in taken:
            return candidate
        counter += 1


def allowed_extensions(only_images: bool, only_docs: bool) -> frozenset[str] | None:
    """Return the extension set a --only-* filter allows, or None for no filter.

    The sets are exactly CATEGORIES["images"] / CATEGORIES["docs"], so a
    filter admits precisely the files the category sort would put in that
    folder. Both flags together allow the union (images OR docs).
    """
    allowed: set[str] = set()
    if only_images:
        allowed |= CATEGORIES["images"]
    if only_docs:
        allowed |= CATEGORIES["docs"]
    return frozenset(allowed) if allowed else None


def matches_exclude(path: Path, folder: Path, patterns: list[str]) -> bool:
    """True if ``path`` matches any --exclude glob pattern.

    A pattern is matched case-insensitively (like the extension matching
    elsewhere in this tool) against the file's name (``*.tmp``,
    ``backup*``) and against its path relative to the folder, in posix
    form (``sub/*.jpg`` excludes only the jpgs under ``sub/``).
    """
    name = path.name.lower()
    rel = path.relative_to(folder).as_posix().lower()
    return any(
        fnmatch.fnmatchcase(name, pattern.lower())
        or fnmatch.fnmatchcase(rel, pattern.lower())
        for pattern in patterns
    )


def collect_files(
    folder: Path,
    recursive: bool,
    by_date: bool = False,
    only_extensions: frozenset[str] | None = None,
    exclude_patterns: list[str] | None = None,
    flatten: bool = False,
    by_size: bool = False,
) -> list[Path]:
    """Collect the files to organize (top level, or all levels if recursive).

    Skips dotfiles, the script itself, files inside a hidden directory
    (.git, .venv, .hidden/ — in recursive mode the walk descends into
    them, and a file like .git/config is not itself a dotfile, so the
    dotfile check alone does not catch it; moving files out of .git
    would corrupt a repository), symlinks (moving one into a subfolder
    can break a relative target — the linked file itself is still
    organized normally), files whose extension is not in
    ``only_extensions`` (when a --only-* filter is active), files
    matching an --exclude glob pattern, and files already inside a
    destination folder (so re-runs are no-ops for already-sorted files):
    in category mode that is a category folder, in --by-date mode a
    YYYY/MM date folder. Skipped symlinks are reported once, on stderr.

    With --flatten the collection is different: every file sitting in a
    subfolder at any depth is collected (flattening is inherently
    recursive, so the ``recursive`` flag changes nothing), files already
    at the top level are skipped (they have nowhere to go), and the
    destination-folder skip does not apply — pulling files back out of
    a category folder is exactly what flattening is for. The dotfile,
    hidden-directory, symlink, filter and exclude skips still apply.
    """
    script_path = Path(__file__).resolve()
    category_names = set(CATEGORIES) | {FALLBACK_CATEGORY}
    files: list[Path] = []
    skipped_symlinks = 0

    if recursive or flatten:
        iterator = folder.rglob("*")
    else:
        iterator = folder.iterdir()

    for entry in iterator:
        if entry.is_symlink():
            # A symlink is never moved, even when it points at a regular
            # file: moving it into a category folder breaks a relative
            # target (e.g. link.jpg -> target.txt, where target.txt is
            # itself moved to docs/). The target file is organized as
            # usual when it is collected in its own right.
            skipped_symlinks += 1
            continue
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            continue
        if entry.resolve() == script_path:
            continue
        rel_parts = entry.relative_to(folder).parts
        # Never touch files inside a hidden directory. In recursive mode
        # rglob descends into .git, .venv and the like, and a file such
        # as .git/config does not start with "." itself, so the dotfile
        # check above does not catch it. Before this guard a recursive
        # run moved those files into a category folder, corrupting the
        # hidden directory's contents.
        if any(part.startswith(".") for part in rel_parts[:-1]):
            continue
        if flatten and len(rel_parts) == 1:
            # Already at the top level — nothing to flatten.
            continue
        if only_extensions is not None and entry.suffix.lower() not in only_extensions:
            continue
        if exclude_patterns and matches_exclude(entry, folder, exclude_patterns):
            continue
        # Skip files already sitting in a destination folder so re-runs
        # are idempotent. A destination folder is a DIRECT child of the
        # target folder, but the file itself may sit deeper inside it
        # (e.g. images/sub/photo.jpg, or 2024/03/sub/photo.jpg), so check
        # the leading components of the path relative to the target
        # folder — not just the file's immediate parent. (Checking only
        # the immediate parent was a bug: a recursive re-run flattened
        # files nested inside a destination folder back to its top
        # level, renaming on collision, instead of leaving them alone.)
        # The check never looks at the target folder's own name, so
        # organizing a folder literally called e.g. "docs" or "images"
        # still works. A nested folder named "docs" deeper down
        # (sub/docs/x.jpg) is just a normal subfolder, and its files
        # are organized as usual.
        # In --flatten mode this check is skipped: the destination is
        # the top level, so no file can already be "in" it.
        if not flatten:
            if by_size:
                # In --by-size mode the destination is one level deep
                # (tiny/small/medium/large), so a file already there
                # has a bucket folder as its first component.
                if len(rel_parts) >= 2 and rel_parts[0] in SIZE_BUCKET_NAMES:
                    continue
            elif not by_date:
                if len(rel_parts) >= 2 and rel_parts[0] in category_names:
                    continue
            else:
                # In --by-date mode the destination is two levels deep
                # (YYYY/MM), so a file already there has a year folder as
                # its first component and a month folder as its second.
                if (
                    len(rel_parts) >= 3
                    and is_date_folder_name(rel_parts[0], rel_parts[1])
                ):
                    continue
        files.append(entry)

    if skipped_symlinks:
        print(
            f"  note: skipped {skipped_symlinks} symlink(s) — symlinks are "
            f"never moved (moving one can break a relative target)",
            file=sys.stderr,
        )

    return sorted(files)


def renamed_moves(moves: list[tuple[Path, Path]]) -> list[tuple[Path, Path]]:
    """The moves in ``moves`` whose destination name differs from the source.

    That happens exactly when the no-overwrite rule renamed a file
    (photo.jpg -> photo-1.jpg) because a file with the same name already
    sat in the destination folder.
    """
    return [(src, dest) for src, dest in moves if dest.name != src.name]


def print_rename_report(renamed: list[tuple[Path, Path]], folder: Path) -> None:
    """Print the duplicate-name report: which files were renamed and why."""
    if not renamed:
        return
    print(f"\nRenamed to avoid overwriting ({len(renamed)}):")
    for src, dest in renamed:
        print(f"  {src.name}  ->  {dest.relative_to(folder)}")


def plan_moves(
    folder: Path, files: list[Path], by_date: bool = False, flatten: bool = False,
    by_extension: bool = False, by_size: bool = False,
) -> list[tuple[Path, Path]]:
    """Map each source file to its destination, applying the no-overwrite rule.

    Category mode (default): <folder>/<category>/<name>.
    --by-date mode: <folder>/YYYY/MM/<name>, from the file's mtime.
    --by-size mode: <folder>/<bucket>/<name>, from the file's size
    (tiny/small/medium/large).
    --flatten mode: <folder>/<name> — every file goes to the top level.
    --by-extension adds one level inside the destination folder:
    <folder>/<category>/<ext>/<name> (or <folder>/YYYY/MM/<ext>/<name>
    with --by-date); files with no extension go to "no-extension".
    Files whose mtime cannot be read are skipped with a warning. That
    includes timestamps datetime cannot represent at all (e.g. an
    out-of-range mtime from a bad clock or a copied filesystem, which
    raises ValueError/OverflowError from fromtimestamp, not OSError):
    one weird timestamp must not abort the whole run with a traceback.
    Files whose size cannot be read are skipped the same way.
    """
    moves: list[tuple[Path, Path]] = []
    # Track destinations claimed within this run, so two sources with the
    # same name landing in the same category don't collide with each other.
    claimed: set[Path] = set()
    for src in files:
        if flatten:
            dest_dir = folder
        elif by_date:
            try:
                year, month = date_parts(src)
            except (OSError, ValueError, OverflowError) as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read modification time: {exc}",
                    file=sys.stderr,
                )
                continue
            dest_dir = folder / year / month
        elif by_size:
            try:
                bucket = size_bucket(src)
            except OSError as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read file size: {exc}",
                    file=sys.stderr,
                )
                continue
            dest_dir = folder / bucket
        else:
            dest_dir = folder / category_for(src)
        if by_extension and not flatten:
            dest_dir = dest_dir / extension_folder(src)
        dest = unique_destination(dest_dir / src.name, taken=claimed)
        claimed.add(dest)
        moves.append((src, dest))
    return moves


def dirs_emptied_by_moves(
    folder: Path, moved_sources: list[Path] | set[Path]
) -> list[Path]:
    """Directories that would be left empty after moving ``moved_sources``.

    Only directories that actually lost files are candidates: a
    pre-existing empty directory unrelated to the move is left alone.
    A directory counts as emptied when every entry left in it is either
    a moved file or a subdirectory that is itself emptied. Candidates
    are judged deepest-first, so a parent is judged after its children.
    """
    moved = set(moved_sources)
    candidates: set[Path] = set()
    for src in moved:
        for parent in src.parents:
            if parent == folder:
                break
            candidates.add(parent)
    emptied: set[Path] = set()
    result: list[Path] = []
    for directory in sorted(candidates, key=lambda p: len(p.parts), reverse=True):
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue
        if all(entry in moved or entry in emptied for entry in entries):
            emptied.add(directory)
            result.append(directory)
    return result


def remove_empty_dirs(directories: list[Path]) -> list[Path]:
    """Remove each directory in ``directories`` if it is actually empty.

    Attempts deepest-first; a directory that is not empty — a file was
    left behind by an --exclude, a dotfile, a symlink, or a failed move
    — is left alone. Returns the directories actually removed.
    """
    removed: list[Path] = []
    for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            continue
        removed.append(directory)
    return removed


def print_empty_dirs_report(
    directories: list[Path], folder: Path, dry_run: bool = False
) -> None:
    """Print which directories were (or would be) removed after flattening."""
    if not directories:
        return
    verb = "would be removed (left empty)" if dry_run else "removed (left empty)"
    print(f"\nDirectories {verb} ({len(directories)}):")
    for directory in sorted(directories):
        print(f"  {directory.relative_to(folder)}")


def resolve_log_path(folder: Path, log_arg: str | None) -> Path:
    """Return the undo-log path: --log if given, else <folder>/.organize-undo.json."""
    if log_arg:
        return Path(log_arg)
    return folder / DEFAULT_LOG_NAME


def write_undo_log(log_path: Path, moves: list[tuple[Path, Path]]) -> None:
    """Record successful moves so a later --undo can reverse them.

    Paths are stored absolute, so the log still works if the tool is run
    from a different working directory. Only moves that actually happened
    are recorded; failed moves are left out.
    """
    entries = [
        {"from": str(src.resolve()), "to": str(dest.resolve())}
        for src, dest in moves
    ]
    payload = {
        "created": datetime.now(timezone.utc).isoformat(),
        "moves": entries,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_undo_log(log_path: Path) -> list[dict[str, str]]:
    """Load and validate an undo log. Raises ValueError on bad content."""
    try:
        payload = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read undo log {log_path}: {exc}") from exc
    moves = payload.get("moves") if isinstance(payload, dict) else None
    if not isinstance(moves, list):
        raise ValueError(f"undo log {log_path} is malformed: no 'moves' list")
    for entry in moves:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("from"), str)
            or not isinstance(entry.get("to"), str)
        ):
            raise ValueError(f"undo log {log_path} is malformed: bad move entry {entry!r}")
    return moves


def do_undo(log_path: Path) -> int:
    """Reverse the moves recorded in the undo log.

    Each entry is restored in reverse order. An entry is skipped with a
    warning (never overwritten, never deleted) when the moved file no
    longer exists at its destination, or when a different file now sits
    at the original location. Entries that could not be restored stay in
    the log so a later --undo can retry them; when nothing remains, the
    log file is removed so a second --undo reports "no log" instead of
    silently doing nothing.
    """
    if not log_path.exists():
        print(f"error: no undo log found at {log_path}", file=sys.stderr)
        print("Nothing to undo. Run an --apply organize first.", file=sys.stderr)
        return 2
    try:
        moves = read_undo_log(log_path)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not moves:
        print(f"Undo log {log_path} is empty — nothing to undo.")
        log_path.unlink(missing_ok=True)
        return 0

    restored = 0
    skipped = 0
    remaining: list[dict[str, str]] = []
    for entry in reversed(moves):
        original = Path(entry["from"])
        current = Path(entry["to"])
        if not current.exists():
            print(
                f"  warning: skipping {original.name} — "
                f"no longer at {current} (moved or deleted since)",
                file=sys.stderr,
            )
            skipped += 1
            # The entry stays in the log, like every other entry that
            # could not be restored: a later --undo can retry it once
            # the file is back. (It used to be dropped here, so a
            # missing file silently vanished from the log while the
            # other two failure cases kept their entries.)
            remaining.append(entry)
            continue
        if original.exists():
            # An empty directory at the original path is an artifact of
            # the --apply run itself: moving a file into a folder named
            # after the file (e.g. a file called "docs" moved to
            # other/, while bbb.pdf moved into docs/) creates that
            # folder, and undo restores bbb.pdf out of it first,
            # leaving the empty directory behind. Without this the
            # file's own restore was skipped as "a file already exists"
            # and the undo never completed. Only an *empty* directory
            # is removed; a non-empty one (or a real file) still blocks
            # the restore, as before.
            if original.is_dir():
                try:
                    original.rmdir()
                except OSError:
                    pass
            if original.exists():
                print(
                    f"  warning: skipping {original.name} — "
                    f"a file already exists at {original}, not overwriting",
                    file=sys.stderr,
                )
                skipped += 1
                remaining.append(entry)
                continue
        try:
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(original))
        except OSError as exc:
            print(f"error: could not restore {current} -> {original}: {exc}", file=sys.stderr)
            skipped += 1
            remaining.append(entry)
            continue
        print(f"  {current.name}  ->  {original}")
        restored += 1

    if remaining:
        # Keep the entries that could not be restored, so a later --undo
        # can retry them once the blocker is resolved.
        payload = {
            "created": datetime.now(timezone.utc).isoformat(),
            "moves": list(reversed(remaining)),
        }
        log_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(
            f"\n{restored} file(s) restored, {skipped} skipped. "
            f"{len(remaining)} entr(ies) left in {log_path} — re-run --undo after resolving them."
        )
        return 1
    log_path.unlink(missing_ok=True)
    print(f"\n{restored} file(s) restored. Undo log removed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="organize.py",
        description=(
            "Sort a folder's files into subfolders by type "
            "(or, with --by-date, by year/month of modification date; "
            "or, with --by-size, by file size into tiny/small/medium/large; "
            "or, with --flatten, pull files out of subfolders to the "
            "top level). "
            "Dry-run by default; use --apply to actually move files."
        ),
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="folder whose files should be organized",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="actually move files (without this flag, only print the plan)",
    )
    parser.add_argument(
        "--undo",
        action="store_true",
        help="reverse the most recent --apply run, using its undo log",
    )
    parser.add_argument(
        "--log",
        default=None,
        metavar="PATH",
        help="undo-log path to read/write (default: <folder>/.organize-undo.json)",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="also organize files in subfolders (destination folders are skipped)",
    )
    parser.add_argument(
        "--by-date",
        action="store_true",
        help="sort by modification date into YYYY/MM folders instead of by type",
    )
    parser.add_argument(
        "--by-size",
        action="store_true",
        help="sort by file size into tiny/ (<100 KiB), small/ (<1 MiB), "
             "medium/ (<10 MiB) or large/ (10 MiB and up) folders instead "
             "of by type; cannot be combined with --by-date or --flatten",
    )
    parser.add_argument(
        "--by-extension",
        action="store_true",
        help="add one subfolder per extension inside the destination "
             "folder (<category>/<ext>/, or <YYYY>/<MM>/<ext>/ with "
             "--by-date); files with no extension go to 'no-extension'; "
             "cannot be combined with --flatten",
    )
    parser.add_argument(
        "--flatten",
        action="store_true",
        help=(
            "move all files out of subfolders to the top level and "
            "remove directories left empty (cannot combine with --by-date)"
        ),
    )
    parser.add_argument(
        "--only-images",
        action="store_true",
        help="only organize image files (jpg, png, ...); everything else is left alone",
    )
    parser.add_argument(
        "--only-docs",
        action="store_true",
        help="only organize document files (pdf, txt, ...); everything else is left alone",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=None,
        metavar="PATTERN",
        help=(
            "leave files matching this glob alone (repeatable); matched "
            "case-insensitively against the file name (*.tmp) and against "
            "its path relative to the folder (sub/*.jpg)"
        ),
    )
    parser.add_argument(
        "--version", action="version",
        version=f"%(prog)s {__version__}",
    )
    args = parser.parse_args(argv)

    folder = args.folder
    if not folder.is_dir():
        print(f"error: not a directory: {folder}", file=sys.stderr)
        return 2

    log_path = resolve_log_path(folder, args.log)

    if args.undo:
        if args.apply:
            print("error: --undo and --apply cannot be combined", file=sys.stderr)
            return 2
        # --only-images / --only-docs are ignored with --undo: undo
        # reverses whatever the log records, and a filtered run's log
        # only ever held the filtered moves.
        return do_undo(log_path)

    if args.flatten and args.by_date:
        print("error: --flatten and --by-date cannot be combined", file=sys.stderr)
        return 2
    if args.by_size and args.by_date:
        print("error: --by-size and --by-date cannot be combined "
              "(both choose how files are sorted)", file=sys.stderr)
        return 2
    if args.by_size and args.flatten:
        print("error: --by-size and --flatten cannot be combined "
              "(--flatten pulls files to the top level, leaving no "
              "folder to sort by size into)", file=sys.stderr)
        return 2
    if args.flatten and args.by_extension:
        print("error: --flatten and --by-extension cannot be combined "
              "(--flatten pulls files to the top level, leaving no "
              "folder to subdivide by extension)", file=sys.stderr)
        return 2

    only_extensions = allowed_extensions(args.only_images, args.only_docs)
    files = collect_files(
        folder,
        args.recursive,
        by_date=args.by_date,
        only_extensions=only_extensions,
        exclude_patterns=args.exclude,
        flatten=args.flatten,
        by_size=args.by_size,
    )
    if not files:
        if args.flatten:
            print(f"Nothing to flatten in {folder}")
        else:
            print(f"Nothing to organize in {folder}")
        return 0

    if args.exclude:
        print(f"Excluding files matching: {', '.join(args.exclude)}")

    if args.flatten:
        print("Flatten: files in subfolders will be moved to the top level.")

    if args.by_extension:
        print("Sort by extension: each destination folder gets one "
              "subfolder per extension.")

    if args.by_size:
        print("Sort by size: tiny/ (<100 KiB), small/ (<1 MiB), "
              "medium/ (<10 MiB), large/ (10 MiB and up).")

    if only_extensions is not None:
        kinds = " and ".join(
            name
            for name, flag in (("images", args.only_images), ("docs", args.only_docs))
            if flag
        )
        print(f"Filter: only {kinds} files will be organized.")

    moves = plan_moves(folder, files, by_date=args.by_date,
                       flatten=args.flatten,
                       by_extension=args.by_extension,
                       by_size=args.by_size)

    if not args.flatten:
        # A file whose name matches a destination folder ("images")
        # blocks every move into that folder until it is moved away
        # itself: mkdir raises FileExistsError while the file sits
        # there. plan_moves() returns moves in collection order, so a
        # same-named file can sort after the files it blocks ("aaa.jpg"
        # before "images") and the run used to fail on the first file,
        # leaving the rest unmoved with a partial undo log. Move the
        # blockers first: a move is a blocker when its source name is
        # the top folder of any destination in this run. The sort is
        # stable, so the order of the remaining moves is unchanged.
        # (A same-named file that is NOT being moved — excluded, or a
        # dotfile — still blocks its folder; that stays a per-file
        # error, as before.)
        dest_top_names = {
            dest.relative_to(folder).parts[0] for _src, dest in moves
        }
        moves.sort(key=lambda move: 0 if move[0].name in dest_top_names
                   else 1)

    if not args.apply:
        print(f"DRY RUN — no files will be moved. Use --apply to move them.")
        for src, dest in moves:
            print(f"  {src.relative_to(folder)}  ->  {dest.relative_to(folder)}")
        print(f"\n{len(moves)} file(s) would be moved.")
        print_rename_report(renamed_moves(moves), folder)
        if args.flatten:
            print_empty_dirs_report(
                dirs_emptied_by_moves(folder, [src for src, _ in moves]),
                folder,
                dry_run=True,
            )
        return 0

    moved = 0
    successful: list[tuple[Path, Path]] = []
    for src, dest in moves:
        # NOTE: mkdir is inside the try on purpose. A regular file in the
        # target folder can have exactly the name of a destination folder
        # (e.g. a file literally called "images"), and then mkdir raises
        # FileExistsError. That must be a clean per-file error like any
        # other failed move — not an uncaught traceback that aborts the
        # run mid-way and leaves the moves already done without an undo
        # log.
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
        except OSError as exc:
            print(f"error: could not move {src} -> {dest}: {exc}", file=sys.stderr)
            continue
        print(f"  {src.relative_to(folder)}  ->  {dest.relative_to(folder)}")
        moved += 1
        successful.append((src, dest))

    if args.flatten and successful:
        # Remove the directories the flatten left empty (deepest first).
        # Computed from the moves that actually succeeded, so a directory
        # that still holds a failed, excluded or hidden file is kept.
        removed_dirs = remove_empty_dirs(
            dirs_emptied_by_moves(folder, [src for src, _ in successful])
        )
    else:
        removed_dirs = []

    if successful:
        try:
            write_undo_log(log_path, successful)
        except OSError as exc:
            print(f"warning: could not write undo log {log_path}: {exc}", file=sys.stderr)
        else:
            print(f"Undo log written to {log_path}")

    print(f"\n{moved} of {len(moves)} file(s) moved.")
    print_rename_report(renamed_moves(successful), folder)
    if args.flatten:
        print_empty_dirs_report(removed_dirs, folder)
    return 0 if moved == len(moves) else 1


if __name__ == "__main__":
    raise SystemExit(main())
