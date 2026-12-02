#!/usr/bin/env python3
"""file-organizer: sort a folder's files into subfolders by type.

SAFETY FIRST
------------
* Dry-run is the DEFAULT: without --apply, this script only prints the
  moves it *would* make and moves nothing.
* Real moves happen only with an explicit --apply flag.
* Never overwrites: if the destination filename already exists, the file
  is renamed with a numeric suffix (e.g. photo-1.jpg, photo-2.jpg).
* Never moves dotfiles (names starting with ".") or the script itself.
* Never moves a file that is already inside one of the category folders.
* Files are only moved, never deleted. Directories are never moved.

Python 3.10+, standard library only.

Usage:
    python organize.py <folder>            # dry-run (default)
    python organize.py <folder> --apply    # actually move files
    python organize.py <folder> --apply --recursive
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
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


def category_for(path: Path) -> str:
    """Return the category folder name for a file, based on its extension."""
    ext = path.suffix.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return FALLBACK_CATEGORY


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


def collect_files(folder: Path, recursive: bool) -> list[Path]:
    """Collect the files to organize (top level, or all levels if recursive).

    Skips dotfiles, the script itself, and files already inside a category
    folder (so re-runs are no-ops for already-sorted files).
    """
    script_path = Path(__file__).resolve()
    category_names = set(CATEGORIES) | {FALLBACK_CATEGORY}
    files: list[Path] = []

    if recursive:
        iterator = folder.rglob("*")
    else:
        iterator = folder.iterdir()

    for entry in iterator:
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            continue
        if entry.resolve() == script_path:
            continue
        # Skip files already sitting in a category folder (top level, or
        # any category folder when recursing) so re-runs are idempotent.
        if entry.parent.name in category_names:
            continue
        files.append(entry)

    return sorted(files)


def plan_moves(folder: Path, files: list[Path]) -> list[tuple[Path, Path]]:
    """Map each source file to its destination, applying the no-overwrite rule."""
    moves: list[tuple[Path, Path]] = []
    # Track destinations claimed within this run, so two sources with the
    # same name landing in the same category don't collide with each other.
    claimed: set[Path] = set()
    for src in files:
        dest_dir = folder / category_for(src)
        dest = unique_destination(dest_dir / src.name, taken=claimed)
        claimed.add(dest)
        moves.append((src, dest))
    return moves


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="organize.py",
        description=(
            "Sort a folder's files into subfolders by type. "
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
        "--recursive",
        action="store_true",
        help="also organize files in subfolders (category folders are skipped)",
    )
    args = parser.parse_args(argv)

    folder = args.folder
    if not folder.is_dir():
        print(f"error: not a directory: {folder}", file=sys.stderr)
        return 2

    files = collect_files(folder, args.recursive)
    if not files:
        print(f"Nothing to organize in {folder}")
        return 0

    moves = plan_moves(folder, files)

    if not args.apply:
        print(f"DRY RUN — no files will be moved. Use --apply to move them.")
        for src, dest in moves:
            print(f"  {src.name}  ->  {dest.relative_to(folder)}")
        print(f"\n{len(moves)} file(s) would be moved.")
        return 0

    moved = 0
    for src, dest in moves:
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(src), str(dest))
        except OSError as exc:
            print(f"error: could not move {src} -> {dest}: {exc}", file=sys.stderr)
            continue
        print(f"  {src.name}  ->  {dest.relative_to(folder)}")
        moved += 1

    print(f"\n{moved} of {len(moves)} file(s) moved.")
    return 0 if moved == len(moves) else 1


if __name__ == "__main__":
    raise SystemExit(main())
