# Command-line reference

These commands are read-only. They cannot install, upgrade, remove or write a
file, and they do not load the terminal interface. In a source checkout, use
`python -m app` in place of `DevSetup`.

| Command | Result |
| --- | --- |
| `DevSetup inventory` | Package managers and recognized tools |
| `DevSetup inspect <id>` | One catalog tool, its state and every mapping |
| `DevSetup updates` | Upgrades offered by package managers |
| `DevSetup capabilities` | Allowed and blocked actions for this system |
| `DevSetup profile list` | Starter profiles |
| `DevSetup profile show <profile>` | A manifest, printed and not saved |
| `DevSetup profile compare <profile>` | Differences from this machine |
| `DevSetup profile snapshot` | Recognized tools as a manifest preview |
| `DevSetup catalog search <text>` | Curated catalog search |
| `DevSetup catalog validate` | Catalog check |

`<profile>` is a starter profile name or a manifest path. `profile snapshot`
accepts `--name` and `--pin-versions`. `inventory`, `inspect`, `updates`,
`capabilities` and the `profile` commands accept `--json`.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Complete |
| 1 | Failed |
| 2 | Invalid usage |
| 3 | Finished, but some evidence is missing, such as a failed inventory reader |
| 4 | The profile definitely differs from this machine |
| 130 | Cancelled with Ctrl+C |

`profile compare` returns 3, not 4, when the only open items are unknown.

## JSON

Successful commands print one object with `schema_version` (1), `command`,
`platform`, `data` and `errors`. Each entry in `errors` has `source`, `code` and
`message`. A blocked action has `"available": false` and a `reason`.

Output is local and can contain tool names and versions from your machine. Check
it before sharing.
