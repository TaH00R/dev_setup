# Native transaction inspection

In Explore, select a curated package, source and optional exact version. Choose
an inspection action below the queue controls, then select **Inspect native
transaction**. The background worker reports installed/candidate versions, the
planned native command, privilege requirements and native effects. This screen
is display-only: approval is disabled, no installation is queued and no consent
is granted. Use the normal queue for a separately reviewed installation plan.

This adds a concrete read-only inspection step before native transaction
qualification. It does not complete dependency/conflict resolution or enable
production package mutations. Supported inspectors are WinGet and the existing
APT/Homebrew inspectors; other backends report that transaction inspection is
unavailable while inventory and native verification remain available.

## WinGet evidence

The inspector validates the selected mapping and asks WinGet to export its named
source configuration as JSON. The source must match all of these reviewed facts:

- Name `winget`, URL `https://cdn.winget.microsoft.com/cache`.
- Type `Microsoft.PreIndexed.Package`.
- Identifier and data `Microsoft.Winget.Source_8wekyb3d8bbwe`.
- Native trust flags `Trusted` and `StoreOrigin`.

Installation/upgrade inspection then calls exact-ID `winget show` using the
selected source, an optional exact version and disabled interactivity. It
requires one matching identity, candidate version and selected installer with
type, credential-free HTTPS URL and SHA-256. The complete supported metadata,
including native dependency/agreement sections, contributes to the revalidation
fingerprint. No catalog-provided shell strings or installer switches are used.

The current parser supports the English native metadata layout. Localized,
ambiguous, missing, failed, truncated or control-bearing output is refused rather
than interpreted as a complete review. This restriction affects transaction
inspection, not the structured JSON inventory path.

Removal inspection instead requires one installed native version and fingerprints
the native identity/version with the validated source. It does not download or
inspect a new installer or execute registry uninstall strings. Upgrade/removal
inspection rejects absent installations. Installer selection and scope follow
WinGet policy; file-level effects, dependency suitability, restart requirements
and service health cannot be fully inferred from this metadata alone.

The returned `TransactionInspection` contains a `CommandPreview`, not an
executable `Command` or an execution plan. Source/package agreements are never
accepted automatically. A guarded experimental core caller may use the inspector
for a reviewed plan, but changed metadata blocks execution before dispatch. The
normal application retains its native qualification policy in both planning and
execution. No downloaded report automatically enables a mutation.

## Validation (2026-11-19)

```powershell
.\.venv\Scripts\python.exe -m unittest tests.unit.test_winget_inspection -q
.\.venv\Scripts\python.exe -W error::ResourceWarning -m unittest discover -s tests -t . -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe scripts/build_tui.py --smoke-test --archive
```

The full suite ran 594 tests with three skips, including 21 terminal tests. Ruff,
formatting and mypy (Windows/Linux targets) passed. The rebuilt/extracted Windows
archive passed all four standalone checks with PATH empty.

Tests cover source URL/identity/type/trust, exact IDs and versions, malformed and
localized metadata, installer hashes/URLs, missing/ambiguous installations,
cancellation/failure/truncation, fingerprint drift and prevention of dispatch.
The terminal test exercises the inspection control and disabled approval, without
writing operation history or changing installed packages.

Real read-only WinGet inspections of Git passed for install, upgrade and removal.
The candidate for install/upgrade was `2.56.0.4` in this snapshot. The production
upgrade plan remained blocked. See the
[evidence record](evidence/transaction-inspection-2026-11-19.json) for validation
results and the current standalone archive hash. Earlier preview hashes remain
historical; the local ZIP is rebuilt at the same filename.

Next work is disposable Windows transaction qualification, including elevation,
native installer/dependency effects, cancellation and post-install verification,
followed by corresponding source/action qualification for the other backends.
This local inspection does not establish a clean-machine or signed release.

Native format references: [WinGet source export](https://learn.microsoft.com/windows/package-manager/winget/source),
[WinGet show metadata](https://learn.microsoft.com/windows/package-manager/winget/show).
