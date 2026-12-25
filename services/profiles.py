"""Compare a portable profile with observed state; comparison changes nothing."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from models.environment import (
    Manifest,
    ManifestPackage,
    RuntimeRequest,
    SourcePreference,
)
from models.package import PackageVersion
from models.planning import OperationAction

from .browse import Toolbox, ToolState
from .desktop import DesktopSnapshot
from .environments import resolve_package
from .records import PackageRequest


class DriftState(str, Enum):
    INSTALLED = "installed"
    MISSING = "missing"
    MISMATCH = "version_mismatch"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"
    NOT_APPLICABLE = "not_applicable"
    SEPARATE = "separate_review"


@dataclass(frozen=True)
class DriftItem:
    kind: str  # package, runtime, configuration or environment
    id: str
    name: str
    requested: str
    observed: str
    state: DriftState
    reason: str
    request: PackageRequest | RuntimeRequest | None = None
    blocked: str | None = None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.id}"

    @property
    def selectable(self) -> bool:
        return (
            self.kind == "package"
            and self.state in {DriftState.MISSING, DriftState.MISMATCH}
            and isinstance(self.request, PackageRequest)
            and self.blocked is None
        )


@dataclass(frozen=True)
class DriftReport:
    manifest: Manifest
    items: tuple[DriftItem, ...]
    scanned: bool

    def count(self, *states: DriftState) -> int:
        return sum(item.state in states for item in self.items)

    @property
    def total(self) -> int:
        """Comparable items; project files and other-platform items are excluded."""
        return len(self.items) - self.count(
            DriftState.NOT_APPLICABLE, DriftState.SEPARATE
        )

    @property
    def ready(self) -> int:
        return self.count(DriftState.INSTALLED)

    @property
    def matches(self) -> bool:
        return self.scanned and self.ready == self.total

    @property
    def summary(self) -> str:
        if not self.scanned:
            return "Not compared yet. Refresh inventory to compare."
        parts = [f"{self.ready} of {self.total} ready"]
        for state, label in (
            (DriftState.MISSING, "missing"),
            (DriftState.MISMATCH, "version mismatch"),
            (DriftState.UNKNOWN, "unknown"),
            (DriftState.UNSUPPORTED, "unsupported"),
            (DriftState.NOT_APPLICABLE, "other platform"),
            (DriftState.SEPARATE, "project files"),
        ):
            if number := self.count(state):
                parts.append(f"{number} {label}")
        return ", ".join(parts)


RuntimeFacts = Mapping[tuple[str, str], tuple[str, ...] | str]


def _package(item: ManifestPackage, tools: Toolbox) -> DriftItem:
    services = tools.services
    definition = services.catalog.get(item.package_id)
    name = definition.name if definition else item.package_id
    wanted = item.version.value if item.version else "any"
    row = tools.row(item.package_id)
    observed = ", ".join(row.versions) if row else ""
    resolution = resolve_package(item, services.catalog, services.host)

    def result(
        state: DriftState,
        reason: str,
        request: PackageRequest | None = None,
        blocked: str | None = None,
    ) -> DriftItem:
        return DriftItem(
            "package",
            item.package_id,
            name,
            wanted,
            observed,
            state,
            reason,
            request,
            blocked,
        )

    if not resolution.applicable:
        return result(DriftState.NOT_APPLICABLE, resolution.reason)
    if tools.snapshot is None:
        return result(DriftState.UNKNOWN, "Inventory has not been read yet.")
    spec = resolution.spec
    if row is not None and row.mapping is None:
        if item.version is not None:
            return result(
                DriftState.UNKNOWN,
                "Found on PATH, but a PATH observation cannot confirm an exact package version.",
            )
        return result(
            DriftState.INSTALLED,
            "Found on PATH. This does not prove which package owns it.",
        )
    if spec is None:
        return result(DriftState.UNSUPPORTED, resolution.reason)
    if row is not None and row.mapping is not None:
        if (row.mapping.backend, row.mapping.source.id) != (
            spec.backend,
            spec.source.id,
        ):
            return result(
                DriftState.UNKNOWN,
                f"Installed through {row.backend}, not the preferred {spec.backend}/{spec.source.id} source.",
            )
        if item.version is None or item.version.value in row.versions:
            return result(DriftState.INSTALLED, "Matched in native inventory.")
        request = PackageRequest(
            item.package_id,
            OperationAction.UPGRADE,
            spec.backend,
            spec.source.id,
            item.version,
        )
        blocked = tools.reason(spec, OperationAction.UPGRADE)
        if blocked is None and not services.version_selection(
            spec, OperationAction.UPGRADE
        ):
            blocked = f"{spec.backend} cannot select an exact version."
        return result(
            DriftState.MISMATCH,
            "The installed native version differs from the requested version.",
            request,
            blocked,
        )
    unread = tools.unread(spec.backend)
    if unread is not None:
        return result(DriftState.UNKNOWN, unread)
    failed = next(
        (
            d
            for d in tools.snapshot.inventory.detections
            if d.package_id == item.package_id and d.present and d.error
        ),
        None,
    )
    if failed is not None:
        return result(
            DriftState.UNKNOWN,
            "An executable exists on PATH, but its version could not be read.",
        )
    blocked = tools.reason(spec, OperationAction.INSTALL)
    if (
        blocked is None
        and item.version is not None
        and not services.version_selection(spec, OperationAction.INSTALL)
    ):
        blocked = f"{spec.backend} cannot select an exact version."
    return result(
        DriftState.MISSING,
        "Not found in native inventory or on PATH.",
        PackageRequest(
            item.package_id,
            OperationAction.INSTALL,
            spec.backend,
            spec.source.id,
            item.version,
        ),
        blocked,
    )


def compare_profile(
    manifest: Manifest, tools: Toolbox, runtimes: RuntimeFacts | None = None
) -> DriftReport:
    facts = runtimes or {}
    items = [_package(item, tools) for item in manifest.packages]
    for request in manifest.runtimes:
        found = facts.get((request.manager, request.runtime))
        if isinstance(found, tuple):
            present = request.version in found
            state = (
                DriftState.INSTALLED
                if present
                else DriftState.MISMATCH
                if found
                else DriftState.MISSING
            )
            reason = (
                "Reported by the runtime manager."
                if present
                else "Review this exact version separately on Runtimes."
            )
            observed = ", ".join(found)
        else:
            state, observed = DriftState.UNKNOWN, ""
            reason = found or "Runtime inventory has not been read yet."
        items.append(
            DriftItem(
                "runtime",
                f"{request.manager}/{request.runtime}",
                f"{request.runtime} ({request.manager})",
                request.version,
                observed,
                state,
                reason,
                request,
            )
        )
    for choice in manifest.configurations:
        items.append(
            DriftItem(
                "configuration",
                choice.kind,
                f"{choice.kind} project file",
                choice.version,
                "",
                DriftState.SEPARATE,
                "Choose a project folder on Runtimes to review this file.",
            )
        )
    for setting in manifest.environment:
        items.append(
            DriftItem(
                "environment",
                setting.name,
                setting.name,
                setting.relative_path,
                "",
                DriftState.SEPARATE,
                "Choose a project folder on Runtimes to review this setting.",
            )
        )
    return DriftReport(manifest, tuple(items), tools.snapshot is not None)


def inventory_manifest(
    snapshot: DesktopSnapshot,
    name: str,
    *,
    selected: frozenset[str] | None = None,
    pin_versions: bool = False,
) -> Manifest:
    """Describe recognized tools only; no paths, unknown apps or raw output."""
    packages: dict[str, ManifestPackage] = {}
    for row in snapshot.installed:
        if row.package_id is None or (
            selected is not None and row.package_id not in selected
        ):
            continue
        if row.package_id in packages and row.mapping is None:
            continue
        # PATH output is not a package version and must never become a pin.
        native = row.mapping is not None
        packages[row.package_id] = ManifestPackage(
            row.package_id,
            PackageVersion(row.versions[0])
            if pin_versions and native and len(row.versions) == 1
            else None,
            (SourcePreference(row.mapping.backend, row.mapping.source.id),)
            if row.mapping is not None and pin_versions
            else (),
        )
    return Manifest(
        name,
        tuple(packages[key] for key in sorted(packages)),
        description="Recognized tools exported from local inventory.",
    )


__all__ = [
    "DriftItem",
    "DriftReport",
    "DriftState",
    "ToolState",
    "compare_profile",
    "inventory_manifest",
]
