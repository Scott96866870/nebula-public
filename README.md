# Nebula Public Edition

Nebula Public Edition is a local Python toolkit for release manifests,
integrity checks, release reports, and reproducible ZIP bundles.

Current version: **0.6.10**. See [release notes](docs/CHANGELOG.md).

## Scope

This edition contains:

- A local release catalog in JSON or Markdown.
- A deterministic public-boundary verifier for local directories.
- Reproducible SHA-256 manifests and integrity verification.
- Manifest-to-manifest diff reports for release review.
- Deterministic ZIP bundle generation for a public release.
- Aggregated release-readiness reports with file statistics.
- Local export support for release cards.
- Public release notes, scope documentation, and tests.

This edition intentionally contains no operational networking, traffic
generation, credential or session handling, bypassing, injection, binary
manipulation, or automation functionality. Local configuration, telemetry,
build artifacts, and private project materials are not included.

## Run locally

Requires Python 3.10 or newer.

```text
python -m nebula_public
python main.py info
python main.py catalog
python main.py catalog --format markdown
python main.py verify
python main.py export --output release-card.md
python main.py manifest --output release-manifest.json
python main.py verify --manifest release-manifest.json
python main.py diff previous-manifest.json release-manifest.json
python main.py diff previous-manifest.json release-manifest.json --format markdown
python main.py diff previous-manifest.json release-manifest.json --check
python main.py bundle --output nebula-public.zip
python main.py bundle --output nebula-public.zip --manifest release-manifest.json
python main.py report
python main.py report --manifest release-manifest.json --format markdown
```

`verify` returns status code `0` when the target contains no excluded files,
and `1` when it finds a blocked path. It never sends data or connects to an
external service. `export` writes only to the explicitly supplied local path
and will not replace an existing file unless `--force` is used.

Blocked filename patterns and blocked directory names are matched without
regard to case on every platform. For example, `CONFIG.JSON`, `Private.KEY`,
and `BUILD/` are rejected on Linux as well as Windows. Reports preserve the
original path spelling. This is a filename policy, not a scan of file contents.
The rule also applies to `report` and the boundary check before `bundle`,
including files excluded by a supplied manifest. Existing releases with these
case variants may fail the stricter 0.6.6 audit.

`export`, `manifest --output`, and `bundle` stage output beside the destination
and publish it only after a successful write. A handled write failure preserves
the previous destination and removes the temporary file. Without `--force`,
publication uses an exclusive hard link to avoid overwriting a file created
by another process; this requires a filesystem with hard-link support (such
as NTFS, ext4, or APFS). `--force` uses atomic replacement. Output links and
non-regular destinations are rejected. I/O errors return status `2` and a JSON
error instead of a traceback. Text outputs use UTF-8 with LF line endings.

## Integrity manifests

`manifest` creates a deterministic JSON snapshot of every included file. Each
entry records a relative path, byte size, and SHA-256 digest; it does not add a
timestamp or upload anything. When the destination is inside the inspected
directory, the manifest automatically excludes itself.
Relative CLI output paths are interpreted from the current working directory,
including when `--path` selects a different source directory.

Manifest schema version and file sizes must be integers, not JSON booleans or
floating-point values. Duplicate JSON fields, duplicate paths, empty release
metadata, included/excluded overlaps, and file/directory conflicts are rejected.
Paths use the same canonical relative POSIX syntax on every platform: no drive
prefixes, backslashes, colons, control characters, empty paths, `.`/`..` segments,
repeated separators, or trailing slash. Unicode and spaces remain supported.
This validates path syntax; it does not guarantee every filename is supported
by every filesystem. The Python `ReleaseManifest` constructor applies the same
validation and requires tuples for entries and exclusions. Paths are also
compared after Unicode case folding: `Readme.md` and `README.md` cannot appear
in one manifest, and case-folded file/exclusion overlaps are rejected. This
reduces ambiguity between case-sensitive and case-insensitive systems. Unicode
case folding is a conservative policy, not an exact model of any filesystem's
name comparison; it does not guarantee full filesystem compatibility.
Existing valid schema-1 manifests remain supported; regenerate ambiguous older
manifests that contain these collisions.

