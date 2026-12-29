#!/usr/bin/env python3
"""Tests for organize.py — run with:  python3 -m unittest test_organize -v

Covers the --by-date mode, the category-mode regression, undo, the
blocked-destination-folder bug (a regular file named e.g. "images" must
not crash the run with a traceback), the --only-images / --only-docs
filters, the nested-destination-folder bug (a recursive re-run must
leave files nested inside a destination folder alone), the
duplicate-name handling report, and the symlink bug (symlinks are
never moved — moving one into a subfolder breaks a relative target),
the --exclude glob patterns, and the out-of-range-mtime bug (a file
whose mtime datetime cannot represent must be skipped with a warning
in --by-date mode, not crash the run with a traceback), the
hidden-directory bug (a recursive run must leave files inside hidden
directories like .git/ and .venv/ alone), and --flatten (move all files
out of subfolders to the top level and remove the directories left
empty), --by-extension (one subfolder per extension inside the
destination folder), and the undo-log bug (an entry whose file went
missing after the --apply run used to be silently dropped from the log
instead of kept for a later --undo retry), --by-size (tiny/small/medium/
large buckets), and the blocker-ordering bug (a file named like a
destination folder used to fail the files sorting before it instead of
moving away first), --rename-pattern (rename files while organizing,
with {name}/{ext}/{date}/{counter} placeholders), and the custom-log
bug (a --log file inside the folder used to be moved into a category
folder on the next run, orphaning the undo log), --min-size (only
organize files at or above a minimum size), and the rename-pattern
bug (a pattern with a format spec or conversion, e.g. {counter:03d},
used to fail later with a cryptic "Unknown format code" error instead
of a clear rejection up front), --copy (copy into categories, keep
originals; undo deletes the copies, never the originals), and the
rename-pattern attribute/index bug ({name.upper} used to produce a
garbage file name and {name[100]} crashed with IndexError),
--by-type-date (category, then YYYY/MM), and the broken-symlink bug
(a broken symlink at the destination — or at the original location
during --undo — used to be silently overwritten, because exists()
is False for a broken symlink), --max-depth (v1.13.0: find-style
depth cap, depth 1 = top level), and the --min-size overflow bug
(v1.13.0 fix: a huge size overflowed to infinity and crashed with
OverflowError instead of a clean exit 2), --by-owner and
--report-only (v1.14.0), and the self-blocking destination bug
(v1.14.0 fix: a file literally called "other" is destined for
other/other, but mkdir("other") failed while the file itself sat
there, so it and everything headed for other/ failed every run;
blocker chains like "images" + "other" had the same shape),
--by-permission and --watch (v1.15.0), and the --exclude path-glob
bug (v1.15.0 fix: "sub/*.jpg" also excluded sub/deep/b.jpg because
fnmatch's "*" crosses "/"; relative-path patterns are now matched
segment-wise, with "**" for any depth), --by-mime and
--dedupe-names (v1.16.0), and the undo-replaced-file bug (v1.16.0
fix: --undo moved a directory/symlink that had replaced the moved
file back to the original location and reported success),
--by-content-hash and --report-json (v1.17.0), and the
--by-extension loose-file bug (v1.17.0 fix: a file loose in its
destination folder, e.g. images/photo.jpg, was skipped as already
sorted even with --by-extension, so a recursive re-run never filed
it into images/jpg/).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

try:
    import pwd
except ImportError:  # pragma: no cover - non-Unix
    pwd = None  # type: ignore[assignment]

sys.path.insert(0, str(Path(__file__).resolve().parent))

import organize  # noqa: E402


def set_mtime(path: Path, year: int, month: int, day: int = 15) -> None:
    ts = datetime(year, month, day, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    os.utime(path, (ts, ts))


def expected_date_dir(path: Path) -> Path:
    """YYYY/MM folder organize.py should pick for this file's mtime."""
    dt = datetime.fromtimestamp(path.stat().st_mtime)
    return Path(f"{dt.year:04d}") / f"{dt.month:02d}"


class OrganizeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_file(self, rel: str, content: str = "x") -> Path:
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = organize.main([str(a) for a in argv])
        return code, stdout.getvalue(), stderr.getvalue()

    def tree(self) -> set[str]:
        return {
            str(p.relative_to(self.folder))
            for p in self.folder.rglob("*")
            if p.is_file()
        }

    def dirs(self) -> set[str]:
        return {
            str(p.relative_to(self.folder))
            for p in self.folder.rglob("*")
            if p.is_dir()
        }

    # -- --by-date mode -------------------------------------------------

    def test_by_date_groups_by_mtime(self) -> None:
        old = self.make_file("old-photo.jpg")
        set_mtime(old, 2023, 1)
        mid = self.make_file("report.pdf")
        set_mtime(mid, 2024, 3)
        new = self.make_file("notes.txt")
        set_mtime(new, 2025, 12)

        code, out, _ = self.run_main(self.folder, "--apply", "--by-date")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "2023/01/old-photo.jpg",
                "2024/03/report.pdf",
                "2025/12/notes.txt",
                ".organize-undo.json",
            },
        )

    def test_by_date_dry_run_moves_nothing(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        code, out, _ = self.run_main(self.folder, "--by-date")
        self.assertEqual(code, 0, out)
        self.assertIn("2024/06/photo.jpg", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_by_date_rerun_is_noop(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-date")
        self.assertEqual(code, 0)
        # Second run: already in 2024/06, must be skipped, not renamed.
        code, out, _ = self.run_main(self.folder, "--apply", "--by-date")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertEqual(self.tree(), {"2024/06/photo.jpg", ".organize-undo.json"})

    def test_by_date_undo_restores(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        self.run_main(self.folder, "--apply", "--by-date")
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    def test_by_date_recursive_and_same_name_collision(self) -> None:
        a = self.make_file("sub1/dup.txt")
        set_mtime(a, 2024, 3)
        b = self.make_file("sub2/dup.txt")
        set_mtime(b, 2024, 3)
        c = self.make_file("sub3/other.txt")
        set_mtime(c, 2022, 11)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-date", "--recursive")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {
                "2024/03/dup.txt",
                "2024/03/dup-1.txt",
                "2022/11/other.txt",
                ".organize-undo.json",
            },
        )

    def test_by_date_ignores_category_folders(self) -> None:
        # Switching modes: a file left in a category folder by a previous
        # category run is re-sorted by date.
        f = self.make_file("images/photo.jpg")
        set_mtime(f, 2024, 3)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-date", "--recursive")
        self.assertEqual(code, 0)
        self.assertIn("2024/03/photo.jpg", self.tree())

    # -- category mode regression ---------------------------------------

    def test_category_mode_still_works(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.make_file("song.mp3")
        self.make_file("weird.xyz")
        code, _, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {
                "images/photo.jpg",
                "docs/report.pdf",
                "audio/song.mp3",
                "other/weird.xyz",
                ".organize-undo.json",
            },
        )

    def test_category_undo_still_works(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.run_main(self.folder, "--apply")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg", "report.pdf"})

    def test_category_rerun_is_noop(self) -> None:
        self.make_file("photo.jpg")
        self.run_main(self.folder, "--apply")
        code, out, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)

    # -- blocked destination folder (bug fix) ----------------------------

    def test_file_named_like_category_does_not_crash(self) -> None:
        # A regular file literally called "docs" blocks mkdir("docs").
        # Before the fix this raised an uncaught FileExistsError traceback
        # mid-run and no undo log was written for moves already done;
        # then the blocker was moved first, so a same-named file could
        # still fail the files sorting before it (partial success, exit
        # 1). Now the blocker is moved out of the way first and the
        # whole run succeeds — no traceback, no failed moves.
        self.make_file("docs")
        self.make_file("aaa.jpg")
        self.make_file("bbb.pdf")
        code, out, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(
            self.tree(),
            {"images/aaa.jpg", "docs/bbb.pdf", "other/docs",
             ".organize-undo.json"},
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 3)
        # Undo restores all three moves.
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"aaa.jpg", "docs", "bbb.pdf"})

    # -- --only-images / --only-docs filters ------------------------------

    def test_only_images_moves_only_images(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.make_file("song.mp3")
        self.make_file("notes.txt")
        code, out, _ = self.run_main(self.folder, "--apply", "--only-images")
        self.assertEqual(code, 0, out)
        self.assertIn("Filter: only images", out)
        self.assertEqual(
            self.tree(),
            {"images/photo.jpg", "report.pdf", "song.mp3", "notes.txt",
             ".organize-undo.json"},
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 1)

    def test_only_docs_moves_only_docs(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.make_file("notes.txt")
        self.make_file("data.csv")
        self.make_file("song.mp3")
        code, _, _ = self.run_main(self.folder, "--apply", "--only-docs")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {
                "photo.jpg",
                "docs/report.pdf",
                "docs/notes.txt",
                "docs/data.csv",
                "song.mp3",
                ".organize-undo.json",
            },
        )

    def test_only_images_and_docs_is_union(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.make_file("song.mp3")
        self.make_file("weird.xyz")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--only-images", "--only-docs"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Filter: only images and docs", out)
        self.assertEqual(
            self.tree(),
            {
                "images/photo.jpg",
                "docs/report.pdf",
                "song.mp3",
                "weird.xyz",
                ".organize-undo.json",
            },
        )

    def test_only_images_dry_run_lists_only_images(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        code, out, _ = self.run_main(self.folder, "--only-images")
        self.assertEqual(code, 0, out)
        self.assertIn("photo.jpg", out)
        self.assertNotIn("report.pdf", out)
        self.assertIn("1 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"photo.jpg", "report.pdf"})

    def test_only_images_matches_uppercase_extension(self) -> None:
        self.make_file("PHOTO.JPG")
        self.make_file("REPORT.PDF")
        code, _, _ = self.run_main(self.folder, "--apply", "--only-images")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {"images/PHOTO.JPG", "REPORT.PDF", ".organize-undo.json"}
        )

    def test_only_images_with_by_date(self) -> None:
        img = self.make_file("photo.jpg")
        set_mtime(img, 2024, 3)
        doc = self.make_file("report.pdf")
        set_mtime(doc, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--only-images"
        )
        self.assertEqual(code, 0)
        # Only the image is sorted (by date); the doc stays put.
        self.assertEqual(
            self.tree(), {"2024/03/photo.jpg", "report.pdf", ".organize-undo.json"}
        )

    def test_only_images_recursive(self) -> None:
        self.make_file("sub/photo.jpg")
        self.make_file("sub/report.pdf")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--only-images"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {"images/photo.jpg", "sub/report.pdf", ".organize-undo.json"},
        )

    def test_only_images_undo_restores(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.run_main(self.folder, "--apply", "--only-images")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg", "report.pdf"})

    def test_only_images_nothing_matching_is_noop(self) -> None:
        self.make_file("report.pdf")
        self.make_file("song.mp3")
        code, out, _ = self.run_main(self.folder, "--apply", "--only-images")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertEqual(self.tree(), {"report.pdf", "song.mp3"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    # -- nested destination folders (bug fix) ------------------------------
    #
    # A recursive re-run must be a no-op for files already inside a
    # destination folder — even when they sit in a subfolder of it
    # (images/sub/photo.jpg, 2024/03/sub/photo.jpg). Before the fix the
    # skip only looked at the file's immediate parent, so such files
    # were flattened back to the destination folder's top level
    # (renaming on collision) instead of being left alone.

    def test_recursive_nested_file_in_category_folder_is_skipped(self) -> None:
        self.make_file("images/sub/nested.jpg")
        self.make_file("images/top.jpg")
        self.make_file("loose.jpg")
        code, out, _ = self.run_main(self.folder, "--apply", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "images/sub/nested.jpg",
                "images/top.jpg",
                "images/loose.jpg",
                ".organize-undo.json",
            },
        )
        # A second recursive run is a full no-op now.
        code, out, _ = self.run_main(self.folder, "--apply", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)

    def test_by_date_recursive_nested_file_in_date_folder_is_skipped(self) -> None:
        nested = self.make_file("2024/03/sub/nested.jpg")
        set_mtime(nested, 2024, 3)
        top = self.make_file("2024/03/top.jpg")
        set_mtime(top, 2024, 3)
        loose = self.make_file("loose.jpg")
        set_mtime(loose, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--recursive"
        )
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "2024/03/sub/nested.jpg",
                "2024/03/top.jpg",
                "2024/03/loose.jpg",
                ".organize-undo.json",
            },
        )

    def test_recursive_nested_non_category_subfolder_still_organized(self) -> None:
        # Guard against over-skipping: a folder literally named "images"
        # deeper down (sub/images/...) is NOT a destination folder —
        # its files are still moved up into the top-level images/.
        self.make_file("sub/images/photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--recursive")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {"images/photo.jpg", ".organize-undo.json"}
        )

    # -- duplicate-name handling report -----------------------------------
    #
    # When the destination already holds a file with the same name, the
    # incoming file is renamed (photo.jpg -> photo-1.jpg) and the run
    # ends with a dedicated report section naming every renamed file.

    def test_rename_report_in_dry_run(self) -> None:
        self.make_file("images/photo.jpg", "existing")
        self.make_file("photo.jpg", "incoming")
        code, out, _ = self.run_main(self.folder)
        self.assertEqual(code, 0, out)
        self.assertIn("images/photo-1.jpg", out)
        self.assertIn("Renamed to avoid overwriting (1):", out)
        self.assertIn("photo.jpg  ->  images/photo-1.jpg", out)
        self.assertEqual(self.tree(), {"images/photo.jpg", "photo.jpg"})

    def test_rename_report_after_apply(self) -> None:
        self.make_file("images/photo.jpg", "existing")
        self.make_file("photo.jpg", "incoming")
        self.make_file("report.pdf")
        code, out, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("Renamed to avoid overwriting (1):", out)
        self.assertIn("photo.jpg  ->  images/photo-1.jpg", out)
        self.assertEqual(
            self.tree(),
            {
                "images/photo.jpg",
                "images/photo-1.jpg",
                "docs/report.pdf",
                ".organize-undo.json",
            },
        )

    def test_no_rename_no_report_section(self) -> None:
        self.make_file("photo.jpg")
        code, out, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out)
        self.assertNotIn("Renamed to avoid overwriting", out)

    # -- symlinks are never moved (bug fix) ---------------------------------
    #
    # Moving a relative symlink into a category folder breaks its target
    # (link.jpg -> target.txt, while target.txt itself is moved to
    # docs/), so symlinks are skipped entirely and reported.

    def test_symlinks_are_never_moved(self) -> None:
        self.make_file("target.txt", "real content")
        os.symlink("target.txt", self.folder / "link.jpg")
        os.symlink("/etc/hostname", self.folder / "abs.jpg")
        code, out, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out + err)
        self.assertIn("skipped 2 symlink(s)", err)
        # Both links stay exactly where they were — neither is moved into
        # a category folder, and neither appears in the undo log.
        self.assertTrue(os.path.islink(self.folder / "link.jpg"))
        self.assertTrue(os.path.islink(self.folder / "abs.jpg"))
        # The target file itself is organized normally; the absolute
        # link still resolves, the relative one dangles (its target
        # moved to docs/) but stays visible at the top level.
        self.assertEqual(
            self.tree(),
            {"docs/target.txt", "abs.jpg", ".organize-undo.json"},
        )
        self.assertTrue(os.path.lexists(self.folder / "link.jpg"))
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 1)  # only target.txt moved

    def test_symlink_dry_run_reports_skip(self) -> None:
        self.make_file("target.txt")
        os.symlink("target.txt", self.folder / "link.jpg")
        code, out, err = self.run_main(self.folder)
        self.assertEqual(code, 0, out + err)
        self.assertIn("skipped 1 symlink(s)", err)
        self.assertIn("target.txt  ->  docs/target.txt", out)
        self.assertNotIn("link.jpg  ->", out)

    # -- --exclude glob patterns -----------------------------------------
    #
    # --exclude PATTERN (repeatable) leaves matching files exactly where
    # they are. A pattern matches the file's name (*.tmp) or its path
    # relative to the folder (sub/*.jpg), case-insensitively.

    def test_exclude_by_name_glob(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("scratch.tmp")
        self.make_file("notes.txt")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--exclude", "*.tmp"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Excluding files matching: *.tmp", out)
        self.assertEqual(
            self.tree(),
            {"images/photo.jpg", "scratch.tmp", "docs/notes.txt",
             ".organize-undo.json"},
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 2)  # scratch.tmp not logged

    def test_exclude_multiple_patterns(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("backup.zip")
        self.make_file("draft.tmp")
        self.make_file("notes.txt")
        code, _, _ = self.run_main(
            self.folder, "--apply",
            "--exclude", "*.tmp", "--exclude", "backup*",
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {"images/photo.jpg", "backup.zip", "draft.tmp",
             "docs/notes.txt", ".organize-undo.json"},
        )

    def test_exclude_relative_path_pattern(self) -> None:
        # sub/*.jpg excludes only the jpgs under sub/ — a top-level jpg
        # with the same name is still organized.
        self.make_file("sub/photo.jpg")
        self.make_file("photo.jpg")
        self.make_file("sub/report.pdf")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--exclude", "sub/*.jpg"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {
                "sub/photo.jpg",
                "images/photo.jpg",
                "docs/report.pdf",
                ".organize-undo.json",
            },
        )

    def test_exclude_matches_case_insensitively(self) -> None:
        self.make_file("SCRATCH.TMP")
        self.make_file("photo.jpg")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--exclude", "*.tmp"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {"SCRATCH.TMP", "images/photo.jpg", ".organize-undo.json"},
        )

    def test_exclude_with_by_date(self) -> None:
        keep = self.make_file("keep.tmp")
        set_mtime(keep, 2024, 3)
        move = self.make_file("photo.jpg")
        set_mtime(move, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--exclude", "*.tmp"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {"keep.tmp", "2024/03/photo.jpg", ".organize-undo.json"}
        )

    def test_exclude_dry_run_lists_only_non_excluded(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("scratch.tmp")
        code, out, _ = self.run_main(self.folder, "--exclude", "*.tmp")
        self.assertEqual(code, 0, out)
        self.assertIn("photo.jpg", out)
        self.assertNotIn("scratch.tmp", out)
        self.assertIn("1 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"photo.jpg", "scratch.tmp"})

    def test_exclude_composes_with_only_images(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("thumb.tmp")
        self.make_file("report.pdf")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--only-images", "--exclude", "*.tmp"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {"images/photo.jpg", "thumb.tmp", "report.pdf",
             ".organize-undo.json"},
        )

    def test_exclude_undo_restores_only_moved_files(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("scratch.tmp")
        self.run_main(self.folder, "--apply", "--exclude", "*.tmp")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg", "scratch.tmp"})

    # -- out-of-range mtime in --by-date mode (bug fix) --------------------
    #
    # datetime.fromtimestamp raises ValueError/OverflowError — not
    # OSError — for a timestamp it cannot represent (e.g. year 31690708
    # from a bad clock or a copied filesystem). Before the fix the whole
    # run died with an uncaught traceback, even in dry-run, although the
    # documented behavior is "files whose mtime cannot be read are
    # skipped with a warning".

    def test_by_date_out_of_range_mtime_is_skipped(self) -> None:
        weird = self.make_file("weird.jpg")
        os.utime(weird, (10**15, 10**15))  # mtime datetime can't represent
        good = self.make_file("photo.jpg")
        set_mtime(good, 2024, 3)
        code, out, err = self.run_main(self.folder, "--apply", "--by-date")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("Traceback", err)
        self.assertIn("warning: skipping weird.jpg", err)
        self.assertIn("could not read modification time", err)
        self.assertEqual(
            self.tree(),
            {"weird.jpg", "2024/03/photo.jpg", ".organize-undo.json"},
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 1)  # only photo.jpg logged

    def test_by_date_out_of_range_mtime_dry_run(self) -> None:
        weird = self.make_file("weird.jpg")
        os.utime(weird, (10**15, 10**15))
        good = self.make_file("photo.jpg")
        set_mtime(good, 2024, 3)
        code, out, err = self.run_main(self.folder, "--by-date")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("Traceback", err)
        self.assertIn("warning: skipping weird.jpg", err)
        self.assertIn("2024/03/photo.jpg", out)
        self.assertIn("1 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"weird.jpg", "photo.jpg"})

    # -- hidden directories (bug fix) ------------------------------------
    #
    # In --recursive mode rglob descends into hidden directories, and a
    # file like .git/config is not itself a dotfile, so the dotfile
    # check did not catch it. Before the fix a recursive run moved those
    # files into a category folder — corrupting a repository (.git) or
    # an environment (.venv). Files inside any hidden directory are now
    # skipped entirely.

    def test_recursive_skips_files_in_hidden_directories(self) -> None:
        self.make_file(".git/config", "git config")
        self.make_file(".git/objects/ab/cdef", "object")
        self.make_file(".venv/lib/site.py", "venv file")
        self.make_file(".hidden/notes.txt", "hidden notes")
        self.make_file("loose.jpg")
        code, out, _ = self.run_main(self.folder, "--apply", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                ".git/config",
                ".git/objects/ab/cdef",
                ".venv/lib/site.py",
                ".hidden/notes.txt",
                "images/loose.jpg",
                ".organize-undo.json",
            },
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 1)  # only loose.jpg moved

    def test_by_date_recursive_skips_files_in_hidden_directories(self) -> None:
        hidden = self.make_file(".git/config")
        set_mtime(hidden, 2024, 3)
        loose = self.make_file("loose.jpg")
        set_mtime(loose, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--recursive"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {".git/config", "2024/03/loose.jpg", ".organize-undo.json"},
        )

    def test_flatten_skips_files_in_hidden_directories(self) -> None:
        self.make_file(".git/config", "git config")
        self.make_file("sub/photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {".git/config", "photo.jpg", ".organize-undo.json"}
        )
        self.assertEqual(self.dirs(), {".git"})

    # -- --flatten ---------------------------------------------------------
    #
    # --flatten moves every file sitting in a subfolder (at any depth)
    # up to the top level, renaming on collision, and removes the
    # directories left empty afterwards. Files already at the top level
    # stay put; the undo log records the moves, so --undo puts each file
    # back in the subfolder it came from.

    def test_flatten_moves_files_to_root_and_removes_empty_dirs(self) -> None:
        self.make_file("sub1/photo.jpg")
        self.make_file("sub2/report.pdf")
        self.make_file("top.txt")
        code, out, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {"photo.jpg", "report.pdf", "top.txt", ".organize-undo.json"},
        )
        self.assertEqual(self.dirs(), set())
        self.assertIn("removed (left empty) (2):", out)
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 2)

    def test_flatten_nested_depths(self) -> None:
        self.make_file("a/b/c/deep.txt")
        self.make_file("a/other.txt")
        code, _, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"deep.txt", "other.txt", ".organize-undo.json"})
        self.assertEqual(self.dirs(), set())

    def test_flatten_dry_run_moves_nothing(self) -> None:
        self.make_file("sub/photo.jpg")
        self.make_file("sub/report.pdf")
        code, out, _ = self.run_main(self.folder, "--flatten")
        self.assertEqual(code, 0, out)
        self.assertIn("sub/photo.jpg  ->  photo.jpg", out)
        self.assertIn("sub/report.pdf  ->  report.pdf", out)
        self.assertIn("2 file(s) would be moved.", out)
        self.assertIn("would be removed (left empty) (1):", out)
        self.assertIn("  sub", out)
        self.assertEqual(self.tree(), {"sub/photo.jpg", "sub/report.pdf"})
        self.assertEqual(self.dirs(), {"sub"})

    def test_flatten_name_collision_renames(self) -> None:
        self.make_file("photo.jpg", "root file")
        self.make_file("sub/photo.jpg", "nested file")
        code, out, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0, out)
        self.assertIn("Renamed to avoid overwriting (1):", out)
        self.assertIn("photo.jpg  ->  photo-1.jpg", out)
        self.assertEqual(
            self.tree(), {"photo.jpg", "photo-1.jpg", ".organize-undo.json"}
        )
        self.assertEqual(self.dirs(), set())

    def test_flatten_pulls_files_out_of_category_folders(self) -> None:
        # Flattening is the inverse of a category run: files already
        # sorted into images/ come back to the top level.
        self.make_file("images/photo.jpg")
        self.make_file("docs/report.pdf")
        code, _, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {"photo.jpg", "report.pdf", ".organize-undo.json"}
        )
        self.assertEqual(self.dirs(), set())

    def test_flatten_with_exclude_keeps_dir(self) -> None:
        self.make_file("keep/photo.jpg")
        self.make_file("keep/scratch.tmp")
        self.make_file("gone/report.pdf")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--exclude", "*.tmp"
        )
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {"photo.jpg", "keep/scratch.tmp", "report.pdf", ".organize-undo.json"},
        )
        # keep/ still holds the excluded file, so it stays; gone/ is empty.
        self.assertEqual(self.dirs(), {"keep"})
        self.assertIn("removed (left empty) (1):", out)

    def test_flatten_with_recursive_flag(self) -> None:
        # --recursive is accepted and composes: flattening is inherently
        # recursive, so the flag changes nothing.
        self.make_file("a/b/deep.txt")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--recursive"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"deep.txt", ".organize-undo.json"})
        self.assertEqual(self.dirs(), set())

    def test_flatten_with_only_images(self) -> None:
        self.make_file("sub/photo.jpg")
        self.make_file("sub/report.pdf")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--only-images"
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(),
            {"photo.jpg", "sub/report.pdf", ".organize-undo.json"},
        )
        # sub/ still holds the doc, so it is kept.
        self.assertEqual(self.dirs(), {"sub"})

    def test_flatten_undo_restores(self) -> None:
        self.make_file("sub1/photo.jpg")
        self.make_file("sub2/nested/report.pdf")
        self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(self.dirs(), set())
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(
            self.tree(), {"sub1/photo.jpg", "sub2/nested/report.pdf"}
        )
        self.assertEqual(self.dirs(), {"sub1", "sub2", "sub2/nested"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    def test_flatten_cannot_combine_with_by_date(self) -> None:
        self.make_file("sub/photo.jpg")
        code, out, err = self.run_main(
            self.folder, "--apply", "--flatten", "--by-date"
        )
        self.assertEqual(code, 2, out + err)
        self.assertIn("error: --flatten and --by-date cannot be combined", err)
        self.assertEqual(self.tree(), {"sub/photo.jpg"})

    def test_flatten_nothing_to_flatten(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        code, out, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to flatten", out)
        self.assertEqual(self.tree(), {"photo.jpg", "report.pdf"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    def test_flatten_keeps_preexisting_empty_dir(self) -> None:
        # An empty directory that lost no files is unrelated to the
        # flatten and is left alone.
        (self.folder / "already-empty").mkdir()
        self.make_file("sub/photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--flatten")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg", ".organize-undo.json"})
        self.assertEqual(self.dirs(), {"already-empty"})

    # -- --by-extension mode --------------------------------------------

    def test_by_extension_adds_ext_subfolder(self) -> None:
        self.make_file("a.jpg")
        self.make_file("b.png")
        self.make_file("c.pdf")
        self.make_file("d.txt")
        self.make_file("README")
        code, _, _ = self.run_main(self.folder, "--apply", "--by-extension")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "images/jpg/a.jpg", "images/png/b.png",
            "docs/pdf/c.pdf", "docs/txt/d.txt",
            "other/no-extension/README", ".organize-undo.json",
        })

    def test_by_extension_uppercase_extension_is_lowercased(self) -> None:
        self.make_file("PHOTO.JPG")
        code, _, _ = self.run_main(self.folder, "--apply", "--by-extension")
        self.assertEqual(code, 0)
        self.assertIn("images/jpg/PHOTO.JPG", self.tree())

    def test_by_extension_with_by_date(self) -> None:
        photo = self.make_file("a.jpg")
        set_mtime(photo, 2024, 3)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-date",
                                   "--by-extension")
        self.assertEqual(code, 0)
        self.assertIn("2024/03/jpg/a.jpg", self.tree())

    def test_by_extension_rerun_is_noop(self) -> None:
        self.make_file("a.jpg")
        self.run_main(self.folder, "--apply", "--by-extension")
        code, out, _ = self.run_main(self.folder, "--by-extension")
        self.assertEqual(code, 0)
        self.assertIn("Nothing to organize", out)

    def test_by_extension_dry_run_lists_ext_destinations(self) -> None:
        self.make_file("a.jpg")
        code, out, _ = self.run_main(self.folder, "--by-extension")
        self.assertEqual(code, 0)
        self.assertIn("images/jpg/a.jpg", out)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_by_extension_undo_restores(self) -> None:
        self.make_file("a.jpg")
        self.run_main(self.folder, "--apply", "--by-extension")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_by_extension_cannot_combine_with_flatten(self) -> None:
        self.make_file("a.jpg")
        code, _, err = self.run_main(self.folder, "--apply", "--flatten",
                                     "--by-extension")
        self.assertEqual(code, 2)
        self.assertIn("--flatten and --by-extension cannot be combined", err)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_by_extension_unit(self) -> None:
        self.assertEqual(organize.extension_folder(Path("a.jpg")), "jpg")
        self.assertEqual(organize.extension_folder(Path("a.JPG")), "jpg")
        self.assertEqual(organize.extension_folder(Path("README")),
                         "no-extension")

    # -- --undo keeps entries that could not be restored ---------------

    def test_undo_missing_file_keeps_log_entry(self) -> None:
        # A moved file deleted after the --apply run: undo warns, keeps
        # the entry in the log so a later --undo can retry it once the
        # file is back, and exits 1 — instead of silently dropping the
        # entry, deleting the log, and reporting success.
        self.make_file("a.jpg")
        self.make_file("b.jpg")
        self.run_main(self.folder, "--apply")
        (self.folder / "images" / "a.jpg").unlink()
        log = self.folder / ".organize-undo.json"
        code, _, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1)
        self.assertIn("no longer at", err)
        self.assertTrue(log.exists())
        entries = json.loads(log.read_text(encoding="utf-8"))["moves"]
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["from"].endswith("a.jpg"))
        # The surviving file was still restored.
        self.assertEqual(self.tree(), {"b.jpg", ".organize-undo.json"})
        # And a second --undo retries the same entry instead of
        # reporting "no log".
        code, _, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1)
        self.assertIn("no longer at", err)

    # -- --by-size mode -------------------------------------------------

    def make_sized_file(self, rel: str, size: int) -> Path:
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def test_by_size_buckets(self) -> None:
        self.make_sized_file("tiny.txt", 10)
        self.make_sized_file("small.jpg", 200 * 1024)
        self.make_sized_file("medium.mp4", 2 * 1024 * 1024)
        self.make_sized_file("large.zip", 11 * 1024 * 1024)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-size")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "tiny/tiny.txt", "small/small.jpg",
            "medium/medium.mp4", "large/large.zip",
            ".organize-undo.json",
        })

    def test_by_size_boundaries(self) -> None:
        # Bounds are "under": exactly 100 KiB is small, exactly 1 MiB
        # is medium, exactly 10 MiB is large.
        self.make_sized_file("just-tiny.bin", 100 * 1024 - 1)
        self.make_sized_file("just-small.bin", 100 * 1024)
        self.make_sized_file("just-medium.bin", 1024 * 1024)
        self.make_sized_file("just-large.bin", 10 * 1024 * 1024)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-size")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "tiny/just-tiny.bin", "small/just-small.bin",
            "medium/just-medium.bin", "large/just-large.bin",
            ".organize-undo.json",
        })

    def test_by_size_dry_run_moves_nothing(self) -> None:
        self.make_sized_file("a.jpg", 50)
        code, out, _ = self.run_main(self.folder, "--by-size")
        self.assertEqual(code, 0)
        self.assertIn("tiny/a.jpg", out)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_by_size_rerun_is_noop(self) -> None:
        self.make_sized_file("a.jpg", 50)
        self.run_main(self.folder, "--apply", "--by-size")
        code, out, _ = self.run_main(self.folder, "--apply", "--by-size")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertEqual(self.tree(), {"tiny/a.jpg", ".organize-undo.json"})

    def test_by_size_undo_restores(self) -> None:
        self.make_sized_file("a.jpg", 50)
        self.run_main(self.folder, "--apply", "--by-size")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_by_size_with_by_extension(self) -> None:
        self.make_sized_file("a.jpg", 50)
        self.make_sized_file("b.pdf", 2 * 1024 * 1024)
        code, _, _ = self.run_main(self.folder, "--apply", "--by-size",
                                   "--by-extension")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "tiny/jpg/a.jpg", "medium/pdf/b.pdf", ".organize-undo.json",
        })

    def test_by_size_cannot_combine_with_by_date_or_flatten(self) -> None:
        self.make_file("a.jpg")
        for extra in (["--by-date"], ["--flatten"]):
            code, _, err = self.run_main(self.folder, "--apply",
                                         "--by-size", *extra)
            self.assertEqual(code, 2, msg=extra)
            self.assertIn("--by-size and", err)
        self.assertEqual(self.tree(), {"a.jpg"})

    def test_size_bucket_unit(self) -> None:
        cases = ((0, "tiny"), (100 * 1024 - 1, "tiny"),
                 (100 * 1024, "small"), (1024 * 1024 - 1, "small"),
                 (1024 * 1024, "medium"), (10 * 1024 * 1024 - 1, "medium"),
                 (10 * 1024 * 1024, "large"))
        for size, bucket in cases:
            path = self.make_sized_file(f"f-{size}.bin", size)
            self.assertEqual(organize.size_bucket(path), bucket, msg=size)

    # -- same-named blocker file moves first (v1.8.0 fix) --------------

    def test_blocker_file_moves_first(self) -> None:
        # A regular file named "images" blocks the images/ folder for
        # every file that sorts before it ("aaa.jpg" < "images"): the
        # run used to fail on aaa.jpg with FileExistsError and leave
        # it unmoved (2 of 3 moved, exit 1) even though the blocker
        # itself was moved away later in the same run.
        self.make_file("images")
        self.make_file("aaa.jpg")
        self.make_file("zzz.jpg")
        code, _, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(self.tree(), {
            "other/images", "images/aaa.jpg", "images/zzz.jpg",
            ".organize-undo.json",
        })

    def test_blocker_file_moves_first_by_date(self) -> None:
        # Same fix, --by-date mode: a file named "2024" blocks the
        # 2024/ folder. (The blocker itself is date-sorted by its own
        # mtime, so it lands in its own YYYY/MM folder, not other/.)
        blocker = self.make_file("2024")
        photo = self.make_file("aaa.jpg")
        set_mtime(photo, 2024, 3)
        code, _, err = self.run_main(self.folder, "--apply", "--by-date")
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(self.tree(), {
            str(expected_date_dir(blocker) / "2024"),
            "2024/03/aaa.jpg", ".organize-undo.json",
        })

    # -- --rename-pattern ------------------------------------------------
    #
    # --rename-pattern PATTERN renames each file while it is organized:
    # {name} is the stem, {ext} the suffix including the dot, {date}
    # the mtime as YYYY-MM-DD, {counter} a 1-based counter per
    # destination folder, zero-padded to 3 digits.

    def expected_date_str(self, path: Path) -> str:
        return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")

    def test_rename_pattern_basic(self) -> None:
        photo = self.make_file("photo.jpg")
        set_mtime(photo, 2024, 3)
        report = self.make_file("report.pdf")
        set_mtime(report, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{date}_{name}{ext}"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "images/2024-03-15_photo.jpg",
            "docs/2024-03-15_report.pdf",
            ".organize-undo.json",
        })

    def test_rename_pattern_counter_is_per_destination_folder(self) -> None:
        # Two docs land in docs/ (counters 001, 002) while the image
        # lands in images/ and restarts at 001 — the counter counts
        # per destination folder, not per run.
        self.make_file("a.txt")
        self.make_file("b.txt")
        self.make_file("c.jpg")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{counter}_{name}{ext}"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "docs/001_a.txt", "docs/002_b.txt",
            "images/001_c.jpg", ".organize-undo.json",
        })

    def test_rename_pattern_counter_zero_padded_to_3(self) -> None:
        self.assertEqual(
            organize.apply_rename_pattern(
                "{counter}_{name}{ext}", Path("a.jpg"), 7, None
            ),
            "007_a.jpg",
        )
        self.assertEqual(
            organize.apply_rename_pattern(
                "{counter}_{name}{ext}", Path("a.jpg"), 123, None
            ),
            "123_a.jpg",
        )

    def test_rename_pattern_dry_run_shows_new_names(self) -> None:
        photo = self.make_file("photo.jpg")
        set_mtime(photo, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--rename-pattern", "{date}_{name}{ext}"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("photo.jpg  ->  images/2024-03-15_photo.jpg", out)
        self.assertIn("1 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_undo_restores_original_names(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        self.run_main(
            self.folder, "--apply", "--rename-pattern", "{name}_new{ext}"
        )
        self.assertEqual(self.tree(), {
            "images/photo_new.jpg", "docs/report_new.pdf",
            ".organize-undo.json",
        })
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg", "report.pdf"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    def test_rename_pattern_collision_gets_numeric_suffix(self) -> None:
        # Both jpgs rename to the same name (same date, same ext, no
        # counter in the pattern): the second still gets the
        # no-overwrite suffix, and the rename report lists it.
        a = self.make_file("a.jpg")
        set_mtime(a, 2024, 3)
        b = self.make_file("b.jpg")
        set_mtime(b, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{date}{ext}"
        )
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "images/2024-03-15.jpg", "images/2024-03-15-1.jpg",
            ".organize-undo.json",
        })
        self.assertIn("Renamed to avoid overwriting (1):", out)
        self.assertIn("b.jpg  ->  images/2024-03-15-1.jpg", out)

    def test_rename_pattern_alone_is_not_a_collision_rename(self) -> None:
        # A pattern rename changes the file name on purpose — it must
        # NOT be reported as "renamed to avoid overwriting".
        self.make_file("photo.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{name}_new{ext}"
        )
        self.assertEqual(code, 0, out)
        self.assertNotIn("Renamed to avoid overwriting", out)
        self.assertEqual(self.tree(), {"images/photo_new.jpg",
                                       ".organize-undo.json"})

    def test_rename_pattern_rejects_path_separator(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", "sub/{name}{ext}"
        )
        self.assertEqual(code, 2)
        self.assertIn("must not contain a path separator", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_rejects_unknown_placeholder(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{foo}_{name}{ext}"
        )
        self.assertEqual(code, 2)
        self.assertIn("unknown placeholder", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_rejects_empty_pattern(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", ""
        )
        self.assertEqual(code, 2)
        self.assertIn("must not be empty", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_rejects_empty_result_name(self) -> None:
        # "{ext}" is empty for a file with no extension — the whole
        # run is refused (exit 2) before anything moves.
        self.make_file("README")
        self.make_file("a.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{ext}"
        )
        self.assertEqual(code, 2)
        self.assertIn("empty file name", err)
        self.assertEqual(self.tree(), {"README", "a.jpg"})

    def test_rename_pattern_composes_with_by_date_exclude_recursive(self) -> None:
        a = self.make_file("sub/a.jpg")
        set_mtime(a, 2024, 3)
        b = self.make_file("sub/b.jpg")
        set_mtime(b, 2024, 3)
        keep = self.make_file("sub/keep.tmp")
        set_mtime(keep, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--recursive",
            "--exclude", "*.tmp",
            "--rename-pattern", "{counter}_{name}{ext}",
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "2024/03/001_a.jpg", "2024/03/002_b.jpg",
            "sub/keep.tmp", ".organize-undo.json",
        })

    def test_rename_pattern_with_by_extension(self) -> None:
        self.make_file("a.jpg")
        self.make_file("b.png")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-extension",
            "--rename-pattern", "{counter}_{name}{ext}",
        )
        self.assertEqual(code, 0)
        # The counter restarts per destination folder — jpg/ and png/
        # are different folders, so both start at 001.
        self.assertEqual(self.tree(), {
            "images/jpg/001_a.jpg", "images/png/001_b.png",
            ".organize-undo.json",
        })

    def test_rename_pattern_with_by_size(self) -> None:
        self.make_sized_file("a.jpg", 50)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-size",
            "--rename-pattern", "tiny-{name}{ext}",
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"tiny/tiny-a.jpg", ".organize-undo.json"})

    def test_rename_pattern_with_flatten(self) -> None:
        self.make_file("sub/photo.jpg")
        self.make_file("top.txt")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--flatten",
            "--rename-pattern", "{name}_flat{ext}",
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo_flat.jpg", "top.txt",
                                       ".organize-undo.json"})
        self.assertEqual(self.dirs(), set())
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"sub/photo.jpg", "top.txt"})

    def test_rename_pattern_skips_file_with_unreadable_mtime(self) -> None:
        weird = self.make_file("weird.jpg")
        os.utime(weird, (10**15, 10**15))  # mtime datetime can't represent
        good = self.make_file("photo.jpg")
        set_mtime(good, 2024, 3)
        code, out, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{date}_{name}{ext}"
        )
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("Traceback", err)
        self.assertIn("warning: skipping weird.jpg", err)
        self.assertEqual(self.tree(), {
            "weird.jpg", "images/2024-03-15_photo.jpg", ".organize-undo.json",
        })

    def test_rename_pattern_validate_unit(self) -> None:
        organize.validate_rename_pattern("{date}_{name}{ext}")
        organize.validate_rename_pattern("{counter}")
        organize.validate_rename_pattern("fixed-name.txt")
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("a/b")
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("{nope}")
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("{name")

    # -- custom undo log inside the folder (bug fix) --------------------
    #
    # The default undo log is a dotfile, so the organizer never tried
    # to move it — but a custom --log pointing inside the folder to a
    # non-dotfile name (./mylog.json) was collected like any other
    # file: the next run moved it into a category folder and wrote a
    # fresh log that only knew about the log file's own move, so
    # --undo could no longer restore the real files. The log path is
    # now skipped during collection, wherever it points inside the
    # folder.

    def test_custom_log_inside_folder_is_never_moved(self) -> None:
        self.make_file("a.jpg")
        self.make_file("b.pdf")
        log = self.folder / "mylog.json"
        code, _, _ = self.run_main(
            self.folder, "--apply", "--log", str(log)
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"images/a.jpg", "docs/b.pdf", "mylog.json"})
        # A second run must leave the log exactly where it is — not
        # organize it away into code/ — and report nothing to do.
        code, out, _ = self.run_main(
            self.folder, "--apply", "--log", str(log)
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertTrue(log.exists())
        self.assertEqual(self.tree(), {"images/a.jpg", "docs/b.pdf", "mylog.json"})
        # And --undo still restores from the log that stayed in place.
        code, _, _ = self.run_main(self.folder, "--undo", "--log", str(log))
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"a.jpg", "b.pdf"})


    # -- --min-size ------------------------------------------------------
    #
    # --min-size SIZE only organizes files at or above a minimum size
    # (e.g. 10KB); smaller files are left exactly where they are. The
    # size is a number with an optional 1024-based suffix (B, K/KB,
    # M/MB, G/GB, T/TB, case-insensitive); a bare number is bytes and
    # decimals are allowed ("1.5MB").

    def test_parse_size_unit(self) -> None:
        self.assertEqual(organize.parse_size("500"), 500)
        self.assertEqual(organize.parse_size("0"), 0)
        self.assertEqual(organize.parse_size("10KB"), 10 * 1024)
        self.assertEqual(organize.parse_size("10kb"), 10 * 1024)
        self.assertEqual(organize.parse_size("10K"), 10 * 1024)
        self.assertEqual(organize.parse_size("1MB"), 1024 * 1024)
        self.assertEqual(organize.parse_size("1.5MB"), int(1.5 * 1024 * 1024))
        self.assertEqual(organize.parse_size("2GB"), 2 * 1024 ** 3)
        self.assertEqual(organize.parse_size("1TB"), 1024 ** 4)
        self.assertEqual(organize.parse_size(" 10KB "), 10 * 1024)
        self.assertEqual(organize.parse_size("10 KB"), 10 * 1024)

    def test_parse_size_rejects_invalid(self) -> None:
        for bad in ("", "abc", "KB", "10XB", "-5KB", "1.2.3MB",
                    "10 KB extra", "1e3KB", "10.5.2KB"):
            with self.assertRaises(ValueError, msg=bad):
                organize.parse_size(bad)

    def test_format_size_unit(self) -> None:
        self.assertEqual(organize.format_size(0), "0 B")
        self.assertEqual(organize.format_size(500), "500 B")
        self.assertEqual(organize.format_size(1024), "1 KiB")
        self.assertEqual(organize.format_size(10 * 1024), "10 KiB")
        self.assertEqual(organize.format_size(int(1.5 * 1024)), "1.5 KiB")
        self.assertEqual(organize.format_size(1024 * 1024), "1 MiB")
        self.assertEqual(organize.format_size(2 * 1024 ** 3), "2 GiB")

    def test_min_size_basic(self) -> None:
        self.make_sized_file("small.jpg", 100)
        self.make_sized_file("big.jpg", 20 * 1024)
        self.make_sized_file("huge.pdf", 2 * 1024 * 1024)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--min-size", "10KB"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Minimum size: 10 KiB", out)
        self.assertEqual(self.tree(), {
            "small.jpg", "images/big.jpg", "docs/huge.pdf",
            ".organize-undo.json",
        })
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 2)  # small.jpg not logged

    def test_min_size_boundary_equal_is_organized(self) -> None:
        # At or above the minimum: a file of exactly the minimum size
        # is organized, one byte below it is not.
        self.make_sized_file("exact.jpg", 10 * 1024)
        self.make_sized_file("under.jpg", 10 * 1024 - 1)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--min-size", "10KB"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "images/exact.jpg", "under.jpg", ".organize-undo.json",
        })

    def test_min_size_dry_run_lists_only_big_files(self) -> None:
        self.make_sized_file("small.jpg", 100)
        self.make_sized_file("big.jpg", 20 * 1024)
        code, out, _ = self.run_main(self.folder, "--min-size", "10KB")
        self.assertEqual(code, 0, out)
        self.assertIn("big.jpg  ->  images/big.jpg", out)
        self.assertNotIn("small.jpg", out)
        self.assertIn("1 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"small.jpg", "big.jpg"})

    def test_min_size_with_by_date(self) -> None:
        small = self.make_sized_file("small.jpg", 100)
        set_mtime(small, 2024, 3)
        big = self.make_sized_file("big.jpg", 20 * 1024)
        set_mtime(big, 2024, 3)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-date", "--min-size", "10KB"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "small.jpg", "2024/03/big.jpg", ".organize-undo.json",
        })

    def test_min_size_with_flatten(self) -> None:
        self.make_sized_file("sub/small.jpg", 100)
        self.make_sized_file("sub/big.jpg", 20 * 1024)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--min-size", "10KB"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "sub/small.jpg", "big.jpg", ".organize-undo.json",
        })
        # sub/ still holds the small file, so it is kept.
        self.assertEqual(self.dirs(), {"sub"})

    def test_min_size_with_by_size(self) -> None:
        # The filter decides *which* files are organized, --by-size
        # decides *where* they go.
        self.make_sized_file("small.jpg", 100)
        self.make_sized_file("medium.mp4", 2 * 1024 * 1024)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-size", "--min-size", "1MB"
        )
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "small.jpg", "medium/medium.mp4", ".organize-undo.json",
        })

    def test_min_size_undo_restores(self) -> None:
        self.make_sized_file("small.jpg", 100)
        self.make_sized_file("big.jpg", 20 * 1024)
        self.run_main(self.folder, "--apply", "--min-size", "10KB")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"small.jpg", "big.jpg"})

    def test_min_size_all_below_is_noop(self) -> None:
        self.make_sized_file("small.jpg", 100)
        self.make_sized_file("tiny.txt", 10)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--min-size", "10KB"
        )
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertEqual(self.tree(), {"small.jpg", "tiny.txt"})
        self.assertFalse((self.folder / ".organize-undo.json").exists())

    def test_min_size_invalid_exits_2(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--min-size", "10XB"
        )
        self.assertEqual(code, 2)
        self.assertIn("--min-size must be a size like", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- --rename-pattern rejects format specs / conversions (bug fix) --
    #
    # {counter} is already zero-padded to 3 digits and the other
    # placeholders take no formatting, so a pattern like
    # "{counter:03d}_{name}{ext}" is not a usable pattern at all. Before
    # the fix it slipped past validation and failed later in
    # plan_moves() with a cryptic "Unknown format code 'd' for object
    # of type 'str'" — the user was told nothing about the pattern
    # being the problem. It is now rejected up front with a clear
    # error, like the other rejected patterns.

    def test_rename_pattern_rejects_format_spec(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply",
            "--rename-pattern", "{counter:03d}_{name}{ext}",
        )
        self.assertEqual(code, 2)
        self.assertIn("does not support format specs", err)
        self.assertNotIn("Unknown format code", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_rejects_conversion(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--rename-pattern", "{name!r}{ext}"
        )
        self.assertEqual(code, 2)
        self.assertIn("does not support conversions", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_rename_pattern_validate_rejects_spec_and_conversion(self) -> None:
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("{counter:03d}_{name}{ext}")
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("{name!r}{ext}")
        with self.assertRaises(ValueError):
            organize.validate_rename_pattern("{date:%Y}_{name}{ext}")
        # Plain placeholders still validate fine.
        organize.validate_rename_pattern("{date}_{name}{ext}")
        organize.validate_rename_pattern("{counter}_{name}{ext}")


    # -- --copy mode ----------------------------------------------------
    #
    # Copy instead of move: originals stay, copies land in the
    # destination folders, and the undo log records action="copy" so
    # --undo DELETES the copies instead of moving them back over the
    # originals that never left.

    def test_copy_keeps_originals(self) -> None:
        self.make_file("photo.jpg", "img")
        self.make_file("notes.txt", "doc")
        code, out, _ = self.run_main(self.folder, "--apply", "--copy")
        self.assertEqual(code, 0, out)
        self.assertIn("2 of 2 file(s) copied.", out)
        self.assertEqual(
            self.tree(),
            {"photo.jpg", "notes.txt", "images/photo.jpg",
             "docs/notes.txt", ".organize-undo.json"},
        )
        self.assertEqual((self.folder / "images/photo.jpg").read_text(), "img")
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(log["action"], "copy")
        self.assertTrue(all(e["action"] == "copy" for e in log["moves"]))

    def test_copy_dry_run_copies_nothing(self) -> None:
        self.make_file("photo.jpg")
        code, out, _ = self.run_main(self.folder, "--copy")
        self.assertEqual(code, 0, out)
        self.assertIn("would be copied", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_copy_undo_deletes_copies_keeps_originals(self) -> None:
        self.make_file("photo.jpg", "img")
        self.make_file("notes.txt", "doc")
        self.run_main(self.folder, "--apply", "--copy")
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertIn("copies removed, originals kept", out)
        self.assertEqual(self.tree(), {"photo.jpg", "notes.txt"})
        self.assertEqual((self.folder / "photo.jpg").read_text(), "img")

    def test_copy_undo_keeps_copy_when_original_deleted(self) -> None:
        # The copy may be the only remaining version: undo must not
        # delete it, and the entry stays in the log for a retry.
        self.make_file("photo.jpg", "img")
        self.run_main(self.folder, "--apply", "--copy")
        (self.folder / "photo.jpg").unlink()
        code, _, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1)
        self.assertIn("only remaining version", err)
        self.assertEqual(
            self.tree(), {"images/photo.jpg", ".organize-undo.json"})
        # Restore the original; the retry now succeeds.
        self.make_file("photo.jpg", "img")
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_copy_undo_keeps_modified_copy(self) -> None:
        self.make_file("photo.jpg", "img")
        self.run_main(self.folder, "--apply", "--copy")
        (self.folder / "images/photo.jpg").write_text("edited!", encoding="utf-8")
        code, _, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1)
        self.assertIn("modified since it was made", err)
        self.assertEqual(
            (self.folder / "images/photo.jpg").read_text(), "edited!")

    def test_copy_rerun_is_noop_no_duplicates(self) -> None:
        self.make_file("photo.jpg", "img")
        self.run_main(self.folder, "--apply", "--copy")
        code, out, _ = self.run_main(self.folder, "--apply", "--copy")
        self.assertEqual(code, 0, out)
        self.assertIn("identical copy already exists", out)
        self.assertIn("0 of 0 file(s) copied.", out)
        self.assertEqual(
            self.tree(),
            {"photo.jpg", "images/photo.jpg", ".organize-undo.json"})

    def test_copy_collision_with_different_content_gets_suffix(self) -> None:
        self.make_file("images/photo.jpg", "old")
        self.make_file("photo.jpg", "new")
        code, out, _ = self.run_main(self.folder, "--apply", "--copy")
        self.assertEqual(code, 0, out)
        self.assertIn("Renamed to avoid overwriting", out)
        self.assertEqual((self.folder / "images/photo.jpg").read_text(), "old")
        self.assertEqual((self.folder / "images/photo-1.jpg").read_text(), "new")
        self.assertEqual((self.folder / "photo.jpg").read_text(), "new")

    def test_copy_composes_with_by_date_and_rename_pattern(self) -> None:
        f = self.make_file("photo.jpg", "img")
        set_mtime(f, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--copy", "--by-date",
            "--rename-pattern", "{date}_{name}{ext}")
        self.assertEqual(code, 0, out)
        # expected_date_dir uses local time; the pattern date is the
        # file's local mtime date too, so derive the name from it.
        dt = datetime.fromtimestamp(f.stat().st_mtime)
        dest = (self.folder / expected_date_dir(f)
                / f"{dt:%Y-%m-%d}_photo.jpg")
        self.assertTrue(dest.is_file(), self.tree())
        self.assertTrue(f.is_file())

    def test_copy_composes_with_by_size_and_recursive(self) -> None:
        self.make_file("sub/big.zip", "x" * (200 * 1024))
        self.make_file("sub/small.txt", "x")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--copy", "--by-size", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.folder / "small/big.zip").is_file())
        self.assertTrue((self.folder / "tiny/small.txt").is_file())
        self.assertTrue((self.folder / "sub/big.zip").is_file())
        self.assertTrue((self.folder / "sub/small.txt").is_file())

    def test_copy_cannot_combine_with_flatten_or_undo(self) -> None:
        self.make_file("sub/photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--copy", "--flatten")
        self.assertEqual(code, 2)
        self.assertIn("--copy and --flatten cannot be combined", err)
        code, _, err = self.run_main(self.folder, "--undo", "--copy")
        self.assertEqual(code, 2)
        self.assertIn("--undo and --copy cannot be combined", err)
        self.assertEqual(self.tree(), {"sub/photo.jpg"})

    def test_old_undo_log_without_action_still_undoes_as_move(self) -> None:
        # Logs written before --copy have no "action" field.
        self.make_file("images/photo.jpg", "img")
        log = {"created": "2024-01-01T00:00:00+00:00", "moves": [
            {"from": str(self.folder / "photo.jpg"),
             "to": str(self.folder / "images/photo.jpg")}]}
        (self.folder / ".organize-undo.json").write_text(
            json.dumps(log), encoding="utf-8")
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- rename-pattern attribute/index access (bug fix) ----------------
    #
    # {name.upper} used to slip past validation (only the base name was
    # checked) and produce a file literally named "<built-in method
    # upper of str object at 0x...>.jpg"; {name[100]} crashed the run
    # with an uncaught IndexError. Both are now rejected up front.

    def test_rename_pattern_rejects_attribute_and_index_access(self) -> None:
        self.make_file("photo.jpg")
        for pattern in ("{name.upper}{ext}", "{name[0]}{ext}",
                        "{name[100]}{ext}", "{counter[0]}_{name}{ext}"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--rename-pattern", pattern)
            self.assertEqual(code, 2, pattern)
            self.assertIn("unknown placeholder", err)
            self.assertEqual(self.tree(), {"photo.jpg"})

    # -- --by-type-date --------------------------------------------------
    #
    # Category first, then year/month of mtime:
    # <folder>/<category>/YYYY/MM/<name>.

    def test_by_type_date_groups_by_category_then_date(self) -> None:
        old = self.make_file("old-photo.jpg")
        set_mtime(old, 2023, 1)
        new = self.make_file("new-photo.jpg")
        set_mtime(new, 2025, 12)
        doc = self.make_file("report.pdf")
        set_mtime(doc, 2023, 1)
        misc = self.make_file("data.xyz")
        set_mtime(misc, 2024, 6)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-type-date")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "images/2023/01/old-photo.jpg",
                "images/2025/12/new-photo.jpg",
                "docs/2023/01/report.pdf",
                "other/2024/06/data.xyz",
                ".organize-undo.json",
            },
        )

    def test_by_type_date_dry_run_moves_nothing(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        code, out, _ = self.run_main(self.folder, "--by-type-date")
        self.assertEqual(code, 0, out)
        self.assertIn("images/2024/06/photo.jpg", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_by_type_date_rerun_recursive_is_noop(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-type-date")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-type-date", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        self.assertEqual(
            self.tree(),
            {"images/2024/06/photo.jpg", ".organize-undo.json"})

    def test_by_type_date_recursive_refiles_loose_and_wrong_category(self) -> None:
        # Loose in its category (no date level yet) and filed under the
        # wrong category: both are collected and filed properly. A
        # file already in <own category>/YYYY/MM/ stays put.
        loose = self.make_file("images/loose.jpg")
        set_mtime(loose, 2024, 3)
        wrong = self.make_file("docs/2024/03/wrong.jpg")
        set_mtime(wrong, 2024, 3)
        done = self.make_file("images/2024/03/done.jpg")
        set_mtime(done, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-type-date", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "images/2024/03/loose.jpg",
                "images/2024/03/wrong.jpg",
                "images/2024/03/done.jpg",
                ".organize-undo.json",
            },
        )

    def test_by_type_date_undo_restores(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        g = self.make_file("sub/report.pdf")
        set_mtime(g, 2023, 2)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-type-date", "--recursive")
        self.assertEqual(code, 0)
        self.assertIn("images/2024/06/photo.jpg", self.tree())
        self.assertIn("docs/2023/02/report.pdf", self.tree())
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg", "sub/report.pdf"})

    def test_by_type_date_composes_with_by_extension_and_copy(self) -> None:
        f = self.make_file("photo.jpg")
        set_mtime(f, 2024, 6)
        g = self.make_file("notes.txt")
        set_mtime(g, 2024, 6)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-type-date",
            "--by-extension", "--copy")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.tree(),
            {
                "photo.jpg", "notes.txt",
                "images/2024/06/jpg/photo.jpg",
                "docs/2024/06/txt/notes.txt",
                ".organize-undo.json",
            },
        )
        # Undo of the copy run deletes the copies, keeps originals.
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg", "notes.txt"})

    def test_by_type_date_collision_gets_suffix(self) -> None:
        existing = self.make_file("images/2024/06/photo.jpg", "old")
        set_mtime(existing, 2024, 6)
        incoming = self.make_file("photo.jpg", "new")
        set_mtime(incoming, 2024, 6)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-type-date")
        self.assertEqual(code, 0, out)
        self.assertEqual(
            (self.folder / "images/2024/06/photo.jpg").read_text(), "old")
        self.assertEqual(
            (self.folder / "images/2024/06/photo-1.jpg").read_text(), "new")
        self.assertIn("Renamed to avoid overwriting", out)

    def test_by_type_date_conflicts_exit_2(self) -> None:
        self.make_file("photo.jpg")
        for other in ("--by-date", "--by-size", "--flatten"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--by-type-date", other)
            self.assertEqual(code, 2, other)
            self.assertIn("cannot be combined", err)
            self.assertEqual(self.tree(), {"photo.jpg"})

    # -- broken symlink at the destination (bug fix) ---------------------
    #
    # exists() is False for a broken symlink, so unique_destination()
    # used to return the symlink's own path and the move destroyed it
    # (and --copy wrote through it). Same class in --undo: a broken
    # symlink at the original location was moved over.

    def test_broken_symlink_at_destination_is_not_overwritten(self) -> None:
        self.make_file("photo.jpg", "new")
        (self.folder / "images").mkdir()
        os.symlink("gone-target.jpg", self.folder / "images/photo.jpg")
        code, out, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out)
        link = self.folder / "images/photo.jpg"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), "gone-target.jpg")
        self.assertEqual(
            (self.folder / "images/photo-1.jpg").read_text(), "new")
        self.assertIn("Renamed to avoid overwriting", out)

    def test_broken_symlink_at_destination_copy_does_not_write_through(self) -> None:
        self.make_file("photo.jpg", "new")
        (self.folder / "images").mkdir()
        os.symlink("gone-target.jpg", self.folder / "images/photo.jpg")
        code, out, _ = self.run_main(self.folder, "--apply", "--copy")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.folder / "images/photo.jpg").is_symlink())
        # The symlink target must not have been created by the copy.
        self.assertFalse((self.folder / "images/gone-target.jpg").exists())
        self.assertEqual(
            (self.folder / "images/photo-1.jpg").read_text(), "new")
        self.assertEqual((self.folder / "photo.jpg").read_text(), "new")

    def test_undo_broken_symlink_at_original_blocks_restore(self) -> None:
        self.make_file("photo.jpg", "img")
        code, _, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0)
        os.symlink("gone-target.jpg", self.folder / "photo.jpg")
        code, _, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        # Symlink untouched, organized file untouched, entry kept.
        self.assertTrue((self.folder / "photo.jpg").is_symlink())
        self.assertEqual(
            (self.folder / "images/photo.jpg").read_text(), "img")
        self.assertTrue((self.folder / ".organize-undo.json").exists())
        # Remove the blocker: the retry now succeeds.
        (self.folder / "photo.jpg").unlink()
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"photo.jpg"})


    # -- --max-depth (v1.13.0) ------------------------------------------
    # Depth 1 = files directly in the folder, depth 2 adds immediate
    # subfolders, and so on (find(1) style). On its own it activates
    # limited recursion.

    def build_tree(self) -> None:
        self.make_file("top.jpg")
        self.make_file("sub/mid.jpg")
        self.make_file("sub/deeper/deep.jpg")

    def test_version_is_1_17_0(self) -> None:
        self.assertEqual(organize.__version__, "1.17.0")

    def test_max_depth_1_is_top_level_only(self) -> None:
        self.build_tree()
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--max-depth", "1")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "images/top.jpg", "sub/mid.jpg", "sub/deeper/deep.jpg",
            ".organize-undo.json"})

    def test_max_depth_2_adds_immediate_subfolders(self) -> None:
        self.build_tree()
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--max-depth", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("Max depth: 2", out)
        self.assertEqual(self.tree(), {
            "images/top.jpg", "images/mid.jpg",
            "sub/deeper/deep.jpg", ".organize-undo.json"})

    def test_max_depth_without_recursive_activates_limited_recursion(self) -> None:
        self.build_tree()
        code, out, _ = self.run_main(
            self.folder, "--apply", "--max-depth", "2")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "images/top.jpg", "images/mid.jpg",
            "sub/deeper/deep.jpg", ".organize-undo.json"})

    def test_max_depth_dry_run_lists_only_within_depth(self) -> None:
        self.build_tree()
        code, out, _ = self.run_main(self.folder, "--max-depth", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("sub/mid.jpg", out)
        self.assertNotIn("deep.jpg", out)
        self.assertEqual(self.tree(), {
            "top.jpg", "sub/mid.jpg", "sub/deeper/deep.jpg"})

    def test_max_depth_invalid_values_exit_2(self) -> None:
        self.build_tree()
        for bad in ("0", "-1"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--max-depth", bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("--max-depth must be an integer >= 1", err)
        for bad in ("abc", "1.5"):
            # argparse type=int rejects these with SystemExit(2).
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    organize.main([str(self.folder), "--max-depth", bad])
            self.assertEqual(ctx.exception.code, 2, bad)
        self.assertEqual(self.tree(), {
            "top.jpg", "sub/mid.jpg", "sub/deeper/deep.jpg"})

    def test_max_depth_composes_with_exclude_only_and_copy(self) -> None:
        self.make_file("sub/keep.jpg")
        self.make_file("sub/skip.jpg")
        self.make_file("sub/note.txt")
        self.make_file("sub/deeper/deep.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--max-depth", "2", "--copy",
            "--only-images", "--exclude", "skip.jpg")
        self.assertEqual(code, 0, out)
        # Originals stay (--copy); only keep.jpg was copied.
        self.assertEqual(self.tree(), {
            "sub/keep.jpg", "sub/skip.jpg", "sub/note.txt",
            "sub/deeper/deep.jpg", "images/keep.jpg",
            ".organize-undo.json"})

    def test_max_depth_composes_with_by_type_date(self) -> None:
        f = self.make_file("sub/photo.jpg")
        set_mtime(f, 2024, 3)
        deep = self.make_file("sub/deeper/deep.jpg")
        set_mtime(deep, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--max-depth", "2", "--by-type-date")
        self.assertEqual(code, 0, out)
        self.assertIn("images", self.dirs())
        self.assertTrue((self.folder / "sub/deeper/deep.jpg").exists())
        moved = [t for t in self.tree() if t.endswith("photo.jpg")]
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0].startswith("images/"), moved)

    def test_max_depth_limits_flatten(self) -> None:
        self.make_file("sub/mid.jpg")
        self.make_file("sub/deeper/deep.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--max-depth", "2")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "mid.jpg", "sub/deeper/deep.jpg", ".organize-undo.json"})
        # sub/ still holds deeper/, so it is kept.
        self.assertIn("sub", self.dirs())

    def test_max_depth_undo_restores_and_deeper_untouched(self) -> None:
        self.build_tree()
        code, _, _ = self.run_main(
            self.folder, "--apply", "--max-depth", "2")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "top.jpg", "sub/mid.jpg", "sub/deeper/deep.jpg"})

    def test_collect_files_max_depth_api(self) -> None:
        self.build_tree()
        files = organize.collect_files(self.folder, False, max_depth=2)
        self.assertEqual(
            {str(f.relative_to(self.folder)) for f in files},
            {"top.jpg", "sub/mid.jpg"})
        with self.assertRaises(ValueError):
            organize.collect_files(self.folder, True, max_depth=0)


    # -- --min-size overflow (v1.13.0 fix) ------------------------------
    # A --min-size so large it overflowed to infinity (hundreds of
    # digits, or a big number times a TB multiplier) reached int(inf)
    # and crashed with an uncaught OverflowError traceback instead of
    # a clean exit 2.

    def test_parse_size_huge_raises_value_error(self) -> None:
        for bad in ("9" * 400, "9" * 400 + "MB", "1" + "0" * 320 + "TB"):
            with self.assertRaises(ValueError, msg=bad[:20]):
                organize.parse_size(bad)

    def test_min_size_huge_cli_exits_2_no_traceback(self) -> None:
        self.make_file("photo.jpg")
        code, _, err = self.run_main(
            self.folder, "--apply", "--min-size", "9" * 400 + "MB")
        self.assertEqual(code, 2)
        self.assertIn("too large", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- --by-owner (v1.14.0) ------------------------------------------
    # One folder per file owner: username from pwd.getpwuid, else the
    # numeric uid as a string.

    def current_owner(self) -> str:
        return organize.owner_folder_for_uid(os.getuid())

    def test_by_owner_groups_by_owner(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        code, out, _ = self.run_main(self.folder, "--apply", "--by-owner")
        self.assertEqual(code, 0, out)
        self.assertIn("Sort by owner", out)
        owner = self.current_owner()
        self.assertEqual(self.tree(), {
            f"{owner}/photo.jpg", f"{owner}/report.pdf",
            ".organize-undo.json"})

    def test_by_owner_dry_run_moves_nothing(self) -> None:
        self.make_file("photo.jpg")
        code, out, _ = self.run_main(self.folder, "--by-owner")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.current_owner()}/photo.jpg", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_by_owner_rerun_recursive_is_noop(self) -> None:
        self.make_file("photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--by-owner")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-owner", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)

    def test_by_owner_recursive_refiles_wrong_owner_folder(self) -> None:
        owner = self.current_owner()
        wrong = "someone-else" if owner != "someone-else" else "other-user"
        self.make_file(f"{wrong}/photo.jpg")
        self.make_file(f"{owner}/nested/report.pdf")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-owner", "--recursive")
        self.assertEqual(code, 0, out)
        # Wrong-owner file re-filed; already-sorted nested file left.
        self.assertEqual(self.tree(), {
            f"{owner}/photo.jpg", f"{owner}/nested/report.pdf",
            ".organize-undo.json"})

    def test_by_owner_undo_restores(self) -> None:
        self.make_file("photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--by-owner")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_by_owner_composes_with_by_extension_and_copy(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("report.pdf")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-owner", "--by-extension",
            "--copy")
        self.assertEqual(code, 0, out)
        owner = self.current_owner()
        self.assertEqual(self.tree(), {
            "photo.jpg", "report.pdf",
            f"{owner}/jpg/photo.jpg", f"{owner}/pdf/report.pdf",
            ".organize-undo.json"})

    def test_by_owner_conflicts_exit_2(self) -> None:
        self.make_file("photo.jpg")
        for flag in ("--by-date", "--by-type-date", "--by-size",
                     "--flatten"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--by-owner", flag)
            self.assertEqual(code, 2, flag)
            self.assertIn("--by-owner", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_owner_folder_falls_back_to_uid_string(self) -> None:
        organize._owner_folder_cache.pop(424242, None)
        if pwd is not None:
            with mock.patch.object(
                    organize.pwd, "getpwuid", side_effect=KeyError):
                self.assertEqual(
                    organize.owner_folder_for_uid(424242), "424242")
        else:  # pragma: no cover - non-Unix
            self.assertEqual(
                organize.owner_folder_for_uid(424242), "424242")
        organize._owner_folder_cache.pop(424242, None)

    def test_owner_folder_sanitizes_username(self) -> None:
        if pwd is None:
            self.skipTest("pwd unavailable")
        fake = mock.Mock()
        fake.pw_name = "../evil/user"
        organize._owner_folder_cache.pop(424243, None)
        with mock.patch.object(
                organize.pwd, "getpwuid", return_value=fake):
            name = organize.owner_folder_for_uid(424243)
        organize._owner_folder_cache.pop(424243, None)
        self.assertNotIn("/", name)
        self.assertFalse(name.startswith("."))
        self.assertNotIn(name, (".", ".."))

    # -- --report-only (v1.14.0) ---------------------------------------
    # Counts/sizes per destination folder; moves nothing, no log.

    def test_report_only_category_summary_moves_nothing(self) -> None:
        self.make_file("photo.jpg", "xxxx")   # 4 B
        self.make_file("pic.png", "yy")       # 2 B
        self.make_file("report.pdf", "zzz")   # 3 B
        code, out, _ = self.run_main(self.folder, "--report-only")
        self.assertEqual(code, 0, out)
        self.assertIn("REPORT ONLY", out)
        self.assertIn("images: 2 file(s), 6 B", out)
        self.assertIn("docs: 1 file(s), 3 B", out)
        self.assertIn("Total: 3 file(s), 9 B in 2 destination", out)
        self.assertEqual(self.tree(),
                         {"photo.jpg", "pic.png", "report.pdf"})

    def test_report_only_by_owner_and_by_date_grouping(self) -> None:
        photo = self.make_file("photo.jpg", "xxxx")
        set_mtime(photo, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--by-owner")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.current_owner()}: 1 file(s), 4 B", out)
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--by-date")
        self.assertEqual(code, 0, out)
        label = expected_date_dir(photo).as_posix()
        self.assertIn(f"{label}: 1 file(s), 4 B", out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_report_only_respects_filters_and_exclude(self) -> None:
        self.make_file("photo.jpg", "xxxx")
        self.make_file("skip.jpg", "yy")
        self.make_file("report.pdf", "zzz")
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--only-images",
            "--exclude", "skip.jpg")
        self.assertEqual(code, 0, out)
        self.assertIn("images: 1 file(s), 4 B", out)
        self.assertNotIn("docs:", out)
        self.assertEqual(self.tree(),
                         {"photo.jpg", "skip.jpg", "report.pdf"})

    def test_report_only_flatten_and_empty(self) -> None:
        code, out, _ = self.run_main(self.folder, "--report-only")
        self.assertEqual(code, 0, out)
        self.assertIn("Total: 0 file(s), 0 B in 0 destination", out)
        self.make_file("sub/photo.jpg", "xxxx")
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--flatten")
        self.assertEqual(code, 0, out)
        self.assertIn("(top level): 1 file(s), 4 B", out)
        self.assertEqual(self.tree(), {"sub/photo.jpg"})

    def test_report_only_conflicts_exit_2(self) -> None:
        self.make_file("photo.jpg")
        for extra in (("--apply",), ("--copy",), ("--undo",)):
            code, _, err = self.run_main(
                self.folder, "--report-only", *extra)
            self.assertEqual(code, 2, extra)
            self.assertIn("--report-only", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- self-blocking destination bug (v1.14.0 fix) -------------------
    # A file literally called "other" is destined for other/other,
    # but mkdir("other") failed while the file itself sat there, so
    # it and everything headed for other/ failed every run (0 moved,
    # exit 1). Blocker chains ("images" -> other/images while
    # "other" -> other/other) failed the same way.

    def test_file_named_other_self_blocker_moves_and_undoes(self) -> None:
        self.make_file("other", "blocker")
        self.make_file("a.xyz", "y")
        code, out, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {
            "other/other", "other/a.xyz", ".organize-undo.json"})
        self.assertEqual(
            (self.folder / "other/other").read_text(), "blocker")
        code, out, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {"other", "a.xyz"})
        self.assertEqual((self.folder / "other").read_text(), "blocker")

    def test_blocker_chain_images_and_other(self) -> None:
        self.make_file("images", "img-blocker")
        self.make_file("other", "other-blocker")
        self.make_file("a.jpg", "z")
        code, out, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {
            "other/images", "other/other", "images/a.jpg",
            ".organize-undo.json"})
        code, out, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {"images", "other", "a.jpg"})

    def test_file_named_tiny_self_blocker_by_size(self) -> None:
        self.make_file("tiny", "x")
        code, out, err = self.run_main(
            self.folder, "--apply", "--by-size")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {"tiny/tiny", ".organize-undo.json"})
        code, out, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.tree(), {"tiny"})

    def test_self_blocker_copy_still_fails_cleanly(self) -> None:
        # --copy must keep the original, so a file "other" and a
        # folder other/ genuinely cannot coexist: the copy fails
        # per-file (exit 1) and the original is untouched.
        self.make_file("other", "blocker")
        code, _, err = self.run_main(
            self.folder, "--apply", "--copy")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.tree(), {"other"})
        self.assertEqual((self.folder / "other").read_text(), "blocker")

    # -- --by-permission (v1.15.0) --------------------------------------
    # private (no group/other bits) > executable (any x bit) >
    # read-only (no write bit) > writable (the rest), in that order.

    def make_file_mode(self, rel: str, mode: int) -> Path:
        path = self.make_file(rel)
        os.chmod(path, mode)
        return path

    def test_permission_folder_for_mode_classes_and_precedence(self) -> None:
        cases = {
            0o600: "private", 0o700: "private",  # 0700: private beats x
            0o400: "private", 0o000: "private", 0o100: "private",
            0o755: "executable", 0o775: "executable",
            0o711: "executable", 0o111: "executable",
            0o444: "read-only", 0o440: "read-only", 0o404: "read-only",
            0o644: "writable", 0o664: "writable", 0o666: "writable",
            0o622: "writable", 0o222: "writable",
        }
        for mode, expected in cases.items():
            self.assertEqual(
                organize.permission_folder_for_mode(mode), expected,
                oct(mode))
        # setuid bit does not change the class
        self.assertEqual(
            organize.permission_folder_for_mode(0o4755), "executable")

    def test_by_permission_sorts_into_class_folders(self) -> None:
        self.make_file_mode("secret.txt", 0o600)
        self.make_file_mode("run.sh", 0o755)
        self.make_file_mode("locked.pdf", 0o444)
        self.make_file_mode("notes.txt", 0o644)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-permission")
        self.assertEqual(code, 0, out)
        self.assertIn("Sort by permission", out)
        self.assertEqual(self.tree(), {
            "private/secret.txt", "executable/run.sh",
            "read-only/locked.pdf", "writable/notes.txt",
            ".organize-undo.json"})

    def test_by_permission_dry_run_and_undo(self) -> None:
        self.make_file_mode("secret.txt", 0o600)
        code, out, _ = self.run_main(self.folder, "--by-permission")
        self.assertEqual(code, 0, out)
        self.assertIn("private/secret.txt", out)
        self.assertEqual(self.tree(), {"secret.txt"})
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-permission")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"secret.txt"})

    def test_by_permission_composes_with_by_extension_and_report(self) -> None:
        self.make_file_mode("run.sh", 0o755)
        self.make_file_mode("tool.py", 0o755)
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--by-permission")
        self.assertEqual(code, 0, out)
        self.assertIn("executable: 2 file(s)", out)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-permission", "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "executable/sh/run.sh", "executable/py/tool.py",
            ".organize-undo.json"})

    def test_by_permission_rerun_noop_and_wrong_class_refiled(self) -> None:
        self.make_file_mode("notes.txt", 0o644)
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-permission")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-permission", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        # Mode changed after filing: recursive run re-files it.
        os.chmod(self.folder / "writable/notes.txt", 0o600)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-permission", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "private/notes.txt", ".organize-undo.json"})

    def test_by_permission_conflicts_exit_2(self) -> None:
        self.make_file("photo.jpg")
        for flag in ("--by-date", "--by-type-date", "--by-size",
                     "--by-owner", "--flatten"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--by-permission", flag)
            self.assertEqual(code, 2, flag)
            self.assertIn("--by-permission", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- --watch (v1.15.0) ----------------------------------------------
    # Polling loop; tests bound it with max_cycles / fake sleep.

    def test_watch_requires_apply_and_rejects_bad_combos(self) -> None:
        self.make_file("photo.jpg")
        for extra in ((), ("--apply", "--undo"),
                      ("--apply", "--report-only"),
                      ("--apply", "--copy")):
            code, _, err = self.run_main(
                self.folder, "--watch", *extra)
            self.assertEqual(code, 2, extra)
            self.assertIn("--watch", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_watch_interval_validation(self) -> None:
        self.make_file("photo.jpg")
        for argv in (("--watch-interval", "5"),
                     ("--apply", "--watch", "--watch-interval", "0"),
                     ("--apply", "--watch", "--watch-interval", "-1"),
                     ("--apply", "--watch", "--watch-interval", "nan"),
                     ("--apply", "--watch", "--watch-interval", "inf")):
            code, _, err = self.run_main(self.folder, *argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("--watch-interval", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_watch_loop_organizes_new_files_without_looping(self) -> None:
        self.make_file("first.jpg")
        log = self.folder / "mylog.json"
        created = []

        def fake_sleep(_interval: float) -> None:
            if not created:
                created.append(True)
                self.make_file("second.jpg")

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = organize.watch_loop(
                self.folder, 0.01,
                lambda: organize.main(
                    [str(self.folder), "--apply", "--recursive",
                     "--log", str(log)]),
                max_cycles=4, sleep=fake_sleep)
        self.assertEqual(code, 0)
        # Both files filed exactly once; the custom log inside the
        # folder and the created images/ folder were never organized
        # (no photo-1.jpg duplicates from re-polling own output).
        self.assertEqual(self.tree(), {
            "images/first.jpg", "images/second.jpg", "mylog.json"})

    def test_watch_loop_ctrl_c_exits_cleanly(self) -> None:
        def interrupting_sleep(_interval: float) -> None:
            raise KeyboardInterrupt

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = organize.watch_loop(
                self.folder, 0.01, lambda: 0,
                sleep=interrupting_sleep)
        self.assertEqual(code, 0)
        self.assertIn("Watch stopped", stdout.getvalue())

    def test_watch_cli_dispatches_with_interval(self) -> None:
        self.make_file("photo.jpg")
        with mock.patch.object(
                organize, "watch_loop", return_value=0) as watch:
            code, _, _ = self.run_main(
                self.folder, "--apply", "--watch",
                "--watch-interval", "0.5")
        self.assertEqual(code, 0)
        self.assertEqual(watch.call_args.args[0], self.folder)
        self.assertEqual(watch.call_args.args[1], 0.5)

    def test_watch_with_by_permission(self) -> None:
        self.make_file_mode("secret.txt", 0o600)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = organize.watch_loop(
                self.folder, 0.01,
                lambda: organize.main(
                    [str(self.folder), "--apply", "--by-permission"]),
                max_cycles=2, sleep=lambda _i: None)
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "private/secret.txt", ".organize-undo.json"})

    # -- --exclude path-glob bug (v1.15.0 fix) --------------------------
    # "sub/*.jpg" used to exclude sub/deep/b.jpg too: fnmatch's "*"
    # crosses "/". Relative-path patterns now match segment-wise.

    def test_exclude_path_pattern_does_not_cross_directories(self) -> None:
        self.make_file("sub/a.jpg")
        self.make_file("sub/deep/b.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive",
            "--exclude", "sub/*.jpg")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "sub/a.jpg", "images/b.jpg", ".organize-undo.json"})

    def test_exclude_double_star_matches_any_depth(self) -> None:
        self.make_file("sub/a.jpg")
        self.make_file("sub/deep/b.jpg")
        self.make_file("top.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive",
            "--exclude", "sub/**/*.jpg")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "sub/a.jpg", "sub/deep/b.jpg", "images/top.jpg",
            ".organize-undo.json"})
        self.assertFalse(organize.matches_exclude(
            self.folder / "sub/deep/b.jpg", self.folder, ["sub/*.jpg"]))
        self.assertTrue(organize.matches_exclude(
            self.folder / "sub/deep/b.jpg", self.folder,
            ["sub/**/*.jpg"]))

    # -- --by-mime (v1.16.0) ---------------------------------------------
    # <type>/<subtype>/ folders from the extension's MIME type
    # (curated map first, then mimetypes; unknown/unknown fallback).

    def test_by_mime_sorts_into_type_subtype_folders(self) -> None:
        self.make_file("photo.jpg")
        self.make_file("pic.png")
        self.make_file("notes.txt")
        self.make_file("report.pdf")
        self.make_file("song.mp3")
        self.make_file("weird.qqq")
        self.make_file("README")
        code, out, _ = self.run_main(self.folder, "--apply", "--by-mime")
        self.assertEqual(code, 0, out)
        self.assertIn("Sort by MIME type", out)
        self.assertEqual(self.tree(), {
            "image/jpeg/photo.jpg", "image/png/pic.png",
            "text/plain/notes.txt", "application/pdf/report.pdf",
            "audio/mpeg/song.mp3", "unknown/unknown/weird.qqq",
            "unknown/unknown/README", ".organize-undo.json"})

    def test_mime_type_for_curated_and_fallback(self) -> None:
        cases = {
            "a.JPG": "image/jpeg", "a.svg": "image/svg+xml",
            # Curated: .ts is TypeScript code here, not a video
            # stream; .key is Keynote, not a PGP key; .rs is Rust.
            "a.ts": "text/typescript",
            "a.key": "application/vnd.apple.keynote",
            "a.rs": "text/rust",
            "a.tar.gz": "application/gzip",
            "a.qqq": "unknown/unknown", "README": "unknown/unknown",
        }
        for name, expected in cases.items():
            self.assertEqual(
                organize.mime_type_for(Path(name)), expected, name)
        self.assertEqual(
            organize.mime_folder_parts(Path("photo.jpg")),
            ("image", "jpeg"))

    def test_by_mime_dry_run_and_undo(self) -> None:
        self.make_file("photo.jpg")
        code, out, _ = self.run_main(self.folder, "--by-mime")
        self.assertEqual(code, 0, out)
        self.assertIn("image/jpeg/photo.jpg", out)
        self.assertEqual(self.tree(), {"photo.jpg"})
        code, _, _ = self.run_main(self.folder, "--apply", "--by-mime")
        self.assertEqual(code, 0)
        # Sort/dedupe flags are ignored with --undo: the log rules.
        code, out, _ = self.run_main(
            self.folder, "--undo", "--by-mime", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_by_mime_rerun_noop_and_wrong_mime_refiled(self) -> None:
        self.make_file("photo.jpg")
        code, _, _ = self.run_main(self.folder, "--apply", "--by-mime")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-mime", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        # Filed under the wrong MIME folder by hand: re-filed.
        self.make_file("text/plain/pic.png")
        self.make_file("image/jpeg/nested/deep.jpg")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-mime", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "image/jpeg/photo.jpg", "image/png/pic.png",
            "image/jpeg/nested/deep.jpg", ".organize-undo.json"})

    def test_by_mime_composes_with_extension_copy_report(self) -> None:
        self.make_file("photo.jpg", "xxxx")
        self.make_file("notes.txt", "yy")
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--by-mime")
        self.assertEqual(code, 0, out)
        self.assertIn("image/jpeg: 1 file(s), 4 B", out)
        self.assertIn("text/plain: 1 file(s), 2 B", out)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-mime", "--by-extension",
            "--copy")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "photo.jpg", "notes.txt",
            "image/jpeg/jpg/photo.jpg", "text/plain/txt/notes.txt",
            ".organize-undo.json"})

    def test_by_mime_conflicts_exit_2(self) -> None:
        self.make_file("photo.jpg")
        for flag in ("--by-date", "--by-type-date", "--by-size",
                     "--by-owner", "--by-permission", "--flatten"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--by-mime", flag)
            self.assertEqual(code, 2, flag)
            self.assertIn("--by-mime", err)
        self.assertEqual(self.tree(), {"photo.jpg"})

    # -- --dedupe-names (v1.16.0) -----------------------------------------
    # A destination name (or -N variant) already holding byte-identical
    # content: skip the incoming file, leave the source, log nothing.
    # Different content still gets the numeric suffix.

    def test_dedupe_names_skips_identical_destination(self) -> None:
        self.make_file("images/photo.jpg", "same")
        self.make_file("photo.jpg", "same")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("identical duplicate already exists at "
                      "images/photo.jpg", out)
        self.assertIn("0 of 0 file(s) moved", out)
        # Source left exactly where it was; no photo-1.jpg, no log.
        self.assertEqual(self.tree(), {"images/photo.jpg", "photo.jpg"})

    def test_dedupe_names_dry_run_shows_skip(self) -> None:
        self.make_file("images/photo.jpg", "same")
        self.make_file("photo.jpg", "same")
        code, out, _ = self.run_main(self.folder, "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("identical duplicate", out)
        self.assertIn("0 file(s) would be moved", out)
        self.assertEqual(self.tree(), {"images/photo.jpg", "photo.jpg"})

    def test_dedupe_names_checks_suffixed_variants(self) -> None:
        # Intended name holds different content, but photo-1.jpg
        # already holds the identical bytes: no photo-2.jpg pile-up.
        self.make_file("images/photo.jpg", "different")
        self.make_file("images/photo-1.jpg", "same")
        self.make_file("photo.jpg", "same")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("images/photo-1.jpg", out)
        self.assertEqual(self.tree(), {
            "images/photo.jpg", "images/photo-1.jpg", "photo.jpg"})

    def test_dedupe_names_different_content_still_suffixes(self) -> None:
        self.make_file("images/photo.jpg", "different")
        self.make_file("photo.jpg", "same-size!")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("Renamed to avoid overwriting (1):", out)
        self.assertEqual(self.tree(), {
            "images/photo.jpg", "images/photo-1.jpg",
            ".organize-undo.json"})

    def test_dedupe_names_same_run_duplicate(self) -> None:
        self.make_file("a/photo.jpg", "same")
        self.make_file("b/photo.jpg", "same")
        self.make_file("c/photo.jpg", "different")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("skipping b/photo.jpg", out)
        self.assertEqual(self.tree(), {
            "images/photo.jpg", "b/photo.jpg", "images/photo-1.jpg",
            ".organize-undo.json"})
        log = json.loads(
            (self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 2)  # b/ not logged
        # Undo restores the two moved files; the duplicate stayed.
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {
            "a/photo.jpg", "b/photo.jpg", "c/photo.jpg"})

    def test_dedupe_names_with_flatten_keeps_subfolder(self) -> None:
        self.make_file("photo.jpg", "same")
        self.make_file("sub/photo.jpg", "same")
        self.make_file("gone/report.pdf", "doc")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--flatten", "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "photo.jpg", "sub/photo.jpg", "report.pdf",
            ".organize-undo.json"})
        # sub/ still holds the skipped duplicate, so it is kept;
        # gone/ was emptied and removed.
        self.assertEqual(self.dirs(), {"sub"})

    def test_dedupe_names_with_copy_and_by_mime(self) -> None:
        # --copy alone would create image/jpeg/photo-2.jpg here
        # (identical to photo-1.jpg); --dedupe-names skips it.
        self.make_file("image/jpeg/photo.jpg", "different")
        self.make_file("image/jpeg/photo-1.jpg", "same")
        self.make_file("photo.jpg", "same")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--copy", "--by-mime",
            "--dedupe-names")
        self.assertEqual(code, 0, out)
        self.assertIn("identical duplicate", out)
        self.assertEqual(self.tree(), {
            "image/jpeg/photo.jpg", "image/jpeg/photo-1.jpg",
            "photo.jpg"})

    def test_dedupe_names_with_rename_pattern_and_report(self) -> None:
        a = self.make_file("a.jpg", "same")
        set_mtime(a, 2024, 3)
        b = self.make_file("b.jpg", "same")
        set_mtime(b, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--dedupe-names",
            "--rename-pattern", "{date}{ext}")
        self.assertEqual(code, 0, out)
        # Both rename to 2024-03-15.jpg with identical bytes: the
        # report counts only the one that would actually land.
        self.assertIn("images: 1 file(s)", out)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--dedupe-names",
            "--rename-pattern", "{date}{ext}")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "images/2024-03-15.jpg", "b.jpg", ".organize-undo.json"})

    def test_watch_with_by_mime_and_dedupe_names(self) -> None:
        self.make_file("image/jpeg/photo.jpg", "same")
        self.make_file("photo.jpg", "same")
        self.make_file("notes.txt", "doc")
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = organize.watch_loop(
                self.folder, 0.01,
                lambda: organize.main(
                    [str(self.folder), "--apply", "--by-mime",
                     "--dedupe-names"]),
                max_cycles=2, sleep=lambda _i: None)
        self.assertEqual(code, 0)
        # notes.txt filed once; the duplicate stays put and is
        # re-reported each poll, never suffixed into photo-1.jpg.
        self.assertEqual(self.tree(), {
            "image/jpeg/photo.jpg", "photo.jpg",
            "text/plain/notes.txt", ".organize-undo.json"})
        self.assertEqual(
            stdout.getvalue().count("identical duplicate"), 2)

    # -- undo replaced-file bug (v1.16.0 fix) ------------------------------
    # Only regular files are ever moved, so a directory or symlink
    # sitting at the destination afterwards replaced the moved file.
    # --undo used to move that directory/symlink back to the original
    # location, report success, and delete the log.

    def test_undo_directory_replacing_moved_file_is_skipped(self) -> None:
        self.make_file("photo.jpg", "img")
        code, _, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0)
        (self.folder / "images/photo.jpg").unlink()
        self.make_file("images/photo.jpg/inside.txt", "not the photo")
        code, out, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1, out + err)
        self.assertIn("no longer a regular file", err)
        # Directory untouched, nothing restored over it, entry kept.
        self.assertEqual(self.tree(), {
            "images/photo.jpg/inside.txt", ".organize-undo.json"})
        self.assertTrue((self.folder / ".organize-undo.json").exists())

    def test_undo_symlink_replacing_moved_file_is_skipped(self) -> None:
        self.make_file("photo.jpg", "img")
        self.make_file("other.txt", "other")
        code, _, _ = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 0)
        (self.folder / "images/photo.jpg").unlink()
        os.symlink("../docs/other.txt", self.folder / "images/photo.jpg")
        code, out, err = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 1, out + err)
        self.assertIn("no longer a regular file", err)
        # Symlink and the doc (restored first, reverse order) intact;
        # only the photo entry remains in the log for a retry.
        self.assertTrue((self.folder / "images/photo.jpg").is_symlink())
        self.assertEqual(
            (self.folder / "other.txt").read_text(), "other")
        entries = json.loads(
            (self.folder / ".organize-undo.json").read_text())["moves"]
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0]["from"].endswith("photo.jpg"))

    # -- --by-content-hash (v1.17.0) --------------------------------------
    # <prefix>/ folders: first two hex chars of the SHA-256.
    # Identical contents land together; empty/unreadable files are
    # skipped with a warning.

    def hash_prefix(self, content: str) -> str:
        return hashlib.sha256(content.encode()).hexdigest()[:2]

    def test_by_content_hash_sorts_by_sha256_prefix(self) -> None:
        self.make_file("a.txt", "hello")
        self.make_file("b.txt", "hello")   # identical: same folder
        self.make_file("c.txt", "world")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash")
        self.assertEqual(code, 0, out)
        self.assertIn("Sort by content hash", out)
        hello = self.hash_prefix("hello")
        world = self.hash_prefix("world")
        self.assertEqual(self.tree(), {
            f"{hello}/a.txt", f"{hello}/b.txt", f"{world}/c.txt",
            ".organize-undo.json"})

    def test_content_hash_prefix_unit_and_empty(self) -> None:
        f = self.make_file("a.txt", "hello")
        self.assertEqual(
            organize.content_hash_prefix(f), self.hash_prefix("hello"))
        self.assertEqual(len(organize.content_hash_prefix(f)), 2)
        empty = self.make_file("empty.txt", "")
        self.assertIsNone(organize.content_hash_prefix(empty))

    def test_by_content_hash_empty_file_skipped_with_warning(self) -> None:
        self.make_file("a.txt", "hello")
        self.make_file("empty.txt", "")
        code, out, err = self.run_main(
            self.folder, "--apply", "--by-content-hash")
        self.assertEqual(code, 0, out + err)
        self.assertIn("empty file, nothing to hash", err)
        self.assertEqual(self.tree(), {
            f"{self.hash_prefix('hello')}/a.txt", "empty.txt",
            ".organize-undo.json"})

    def test_by_content_hash_unreadable_file_skipped(self) -> None:
        self.make_file("good.txt", "hello")
        self.make_file("bad.txt", "world")
        real = organize.content_hash_prefix

        def flaky(path: Path) -> str | None:
            if path.name == "bad.txt":
                raise PermissionError("denied")
            return real(path)

        with mock.patch.object(
                organize, "content_hash_prefix", side_effect=flaky):
            code, out, err = self.run_main(
                self.folder, "--apply", "--by-content-hash")
        self.assertEqual(code, 0, out + err)
        self.assertIn("could not read file contents", err)
        self.assertEqual(self.tree(), {
            f"{self.hash_prefix('hello')}/good.txt", "bad.txt",
            ".organize-undo.json"})

    def test_by_content_hash_dry_run_and_undo(self) -> None:
        self.make_file("a.txt", "hello")
        code, out, _ = self.run_main(self.folder, "--by-content-hash")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.hash_prefix('hello')}/a.txt", out)
        self.assertEqual(self.tree(), {"a.txt"})
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--undo", "--by-content-hash")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {"a.txt"})

    def test_by_content_hash_rerun_noop_and_wrong_prefix_refiled(
            self) -> None:
        self.make_file("a.txt", "hello")
        code, _, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash")
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)
        # Filed under a wrong prefix folder by hand: re-filed.
        wrong = "00" if self.hash_prefix("world") != "00" else "ff"
        self.make_file(f"{wrong}/c.txt", "world")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash", "--recursive")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.hash_prefix('world')}/c.txt", self.tree())
        self.assertNotIn(f"{wrong}/c.txt", self.tree())

    def test_by_content_hash_composes_extension_copy_exclude_report(
            self) -> None:
        self.make_file("a.txt", "hello")
        self.make_file("skip.tmp", "world")
        code, out, _ = self.run_main(
            self.folder, "--report-only", "--by-content-hash",
            "--exclude", "*.tmp")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{self.hash_prefix('hello')}: 1 file(s), 5 B", out)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--by-content-hash",
            "--by-extension", "--copy", "--exclude", "*.tmp")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "a.txt", "skip.tmp",
            f"{self.hash_prefix('hello')}/txt/a.txt",
            ".organize-undo.json"})

    def test_by_content_hash_conflicts_exit_2(self) -> None:
        self.make_file("a.txt", "hello")
        for flag in ("--by-date", "--by-type-date", "--by-size",
                     "--by-owner", "--by-permission", "--by-mime",
                     "--flatten"):
            code, _, err = self.run_main(
                self.folder, "--apply", "--by-content-hash", flag)
            self.assertEqual(code, 2, flag)
            self.assertIn("--by-content-hash", err)
        self.assertEqual(self.tree(), {"a.txt"})

    # -- --report-json (v1.17.0) -------------------------------------------
    # stdout is exactly one JSON document; warnings stay on stderr.

    def test_report_json_dry_run_is_pure_json(self) -> None:
        self.make_file("photo.jpg", "img")
        self.make_file("skip.tmp", "tmp")
        code, out, _ = self.run_main(
            self.folder, "--report-json", "--exclude", "*.tmp")
        self.assertEqual(code, 0, out)
        report = json.loads(out)  # whole stdout must parse
        self.assertEqual(report["version"], "1.17.0")
        self.assertEqual(report["mode"], "dry-run")
        self.assertEqual(report["action"], "move")
        self.assertEqual(report["sort"], "category")
        self.assertEqual(report["counts"]["planned"], 1)
        self.assertEqual(report["counts"]["moved"], 0)
        self.assertEqual(report["planned"], [{
            "source": "photo.jpg",
            "destination": "images/photo.jpg"}])
        self.assertEqual(report["moved"], [])
        self.assertEqual(report["skipped"], [{
            "source": "skip.tmp", "reason": "excluded"}])
        self.assertEqual(report["destinations"], [{
            "folder": "images", "files": 1, "bytes": 3}])
        self.assertIsNone(report["undo_log"])
        self.assertEqual(self.tree(), {"photo.jpg", "skip.tmp"})

    def test_report_json_apply_moved_renamed_and_undo_log(self) -> None:
        self.make_file("images/photo.jpg", "old")
        self.make_file("photo.jpg", "new!")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["mode"], "apply")
        self.assertEqual(report["moved"], [{
            "source": "photo.jpg",
            "destination": "images/photo-1.jpg"}])
        self.assertEqual(report["renamed"], report["moved"])
        self.assertEqual(report["counts"]["renamed"], 1)
        self.assertTrue(report["undo_log"].endswith(
            ".organize-undo.json"))
        self.assertEqual(self.tree(), {
            "images/photo.jpg", "images/photo-1.jpg",
            ".organize-undo.json"})

    def test_report_json_weird_filenames_round_trip(self) -> None:
        name = 'weird "quoted"\n\u00fcn\u00efcode.txt'
        self.make_file(name, "x")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["moved"][0]["source"], name)
        self.assertEqual(
            report["moved"][0]["destination"], f"docs/{name}")

    def test_report_json_copy_and_identical_copy_skipped(self) -> None:
        self.make_file("photo.jpg", "img")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--copy", "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["action"], "copy")
        self.assertEqual(report["counts"]["copied"], 1)
        self.assertEqual(report["counts"]["moved"], 0)
        # Re-run: identical copy is skipped, with the reason recorded
        # in JSON instead of a human note on stdout.
        code, out, _ = self.run_main(
            self.folder, "--apply", "--copy", "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["counts"]["copied"], 0)
        self.assertIn(
            {"source": "photo.jpg", "reason": "identical-copy",
             "existing": "images/photo.jpg"},
            report["skipped"])

    def test_report_json_report_only_and_by_content_hash(self) -> None:
        self.make_file("a.txt", "hello")
        self.make_file("empty.txt", "")
        code, out, err = self.run_main(
            self.folder, "--report-only", "--report-json",
            "--by-content-hash")
        self.assertEqual(code, 0, out + err)
        report = json.loads(out)
        self.assertEqual(report["mode"], "report-only")
        self.assertEqual(report["sort"], "by-content-hash")
        self.assertEqual(report["destinations"], [{
            "folder": self.hash_prefix("hello"),
            "files": 1, "bytes": 5}])
        self.assertIn(
            {"source": "empty.txt", "reason": "empty-file"},
            report["skipped"])
        self.assertEqual(self.tree(), {"a.txt", "empty.txt"})

    def test_report_json_empty_folder_and_failed_move(self) -> None:
        code, out, _ = self.run_main(self.folder, "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["counts"], {
            "planned": 0, "moved": 0, "copied": 0,
            "skipped": 0, "renamed": 0, "failed": 0})
        # A same-named excluded file blocks its destination folder:
        # the move fails, exit 1, and the JSON still parses.
        self.make_file("images", "blocker")
        self.make_file("photo.jpg", "img")
        code, out, err = self.run_main(
            self.folder, "--apply", "--report-json",
            "--exclude", "images")
        self.assertEqual(code, 1, out + err)
        report = json.loads(out)
        self.assertEqual(report["counts"]["failed"], 1)
        self.assertEqual(report["failed"][0]["source"], "photo.jpg")
        self.assertEqual(
            report["failed"][0]["destination"], "images/photo.jpg")
        self.assertIn("error", report["failed"][0])

    def test_report_json_conflicts_exit_2_no_json(self) -> None:
        self.make_file("photo.jpg", "img")
        for argv in (("--undo", "--report-json"),
                     ("--apply", "--watch", "--report-json")):
            code, out, err = self.run_main(self.folder, *argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("--report-json", err)
            self.assertEqual(out, "")
        self.assertEqual(self.tree(), {"photo.jpg"})

    def test_report_json_flatten_would_remove_directories(self) -> None:
        self.make_file("sub/photo.jpg", "img")
        code, out, _ = self.run_main(
            self.folder, "--flatten", "--report-json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["sort"], "flatten")
        self.assertEqual(report["planned"], [{
            "source": "sub/photo.jpg", "destination": "photo.jpg"}])
        self.assertEqual(report["would_remove_directories"], ["sub"])
        self.assertEqual(report["removed_directories"], [])

    # -- --by-extension loose-file bug (v1.17.0 fix) -----------------------
    # A file loose in its destination folder (images/photo.jpg) was
    # skipped as already sorted even with --by-extension, so a
    # recursive re-run never filed it into images/jpg/.

    def test_by_extension_recursive_refiles_loose_category_file(
            self) -> None:
        self.make_file("images/photo.jpg", "img")
        self.make_file("images/png/pic.png", "png")  # already sorted
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "images/jpg/photo.jpg", "images/png/pic.png",
            ".organize-undo.json"})
        # Re-run is a no-op now that the ext level exists.
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertIn("Nothing to organize", out)

    def test_by_extension_recursive_refiles_loose_date_file(self) -> None:
        f = self.make_file("2024/03/pic.png", "png")
        set_mtime(f, 2024, 3)
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--by-date",
            "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "2024/03/png/pic.png", ".organize-undo.json"})

    def test_by_extension_recursive_refiles_loose_mime_file(self) -> None:
        self.make_file("image/jpeg/photo.jpg", "img")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--by-mime",
            "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "image/jpeg/jpg/photo.jpg", ".organize-undo.json"})

    def test_by_extension_recursive_refiles_loose_size_file(self) -> None:
        self.make_file("tiny/photo.jpg", "img")
        code, out, _ = self.run_main(
            self.folder, "--apply", "--recursive", "--by-size",
            "--by-extension")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), {
            "tiny/jpg/photo.jpg", ".organize-undo.json"})


if __name__ == "__main__":
    unittest.main()
