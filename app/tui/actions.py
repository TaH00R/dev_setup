"""Route terminal user intent to reviewed background application workflows."""

from __future__ import annotations

import difflib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from textual.widgets import Button, Checkbox, Input, Select, Static, TextArea

from app import __version__
from models.environment import (
    ConfigPlan,
    EnvironmentChoice,
    Manifest,
    ManifestPackage,
    ProjectConfigChoice,
    RuntimeRequest,
    SourcePreference,
)
from models.package import PackageVersion
from models.planning import OperationAction
from package_managers.base import AdapterError
from persistence.store import DesktopSettings
from services.browse import ToolState
from services.desktop import DesktopSnapshot, UpdateReport
from services.diagnostics import (
    collect_diagnostics,
    diagnostic_json,
    export_diagnostics,
)
from services.manifests import manifest_json
from services.profiles import compare_profile, inventory_manifest
from services.records import PackageRequest
from services.updates import UpdateService

from .forms import Field, Values
from .pages.dashboard import Dashboard
from .pages.explore import Explore
from .pages.history import History
from .pages.installed import Installed
from .pages.profiles import Profiles
from .presentation import import_review, transaction_inspection
from .review import plain

if TYPE_CHECKING:
    from .app import DevSetupApp


class Actions:
    # Navigation and queue editing stay useful while native work is running.
    WHILE_BUSY = frozenset(
        {
            "back",
            "browse-tools",
            "cancel",
            "history-recovery",
            "inspect-installed",
            "open-profiles",
            "open-recovery",
            "reset-filters",
            "toggle-filters",
        }
    )

    def __init__(self, app: DevSetupApp) -> None:
        self.app = app
        self.routes: dict[str, Callable[[], object]] = {
            "refresh": app.action_refresh,
            "refresh-installed": app.action_refresh,
            "browse-tools": app.action_search,
            "open-profiles": lambda: app.navigate("Presets"),
            "open-recovery": lambda: app.navigate("Queue"),
            "history-recovery": lambda: app.navigate("Queue"),
            "back": lambda: app.page.close_detail(),
            "cancel": app.action_cancel,
            "toggle-filters": self._toggle_filters,
            "reset-filters": self._reset_filters,
            "install-now": lambda: app.preview(
                (self._request(OperationAction.INSTALL),), direct_install=True
            ),
            "verify": lambda: app.preview((self._request(OperationAction.VERIFY),)),
            "add-install": lambda: self._queue_selected(OperationAction.INSTALL),
            "add-upgrade": lambda: self._queue_selected(OperationAction.UPGRADE),
            "add-uninstall": lambda: self._queue_selected(OperationAction.UNINSTALL),
            "inspect-transaction": self._inspect_transaction,
            "verify-installed": lambda: app.preview(
                (self._installed_request(OperationAction.VERIFY),)
            ),
            "queue-installed-upgrade": lambda: self._enqueue(
                self._installed_request(OperationAction.UPGRADE)
            ),
            "queue-installed-uninstall": lambda: self._enqueue(
                self._installed_request(OperationAction.UNINSTALL)
            ),
            "inspect-installed": self._inspect_installed,
            "tool-updates": self._check_updates,
            "review-updates": self._review_updates,
            "queue-review": lambda: app.preview(
                tuple(app.cart.values()), from_queue=True
            ),
            "queue-remove": self._remove_queued,
            "queue-clear": self._clear_queue,
            "recovery-inspect": self._inspect_recovery,
            "recovery-ack": self._acknowledge,
            "profile-new": lambda: self._profile_form(
                "New profile", Manifest("New", ())
            ),
            "profile-edit": self._edit_profile,
            "profile-clone": self._clone_profile,
            "profile-item": self._edit_item,
            "profile-save": self._save_draft,
            "profile-delete": self._delete_profile,
            "profile-compare": self._compare,
            "profile-queue": self._queue_profile,
            "profile-snapshot": self._snapshot_profile,
            "manifest-import": self._import,
            "manifest-export": self._export,
            "runtime-add": self._add_runtime,
            "runtime-preview": self._preview_runtime,
            "runtime-list": self._list_runtimes,
            "config-preview": self._preview_config,
            "env-preview": self._preview_environment,
            "config-add": self._add_config,
            "env-add": self._add_environment,
            "history-retry": self._retry,
            "history-clear": self._clear_history,
            "settings-save": self._save_settings,
            "diagnostics-preview": self._preview_diagnostics,
            "diagnostics-export": self._export_diagnostics,
            "app-updates": self._check_channel,
        }

    def handle(self, action: str) -> None:
        self.routes[action]()

    # Rows

    def row_changed(self, table: str) -> None:
        if table == "installed-table":
            self.app.query_one(Installed).details()
        elif table == "history-table":
            self.app.query_one(History).details()
        elif table == "managers":
            self.app.query_one(Dashboard).manager_help()
        elif table == "profile-items":
            self.app.query_one(Profiles).reason()

    def open_row(self, table: str, key: str) -> None:
        app = self.app
        if table == "starters":
            package = app.services.catalog.get(key)
            if package and app.tools.view(package).state == ToolState.AVAILABLE:
                if app.busy or app.reviewing:
                    raise ValueError("Finish or cancel the current task first.")
                app.preview((PackageRequest(key),), direct_install=True)
            else:
                app.show_tool(key)
        elif table == "suggested":
            app.select_profile(key)
            app.sync("Dashboard", "Presets")
            app.navigate("Presets")
        elif table in {"updates-table", "profile-items"}:
            self.mark_row()
        elif table == "runtime-versions":
            app.query_one("#runtime-version", Input).value = key
            app.query_one("#runtime-version", Input).focus()
        elif table in {"catalog", "installed-table", "history-table", "profiles"}:
            app.page.open_detail()

    def mark_row(self) -> None:
        app = self.app
        page = app.current_page
        if page == "Explore" and app.focused is app.query_one("#catalog"):
            if app.selection is None:
                raise ValueError("Live results are browse only.")
            if app.selection in app.cart:
                app.cart.pop(app.selection)
                app.status(f"Removed {app.tool_name(app.selection)} from the queue")
                app.sync("Dashboard", "Explore", "Queue")
                return
            button = app.query_one("#add-install", Button)
            if button.disabled or not app.query_one("#install-actions").display:
                raise ValueError(
                    str(app.query_one(Explore).blocked or "This tool cannot be queued.")
                )
            self._queue_selected(OperationAction.INSTALL)
        elif page == "Updates":
            key = app._selected("updates-table")
            if key is not None and app.offers:
                app.update_marks ^= {app.offers.candidates[int(key)].package_id}
                app.sync("Updates")
        elif page == "Presets":
            item = app.query_one(Profiles).item()
            if item is not None and app.focused is app.query_one("#profile-items"):
                if not item.selectable:
                    raise ValueError(f"{item.name}: {item.blocked or item.reason}")
                app.profile_marks ^= {item.key}
                app.sync("Presets")

    # Explore and Installed

    def _request(self, action: OperationAction) -> PackageRequest:
        app = self.app
        if not app.selection or app._selected("catalog") != "p-" + app.selection:
            raise ValueError("Select a curated package first.")
        package = app.services.catalog.get(app.selection)
        source = app.query_one("#source", Select).value
        if package is None or not isinstance(source, str) or not source.isdigit():
            raise ValueError("Select a reviewed package source.")
        spec = package.install_specs[int(source)]
        version = app.query_one("#package-version", Input).value.strip()
        return PackageRequest(
            package.id,
            action,
            spec.backend,
            spec.source.id,
            PackageVersion(version) if version else None,
        )

    def _queue_selected(self, action: OperationAction) -> None:
        self._enqueue(self._request(action))

    def _enqueue(self, *requests: PackageRequest) -> None:
        app = self.app
        for request in requests:
            app.cart[request.package_id] = request
        names = ", ".join(app.tool_name(r.package_id) for r in requests)
        app.status(f"Queued {requests[0].action.value}: {names}. Nothing has run.")
        app.sync("Dashboard", "Explore", "Queue")

    def _toggle_filters(self) -> None:
        panel = self.app.query_one("#explore-filters")
        panel.toggle_class("-open")
        if panel.has_class("-open"):
            self.app.call_after_refresh(self.app.query_one("#category").focus)

    def _reset_filters(self) -> None:
        self.app._reset_filters()
        self.app._search()

    def _inspect_transaction(self) -> None:
        app = self.app
        selected = app.query_one("#inspect-action", Select).value
        request = self._request(OperationAction(str(selected)))
        app.run_job(
            "Inspect native transaction",
            lambda cancel: app.services.inspect_transaction(request, cancel),
            lambda value: app._show_review(
                "Native transaction inspection",
                transaction_inspection(value),
                lambda decision: None,
                ready=False,
                display_only=True,
            ),
        )

    def _installed_request(self, action: OperationAction) -> PackageRequest:
        app = self.app
        key = app._selected("installed-table")
        row = app.snapshot.installed[int(key)] if app.snapshot and key else None
        if row is None or row.mapping is None or row.package_id is None:
            raise ValueError("Select a tool with a native package identity first.")
        return PackageRequest(
            row.package_id, action, row.mapping.backend, row.mapping.source.id
        )

    def _inspect_installed(self) -> None:
        app = self.app
        key = app._selected("installed-table")
        row = app.snapshot.installed[int(key)] if app.snapshot and key else None
        if row is None or row.package_id is None:
            raise ValueError("This package has no unique reviewed catalog mapping.")
        app.show_tool(row.package_id)

    # Updates and Queue

    def _check_updates(self) -> None:
        app = self.app

        def check(cancel: Event) -> tuple[DesktopSnapshot, UpdateReport]:
            snapshot = app.services.refresh(cancel)
            return snapshot, app.services.updates(snapshot, cancel)

        def show(result: tuple[DesktopSnapshot, UpdateReport]) -> None:
            app._refreshed(result[0])
            app._updates(result[1])

        app.offers = None
        app.update_marks.clear()
        app.sync("Updates")
        if app.run_job("Check for upgrades", check, show):
            app.query_one("#update-errors", Static).update(
                "Checking for upgrades" + app.glyphs.ellipsis
            )

    def _review_updates(self) -> None:
        app = self.app
        app.preview(
            tuple(
                PackageRequest(
                    r.package_id,
                    OperationAction.UPGRADE,
                    r.spec.backend,
                    r.spec.source.id,
                    PackageVersion(r.candidate)
                    if app.services.version_selection(r.spec, OperationAction.UPGRADE)
                    else None,
                )
                for r in app.offers.candidates
                if not app.update_marks or r.package_id in app.update_marks
            )
            if app.offers
            else ()
        )

    def _remove_queued(self) -> None:
        selected = self.app._selected("cart")
        if selected:
            self.app.cart.pop(selected, None)
            self.app.sync("Dashboard", "Explore", "Queue")
            self.app._keep_focus()

    def _clear_queue(self) -> None:
        self.app.cart.clear()
        self.app.status("Queue cleared. No packages were changed.")
        self.app.sync("Dashboard", "Explore", "Queue")
        self.app._keep_focus()

    def _inspect_recovery(self) -> None:
        app = self.app
        record = app.recovery_rows.get(app._selected("recovery-table") or "")
        if record is None:
            raise ValueError("Select an interrupted operation first.")
        app.run_job(
            "Inspect interrupted work",
            lambda cancel: app.session.recovery.inspect(record, cancel),
            lambda result: app.status(
                f"Inspection: {result.verification.replace('_', ' ')}. Original outcome: {result.state.value}."
            ),
        )

    def _acknowledge(self) -> None:
        app = self.app
        record = app.recovery_rows.get(app._selected("recovery-table") or "")
        if record is None:
            raise ValueError("Select an interrupted operation first.")
        inspected = record.inspected_at is not None and record.verification not in {
            "unknown",
            "unavailable",
        }
        app._show_review(
            "Acknowledge inspected outcome",
            f"{record.package_id}\n"
            f"Original outcome: {record.state.value}\n"
            f"Inspection: {record.verification.replace('_', ' ') if record.inspected_at else 'not inspected yet'}\n\n"
            "This does not retry or roll back the operation."
            + ("" if inspected else "\nInspect the current state first."),
            lambda decision: app.run_job(
                "Acknowledge outcome",
                lambda cancel: app.session.recovery.reconcile(record, confirmed=True),
            ),
            ready=inspected,
            approve_label="Acknowledge",
        )

    # Profiles

    def _saved_name(self) -> str | None:
        kind, _, name = self.app.profile_key.partition(":")
        return name if kind == "saved" else None

    def _store(self, manifest: Manifest, replacing: str | None = None) -> None:
        app = self.app

        def saved(value: object) -> None:
            if app.profile_key == "draft:":
                app.draft = None
            app.select_profile("saved:" + manifest.name)
            app.status(f"Saved {manifest.name}. No packages were changed.")

        app.run_job(
            "Save profile",
            lambda cancel: app.session.save_profile(manifest, replacing=replacing),
            saved,
        )

    def _change_profile(self, manifest: Manifest) -> None:
        """Saved profiles change in place; starters become an unsaved copy."""
        name = self._saved_name()
        if name is not None:
            self._store(manifest, replacing=name)
            return
        self.app.draft = manifest
        self.app.select_profile("draft:")
        self.app.sync("Dashboard", "Presets")
        self.app.status("Changed an unsaved copy. Choose Save to keep it.")

    def _profile_form(
        self, title: str, base: Manifest, replacing: str | None = None
    ) -> None:
        app = self.app
        current = {p.package_id: p for p in base.packages}
        items = [(p.id, p.name) for p in app.services.catalog.packages]
        known = {key for key, _ in items}
        items += [(key, key + " (unknown)") for key in current if key not in known]
        items.sort(key=lambda item: (item[0] not in current, item[1].casefold()))

        def build(values: Values) -> Manifest:
            chosen = values["packages"]
            assert isinstance(chosen, tuple)
            return replace(
                base,
                name=str(values["name"]),
                description=str(values["description"]),
                packages=tuple(
                    [current[k] for k in current if k in chosen]
                    + [ManifestPackage(k) for k in chosen if k not in current]
                ),
            )

        app.show_form(
            title,
            (
                Field("name", "Name", base.name if current or replacing else ""),
                Field("description", "Description", base.description, "Optional"),
                Field("packages", "Tools", items=items, chosen=frozenset(current)),
            ),
            "Save profile",
            lambda values: self._store(build(values), replacing),
            build,
        )

    def _edit_profile(self) -> None:
        name = self._saved_name()
        if name is None and self.app.profile_key != "draft:":
            self._clone_profile()
            return
        self._profile_form("Edit profile", self.app.manifest, name)

    def _clone_profile(self) -> None:
        base = self.app.manifest
        taken = {p.name.casefold() for p in self.app.profiles().values()}
        name = base.name[:90] + " copy"
        number = 2
        while name.casefold() in taken:
            name = f"{base.name[:90]} copy {number}"
            number += 1
        self._profile_form("Copy profile", replace(base, name=name))

    def _edit_item(self) -> None:
        app = self.app
        selected = app.query_one(Profiles).item()
        if selected is None or selected.kind != "package":
            raise ValueError("Select a tool in this profile first.")
        manifest = app.manifest
        item = next(p for p in manifest.packages if p.package_id == selected.id)
        package = app.services.catalog.get(item.package_id)
        sources = sorted(
            {(s.backend, s.source.id) for s in package.install_specs} if package else ()
        )
        options = [("Automatic", "automatic")] + [
            (f"{backend} / {source}", f"{backend}|{source}")
            for backend, source in sources
        ]
        current = (
            f"{item.sources[0].backend}|{item.sources[0].source_id}"
            if item.sources
            else "automatic"
        )
        if current not in {value for _, value in options}:
            options.append((current.replace("|", " / ") + " (unknown)", current))

        def build(values: Values) -> Manifest:
            version, source = str(values["version"]), str(values["source"])
            preference = item.sources
            if source != current:
                preference = (
                    ()
                    if source == "automatic"
                    else (SourcePreference(*source.split("|", 1)),)
                )
            changed = replace(
                item,
                version=PackageVersion(version) if version else None,
                sources=preference,
            )
            return replace(
                manifest,
                packages=tuple(changed if p is item else p for p in manifest.packages),
            )

        app.show_form(
            f"Edit {selected.name}",
            (
                Field(
                    "version",
                    "Exact version",
                    item.version.value if item.version else "",
                    "Empty accepts any version",
                ),
                Field("source", "Source", current, options=options),
            ),
            "Apply",
            lambda values: self._change_profile(build(values)),
            build,
        )

    def _save_draft(self) -> None:
        if self.app.draft is None or self.app.profile_key != "draft:":
            raise ValueError("There are no unsaved profile changes.")
        self._profile_form("Save profile", self.app.draft)

    def _delete_profile(self) -> None:
        app = self.app
        name = self._saved_name()
        if name is None:
            raise ValueError("Only saved profiles can be deleted.")

        def deleted(value: object) -> None:
            app.select_profile("starter:0")
            app.status(f"Deleted profile {name}. No packages were changed.")

        app._show_review(
            f"Delete {name}",
            f"Delete the saved profile {name}.\n\nInstalled tools and exported files are not changed.",
            lambda decision: app.run_job(
                "Delete profile",
                lambda cancel: app.session.delete_profile(name),
                deleted,
            ),
            approve_label="Delete profile",
            danger=True,
        )

    def _compare(self) -> None:
        app = self.app
        manifest = app.manifest

        def show(
            result: tuple[
                DesktopSnapshot, dict[tuple[str, str], tuple[str, ...] | str]
            ],
        ) -> None:
            app._refreshed(result[0])
            app.set_runtime_facts(result[1])
            app.status(f"{manifest.name}: {app.drift.summary}")

        app.run_job(
            "Compare profile",
            lambda cancel: (
                app.services.refresh(cancel),
                app.session.runtime_facts(manifest, cancel),
            ),
            show,
        )

    def _queue_profile(self) -> None:
        app = self.app
        chosen = [
            item
            for item in app.drift.items
            if item.selectable
            and (not app.profile_marks or item.key in app.profile_marks)
        ]
        requests = [i.request for i in chosen if isinstance(i.request, PackageRequest)]
        if not requests:
            raise ValueError("No selected item can be installed here.")
        app.profile_marks.clear()
        self._enqueue(*requests)
        app.sync("Presets")
        app.navigate("Queue")

    def _review_profile(self, manifest: Manifest, title: str) -> None:
        """Show drift and any replaced saved profile before storing anything."""
        app = self.app
        report = compare_profile(manifest, app.tools, app.runtime_facts)
        text = import_review(report)
        existing = next(
            (
                p
                for p in app.session.profiles
                if p.name.casefold() == manifest.name.casefold()
            ),
            None,
        )
        if existing is not None:
            changes = list(
                difflib.unified_diff(
                    manifest_json(existing).splitlines(),
                    manifest_json(manifest).splitlines(),
                    "saved profile",
                    "new profile",
                    lineterm="",
                )
            )
            text = (
                f"A saved profile named {existing.name} exists. Approving replaces it.\n\nChanges\n"
                + "\n".join(changes or ["  No difference."])
                + "\n\n"
                + text
            )
        app._show_review(
            title,
            text,
            lambda decision: self._store(manifest, existing.name if existing else None),
            approve_label="Replace profile" if existing else "Save profile",
            danger=existing is not None,
        )

    def _snapshot_profile(self) -> None:
        app = self.app
        snapshot = app.snapshot
        if snapshot is None:
            raise ValueError("Refresh the inventory first (F5).")
        rows = {
            r.package_id: app.tool_name(r.package_id)
            for r in snapshot.installed
            if r.package_id
        }
        if not rows:
            raise ValueError("No recognized tools were found on this machine.")

        def build(values: Values) -> Manifest:
            chosen = values["tools"]
            assert isinstance(chosen, tuple)
            return inventory_manifest(
                snapshot,
                str(values["name"]),
                selected=frozenset(chosen),
                pin_versions=values["versions"] == "exact",
            )

        app.show_form(
            "Profile from this machine",
            (
                Field("name", "Name", "This machine"),
                Field(
                    "versions",
                    "Versions",
                    "any",
                    options=[
                        ("Any version", "any"),
                        ("Exact native versions and sources", "exact"),
                    ],
                ),
                Field(
                    "tools", "Tools", items=sorted(rows.items()), chosen=frozenset(rows)
                ),
            ),
            "Review profile",
            lambda values: self._review_profile(
                build(values), "Review profile from this machine"
            ),
            build,
        )

    @staticmethod
    def _path(values: Values) -> Path:
        if not values["path"]:
            raise ValueError("Enter a file path.")
        return Path(str(values["path"])).expanduser()

    def _import(self) -> None:
        app = self.app
        app.show_form(
            "Import profile",
            (Field("path", "File", hint="Path to a profile JSON file"),),
            "Read file",
            lambda values: app.run_job(
                "Read profile",
                lambda cancel: app.session.files.import_manifest(
                    self._path(values), cancel
                ),
                lambda manifest: self._review_profile(manifest, "Review import"),
            ),
            self._path,
        )

    def _export(self) -> None:
        app = self.app
        manifest = app.manifest

        def review(values: Values) -> None:
            path = self._path(values)
            app._show_review(
                f"Export {manifest.name}",
                f"Create a new file: {path}\nAn existing file is never replaced.\n\nContent\n"
                + manifest_json(manifest),
                lambda decision: app.run_job(
                    "Export profile",
                    lambda cancel: app.session.files.export_manifest(
                        manifest, path, cancel
                    ),
                    lambda value: app.status(f"Exported {manifest.name}"),
                ),
                approve_label="Create file",
            )

        app.show_form(
            f"Export {manifest.name}",
            (Field("path", "New file", hint="For example team-tools.json"),),
            "Review export",
            review,
            self._path,
        )

    # Runtimes and project files

    def _add_runtime(self) -> None:
        request = self.app._runtime_request()
        manifest = self.app.manifest
        kept = tuple(
            r
            for r in manifest.runtimes
            if (r.manager, r.runtime) != (request.manager, request.runtime)
        )
        self._change_profile(replace(manifest, runtimes=(*kept, request)))

    def _preview_runtime(self) -> None:
        app = self.app
        request = app._runtime_request()
        app.run_job(
            "Review runtime",
            lambda cancel: app.session.runtimes.preview(request, cancel),
            app._runtime_plan,
        )

    def _list_runtimes(self) -> None:
        from .app import RuntimeListing

        app = self.app
        manager = str(app.query_one("#runtime-manager", Select).value)
        runtime = app.query_one("#runtime-name", Input).value.strip()

        def read(cancel: Event) -> RuntimeListing:
            installed = app.session.runtimes.installed(manager, runtime, cancel)
            try:
                offered = app.session.runtimes.available(manager, runtime, cancel)
            except AdapterError as error:
                return RuntimeListing(
                    manager, runtime, installed, (), error.error.message
                )
            return RuntimeListing(manager, runtime, installed, offered)

        app.run_job(
            "List runtime versions",
            read,
            lambda value: setattr(app, "runtime_listing", value),
        )

    def _project(self) -> Path:
        value = self.app.query_one("#project-path", Input).value.strip()
        if not value:
            raise ValueError("Choose an existing project folder first.")
        return Path(value).expanduser()

    def _config_choice(self) -> ProjectConfigChoice:
        return ProjectConfigChoice(
            str(self.app.query_one("#config-kind", Select).value),
            self.app.query_one("#config-version", Input).value.strip(),
        )

    def _environment_choice(self) -> EnvironmentChoice:
        return EnvironmentChoice(
            str(self.app.query_one("#env-name", Select).value),
            self.app.query_one("#env-path", Input).value.strip(),
        )

    def _preview_config(self) -> None:
        app = self.app
        project = self._project()
        choice = self._config_choice()

        def task(cancel: Event) -> ConfigPlan:
            return app.session.config.preview(project, choice.kind, choice.version)

        app.run_job("Preview project file", task, app._config_plan)

    def _preview_environment(self) -> None:
        app = self.app
        project = self._project()
        choice = self._environment_choice()

        def task(cancel: Event) -> ConfigPlan:
            return app.session.config.preview_environment(
                project, choice.name, choice.relative_path
            )

        app.run_job("Preview project file", task, app._config_plan)

    def _add_config(self) -> None:
        manifest, choice = self.app.manifest, self._config_choice()
        kept = tuple(c for c in manifest.configurations if c.kind != choice.kind)
        self._change_profile(replace(manifest, configurations=(*kept, choice)))

    def _add_environment(self) -> None:
        manifest, choice = self.app.manifest, self._environment_choice()
        kept = tuple(e for e in manifest.environment if e.name != choice.name)
        self._change_profile(replace(manifest, environment=(*kept, choice)))

    # History, settings and diagnostics

    def _retry(self) -> None:
        app = self.app
        key = app._selected("history-table")
        if key is None:
            raise ValueError("Select a history record first.")
        record = app.session.history[int(key)]
        if record.action == "runtime-install" and record.version:
            runtime = RuntimeRequest(record.backend, record.package_id, record.version)
            app.run_job(
                "Review runtime retry",
                lambda cancel: app.session.runtimes.preview(runtime, cancel),
                app._runtime_plan,
            )
            return
        app.preview(
            (
                PackageRequest(
                    record.package_id,
                    OperationAction(record.action),
                    record.backend,
                    record.source_id,
                ),
            )
        )

    def _clear_history(self) -> None:
        app = self.app
        app._show_review(
            "Clear history",
            f"Remove {len(app.session.history)} saved history records.\n\nInterrupted work that still needs inspection is kept.",
            lambda decision: app.run_job(
                "Clear history", lambda cancel: app.session.clear_history()
            ),
            approve_label="Clear history",
            danger=True,
        )

    def _save_settings(self) -> None:
        app = self.app
        delay = app.query_one("#search-delay", Input).value.strip()
        if not delay.isdecimal():
            raise ValueError("Search delay must be a number from 150 to 1000.")
        settings = DesktopSettings(
            str(app.query_one("#theme-choice", Select).value),
            int(delay),
            app.query_one("#live-search", Checkbox).value,
            str(app.query_one("#symbols-choice", Select).value),
        )
        app.run_job(
            "Save settings",
            lambda cancel: app.session.save_settings(settings),
            lambda value: app.appearance(settings),
        )

    def _preview_diagnostics(self) -> None:
        app = self.app
        app.run_job(
            "Preview diagnostics",
            lambda cancel: collect_diagnostics(
                __version__,
                app.services.host,
                app.snapshot.backends if app.snapshot else (),
            ),
            app._diagnostics,
        )

    def _export_diagnostics(self) -> None:
        app = self.app
        report = app.diagnostics
        if report is None:
            raise ValueError("Preview diagnostics before exporting them.")

        def review(values: Values) -> None:
            path = self._path(values)
            app._show_review(
                "Export diagnostics",
                f"Create a new file: {path}\nNothing is uploaded.\n\nContent\n"
                + diagnostic_json(report),
                lambda decision: app.run_job(
                    "Export diagnostics",
                    lambda cancel: export_diagnostics(report, path),
                ),
                approve_label="Create file",
            )

        app.show_form(
            "Export diagnostics",
            (Field("path", "New file", hint="For example diagnostics.json"),),
            "Review export",
            review,
            self._path,
        )

    def _check_channel(self) -> None:
        app = self.app
        app.run_job(
            "Check application updates",
            lambda cancel: UpdateService().check(
                __version__, app.services.host, cancel
            ),
            lambda value: app.query_one("#support-details", TextArea).load_text(
                plain(value.message)
            ),
        )
