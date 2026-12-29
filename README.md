# file-organizer

A tiny, safe CLI that sorts a folder's files into subfolders by type:
`images`, `docs`, `audio`, `video`, `archives`, `code`, `other`.
With `--by-date` it sorts by modification date instead, into
`YYYY/MM` folders; with `--by-type-date` it does both — category
first, then `YYYY/MM` inside it (`images/2024/03/photo.jpg`). With `--by-size` it sorts by file size instead,
into `tiny`/`small`/`medium`/`large` folders. With `--by-owner` it
sorts into one folder per file owner, and with `--by-permission`
into `private`/`executable`/`read-only`/`writable` folders by
permission bits. With `--by-mime` it sorts into `<type>/<subtype>`
folders (`image/jpeg/`, `text/plain/`, …) by MIME type. With
`--dedupe-names`, a file whose destination name already holds
byte-identical content is skipped instead of creating a suffixed
duplicate. With `--by-content-hash` it sorts by file contents
into SHA-256 prefix folders (`2c/`, `48/`, …), and with
`--report-json` the run report is one machine-readable JSON
document on stdout instead of human text. With `--watch` it keeps polling and files new
files as they appear. With `--flatten` it does
the opposite: it pulls every file out of subfolders back to the top
level and removes the directories left empty. With `--report-only`
it just prints counts and total sizes per destination folder and
moves nothing.

Python 3.10+, standard library only — nothing to install.

Version: 1.17.0 (`python organize.py --version`).

## The safety rule

**Dry-run is the default.** Running the tool without `--apply` only prints
the moves it *would* make. It moves nothing. Real moves happen only with
an explicit `--apply` flag. This is deliberate: sorting a folder is easy to
undo file-by-file, but a bulk move you didn't mean is a mess. Read the plan
first, then apply it.

Other safety guarantees:

- **Never overwrites.** If a file with the same name already exists in the
  destination folder, the incoming file is renamed with a numeric suffix
  (`photo.jpg` → `photo-1.jpg` → `photo-2.jpg`). A broken symlink at the
  destination counts as existing too — it is left untouched and the
  incoming file gets the suffix (likewise, `--undo` refuses to restore
  over a broken symlink sitting at the original location).
- **Never moves dotfiles** (files whose name starts with `.`).
- **Never moves files inside hidden directories** (`.git`, `.venv`,
  `.hidden/` …). In `--recursive` mode the walk descends into them,
  and a file like `.git/config` is not itself a dotfile — without this
  guard a recursive run would have moved it into a category folder
  and corrupted the repository or environment.
- **Never moves symlinks** (see below).
- **Never moves the script itself**, even if you run it from inside the
  folder you're organizing.
- **Never moves the undo log itself.** The default log is a dotfile, so
  it was already skipped — but a custom `--log` inside the folder
  (e.g. `./mylog.json`) is now left alone too, so a later run cannot
  organize it away into a category folder and orphan the log.
- **Never moves files that are already sorted** — files already inside a
  category folder (or, in `--by-date` mode, inside a `YYYY/MM` folder)
  are skipped, so re-running the tool is a no-op. With `--recursive`
  this holds for files nested deeper inside a destination folder too
  (`images/sub/photo.jpg` stays put); only files in ordinary subfolders
  are moved up.
- **Files are only moved, never deleted.** Directories are never moved.
  The one deletion in the tool: `--undo` of a `--copy` run deletes the
  copies that run made — never the originals, and only while a copy is
  unmodified and its original still exists (see `--copy` below).
- **A blocked destination is a clean error, not a crash.** If a regular
  file in the folder happens to have exactly the name of a destination
  folder (e.g. a file literally called `images`), it is moved out of
  the way first, so the files that go there still land. That includes
  a file that blocks *itself* — a file literally called `other` is
  destined for `other/other`, so it is staged aside to a temporary
  name while its folder is created, then moved in (the undo log
  still records `other` → `other/other`, and `--undo` stages it back
  out the same way). Blocker chains (`images` → `other/images` while
  `other` → `other/other`) are ordered by dependency. Only a
  same-named file that is *not* being moved at all (excluded with
  `--exclude`, or a dotfile) still blocks its folder: those moves are
  reported as failed and the run continues with the rest; the moves
  that did succeed are still recorded in the undo log. In `--copy`
  mode the original must stay, so a file `other` and a folder
  `other/` genuinely cannot coexist and those copies fail per-file.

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

# Sort by type, then by date inside each category (images/2024/03/...)
python organize.py /path/to/messy-folder --apply --by-type-date

# Sort by file size instead of by type (tiny/small/medium/large)
python organize.py /path/to/messy-folder --apply --by-size

# One subfolder per extension inside each destination folder
python organize.py /path/to/messy-folder --apply --by-extension

# Only organize image files (pdfs, mp3s, ... are left alone)
python organize.py /path/to/messy-folder --apply --only-images

# Only organize documents
python organize.py /path/to/messy-folder --apply --only-docs

# Both flags: organize images OR docs, leave everything else alone
python organize.py /path/to/messy-folder --apply --only-images --only-docs

