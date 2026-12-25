"""One capability-aware view of catalog tools shared by the terminal and CLI."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from models.catalog import Package
from models.errors import ErrorCode
from models.planning import OperationAction
from models.specs import InstallSpec

from .desktop import DesktopServices, DesktopSnapshot, InstalledRow


class ToolState(str, Enum):
    INSTALLED = "installed"  # Matched by native package identity.
    OBSERVED = "observed"  # An executable answered on PATH; ownership is unproven.
    AVAILABLE = "available"
    BLOCKED = "blocked"
    UNSUPPORTED = "unsupported"

    @property
    def present(self) -> bool:
        return self in {ToolState.INSTALLED, ToolState.OBSERVED}


@dataclass(frozen=True)
class ToolView:
    package: Package
    spec: InstallSpec | None
    state: ToolState
    versions: tuple[str, ...]
    reason: str
    scanned: bool

    @property
    def version(self) -> str:
        return ", ".join(self.versions)


class Toolbox:
    """Policy results for one inventory snapshot; planning always checks again."""

    def __init__(
        self, services: DesktopServices, snapshot: DesktopSnapshot | None
    ) -> None:
        self.services, self.snapshot = services, snapshot
        self._reasons: dict[tuple[int, OperationAction], str | None] = {}
        self._rows: dict[str, InstalledRow] = {}
        for row in snapshot.installed if snapshot else ():
            if row.package_id is not None:
                current = self._rows.get(row.package_id)
                if current is None or current.mapping is None:
                    self._rows[row.package_id] = row

    def reason(self, spec: InstallSpec, action: OperationAction) -> str | None:
        """Why an action is unavailable here, or None when it can be reviewed."""
        if not spec.support.supports(self.services.host):
            return "This mapping is for a different system."
        key = (id(spec), action)
        if key not in self._reasons:
            self._reasons[key] = self.services.action_reason(spec, action)
        return self._reasons[key]

    def row(self, package_id: str) -> InstalledRow | None:
        return self._rows.get(package_id)

    def view(self, package: Package) -> ToolView:
        compatible = tuple(
            s for s in package.install_specs if s.support.supports(self.services.host)
        )
        row = self.row(package.id)
        scanned = self.snapshot is not None
        spec = row.mapping if row and row.mapping else next(iter(compatible), None)
        if row is not None:
            native = row.mapping is not None
            return ToolView(
                package,
                spec,
                ToolState.INSTALLED if native else ToolState.OBSERVED,
                row.versions,
                "Matched in native inventory."
                if native
                else "Answered on PATH. This does not prove which package owns it.",
                scanned,
            )
        if spec is None:
            return ToolView(
                package,
                None,
                ToolState.UNSUPPORTED,
                (),
                self.services.host.unsupported_reason
                or "No reviewed mapping for this system.",
                scanned,
            )
        # A blocked source must not hide another compatible source that works.
        reasons = [(s, self.reason(s, OperationAction.INSTALL)) for s in compatible]
        ready = next((s for s, reason in reasons if reason is None), None)
        return ToolView(
            package,
            ready or spec,
            ToolState.AVAILABLE if ready else ToolState.BLOCKED,
            (),
            "Ready for review." if ready else reasons[0][1] or "Unavailable.",
            scanned,
        )

    def views(self) -> tuple[ToolView, ...]:
        return tuple(self.view(package) for package in self.services.catalog.packages)

    def unread(self, backend: str) -> str | None:
        """Explain why absence cannot be concluded from a backend's inventory."""
        if self.snapshot is None:
            return "Inventory has not been read yet."
        for name, error in self.snapshot.inventory.errors:
            if name == backend:
                return (
                    f"{backend} is not installed."
                    if error.code == ErrorCode.MISSING_BACKEND
                    else f"{backend} inventory failed: {error.message}"
                )
        if any(s.backend == backend for s in self.snapshot.inventory.snapshots):
            return None
        return f"{backend} inventory was not read."


_ORDER = {
    ToolState.INSTALLED: 0,
    ToolState.OBSERVED: 1,
    ToolState.AVAILABLE: 2,
    ToolState.BLOCKED: 3,
    ToolState.UNSUPPORTED: 4,
}


def filter_views(
    views: Iterable[ToolView],
    *,
    state: str = "all",
    backend: str = "all",
    sort: str = "relevance",
) -> tuple[ToolView, ...]:
    """Filter without changing relevance order unless another sort is requested."""
    rows = [
        view
        for view in views
        if (
            state == "all"
            or view.state.value == state
            or (state == "installed" and view.state.present)
        )
        and (
            backend == "all"
            or any(s.backend == backend for s in view.package.install_specs)
        )
    ]
    if sort == "name":
        rows.sort(key=lambda v: v.package.name.casefold())
    elif sort == "status":
        rows.sort(key=lambda v: (_ORDER[v.state], v.package.name.casefold()))
    return tuple(rows)
