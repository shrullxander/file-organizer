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
* Never moves the undo log itself: a custom --log path inside the
  folder is left exactly where it is (the default log is a dotfile,
  so it was already skipped — but a --log like ./mylog.json used to
  be moved into a category folder on the next run, orphaning the log).
  in --recursive mode the walk descends into them, and a file like
  .git/config is not itself a dotfile, so it needs its own guard —
  moving files out of .git would corrupt a repository.
* Never moves symlinks: a symlink is left exactly where it is, because
  moving it into a subfolder can break a relative target (the linked
  file itself is organized normally). Skipped symlinks are reported.
* Never moves a file that is already inside one of the category folders.
* Files are only moved, never deleted. Directories are never moved.
  (With --flatten, directories left empty by the move are removed.
  The one deletion in the tool: --undo of a --copy run deletes the
  copies that run made — never the originals, and only while a copy
  is unmodified and its original still exists; see --copy below.)

Python 3.10+, standard library only.

Usage:
    python organize.py <folder>            # dry-run (default)
    python organize.py <folder> --apply    # actually move files
    python organize.py <folder> --apply --recursive
    python organize.py <folder> --apply --by-date
    python organize.py <folder> --apply --by-type-date  # category/YYYY/MM/ subfolders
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
    python organize.py <folder> --apply --rename-pattern "{date}_{name}{ext}"
    # rename files while organizing (see --rename-pattern below)
    python organize.py <folder> --apply --min-size 10KB  # only files 10 KiB and up
    python organize.py <folder> --apply --copy   # copy into categories, keep originals
    python organize.py <folder> --apply --recursive --max-depth 2
    # only the top level and its immediate subfolders (see --max-depth)
    python organize.py <folder> --apply --by-owner  # folder per file owner
    python organize.py <folder> --apply --by-permission  # private/executable/read-only/writable
    python organize.py <folder> --apply --by-mime       # image/jpeg, text/plain, ...
    python organize.py <folder> --apply --by-content-hash  # sha256 prefix folders (ab/, ...)
    python organize.py <folder> --apply --report-json   # machine-readable JSON report on stdout
    python organize.py <folder> --apply --dedupe-names  # skip byte-identical name duplicates
    python organize.py <folder> --apply --watch     # keep organizing new files (Ctrl-C stops)
    python organize.py <folder> --report-only       # counts/sizes, move nothing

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

--by-type-date combines the two: each file goes to
<folder>/<category>/YYYY/MM/ — category first (images, docs, ...),
then year/month of its mtime (local time), so a photo library ends up
as images/2024/03/photo.jpg. It composes with --by-extension (one
more level inside: <category>/YYYY/MM/<ext>/), --recursive, --copy,
--exclude, the --only-* filters, --min-size, --rename-pattern and
dry-run, and every --apply run writes the same undo log, so --undo
reverses a --by-type-date run exactly like any other. It cannot be
combined with --by-date or --by-size (each already chooses the whole
sort) or with --flatten: those combinations exit 2 before anything
moves. Re-runs are no-ops for files already in
<category>/YYYY/MM/; a file sitting loose in a category folder
(images/photo.jpg) or in the wrong category is still collected in
--recursive mode and filed into its proper category/YYYY/MM/ home.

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

--rename-pattern PATTERN renames each file while it is organized:
the pattern is a file name with placeholders — {name} is the file's
stem (without extension), {ext} is its suffix including the dot
("" when there is none), {date} is the file's mtime as YYYY-MM-DD,
{counter} is a 1-based counter per destination folder, zero-padded to
3 digits ("001", "002", ...). E.g. --rename-pattern "{date}_{name}{ext}"
turns photo.jpg (modified 2024-03-15) into 2024-03-15_photo.jpg. It
composes with --by-date, --by-size, --by-extension, --recursive,
--exclude, --flatten and dry-run (the plan shows the new names), and
the undo log records the real destination paths, so --undo restores
the original names. Two files that rename to the same name in the
same destination folder still get the numeric-suffix treatment
(photo.jpg -> photo-1.jpg) and are listed in the rename report; a
pattern rename on its own is NOT listed there — that report is only
for collision renames. A pattern containing a path separator, an
unknown placeholder, or one that would produce an empty file name
for some file (e.g. "{ext}" for a file with no extension) is rejected
with a clear error (exit 2) before anything moves. A file whose mtime
cannot be read is skipped with a warning when the pattern uses
{date}, exactly like --by-date mode. Format specs and conversions
({counter:03d}, {name!r}) are rejected too: {counter} is already
zero-padded, and the other placeholders take no formatting — a
pattern that used them used to fail later with a cryptic
"Unknown format code" error instead of a clear one.

--min-size SIZE only organizes files at or above a minimum size, e.g.
--min-size 10KB leaves every file under 10 KiB exactly where it is.
The size is a number with an optional suffix — B, K/KB, M/MB, G/GB,
T/TB (case-insensitive, 1024-based like the --by-size buckets); a bare
number is bytes, and decimals are allowed ("1.5MB"). It composes with
every sort mode (--by-date, --by-size, --by-extension), --recursive,
--exclude, the --only-* filters, --flatten, --rename-pattern and
dry-run; with --undo it is ignored, like the other filters, because
undo reverses whatever the log records. An unparseable size is
rejected with a clear error (exit 2) before anything moves.

--copy copies each file into its destination folder instead of moving
it; the originals stay exactly where they are (metadata is preserved,
so a later --by-date sort of the copies sees the original dates). It
composes with --by-date, --by-size, --by-extension, --recursive,
--exclude, the --only-* filters, --min-size, --rename-pattern and
dry-run (the plan says "would be copied"). Collisions still get the
numeric suffix and are reported — except that a destination already
holding an identical copy (same bytes) is skipped with a note, so
re-running a --copy organize is a no-op instead of piling up
photo-1.jpg, photo-2.jpg duplicates. It cannot be combined with
--flatten (flattening empties and removes subfolders, which would
delete the originals --copy promises to keep) or with --undo (whether
a run copied or moved is recorded in the log; the flag would only
mislead): both combinations exit 2 before anything happens.

Undo semantics for --copy are deliberately different, and the log
records action="copy" per entry so --undo knows: undoing a copy
DELETES the copy and never touches the original — moving the copy
back would overwrite the original that never left. A copy is deleted
only when it is still a regular file, unmodified since it was made
(size and mtime recorded in the log), and its original still exists;
if the original has since been deleted the copy may be the only
remaining version, so it is kept, the entry stays in the log, and
--undo exits 1 so it can be retried once resolved. Logs written
before --copy existed have no action field and are undone as moves,
exactly as before.

--max-depth N limits how deep the traversal goes. Depth is counted
from the folder itself, like find(1): a file directly in <folder> is
at depth 1, a file in an immediate subfolder (<folder>/sub/photo.jpg)
is at depth 2, <folder>/sub/deeper/photo.jpg is depth 3, and so on.
--max-depth 1 therefore organizes only the top level, --max-depth 2
adds the immediate subfolders, and files deeper than N are left
exactly where they are (not moved, not listed, not logged). Passing
--max-depth on its own activates this limited recursion — no separate
--recursive is needed, though combining the two is fine and means the
same thing. It composes with --exclude, the --only-* filters, every
sort mode (--by-date, --by-type-date, --by-size, --by-extension),
--copy, --min-size, --rename-pattern and dry-run, and with --flatten
it limits how deep the flatten reaches (only files at depth <= N are
pulled up, and only directories emptied by those moves are removed).
Like the other collection filters it is ignored with --undo, because
undo reverses whatever the log records. N must be an integer >= 1;
anything else (0, -1, 1.5, "abc") is rejected with exit 2 before
anything moves.

--by-owner sorts by file owner instead of by type: each file goes to
<folder>/<owner>/, where <owner> is the username for the file's uid
(pwd.getpwuid), falling back to the numeric uid as a string when the
uid has no passwd entry (or pwd is unavailable). A username is never
used as a path: separators and leading dots are sanitized away, so an
owner folder is always one plain folder directly inside <folder>. It
composes with --by-extension (<owner>/<ext>/), --recursive, --copy,
--exclude, the --only-* filters, --min-size, --rename-pattern,
--max-depth and dry-run, and every --apply run writes the same undo
log, so --undo reverses a --by-owner run exactly like any other. It
cannot be combined with --by-date, --by-type-date, --by-size (each
already chooses the whole sort) or --flatten: those combinations
exit 2 before anything moves. Re-runs are no-ops for files already
in their owner's folder; a file sitting in a different owner's
folder is still collected in --recursive mode and re-filed. A file
whose owner cannot be read (stat fails) is skipped with a warning.

--by-permission sorts by POSIX permission bits instead of by type:
each file goes to exactly one of four folders, checked in this
order — private/ (no group/other permission at all, e.g. 0600,
0700, 0400), executable/ (any execute bit, e.g. 0755), read-only/
(no write bit anywhere, e.g. 0444), writable/ (everything else,
e.g. the usual 0644). The order matters: a 0700 script is private,
not executable, because nobody else can even see it. It composes
with --by-extension (<class>/<ext>/), --recursive, --copy,
--exclude, the --only-* filters, --min-size, --rename-pattern,
--max-depth, --report-only and dry-run, and every --apply run
writes the same undo log, so --undo reverses it exactly like any
other mode. It cannot be combined with --by-date, --by-type-date,
--by-size, --by-owner (each already chooses the whole sort) or
--flatten: those combinations exit 2 before anything moves.
Re-runs are no-ops for files already in their class folder; a file
in the wrong class folder (its mode changed, or it was filed by
hand) is still collected in --recursive mode and re-filed. A file
whose mode cannot be read (stat fails) is skipped with a warning.
On Windows the mode bits are synthetic (roughly: read-only files
report 0444, everything else 0666), so files land in read-only/
or writable/ there — the classification still works, it just has
less to distinguish.

--by-mime sorts by MIME type instead of by type category: each file
goes to <folder>/<type>/<subtype>/ (image/jpeg/photo.jpg,
text/plain/notes.txt, application/pdf/report.pdf). The MIME type is
looked up from the file extension — a curated map for the extensions
this tool categorizes (so .ts is text/typescript here, not a video
stream, and .key is a Keynote file, not a PGP key), then the standard
library's mimetypes table for anything else. File contents are NOT
inspected: a text file renamed to .jpg is filed as image/jpeg, exactly
as category mode trusts the extension. An extension with no known
MIME type (or no extension at all) goes to unknown/unknown/. It
composes with --by-extension (one more level inside:
image/jpeg/jpg/), --recursive, --copy, --exclude, the --only-*
filters, --min-size, --rename-pattern, --max-depth, --report-only,
--watch and dry-run, and every --apply run writes the same undo log,
so --undo reverses it exactly like any other mode. It cannot be
combined with --by-date, --by-type-date, --by-size, --by-owner,
--by-permission (each already chooses the whole sort) or --flatten:
those combinations exit 2 before anything moves. Re-runs are no-ops
for files already in their own <type>/<subtype>/ folder; a file in a
different MIME folder is still collected in --recursive mode and
re-filed.

--by-content-hash sorts by file contents instead of by type: each
file goes to <folder>/<prefix>/, where <prefix> is the first two
hex characters of the file's SHA-256 (e.g. a file whose hash starts
2cf24d... goes to 2c/), git-object style. Identical contents always
land in the same folder; different contents that share a prefix do
too (256 folders at most), and name collisions inside a prefix
folder still get the numeric suffix (or the --dedupe-names skip).
Contents are read as a stream, never loaded whole. An empty file
has nothing to hash and a file whose contents cannot be read is
skipped with a warning — neither aborts the run. It composes with
--by-extension (<prefix>/<ext>/), --recursive, --copy, --exclude,
the --only-* filters, --min-size, --rename-pattern, --max-depth,
--dedupe-names, --report-only, --report-json, --watch and dry-run,
and every --apply run writes the same undo log, so --undo reverses
it exactly like any other mode. It cannot be combined with
--by-date, --by-type-date, --by-size, --by-owner, --by-permission,
--by-mime (each already chooses the whole sort) or --flatten:
those combinations exit 2 before anything moves. Re-runs are
no-ops for files already in their own prefix folder (verifying
that re-reads the file, so a recursive --watch re-hashes sorted
files on every poll — prefer a non-recursive watch); a file in a
different prefix folder is still collected in --recursive mode
and re-filed.