# Leave temp files (and anything else matching a glob) exactly where they are
python organize.py /path/to/messy-folder --apply --exclude "*.tmp"
python organize.py /path/to/messy-folder --apply --exclude "*.tmp" --exclude "backup*"

# Flatten: pull every file out of subfolders to the top level, remove empty dirs
python organize.py /path/to/messy-folder --apply --flatten

# Rename files while organizing (see below)
python organize.py /path/to/messy-folder --apply --rename-pattern "{date}_{name}{ext}"

# Only organize files 10 KiB or larger (see below)
python organize.py /path/to/messy-folder --apply --min-size 10KB

# Copy into categories instead of moving (originals stay put)
python organize.py /path/to/messy-folder --apply --copy

# Limit traversal depth (depth 1 = top level only, 2 = + immediate subfolders)
python organize.py /path/to/messy-folder --apply --recursive --max-depth 2

# Sort by file owner (one folder per owner username)
python organize.py /path/to/messy-folder --apply --by-owner

# Sort by permission bits (private/executable/read-only/writable)
python organize.py /path/to/messy-folder --apply --by-permission

# Sort by MIME type (image/jpeg/, text/plain/, application/pdf/, ...)
python organize.py /path/to/messy-folder --apply --by-mime

# Skip byte-identical name duplicates instead of photo-1.jpg pile-ups
python organize.py /path/to/messy-folder --apply --dedupe-names

# Sort by content hash (first two hex chars of the SHA-256: 2c/, 48/, ...)
python organize.py /path/to/messy-folder --apply --by-content-hash

# Machine-readable JSON report on stdout (dry-run, apply, or report-only)
python organize.py /path/to/messy-folder --report-json
python organize.py /path/to/messy-folder --apply --report-json

# Watch: keep organizing new files as they appear (Ctrl-C stops)
python organize.py /path/to/messy-folder --apply --watch
python organize.py /path/to/messy-folder --apply --watch --watch-interval 5

# Report only: counts and total sizes per destination, move nothing
python organize.py /path/to/messy-folder --report-only
python organize.py /path/to/messy-folder --report-only --by-owner

# Undo the last --apply run (moves every file back where it came from;
# after a --copy run it deletes the copies instead)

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

## Copy instead of move (`--copy`)

With `--copy`, each file is **copied** into its destination folder and
the original stays exactly where it is (metadata is preserved, so a
later `--by-date` sort of the copies sees the original dates). Dry-run
is still the default: without `--apply` the plan just says what
*would be copied*.

```bash
python organize.py /path/to/messy-folder --copy            # dry-run plan
python organize.py /path/to/messy-folder --apply --copy    # actually copy
python organize.py /path/to/messy-folder --apply --copy --by-date
python organize.py /path/to/messy-folder --undo            # delete the copies
```

How it composes with the other options:

- **`--by-date` / `--by-size` / `--by-mime` / `--by-extension` /
  `--recursive` / `--exclude` / `--only-images` / `--only-docs` /
  `--min-size` / `--rename-pattern` / `--dedupe-names` / dry-run**:
  all compose — they decide *which*
  files and *where to*, `--copy` only changes move into copy.
- **Collisions**: a destination name that already exists still gets
  the numeric suffix (`photo.jpg` → `photo-1.jpg`) and is reported —
  with one exception: if the destination already holds an **identical
  copy** (same bytes), the file is skipped with a note. So re-running
  a `--copy` organize is a no-op instead of piling up `photo-1.jpg`,
  `photo-2.jpg` duplicates.
- **`--flatten`**: cannot be combined (exit 2). Flattening empties and
  removes subfolders, which would delete the originals `--copy`
  promises to keep.
- **`--undo`**: cannot be combined either (exit 2) — whether a run
  copied or moved is recorded in the undo log itself, so the flag
  would only mislead. Undoing a `--copy` run **deletes the copies it
  made and never touches the originals** (moving a copy back would
  overwrite the original that never left). A copy is deleted only
  while it is still a regular file, unmodified since it was made
  (its size and mtime are recorded in the log), and its original
  still exists: if you deleted the original in the meantime, the copy
  may be the only remaining version, so it is kept, the entry stays in
  the log, and `--undo` exits 1 so you can resolve it and retry. The
  same goes for a copy you have edited since. Undo logs written
  before `--copy` existed have no action field and are undone as
  moves, exactly as before.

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

## Sort by type, then date (`--by-type-date`)

With `--by-type-date`, each file goes to
`<folder>/<category>/YYYY/MM/` — category first (`images`, `docs`,
…), then the year and zero-padded month of its last-modification
time, in local time. A photo from March 2024 lands in
`images/2024/03/`, a PDF from the same month in `docs/2024/03/`.

```bash
python organize.py /path/to/messy-folder --apply --by-type-date
python organize.py /path/to/messy-folder --apply --by-type-date --recursive
python organize.py /path/to/messy-folder --apply --by-type-date --by-extension
```

