"""Workstation health from real inventory. Unknown is never shown as zero."""

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static

from services.browse import ToolState

from ..widgets import Column, Grid, Page, Row, button, say

STARTERS = ("git", "python", "java", "nodejs", "dotnet-sdk")
MANAGER_HELP = {
    "winget": "Install App Installer from Microsoft Store: https://learn.microsoft.com/windows/package-manager/winget/",
    "scoop": "Optional. Setup guide: https://scoop.sh/",
    "homebrew": "Setup guide: https://docs.brew.sh/Installation",
    "flatpak": "Optional. Setup guide: https://flatpak.org/setup/",
}


class Dashboard(Page):
    HOME = "#starters"

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="scroll", can_focus=False):
            with Horizontal(id="recovery-notice", classes="hidden"):
                yield Static("", id="recovery-text", markup=False)
                yield button("Inspect", "open-recovery", "warning")
            yield Static("", id="summary")
            yield Static("Package managers", classes="title")
            yield Grid(
                "managers",
                Column("Manager", 12),
                Column("Status", 13),
                Column("Version", 12, optional=True),
                Column("Inventory"),
            )
            yield Static("", id="manager-help", classes="note", markup=False)
            with Horizontal(classes="columns"):
                with Vertical(classes="column"):
                    yield Static("Starter tools", classes="title")
                    yield Grid("starters", Column("Tool"), Column("Status", 16))
                with Vertical(classes="column"):
                    yield Static("Profiles closest to ready", classes="title")
                    yield Grid(
                        "suggested", Column("Profile"), Column("Ready", 7, right=True)
                    )
            yield Static(
                "", id="dashboard-recommendations", classes="note", markup=False
            )
            with Row(classes="actions"):
                yield button("Browse catalog", "browse-tools", "primary")
                yield button("Open profiles", "open-profiles")
                yield button("Refresh", "refresh")

    def on_resize(self) -> None:
        self.set_class(self.size.width < 62, "-stack")
        self._summary()

    def sync(self) -> None:
        app = self.workbench
        recovery = len(app.recovery_rows)
        self.query_one("#recovery-notice").set_class(not recovery, "hidden")
        self.query_one("#recovery-text", Static).update(
            f"{app.glyphs.warn} {recovery} interrupted "
            f"{'operation needs' if recovery == 1 else 'operations need'} inspection"
        )
        self._summary()
        self._managers()
        self._starters()
        ranked = sorted(
            app.profile_reports(),
            key=lambda entry: (entry[1].total - entry[1].ready, -entry[1].total),
        )
        self.query_one("#suggested", Grid).fill(
            (
                key,
                (
                    report.manifest.name,
                    f"{report.ready}/{report.total}"
                    if report.scanned
                    else app.glyphs.none,
                ),
            )
            for key, report in ranked[:5]
        )

    def _summary(self) -> None:
        app = self.workbench
        snapshot = app.snapshot
        views = app.tools.views()
        installed = sum(view.state.present for view in views)
        offers = app.offers
        ready = app.drift.ready if app.drift.scanned else None
        summary = Text()
        for label, value in (
            ("Installed", str(installed) if snapshot else "not scanned"),
            (
                "Updates",
                f"{len(offers.candidates)}" if offers else "not checked",
            ),
            ("Queue", str(len(app.cart))),
            (
                "Profile",
                f"{ready}/{app.drift.total}"
                + (f" {app.manifest.name}" if app.size.width >= 100 else "")
                if ready is not None
                else "not compared",
            ),
        ):
            summary.append(f"{label} ", style=app.tokens.muted)
            summary.append(value + "    ", style="bold")
        self.query_one("#summary", Static).update(summary)

    def _managers(self) -> None:
        app = self.workbench
        snapshot = app.snapshot
        rows = []
        if snapshot is not None:
            versions = dict(snapshot.versions)
            errors = dict(snapshot.inventory.errors)
            counts = {s.backend: len(s.packages) for s in snapshot.inventory.snapshots}
            for item in snapshot.backends:
                error = errors.get(item.backend)
                rows.append(
                    (
                        item.backend,
                        (
                            item.backend,
                            app.mark("ok", "Available")
                            if item.available
                            else app.mark("none", "Missing"),
                            versions.get(item.backend, app.glyphs.none),
                            app.mark("bad", error.message)
                            if error and item.available
                            else f"{counts[item.backend]} package"
                            f"{'' if counts[item.backend] == 1 else 's'} read"
                            if item.backend in counts
                            else "Not read",
                        ),
                    )
                )
        else:
            rows = [
                (
                    adapter.id,
                    (
                        adapter.id,
                        app.mark("unknown", "Not scanned"),
                        app.glyphs.none,
                        "",
                    ),
                )
                for adapter in app.services.adapters
            ]
        self.query_one("#managers", Grid).fill(rows)
        self.manager_help()

    def manager_help(self) -> None:
        app = self.workbench
        text = ""
        if not app.services.adapters:
            text = (
                app.services.host.unsupported_reason
                or "No package manager is supported on this system. Catalog browsing still works."
            )
        key = self.query_one("#managers", Grid).selected
        if app.snapshot and key:
            item = next((b for b in app.snapshot.backends if b.backend == key), None)
            if item and not item.available:
                text = f"{key} was not found. " + MANAGER_HELP.get(
                    key, "Your distribution normally provides it."
                )
        say(self.query_one("#manager-help", Static), text)

    def _starters(self) -> None:
        app = self.workbench
        views = [
            app.tools.view(package)
            for identity in STARTERS
            if (package := app.services.catalog.get(identity))
        ]
        self.query_one("#starters", Grid).fill(
            (view.package.id, (view.package.name, app.state(view))) for view in views
        )
        available = any(view.state == ToolState.AVAILABLE for view in views)
        if app.snapshot is None:
            text = "Press F5 to scan this machine."
        elif all(view.state.present for view in views):
            text = "All starter tools were found."
        elif available:
            text = "Press Enter on an available tool to review its installation."
        else:
            text = "Package changes are not enabled on this system. Press Enter on a tool to see why."
        self.query_one("#dashboard-recommendations", Static).update(text)