--report-json makes the run's report machine-readable: stdout is
exactly one JSON document (headers and human notes are suppressed;
warnings still go to stderr) describing the run — mode
(dry-run/apply/report-only), action (move/copy), sort mode and
options, counts, and lists of planned, moved, copied, renamed
(collision renames), skipped (with a reason per file: excluded,
already-sorted, identical-duplicate, empty-file, ...), failed
moves, destination-folder totals, removed/would-remove
directories (flatten), and the undo-log path when one was written.
Paths are relative to the folder, in posix form. It composes with
dry-run, --apply, --copy, --report-only and every sort mode and
filter. It cannot be combined with --undo (undo has no organize
report) or --watch (each poll would print another JSON document,
so stdout would not be one valid document): those exit 2. A usage
error (exit 2) prints no JSON; a partially failed --apply still
prints the JSON report, with the failures listed, and exits 1.

--dedupe-names changes name-collision handling: when the destination
name a file would land under already holds a byte-identical file —
the intended name itself, a numeric-suffix variant of it
(photo-1.jpg, photo-2.jpg, ...) already in the destination folder,
or an identical file earlier in the same run claiming that name —
the incoming file is skipped with a note instead of creating another
suffixed duplicate (photo-2.jpg) of content that is already filed.
The skipped source is left exactly where it is (this tool never
deletes files; removing the duplicate is up to you) and is not
recorded in the undo log. A same-named file with DIFFERENT content
still gets the usual numeric suffix and rename report. It composes
with every sort mode (including --by-mime), --flatten (a skipped
duplicate keeps its subfolder, since the file is still in it),
--rename-pattern (the renamed name is what is deduped),
--copy (where it extends the identical-copy skip to suffixed
variants), --report-only (skipped duplicates are not counted),
--watch (a skipped duplicate stays put, so it is re-checked and
re-reported on every poll, like a move that keeps failing) and
dry-run (the plan shows the skip note). With --undo it is ignored,
like the filters, because undo reverses whatever the log records
and a skipped duplicate was never logged.

--watch keeps organizing: it runs the chosen organize repeatedly,
polling every --watch-interval seconds (default 2), so files that
appear in the folder are filed as they arrive. Ctrl-C stops it
cleanly (exit 0). It requires --apply — watching without moving
anything would just re-print the same dry-run plan forever — and
cannot be combined with --undo, --report-only or --copy (copy
originals never leave, so every poll would re-check the same
files). --watch-interval must be a positive number of seconds and
only makes sense with --watch. Polling is deliberate: standard
library only, no platform file-event dependency. The watch cannot
loop on its own output: destination folders are skipped exactly
as in a normal re-run, and the undo log (dotfile by default, or
the --log path) is never organized. Each poll that moves files
writes the usual undo log, so --undo after stopping reverses the
most recent poll that moved something — not the whole watch
session. A file is filed as soon as a poll sees it, so a file
still being written (a download in progress) can be moved
mid-write; use --exclude for partial-download suffixes
(e.g. --exclude "*.part") or watch a folder downloads land in
only when complete. A file whose move keeps failing is retried
(and reported) on every poll until it succeeds or is removed.

--report-only prints a summary instead of a move plan: how many
files, and how many bytes in total, would land in each destination
folder under the chosen sort mode and filters (per category by
default, per YYYY/MM with --by-date, per owner with --by-owner,
per permission class with --by-permission, per MIME type with
--by-mime, per hash prefix with --by-content-hash, per bucket with --by-size, finer with --by-extension, the top level with
--flatten). It moves and copies nothing and writes no undo log, so
combining it with --apply, --copy or --undo is refused (exit 2) —
those flags would promise an action the report deliberately does not
take. Every other option composes, because they only decide
which files the summary counts.

Every --apply run records its moves in <folder>/.organize-undo.json
(or the path given with --log). --undo reads that log and moves each
file back to where it came from (or, for a --copy run, deletes the
copies — see above).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import heapq
import json
import math
import mimetypes
import os
import re
import shutil
import stat
import string
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import pwd
except ImportError:  # e.g. Windows — owner falls back to the uid
    pwd = None  # type: ignore[assignment]

__version__ = "1.17.0"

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


# Curated extension -> MIME type map for --by-mime. It covers the
# extensions CATEGORIES knows (plus a few neighbours) so the result
# does not depend on the host's mime.types files, and so extensions
# whose system MIME type means something else in this tool's world
# land sensibly: .ts is TypeScript code here (category "code"), not
# an MPEG transport stream; .rs is Rust, not an RLS services XML;
# .key is a Keynote presentation (category "docs"), not a PGP key.
# Anything not listed falls back to mimetypes.guess_type, and an
# extension neither knows goes to unknown/unknown.
MIME_TYPES: dict[str, str] = {
    # images
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp",
    ".svg": "image/svg+xml", ".tif": "image/tiff", ".tiff": "image/tiff",
    ".heic": "image/heic", ".ico": "image/x-icon", ".raw": "image/x-raw",
    ".avif": "image/avif",
    # docs
    ".pdf": "application/pdf", ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument"
             ".wordprocessingml.document",
    ".txt": "text/plain", ".md": "text/markdown",
    ".rtf": "application/rtf",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument"
             ".spreadsheetml.sheet",
    ".csv": "text/csv", ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument"
             ".presentationml.presentation",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".epub": "application/epub+zip",
    ".pages": "application/vnd.apple.pages",
    ".numbers": "application/vnd.apple.numbers",
    ".key": "application/vnd.apple.keynote",
    # audio
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac",
    ".aac": "audio/aac", ".ogg": "audio/ogg", ".m4a": "audio/mp4",
    ".wma": "audio/x-ms-wma", ".aiff": "audio/aiff",
    ".opus": "audio/opus",
    # video
    ".mp4": "video/mp4", ".mkv": "video/x-matroska",
    ".mov": "video/quicktime", ".avi": "video/x-msvideo",
    ".wmv": "video/x-ms-wmv", ".flv": "video/x-flv",
    ".webm": "video/webm", ".m4v": "video/x-m4v",
    ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".3gp": "video/3gpp",
    # archives
    ".zip": "application/zip", ".tar": "application/x-tar",
    ".gz": "application/gzip", ".bz2": "application/x-bzip2",
    ".xz": "application/x-xz", ".7z": "application/x-7z-compressed",
    ".rar": "application/vnd.rar", ".tgz": "application/gzip",
    ".tbz2": "application/x-bzip2",
    # code
    ".py": "text/x-python", ".js": "text/javascript",
    ".ts": "text/typescript", ".html": "text/html", ".css": "text/css",
    ".json": "application/json", ".xml": "application/xml",
    ".yaml": "application/yaml", ".yml": "application/yaml",
    ".sh": "application/x-sh", ".c": "text/x-c", ".cpp": "text/x-c++",
    ".h": "text/x-c", ".java": "text/x-java-source", ".go": "text/x-go",
    ".rs": "text/rust", ".rb": "text/x-ruby",
    ".php": "application/x-httpd-php", ".sql": "application/sql",
    ".ipynb": "application/x-ipynb+json", ".toml": "application/toml",
    ".ini": "text/plain", ".cfg": "text/plain",
}
UNKNOWN_MIME_PARTS = ("unknown", "unknown")
_MIME_PART_UNSAFE = re.compile(r"[^a-z0-9._+-]+")


def _sanitize_mime_part(part: str) -> str:
    """One MIME type/subtype as a plain folder name.

    Lowercase, anything outside [a-z0-9._+-] becomes "-", and leading
    dots/dashes are stripped, so the result is never ".", "..", a
    hidden folder, or a nested path — whatever a host mime.types
    file claims. An empty result becomes "unknown".
    """
    cleaned = _MIME_PART_UNSAFE.sub("-", part.lower()).strip(".-")
    return cleaned or "unknown"


def mime_type_for(path: Path) -> str:
    """Return the MIME type for a file, from its extension.

    The curated MIME_TYPES map wins; anything else goes through
    mimetypes.guess_type; an extension neither knows (or no
    extension) is "unknown/unknown". Contents are never inspected.
    A guess with an encoding but no type (e.g. a bare .gz on some
    systems) is not a type, so it falls through to unknown unless
    the curated map covers it.
    """
    ext = path.suffix.lower()
    known = MIME_TYPES.get(ext)
    if known is not None:
        return known
    guessed, _encoding = mimetypes.guess_type(path.name)
    if guessed and "/" in guessed:
        main, _, sub = guessed.partition("/")
        return f"{_sanitize_mime_part(main)}/{_sanitize_mime_part(sub)}"
    return "/".join(UNKNOWN_MIME_PARTS)


def mime_folder_parts(path: Path) -> tuple[str, str]:
    """The (type, subtype) folder names for --by-mime, e.g.
    ("image", "jpeg") for photo.jpg, ("unknown", "unknown") for a
    file whose extension has no known MIME type."""
    main, _, sub = mime_type_for(path).partition("/")
    return main, sub


# uid -> owner folder name, cached: a folder full of one owner's files
# should not hit the passwd database once per file.
_owner_folder_cache: dict[int, str] = {}


def owner_folder_for_uid(uid: int) -> str:
    """Folder name for a uid: its username, else the uid as a string.

    The username comes from pwd.getpwuid; a uid with no passwd entry
    (KeyError), an out-of-range uid, or a platform without pwd falls
    back to str(uid). A username is never trusted as a path: path
    separators become "_" and leading dots are stripped, so the
    result is always one plain folder name — never "." / "..", never
    a nested path, and never a hidden folder (which the recursive
    walk would then skip as a hidden directory). A username that
    sanitizes away to nothing falls back to the uid string too.
    """
    cached = _owner_folder_cache.get(uid)
    if cached is not None:
        return cached
    name = ""
    if pwd is not None:
        try:
            name = pwd.getpwuid(uid).pw_name
        except (KeyError, OverflowError, OSError):
            name = ""
    name = name.replace("/", "_").replace("\\", "_").strip().lstrip(".")
    if not name or name in (".", ".."):
        name = str(uid)
    _owner_folder_cache[uid] = name
    return name


def owner_folder(path: Path) -> str:
    """Return the --by-owner folder name for a file, from its owner uid."""
    return owner_folder_for_uid(path.stat().st_uid)


# --by-permission folder names, in classification order (see
# permission_folder_for_mode): the first matching class wins.
PERMISSION_FOLDER_NAMES = ("private", "executable", "read-only", "writable")


def permission_folder_for_mode(mode: int) -> str:
    """Return the --by-permission folder for a file's permission bits.

    Exactly one class per file, checked in this order:
    "private"    — no group/other permission at all (0600, 0700, 0400,
                   even 0000): nobody but the owner can touch it, so
                   that outranks everything else (a 0700 script is
                   private, not executable).
    "executable" — any execute bit set (0755, 0775, 0711).
    "read-only"  — no write bit anywhere (0444, 0440).
    "writable"   — everything else (the usual 0644, 0664, 0666).
    Only the low 9 permission bits are consulted; setuid/setgid/
    sticky bits do not change the class. On Windows the bits are
    synthetic (read-only files report ~0444, the rest ~0666), so
    files land in "read-only" or "writable" there.
    """
    bits = stat.S_IMODE(mode) & 0o777
    if not bits & 0o077:
        return "private"
    if bits & 0o111:
        return "executable"
    if not bits & 0o222:
        return "read-only"
    return "writable"


def permission_folder(path: Path) -> str:
    """Return the --by-permission folder name for a file, from its mode."""
    return permission_folder_for_mode(path.stat().st_mode)


def extension_folder(path: Path) -> str:
    """Subfolder name for --by-extension: the file's extension without
    the dot, lowercase ("jpg", "pdf"). Files with no extension go to
    "no-extension" so they still get their own subfolder instead of
    landing loose in the category folder."""
    ext = path.suffix.lower().lstrip(".")
    return ext if ext else "no-extension"