Everything else works the same as category mode: dry-run is still the
default, name collisions still get a numeric suffix, and every
`--apply` run writes the same `.organize-undo.json` log — so `--undo`
reverses a `--by-type-date` run exactly like a category run.
Re-running is a no-op for files already in `<category>/YYYY/MM/`;
with `--recursive`, a file sitting loose in a category folder
(`images/photo.jpg`, no date level yet) or filed under the wrong
category is still collected and filed into its proper
`<category>/YYYY/MM/` home. It composes with `--by-extension` (one
more level inside: `images/2024/03/jpg/`), `--recursive`, `--copy`,
`--exclude`, the `--only-*` filters, `--min-size`,
`--rename-pattern`, and dry-run. It cannot be combined with
`--by-date` or `--by-size` (each already chooses the whole sort) or
with `--flatten` — those combinations exit 2 before anything moves.

## Sort by size (`--by-size`)

With `--by-size`, files are grouped by size instead of by type: each
file goes to `tiny/` (under 100 KiB), `small/` (under 1 MiB),
`medium/` (under 10 MiB) or `large/` (10 MiB and up). The bounds are
"under", so a file of exactly 100 KiB is `small`, not `tiny`.

```bash
python organize.py /path/to/messy-folder --apply --by-size
python organize.py /path/to/messy-folder --apply --by-size --by-extension
```

Everything else works the same as category mode: dry-run is still the
default, name collisions still get a numeric suffix, and every `--apply`
run writes the same `.organize-undo.json` log — so `--undo` reverses a
`--by-size` run exactly like a category run. Re-running `--by-size` is a
no-op for files already in their bucket folder. It composes with
`--by-extension` (`tiny/jpg/`, `large/zip/`), `--recursive`,
`--exclude`, the `--only-*` filters, and dry-run; it cannot be combined
with `--by-date` (both choose how files are sorted) or `--flatten`.

## Sort into extension subfolders (`--by-extension`)

With `--by-extension`, each destination folder gets one subfolder per
extension: `images/jpg/`, `images/png/`, `docs/pdf/`, and so on
(extension without the dot, lowercase). Files with no extension go to
`no-extension/`. With `--recursive`, a file still loose in its
destination folder (`images/photo.jpg`, no extension level yet) is
collected and filed into `images/jpg/` — "already sorted" requires
the extension level too. It composes with `--by-date` (`2024/03/jpg/`), and
with `--recursive`, `--exclude`, the `--only-*` filters, and dry-run;
every `--apply` run writes the same undo log. It cannot be combined
with `--flatten` — flattening pulls files to the top level, leaving no
folder to subdivide by extension.

```bash
python organize.py /path/to/messy-folder --apply --by-extension
python organize.py /path/to/messy-folder --apply --by-date --by-extension
```

## Sort by owner (`--by-owner`)

With `--by-owner`, files are grouped by owner instead of by type:
each file goes to `<folder>/<owner>/`, where `<owner>` is the
username for the file's uid (`pwd.getpwuid`), falling back to the
numeric uid as a string when the uid has no passwd entry (or `pwd`
is unavailable, e.g. on Windows). A username is never used as a
path: separators and leading dots are sanitized away, so an owner
folder is always one plain folder directly inside the target folder.

```bash
python organize.py /path/to/messy-folder --apply --by-owner
python organize.py /path/to/messy-folder --apply --by-owner --by-extension
python organize.py /path/to/messy-folder --apply --by-owner --recursive
```

Everything else works the same as category mode: dry-run is still
the default, name collisions still get a numeric suffix, and every
`--apply` run writes the same `.organize-undo.json` log — so
`--undo` reverses a `--by-owner` run exactly like a category run.
Re-running is a no-op for files already in their owner's folder;
with `--recursive`, a file sitting in a different owner's folder is
still collected and re-filed. It composes with `--by-extension`
(`<owner>/<ext>/`), `--recursive`, `--copy`, `--exclude`, the
`--only-*` filters, `--min-size`, `--rename-pattern`, `--max-depth`
and dry-run. It cannot be combined with `--by-date`,
`--by-type-date`, `--by-size`, `--by-mime` (each already chooses
the whole sort) or `--flatten` — those combinations exit 2 before
anything moves. A file whose owner cannot be read is skipped with
a warning.

## Sort by permission (`--by-permission`)

With `--by-permission`, files are grouped by their POSIX permission
bits instead of by type. Each file lands in exactly one folder,
checked in this order:

| Folder | Rule | Examples |
|---|---|---|
| `private` | no group/other permission at all | `0600`, `0700`, `0400` |
| `executable` | any execute bit set | `0755`, `0775`, `0711` |
| `read-only` | no write bit anywhere | `0444`, `0440` |
| `writable` | everything else | `0644`, `0664`, `0666` |

The order matters: a `0700` script is `private`, not `executable`,
because nobody else can even see it. Only the low 9 permission bits
count — setuid/setgid/sticky bits don't change the class.

```bash
python organize.py /path/to/messy-folder --apply --by-permission
python organize.py /path/to/messy-folder --apply --by-permission --by-extension
python organize.py /path/to/messy-folder --apply --by-permission --recursive
```

