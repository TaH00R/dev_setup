"""Terminal and command-line application services; no interface imports."""

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from threading import Event

from models.errors import ErrorCode
from models.inventory import InstalledPackage, InventoryReport
from models.package import PackageVersion
from models.planning import OperationAction, utc_now
from models.platform import Platform
from models.specs import InstallSpec
from package_managers.base import (
    AdapterError,
    Availability,
    BackendAction,
    PackageManager,
)
from system.runner import CommandRunner

from .catalog.service import CatalogService
from .coordination import access
from .discovery import DiscoveryService
from .events import EventBus
from .inventory import Inspector, InventoryReader, InventoryService, InventorySource
from .operations import OperationService
from .planning import Planner
from .records import PackageRequest, TransactionInspection
from .support import WorkflowSupport, pending_native_qualification, workflow_support


@dataclass(frozen=True)
class InstalledRow:
    native_id: str
    versions: tuple[str, ...]
    backend: str
    source_id: str | None
    package_id: str | None
    mapping: InstallSpec | None


@dataclass(frozen=True)
class DesktopSnapshot:
    backends: tuple[Availability, ...]
    inventory: InventoryReport
    installed: tuple[InstalledRow, ...]
    versions: tuple[tuple[str, str], ...] = ()
    collected_at: datetime = field(default_factory=utc_now)


@dataclass(frozen=True)
class UpdateCandidate:
    package_id: str
    spec: InstallSpec
    installed: tuple[str, ...]
    candidate: str


@dataclass(frozen=True)
class UpdateReport:
    candidates: tuple[UpdateCandidate, ...]
    errors: tuple[str, ...]
    cancelled: bool = False


def observed_version(output: str) -> tuple[str, ...]:
    """Extract only a version token; raw output can include local paths."""
    match = re.search(
        r"(?<![0-9.])[0-9]+(?:\.[0-9]+)+(?:[A-Za-z0-9._+-]*[A-Za-z0-9])?", output[:2000]
    )
    return (match[0][:64],) if match else ()