# --by-content-hash folder names: the first this many hex characters
# of the file's SHA-256 (2 = at most 256 folders, git-object style).
CONTENT_HASH_PREFIX_LEN = 2


def content_hash_prefix(path: Path) -> str | None:
    """Return the --by-content-hash folder name for a file.

    The first CONTENT_HASH_PREFIX_LEN hex characters of the file's
    SHA-256, read as a stream so large files are never loaded whole.
    An empty file returns None — there is no content to hash, and
    filing every empty file under the empty hash's prefix (e3/)
    would pretend they share content they do not have; the caller
    skips it with a warning instead. Raises OSError when the file
    cannot be read; the caller skips it with a warning too.
    """
    digest = hashlib.sha256()
    saw_bytes = False
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            saw_bytes = True
            digest.update(chunk)
    if not saw_bytes:
        return None
    return digest.hexdigest()[:CONTENT_HASH_PREFIX_LEN]


# Placeholders a --rename-pattern may use.
RENAME_PATTERN_FIELDS = frozenset({"name", "ext", "date", "counter"})


def rename_pattern_fields(pattern: str) -> list[str]:
    """The placeholder field names used in ``pattern`` ({}-escaped
    literals excluded). Raises ValueError on malformed braces."""
    try:
        parsed = list(string.Formatter().parse(pattern))
    except ValueError as exc:
        raise ValueError(f"--rename-pattern is not a valid pattern: {exc}") from exc
    return [field for _lit, field, _spec, _conv in parsed if field is not None]


def validate_rename_pattern(pattern: str) -> None:
    """Validate a --rename-pattern value, before anything moves.

    Raises ValueError with a clear message when the pattern cannot be
    used: it must not be empty, must not contain a path separator (a
    renamed file must stay a plain file name, never a path into another
    folder), and may only use the placeholders {name}, {ext}, {date}
    and {counter}. Format specs and conversions ({counter:03d},
    {name!r}) are rejected too: {counter} is already zero-padded to 3
    digits and the other placeholders take no formatting, so a pattern
    that used them used to slip past this check and fail later in
    plan_moves() with a cryptic "Unknown format code 'd' for object
    of type 'str'" — the user was told nothing about the pattern being
    the problem. Whether the pattern produces an empty file name for
    a particular file (e.g. "{ext}" for a file with no extension) can
    only be known per file, so that check lives in plan_moves().
    """
    if not pattern:
        raise ValueError("--rename-pattern must not be empty")
    if "/" in pattern or os.sep in pattern or "\\" in pattern:
        raise ValueError(
            "--rename-pattern must not contain a path separator: "
            f"{pattern!r}"
        )
    try:
        parsed = list(string.Formatter().parse(pattern))
    except ValueError as exc:
        raise ValueError(f"--rename-pattern is not a valid pattern: {exc}") from exc
    for _lit, field, spec, conv in parsed:
        if field is None:
            continue
        if conv is not None:
            raise ValueError(
                "--rename-pattern does not support conversions like "
                f"{{name!{conv}}} — use plain {{name}}, {{ext}}, {{date}} "
                "and {counter}"
            )
        if spec:
            raise ValueError(
                "--rename-pattern does not support format specs like "
                f"{{{field}:{spec}}} — {{counter}} is already zero-padded "
                "to 3 digits, and the other placeholders take no formatting"
            )
    for field in rename_pattern_fields(pattern):
        # The field must be exactly a placeholder name. Attribute or
        # index access ({name.upper}, {name[0]}, {name[100]}) used to
        # slip past a check that only looked at the base name, then
        # either produced a garbage file name ("<built-in method
        # upper of str object at 0x...>.jpg") or crashed plan_moves()
        # with an uncaught IndexError. Reject it up front instead.
        if field not in RENAME_PATTERN_FIELDS:
            raise ValueError(
                "--rename-pattern may only use {name}, {ext}, {date} and "
                f"{{counter}} — unknown placeholder {{{field}}}"
            )


def apply_rename_pattern(pattern: str, src: Path, counter: int, date: str | None) -> str:
    """Return the new file name for ``src`` under ``pattern``.

    {name} is the file's stem (without extension), {ext} is its suffix
    including the dot ("" when there is none), {date} is the file's
    mtime as YYYY-MM-DD (``date`` must be supplied when the pattern
    uses it), {counter} is ``counter`` zero-padded to 3 digits.
    Raises ValueError when the result would be an empty (or "." / "..")
    file name — there is no safe file to move to then.
    """
    values: dict[str, str] = {
        "name": src.stem,
        "ext": src.suffix,
        "counter": f"{counter:03d}",
    }
    if date is not None:
        values["date"] = date
    new_name = pattern.format(**values)
    if not new_name or new_name in (".", ".."):
        raise ValueError(
            f"--rename-pattern {pattern!r} produces an empty file name "
            f"for {src.name}; refusing to move it"
        )
    return new_name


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


# Suffixes for --min-size values, 1024-based like the --by-size buckets.
SIZE_SUFFIXES: dict[str, int] = {
    "": 1, "B": 1,
    "K": 1024, "KB": 1024,
    "M": 1024 ** 2, "MB": 1024 ** 2,
    "G": 1024 ** 3, "GB": 1024 ** 3,
    "T": 1024 ** 4, "TB": 1024 ** 4,
}
_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]{0,2})\s*$")


def parse_size(text: str) -> int:
    """Parse a --min-size value into bytes.

    A number with an optional suffix — B, K/KB, M/MB, G/GB, T/TB,
    case-insensitive; a bare number is bytes, and decimals are allowed
    ("1.5MB" is 1.5 MiB). Suffixes are 1024-based, matching the
    --by-size buckets. Raises ValueError on anything unparseable —
    including a number so large it overflows to infinity (a few
    hundred digits, or a big number times a TB multiplier), which
    used to reach int(inf) and crash with an uncaught OverflowError
    traceback instead of the clear exit-2 error.
    """
    match = _SIZE_RE.match(text)
    if match is None:
        raise ValueError(
            "--min-size must be a size like 10KB, 1MB or 500 (bytes): "
            f"{text!r}"
        )
    number, suffix = match.groups()
    multiplier = SIZE_SUFFIXES.get(suffix.upper())
    if multiplier is None:
        raise ValueError(
            "--min-size must be a size like 10KB, 1MB or 500 (bytes) — "
            f"unknown suffix {suffix!r} in {text!r}"
        )
    value = float(number) * multiplier
    if not math.isfinite(value):
        raise ValueError(
            "--min-size is too large to represent: "
            f"{text!r}"
        )
    return int(value)


def format_size(size: int) -> str:
    """Human-readable size, e.g. 500 -> "500 B", 10240 -> "10 KiB"."""
    for unit, multiplier in (
        ("TiB", 1024 ** 4), ("GiB", 1024 ** 3),
        ("MiB", 1024 ** 2), ("KiB", 1024),
    ):
        if size >= multiplier:
            value = size / multiplier
            text = f"{value:.1f}".rstrip("0").rstrip(".")
            return f"{text} {unit}"
    return f"{size} B"


def unique_destination(dest: Path, taken: set[Path] | frozenset[Path] = frozenset()) -> Path:
    """Return a destination path that does not overwrite an existing file.

    If ``dest`` already exists (on disk, or already claimed by an earlier
    move in this run via ``taken``), append a numeric suffix before the
    extension: photo.jpg -> photo-1.jpg -> photo-2.jpg ...

    Existence is tested with lexists, not exists: a broken symlink at
    the destination still occupies the name, and exists() is False for
    it — the old check therefore returned the symlink's own path and
    the move silently destroyed the symlink (and --copy would have
    written through it to its target), breaking the never-overwrite
    rule. A broken symlink now gets the same suffix treatment as any
    other existing file.
    """
    if not os.path.lexists(dest) and dest not in taken:
        return dest
    stem = dest.stem
    suffix = dest.suffix
    counter = 1
    while True:
        candidate = dest.with_name(f"{stem}-{counter}{suffix}")
        if not os.path.lexists(candidate) and candidate not in taken:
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


def _matches_path_pattern(rel_parts: list[str], pattern_parts: list[str]) -> bool:
    """Segment-wise glob match of a relative path against a pattern.

    Each pattern segment matches exactly one path segment (fnmatch
    within the segment), except a "**" segment, which matches zero
    or more whole segments — so ``sub/*.jpg`` matches ``sub/a.jpg``
    but NOT ``sub/deep/b.jpg``, while ``sub/**/*.jpg`` matches both.
    """
    if not pattern_parts:
        return not rel_parts
    head, rest = pattern_parts[0], pattern_parts[1:]
    if head == "**":
        return any(
            _matches_path_pattern(rel_parts[i:], rest)
            for i in range(len(rel_parts) + 1)
        )
    if not rel_parts:
        return False
    return (
        fnmatch.fnmatchcase(rel_parts[0], head)
        and _matches_path_pattern(rel_parts[1:], rest)
    )


def matches_exclude(path: Path, folder: Path, patterns: list[str]) -> bool:
    """True if ``path`` matches any --exclude glob pattern.

    A pattern is matched case-insensitively (like the extension matching
    elsewhere in this tool) against the file's name (``*.tmp``,
    ``backup*``) and against its path relative to the folder, in posix
    form (``sub/*.jpg`` excludes only the jpgs directly under ``sub/``;
    ``sub/**/*.jpg`` excludes them at any depth under ``sub/``). The
    relative-path match is segment-wise: a "*" never crosses a "/".
    (It used to be a plain fnmatch on the whole relative path, where
    "*" does cross "/", so ``sub/*.jpg`` also excluded
    ``sub/deep/b.jpg`` — deeper than the pattern says.)
    """
    name = path.name.lower()
    rel_parts = [part.lower() for part in path.relative_to(folder).parts]
    for pattern in patterns:
        pattern = pattern.lower()
        if fnmatch.fnmatchcase(name, pattern):
            return True
        if _matches_path_pattern(rel_parts, pattern.split("/")):
            return True
    return False