Everything else works the same as category mode: dry-run is still
the default, name collisions still get a numeric suffix, and every
`--apply` run writes the same `.organize-undo.json` log — so
`--undo` reverses a `--by-permission` run exactly like a category
run. Re-running is a no-op for files already in their class folder;
with `--recursive`, a file in the wrong class folder (its mode
changed, or it was filed by hand) is still collected and re-filed.
It composes with `--by-extension` (`<class>/<ext>/`), `--recursive`,
`--copy`, `--exclude`, the `--only-*` filters, `--min-size`,
`--rename-pattern`, `--max-depth`, `--report-only` and dry-run. It
cannot be combined with `--by-date`, `--by-type-date`, `--by-size`,
`--by-owner`, `--by-mime` (each already chooses the whole sort) or
`--flatten` —
those combinations exit 2 before anything moves. A file whose mode
cannot be read is skipped with a warning. On Windows the mode bits
are synthetic (read-only files report about `0444`, everything else
about `0666`), so files land in `read-only` or `writable` there.

## Sort by MIME type (`--by-mime`)

With `--by-mime`, files are grouped by MIME type instead of by
category: each file goes to `<folder>/<type>/<subtype>/` —
`image/jpeg/photo.jpg`, `text/plain/notes.txt`,
`application/pdf/report.pdf`, `audio/mpeg/song.mp3`.

```bash
python organize.py /path/to/messy-folder --apply --by-mime
python organize.py /path/to/messy-folder --apply --by-mime --by-extension
python organize.py /path/to/messy-folder --apply --by-mime --recursive
```

The MIME type is looked up from the file **extension** — a curated
map for the extensions this tool categorizes (so `.ts` is
`text/typescript` here, not a video stream, `.rs` is Rust, and
`.key` is a Keynote file, not a PGP key, whatever the host's
`mime.types` says), then the standard library's `mimetypes` table
for anything else. File contents are **not** inspected: a text file
renamed to `.jpg` is filed as `image/jpeg`, exactly as category
mode trusts the extension. An extension with no known MIME type —
or no extension at all — goes to `unknown/unknown/`.

Everything else works the same as category mode: dry-run is still
the default, name collisions still get a numeric suffix, and every
`--apply` run writes the same `.organize-undo.json` log — so
`--undo` reverses a `--by-mime` run exactly like a category run.
Re-running is a no-op for files already in their own
`<type>/<subtype>/` folder; with `--recursive`, a file sitting in a
different MIME folder is still collected and re-filed. It composes
with `--by-extension` (one more level inside: `image/jpeg/jpg/`),
`--recursive`, `--copy`, `--exclude`, the `--only-*` filters,
`--min-size`, `--rename-pattern`, `--max-depth`, `--report-only`,
`--watch` and dry-run. It cannot be combined with `--by-date`,
`--by-type-date`, `--by-size`, `--by-owner`, `--by-permission`
(each already chooses the whole sort) or `--flatten` — those
combinations exit 2 before anything moves.

## Sort by content hash (`--by-content-hash`)

With `--by-content-hash`, files are grouped by their contents
instead of by type: each file goes to `<folder>/<prefix>/`, where
`<prefix>` is the **first two hex characters of the file's
SHA-256** — a file whose hash starts `2cf24d…` goes to `2c/`,
git-object style. Identical contents always land in the same
folder; different contents that share a prefix do too (256
folders at most), and name collisions inside a prefix folder still
get the numeric suffix (or the `--dedupe-names` skip). Contents
are read as a stream, never loaded whole.

```bash
python organize.py /path/to/messy-folder --apply --by-content-hash
python organize.py /path/to/messy-folder --apply --by-content-hash --by-extension
python organize.py /path/to/messy-folder --apply --by-content-hash --recursive
```

An **empty file** has nothing to hash and is skipped with a
warning (filing every empty file under the empty hash's prefix
would pretend they share content they do not have); a file whose
contents **cannot be read** is skipped with a warning too —
neither aborts the run. Everything else works the same as
category mode: dry-run is still the default, and every `--apply`
run writes the same `.organize-undo.json` log, so `--undo`
reverses a `--by-content-hash` run exactly like any other.
Re-running is a no-op for files already in their own prefix
folder — verifying that re-reads the file, so a recursive
`--watch` re-hashes sorted files on every poll (prefer a
non-recursive watch) — and with `--recursive`, a file sitting in
a different prefix folder is still collected and re-filed. It
composes with `--by-extension` (`<prefix>/<ext>/`), `--recursive`,
`--copy`, `--exclude`, the `--only-*` filters, `--min-size`,
`--rename-pattern`, `--max-depth`, `--dedupe-names`,
`--report-only`, `--report-json`, `--watch` and dry-run. It
cannot be combined with `--by-date`, `--by-type-date`,
`--by-size`, `--by-owner`, `--by-permission`, `--by-mime` (each
already chooses the whole sort) or `--flatten` — those
combinations exit 2 before anything moves.

## JSON report (`--report-json`)

With `--report-json`, stdout is **exactly one JSON document**
describing the run — headers and human notes are suppressed,
warnings still go to stderr — so the output can be piped straight
into `jq` or another program:

```bash
python organize.py /path/to/messy-folder --report-json            # dry-run plan as JSON
python organize.py /path/to/messy-folder --apply --report-json
python organize.py /path/to/messy-folder --report-only --report-json --by-content-hash
```

