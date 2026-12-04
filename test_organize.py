#!/usr/bin/env python3
"""Tests for organize.py — run with:  python3 -m unittest test_organize -v

Covers the --by-date mode, the category-mode regression, undo, and the
blocked-destination-folder bug (a regular file named e.g. "images" must
not crash the run with a traceback).
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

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
        # mid-run and no undo log was written for moves already done.
        self.make_file("docs")
        self.make_file("aaa.jpg")
        self.make_file("bbb.pdf")
        code, out, err = self.run_main(self.folder, "--apply")
        self.assertEqual(code, 1, out + err)  # partial success, not a crash
        self.assertNotIn("Traceback", err)
        self.assertIn("error: could not move", err)
        # aaa.jpg moved, the blocking file itself moved to other/, bbb.pdf
        # stayed put — and the successful moves ARE in the undo log.
        self.assertEqual(
            self.tree(),
            {"images/aaa.jpg", "other/docs", "bbb.pdf", ".organize-undo.json"},
        )
        log = json.loads((self.folder / ".organize-undo.json").read_text())
        self.assertEqual(len(log["moves"]), 2)
        # Undo restores the two successful moves.
        code, _, _ = self.run_main(self.folder, "--undo")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), {"aaa.jpg", "docs", "bbb.pdf"})


if __name__ == "__main__":
    unittest.main()
