# file-organizer

A tiny, safe CLI that sorts a folder's files into subfolders by type:
`images`, `docs`, `audio`, `video`, `archives`, `code`, `other`.
With `--by-date` it sorts by modification date instead, into
`YYYY/MM` folders.

Python 3.10+, standard library only — nothing to install.

## The safety rule

**Dry-run is the default.** Running the tool without `--apply` only prints
the moves it *would* make. It moves nothing. Real moves happen only with
an explicit `--apply` flag. This is deliberate: sorting a folder is easy to
undo file-by-file, but a bulk move you didn't mean is a mess. Read the plan
first, then apply it.

Other safety guarantees:

- **Never overwrites.** If a file with the same name already exists in the
  destination folder, the incoming file is renamed with a numeric suffix
  (`photo.jpg` → `photo-1.jpg` → `photo-2.jpg`).
- **Never moves dotfiles** (files whose name starts with `.`).
- **Never moves the script itself**, even if you run it from inside the
  folder you're organizing.
- **Never moves files that are already sorted** — files already inside a
  category folder (or, in `--by-date` mode, inside a `YYYY/MM` folder)
  are skipped, so re-running the tool is a no-op.
- **Files are only moved, never deleted.** Directories are never moved.
- **A blocked destination is a clean error, not a crash.** If a regular
  file in the folder happens to have exactly the name of a destination
  folder (e.g. a file literally called `images`), the files that would
  go there are reported as failed moves and the run continues with the
  rest; the moves that did succeed are still recorded in the undo log.

## Usage

```bash
# Dry-run: see the plan, move nothing (default)
python organize.py /path/to/messy-folder

# Actually move the files
python organize.py /path/to/messy-folder --apply

# Also organize files in subfolders
python organize.py /path/to/messy-folder --apply --recursive

# Sort by modification date instead of by type (YYYY/MM folders)
python organize.py /path/to/messy-folder --apply --by-date

# Undo the last --apply run (moves every file back where it came from)
python organize.py /path/to/messy-folder --undo

# Use a custom undo-log location instead of the default
python organize.py /path/to/messy-folder --apply --log ~/my-undo-log.json
python organize.py /path/to/messy-folder --undo --log ~/my-undo-log.json
```

Example output (dry-run):

```
DRY RUN — no files will be moved. Use --apply to move them.
  photo.jpg  ->  images/photo.jpg
  report.pdf  ->  docs/report.pdf
  song.mp3  ->  audio/song.mp3
  notes.txt  ->  docs/notes.txt

4 file(s) would be moved.
```

## Sort by date (`--by-date`)

With `--by-date`, files are grouped by modification date instead of by
type: each file goes to `<folder>/YYYY/MM/` — year and zero-padded month
of its last-modification time, in local time. The extension is ignored,
so a `.jpg` from March 2024 and a `.pdf` from March 2024 land together
in `2024/03/`.

```bash
python organize.py /path/to/messy-folder --apply --by-date
python organize.py /path/to/messy-folder --apply --by-date --recursive
```

Everything else works the same as category mode: dry-run is still the
default, name collisions still get a numeric suffix, and every `--apply`
run writes the same `.organize-undo.json` log — so `--undo` reverses a
`--by-date` run exactly like a category run. Re-running `--by-date` is a
no-op for files already in their `YYYY/MM` folder, and switching modes
re-sorts: files left in category folders by an earlier category run are
picked up by a `--by-date` run, and vice versa.

## Undo

Every `--apply` run records each move (original path → destination path)
in an undo log, by default `<folder>/.organize-undo.json`. Pass `--log PATH`
to store the log somewhere else instead. The log is a dotfile, so the
organizer itself never tries to move it.

`--undo` reads the most recent log and moves every file back to its
original location:

- **Destination file gone?** If a moved file was deleted or moved again
  since the sort, that entry is skipped with a warning — there is nothing
  to restore.
- **Something now sits at the original location?** The entry is skipped
  with a warning and the existing file is **never overwritten**. The
  skipped entry stays in the log, so you can remove the blocker and run
  `--undo` again to retry it.
- **Fully restored?** The log file is deleted, so a second `--undo` cleanly
  reports that there is nothing to undo instead of doing nothing silently.
- **No log at all?** `--undo` exits with a clear error — run an `--apply`
  organize first.

Note: `--undo` only reverses the most recent `--apply` run for that folder
(or that `--log` path). Each new `--apply` overwrites the log.

## How files are categorized

The category is decided by the file extension (case-insensitive):

| Folder     | Extensions |
|------------|------------|
| `images`   | jpg, jpeg, png, gif, bmp, webp, svg, tif, tiff, heic, ico, raw |
| `docs`     | pdf, doc, docx, txt, md, rtf, odt, xls, xlsx, csv, ppt, pptx, odp, ods, epub, pages, numbers, key |
| `audio`    | mp3, wav, flac, aac, ogg, m4a, wma, aiff, opus |
| `video`    | mp4, mkv, mov, avi, wmv, flv, webm, m4v, mpg, mpeg, 3gp |
| `archives` | zip, tar, gz, bz2, xz, 7z, rar, tgz, tbz2 |
| `code`     | py, js, ts, html, css, json, xml, yaml, yml, sh, c, cpp, h, java, go, rs, rb, php, sql, ipynb, toml, ini, cfg |
| `other`    | anything else, including files with no extension |

## Honest limits

- **Extension-based only.** The tool trusts the filename extension; it does
  not inspect file contents. A `.jpg` that is really a text file still goes
  to `images`.
- **Undo covers the last run only.** `--undo` reverses the most recent
  `--apply` for that folder. If you organize twice, only the second run
  can be undone; the first run's log is overwritten. Keep a backup of
  anything irreplaceable.
- **No cross-filesystem guarantees.** Moving files between different drives
  falls back to copy-then-delete; on a full disk that can fail partway.
  A failed move is reported and the tool continues with the rest.
- **Name collisions rename, they don't merge.** Two different files called
  `photo.jpg` end up as `photo.jpg` and `photo-1.jpg` — the tool cannot tell
  whether they are duplicates.
- **Symlinks are followed, not preserved.** A symlink to a file is treated
  as a file and moved as a regular file.
- **No metadata is used in category mode.** Creation date, size, and
  content play no role; sorting is by type only. (`--by-date` is the
  exception: it sorts by last-modification time, local time, and ignores
  the extension. A file whose mtime cannot be read is skipped with a
  warning.)
- **Recursive mode skips destination folders**, but a file already inside a
  non-category subfolder is moved up into the top-level category folder —
  its original subfolder is left behind (empty subfolders are not removed).

## License

MIT — see [LICENSE](LICENSE).