```json
{
  "version": "1.17.0",
  "folder": "/path/to/messy-folder",
  "mode": "apply",
  "action": "move",
  "sort": "category",
  "options": { "by_extension": false, "recursive": false, "...": "..." },
  "counts": { "planned": 1, "moved": 1, "copied": 0,
              "skipped": 1, "renamed": 0, "failed": 0 },
  "planned": [{ "source": "photo.jpg",
                "destination": "images/photo.jpg" }],
  "moved":   [{ "source": "photo.jpg",
                "destination": "images/photo.jpg" }],
  "copied": [], "renamed": [],
  "skipped": [{ "source": "skip.tmp", "reason": "excluded" }],
  "failed": [],
  "destinations": [{ "folder": "images", "files": 1, "bytes": 3 }],
  "removed_directories": [], "would_remove_directories": [],
  "undo_log": "/path/to/messy-folder/.organize-undo.json"
}
```

- `mode` is `dry-run`, `apply` or `report-only`; `action` is
  `move` or `copy`; `sort` names the sort mode (`category`,
  `by-date`, `by-content-hash`, `flatten`, …) and `options`
  records the other flags.
- `planned` is every move/copy the plan made; `moved`/`copied`
  are the ones that actually happened (empty in dry-run and
  report-only); `renamed` lists collision renames (planned ones
  in dry-run/report-only, successful ones in apply); `failed`
  lists attempted moves/copies that failed, with the error.
- `skipped` lists every file encountered during the traversal
  that was left alone, with a `reason`: `excluded`, `only-filter`,
  `min-size`, `max-depth`, `dotfile`, `hidden-directory`,
  `symlink`, `already-sorted`, `identical-duplicate`,
  `identical-copy`, `empty-file`, `unreadable-content`, and
  friends. Files in subfolders a non-recursive run never looks
  into are not listed.
- Paths are relative to the folder, in posix form. Quotes,
  newlines and unicode in file names are JSON-escaped, so the
  document is valid whatever the names contain and parsing it
  recovers the exact names.
- It composes with dry-run, `--apply`, `--copy`, `--report-only`
  and every sort mode and filter. It cannot be combined with
  `--undo` (undo has no organize report) or `--watch` (each poll
  would print another JSON document, so stdout would not be one
  valid document) — those exit 2 and print no JSON. A partially
  failed `--apply` still prints the JSON report, failures listed,
  and exits 1.

## Dedupe identical names (`--dedupe-names`)

By default a name collision always creates a suffixed copy —
`photo.jpg`, `photo-1.jpg`, `photo-2.jpg` — even when the incoming
file is byte-for-byte the same content that is already filed.
With `--dedupe-names`, that duplicate is **skipped with a note**
instead:

```
Dedupe names: a file whose destination name already holds byte-identical content is skipped instead of creating a suffixed duplicate.
  note: skipping photo.jpg — an identical duplicate already exists at images/photo.jpg (--dedupe-names); source left where it is

0 of 0 file(s) moved.
```

```bash
python organize.py /path/to/messy-folder --apply --dedupe-names
python organize.py /path/to/messy-folder --apply --recursive --dedupe-names
python organize.py /path/to/messy-folder --apply --by-mime --dedupe-names
```

How it decides, and how it composes:

- The check covers the intended destination name, its
  numeric-suffix variants already in the destination folder
  (`photo-1.jpg`, `photo-2.jpg`, … — so a duplicate of
  `photo-1.jpg` does not become `photo-2.jpg` just because
  `photo.jpg` holds different content), and an identical file
  earlier in the same run claiming that name. Content is compared
  by size, then SHA-256.
- The skipped source is **left exactly where it is** — this tool
  never deletes files, so removing the duplicate is up to you —
  and it is not recorded in the undo log. A same-named file with
  **different** content still gets the usual numeric suffix and
  appears in the "Renamed to avoid overwriting" report.
- It composes with every sort mode (including `--by-mime`),
  `--flatten` (a skipped duplicate keeps its subfolder, since the
  file is still in it), `--rename-pattern` (the renamed name is
  what is deduped), `--copy` (where it extends the identical-copy
  skip to suffixed variants), `--report-only` (skipped duplicates
  are not counted), `--watch` (a skipped duplicate stays put, so
  it is re-checked and re-reported on every poll, like a move
  that keeps failing), and dry-run (the plan shows the skip note).
- With `--undo` it is ignored, like the filters: undo reverses
  whatever the log records, and a skipped duplicate was never
  logged.

## Watch mode (`--watch`)

With `--watch`, the tool keeps organizing: it polls the folder every
`--watch-interval` seconds (default 2) and files new files as they
appear, using whatever sort mode and filters you chose. Ctrl-C
stops it cleanly (exit 0).

```bash
python organize.py /path/to/downloads --apply --watch
python organize.py /path/to/downloads --apply --watch --by-permission --watch-interval 5
python organize.py /path/to/downloads --apply --watch --recursive --exclude "*.part"
```

- `--watch` requires `--apply` — without it, watching would just
  re-print the same dry-run plan forever. It cannot be combined
  with `--undo`, `--report-only` or `--copy` (copy originals never
  leave, so every poll would re-check the same files).
  `--watch-interval` must be a positive number of seconds and only
  makes sense with `--watch`.
