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
* Never moves symlinks: a symlink is left exactly where it is, because
  moving it into a subfolder can break a relative target (the linked
  file itself is organized normally). Skipped symlinks are reported.
* Never moves a file that is already inside one of the category folders.
* Files are only moved, never deleted. Directories are never moved.

Python 3.10+, standard library only.

Usage:
    python organize.py <folder>            # dry-run (default)
    python organize.py <folder> --apply    # actually move files
    python organize.py <folder> --apply --recursive
    python organize.py <folder> --apply --by-date
    python organize.py <folder> --undo     # reverse the last --apply run
    python organize.py <folder> --undo --log /path/to/log.json
    python organize.py <folder> --apply --only-images   # only image files
    python organize.py <folder> --apply --only-docs     # only documents
    python organize.py <folder> --apply --only-images --only-docs  # images OR docs
    python organize.py <folder> --apply --exclude "*.tmp" --exclude "backup*"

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
) -> list[Path]:
    """Collect the files to organize (top level, or all levels if recursive).

    Skips dotfiles, the script itself, symlinks (moving one into a
    subfolder can break a relative target — the linked file itself is
    still organized normally), files whose extension is not in
    ``only_extensions`` (when a --only-* filter is active), files
    matching an --exclude glob pattern, and files already inside a
    destination folder (so re-runs are no-ops for already-sorted files):
    in category mode that is a category folder, in --by-date mode a
    YYYY/MM date folder. Skipped symlinks are reported once, on stderr.
    """
    script_path = Path(__file__).resolve()
    category_names = set(CATEGORIES) | {FALLBACK_CATEGORY}
    files: list[Path] = []
    skipped_symlinks = 0

    if recursive:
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
        rel_parts = entry.relative_to(folder).parts
        if not by_date:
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
    folder: Path, files: list[Path], by_date: bool = False
) -> list[tuple[Path, Path]]:
    """Map each source file to its destination, applying the no-overwrite rule.

    Category mode (default): <folder>/<category>/<name>.
    --by-date mode: <folder>/YYYY/MM/<name>, from the file's mtime.
    Files whose mtime cannot be read are skipped with a warning. That
    includes timestamps datetime cannot represent at all (e.g. an
    out-of-range mtime from a bad clock or a copied filesystem, which
    raises ValueError/OverflowError from fromtimestamp, not OSError):
    one weird timestamp must not abort the whole run with a traceback.
    """
    moves: list[tuple[Path, Path]] = []
    # Track destinations claimed within this run, so two sources with the
    # same name landing in the same category don't collide with each other.
    claimed: set[Path] = set()
    for src in files:
        if by_date:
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
        else:
            dest_dir = folder / category_for(src)
        dest = unique_destination(dest_dir / src.name, taken=claimed)
        claimed.add(dest)
        moves.append((src, dest))
    return moves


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
            continue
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
            "(or, with --by-date, by year/month of modification date). "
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

    only_extensions = allowed_extensions(args.only_images, args.only_docs)
    files = collect_files(
        folder,
        args.recursive,
        by_date=args.by_date,
        only_extensions=only_extensions,
        exclude_patterns=args.exclude,
    )
    if not files:
        print(f"Nothing to organize in {folder}")
        return 0

    if args.exclude:
        print(f"Excluding files matching: {', '.join(args.exclude)}")

    if only_extensions is not None:
        kinds = " and ".join(
            name
            for name, flag in (("images", args.only_images), ("docs", args.only_docs))
            if flag
        )
        print(f"Filter: only {kinds} files will be organized.")

    moves = plan_moves(folder, files, by_date=args.by_date)

    if not args.apply:
        print(f"DRY RUN — no files will be moved. Use --apply to move them.")
        for src, dest in moves:
            print(f"  {src.name}  ->  {dest.relative_to(folder)}")
        print(f"\n{len(moves)} file(s) would be moved.")
        print_rename_report(renamed_moves(moves), folder)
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
        print(f"  {src.name}  ->  {dest.relative_to(folder)}")
        moved += 1
        successful.append((src, dest))

    if successful:
        try:
            write_undo_log(log_path, successful)
        except OSError as exc:
            print(f"warning: could not write undo log {log_path}: {exc}", file=sys.stderr)
        else:
            print(f"Undo log written to {log_path}")

    print(f"\n{moved} of {len(moves)} file(s) moved.")
    print_rename_report(renamed_moves(successful), folder)
    return 0 if moved == len(moves) else 1


if __name__ == "__main__":
    raise SystemExit(main())
