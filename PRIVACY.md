# Dev Setup Privacy Policy

**Effective date:** January 1, 2027

This policy applies to Dev Setup (DevSetup), the open-source developer-tool manager maintained by TaH00R, including version 1.0.0 distributed through Windows Package Manager (WinGet) and subsequent versions using the data practices described here.

## Information processed and why

Dev Setup is a local application for discovering and managing development tools. To provide its features, it processes the following information on your device:

- **Tool and system inventory:** installed developer tools, their versions and availability, native package-manager and runtime-manager availability, and operating system and architecture information. This information is used to identify installed tools, available updates, compatible actions and profile differences.
- **Preferences and profiles:** interface settings, saved tool profiles and profile names, and tool selections. These are retained so your preferences and development environments can be restored across sessions. You can also import or export profiles as JSON files.
- **Operation history and recovery:** operation and package identifiers, actions, package sources, versions, operation state, approval and completion timestamps, exit status, and durable checkpoints (including hashed inventory evidence). These records help you inspect system changes and recover from interrupted operations. The audit database does not store raw command output, command arguments, environment values, project files, passwords or tokens. Native command output remains transient in session memory and may contain sensitive information.
- **Local logs and diagnostics:** bounded application event logs contain timestamps and validated event, error and operation identifiers. Diagnostic reports contain application/runtime versions, normalized OS and architecture information, package-manager availability and a limited set of recent diagnostic events. Reports exclude usernames, hostnames, executable locations, environment values, exception text, native command output and audit rows. Diagnostic reports are previewed and exported only at your request; the export itself does not send data over the network.

## Storage, retention and security

Preferences, profiles, audit history and recovery records are stored in an application-owned SQLite database on your device. By default, its location is:

- Windows: %LOCALAPPDATA%\DevSetup\state.sqlite3 (under the current user's Local AppData directory).
- macOS: ~/Library/Application Support/DevSetup/state.sqlite3
- Linux: $XDG_STATE_HOME/DevSetup/state.sqlite3, or ~/.local/state/DevSetup/state.sqlite3 when XDG_STATE_HOME is unset.

The database is not encrypted. It uses operating-system file permissions; newly created POSIX database files use owner-only permissions. Existing directory permissions and Windows access control lists are retained. Protect the device and its backups accordingly.

The audit history retains the newest 2,000 records. Event log files rotate at 64 KiB with one backup. Preferences, saved profiles and unresolved recovery records remain until removed or replaced. Exported files and any copies or backups you make remain under your control.

## Network access and third-party services

Dev Setup invokes native package and runtime managers to discover, install, update or remove tools when supported. Those tools (including WinGet, APT, Pacman, Homebrew, mise, uv and rustup) may contact their configured repositories, distribution servers or other services, which may receive your IP address, requested package information, and other data according to their own settings and privacy policies. This policy does not govern third-party tools or services. Review each provider's terms and privacy practices.

Dev Setup's local audit records, saved preferences, profiles and diagnostic exports are not automatically submitted to the project maintainer as part of these documented workflows. Application update checks remain disabled without a trusted signed update channel. If you choose to share a diagnostic report, profile or issue on GitHub or elsewhere, the recipient's privacy practices apply. Review exports before sharing them and avoid including secrets or personal information in public reports.

## Your choices and control

You can edit or delete saved profiles in the application, choose whether to export diagnostics or profiles, and clear audit history. Clearing history retains preferences and recovery evidence needed for unresolved operations. To remove all local application data, first complete or reconcile outstanding work and close Dev Setup, then remove its application state files and any local logs and exports you no longer need. This does not undo changes previously made by native package managers, and uninstalling the application may leave local data behind. Recovery records may be needed to investigate incomplete operations; consider retaining a private backup if needed.

## Changes and contact

This policy may be updated as Dev Setup's features or data practices change. The current policy is maintained in this repository. For privacy questions or concerns, contact the maintainer through the [Dev Setup GitHub repository](https://github.com/TaH00R/dev_setup). Please do not include personal information or sensitive logs in public issues.

For technical details, see [local persistence and diagnostics](docs/persistence.md) and the [terminal user guide](docs/tui.md).
