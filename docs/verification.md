# Read-only native package verification

Explore's **Verify** action now uses the installed-package readers as well as the
existing APT/Homebrew inspectors. This is a separate capability from transaction
planning: an inventory reader cannot review or authorize installation, upgrades
or removal, even for direct core callers without the application mutation policy.

Select a curated package and its compatible backend/source, optionally enter an
exact native version, then choose Verify. Review shows observed versions and the
limits of the check. After approval, execution refreshes native inventory rather
than reusing the preview snapshot. It fails if the requested identity disappears,
an exact version no longer matches, a known source changes, the backend/platform
differs, or inspection fails. PATH presence cannot satisfy native verification.

Verification establishes native package identity and an explicitly requested
version. Without a version request it checks presence. Unknown versions do not
satisfy exact-version requests. It does not establish repository authenticity,
historical download provenance or service health. Missing managers and unsupported
catalog mappings remain explicit errors. Arbitrary live-search packages are not
silently turned into curated verification targets.

## Native identity matching

- WinGet, pacman and APK match their exact native package IDs.
- RPM records retain architecture. Only a unique matching-architecture or noarch
  record may satisfy a plain package name; foreign architectures and ambiguous
  records do not satisfy it. Multiple installed versions remain distinct values.
- Flatpak's reviewed scope is a user-installed stable application of the host
  architecture with native origin `flathub`. System, beta, foreign-architecture
  and other-origin rows remain visible in Installed but cannot satisfy that scope.
  An origin label alone does not authenticate a remote URL or download.
- Scoop plain-ID aliases require user scope and an export bucket whose configured
  URL matches the reviewed main/extras repository. Unknown/custom buckets and
  global installs do not satisfy them. There are currently no bundled Scoop
  catalog entries; this does not add speculative package mappings.
- Windows registered applications and executable observations remain supplemental
  inventory, not substitutes for native package identity.

An interrupted verification can be inspected and explicitly acknowledged through
the same read-only reader. This does not allow read-only readers to reconcile
unqualified installation/removal operations. Results remain in durable history.

## Validation (2026-11-19)

```powershell
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -t . -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m mypy --platform linux
.\.venv\Scripts\python.exe scripts/build_tui.py --smoke-test --archive
```

The full suite ran 586 tests with three skips, including 20 terminal interaction
tests. It covers the Windows Verify button, persistent results, fresh execution
reads, exact versions, stale/disappeared records, cancellation/failure, source
changes, alias scope/ambiguity and read-only recovery. A real WinGet verification
of Git succeeded with zero prepared mutation commands. Disposable Ubuntu, Arch,
Fedora, openSUSE and Alpine queries passed with their native identity checks.

Ruff, formatting and mypy passed. The Windows preview was rebuilt; its extracted
archive passed version, catalog, self-check and terminal smoke checks with PATH
empty. The [evidence record](evidence/verification-2026-11-19.json) binds the
archive hash. Native macOS/Scoop/Flatpak execution and clean-machine release
qualification remain pending. Package mutations remain disabled by the normal
application qualification policy.
