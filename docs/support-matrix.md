# Reviewed support matrix

This matrix describes implemented command contracts and reviewed catalog scope.
Root-run APT smoke and real Git upgrade checks passed in a disposable Ubuntu
24.04 x86_64 container. A separate native run passed download cancellation,
durable recovery and a controlled exit-zero verification failure. A read-only run
also passed altered-origin rejection using a private cache. Repository URL
rejection against an existing private cache also passed. Signing-key
content/reference drift now invalidates stale approval as well. Fresh signed
indexes were accepted with current keys and rejected with removed keys. Altered
signed payloads were rejected with `BADSIG`. Cached release signatures now block
corrupted-cache plans and stale approval as well. Package indexes are now decoded
and checked against authenticated release SHA-256 and size entries. Signed release
dates and declared expiries are checked again before execution. Controlled DPKG
unpack cancellation now has partial-state refusal evidence. A separate controlled
native repair case passes reinspection, acknowledgement and fresh install/remove.
Native elevation, broader repair/transaction cancellation and wider macOS coverage
remain open. Metadata matches alone do not establish backend availability or a
complete installation plan. All mutations retain command-bound approval.

The [terminal workflow](tui.md) reads installed software through APT, Homebrew,
WinGet, Scoop, pacman, the local RPM database for DNF/zypper, APK and Flatpak.
Windows additionally reads registered applications in both user/machine and
32/64-bit registry views. Catalog executable detection runs independently on every
platform, including when no package manager is available. See
[inventory behavior and validation](inventory.md). Read-only inventory does not
grant installation-planning or mutation support.

## Application workflow support (milestone 16, in progress)

Windows x64 installs, offered upgrades and removals are enabled for nineteen curated WinGet mappings:
Python, Node.js LTS, OpenJDK, .NET, Git, CMake, GCC, VS Code, PostgreSQL, Docker
Desktop, GitHub CLI, uv, ripgrep, Android Platform Tools, Go, Deno, Bun, Ninja and
Neovim. `DevSetup capabilities` shows the policy for the current system.
The Linux and macOS preview below uses the same policy at planning and
execution. Clean-machine installation qualification remains pending.

| Scope | Command construction | Discovery / inventory readers | Verified operation service | Production mutations |
| --- | --- | --- | --- | --- |
| APT, reviewed Ubuntu 24.04 mappings | Implemented | Implemented | Root Ubuntu x86_64 smoke, Git upgrade, download cancellation/recovery, controlled verification failure, origin/URL/key-drift rejection, fresh-index authentication and cached/signed-release tampering rejection observed | Git install, upgrade and removal. CMake install and removal |
| Homebrew core/cask, reviewed macOS ARM64 mappings | Implemented | Implemented | Native core ripgrep lifecycle on Apple Silicon | Core ripgrep install and removal only |
| Pacman, Arch Linux x86_64 | Implemented | Implemented | Native Extra fzf lifecycle with a single-package transaction | fzf install and removal only |
| WinGet | Implemented | Inventory, verification and live discovery implemented | Source, candidate and installer revalidation | Reviewed installs, WinGet-offered upgrades and removals on Windows x64 |
| Scoop, DNF, zypper, apk, Flatpak | Implemented where declared below | Read-only inventory implemented; live discovery where a provider exists | Read-only identity/version verification implemented; transaction review not enabled | Disabled |
| Chocolatey, MacPorts, Snap | Deferred | Deferred | Deferred | Disabled |

`DesktopServices` requires qualification by default and supplies the same policy
to planning and execution. Direct core `Planner`/`OperationService` callers retain
their experimental APIs for compatibility; callers outside the normal TUI
must supply an appropriate mutation policy. The explicit
`require_native_qualification=False` composition is used by fake fixtures and the
WinGet qualification runner. Linux and macOS smoke jobs exercise the normal
policy. No downloaded report or smoke pass automatically enables an action.

