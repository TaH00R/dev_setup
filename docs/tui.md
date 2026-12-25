# Terminal interface

Dev Setup uses Textual and opens in a terminal with a dark default. Its native
bundles contain Python and all UI dependencies: users extract the appropriate
archive and run the executable without installing Python or pip. Source checkouts
require the development environment described in the [README](../README.md).

## Screenshots

These images come from `scripts/capture_tui.py`. It renders the real interface
with **fixture data**: a simulated macOS host with fake package managers and
temporary state. They show layout and wording, not native qualification.

| Page | Image |
| --- | --- |
| Dashboard | [dark](screenshots/dashboard-wide.png), [light](screenshots/dashboard-light.png), [high contrast](screenshots/dashboard-contrast.png) |
| Explore | [120x36](screenshots/explore-wide.png), [80x24 details](screenshots/explore-detail-compact.png), [ASCII symbols](screenshots/explore-ascii.png) |
| Installed, Updates | [Installed](screenshots/installed-wide.png), [Updates](screenshots/updates-wide.png) |
| Queue | [requests](screenshots/queue-wide.png), [running](screenshots/queue-active-wide.png), [failed](screenshots/queue-failure-wide.png), [recovery](screenshots/queue-recovery-wide.png) |
| Profiles | [120x36](screenshots/profiles-wide.png), [80x24](screenshots/profiles-compact.png) |
| Runtimes, History, Settings | [Runtimes](screenshots/runtimes-wide.png), [History](screenshots/history-wide.png), [Settings](screenshots/settings-wide.png) |
| Reviews | [install](screenshots/review-install-wide.png), [removal](screenshots/review-removal-wide.png), [administrator access](screenshots/review-elevation-compact.png) |

`python scripts/capture_tui.py <folder>` writes SVG files. Add `--png` to write PNG
files, which needs `rsvg-convert`, or `--only <name>` for one scene.

## Keys

| Key | Action |
| --- | --- |
| Tab, Shift+Tab | Next or previous control |
| Arrows, Enter | Move in a list, open the selected row |
| 1 to 9 | Open a page in menu order |
| Escape | Go back from details, then to the menu |
| / | Filter the current page |
| Space | Select a row where the page supports it |
| Ctrl+F | Search the catalog |
| Ctrl+P | Find a command (navigation and read-only actions) |
| F5 | Read installed tools again |
| Ctrl+C | Ask running work to stop |
| ? | Help |
| Ctrl+Q | Quit after running work stops |

At 100 columns or more, lists and details are side by side. Narrower terminals
show details in place of the list; Escape goes back. The tested sizes go down to
60x16. The key bar drops whole hints when they do not fit; Help lists them all.

Status always has a symbol and a word, so color is never the only signal.
**Settings** offers dark, light and high-contrast themes, and Unicode or ASCII
symbols.

## Packages, reviews and the queue

Explore combines the reviewed catalog with optional live results. Live results
are browse-only until a reviewed mapping exists. **Review install** plans one
tool; **Queue install** adds it to a combined plan.

A review lists the summary, effects, sources and exact commands. Cancel has
focus. Administrator access needs a separate checkbox. The plan is checked again
before it runs, and any change needs a new review. A blocked plan cannot be
approved, and the page says why. The [support matrix](support-matrix.md) lists
what is enabled.

Work continues while you use other pages. Cancelling can leave partial changes,
and nothing is rolled back. Output stays in memory for the session; History keeps
operation metadata only.

After an interruption, the Queue page lists the work to inspect. Acknowledge it
after inspection, then prepare a new review. Unknown inventory cannot be
acknowledged. If storage is unavailable, browsing works and changes are blocked.
See [recovery](lifecycle.md) and [native safety](native-safety.md).

Verification reads [native inventory](verification.md) again and changes nothing.
[Transaction inspection](transaction-inspection.md) shows installer and command
evidence without allowing execution.

## Profiles, runtimes and project files

Profiles has ten starter profiles and up to 100 saved ones. You can create, copy,
edit, delete, import and export them, or start from the tools on this machine.
**Compare** reports each item as installed, missing, version mismatch,
unsupported or unknown. **Queue missing** adds only the package items; runtimes and project files
have their own reviews. See [environments](environments.md).

Runtimes reviews exact versions through mise, uv and rustup when they are already
installed. Project file changes show the old and new content first. PATH, the
registry and shell startup files are never changed.

## Settings and support

Settings saves the theme, symbols, live search and search delay. Diagnostics are
previewed before export and exclude paths, environment values and command output.
Application update checks stay disabled without a trusted signed channel.

## Standalone verification

`python scripts/build_tui.py --smoke-test --archive` builds on the native target OS
and runs version/catalog/headless TUI checks with no Python on PATH, from outside
the repository. The interpreter and Textual assets are included and Qt is excluded.
Local builds are unsigned. Clean-machine checks and native builds on each system
are still needed before any production support claim. See the
[qualification record](tui-qualification.md).

## Performance check

`python scripts/benchmark_tui.py` measures startup, page switching and local search
with fixture data. It exits 1 if a limit is missed: 2 s for startup and 100 ms at
the 95th percentile for pages and search. Run it alone; other load changes the
result.
