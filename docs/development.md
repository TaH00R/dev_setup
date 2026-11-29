# Development baseline

The target Python range is CPython 3.10 through 3.14. The legacy code already
uses Python 3.10 structural pattern matching. The standalone build workflow checks native bundles on Windows, Linux and macOS.
Run the full regression suite locally with the commands below. Packaging and actual software installation need separate testing.

Create a local virtual environment with `python -m venv .venv`, activate it, then
run `python -m pip install -r requirements-dev.txt`. On Windows activation is
`.venv\Scripts\Activate.ps1`; on POSIX shells use `. .venv/bin/activate`.

Run these commands from the repository root:

```sh
python -W error::ResourceWarning -m unittest discover -s tests -t . -v
python -m app catalog validate
python -m ruff check .
python -m ruff format --check .
python -m mypy
git diff --check
```

Use `python -m ruff format .` to format the configured files. Ruff supplies
formatting, syntax checks, unused-import checks, and import ordering. Mypy checks
the application entry points and root-level `models/`, `system/`,
`package_managers/`, `runtimes/`, `persistence/`, `services/`, and release scripts strictly. The older `app/legacy/`
code is excluded from strict typing during migration. Both checkers are
development-only dependencies. Their version ranges bound major changes;
this baseline does not provide a dependency lock.

The optional desktop uses `requirements-tui.txt` (PySide6-Essentials, including
Qt Widgets and QtTest). Development requirements include it for strict GUI
typing and acceptance tests. Start the desktop with `python -m app gui`.
GUI tests run offscreen and mock native operations; CI sets `QT_QPA_PLATFORM=offscreen`.
The suite explicitly skips GUI checks when Qt is absent. See the
[desktop guide](tui.md) for workflow, worker lifecycle, and platform limits.

`requirements-security.txt` adds cryptography for Ed25519 release-signature
verification. It is included in development and frozen builds so signature tests
and release tooling run; core imports and desktop browsing do not require it.
The dependency is loaded only when verifying a configured signed release.
Builds additionally need `pyinstaller>=6.22,<7`. Use
`python scripts/build_tui.py --smoke-test --archive` for a local preview;
see the [release guide](release.md) for native signing and qualification gates.

Formatting/linting cover the new core, domain tests, the core import test, CLI
regression tests, catalog service/loader/schema tests, and `app/legacy/system_info.py`.
Runner, adapter, Scoop bridge, inventory inspection and operation service tests
are also in the formatting scope.
Expand scope when migrating a legacy module; avoid a repository-wide formatting
rewrite. All new core APIs need annotations. Keep
domain rules outside Qt, OS branches inside adapters, and metadata declarative.

Ordinary tests must mock package operations and network downloads. Never install
tools or upgrade the host as part of a unit test. Integration tests belong in
disposable CI environments. The core import test uses a separate isolated
interpreter without site packages, imports all modules in the root-level core
packages, and rejects legacy/GUI imports and processes. Keep core packages in
this repository root; do not recreate a nested `dev_setup/` directory.

The import boundary also covers `application/`. Desktop pages can be exercised
independently with `python -m unittest tests.gui.test_pages -q`; environment
workflow checks use `python -m unittest tests.unit.test_application_workflows -q`.
Both paths mock native work or use temporary files. The page suite includes a
fresh-process 200% scaling check; it does not require a real display server.

Runner tests spawn only disposable Python processes. Bridge tests run a fake
Scoop script through native PowerShell where available and respect execution
policy. They never invoke installed Scoop or install software. See
[package-manager boundaries](package-managers.md) before changing commands,
approval handling, elevation, output observers, or the reviewed script bridge.

Tests are grouped under `tests/unit/`, `tests/catalog/`, and `tests/integration/`;
shared synthetic inputs live in `tests/fixtures/`. Integration here means isolated
Python launchers, import checks, runner subprocesses and a fake Scoop bridge.
These checks do not validate native installation on clean machines.

The application starts with `python -m app` or `python main.py`. Use
`python -m app catalog search git` for a read-only catalog search. The catalog
data path is resolved relative to the source files, independently of the current
working directory. The legacy CLI is now explicit: `python -m app legacy`.
Its actual installation paths
are not a security-complete implementation of the new architecture. Use the
mocked regression suite to preserve behavior while replacing those paths.
