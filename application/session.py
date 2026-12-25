"""UI-independent persistent application session used by the terminal front end."""

from collections.abc import Callable
from pathlib import Path
from threading import Event

from models.environment import Manifest, RuntimeConsent, RuntimePlan, RuntimeResult
from models.lifecycle import LifecycleRecord
from models.operations import ProgressEvent
from package_managers.base import AdapterError, Availability
from persistence.store import DesktopSettings, StateError, StateStore
from runtimes.service import RuntimeService
from services.desktop import DesktopServices
from services.environments import ProjectConfigService
from services.lifecycle import RecoveryService, UnavailableLifecycleStore
from services.records import AuditRecord, ExecutionReport, PlanConsent, ReviewedPlan
from system.commands import OutputSnapshot
from system.runner import OutputObserver

from .environments import EnvironmentWorkflow


class Session:
    def __init__(self, services: DesktopServices, path: Path | None = None) -> None:
        self.services, self.path = services, path
        self.store: StateStore | None = None
        self.settings = DesktopSettings()
        self.warning = ""
        self.history: list[AuditRecord] = []
        self.lifecycle: tuple[LifecycleRecord, ...] = ()
        self.profiles: tuple[Manifest, ...] = ()
        self.runtimes = RuntimeService(services.host, services.operations.runner)
        self.runtime_availability: tuple[Availability, ...] = ()
        self.config = ProjectConfigService()
        self.files = EnvironmentWorkflow(services.planner, self.config)

    def open(self) -> None:
        self.runtime_availability = tuple(
            manager.availability() for manager in self.runtimes.managers()
        )
        if self.path is not None:
            try:
                self.store = StateStore(self.path)
                self.settings = self.store.load_settings()
                self.history = list(self.store.load_history())
                self.store.interrupt_active()
                try:
                    self.profiles = self.store.load_profiles()
                except StateError as error:
                    # Damaged preferences for one feature must not disable recovery.
                    self.warning = str(error)
            except Exception:
                if self.store:
                    self.store.close()
                self.store = None
                self.warning = "Saved state is unavailable. Browsing remains available; persistent mutations are blocked."
        if self.path is not None:
            lifecycle = self.store or UnavailableLifecycleStore()
            self.services.operations.lifecycle_store = lifecycle
            self.runtimes.lifecycle_store = lifecycle

    @property
    def recovery(self) -> RecoveryService:
        return RecoveryService(
            self.store or self.services.operations.effective_store,
            self.services.host,
            self.services.inspectors,
            self.runtimes,
            verification_readers=self.services.verification_readers,
        )

    def records(self) -> tuple[LifecycleRecord, ...]:
        return self.lifecycle

    def sync_records(self) -> None:
        try:
            self.lifecycle = (
                self.store or self.services.operations.effective_store
            ).load_lifecycle()
        except Exception:
            self.warning = "Recovery state could not be read. Inspect storage before starting native changes."

    def execute(
        self,
        plan: ReviewedPlan,
        *,
        elevation: bool,
        cancel: Event,
        observe: Callable[[ProgressEvent], None] | None = None,
        logs: Callable[[str, OutputSnapshot], None] | None = None,
    ) -> ExecutionReport:
        report = self.services.operations.execute(
            plan,
            consent=PlanConsent(plan, True, elevation),
            cancel=cancel,
            observe=observe,
            logs=logs,
        )
        self._record_history(report.audit)
        return report

    def _record_history(self, records: tuple[AuditRecord, ...]) -> None:
        self.history = [*records, *self.history][:200]
        if self.store:
            try:
                self.store.append_audit(records)
            except Exception:
                self.warning = "The result is available in this session, but audit history could not be saved."

    def runtime_execute(
        self, plan: RuntimePlan, cancel: Event, observe: OutputObserver | None = None
    ) -> RuntimeResult:
        result = self.runtimes.execute(
            plan, RuntimeConsent(plan, True), cancel, observe
        )
        if result.audit:
            audit = result.audit
            self._record_history(
                (
                    AuditRecord(
                        audit.operation_id,
                        audit.runtime,
                        "runtime-install",
                        audit.manager,
                        plan.command.source_id if plan.command else audit.manager,
                        audit.version,
                        audit.state.value,
                        audit.approved_at,
                        audit.finished_at,
                        audit.exit_code,
                    ),
                )
            )
        return result

    def save_settings(self, settings: DesktopSettings) -> None:
        if self.store:
            self.store.save_settings(settings)
        elif self.path is not None:
            raise ValueError("Saved settings are unavailable.")
        self.settings = settings

    def save_profile(self, manifest: Manifest, *, replacing: str | None = None) -> None:
        if self.store:
            self.store.save_profile(manifest, replacing=replacing)
            self.profiles = self.store.load_profiles()
            return
        if self.path is not None:
            raise ValueError(
                "Saved profiles are unavailable. Export to a file instead."
            )
        kept = tuple(p for p in self.profiles if p.name != replacing)
        if any(p.name.casefold() == manifest.name.casefold() for p in kept):
            raise ValueError(
                "A saved profile already uses that name. Choose another name."
            )
        self.profiles = tuple(
            sorted((*kept, manifest), key=lambda p: p.name.casefold())
        )

    def delete_profile(self, name: str) -> None:
        if self.store:
            self.store.delete_profile(name)
            self.profiles = self.store.load_profiles()
            return
        if self.path is not None:
            raise ValueError("Saved profiles are unavailable.")
        self.profiles = tuple(p for p in self.profiles if p.name != name)

    def runtime_facts(
        self, manifest: Manifest, cancel: Event
    ) -> dict[tuple[str, str], tuple[str, ...] | str]:
        """Read only the runtime managers a profile names; failures stay visible."""
        facts: dict[tuple[str, str], tuple[str, ...] | str] = {}
        for request in manifest.runtimes:
            key = (request.manager, request.runtime)
            if cancel.is_set() or key in facts:
                continue
            try:
                facts[key] = self.runtimes.installed(*key, cancel)
            except AdapterError as error:
                facts[key] = error.error.message
        return facts

    def clear_history(self) -> None:
        if self.store:
            self.store.clear_history()
        self.history.clear()

    def close(self) -> None:
        if self.store:
            self.store.close()
