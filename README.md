# file-organizer

A tiny, safe CLI that sorts a folder's files into subfolders by type:
`images`, `docs`, `audio`, `video`, `archives`, `code`, `other`.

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
  category folder are skipped, so re-running the tool is a no-op.
- **Files are only moved, never deleted.** Directories are never moved.

## Usage

```bash
# Dry-run: see the plan, move nothing (default)
python organize.py /path/to/messy-folder

# Actually move the files
python organize.py /path/to/messy-folder --apply

# Also organize files in subfolders
python organize.py /path/to/messy-folder --apply --recursive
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
- **No undo command.** Moves are plain filesystem moves. If you applied a
  sort you regret, move the files back by hand (or from a backup). Run the
  dry-run first and keep backups of anything irreplaceable.
- **No cross-filesystem guarantees.** Moving files between different drives
  falls back to copy-then-delete; on a full disk that can fail partway.
  A failed move is reported and the tool continues with the rest.
- **Name collisions rename, they don't merge.** Two different files called
  `photo.jpg` end up as `photo.jpg` and `photo-1.jpg` — the tool cannot tell
  whether they are duplicates.
- **Symlinks are followed, not preserved.** A symlink to a file is treated
  as a file and moved as a regular file.
- **No metadata is used.** Creation date, size, and content play no role;
  sorting is by type only.
- **Recursive mode skips category folders**, but a file already inside a
  non-category subfolder is moved up into the top-level category folder —
  its original subfolder is left behind (empty subfolders are not removed).

## License

MIT — see [LICENSE](LICENSE).
