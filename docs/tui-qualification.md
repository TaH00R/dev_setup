# Terminal interface qualification

## Workbench interface, Linux preview (2026-12-25)

The [evidence record](evidence/tui-linux-x86_64-2026-12-25.json) has the full
numbers. This is developer-machine evidence with fake package managers. It does
not qualify any native package change.

| Check | Result |
| --- | --- |
| Tests, Python 3.14.10 and 3.12.16 | 649 run, 12 skipped, no failures on each |
| Ruff, formatting, mypy, diff check | Passed |
| Catalog | 31 packages, 79 mappings valid |
| Extracted Linux x86_64 archive, empty PATH, temporary home | Passed |
| Bundled first render in a pseudo-terminal | 1.11 s (limit 4 s), Ctrl+Q exits 0 |
| Source startup | 1.04 to 1.05 s (limit 2 s) |
| Page switch, 95th percentile, three runs | 118.6, 87.2, 90.7 ms (limit 100 ms) |
| Local search, 95th percentile, three runs | 104.3, 76.7, 93.9 ms (limit 100 ms) |

Page and search times are close to the limit: one of three runs missed both while
other applications were using the computer. Treat this target as borderline.

The unsigned `DevSetup-0.1.0.dev0-linux-x86_64.tar.gz` is 32,124,763 bytes, SHA-256
`3cdf6c5e7d9e1162a0886138bac74bfb9018ba5d4c60c94918e78bd76e159ebb`. It was built on a
rolling distribution and **needs glibc 2.44 or newer**, so it will not start on
most current stable distributions. Build release archives on the oldest supported
distribution. This was the `0.1.0.dev0` build; release 1.0.0 archives come from CI,
where Linux is built on Ubuntu 22.04.

Rendered screens were inspected at 120x36, 80x24 and 60x16, in all three themes and
with ASCII symbols. [Selected images](tui.md#screenshots) are kept in the
repository.

Still open: clean-machine checks, Windows and macOS builds of this version, and
everything listed in the [release checklist](release.md#release-checklist).

# Earlier records

The records below describe earlier versions and keep their original numbers.

## Terminal migration and standalone preview validation

The 2026-11-18 pivot removes `app/ui/`, GUI tests and Qt requirements. The new
Textual front end reuses the existing core, catalog, native qualification policy,
SQLite schema, lifecycle recovery and environment services. The default is dark.
The current product plan is [steps.md](../steps.md).

## Tested terminal workflows

Headless Textual tests exercise keyboard navigation at 130x55 and resize to 80x24,
curated/category search, cancelled stale live searches with source identity,
preserved source/version selection during partial results, actual queue controls,
combined package plans, declined consent, separate elevation approval, background
execution, cancellation, waiting on quit, native inventory/update/verification,
SQLite history/recovery, explicit acknowledgement, manifest import/export,
project-file consent, exact runtime installation with post-install verification,
settings/theme persistence, reviewed diagnostic exports and unavailable storage.
Native commands/network responses are injected fakes in these tests. Package
support is still governed by the [existing qualification gates](support-matrix.md).

Executed from the repository's development virtual environment on Windows:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -t . -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m app catalog validate
```

The suite passed **560 tests with one skip**, including **18 terminal tests**.
Ruff checked 162 files; mypy checked 91 sources. Catalog validation passed for
14 packages and 39 reviewed mappings. Replaced GUI tests are no longer counted.

## Initial standalone Windows artifact (historical snapshot)

Build command:

```powershell
.\.venv\Scripts\python.exe scripts/build_tui.py --smoke-test --archive
```

The [portable evidence record](evidence/tui-windows-x86_64-2026-11-18.json) binds the
Windows x86_64 archive by SHA-256 and size. The unsigned
`DevSetup-0.1.0.dev0-windows-x86_64.zip` is **21,284,756 bytes**, with SHA-256
`694f4690be240475dce1f7c8562d5b3b9d64dc72829e6ed48afa05194771ad56`.
Its ZIP CRC check passed; its bundled Python DLL is present and Qt binaries are
absent. PyInstaller 6.22.3 bundled the interpreter and Textual 8.2.8 with the
catalog, presets, native bridge and terminal assets.

The builder runs these absolute executable commands from an unrelated temporary
directory with `PATH` empty and `PYTHONHOME`, `PYTHONPATH`, `VIRTUAL_ENV` removed:

```text
DevSetup.exe --version
DevSetup.exe catalog validate
DevSetup.exe --self-check
DevSetup.exe --smoke-test
```

All four returned zero. The archive was also extracted into an isolated directory,
and all four checks passed against that extracted executable. A real Windows
terminal session opened the bundled dark TUI with PATH empty and app state
redirected to a build-only location; Ctrl+F opened Explore and Ctrl+Q exited zero.
No user's real state path or developer tools were modified by these checks.
End users do not need to install Python or pip.

This is a developer-machine Windows preview, not a clean-machine test, signed
release, Linux/macOS native build or package-manager qualification. Native builds
on all targets remain configured in CI, with Qt system dependencies removed.
Release publication remains deferred.

## Extracted-artifact follow-up

The build workflow now downloads the native bundle into a separate hosted-runner
job with no application dependencies installed. Before extraction it checks the
sidecar filename, size, SHA-256, operating system and architecture. Native macOS
extraction preserves framework links; Linux extraction preserves executable
permissions and applies the tar data filter. The job verifies executable access
and runs the extracted binary from another temporary directory with PATH empty.
Python environment overrides are removed and HOME, USERPROFILE, APPDATA,
LOCALAPPDATA and XDG paths are redirected to disposable directories. This tests
the shipped archive rather than relying on the builder's working bundle.

The expanded bundled smoke test navigates all nine screens, resizes to 80x24 and
140x45, renders international text, focuses search with Ctrl+F and exits with
Ctrl+Q. It disables startup discovery, and deterministic tests reject native
process creation or user-state writes. Actual missing-manager discovery,
interactive terminal rendering and saved-state migration remain separate checks.

Validation commands:

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -t . -q
.\.venv\Scripts\python.exe -m unittest tests.integration.test_packaging -q
.\.venv\Scripts\python.exe scripts/build_tui.py --smoke-test --archive
```

The full suite passed 563 tests with one skip; the packaging suite passed 16.
Ruff and mypy passed. The Windows archive was rebuilt and the workflow's embedded
extraction/qualification script was executed locally against it. The
[follow-up evidence](evidence/tui-windows-extracted-2026-11-18.json) records its
current hash and checks; the initial snapshot above retains its original hash.
The current local archive replaces the earlier preview at the same filename.

Hosted-runner results are not yet available. Each configured CI qualification job
uploads `standalone-qualification.json` with the artifact digest and pass/fail
result. These reports do not establish signing, interactive clean-machine
qualification or native package-manager support, and do not publish a release.

## Current inventory-enabled preview

The [inventory fix](inventory.md) supersedes the local preview archive again at
the same filename. Its [evidence record](evidence/inventory-2026-11-18.json) records
the current archive hash, standalone checks, real Windows Installed-page run and
native Linux database checks. Earlier artifact hashes above remain historical.

The [verification follow-up](verification.md) rebuilds the preview at the same
filename again. Its [evidence record](evidence/verification-2026-11-19.json)
records the current artifact hash and read-only verification checks.

The [transaction-inspection preview](transaction-inspection.md) is the next
rebuild at the same filename. Its
[evidence record](evidence/transaction-inspection-2026-11-19.json) supersedes the
local archive hash while preserving the earlier records as historical evidence.