Use `verify --manifest release-manifest.json` before sharing an archive or
cutting a release. In addition to the public-boundary audit, it reports files
that are missing, modified, or unexpectedly present.

`diff` compares two manifests without reading the underlying source tree. It
reports added, removed, modified, and unchanged relative paths and can render
the result as JSON or Markdown for a changelog. It also reports release name
or version changes (`metadata_changed`) and changes to the exclusion list
(`exclusions_added` and `exclusions_removed`). The `changed` field includes all
three kinds of difference as of 0.6.5; ordering alone is not a change.

Markdown diffs render filenames, exclusions, and release labels as literal
text. Markdown/HTML markup is escaped, and ASCII control characters in release
labels are displayed as literal escape sequences on one line. JSON retains
the original strings.

Use `diff --check` in CI to return status `1` when any such difference exists,
`0` when the manifests match, or `2` for invalid inputs or read failures.
The full report is still printed in the selected format. Without `--check`,
a successful comparison continues to return `0`, even when changes exist.

`bundle` validates the public boundary before creating a ZIP archive. Entries
are sorted and use normalized timestamps and permissions, so repeated builds
from unchanged input produce identical archive bytes. Existing destinations
are protected unless `--force` is supplied. Add `--manifest` to require an
integrity match before packaging.
With `--manifest`, the ZIP also omits every path listed in the manifest's
`excluded_paths`, including the manifest itself when generated inside the tree.
Distribute that manifest alongside the ZIP when needed.

Source trees may contain only ordinary files and directories. Named pipes
(FIFOs), filesystem sockets, and device nodes are rejected as special
filesystem entries, even when listed in manifest exclusions. They are not
counted as regular files. Boundary verification and reports return status
`1`; manifest generation, manifest-backed verification/reporting, and bundle
creation return status `2`. Existing output files remain intact. Ignored
directory contents remain pruned under the existing traversal policy.

Filesystem symbolic links, broken links, and Windows junctions/reparse points
inside the source tree are rejected. The scanner never descends into them.
Use regular files and directories in a stable source tree while building;
validation and packaging are not an atomic filesystem snapshot.

ZIP entries are copied in 1 MiB chunks, so large files are not loaded into
memory at once. When `--manifest` is supplied, the size and SHA-256 digest of
the bytes actually written to each entry are checked again before publishing.
A mismatch leaves the previous ZIP intact. ZIP creator metadata is normalized
across operating systems; archive bytes may differ from 0.6.1 even with the same
inputs. At the Python API level, `create_bundle(..., overwrite=False)` enables
exclusive publication; the default remains `True` for compatibility.

`report` combines the boundary audit, optional manifest integrity check,
version alignment, file count, byte total, extension summary, and actionable
recommendations. It is designed for a final offline release review and can be
rendered as JSON or Markdown. Markdown reports list each boundary violation
with its path and reason. With `--manifest`, they also show expected/actual
file counts and separate missing, modified, and unexpected path lists; empty
lists display `None`. Filename markup is escaped and control characters are
shown as literal escape sequences so each diagnostic stays on one list line.
JSON fields retain their original path strings. `report` returns `0` for a
ready release, `1` when checks fail, or `2` for input/read errors.

The repository's GitHub Actions workflow runs the unit test suite on every
push to `main` and pull request, on Linux and Windows with Python 3.10–3.13.

## Test

```text
python -m unittest discover -s tests
```

## Repository layout

```text
main.py                 Command-line entry point
nebula_public/          Read-only public metadata package
docs/                   Release scope and maintenance notes
tests/                  Automated checks
```

## Licensing

This public preview is published without a license grant. Contact the project
owner before reusing its contents.