- Polling is deliberate: standard library only, no platform
  file-event dependency. A 2-second poll is plenty for a downloads
  folder and costs nothing measurable.
- The watch cannot loop on its own output: destination folders are
  skipped exactly as in a normal re-run, and the undo log (the
  dotfile default, or your `--log` path inside the folder) is
  never organized.
- Each poll that moves files writes the usual undo log, so `--undo`
  after stopping reverses the most recent poll that moved
  something — not the whole watch session.
- A file is filed as soon as a poll sees it, so a file still being
  written (a download in progress) can be moved mid-write. Use
  `--exclude` for partial-download suffixes (`--exclude "*.part"`,
  `"*.crdownload"`), or watch a folder downloads only land in when
  complete.
- A file whose move keeps failing is retried (and reported) on
  every poll until it succeeds or is removed.

## Report only (`--report-only`)

`--report-only` prints a summary instead of a move plan: how many
files, and how many bytes in total, would land in each destination
folder under the chosen sort mode and filters.

```bash
python organize.py /path/to/messy-folder --report-only
python organize.py /path/to/messy-folder --report-only --by-date
python organize.py /path/to/messy-folder --report-only --by-owner --recursive
```

```
REPORT ONLY — no files will be moved or copied, and no undo log will be written.
  docs: 1 file(s), 3 B
  images: 2 file(s), 6 B

Total: 3 file(s), 9 B in 2 destination folder(s).
```

Grouping follows the sort mode: per category by default, per
`YYYY/MM` with `--by-date`, per owner with `--by-owner`, per
permission class with `--by-permission`, per MIME type with
`--by-mime`, per hash prefix with `--by-content-hash`, per bucket with
`--by-size`, finer with `--by-extension`, and the top level
with `--flatten`. Filters (`--only-*`, `--exclude`, `--min-size`,
`--recursive`, `--max-depth`) decide which files are counted. It
moves and copies nothing and writes no undo log, so combining it
with `--apply`, `--copy` or `--undo` is refused (exit 2) — those
flags would promise an action the report deliberately does not take.

## Rename files while organizing (`--rename-pattern`)

`--rename-pattern PATTERN` renames each file as it is organized. The
pattern is a file name with placeholders:

| Placeholder | Meaning |
|-------------|---------|
| `{name}`    | the file's stem (without extension) |
| `{ext}`     | the suffix including the dot (`".jpg"`, or `""` when there is none) |
| `{date}`    | the file's mtime as `YYYY-MM-DD` (local time) |
| `{counter}` | a 1-based counter **per destination folder**, zero-padded to 3 digits (`001`, `002`, …) |

```bash
python organize.py /path/to/messy-folder --apply --rename-pattern "{date}_{name}{ext}"
python organize.py /path/to/messy-folder --apply --rename-pattern "{counter}_{name}{ext}"
```

Attribute or index access in a placeholder (`{name.upper}`,
`{name[0]}`) is not a placeholder and is rejected too — it used to
produce a file literally named `<built-in method upper of str object
at 0x...>.jpg`, or crash the run outright.

`{date}_{name}{ext}` turns `photo.jpg` (modified 2024-03-15) into
`2024-03-15_photo.jpg`. The counter restarts in each destination
folder, so two docs get `001_` and `002_` in `docs/` while an image
still gets `001_` in `images/`.

How it composes with the other options:

- **`--by-date` / `--by-size` / `--by-extension` / `--recursive` /
  `--exclude` / `--flatten` / dry-run**: all compose. The dry-run plan
  shows the new names, so you can check them before applying.
- **Collisions**: two files that rename to the same name in the same
  destination folder still get the numeric-suffix treatment
  (`2024-03-15.jpg` → `2024-03-15-1.jpg`) and are listed in the
  "Renamed to avoid overwriting" report. A pattern rename on its own
  is *not* listed there — that report is only about overwriting.
- **`--undo`**: the undo log records the real destination paths, so
  `--undo` restores the original names.
- **Rejected patterns** (exit 2, before anything moves): a pattern
  containing a path separator (`sub/{name}{ext}`), an unknown
  placeholder (`{foo}`), an empty pattern, or one that would produce
  an empty file name for some file (`{ext}` for a file with no
  extension). A file whose mtime cannot be read is skipped with a
  warning when the pattern uses `{date}`, exactly like `--by-date`
  mode.

## Filter by kind (`--only-images` / `--only-docs`)

Sometimes only one kind of file is the mess. `--only-images` organizes
only image files and `--only-docs` only documents; every other file is
left exactly where it is. The filter uses the same extension sets as the
category table below, so `--only-images` admits precisely the files that
would land in `images/` (jpg, jpeg, png, gif, bmp, webp, svg, tif, tiff,
heic, ico, raw) and `--only-docs` precisely the files that would land in
`docs/` (pdf, doc, docx, txt, md, rtf, odt, xls, xlsx, csv, ppt, pptx,
odp, ods, epub, pages, numbers, key). Matching is case-insensitive, so
`PHOTO.JPG` counts as an image.

How the flags compose with the other options:

- **Both flags together** mean images **OR** docs — the union of the two
  sets, not the intersection (which would be empty).