def collect_files(
    folder: Path,
    recursive: bool,
    by_date: bool = False,
    only_extensions: frozenset[str] | None = None,
    exclude_patterns: list[str] | None = None,
    flatten: bool = False,
    by_size: bool = False,
    by_type_date: bool = False,
    skip_paths: set[Path] | frozenset[Path] | None = None,
    min_size: int | None = None,
    max_depth: int | None = None,
    by_owner: bool = False,
    by_permission: bool = False,
    by_mime: bool = False,
    by_extension: bool = False,
    by_content_hash: bool = False,
    events: list[dict] | None = None,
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
    YYYY/MM date folder, in --by-type-date mode a
    <category>/YYYY/MM folder (the category must be the file's own —
    a photo loose in images/, or filed under the wrong category, is
    still collected so it can be filed properly). Files smaller than ``min_size`` (--min-size)
    are left alone too. Skipped symlinks are reported once, on stderr.
    Files in ``skip_paths`` (resolved absolute paths — the undo log
    itself, when --log points inside the folder) are never collected:
    the log must stay where --undo will look for it.

    ``max_depth`` (--max-depth) caps the traversal depth, counted
    find(1)-style from ``folder``: a file directly in ``folder`` is
    depth 1, in an immediate subfolder depth 2, and so on; files
    deeper than ``max_depth`` are never collected. It activates the
    recursive walk on its own (``recursive`` need not be set), and
    with --flatten it limits how deep the flatten reaches. It must
    be >= 1 when given.

    With ``by_extension`` the destination has one more level
    (<category>/<ext>/<name> and friends), so "already sorted"
    requires that level too: a file loose in its category folder
    (images/photo.jpg) is collected in recursive mode and filed
    into images/jpg/. (That used to be skipped as already sorted
    in every mode, so adding --by-extension to a recursive re-run
    never refined files an earlier run had filed without it.)
    With ``by_content_hash`` the destination is the file's SHA-256
    prefix folder (see content_hash_prefix); only a file already
    under its OWN prefix is sorted, and an empty or unreadable
    file is collected so plan_moves() can warn and skip it.
    When ``events`` is a list (--report-json), every skipped file
    encountered is recorded there as {"source", "reason", ...}
    with the first reason that applied; directories are not
    recorded. Human output is unchanged either way.

    With --flatten the collection is different: every file sitting in a
    subfolder at any depth is collected (flattening is inherently
    recursive, so the ``recursive`` flag changes nothing), files already
    at the top level are skipped (they have nowhere to go), and the
    destination-folder skip does not apply — pulling files back out of
    a category folder is exactly what flattening is for. The dotfile,
    hidden-directory, symlink, filter and exclude skips still apply.
    """
    if max_depth is not None and max_depth < 1:
        raise ValueError(f"max_depth must be >= 1, got {max_depth!r}")
    script_path = Path(__file__).resolve()
    category_names = set(CATEGORIES) | {FALLBACK_CATEGORY}
    files: list[Path] = []
    skipped_symlinks = 0

    def record_skip(entry: Path, reason: str,
                    detail: str | None = None) -> None:
        if events is not None:
            event: dict[str, str] = {
                "source": entry.relative_to(folder).as_posix(),
                "reason": reason,
            }
            if detail is not None:
                event["detail"] = detail
            events.append(event)

    if recursive or flatten or max_depth is not None:
        iterator = folder.rglob("*")
    else:
        iterator = folder.iterdir()

    for entry in iterator:
        rel_parts = entry.relative_to(folder).parts
        if max_depth is not None and len(rel_parts) > max_depth:
            # Deeper than --max-depth allows (depth 1 = directly in
            # the folder, depth 2 = an immediate subfolder, ...):
            # never collected, and not even counted as a skipped
            # symlink — as far as this run is concerned it is
            # outside the traversal.
            if entry.is_symlink() or entry.is_file():
                record_skip(entry, "max-depth")
            continue
        if entry.is_symlink():
            # A symlink is never moved, even when it points at a regular
            # file: moving it into a category folder breaks a relative
            # target (e.g. link.jpg -> target.txt, where target.txt is
            # itself moved to docs/). The target file is organized as
            # usual when it is collected in its own right.
            skipped_symlinks += 1
            record_skip(entry, "symlink")
            continue
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            record_skip(entry, "dotfile")
            continue
        if entry.resolve() == script_path:
            record_skip(entry, "script")
            continue
        if skip_paths and entry.resolve() in skip_paths:
            # The undo log itself (a custom --log inside the folder):
            # moving it into a category folder orphans the log — the
            # next run writes a fresh log that only knows about the
            # log file's own move, and --undo can no longer restore
            # the real files. The default log is a dotfile and was
            # already skipped above; this covers a non-dotfile --log.
            record_skip(entry, "undo-log")
            continue
        # Never touch files inside a hidden directory. In recursive mode
        # rglob descends into .git, .venv and the like, and a file such
        # as .git/config does not start with "." itself, so the dotfile
        # check above does not catch it. Before this guard a recursive
        # run moved those files into a category folder, corrupting the
        # hidden directory's contents.
        if any(part.startswith(".") for part in rel_parts[:-1]):
            record_skip(entry, "hidden-directory")
            continue
        if flatten and len(rel_parts) == 1:
            # Already at the top level — nothing to flatten.
            record_skip(entry, "already-at-top-level")
            continue
        if only_extensions is not None and entry.suffix.lower() not in only_extensions:
            record_skip(entry, "only-filter")
            continue
        if exclude_patterns and matches_exclude(entry, folder, exclude_patterns):
            record_skip(entry, "excluded")
            continue
        if min_size is not None:
            # Only organize files at or above the minimum size; smaller
            # files are left exactly where they are. A file whose size
            # cannot be read is skipped with a warning instead of
            # aborting the run.
            try:
                size = entry.stat().st_size
            except OSError as exc:
                print(
                    f"  warning: skipping {entry.name} — "
                    f"could not read file size: {exc}",
                    file=sys.stderr,
                )
                record_skip(entry, "unreadable-size", str(exc))
                continue
            if size < min_size:
                record_skip(entry, "min-size")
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
            def extension_level_ok(index: int) -> bool:
                # With --by-extension the destination has an <ext>
                # level at rel_parts[index]; a file counts as
                # already sorted only when that level is present
                # and is the file's own extension folder. A file
                # loose above it (images/photo.jpg) or under a
                # different extension folder is collected and
                # filed properly.
                return (
                    not by_extension
                    or (len(rel_parts) > index + 1
                        and rel_parts[index] == extension_folder(entry))
                )

            already_sorted = False
            if by_content_hash:
                # Destination is <prefix>/<name> (plus an optional
                # <ext> level). Only a file already under its OWN
                # SHA-256 prefix is sorted; a file in a different
                # prefix folder is collected and re-filed. An empty
                # file (prefix None) or one whose contents cannot
                # be read is collected anyway — plan_moves() warns
                # and skips it.
                if len(rel_parts) >= 2:
                    try:
                        prefix = content_hash_prefix(entry)
                    except OSError:
                        prefix = None
                    already_sorted = (
                        prefix is not None
                        and rel_parts[0] == prefix
                        and extension_level_ok(1)
                    )
            elif by_mime:
                # Destination is <type>/<subtype>/<name> (plus an
                # optional <ext> level with --by-extension). Only a
                # file already under its OWN MIME type/subtype is
                # sorted; a file in a different MIME folder is
                # collected and re-filed.
                already_sorted = (
                    len(rel_parts) >= 3
                    and rel_parts[:2] == mime_folder_parts(entry)
                    and extension_level_ok(2)
                )
            elif by_permission:
                # Destination is <class>/<name> (plus an optional
                # <ext> level with --by-extension). Only a file
                # already under its OWN permission class is sorted;
                # a file in the wrong class folder (mode changed
                # since, or filed by hand) is collected and
                # re-filed. If the mode cannot be read, collect the
                # file anyway — plan_moves() warns and skips it.
                if len(rel_parts) >= 2:
                    try:
                        already_sorted = (
                            rel_parts[0] == permission_folder(entry)
                            and extension_level_ok(1))
                    except OSError:
                        already_sorted = False
            elif by_owner:
                # Destination is <owner>/<name> (plus an optional
                # <ext> level with --by-extension). Only a file
                # already under its OWN owner's folder is sorted; a
                # file in someone else's folder is collected and
                # re-filed. If the owner cannot be read, collect the
                # file anyway — plan_moves() warns and skips it.
                if len(rel_parts) >= 2:
                    try:
                        already_sorted = (
                            rel_parts[0] == owner_folder(entry)
                            and extension_level_ok(1))
                    except OSError:
                        already_sorted = False
            elif by_type_date:
                # Destination is <category>/YYYY/MM/<name> (plus an
                # optional <ext> level with --by-extension). Only a
                # file already under its OWN category and a YYYY/MM
                # pair is sorted; images/photo.jpg (no date level)
                # and docs/2024/03/photo.jpg (wrong category) are
                # collected and re-filed.
                already_sorted = (
                    len(rel_parts) >= 4
                    and rel_parts[0] == category_for(entry)
                    and is_date_folder_name(rel_parts[1], rel_parts[2])
                    and extension_level_ok(3)
                )
            elif by_size:
                # In --by-size mode the destination is one level deep
                # (tiny/small/medium/large), so a file already there
                # has a bucket folder as its first component.
                already_sorted = (
                    len(rel_parts) >= 2
                    and rel_parts[0] in SIZE_BUCKET_NAMES
                    and extension_level_ok(1)
                )
            elif not by_date:
                already_sorted = (
                    len(rel_parts) >= 2
                    and rel_parts[0] in category_names
                    and extension_level_ok(1)
                )
            else:
                # In --by-date mode the destination is two levels deep
                # (YYYY/MM), so a file already there has a year folder as
                # its first component and a month folder as its second.
                already_sorted = (
                    len(rel_parts) >= 3
                    and is_date_folder_name(rel_parts[0], rel_parts[1])
                    and extension_level_ok(2)
                )
            if already_sorted:
                record_skip(entry, "already-sorted")
                continue
        files.append(entry)

    if skipped_symlinks:
        print(
            f"  note: skipped {skipped_symlinks} symlink(s) — symlinks are "
            f"never moved (moving one can break a relative target)",
            file=sys.stderr,
        )

    return sorted(files)


def print_rename_report(renamed: list[tuple[Path, Path]], folder: Path) -> None:
    """Print the duplicate-name report: which files were renamed and why."""
    if not renamed:
        return
    print(f"\nRenamed to avoid overwriting ({len(renamed)}):")
    for src, dest in renamed:
        print(f"  {src.name}  ->  {dest.relative_to(folder)}")


def report_rows(
    folder: Path, moves: list[tuple[Path, Path]]
) -> list[tuple[str, int, int]]:
    """Summarize planned moves per destination folder (--report-only).

    Returns (destination label, file count, total bytes) rows sorted
    by label; the label is the destination folder relative to
    ``folder`` ("images", "2024/03", an owner name, ...), or
    "(top level)" for --flatten. A file whose size cannot be read
    still counts, with 0 bytes, and a warning — the report must not
    abort over one unreadable file.
    """
    totals: dict[str, list[int]] = {}
    for src, dest in moves:
        rel_dir = dest.parent.relative_to(folder).as_posix()
        label = "(top level)" if rel_dir == "." else rel_dir
        row = totals.setdefault(label, [0, 0])
        row[0] += 1
        try:
            row[1] += src.stat().st_size
        except OSError as exc:
            print(
                f"  warning: could not read size of {src.name}: {exc}",
                file=sys.stderr,
            )
    return [
        (label, count, size)
        for label, (count, size) in sorted(totals.items())
    ]


def print_report_only(folder: Path, moves: list[tuple[Path, Path]]) -> None:
    """Print the --report-only summary: counts/sizes per destination.

    Nothing is moved or copied and no undo log is written; this is
    the whole output of a --report-only run (after the usual option
    header lines).
    """
    print("REPORT ONLY — no files will be moved or copied, "
          "and no undo log will be written.")
    rows = report_rows(folder, moves)
    total_count = 0
    total_size = 0
    for label, count, size in rows:
        print(f"  {label}: {count} file(s), {format_size(size)}")
        total_count += count
        total_size += size
    print(f"\nTotal: {total_count} file(s), {format_size(total_size)} "
          f"in {len(rows)} destination folder(s).")


def _relative_posix(path: Path, folder: Path) -> str:
    """``path`` relative to ``folder`` in posix form, for reports."""
    try:
        return path.relative_to(folder).as_posix()
    except ValueError:
        return str(path)


def _move_dicts(
    moves: list[tuple[Path, Path]], folder: Path
) -> list[dict[str, str]]:
    return [
        {
            "source": _relative_posix(src, folder),
            "destination": _relative_posix(dest, folder),
        }
        for src, dest in moves
    ]


def build_json_report(
    *,
    folder: Path,
    mode: str,
    action: str,
    sort: str,
    options: dict,
    planned: list[tuple[Path, Path]],
    moved: list[tuple[Path, Path]],
    copied: list[tuple[Path, Path]],
    skipped: list[dict],
    renamed: list[tuple[Path, Path]],
    failed: list[dict],
    destinations: list[tuple[str, int, int]],
    removed_directories: list[Path],
    would_remove_directories: list[Path],
    undo_log: str | None,
    undo_log_error: str | None = None,
) -> dict:
    """The --report-json document for one organize run.

    ``mode`` is "dry-run", "apply" or "report-only"; ``action`` is
    "move" or "copy". ``planned`` is every move/copy the plan made,
    ``moved``/``copied`` the ones that actually happened (empty in
    dry-run and report-only), ``renamed`` the collision renames
    among the planned (dry-run/report-only) or successful (apply)
    moves, ``skipped`` the per-file skip events recorded during
    collection and planning (each with a "reason"), and ``failed``
    the moves/copies that were attempted and failed, with the
    error. Paths are relative to ``folder``, posix form. The
    document is plain JSON data; print_json_report serializes it.
    """
    report: dict[str, object] = {
        "version": __version__,
        "folder": str(folder.resolve()),
        "mode": mode,
        "action": action,
        "sort": sort,
        "options": options,
        "counts": {
            "planned": len(planned),
            "moved": len(moved),
            "copied": len(copied),
            "skipped": len(skipped),
            "renamed": len(renamed),
            "failed": len(failed),
        },
        "planned": _move_dicts(planned, folder),
        "moved": _move_dicts(moved, folder),
        "copied": _move_dicts(copied, folder),
        "renamed": _move_dicts(renamed, folder),
        "skipped": skipped,
        "failed": failed,
        "destinations": [
            {"folder": label, "files": count, "bytes": size}
            for label, count, size in destinations
        ],
        "removed_directories": [
            _relative_posix(d, folder)
            for d in sorted(removed_directories)
        ],
        "would_remove_directories": [
            _relative_posix(d, folder)
            for d in sorted(would_remove_directories)
        ],
        "undo_log": undo_log,
    }
    if undo_log_error is not None:
        report["undo_log_error"] = undo_log_error
    return report


def print_json_report(report: dict) -> None:
    """Print the --report-json document: stdout is only this JSON.

    json.dumps escapes quotes, newlines and non-ASCII (including
    surrogateescape characters from non-UTF-8 file names), so the
    output is valid JSON whatever the file names contain, and
    json.loads recovers the exact names.
    """
    print(json.dumps(report, indent=2))


def files_identical(a: Path, b: Path) -> bool:
    """True if both are regular files (not symlinks) with identical bytes.

    Used by --copy: re-running a copy organize must not pile up
    photo-1.jpg, photo-2.jpg, ... duplicates of a file that is already
    copied. Size is checked first; content is compared by SHA-256.
    Any read error counts as "not identical" — the copy attempt itself
    will then surface the real error per file.
    """
    try:
        if a.is_symlink() or b.is_symlink():
            return False
        if not a.is_file() or not b.is_file():
            return False
        if a.stat().st_size != b.stat().st_size:
            return False
        def digest(path: Path) -> bytes:
            h = hashlib.sha256()
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            return h.digest()
        return digest(a) == digest(b)
    except OSError:
        return False


def identical_destination(
    src: Path, intended: Path, claimed_by: dict[Path, Path],
    existing_siblings: list[Path],
) -> Path | None:
    """Destination already holding a byte-identical copy of ``src``.

    For --dedupe-names: checks the intended destination name, its
    numeric-suffix variants (photo-1.jpg, photo-2.jpg, ... — the
    names the no-overwrite rule would have used), destinations
    claimed earlier in this run under those names (compared against
    the claiming source, which has not moved yet), and files with
    those names already sitting in the destination folder
    (``existing_siblings``, listed once per folder by the caller).
    Returns the destination path holding the identical content, or
    None. The source itself never counts as its own duplicate, and
    anything unreadable or not a regular file counts as "not
    identical" (see files_identical), so the normal move/suffix
    path then surfaces any real error.
    """
    pattern = re.compile(
        re.escape(intended.stem) + r"(?:-\d+)?" + re.escape(intended.suffix)
        + r"\Z"
    )

    def suffix_number(path: Path) -> int:
        match = re.search(r"-(\d+)" + re.escape(intended.suffix) + r"\Z",
                          path.name)
        return int(match.group(1)) if match else 0

    candidates: list[tuple[Path, Path]] = []  # (destination, compare-against)
    for dest, claimer in claimed_by.items():
        if dest.parent == intended.parent and pattern.match(dest.name):
            candidates.append((dest, claimer))
    for sibling in existing_siblings:
        if pattern.match(sibling.name):
            candidates.append((sibling, sibling))
    # Intended name first, then -1, -2, ...; a claimed destination
    # and an on-disk file cannot share a name the run claimed, but
    # dedupe by destination anyway so nothing is hashed twice.
    seen: set[Path] = set()
    ordered: list[tuple[Path, Path]] = []
    for dest, compare in sorted(
            candidates, key=lambda item: (suffix_number(item[0]), item[0].name)):
        if dest not in seen:
            seen.add(dest)
            ordered.append((dest, compare))
    try:
        src_resolved = src.resolve()
    except OSError:
        src_resolved = src
    for dest, compare in ordered:
        try:
            if compare.resolve() == src_resolved:
                continue
        except OSError:
            pass
        if files_identical(src, compare):
            return dest
    return None


def plan_moves(
    folder: Path, files: list[Path], by_date: bool = False, flatten: bool = False,
    by_extension: bool = False, by_size: bool = False,
    by_type_date: bool = False, by_owner: bool = False,
    by_permission: bool = False, by_mime: bool = False,
    rename_pattern: str | None = None, copy: bool = False,
    dedupe_names: bool = False, by_content_hash: bool = False,
    events: list[dict] | None = None,
) -> tuple[list[tuple[Path, Path]], list[tuple[Path, Path]]]:
    """Map each source file to its destination, applying the no-overwrite rule.

    Returns (moves, collision_renames): ``moves`` is every planned
    (source, destination) pair, and ``collision_renames`` is the subset
    whose destination name was changed by the no-overwrite rule
    (photo.jpg -> photo-1.jpg) because a file with that name already
    sat in the destination folder. A --rename-pattern rename on its own
    is NOT a collision rename — the report is only about overwriting.

    Category mode (default): <folder>/<category>/<name>.
    --by-date mode: <folder>/YYYY/MM/<name>, from the file's mtime.
    --by-type-date mode: <folder>/<category>/YYYY/MM/<name> — category
    first, then year/month of the mtime.
    --by-size mode: <folder>/<bucket>/<name>, from the file's size
    (tiny/small/medium/large).
    --by-owner mode: <folder>/<owner>/<name>, from the file's owner
    uid (username, else the uid as a string; see owner_folder).
    --by-permission mode: <folder>/<class>/<name>, from the file's
    permission bits (private/executable/read-only/writable; see
    permission_folder_for_mode).
    --by-mime mode: <folder>/<type>/<subtype>/<name>, from the MIME
    type looked up by extension (image/jpeg/, text/plain/, ...;
    unknown/unknown/ when the extension has no known type; see
    mime_type_for). Contents are not inspected.
    With ``dedupe_names=True`` a file whose destination name (or a
    numeric-suffix variant of it) already holds byte-identical
    content is skipped with a note instead of creating another
    suffixed duplicate; the source is left where it is and is not
    in the returned moves (see identical_destination).
    --by-content-hash mode: <folder>/<prefix>/<name>, where <prefix>
    is the first two hex characters of the file's SHA-256 (see
    content_hash_prefix). An empty file, or one whose contents
    cannot be read, is skipped with a warning.
    --flatten mode: <folder>/<name> — every file goes to the top level.
    --by-extension adds one level inside the destination folder:
    <folder>/<category>/<ext>/<name> (or <folder>/YYYY/MM/<ext>/<name>
    with --by-date, <folder>/<category>/YYYY/MM/<ext>/<name> with
    --by-type-date); files with no extension go to "no-extension".
    --rename-pattern renames each file while it is organized (see
    apply_rename_pattern): {counter} counts 1-based per destination
    folder, so two files landing in the same folder get different
    counters, while the same counter restarts in another folder.
    Files whose mtime cannot be read are skipped with a warning. That
    includes timestamps datetime cannot represent at all (e.g. an
    out-of-range mtime from a bad clock or a copied filesystem, which
    raises ValueError/OverflowError from fromtimestamp, not OSError):
    one weird timestamp must not abort the whole run with a traceback.
    Files whose size cannot be read are skipped the same way.
    Raises ValueError when --rename-pattern would produce an empty file
    name for some file — the whole run is refused (exit 2 in main)
    before anything moves. With ``copy=True`` a file whose intended
    destination already holds an identical copy is skipped with a
    note (see files_identical), so re-running --copy is a no-op.
    When ``events`` is a list (--report-json), every file skipped
    here is recorded there as {"source", "reason", ...} and the
    dedupe/copy skip notes are recorded instead of printed, so
    stdout stays a single JSON document; warnings still go to
    stderr either way.
    """
    moves: list[tuple[Path, Path]] = []
    collision_renames: list[tuple[Path, Path]] = []
    # Track destinations claimed within this run, so two sources with the
    # same name landing in the same category don't collide with each other.
    claimed: set[Path] = set()
    claimed_by: dict[Path, Path] = {}
    # Per-destination-folder counters for the {counter} placeholder.
    counters: dict[Path, int] = {}
    # Destination-folder listings for --dedupe-names, taken once per
    # folder (the pre-run state; this run's own claims are checked
    # separately via claimed_by).
    sibling_cache: dict[Path, list[Path]] = {}
    pattern_fields = (
        rename_pattern_fields(rename_pattern) if rename_pattern is not None else []
    )
    needs_date = "date" in pattern_fields

    def record_skip(src: Path, reason: str,
                    detail: str | None = None,
                    existing: Path | None = None) -> None:
        if events is not None:
            event: dict[str, str] = {
                "source": _relative_posix(src, folder),
                "reason": reason,
            }
            if detail is not None:
                event["detail"] = detail
            if existing is not None:
                event["existing"] = _relative_posix(existing, folder)
            events.append(event)

    for src in files:
        if flatten:
            dest_dir = folder
        elif by_type_date:
            try:
                year, month = date_parts(src)
            except (OSError, ValueError, OverflowError) as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read modification time: {exc}",
                    file=sys.stderr,
                )
                record_skip(src, "unreadable-mtime", str(exc))
                continue
            dest_dir = folder / category_for(src) / year / month
        elif by_date:
            try:
                year, month = date_parts(src)
            except (OSError, ValueError, OverflowError) as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read modification time: {exc}",
                    file=sys.stderr,
                )
                record_skip(src, "unreadable-mtime", str(exc))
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
                record_skip(src, "unreadable-size", str(exc))
                continue
            dest_dir = folder / bucket
        elif by_owner:
            try:
                owner = owner_folder(src)
            except OSError as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read file owner: {exc}",
                    file=sys.stderr,
                )
                record_skip(src, "unreadable-owner", str(exc))
                continue
            dest_dir = folder / owner
        elif by_permission:
            try:
                perm_class = permission_folder(src)
            except OSError as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read file permissions: {exc}",
                    file=sys.stderr,
                )
                record_skip(src, "unreadable-permission", str(exc))
                continue
            dest_dir = folder / perm_class
        elif by_mime:
            mime_main, mime_sub = mime_folder_parts(src)
            dest_dir = folder / mime_main / mime_sub
        elif by_content_hash:
            try:
                prefix = content_hash_prefix(src)
            except OSError as exc:
                print(
                    f"  warning: skipping {src.name} — "
                    f"could not read file contents: {exc}",
                    file=sys.stderr,
                )
                record_skip(src, "unreadable-content", str(exc))
                continue
            if prefix is None:
                print(
                    f"  warning: skipping {src.name} — "
                    f"empty file, nothing to hash",
                    file=sys.stderr,
                )
                record_skip(src, "empty-file")
                continue
            dest_dir = folder / prefix
        else:
            dest_dir = folder / category_for(src)
        if by_extension and not flatten:
            dest_dir = dest_dir / extension_folder(src)
        new_name = src.name
        if rename_pattern is not None:
            counters[dest_dir] = counters.get(dest_dir, 0) + 1
            date_str: str | None = None
            if needs_date:
                try:
                    date_str = datetime.fromtimestamp(
                        src.stat().st_mtime
                    ).strftime("%Y-%m-%d")
                except (OSError, ValueError, OverflowError) as exc:
                    print(
                        f"  warning: skipping {src.name} — "
                        f"could not read modification time: {exc}",
                        file=sys.stderr,
                    )
                    counters[dest_dir] -= 1
                    record_skip(src, "unreadable-mtime", str(exc))
                    continue
            new_name = apply_rename_pattern(
                rename_pattern, src, counters[dest_dir], date_str
            )
        intended = dest_dir / new_name
        if dedupe_names:
            if dest_dir not in sibling_cache:
                try:
                    sibling_cache[dest_dir] = list(dest_dir.iterdir())
                except OSError:
                    sibling_cache[dest_dir] = []
            duplicate = identical_destination(
                src, intended, claimed_by, sibling_cache[dest_dir])
            if duplicate is not None:
                record_skip(src, "identical-duplicate",
                            existing=duplicate)
                if events is None:
                    print(f"  note: skipping {src.relative_to(folder)} — "
                          f"an identical duplicate already exists at "
                          f"{duplicate.relative_to(folder)} "
                          f"(--dedupe-names); source left where it is")
                continue
        if copy and (
            files_identical(src, intended)
            or (intended in claimed_by and files_identical(src, claimed_by[intended]))
        ):
            # --copy re-run: an identical copy already sits at the
            # destination (or an identical source earlier in this run
            # claimed it). Copying again would only create a suffixed
            # duplicate, so skip — the original stays, the existing
            # copy stays, and nothing is recorded in the undo log.
            record_skip(src, "identical-copy", existing=intended)
            if events is None:
                print(f"  note: skipping {src.name} — an identical copy "
                      f"already exists at {intended.relative_to(folder)}")
            continue
        dest = unique_destination(intended, taken=claimed)
        if dest != intended:
            collision_renames.append((src, dest))
        claimed.add(dest)
        claimed_by[dest] = src
        moves.append((src, dest))
    return moves, collision_renames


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


def write_undo_log(
    log_path: Path, moves: list[tuple[Path, Path]], action: str = "move"
) -> None:
    """Record successful moves/copies so a later --undo can reverse them.

    Paths are stored absolute, so the log still works if the tool is run
    from a different working directory. Only operations that actually
    happened are recorded; failed ones are left out.

    ``action`` is "move" (default) or "copy" (--copy mode) and is
    recorded per entry, because undo means opposite things for the two:
    a move is reversed by moving the file back, while a copy is
    reversed by DELETING the copy — the original never left, so moving
    the copy back would overwrite it. Copy entries also record the
    copy's size and mtime_ns as written, so --undo can refuse to delete
    a copy that has been modified since it was made.
    """
    entries = []
    for src, dest in moves:
        entry: dict[str, object] = {
            "from": str(src.resolve()),
            "to": str(dest.resolve()),
            "action": action,
        }
        if action == "copy":
            try:
                st = dest.stat()
            except OSError:
                pass
            else:
                entry["size"] = st.st_size
                entry["mtime_ns"] = st.st_mtime_ns
        entries.append(entry)
    payload = {
        "created": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "moves": entries,
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_undo_log(log_path: Path) -> list[dict]:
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
            # Logs written before --copy existed have no "action";
            # those entries are moves. Anything else is malformed —
            # guessing here could delete a file undo should move back.
            or entry.get("action", "move") not in ("move", "copy")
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
    removed_copies = 0
    skipped = 0
    remaining: list[dict] = []
    for entry in reversed(moves):
        original = Path(entry["from"])
        current = Path(entry["to"])
        if entry.get("action", "move") == "copy":
            # Undoing a copy DELETES the copy; the original is never
            # touched (moving the copy back would overwrite it). The
            # copy is only deleted when it is provably still the copy
            # this tool made: a regular file, unmodified since the
            # --copy run, with the original still in place. Otherwise
            # the entry is skipped and kept for a later retry — in
            # particular, if the original has since been deleted, the
            # copy may be the only remaining version and must not be
            # deleted.
            problem = None
            if current.is_symlink() or (current.exists() and not current.is_file()):
                problem = "it is no longer a regular file"
            elif not current.exists():
                problem = f"no longer at {current} (moved or deleted since)"
            elif original.is_symlink() or not original.is_file():
                problem = (
                    f"the original {original} is gone, so the copy may "
                    f"be the only remaining version"
                )
            else:
                try:
                    st = current.stat()
                except OSError as exc:
                    problem = f"could not stat the copy: {exc}"
                else:
                    if (
                        entry.get("size") not in (None, st.st_size)
                        or entry.get("mtime_ns") not in (None, st.st_mtime_ns)
                    ):
                        problem = "the copy has been modified since it was made"
            if problem is not None:
                print(
                    f"  warning: skipping copy {current} — {problem}; "
                    f"not deleting it",
                    file=sys.stderr,
                )
                skipped += 1
                remaining.append(entry)
                continue
            try:
                current.unlink()
            except OSError as exc:
                print(f"error: could not delete copy {current}: {exc}", file=sys.stderr)
                skipped += 1
                remaining.append(entry)
                continue
            print(f"  removed copy {current} (original kept: {original})")
            removed_copies += 1
            restored += 1
            continue
        if not os.path.lexists(current):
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
        if current.is_symlink() or not current.is_file():
            # Only regular files are ever moved by an --apply run, so
            # a directory or symlink now sitting at the destination
            # is not the moved file — it replaced it afterwards.
            # Restoring it would move that directory/symlink (and
            # everything in it) to the original location and report
            # success, deleting the log. Skip and keep the entry,
            # like the --copy undo guard above.
            print(
                f"  warning: skipping {original.name} — "
                f"{current} is no longer a regular file "
                f"(replaced since the organize run); not restoring it",
                file=sys.stderr,
            )
            skipped += 1
            remaining.append(entry)
            continue
        if os.path.lexists(original):
            # lexists, not exists: a broken symlink now sitting at the
            # original location still occupies the name, and exists()
            # is False for it — the restore used to move the file
            # straight over it, destroying the symlink. It blocks the
            # restore like any other file there.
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
            if (
                original.is_dir()
                and not original.is_symlink()
                and current.is_relative_to(original)
            ):
                # Self-blocker restore: a file called "other" was
                # organized to other/other, so the directory now
                # sitting at its original path contains the file
                # itself and can never be rmdir'd empty. Stage the
                # file aside, remove the directory, then put the
                # file back under its original name. If the
                # directory holds other files too, rmdir fails:
                # put the staged file back and fall through to the
                # usual "already exists" skip (a later --undo retry
                # succeeds once the other entries are restored).
                staging = unique_destination(
                    original.parent / ".organize-staging-undo"
                )
                try:
                    shutil.move(str(current), str(staging))
                    original.rmdir()
                    shutil.move(str(staging), str(original))
                except OSError:
                    if os.path.lexists(staging) and not os.path.lexists(current):
                        try:
                            shutil.move(str(staging), str(current))
                        except OSError:
                            print(
                                f"error: could not restore staged file "
                                f"{staging} -> {current}; "
                                f"the file is left at {staging}",
                                file=sys.stderr,
                            )
                else:
                    print(f"  {current.name}  ->  {original}")
                    restored += 1
                    continue
            if original.is_dir() and not original.is_symlink():
                try:
                    original.rmdir()
                except OSError:
                    pass
            if os.path.lexists(original):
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
    if removed_copies:
        print(
            f"\n{restored} entr(ies) undone "
            f"({removed_copies} copy/copies removed, originals kept). "
            f"Undo log removed."
        )
    else:
        print(f"\n{restored} file(s) restored. Undo log removed.")
    return 0


def watch_loop(
    folder: Path,
    interval: float,
    organize_once,
    max_cycles: int | None = None,
    sleep=time.sleep,
) -> int:
    """Poll ``organize_once`` every ``interval`` seconds (--watch).

    Each cycle is a complete organize run with the chosen options,
    so new files are filed as they appear and every cycle that
    moves files writes the usual undo log (--undo afterwards
    reverses the most recent such cycle). The watch cannot loop on
    its own output: destination folders and the undo log are
    skipped by collection exactly as in a normal re-run, so a
    cycle with nothing new moves nothing. Ctrl-C (during the sleep
    or a cycle) stops cleanly with exit 0. ``max_cycles`` bounds
    the loop for tests; the CLI leaves it None (watch forever).
    Returns the last cycle's exit code when bounded, else 0 — a
    cycle that partially failed does not stop the watch; the
    failed files are retried on the next poll.
    """
    print(f"Watching {folder} — organizing new files every "
          f"{interval:g} second(s). Press Ctrl-C to stop.")
    code = 0
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            code = organize_once()
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            sleep(interval)
    except KeyboardInterrupt:
        print("\nWatch stopped.")
        return 0
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="organize.py",
        description=(
            "Sort a folder's files into subfolders by type "
            "(or, with --by-date, by year/month of modification date; "
            "or, with --by-type-date, by type then year/month; "
            "or, with --by-size, by file size into tiny/small/medium/large; "
            "or, with --by-owner, by file owner; "
            "or, with --by-permission, by permission class "
            "(private/executable/read-only/writable); "
            "or, with --by-mime, by MIME type "
            "(image/jpeg, text/plain, ...); "
            "or, with --by-content-hash, by the first two hex "
            "characters of the file's SHA-256; "
            "or, with --flatten, pull files out of subfolders to the "
            "top level). With --report-only, print counts/sizes per "
            "destination folder and move nothing. With "
            "--report-json, print the run report as one JSON "
            "document on stdout instead of human text. "
            "With --rename-pattern, rename each file while "
            "it is organized ({name}, {ext}, {date}, {counter}). "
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
        "--copy",
        action="store_true",
        help="copy files into the destination folders instead of moving "
             "them (originals stay where they are); --undo then deletes "
             "the copies it made, never the originals; cannot be "
             "combined with --flatten or --undo",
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
        "--max-depth",
        type=int,
        default=None,
        metavar="N",
        help="limit traversal depth, find(1)-style: depth 1 is files "
             "directly in the folder, depth 2 adds immediate "
             "subfolders, and so on; files deeper than N are left "
             "alone. Activates limited recursion on its own "
             "(--recursive is not required); with --flatten it limits "
             "how deep the flatten reaches. N must be an integer >= 1",
    )
    parser.add_argument(
        "--by-date",
        action="store_true",
        help="sort by modification date into YYYY/MM folders instead of by type",
    )
    parser.add_argument(
        "--by-type-date",
        action="store_true",
        help="sort by type, then by modification date: "
             "<category>/YYYY/MM/<name> (e.g. images/2024/03/photo.jpg); "
             "composes with --by-extension (<category>/YYYY/MM/<ext>/), "
             "--recursive, --copy and the filters; cannot be combined "
             "with --by-date, --by-size or --flatten",
    )
    parser.add_argument(
        "--by-size",
        action="store_true",
        help="sort by file size into tiny/ (<100 KiB), small/ (<1 MiB), "
             "medium/ (<10 MiB) or large/ (10 MiB and up) folders instead "
             "of by type; cannot be combined with --by-date or --flatten",
    )
    parser.add_argument(
        "--by-owner",
        action="store_true",
        help="sort by file owner into <owner>/ folders (the username "
             "for the file's uid, else the numeric uid); composes "
             "with --by-extension (<owner>/<ext>/), --recursive, "
             "--copy and the filters; cannot be combined with "
             "--by-date, --by-type-date, --by-size, --by-mime or --flatten",
    )
    parser.add_argument(
        "--by-permission",
        action="store_true",
        help="sort by permission bits into private/ (no group/other "
             "permission, e.g. 0600), executable/ (any execute bit, "
             "e.g. 0755), read-only/ (no write bit, e.g. 0444) or "
             "writable/ (everything else, e.g. 0644) folders, checked "
             "in that order; composes with --by-extension "
             "(<class>/<ext>/), --recursive, --copy and the filters; "
             "cannot be combined with --by-date, --by-type-date, "
             "--by-size, --by-owner, --by-mime or --flatten",
    )
    parser.add_argument(
        "--by-mime",
        action="store_true",
        help="sort by MIME type into <type>/<subtype>/ folders "
             "(image/jpeg/, text/plain/, application/pdf/; "
             "unknown/unknown/ for an extension with no known type), "
             "looked up from the extension — contents are not "
             "inspected; composes with --by-extension "
             "(<type>/<subtype>/<ext>/), --recursive, --copy and "
             "the filters; cannot be combined with --by-date, "
             "--by-type-date, --by-size, --by-owner, "
             "--by-permission or --flatten",
    )
    parser.add_argument(
        "--by-content-hash",
        action="store_true",
        help="sort by file contents into <prefix>/ folders, where "
             "<prefix> is the first two hex characters of the "
             "file's SHA-256 (e.g. 2c/); identical contents land "
             "together; empty files and files whose contents "
             "cannot be read are skipped with a warning; composes "
             "with --by-extension (<prefix>/<ext>/), --recursive, "
             "--copy and the filters; cannot be combined with "
             "--by-date, --by-type-date, --by-size, --by-owner, "
             "--by-permission, --by-mime or --flatten",
    )
    parser.add_argument(
        "--dedupe-names",
        action="store_true",
        help="when a destination name (or a numeric-suffix variant "
             "of it, photo-1.jpg) already holds a byte-identical "
             "file, skip the incoming file with a note instead of "
             "creating another suffixed duplicate; the skipped "
             "source is left where it is and not logged; "
             "different content still gets the numeric suffix; "
             "composes with every sort mode, --flatten, "
             "--rename-pattern, --copy and --report-only; "
             "ignored with --undo",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="keep organizing: poll the folder and file new files as "
             "they appear, until Ctrl-C (clean exit 0); requires "
             "--apply; cannot be combined with --undo, "
             "--report-only or --copy",
    )
    parser.add_argument(
        "--watch-interval",
        type=float,
        default=None,
        metavar="SECONDS",
        help="seconds between --watch polls (default: 2); must be a "
             "positive number; only valid with --watch",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="print a summary only: file counts and total sizes per "
             "destination folder under the chosen sort mode and "
             "filters; moves and copies nothing and writes no undo "
             "log; cannot be combined with --apply, --copy or --undo",
    )
    parser.add_argument(
        "--report-json",
        action="store_true",
        help="print the run report as exactly one JSON document "
             "on stdout (mode, action, sort, options, counts, "
             "planned/moved/copied/renamed/skipped/failed lists, "
             "destination totals, undo-log path) instead of human "
             "text; warnings still go to stderr; composes with "
             "dry-run, --apply, --copy, --report-only and every "
             "sort mode; cannot be combined with --undo or --watch",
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
        "--rename-pattern",
        default=None,
        metavar="PATTERN",
        help=(
            "rename each file while organizing, e.g. "
            '"{date}_{name}{ext}": {name} is the file stem, {ext} the '
            "suffix including the dot, {date} the mtime as YYYY-MM-DD, "
            "{counter} a 1-based counter per destination folder, "
            "zero-padded to 3 digits; must not contain a path separator"
        ),
    )
    parser.add_argument(
        "--min-size",
        default=None,
        metavar="SIZE",
        help=(
            "only organize files at or above this size, e.g. 10KB, 1MB "
            "or 500 (bytes); suffixes B, K/KB, M/MB, G/GB, T/TB are "
            "1024-based, decimals allowed (1.5MB); smaller files are "
            "left alone"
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

    if args.max_depth is not None and args.max_depth < 1:
        print("error: --max-depth must be an integer >= 1 "
              "(depth 1 = files directly in the folder)",
              file=sys.stderr)
        return 2

    if args.watch_interval is not None:
        if not args.watch:
            print("error: --watch-interval only makes sense with "
                  "--watch", file=sys.stderr)
            return 2
        if not math.isfinite(args.watch_interval) or args.watch_interval <= 0:
            print("error: --watch-interval must be a positive number "
                  "of seconds", file=sys.stderr)
            return 2
    if args.watch:
        if args.undo:
            print("error: --watch and --undo cannot be combined "
                  "(--undo reverses one logged run; stop the watch "
                  "first, then --undo)", file=sys.stderr)
            return 2
        if args.report_json:
            print("error: --watch and --report-json cannot be combined "
                  "(each poll would print another JSON document, so "
                  "stdout would not be one valid document)",
                  file=sys.stderr)
            return 2
        if args.report_only:
            print("error: --watch and --report-only cannot be combined "
                  "(--report-only prints one summary and moves "
                  "nothing)", file=sys.stderr)
            return 2
        if args.copy:
            print("error: --watch and --copy cannot be combined "
                  "(--copy originals never leave, so every poll "
                  "would re-check the same files)", file=sys.stderr)
            return 2
        if not args.apply:
            print("error: --watch requires --apply (without it, "
                  "watching would just re-print the same dry-run "
                  "plan forever)", file=sys.stderr)
            return 2

    if args.undo:
        if args.apply:
            print("error: --undo and --apply cannot be combined", file=sys.stderr)
            return 2
        if args.report_json:
            print("error: --undo and --report-json cannot be combined "
                  "(--report-json reports an organize run; it does "
                  "not undo one)", file=sys.stderr)
            return 2
        if args.report_only:
            print("error: --undo and --report-only cannot be combined "
                  "(--report-only only summarizes an organize run; "
                  "it does not undo one)", file=sys.stderr)
            return 2
        if args.copy:
            # Whether a run copied or moved is recorded in the undo
            # log itself; --copy here could only mislead (it does not
            # select which entries to undo).
            print("error: --undo and --copy cannot be combined "
                  "(the undo log records whether the run copied or moved)",
                  file=sys.stderr)
            return 2
        # --max-depth is ignored with --undo, like the filters below
        # (an invalid value above is still a usage error).
        # --dedupe-names is ignored with --undo too: a skipped
        # duplicate was never logged, so there is nothing to undo
        # for it. Sort-mode flags (--by-mime included) are likewise
        # ignored — the log records the real paths.
        # --only-images / --only-docs are ignored with --undo: undo
        # reverses whatever the log records, and a filtered run's log
        # only ever held the filtered moves.
        return do_undo(log_path)

    if args.report_only and args.apply:
        print("error: --report-only and --apply cannot be combined "
              "(--report-only moves nothing; drop --apply for the "
              "summary, or drop --report-only to move files)",
              file=sys.stderr)
        return 2
    if args.report_only and args.copy:
        print("error: --report-only and --copy cannot be combined "
              "(--report-only copies nothing)", file=sys.stderr)
        return 2
    if args.by_owner and args.by_date:
        print("error: --by-owner and --by-date cannot be combined "
              "(both choose how files are sorted)", file=sys.stderr)
        return 2
    if args.by_owner and args.by_type_date:
        print("error: --by-owner and --by-type-date cannot be combined "
              "(both choose how files are sorted)", file=sys.stderr)
        return 2
    if args.by_owner and args.by_size:
        print("error: --by-owner and --by-size cannot be combined "
              "(both choose how files are sorted)", file=sys.stderr)
        return 2
    if args.by_owner and args.flatten:
        print("error: --by-owner and --flatten cannot be combined "
              "(--flatten pulls files to the top level, leaving no "
              "owner folder to sort into)", file=sys.stderr)
        return 2
    for flag, chosen in (
        ("--by-date", args.by_date),
        ("--by-type-date", args.by_type_date),
        ("--by-size", args.by_size),
        ("--by-owner", args.by_owner),
        ("--flatten", args.flatten),
    ):
        if args.by_permission and chosen:
            print(f"error: --by-permission and {flag} cannot be "
                  f"combined (both choose how files are sorted)"
                  if flag != "--flatten" else
                  "error: --by-permission and --flatten cannot be "
                  "combined (--flatten pulls files to the top level, "
                  "leaving no permission folder to sort into)",
                  file=sys.stderr)
            return 2
    for flag, chosen in (
        ("--by-date", args.by_date),
        ("--by-type-date", args.by_type_date),
        ("--by-size", args.by_size),
        ("--by-owner", args.by_owner),
        ("--by-permission", args.by_permission),
        ("--flatten", args.flatten),
    ):
        if args.by_mime and chosen:
            print(f"error: --by-mime and {flag} cannot be "
                  f"combined (both choose how files are sorted)"
                  if flag != "--flatten" else
                  "error: --by-mime and --flatten cannot be "
                  "combined (--flatten pulls files to the top level, "
                  "leaving no MIME folder to sort into)",
                  file=sys.stderr)
            return 2
    if args.copy and args.flatten:
        # Flattening's point is emptying subfolders and removing them;
        # copying to the top level empties nothing, and removing the
        # "emptied" directories would delete the originals --copy
        # promised to keep. Refuse the combination outright.
        print("error: --copy and --flatten cannot be combined "
              "(--flatten empties and removes subfolders, which would "
              "delete the originals --copy keeps)", file=sys.stderr)
        return 2
    if args.flatten and args.by_date:
        print("error: --flatten and --by-date cannot be combined", file=sys.stderr)
        return 2
    if args.by_type_date and args.by_date:
        print("error: --by-type-date and --by-date cannot be combined "
              "(--by-type-date already sorts by date, inside each "
              "category folder)", file=sys.stderr)
        return 2
    if args.by_type_date and args.by_size:
        print("error: --by-type-date and --by-size cannot be combined "
              "(both choose how files are sorted)", file=sys.stderr)
        return 2
    if args.by_type_date and args.flatten:
        print("error: --by-type-date and --flatten cannot be combined "
              "(--flatten pulls files to the top level, leaving no "
              "category folder to sort into)", file=sys.stderr)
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
    for flag, chosen in (
        ("--by-date", args.by_date),
        ("--by-type-date", args.by_type_date),
        ("--by-size", args.by_size),
        ("--by-owner", args.by_owner),
        ("--by-permission", args.by_permission),
        ("--by-mime", args.by_mime),
        ("--flatten", args.flatten),
    ):
        if args.by_content_hash and chosen:
            print(f"error: --by-content-hash and {flag} cannot be "
                  f"combined (both choose how files are sorted)"
                  if flag != "--flatten" else
                  "error: --by-content-hash and --flatten cannot be "
                  "combined (--flatten pulls files to the top level, "
                  "leaving no hash folder to sort into)",
                  file=sys.stderr)
            return 2
    if args.by_mime and not args.report_json:
        print("Sort by MIME type: <type>/<subtype>/ folders "
              "(image/jpeg/, text/plain/, ...; unknown/unknown/ "
              "when the extension has no known type).")

    if args.dedupe_names and not args.report_json:
        print("Dedupe names: a file whose destination name already "
              "holds byte-identical content is skipped instead of "
              "creating a suffixed duplicate.")

    if args.rename_pattern is not None:
        try:
            validate_rename_pattern(args.rename_pattern)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    min_size: int | None = None
    if args.min_size is not None:
        try:
            min_size = parse_size(args.min_size)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.watch:
        interval = (
            args.watch_interval if args.watch_interval is not None else 2.0)
        return watch_loop(
            folder, interval,
            lambda: _organize_once(
                args, folder, log_path, min_size, quiet_empty=True),
        )
    return _organize_once(args, folder, log_path, min_size)


def _organize_once(
    args: argparse.Namespace, folder: Path, log_path: Path,
    min_size: int | None, quiet_empty: bool = False,
) -> int:
    """One organize run with already-validated options (see main).

    ``quiet_empty`` (--watch polls) suppresses the "Nothing to
    organize" line so an idle watch does not spam it every poll.
    With --report-json, stdout is exactly one JSON document (see
    build_json_report): every human header/note below is suppressed
    and skip events are recorded instead of printed.
    """
    report_json = args.report_json
    events: list[dict] | None = [] if report_json else None
    if args.flatten:
        sort = "flatten"
    elif args.by_content_hash:
        sort = "by-content-hash"
    elif args.by_mime:
        sort = "by-mime"
    elif args.by_permission:
        sort = "by-permission"
    elif args.by_owner:
        sort = "by-owner"
    elif args.by_type_date:
        sort = "by-type-date"
    elif args.by_size:
        sort = "by-size"
    elif args.by_date:
        sort = "by-date"
    else:
        sort = "category"
    options = {
        "by_extension": args.by_extension,
        "recursive": args.recursive,
        "flatten": args.flatten,
        "copy": args.copy,
        "dedupe_names": args.dedupe_names,
        "only_images": args.only_images,
        "only_docs": args.only_docs,
        "exclude": list(args.exclude or []),
        "min_size": min_size,
        "max_depth": args.max_depth,
        "rename_pattern": args.rename_pattern,
    }

    def emit_json(mode: str, planned, moved_moves, copied_moves,
                  renamed, failed, destinations, removed_dirs,
                  would_remove_dirs, undo_log,
                  undo_log_error=None) -> None:
        print_json_report(build_json_report(
            folder=folder, mode=mode,
            action="copy" if args.copy else "move",
            sort=sort, options=options, planned=planned,
            moved=moved_moves, copied=copied_moves,
            skipped=events if events is not None else [],
            renamed=renamed, failed=failed,
            destinations=destinations,
            removed_directories=removed_dirs,
            would_remove_directories=would_remove_dirs,
            undo_log=undo_log, undo_log_error=undo_log_error,
        ))

    only_extensions = allowed_extensions(args.only_images, args.only_docs)
    files = collect_files(
        folder,
        args.recursive,
        by_date=args.by_date,
        only_extensions=only_extensions,
        exclude_patterns=args.exclude,
        flatten=args.flatten,
        by_size=args.by_size,
        by_type_date=args.by_type_date,
        skip_paths={log_path.resolve()},
        min_size=min_size,
        max_depth=args.max_depth,
        by_owner=args.by_owner,
        by_permission=args.by_permission,
        by_mime=args.by_mime,
        by_extension=args.by_extension,
        by_content_hash=args.by_content_hash,
        events=events,
    )
    if not files:
        if report_json:
            emit_json(
                "report-only" if args.report_only
                else "apply" if args.apply else "dry-run",
                [], [], [], [], [], [], [], [], None)
            return 0
        if args.report_only:
            print_report_only(folder, [])
            return 0
        if not quiet_empty:
            if args.flatten:
                print(f"Nothing to flatten in {folder}")
            else:
                print(f"Nothing to organize in {folder}")
        return 0

    if args.max_depth is not None and not report_json:
        print(f"Max depth: {args.max_depth} (depth 1 = files directly "
              f"in the folder; deeper files are left alone).")

    if args.exclude and not report_json:
        print(f"Excluding files matching: {', '.join(args.exclude)}")

    if args.copy and not report_json:
        print("Copy mode: files will be copied, originals stay where they are.")

    if args.flatten and not report_json:
        print("Flatten: files in subfolders will be moved to the top level.")

    if args.by_extension and not report_json:
        print("Sort by extension: each destination folder gets one "
              "subfolder per extension.")

    if args.by_type_date and not report_json:
        print("Sort by type, then date: <category>/YYYY/MM/ folders "
              "(category first, then year/month of modification date).")

    if args.by_size and not report_json:
        print("Sort by size: tiny/ (<100 KiB), small/ (<1 MiB), "
              "medium/ (<10 MiB), large/ (10 MiB and up).")

    if args.by_owner and not report_json:
        print("Sort by owner: one folder per file owner "
              "(username, else numeric uid).")

    if args.by_permission and not report_json:
        print("Sort by permission: private/ (no group/other "
              "permission), executable/ (any execute bit), "
              "read-only/ (no write bit), writable/ (everything "
              "else), checked in that order.")

    if args.by_content_hash and not report_json:
        print("Sort by content hash: <prefix>/ folders, where "
              "<prefix> is the first two hex characters of each "
              "file's SHA-256; empty files are skipped.")

    if args.rename_pattern is not None and not report_json:
        print(f"Rename pattern: {args.rename_pattern} "
              "({name}=stem, {ext}=suffix, {date}=mtime YYYY-MM-DD, "
              "{counter}=1-based per destination folder)")

    if only_extensions is not None and not report_json:
        kinds = " and ".join(
            name
            for name, flag in (("images", args.only_images), ("docs", args.only_docs))
            if flag
        )
        print(f"Filter: only {kinds} files will be organized.")

    if min_size is not None and not report_json:
        print(f"Minimum size: {format_size(min_size)} — files smaller "
              f"than this are left alone.")

    try:
        moves, collision_renames = plan_moves(
            folder, files, by_date=args.by_date,
            flatten=args.flatten,
            by_extension=args.by_extension,
            by_size=args.by_size,
            by_type_date=args.by_type_date,
            by_owner=args.by_owner,
            by_permission=args.by_permission,
            by_mime=args.by_mime,
            rename_pattern=args.rename_pattern,
            copy=args.copy,
            dedupe_names=args.dedupe_names,
            by_content_hash=args.by_content_hash,
            events=events,
        )
    except ValueError as exc:
        # --rename-pattern produced an empty file name for some file.
        print(f"error: {exc}", file=sys.stderr)
        return 2

    # Destination totals for --report-json, computed while the
    # sources still sit where the plan found them (after an --apply
    # move, stat()ing a source path would miss the moved file).
    destinations = report_rows(folder, moves) if report_json else []

    if args.report_only:
        # Summary only: no moves, no copies, no undo log — regardless
        # of collisions or blockers the plan noticed.
        if report_json:
            emit_json(
                "report-only", moves, [], [], collision_renames, [],
                destinations, [],
                dirs_emptied_by_moves(
                    folder, [src for src, _ in moves])
                if args.flatten else [],
                None)
            return 0
        print_report_only(folder, moves)
        return 0

    if not args.flatten and not args.copy:
        # (In --copy mode the blocker is copied, not moved away, so it
        # keeps blocking its folder; those copies fail per-file below
        # and the rest still land, exactly like an excluded blocker.)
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
        # error, as before.) Ordering alone is not enough, though: a
        # blocker can block ITSELF — a file literally called "other"
        # is destined for other/other, and mkdir("other") fails while
        # the file itself sits there, so it (and everything else
        # headed for other/) failed every run. Blocker chains had the
        # same shape ("images" -> other/images while "other" ->
        # other/other). So on --apply, top-level blockers are first
        # staged aside to a temporary dotfile name in the same
        # folder, then moved from there to their real destination;
        # the undo log still records original -> destination. In
        # --copy mode there is no staging: the original must stay,
        # so a file and a folder with the same name genuinely cannot
        # coexist and those copies keep failing per-file.
        dest_top_names = {
            dest.relative_to(folder).parts[0] for _src, dest in moves
        }
        moves.sort(key=lambda move: 0 if move[0].name in dest_top_names
                   else 1)
        # Order blocker chains by dependency: "images" -> other/images
        # must run after "other" -> other/other, so the undo log
        # (reversed by --undo) restores them in the opposite order.
        # A move depends on the top-level blocker whose name is its
        # destination's top folder (never on itself — self-blockers
        # are staged aside below). Cycles (a file "2024" headed for
        # 2025/... while "2025" heads for 2024/...) keep their
        # relative order; staging still lets the apply succeed, and
        # --undo then needs a retry for the cyclic entry.
        blocker_index = {
            src.name: index
            for index, (src, _dest) in enumerate(moves)
            if src.parent == folder and src.name in dest_top_names
        }
        dependents: dict[int, list[int]] = {}
        indegree = [0] * len(moves)
        for index, (_src, dest) in enumerate(moves):
            blocker = blocker_index.get(dest.relative_to(folder).parts[0])
            if blocker is not None and blocker != index:
                dependents.setdefault(blocker, []).append(index)
                indegree[index] += 1
        ready = [i for i, degree in enumerate(indegree) if degree == 0]
        heapq.heapify(ready)
        ordered: list[tuple[Path, Path]] = []
        placed = [False] * len(moves)
        while ready:
            index = heapq.heappop(ready)
            placed[index] = True
            ordered.append(moves[index])
            for dependent in dependents.get(index, []):
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    heapq.heappush(ready, dependent)
        ordered.extend(
            move for index, move in enumerate(moves) if not placed[index]
        )
        moves = ordered

    verb = "copied" if args.copy else "moved"
    if not args.apply:
        if report_json:
            emit_json(
                "dry-run", moves, [], [], collision_renames, [],
                destinations, [],
                dirs_emptied_by_moves(
                    folder, [src for src, _ in moves])
                if args.flatten else [],
                None)
            return 0
        print(f"DRY RUN — no files will be {verb}. Use --apply to "
              f"{'copy' if args.copy else 'move'} them.")
        for src, dest in moves:
            print(f"  {src.relative_to(folder)}  ->  {dest.relative_to(folder)}")
        print(f"\n{len(moves)} file(s) would be {verb}.")
        print_rename_report(collision_renames, folder)
        if args.flatten:
            print_empty_dirs_report(
                dirs_emptied_by_moves(folder, [src for src, _ in moves]),
                folder,
                dry_run=True,
            )
        return 0

    # Stage top-level blocker files aside (see above) so their own
    # destination folders can be created. staged maps the original
    # source path to its temporary staging path; the move loop moves
    # from the staging path but logs/prints the original.
    staged: dict[Path, Path] = {}
    if not args.flatten and not args.copy:
        dest_top_names = {
            dest.relative_to(folder).parts[0] for _src, dest in moves
        }
        for index, (src, _dest) in enumerate(moves):
            if src.parent != folder or src.name not in dest_top_names:
                continue
            staging = unique_destination(
                folder / f".organize-staging-{index}",
                taken=set(staged.values()),
            )
            try:
                shutil.move(str(src), str(staging))
            except OSError as exc:
                print(f"warning: could not stage blocker {src} aside: "
                      f"{exc}", file=sys.stderr)
                continue
            staged[src] = staging

    moved = 0
    successful: list[tuple[Path, Path]] = []
    failed: list[dict] = []
    for src, dest in moves:
        actual_src = staged.get(src, src)
        # NOTE: mkdir is inside the try on purpose. A regular file in the
        # target folder can have exactly the name of a destination folder
        # (e.g. a file literally called "images"), and then mkdir raises
        # FileExistsError. That must be a clean per-file error like any
        # other failed move — not an uncaught traceback that aborts the
        # run mid-way and leaves the moves already done without an undo
        # log.
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if args.copy:
                # copy2 preserves metadata (mtime), so a --by-date
                # re-sort of the copies sees the original dates.
                shutil.copy2(str(actual_src), str(dest))
            else:
                shutil.move(str(actual_src), str(dest))
        except OSError as exc:
            print(f"error: could not {'copy' if args.copy else 'move'} "
                  f"{src} -> {dest}: {exc}", file=sys.stderr)
            failed.append({
                "source": _relative_posix(src, folder),
                "destination": _relative_posix(dest, folder),
                "error": str(exc),
            })
            if src in staged:
                # Put a staged blocker back where it came from when
                # that name is still free; if its destination folder
                # was created in the meantime the name is taken by a
                # directory, so say exactly where the file was left
                # instead of silently renaming it.
                staging = staged.pop(src)
                if not os.path.lexists(src):
                    try:
                        shutil.move(str(staging), str(src))
                    except OSError as restore_exc:
                        print(f"error: could not restore staged file "
                              f"{staging} -> {src}: {restore_exc}; "
                              f"the file is left at {staging}",
                              file=sys.stderr)
                else:
                    print(f"error: staged file left at {staging} "
                          f"(its original name {src} is now taken)",
                          file=sys.stderr)
            continue
        staged.pop(src, None)
        if not report_json:
            print(f"  {src.relative_to(folder)}  ->  "
                  f"{dest.relative_to(folder)}")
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

    undo_log_written: str | None = None
    undo_log_error: str | None = None
    if successful:
        try:
            write_undo_log(
                log_path, successful,
                action="copy" if args.copy else "move",
            )
        except OSError as exc:
            print(f"warning: could not write undo log {log_path}: {exc}", file=sys.stderr)
            undo_log_error = str(exc)
        else:
            undo_log_written = str(log_path)
            if not report_json:
                print(f"Undo log written to {log_path}")

    # Only collision renames among the moves that actually happened
    # are reported — a --rename-pattern rename on its own is not a
    # collision, even though it changes the file name.
    moved_set = set(successful)
    successful_renames = [
        move for move in collision_renames if move in moved_set
    ]
    if report_json:
        emit_json(
            "apply", moves,
            [] if args.copy else successful,
            successful if args.copy else [],
            successful_renames, failed, destinations,
            removed_dirs, [], undo_log_written, undo_log_error)
        return 0 if moved == len(moves) else 1
    print(f"\n{moved} of {len(moves)} file(s) {verb}.")
    print_rename_report(successful_renames, folder)
    if args.flatten:
        print_empty_dirs_report(removed_dirs, folder)
    return 0 if moved == len(moves) else 1


if __name__ == "__main__":
    raise SystemExit(main())