The opt-in [native qualification procedure](native-qualification.md) prepares
repeatable hosted Ubuntu/container and macOS jobs. Local APT container smoke and
real Git upgrade evidence is [retained](native-qualification.md#retained-apt-evidence-2026-11-15).
The [failure report](native-qualification.md#retained-apt-failure-evidence-2026-11-16)
adds download cancellation, recovery and controlled verification-failure evidence.
The [cached-origin report](native-qualification.md#retained-apt-cached-origin-evidence-2026-11-16)
adds rejection of altered native cache metadata before mutation dispatch.
The [source report](native-qualification.md#retained-apt-repository-url-evidence-2026-11-16)
adds repository URL changes against an existing private cache.
The [key report](native-qualification.md#retained-apt-signing-key-drift-evidence-2026-11-16)
adds stale approval rejection after key content or reference changes.
The [authentication report](native-qualification.md#retained-apt-fresh-index-authentication-evidence-2026-11-16)
adds fresh-index acceptance with current keys and rejection with removed keys.
The [tampering report](native-qualification.md#retained-apt-signed-payload-tampering-evidence-2026-11-16)
adds `BADSIG` rejection of an altered signed release before package index retrieval.
The [cached-release reports](native-qualification.md#retained-apt-cached-release-authentication-evidence-2026-11-16)
add offline signature verification before install/upgrade review and stale-approval
rejection after cached-release corruption. The tested verifier is gpgv 2.4.4.
The [index reports](native-qualification.md#retained-apt-package-index-integrity-evidence-2026-11-17)
add cached package-index checksum/size verification and corruption rejection.
The [signed-time reports](native-qualification.md#retained-apt-signed-time-evidence-2026-11-17)
add controlled-clock future-date rejection against real signed metadata. Declared
expiry boundaries are unit-tested; the static native fixture has no expiry field.
The [DPKG fault report](native-qualification.md#retained-apt-dpkg-interruption-evidence-2026-11-17)
adds a controlled unpack interruption with partial inventory and blocked recovery;
its scope ends before repair. The separate
[post-repair report](native-qualification.md#retained-apt-post-repair-recovery-evidence-2026-11-18)
adds fixed native repair, fresh inspection/acknowledgement and a verified fresh
install/remove cycle while preserving cancelled history.
Hosted jobs have not been dispatched here. Elevation, broader DPKG transaction
cancellation/repair, replay policy for archives without expiry, key-validity policy, macOS
and cask qualification remain open. Milestone 16 remains unchecked.

## Adapter command capabilities (not production enablement)

| Backend | Host selection | Version / search / inventory / show | Install / remove | Individual upgrade | Reviewed package sources |
| --- | --- | --- | --- | --- | --- |
| WinGet | Windows | Implemented | Implemented | Implemented | WinGet community source |
| Scoop | Windows; authorized fixed bridge | Implemented | Implemented | Implemented with native refresh caveat | Main/extras remote and installed-origin checks; no bundled Scoop entries yet |
| Homebrew | macOS | Implemented | Implemented | Implemented | Core formulas and casks |
| APT | Debian family | Implemented | Implemented | Implemented | Bundled Ubuntu 24.04 mappings |
| pacman | Arch family | Implemented | Implemented | Unsupported | Extra on Arch; no derivative-distro substitution |
| DNF | Fedora/RHEL family | Implemented | Implemented | Implemented | Fedora 43, configured fedora/updates repositories |
| zypper | SUSE family | Implemented | Implemented | Implemented | Tumbleweed OSS via the existing repo-oss alias |
| apk | Alpine family | Implemented | Implemented | Unsupported | Alpine 3.22 main, reviewed patch levels 3.22.0 through 3.22.8 |
| Flatpak | Known Linux families, x86_64/ARM64 | Implemented | Implemented | Implemented | Existing per-user Flathub; stable full application refs |
| Chocolatey | Windows | Deferred | Deferred | Deferred | No adapter or reviewed mappings shipped |
| MacPorts | macOS | Deferred | Deferred | Deferred | No adapter or reviewed mappings shipped |
| Snap | Linux | Deferred | Deferred | Deferred | No adapter or reviewed confinement/license flow shipped |

The schema recognizes later backend names, but that does not advertise an
implemented adapter. Later adapters must use the same `PackageManager`
capability/build/approval contract and exact-command tests; no empty adapter
classes or invented command support are shipped.

Native version selection remains unsupported for the five new adapters.
Queries return bounded native output. The Pacman inspector checks the transaction
against the local database and rejects additional packages, replacements and
conflicts.
See [operation services](operations.md) for the distinction between command
capabilities and enabled workflows. Live discovery belongs to step 8.
Compatible family detection can expose read-only
commands on derivatives, but package mutations require the exact reviewed
distribution, release and source. Manager availability is detected separately.

## Source and operation limits

- pacman reads existing sync databases and installs exact `extra/<name>` targets.
  It never adds `-Sy` or performs `-Syu`. The host must already be coherently
  updated. Individual upgrade is refused rather than implementing a partial or
  silent full-system upgrade.
- DNF uses cache-only reads. Mutations select fedora/updates and disable native
  orphan dependency cleanup on removal. No full-system upgrade, repository
  configuration, plugin installation, or signature-check bypass is requested.
- zypper uses non-interactive, no-refresh requests and an existing repo-oss alias.
  Normal native trust checks stay enabled. Selected-package updates do not
  replace Tumbleweed's distribution-update workflow; native dependency effects
  must be reviewed by the later planner.
- apk reads cached metadata and limits selected package operations to the
  reviewed HTTPS main repository using process-local repository options. It
  does not edit `/etc/apk/repositories`. Its reviewed upgrade command is not
  scoped to a named package, so the adapter refuses upgrade.
- System mutations require root or a native Polkit agent; missing elevation is
  an explicit error. The new adapters reject URLs, paths, local RPM/APK archive
  filenames, wildcards, groups and option/version expressions as package IDs.
- Flatpak uses per-user scope and an exact app/ID/architecture/stable reference.
  Before selected package operations, `execute()` checks the configured Flathub
  URL; before removal/update it checks installed origin. Truncated checks fail
  closed. Remote addition, system scope, permission overrides, data deletion
  and explicit commit/version selection are not exposed. Native runtime and
  extension changes/cleanup are called out in the mutation preview and must
  be included in the later dependency/consent review. Search may refresh native
  appstream metadata, but cannot bootstrap a manager or add a remote.

Repository aliases are not cryptographic origin pinning. The future planner
must inspect current candidate origins, installed provenance and transaction
effects before approving execution, including systems with altered native repo
configuration. Use adapter `execute()` for source preflights, not the low-level
runner directly. Process cancellation remains best effort as documented in
[the runner guide](package-managers.md).

## Catalog coverage

The catalog now contains **31 packages and 79 reviewed mappings**. The eleven
additions from December 2026 are LLVM, Make, Maven, Redis, SQLite, rustup, Git
LFS, fzf, jq, PowerShell and tmux. Of these additions, only the Arch
Extra fzf mapping supports changes.
Windows x86_64 and macOS ARM64 scopes remain deliberately narrow. Git gains
Arch Extra, Fedora 43, openSUSE Tumbleweed git-core, and Alpine 3.22 mappings;
rolling Arch/Tumbleweed mappings use exact distro IDs without invented release
numbers. VS Code gains a community Flathub mapping for Ubuntu 24.04 x86_64.
It is separate from the Microsoft APT repository and requests broad host,
network, device and SSH-agent permissions in the reviewed manifest.

All ten roadmap groups now have starter coverage:

| Group | Reviewed examples |
| --- | --- |
| Languages/runtimes | Python, Node.js, OpenJDK 21, .NET SDK, Go, Deno, Bun, rustup |
| Compilers/build/debugging | GCC C/C++, LLVM, CMake, Ninja, Make, Maven |
| Editors | Visual Studio Code, Neovim |
| Databases | PostgreSQL, Redis, SQLite |
| Containers | Docker Desktop and Docker Engine as separate packages |
| Cloud/DevOps | GitHub CLI |
| Git/API/networking | Git, Git LFS |
| Python/JavaScript/data tooling | uv |
| Mobile | Android SDK Platform-Tools (ADB/Fastboot) |
| Terminal/productivity | ripgrep, fzf, jq, tmux, PowerShell |

These are reviewed representatives rather than the entire aspirational package
list. uv tooling is distinct from Python runtime provisioning. Android platform
tools do not include Android Studio, a complete SDK, drivers or an emulator;
their vendor terms remain explicit. The narrowly reviewed `adb version`
detection subcommand is allowed, while device/shell/flash commands remain
outside the detection schema. GitHub authentication is a separate user action.

CUDA/driver compatibility, full mobile SDK component selection, commercial IDE
license flows, additional servers/services and the remaining catalog candidates
are intentionally deferred until mappings and their system changes are reviewed.
No package substitution is performed for unsupported platforms.

## Review sources

Each added mapping records its evidence URL and review date in the JSON entry.
Native command semantics were checked against primary references:

- [pacman manual](https://man.archlinux.org/man/pacman.8.en).
- [DNF reference](https://dnf.readthedocs.io/en/latest/command_ref.html) and [DNF5 reference](https://dnf5.readthedocs.io/en/latest/dnf5.8.html).
- [zypper manual](https://manpages.opensuse.org/Tumbleweed/zypper/zypper.8.en.html).
- [Alpine package documentation](https://docs.alpinelinux.org/user-handbook/0.1a/Working/apk.html) and [apk upgrade contract](https://git-old.alpinelinux.org/apk-tools/tree/doc/apk-upgrade.8.scd?id=0867d629b96d3f5e312d9670f51581e7225e3aad).
- [Flatpak command reference](https://docs.flatpak.org/en/latest/flatpak-command-reference.html) and [community VS Code manifest](https://github.com/flathub/com.visualstudio.code/blob/master/com.visualstudio.code.yaml).
- [Released Alpine 3.22 images](https://dl-cdn.alpinelinux.org/alpine/v3.22/releases/x86_64/) establish the exact reviewed patch-level list.

## Step 5 validation

Local Windows/CPython 3.14.7 checks on 2026-11-11:

| Exact command | Result |
| --- | --- |
| `.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -q` | 177 passed, including exact new backend commands, source/origin refusals, capabilities and category coverage. |
| `.\.venv\Scripts\python.exe -m catalog validate` | 14 packages, 39 reviewed mappings valid. |
| `.\.venv\Scripts\python.exe -m ruff check .` | Passed. |
| `.\.venv\Scripts\python.exe -m ruff format --check .` | 43 files already formatted. |
| `.\.venv\Scripts\python.exe -m mypy` | No issues in 27 source files. |
| `git diff --check` | Passed. |

Native package operations are mocked; package registry/documentation reads were
performed only for manual source review. No software was installed, removed or
upgraded. Remote OS CI, actual native-version compatibility, elevation, repository
configuration and clean-machine integration remain unverified locally. No new
dependency was introduced. These are the historical step 5 results; step 6
inventory/planning/verification scope is documented in [operation services](operations.md).
