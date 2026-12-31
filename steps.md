# Dev Setup — terminal application roadmap

Updated 2026-12-25 after the Workbench interface redesign.
The existing core, catalog, adapters, persistence, recovery and native evidence
remain the foundation. The terminal app uses these services directly.

## Distribution requirement

**Users must not need Python or pip installed.** Ship a native executable bundle
for each supported OS/architecture, including its interpreter, terminal UI,
catalog and dependencies. Python is required only to develop/build from source.
Build on each target OS; verify extracted artifacts with Python absent from PATH.
Do not bootstrap the application using a system Python installation.

## Workbench interface and profiles (2026-12-25)

- [x] Redesign all nine pages, reviews, forms and help for 120x36, 80x24 and 60x16.
- [x] Add dark, light and high-contrast themes, ASCII symbols, a command palette and
  number keys for pages.
- [x] Add catalog filters and sorting, and a reason for every blocked action.
- [x] Save, edit, copy, import, export, compare and queue profiles.
- [x] Add [read-only commands](docs/cli.md) with JSON output and exit codes.
- [x] Extend the catalog to 31 packages and 79 mappings. The new mappings are not
  enabled for changes.
- [x] Build and check an extracted Linux x86_64 preview.
- [ ] Bring page switching and search safely under 100 ms. Two of three measured
  runs passed.
