"""Plain-text rendering of reviewable domain data; no widget or process logic."""

import difflib

from models.environment import ConfigPlan, RuntimePlan
from models.planning import OperationAction, PlanItem
from models.specs import PrivilegeRequirement
from services.profiles import DriftReport
from services.records import PreparedItem, ReviewedPlan, TransactionInspection


def transaction_inspection(value: TransactionInspection) -> str:
    return "\n".join(
        (
            f"Native {value.request.action.value} inspection: {value.request.package_id}",
            f"Source: {value.spec.source.id} ({value.spec.source.url})",
            f"Backend: {value.spec.backend} / Native ID: {value.spec.native_id}",
            "Installed: "
            + (
                ", ".join(value.installed.versions)
                if value.installed
                else "not installed"
            ),
            "Candidate: " + (value.review.version or "not applicable"),
            "Planned command: " + repr(value.command.display_args),
            "Privileges: " + value.privilege.value,
            *value.review.changes,
            value.qualification_reason
            or "Use the combined queue for a separately reviewed execution plan.",
            "Inspection only: no installer was downloaded or executed. This is not a dependency/conflict-resolved installation plan and grants no consent.",
        )
    )


_VERBS = {
    OperationAction.INSTALL: ("Install", "install", "installs"),
    OperationAction.UPGRADE: ("Upgrade", "upgrade", "upgrades"),
    OperationAction.UNINSTALL: ("Remove", "removal", "removals"),
    OperationAction.VERIFY: ("Verify", "check", "checks"),
}


def _version(item: PlanItem, prepared: PreparedItem) -> str:
    if prepared.review and prepared.review.version:
        return prepared.review.version
    if item.spec.version:
        return item.spec.version.value
    if prepared.installed and prepared.installed.versions:
        return ", ".join(prepared.installed.versions)
    return "unknown"


def package_review(
    plan: ReviewedPlan, requested: frozenset[str] | None = None
) -> tuple[str, bool]:
    """Summary and effects first, then evidence, then every exact command."""
    if plan.plan.issues:
        return "\n".join(
            [
                "This plan is blocked. Nothing can run.",
                "",
                "Why",
                *(f"  {issue.message}" for issue in plan.plan.issues),
                "",
                "Codes: "
                + ", ".join(
                    dict.fromkeys(issue.code.value for issue in plan.plan.issues)
                ),
            ]
        ), False
    items = tuple(zip(plan.plan.items, plan.prepared))
    active = [(i, p) for i, p in items if not i.skip_reason]
    counts = []
    for action, (_, one, many) in _VERBS.items():
        if number := sum(i.action == action for i, _ in active):
            counts.append(f"{number} {one if number == 1 else many}")
    skipped = len(items) - len(active)
    if skipped:
        counts.append(f"{skipped} already satisfied")
    lines = ["Summary: " + (", ".join(counts) or "nothing to do"), "", "Effects"]
    elevation = False
    # Policy that applies to every change is stated once instead of per item.
    shared = (
        [c for c in active[0][0].changes if all(c in i.changes for i, _ in active)]
        if len(active) > 1
        else []
    )
    for item, prepared in items:
        version = _version(item, prepared)
        transitive = requested is not None and item.package_id not in requested
        before = (
            ", ".join(prepared.installed.versions)
            if prepared.installed and item.action == OperationAction.UPGRADE
            else ""
        )
        lines.append(
            f"  {_VERBS[item.action][0]} {item.package_id} "
            + (f"{before} to {version}" if before else version)
            + (" (needed by another item)" if transitive else "")
        )
        if item.skip_reason:
            lines.append(f"    No change: {item.skip_reason}")
        lines += [f"    {change}" for change in item.changes if change not in shared]
        if prepared.command:
            elevation |= prepared.command.privilege != PrivilegeRequirement.NONE
    if shared:
        lines += ["  Every change", *(f"    {change}" for change in shared)]
    verify_only = bool(items) and all(
        item.action == OperationAction.VERIFY for item, _ in items
    )
    lines += ["", "Before you approve"]
    if verify_only:
        lines.append("  This only reads installed state. Nothing is changed.")
    else:
        lines.append(
            "  Stopping or failing can leave partial changes. Nothing is rolled back."
        )
        if any(i.action == OperationAction.UNINSTALL for i, _ in active):
            lines.append("  Removal can affect other software that uses these tools.")
        if elevation:
            lines.append(
                "  An administrator prompt can appear. It needs its own approval below."
            )
        restart = [i.package_id for i, _ in active if i.spec.restart_required]
        if restart:
            lines.append("  A restart may be needed for: " + ", ".join(restart))
        sizes = [i.spec.estimated_size_bytes for i, _ in active]
        known = [size for size in sizes if size is not None]
        if sizes and len(known) == len(sizes):
            lines.append(f"  Estimated download: {sum(known) / 1_000_000:.0f} MB")
        else:
            lines.append("  Download size: not reported by the source")
    lines += ["", "Sources"]
    for item, prepared in items:
        lines += [
            f"  {item.package_id}",
            f"    Source: {item.spec.source.id} ({item.spec.source.url})",
            f"    Backend: {item.spec.backend} / Native ID: {item.spec.native_id}",
            f"    Dependencies: {', '.join(item.dependencies) or 'none declared'}",
        ]
        if prepared.command:
            lines.append(f"    Privileges: {prepared.command.privilege.value}")
        lines += [f"    Note: {note}" for note in item.spec.notes]
    commands = [(i, p.command) for i, p in items if p.command]
    if commands:
        lines += ["", "Exact commands"]
        lines += [
            f"  {index}. {command.preview().display_args!r}"
            for index, (_, command) in enumerate(commands, 1)
        ]
    return "\n".join(lines), elevation


def runtime_review(plan: RuntimePlan) -> str:
    return "\n".join(
        (
            f"{plan.request.manager}: {plan.request.runtime}@{plan.request.version}",
            f"Installed: {', '.join(plan.installed) or 'not detected'}",
            *plan.notes,
            "Command: "
            + (
                repr(plan.command.preview().display_args)
                if plan.command
                else plan.skip_reason or "none"
            ),
        )
    )


def config_review(plan: ConfigPlan) -> str:
    before = (plan.previous_content or "").splitlines()
    after = plan.content.splitlines()
    diff = list(
        difflib.unified_diff(
            before,
            after,
            "current" if plan.previous_content is not None else "no file yet",
            "proposed",
            lineterm="",
        )
    )
    return "\n".join(
        (
            f"File: {plan.path}",
            f"Project: {plan.project}",
            *plan.notes,
            "",
            "Change",
            *(diff or ["  No difference. The file already has this content."]),
            "",
            "Current content",
            plan.previous_content or "(new file)",
            "",
            "Proposed content",
            plan.content,
        )
    )


def import_review(report: DriftReport) -> str:
    """Explain an imported profile against this machine before it is saved."""
    manifest = report.manifest
    lines = [
        manifest.name,
        *([manifest.description] if manifest.description else []),
        "",
        "Compared with this machine: " + report.summary,
        "",
        "Items",
    ]
    for item in report.items:
        lines.append(
            f"  {item.name}: {item.state.value.replace('_', ' ')}"
            f" (wanted {item.requested}, found {item.observed or 'none'})"
        )
        if item.state.value != "installed":
            lines.append(f"    {item.reason}")
    if not report.items:
        lines.append("  This profile is empty.")
    lines += ["", "Saving a profile does not install anything."]
    return "\n".join(lines)