- **`--by-date`**: the filter decides *which* files are organized, the
  date decides *where* they go — e.g. `--apply --by-date --only-images`
  sorts only the images into `YYYY/MM` folders by mtime.
- **`--recursive`**: filtering applies at every level, not just the top.
- **Dry-run (default)**: the plan lists only the matching files.
- **`--undo`**: the filter is ignored — undo reverses whatever the logged
  `--apply` run actually moved, and a filtered run's log only ever held
  the filtered moves, so there is nothing extra to undo.

```bash
python organize.py /path/to/messy-folder --apply --only-images
python organize.py /path/to/messy-folder --apply --by-date --only-docs
python organize.py /path/to/messy-folder --only-images --only-docs
```

## Minimum file size (`--min-size`)

`--min-size SIZE` only organizes files at or above a minimum size —
everything smaller is left exactly where it is. The size is a number
with an optional suffix: `B`, `K`/`KB`, `M`/`MB`, `G`/`GB`, `T`/`TB`
(case-insensitive, 1024-based like the `--by-size` buckets); a bare
number is bytes, and decimals are allowed (`1.5MB`).

```bash
python organize.py /path/to/messy-folder --apply --min-size 10KB
python organize.py /path/to/messy-folder --apply --min-size 1.5MB
python organize.py /path/to/messy-folder --apply --min-size 500
python organize.py /path/to/messy-folder --apply --by-date --min-size 1MB
python organize.py /path/to/messy-folder --apply --flatten --min-size 10KB
```

A file of exactly the minimum size is organized (the bound is "at or
above"). It composes with every sort mode (`--by-date`, `--by-size`,
`--by-extension`), `--recursive`, `--exclude`, the `--only-*` filters,
`--flatten`, `--rename-pattern`, and dry-run — the dry-run plan lists
only the files that would actually move. Like the other filters,
`--min-size` is ignored with `--undo`: undo reverses whatever the
logged `--apply` run actually moved. An unparseable size (`--min-size
10XB`) is rejected with a clear error (exit 2) before anything moves —
as is a size so large it cannot be represented (hundreds of digits, or
a huge number with a `TB` suffix), which used to crash with a
traceback.

## Limit traversal depth (`--max-depth`)

`--max-depth N` caps how deep the traversal goes. Depth is counted
from the folder itself, like `find(1)`: a file directly in the folder
is at **depth 1**, a file in an immediate subfolder
(`sub/photo.jpg`) is at **depth 2**, `sub/deeper/photo.jpg` is depth
3, and so on. So `--max-depth 1` organizes only the top level,
`--max-depth 2` adds the immediate subfolders, and anything deeper
is left exactly where it is — not moved, not listed in a dry-run,
not recorded in the undo log.

```bash
python organize.py /path/to/messy-folder --apply --recursive --max-depth 2
python organize.py /path/to/messy-folder --apply --max-depth 2   # same thing
python organize.py /path/to/messy-folder --apply --flatten --max-depth 2
```

Passing `--max-depth` on its own activates this limited recursion —
no separate `--recursive` is needed, though combining the two is
fine and means the same thing. It composes with `--exclude`, the
`--only-*` filters, every sort mode (`--by-date`, `--by-type-date`,
`--by-size`, `--by-extension`), `--copy`, `--min-size`,
`--rename-pattern` and dry-run. With `--flatten` it limits how deep
the flatten reaches: only files at depth ≤ N are pulled up, and only
directories emptied by those moves are removed. Like the other
collection filters it is ignored with `--undo` — undo reverses
whatever the logged `--apply` run actually moved, so undoing a
`--max-depth` run restores exactly the files that run moved. `N`
must be an integer ≥ 1; `0`, `-1`, `1.5` or `abc` are rejected with
a clear error (exit 2) before anything moves.

## Exclude files (`--exclude`)

`--exclude PATTERN` leaves matching files exactly where they are — they
are not moved, not listed in a dry-run, and not recorded in the undo log.
The flag is repeatable, so several patterns can be given at once.

A pattern is a glob, matched case-insensitively against two things:

- the file's **name** — `*.tmp` skips every temp file, `backup*` skips
  anything starting with `backup`;
- the file's **path relative to the folder** — `sub/*.jpg` skips only the
  jpgs directly under `sub/` (a `*` never crosses a `/`, so
  `sub/deep/b.jpg` is still organized), while `sub/**/*.jpg` skips
  them at any depth under `sub/`. A top-level `photo.jpg` is still
  organized either way.

It composes with everything else: `--only-images --exclude "*.tmp"`
organizes images except the temp ones, `--by-date --exclude "*.tmp"`
date-sorts everything but the temp files, and `--recursive` applies the
patterns at every level. Like the `--only-*` filters, `--exclude` is
ignored with `--undo` — undo reverses whatever the logged `--apply` run
actually moved, and an excluded file was never moved in the first place.

## Flatten subfolders (`--flatten`)

`--flatten` is the inverse of sorting: it moves every file sitting in
a subfolder (at any depth) up to the folder's top level, then removes
the directories left empty — deepest first. Files already at the top
level stay put. Name collisions are handled the same way as everywhere
else: a nested `photo.jpg` landing next to a top-level `photo.jpg`
becomes `photo-1.jpg`, and the rename is reported.

