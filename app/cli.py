"""Read-only commands. Nothing here can install, upgrade, remove or write a file.

Exit status: 0 complete, 1 failed, 2 invalid usage, 3 finished with incomplete
evidence, 4 the profile differs from this machine, 130 cancelled.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event
from types import FrameType
from typing import TYPE_CHECKING, Any

from app.text import plain
from models.planning import OperationAction
from package_managers.base import AdapterError
from services.browse import Toolbox, ToolView
from services.desktop import DesktopServices, DesktopSnapshot
from services.environments import starter_presets
from services.manifests import file_error_message, load_manifest, manifest_json
from services.profiles import DriftState, compare_profile, inventory_manifest

if TYPE_CHECKING:
    from models.environment import Manifest
    from models.specs import InstallSpec

OK, FAILED, INCOMPLETE, DIFFERENT, CANCELLED = 0, 1, 3, 4, 130
COMMANDS = frozenset({"inventory", "inspect", "updates", "capabilities", "profile"})
_MUTATIONS = (
    OperationAction.INSTALL,
    OperationAction.UPGRADE,
    OperationAction.UNINSTALL,
)


def add_commands(commands: Any) -> None:
    def command(parent: Any, name: str, text: str) -> argparse.ArgumentParser:
        parser: argparse.ArgumentParser = parent.add_parser(
            name, help=text, description=text
        )
        parser.add_argument(
            "--json", action="store_true", help="Print stable JSON (schema version 1)"
        )
        return parser

    command(commands, "inventory", "List recognized tools and package managers")
    inspect = command(
        commands, "inspect", "Show one catalog tool and its state on this machine"
    )
    inspect.add_argument("package", help="Catalog ID, for example git")
    command(commands, "updates", "List upgrades offered by package managers")
    command(commands, "capabilities", "Show which actions this system allows and why")
    profile = commands.add_parser(
        "profile", help="List, compare or preview portable profiles"
    )
    profiles = profile.add_subparsers(dest="profile_command", required=True)
    command(profiles, "list", "List starter profiles")
    for name, text in (
        ("compare", "Compare a profile with this machine"),
        ("show", "Print a profile manifest without writing a file"),
    ):
        parser = command(profiles, name, text)
        parser.add_argument(
            "profile", help="Starter profile name or a manifest file path"
        )
    snapshot = command(
        profiles, "snapshot", "Print recognized tools as a manifest preview"
    )
    snapshot.add_argument("--name", default="My workstation", help="Profile name")
    snapshot.add_argument(
        "--pin-versions",
        action="store_true",
        help="Include exact native versions and sources",
    )


def _spec(tools: Toolbox, spec: InstallSpec) -> dict[str, Any]:
    compatible = spec.support.supports(tools.services.host)
    actions = {}
    for action in (*_MUTATIONS, OperationAction.VERIFY):
        reason = tools.reason(spec, action)
        actions[action.value] = {"available": reason is None, "reason": reason}
    return {
        "backend": spec.backend,
        "source_id": spec.source.id,
        "native_id": spec.native_id,
        "os": spec.support.os.value,
        "architectures": [a.value for a in spec.support.architectures],
        "distributions": list(spec.support.distributions),
        "distribution_versions": list(spec.support.distribution_versions),
        "compatible": compatible,
        "privilege": spec.privilege.value,
        "reviewed_on": spec.review.checked_on.isoformat() if spec.review else None,
        "actions": actions,
    }


def _tool(tools: Toolbox, view: ToolView) -> dict[str, Any]:
    row = tools.row(view.package.id)
    return {
        "id": view.package.id,
        "name": view.package.name,
        "state": view.state.value,
        "versions": list(view.versions),
        "backend": row.backend if row else None,
        "source_id": row.source_id if row else None,
        "native_id": row.native_id if row and row.mapping else None,
        "reason": view.reason,
    }


def _errors(snapshot: DesktopSnapshot) -> list[dict[str, str]]:
    return [
        {"source": source, "code": error.code.value, "message": error.message}
        for source, error in snapshot.inventory.errors
    ]


def _find_profile(value: str) -> Manifest:
    for preset in starter_presets():
        if preset.name.casefold() == value.casefold():
            return preset
    path = Path(value).expanduser()
    if not path.exists() and path.suffix != ".json":
        raise ValueError(
            f"No starter profile or manifest file matches '{value}'. "
            "Run 'profile list' to see starter names."
        )
    return load_manifest(path)


class _Output:
    def __init__(self, services: DesktopServices, as_json: bool, command: str) -> None:
        self.services, self.as_json, self.command = services, as_json, command

    def emit(
        self,
        data: dict[str, Any],
        lines: Sequence[str],
        errors: Sequence[dict[str, str]] = (),
    ) -> None:
        if self.as_json:
            host = self.services.host
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "command": self.command,
                        "platform": {
                            "os": host.os.value,
                            "architecture": host.architecture.value,
                            "distribution": host.distribution.id
                            if host.distribution
                            else None,
                            "distribution_version": host.distribution.version
                            if host.distribution
                            else None,
                        },
                        "data": data,
                        "errors": list(errors),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            return
        for line in lines:
            print(plain(line))
        for error in errors:
            print(plain(f"{error['source']}: {error['message']}"), file=sys.stderr)


def _table(headings: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    widths = [
        max(len(str(row[i])) for row in (headings, *rows)) for i in range(len(headings))
    ]
    return [
        "  ".join(str(value).ljust(width) for value, width in zip(row, widths)).rstrip()
        for row in (headings, *rows)
    ]


def _inventory(services: DesktopServices, out: _Output, cancel: Event) -> int:
    snapshot = services.refresh(cancel)
    tools = Toolbox(services, snapshot)
    found = [v for v in tools.views() if v.state.present]
    versions = dict(snapshot.versions)
    managers = [
        {
            "id": item.backend,
            "available": item.available,
            "version": versions.get(item.backend),
            "reason": item.reason,
        }
        for item in snapshot.backends
    ]
    errors = _errors(snapshot)
    lines = _table(
        ("MANAGER", "STATUS", "VERSION"),
        [
            (
                item.backend,
                "available" if item.available else "missing",
                versions.get(item.backend, "unknown"),
            )
            for item in snapshot.backends
        ],
    )
    lines.append("")
    lines += (
        _table(
            ("TOOL", "VERSION", "SOURCE", "EVIDENCE"),
            [
                (
                    v.package.id,
                    v.version or "unknown",
                    row.backend if (row := tools.row(v.package.id)) else "unknown",
                    "native inventory" if row and row.mapping else "PATH observation",
                )
                for v in found
            ],
        )
        if found
        else ["No recognized tools were found."]
    )
    out.emit(
        {
            "collected_at": snapshot.collected_at.isoformat(),
            "managers": managers,
            "tools": [_tool(tools, v) for v in found],
        },
        lines,
        errors,
    )
    return INCOMPLETE if errors or not snapshot.inventory.snapshots else OK


def _inspect(
    services: DesktopServices, out: _Output, cancel: Event, package_id: str
) -> int:
    package = services.catalog.get(package_id)
    if package is None:
        raise ValueError(
            f"'{package_id}' is not in the curated catalog. "
            "Run 'catalog search' to find an ID."
        )
    snapshot = services.refresh(cancel)
    tools = Toolbox(services, snapshot)
    view = tools.view(package)
    errors = _errors(snapshot)
    mappings = [_spec(tools, spec) for spec in package.install_specs]
    lines = [
        f"{package.name} ({package.id})",
        package.summary,
        f"State: {view.state.value}. {view.reason}",
        f"Version: {view.version or 'unknown'}",
        f"License: {package.license or 'unknown'}",
        f"Homepage: {package.homepage}",
        "",
        *_table(
            ("OS", "SOURCE", "NATIVE ID", "THIS SYSTEM", "INSTALL"),
            [
                (
                    m["os"],
                    f"{m['backend']}/{m['source_id']}",
                    m["native_id"],
                    "yes" if m["compatible"] else "no",
                    "reviewable" if m["actions"]["install"]["available"] else "blocked",
                )
                for m in mappings
            ],
        ),
    ]
    out.emit(
        {
            "tool": _tool(tools, view),
            "category": package.category,
            "summary": package.summary,
            "homepage": package.homepage,
            "documentation": package.documentation,
            "license": package.license,
            "vendor": package.vendor,
            "dependencies": [d.package_id for d in package.dependencies],
            "mappings": mappings,
        },
        lines,
        errors,
    )
    return INCOMPLETE if errors else OK


def _updates(services: DesktopServices, out: _Output, cancel: Event) -> int:
    snapshot = services.refresh(cancel)
    report = services.updates(snapshot, cancel)
    offers = [
        {
            "id": c.package_id,
            "installed": list(c.installed),
            "offered": c.candidate,
            "backend": c.spec.backend,
            "source_id": c.spec.source.id,
            "restart_required": c.spec.restart_required,
        }
        for c in report.candidates
    ]
    out.emit(
        {"offers": offers, "cancelled": report.cancelled},
        _table(
            ("TOOL", "INSTALLED", "OFFERED", "SOURCE"),
            [
                (
                    c.package_id,
                    ", ".join(c.installed),
                    c.candidate,
                    f"{c.spec.backend}/{c.spec.source.id}",
                )
                for c in report.candidates
            ],
        )
        if offers
        else ["No upgrades were offered for the tools that could be checked."],
        [
            {"source": "updates", "code": "not_checked", "message": message}
            for message in report.errors
        ],
    )
    return INCOMPLETE if report.errors or report.cancelled else OK


def _capabilities(services: DesktopServices, out: _Output) -> int:
    tools = Toolbox(services, None)
    rows = []
    data = []
    for package in services.catalog.packages:
        compatible = [
            s for s in package.install_specs if s.support.supports(services.host)
        ]
        data.append(
            {"id": package.id, "mappings": [_spec(tools, s) for s in compatible]}
        )
        for spec in compatible:
            rows.append(
                (
                    package.id,
                    f"{spec.backend}/{spec.source.id}",
                    *(
                        "reviewable"
                        if tools.reason(spec, action) is None
                        else "blocked"
                        for action in _MUTATIONS
                    ),
                    "yes"
                    if tools.reason(spec, OperationAction.VERIFY) is None
                    else "no",
                )
            )
    unmapped = sum(not item["mappings"] for item in data)
    lines = (
        _table(("TOOL", "SOURCE", "INSTALL", "UPGRADE", "REMOVE", "VERIFY"), rows)
        if rows
        else ["No reviewed mapping exists for this system. Browsing still works."]
    )
    lines.append(
        f"\n{unmapped} of {len(data)} tools have no mapping for this system. "
        "Use --json for the reason behind each blocked action."
    )
    out.emit({"tools": data}, lines)
    return OK


def _profile(
    services: DesktopServices, out: _Output, cancel: Event, args: argparse.Namespace
) -> int:
    if args.profile_command == "list":
        presets = starter_presets()
        out.emit(
            {
                "profiles": [
                    {
                        "name": p.name,
                        "description": p.description,
                        "packages": [i.package_id for i in p.packages],
                    }
                    for p in presets
                ]
            },
            _table(
                ("PROFILE", "TOOLS"),
                [
                    (p.name, ", ".join(i.package_id for i in p.packages))
                    for p in presets
                ],
            ),
        )
        return OK
    if args.profile_command == "snapshot":
        snapshot = services.refresh(cancel)
        raw = manifest_json(
            inventory_manifest(snapshot, args.name, pin_versions=args.pin_versions)
        )
        errors = _errors(snapshot)
        out.emit({"manifest": json.loads(raw)}, [raw.rstrip()], errors)
        return INCOMPLETE if errors else OK
    manifest = _find_profile(args.profile)
    if args.profile_command == "show":
        raw = manifest_json(manifest)
        out.emit({"manifest": json.loads(raw)}, [raw.rstrip()])
        return OK
    from application.session import Session

    snapshot = services.refresh(cancel)
    # No state path: comparing never opens or creates the application database.
    facts = Session(services).runtime_facts(manifest, cancel)
    report = compare_profile(manifest, Toolbox(services, snapshot), facts)
    errors = _errors(snapshot)
    out.emit(
        {
            "profile": manifest.name,
            "matches": report.matches,
            "ready": report.ready,
            "total": report.total,
            "items": [
                {
                    "kind": i.kind,
                    "id": i.id,
                    "requested": i.requested,
                    "observed": i.observed or None,
                    "state": i.state.value,
                    "reason": i.reason,
                    "blocked": i.blocked,
                }
                for i in report.items
            ],
        },
        [
            f"{manifest.name}: {report.summary}",
            "",
            *_table(
                ("ITEM", "REQUESTED", "OBSERVED", "STATE"),
                [
                    (
                        i.name,
                        i.requested,
                        i.observed or "none",
                        i.state.value.replace("_", " "),
                    )
                    for i in report.items
                ],
            ),
        ],
        errors,
    )
    if report.matches:
        return OK
    # Unknown evidence alone does not prove a difference.
    known = report.count(
        DriftState.MISSING, DriftState.MISMATCH, DriftState.UNSUPPORTED
    )
    return DIFFERENT if known else INCOMPLETE


def run(
    args: argparse.Namespace,
    create: Callable[[], DesktopServices] | None = None,
) -> int:
    if create is None:
        from app.bootstrap import create_services

        create = create_services
    cancel = Event()

    def interrupt(number: int, frame: FrameType | None) -> None:
        # Let the runner stop its own child processes instead of abandoning them.
        cancel.set()

    try:
        previous = signal.signal(signal.SIGINT, interrupt)
    except ValueError:  # Not the main thread; the caller owns signal handling.
        previous = None
    name = args.command
    if name == "profile":
        name += " " + args.profile_command
    try:
        services = create()
        out = _Output(services, args.json, name)
        if args.command == "inventory":
            status = _inventory(services, out, cancel)
        elif args.command == "inspect":
            status = _inspect(services, out, cancel, args.package)
        elif args.command == "updates":
            status = _updates(services, out, cancel)
        elif args.command == "capabilities":
            status = _capabilities(services, out)
        else:
            status = _profile(services, out, cancel, args)
        return CANCELLED if cancel.is_set() else status
    except OSError as error:
        message = file_error_message(error)
    except AdapterError as error:
        message = error.error.message
    except ValueError as error:
        message = str(error)
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)
    print(plain(message), file=sys.stderr)
    return CANCELLED if cancel.is_set() else FAILED
