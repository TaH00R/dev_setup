# Dev Setup

A keyboard-first terminal application for discovering and managing developer tools
on Windows, Linux and macOS. The Qt GUI has been replaced by a Textual TUI.

**End users do not need Python or pip.** Native distributions bundle the
interpreter, terminal interface, catalog and runtime dependencies.

## Arch Linux and CachyOS

Download the x86_64 `.pkg.tar.zst` file and `SHA256SUMS` from the
[GitHub release](https://github.com/TaH00R/dev_setup/releases/latest).
From the download directory, verify the package and install it with Pacman.

```sh
grep '  dev-setup-bin-1.1.0-1-x86_64.pkg.tar.zst$' SHA256SUMS | sha256sum -c - &&
  sudo pacman -U ./dev-setup-bin-1.1.0-1-x86_64.pkg.tar.zst
dev-setup
```

The AUR submission is pending. To upgrade a manual install, download the new
package and repeat the verification and installation steps. The
[AUR packaging files](packaging/aur/) also support local builds with `makepkg`.
Installing Dev Setup through Pacman leaves the app's package permissions unchanged. See [supported actions](#what-can-change-your-system).

## Run the standalone app

Download the archive for your system from the
[releases page](https://github.com/TaH00R/dev_setup/releases/latest). Extract the archive for your OS and architecture, keep its bundled files together,
and open a terminal in the extracted directory:

| Platform | Launch |
| --- | --- |
| Windows | `.\DevSetup\DevSetup.exe` |
| Linux | `./DevSetup/DevSetup` |
| macOS | `./DevSetup.app/Contents/MacOS/DevSetup` |

Local builds are written to `dist/`, with distributable archives and SHA-256
metadata beside them. Release archives are **unsigned**, so Windows SmartScreen or
macOS Gatekeeper can warn before the first launch. Compare the SHA-256 with the
release page before you run one. They have not been tested on clean machines.

The application can manage a Python toolchain
without depending on a separately installed Python runtime for its own startup.

## Terminal workflows

![Explore page with the tool list and details](docs/screenshots/explore-wide.png)

| | |
| --- | --- |
| ![Dashboard](docs/screenshots/dashboard-wide.png) | ![Profiles](docs/screenshots/profiles-wide.png) |
| ![Install review with Cancel focused](docs/screenshots/review-install-wide.png) | ![Queue after a failed operation](docs/screenshots/queue-failure-wide.png) |

These are real renders of the interface with **fixture data**: a simulated macOS
host with fake package managers. They do not show qualified native support. The
[terminal guide](docs/tui.md#screenshots) has the rest.

- Dashboard: manager status, starter tools and the profiles closest to ready.
- Explore: search, category/source/status filters, sorting and package details.
- Installed and Updates: recognized tools, native versions and offered upgrades.
- Queue: one reviewed plan for several tools, live output, cancellation and
  inspection of interrupted work.
- Profiles: starter and saved profiles, comparison with this machine, and portable
  JSON import/export.
- Runtimes: exact versions through existing mise, uv and rustup, and reviewed
  project files.
- History and Settings: output-free audit history, dark, light and high-contrast
  themes, Unicode or ASCII symbols, and diagnostics preview/export.

Press `?` for all keys, `1` to `9` for pages, Ctrl+F to search, Ctrl+P for
commands, F5 to refresh, Ctrl+C to request cancellation and Ctrl+Q to quit.
Quitting waits for owned work to finish or stop.

### What can change your system

Every change opens a review with the exact commands. Cancel has focus, and
administrator access needs its own checkbox.

| System | Install and remove | Upgrade |
| --- | --- | --- |
| Windows x64 | 19 curated WinGet mappings | WinGet offers for those mappings |
| Ubuntu 24.04 x86_64 | Git and CMake via APT | Git |
| Arch Linux x86_64 | fzf from Extra via Pacman | Use a separate full system upgrade |
| Apple Silicon macOS | ripgrep from Homebrew core | Pending |

The Linux and macOS actions are a **limited preview**. Linux requires root or a
working graphical Polkit agent. The tests ran as root in disposable containers.
Pacman requires a fully updated Arch system and refuses extra package changes.
Arch derivatives such as CachyOS retain read-only access. Homebrew casks and
Intel Macs remain outside the preview.

Run `DevSetup capabilities` to check this machine. See the
[support matrix](docs/support-matrix.md) and [test evidence](docs/native-qualification.md).

## Read-only command line

The same executable has commands for scripts. None of them can install, upgrade,
remove or write a file. Add `--json` for stable output.

```sh
DevSetup inventory --json
DevSetup inspect git
DevSetup updates
DevSetup capabilities
DevSetup profile compare "Python Developer"
```

See the [command reference](docs/cli.md) for output and exit codes.

## Develop from source

Python 3.10 to 3.14 is a **development requirement**, not an end-user prerequisite.

```sh
python -m venv .venv
# Activate the environment using the appropriate command for your shell.
python -m pip install -r requirements-dev.txt
python -m app tui
```

`python -m app` opens the TUI in an interactive terminal. Piped/headless invocation
prints help; catalog commands stay usable without loading the interface.
`python main.py` is an equivalent source launcher.

Build a standalone native distribution on the target OS:

```sh
python -m pip install -r requirements-tui.txt -r requirements-security.txt "pyinstaller>=6.22,<7"
python scripts/build_tui.py --smoke-test --archive
```

The smoke checks run the absolute bundled executable from an unrelated directory
with an empty PATH and Python environment overrides removed. They exercise its
version, catalog validation and headless TUI startup using the embedded runtime.
CI builds native Windows, Linux and macOS artifacts; no GUI libraries are needed.
Signing/notarization and release publication retain their separate approval gates.
See [distribution](docs/release.md).

## Repository

```text
app/tui/             Terminal pages, review screens and background-work routing
application/         UI-independent persistent session and environment workflows
services/            Catalog, discovery, inventory, planning, operations and recovery
models/              Typed package, runtime, plan and operation records
package_managers/    Native adapters and reviewed inspection code
runtimes/            Version-manager adapters
persistence/         SQLite preferences, history and durable lifecycle records
system/              Platform integration, safe process runner and diagnostics
catalog/             Reviewed JSON package definitions
packaging/           Standalone native bundle specification
scripts/             TUI builds, signing and guarded native qualification
app/legacy/          Preserved original source-only installer menu
```

The core imports without Textual, Qt or third-party libraries. Native commands use
argument arrays and `shell=False`; catalog entries contain metadata, not scripts.

## Validate changes

```sh
python -W error::ResourceWarning -m unittest discover -s tests -t . -v
python -m app catalog validate
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

Terminal interaction tests use injected fake backends and temporary state. Ordinary
tests never install developer tools. Real native qualification runs only in
explicitly approved disposable environments. The original installer menu remains
source-only via `python -m app legacy` with `requirements.txt`; it does not use the
new planning/consent services and is excluded from standalone distributions.

## License

[MIT](LICENSE)