```bash
python organize.py /path/to/messy-folder --apply --flatten
python organize.py /path/to/messy-folder --flatten            # dry-run: see the plan
python organize.py /path/to/messy-folder --apply --flatten --exclude "*.tmp"
python organize.py /path/to/messy-folder --apply --flatten --only-images
python organize.py /path/to/messy-folder --undo               # put every file back where it came from
```

What it does and does not remove:

- A directory is removed only if the flatten actually emptied it. A
  directory that still holds an excluded file, a dotfile, a symlink,
  or a file whose move failed is kept.
- A pre-existing empty directory that lost no files is left alone —
  it has nothing to do with the flatten.
- Pulling files out of a category folder works too: after a category
  run, `--flatten` moves `images/photo.jpg` back to the top level and
  removes the now-empty `images/`.

How it composes with the other options:

- **Dry-run (default)**: the plan lists every move, plus the
  directories that would be removed.
- **`--recursive`**: accepted; flattening is inherently recursive, so
  the flag changes nothing.
- **`--exclude` / `--only-images` / `--only-docs`**: only the matching
  files are flattened; a directory that still holds a non-matching
  file is kept.
- **`--undo`**: every `--apply` flatten writes the same
  `.organize-undo.json` log, so `--undo` puts each file back in the
  subfolder it came from (recreating the directories as needed).
- **`--by-date`**: cannot be combined — the two modes disagree about
  where files go, and the tool exits with a clear error.
- **`--copy`**: cannot be combined either (exit 2) — flattening
  empties and removes subfolders, which would delete the originals
  `--copy` promises to keep.

## Duplicate names

If the destination folder already holds a file with the same name, the
incoming file is renamed with a numeric suffix (`photo.jpg` →
`photo-1.jpg`) instead of overwriting — and the run ends with a
dedicated report so you can see exactly what was renamed:

```
2 of 2 file(s) moved.

Renamed to avoid overwriting (1):
  photo.jpg  ->  images/photo-1.jpg
```

The same report appears in a dry-run, so you can spot the collisions
before applying. When nothing had to be renamed, no report section is
printed. With `--dedupe-names`, a collision whose content is
byte-identical to what is already filed is skipped instead of
renamed (see above); only different content gets the suffix.

Every `--apply` run records each move (original path → destination path)
in an undo log, by default `<folder>/.organize-undo.json`. Pass `--log PATH`
to store the log somewhere else instead. The log is a dotfile, so the
organizer itself never tries to move it.

`--undo` reads the most recent log and moves every file back to its
original location:

- **Destination file gone?** If a moved file was deleted or moved again
  since the sort, that entry is skipped with a warning — there is nothing
  to restore. The same goes when a directory or symlink has replaced
  the moved file at its destination: only regular files are ever
  moved, so that directory/symlink is not the file that was
  organized, and `--undo` leaves it exactly where it is (entry kept
  in the log, exit 1) instead of moving it to the original location
  and reporting success.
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
  to `images` — and, with `--by-mime`, to `image/jpeg/` (the MIME type
  is looked up from the extension, never sniffed from the bytes).
  Contents are read in only two places: `--dedupe-names`, to compare
  a would-be duplicate against what is already filed, and
  `--by-content-hash`, which hashes every file it organizes (and,
  in recursive mode, re-hashes files already in a prefix folder to
  verify they belong there) — expect it to be slower on large
  files, and note empty files are skipped in that mode.
- **Undo covers the last run only.** `--undo` reverses the most recent
  `--apply` for that folder. If you organize twice, only the second run
  can be undone; the first run's log is overwritten. Keep a backup of
  anything irreplaceable.
- **No cross-filesystem guarantees.** Moving files between different drives
  falls back to copy-then-delete; on a full disk that can fail partway.
  A failed move is reported and the tool continues with the rest.
- **Name collisions rename, they don't merge.** Two different files called
  `photo.jpg` end up as `photo.jpg` and `photo-1.jpg`. With
  `--dedupe-names` the tool can tell whether they are byte-identical
  and skips the duplicate instead — but it still never deletes it;
  the skipped source stays where it was for you to remove.
- **Symlinks are never moved.** A symlink is left exactly where it is
  — moving one into a subfolder can break a relative target — and the
  target file itself is organized normally. Skipped symlinks are
  reported. A relative symlink whose target is organized will dangle;
  the link stays visible at the top level so you can see and fix it.
- **No metadata is used in category mode.** Creation date, size, and
  content play no role; sorting is by type only. (`--by-date` is the
  exception: it sorts by last-modification time, local time, and ignores
  the extension. A file whose mtime cannot be read — including a
  timestamp so far out of range that it cannot be represented as a
  date — is skipped with a warning instead of aborting the run.
  `--by-owner` likewise uses the owner uid, `--by-size` the file
  size, and `--by-permission` the permission bits.)
- **Recursive mode skips destination folders**, but a file already inside a
  non-category subfolder is moved up into the top-level category folder —
  its original subfolder is left behind (empty subfolders are not removed;
  use `--flatten` to remove directories left empty).

## License

MIT — see [LICENSE](LICENSE).