- [ ] Complete the external items in the [release checklist](docs/release.md#release-checklist).

Inventory is read again at each start; it is not cached between sessions, so old
data is never shown as current. Results are in the
[qualification record](docs/tui-qualification.md).

## Current migration

- [x] Replace the GUI with a tested Textual TUI and standalone Windows preview.
  Remove Qt widgets, dependency files and GUI tests; update entry points, native
  bundle specification and CI. Preserve the dark default. Verify navigation,
  source-aware search, combined planning, consent/elevation, background work,
  streamed logs, cancellation, durable history/recovery, manifests, runtimes,
  project changes, settings, diagnostics and manual application update checks.
- [ ] Qualify the standalone TUI on clean Windows, Linux and macOS machines.
  Verify executable permissions, Unicode, terminal resize, keyboard-only use,
  shutdown during work, missing package managers and migration of saved state.
  Building a bundle and running it on a development machine is preview evidence.
  - [x] Add independent extracted-artifact CI jobs for all three platforms;
    validate archive hash/target, executable permissions and isolated runtime.
  - [x] Extend bundled smoke checks to all nine pages, keyboard search/quit,
    80x24 resizing and Unicode; redirect state outside user directories.
  - [ ] Collect successful fresh-runner Windows/Linux/macOS qualification reports
    and complete interactive clean-machine/state-migration checks.
- [ ] Complete native package workflow qualification (previous milestone 16).
  - [x] Enable the tested [Linux and macOS preview](docs/native-qualification.md)
    for APT Git and CMake, Pacman fzf and Homebrew core ripgrep.
  Existing disposable Ubuntu/APT evidence covers installation, real upgrade,
  removal, verification, stale plans, provenance, signed-cache integrity,
  controlled cancellation and explicit post-repair recovery. Native elevation,
  broader configure/script/graceful interruption, Homebrew upgrades, casks and
  repository/key policy remain open. Keep unsupported scopes visibly explained.

## Working terminal workflows

Each workflow needs real service integration and deterministic terminal tests;
creating a menu item alone does not satisfy these acceptance criteria.

- [x] Dashboard: platform, architecture, manager availability, inventory errors.
- [x] Explore: curated/live provenance, debounce, stale-search cancellation,
  categories, platform/source selection and complete package details.
- [x] Queue: multiple requests, dependency-aware combined preview, exact commands,
  explicit consent and separate elevation, worker progress, bounded logs and
  cancellation. Inspect/acknowledge interrupted work before a fresh retry.
- [x] Installed/Updates: native version/source inventory, verification and reviewed
  removal/upgrade, with unavailable or unqualified actions explained.
- [x] Presets: starter bundles, editable user collections, safe import/export,
  unsupported cross-platform items and separate runtime/project-file review.
- [x] Runtimes: exact versions through existing mise/uv/rustup; reviewed project
  version/environment files. No silent PATH or shell edits or manager bootstrap.
- [x] Settings/History/Support: persistent preferences and output-free audit,
  guarded history clearing, diagnostics preview/export and signed-channel update
  checks. No automatic application update installation.

## Subsequent development

1. Complete native planning and mutation qualification, prioritizing Windows
   WinGet/Scoop. Read-only inventory is now implemented for all existing backends,
   with independent executable detection and Windows application registration;
   this does not enable install/remove/update operations.
   Read-only native verification is now wired independently, including WinGet;
   native transaction review and mutation qualification remain unfinished.
2. Complete combined queue recovery/retry and full package metadata presentation.
3. Complete portable environment composition, project configuration and drift checks.
4. Expand discovery/providers and curated catalog only with verified mappings.
5. Broaden tested distro adapters and runtime-manager capabilities.
6. Harden settings migrations, diagnostics, cancellation and concurrent-instance safety.
7. Build native Linux/macOS standalone artifacts; add signing/notarization and
   clean-machine install/upgrade evidence before declaring a production release.
8. Publish user/contributor/catalog documentation and a reviewed release process.

Automatic release publication remains deferred. A successful TUI test or native
smoke report does not enable package mutations or prove every backend complete.
See [terminal usage](docs/tui.md), [support matrix](docs/support-matrix.md) and
[native evidence](docs/native-qualification.md) for the implemented scope.

## Migration validation (2026-11-18)

The full suite passed 560 tests with one platform-specific skip, including 18
terminal interaction tests. Ruff, formatting, mypy and catalog validation passed.
The Windows executable and extracted archive passed version, catalog and headless
TUI checks with PATH empty and Python environment overrides removed. A real
Windows terminal session opened the bundled TUI and exited with Ctrl+Q.
The archive contains its Python runtime and no Qt binaries. This is unsigned
Windows preview evidence; clean-machine and Linux/macOS validation remain open.
See [the detailed record](docs/tui-qualification.md).

The user requested seven commits for this migration: roadmap; persistent session;
terminal views/reviews; entry/build migration and GUI removal; terminal tests;
standalone runtime verification; and documentation/validation.

## Extracted-artifact qualification follow-up (2026-11-18)

The next development step adds a fresh-runner artifact check after native builds,
with archive identity/hash verification and a portable result report. Python is
used only by the CI harness; the extracted application runs with PATH empty,
Python environment overrides removed and temporary HOME/application-state paths.
Local Windows checks and 563 tests (one skip) passed. CI jobs on Linux/macOS and
clean-machine interactive validation remain pending. See the
[qualification record](docs/tui-qualification.md#extracted-artifact-follow-up).

## Cross-platform inventory fix (2026-11-18)

- [x] Decouple installed-package readers from mutation/planning inspectors.
- [x] Wire WinGet, Scoop, pacman, RPM-backed DNF/zypper, APK and Flatpak inventory
  alongside existing APT/Homebrew readers. Include both user/system Flatpak apps.
- [x] Read Windows user/machine 32/64-bit registered applications independently.
- [x] Run catalog PATH/version observations with no native manager or after reader
  failure, label observations and display per-source errors on Installed.
- [x] Bound native inventory capture at 8 MiB, retain normal 64 KiB process output
  and reject failed/truncated/malformed snapshots.
- [x] Add deterministic reader/UI tests and opt-in native host/container CI checks.
- [x] Check real Windows application registration and disposable Ubuntu, Arch,
  Fedora, openSUSE and Alpine package inventories without installing packages.
- [ ] Complete native macOS, Scoop and Flatpak validation on provisioned hosts;
  mutation qualification remains a separate milestone.

See [inventory coverage](docs/inventory.md). This covers the project's supported
platform/backend matrix; it is not an exhaustive scan of every portable app,
store, language package manager, runtime environment or unsupported OS.

Validation for this fix: 576 tests, three skips; 19 terminal tests; Ruff and mypy
passed. Native Windows inventory and five disposable Linux database checks passed.
The rebuilt/extracted Windows executable passed standalone checks with PATH empty
and displayed installed tools in a real terminal. See
[the evidence record](docs/evidence/inventory-2026-11-18.json).

## Native verification follow-up (2026-11-19)

- [x] Connect read-only inventory readers to verification previews and execution
  without registering them as native transaction inspectors.
- [x] Re-read inventory on execution, enforce exact-version requests and reject
  disappearance, source/backend mismatch and incomplete or failed reads.
- [x] Add architecture-aware RPM, scoped Flatpak and reviewed-bucket Scoop aliases;
  keep ambiguous/foreign-scope records from satisfying catalog identities.
- [x] Show observed/requested versions and verification limits; persist results and
  allow inspection of interrupted read-only work without enabling mutations.
- [x] Test the actual Windows Verify control, core safeguards and native WinGet
  verification; retain disposable Linux checks and rebuild the standalone preview.

Validation: 586 tests run, three skipped, including 20 terminal tests. Ruff,
formatting and mypy (Windows/Linux targets) passed. Real WinGet verification of
Git succeeded without prepared mutation commands. Native transaction planning,
installation, upgrades and removal remain the next unfinished package workflow.
See [verification behavior](docs/verification.md).

## WinGet transaction inspection (2026-11-19)

- [x] Add a native WinGet transaction inspector with pinned source identity/type,
  exact candidate version, installer type/HTTPS URL/SHA-256 and metadata fingerprint.
- [x] Inspect removal using an unambiguous installed version; reject absent
  upgrade/removal requests and incomplete, ambiguous, localized or failed reads.
- [x] Expose display-only inspection in Explore, including planned command and
  privileges, without granting consent or preparing an executable UI plan.
- [x] Test source/candidate/metadata drift and prevention of installation dispatch;
  check real native Git install/upgrade/removal inspection without changing tools.
- [ ] Qualify Windows mutations in disposable environments with native elevation,
  installer/dependency effects, failure/cancellation and post-install verification.
- [ ] Add reviewed Scoop transaction inspection and equivalent backend scopes.

See [transaction inspection](docs/transaction-inspection.md). Native production
mutations remain blocked; inspection evidence does not automatically enable them.

Validation for transaction inspection: 594 tests run, three skipped, including
21 terminal tests. Ruff, formatting and Windows/Linux mypy targets passed. Native
Git inspections for install, upgrade and removal passed. The rebuilt/extracted
Windows preview passed all four standalone checks with PATH empty. See
[the evidence record](docs/evidence/transaction-inspection-2026-11-19.json).