class DesktopServices:
    def __init__(
        self,
        catalog: CatalogService,
        host: Platform,
        adapters: tuple[PackageManager, ...],
        inspectors: tuple[Inspector, ...],
        runner: CommandRunner,
        discovery: DiscoveryService | None = None,
        *,
        require_native_qualification: bool = True,
        inventory_sources: tuple[InventorySource, ...] = (),
        verification_readers: tuple[InventoryReader, ...] = (),
    ) -> None:
        self.catalog = catalog
        self.host = host
        self.adapters = adapters
        self.inspectors = inspectors
        self.verification_readers = verification_readers
        self.require_native_qualification = require_native_qualification
        policy = pending_native_qualification if require_native_qualification else None
        self.inventory = InventoryService(
            inspectors, runner, host=host, sources=inventory_sources
        )
        self.planner = Planner(
            catalog,
            host,
            inspectors,
            mutation_policy=policy,
            verification_readers=verification_readers,
        )
        self.events = EventBus()
        self.operations = OperationService(
            inspectors,
            runner,
            events=self.events,
            mutation_policy=policy,
            verification_readers=verification_readers,
        )
        self.discovery = discovery or DiscoveryService(catalog, host)

    def workflow_support(
        self, spec: InstallSpec, action: OperationAction
    ) -> WorkflowSupport:
        adapter = next((a for a in self.adapters if a.id == spec.backend), None)
        return workflow_support(
            spec.backend,
            action,
            spec=spec,
            inspector=any(i.adapter.id == spec.backend for i in self.inspectors)
            or (
                action == OperationAction.VERIFY
                and any(i.adapter.id == spec.backend for i in self.verification_readers)
            ),
            command=adapter is not None
            and BackendAction(action.value) in adapter.capabilities.actions
            if action != OperationAction.VERIFY
            else False,
        )

    def inspect_transaction(
        self, request: PackageRequest, cancel: Event
    ) -> TransactionInspection:
        if request.action == OperationAction.VERIFY:
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Use Verify for read-only installed-package verification.",
            )
        if cancel.is_set():
            raise AdapterError(
                ErrorCode.CANCELLED, "Transaction inspection was cancelled."
            )
        package = self.catalog.get(request.package_id)
        matches = (
            tuple(
                spec
                for spec in package.install_specs
                if spec.support.supports(self.host)
                and (request.backend is None or spec.backend == request.backend)
                and (request.source_id is None or spec.source.id == request.source_id)
            )
            if package
            else ()
        )
        if len(matches) != 1:
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Select one exact compatible curated backend/source mapping.",
            )
        spec = matches[0]
        if request.version:
            if spec.version and spec.version != request.version:
                raise AdapterError(
                    ErrorCode.VERSION_MISMATCH,
                    "Requested version conflicts with the catalog mapping.",
                )
            spec = replace(spec, version=request.version)
        inspector = next(
            (i for i in self.inspectors if i.adapter.id == spec.backend), None
        )
        if inspector is None:
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Native transaction inspection is not implemented for this backend.",
            )
        with access(self.inventory.coordinator, cancel):
            inventory = inspector.inventory(cancel)
            if inventory.backend != spec.backend:
                raise AdapterError(
                    ErrorCode.VERIFICATION_FAILED,
                    "Inventory backend does not match the selected mapping.",
                )
            installed = inventory.get(spec.native_id)
            if (
                request.action in {OperationAction.UPGRADE, OperationAction.UNINSTALL}
                and installed is None
            ):
                raise AdapterError(
                    ErrorCode.VERIFICATION_FAILED,
                    "The selected native package is not installed.",
                )
            if installed and installed.source_id not in (None, spec.source.id):
                raise AdapterError(
                    ErrorCode.VERIFICATION_FAILED,
                    "Installed source differs from the selected mapping.",
                )
            review = inspector.review(spec, request.action, cancel)
            if cancel.is_set():
                raise AdapterError(
                    ErrorCode.CANCELLED, "Transaction inspection was cancelled."
                )
            if review.skip_reason:
                raise AdapterError(ErrorCode.UNSUPPORTED_OPERATION, review.skip_reason)
            if not review.changes:
                raise AdapterError(
                    ErrorCode.VERIFICATION_FAILED,
                    "Native inspection did not describe transaction effects.",
                )
            if request.action != OperationAction.UNINSTALL:
                if review.version is None or (
                    spec.version and review.version != spec.version.value
                ):
                    raise AdapterError(
                        ErrorCode.VERSION_MISMATCH,
                        "Native candidate does not match the requested version.",
                    )
                if (
                    BackendAction(request.action.value)
                    in inspector.adapter.capabilities.version_selection
                ):
                    spec = replace(spec, version=PackageVersion(review.version))
            command = inspector.adapter.build(
                BackendAction(request.action.value), spec=spec
            )
            return TransactionInspection(
                request,
                spec,
                installed,
                review,
                command.preview(),
                command.privilege,
                pending_native_qualification(spec, request.action),
            )

    def action_reason(self, spec: InstallSpec, action: OperationAction) -> str | None:
        candidates: tuple[InventoryReader, ...] = self.inspectors
        if action == OperationAction.VERIFY:
            candidates += self.verification_readers
        inspector = next((i for i in candidates if i.adapter.id == spec.backend), None)
        if inspector is None:
            return f"Managing packages through {spec.backend} is not available in this version."
        availability = inspector.adapter.availability()
        if not availability.available:
            return availability.reason or "The selected package manager is unavailable."
        if (
            action != OperationAction.VERIFY
            and BackendAction(action.value)
            not in inspector.adapter.capabilities.actions
        ):
            return "The selected package manager does not support this action."
        if self.require_native_qualification:
            return pending_native_qualification(spec, action)
        return None

    def version_selection(self, spec: InstallSpec, action: OperationAction) -> bool:
        if action == OperationAction.VERIFY:
            return True
        if self.require_native_qualification and pending_native_qualification(
            spec, action
        ):
            return False
        adapter = next(
            (i.adapter for i in self.inspectors if i.adapter.id == spec.backend), None
        )
        return (
            adapter is not None
            and BackendAction(action.value) in adapter.capabilities.version_selection
        )

    def refresh(self, cancel: Event) -> DesktopSnapshot:
        backends = tuple(adapter.availability() for adapter in self.adapters)
        report = self.inventory.collect(self.catalog.packages, cancel=cancel)
        rows = []
        for snapshot in report.snapshots:
            matches: dict[InstalledPackage, list[tuple[str, InstallSpec]]] = {}
            for package in self.catalog.packages:
                for spec in package.install_specs:
                    if spec.backend != snapshot.backend or not spec.support.supports(
                        self.host
                    ):
                        continue
                    installed = snapshot.get(spec.native_id)
                    if installed and installed.source_id in (None, spec.source.id):
                        matches.setdefault(installed, []).append((package.id, spec))
            for installed, mappings in matches.items():
                if len(mappings) != 1:
                    continue
                package_id, mapping = mappings[0]
                rows.append(
                    InstalledRow(
                        installed.native_id,
                        installed.versions,
                        snapshot.backend,
                        installed.source_id,
                        package_id,
                        mapping,
                    )
                )
        mapped = {row.package_id for row in rows if row.package_id}
        for detection in report.detections:
            if (
                detection.present
                and detection.error is None
                and detection.package_id not in mapped
            ):
                rows.append(
                    InstalledRow(
                        detection.package_id,
                        observed_version(detection.output),
                        "executable",
                        None,
                        detection.package_id,
                        None,
                    )
                )
                mapped.add(detection.package_id)
        return DesktopSnapshot(
            backends, report, tuple(rows), self._manager_versions(backends, cancel)
        )

    def _manager_versions(
        self, backends: tuple[Availability, ...], cancel: Event
    ) -> tuple[tuple[str, str], ...]:
        """Optional facts from each manager's read-only version command."""
        available = {item.backend for item in backends if item.available}
        versions = []
        for adapter in self.adapters:
            if cancel.is_set() or adapter.id not in available:
                continue
            try:
                result = self.operations.runner.run(adapter.version(), cancel=cancel)
            except AdapterError:
                continue
            match = re.search(r"[0-9]+(?:\.[0-9]+)+", result.stdout[:2000])
            if result.succeeded and match:
                versions.append((adapter.id, match[0]))
        return tuple(versions)

    def updates(self, snapshot: DesktopSnapshot, cancel: Event) -> UpdateReport:
        candidates: list[UpdateCandidate] = []
        errors: list[str] = [
            f"{backend}: {error.message}"
            for backend, error in snapshot.inventory.errors
        ]
        if not snapshot.inventory.snapshots:
            errors.append(
                "Native inventory is unavailable; installed tools could not be checked for updates."
            )
        for row in snapshot.installed:
            if cancel.is_set():
                return UpdateReport(tuple(candidates), tuple(errors), True)
            if row.package_id is None or row.mapping is None:
                continue
            reason = self.action_reason(row.mapping, OperationAction.UPGRADE)
            if reason:
                errors.append(f"{row.package_id}: {reason}")
                continue
            reviewed = self.planner.preview(
                (
                    PackageRequest(
                        row.package_id,
                        OperationAction.UPGRADE,
                        row.backend,
                        row.mapping.source.id,
                    ),
                ),
                cancel=cancel,
            )
            if reviewed.plan.issues:
                errors.extend(
                    f"{row.package_id}: {issue.message}"
                    for issue in reviewed.plan.issues
                )
                continue
            for item, prepared in zip(reviewed.plan.items, reviewed.prepared):
                if (
                    item.package_id == row.package_id
                    and not item.skip_reason
                    and prepared.review
                    and prepared.review.version
                ):
                    candidates.append(
                        UpdateCandidate(
                            row.package_id,
                            row.mapping,
                            row.versions,
                            prepared.review.version,
                        )
                    )
        return UpdateReport(tuple(candidates), tuple(errors), cancel.is_set())
