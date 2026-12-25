"""Starter and saved profiles compared with the tools on this machine."""

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Static

from services.profiles import DriftItem, DriftState

from ..widgets import Column, Grid, Page, Row, button, heading

STATES = {
    DriftState.INSTALLED: ("ok", "Installed"),
    DriftState.MISSING: ("todo", "Missing"),
    DriftState.MISMATCH: ("warn", "Version differs"),
    DriftState.UNKNOWN: ("unknown", "Unknown"),
    DriftState.UNSUPPORTED: ("none", "Not supported"),
    DriftState.NOT_APPLICABLE: ("none", "Other platform"),
    DriftState.SEPARATE: ("todo", "Project file"),
}


class Profiles(Page):
    HOME = "#profiles"
    BINDINGS = [Binding("space", "app.mark_row", "Select item")]

    def compose(self) -> ComposeResult:
        with Row(classes="bar browse-only"):
            yield button("New", "profile-new")
            yield button("Import", "manifest-import")
            yield button("From this machine", "profile-snapshot")
        with Horizontal(classes="split"):
            with Vertical(classes="main"):
                yield Grid(
                    "profiles",
                    Column("Profile"),
                    Column("Kind", 7, optional=True),
                    Column("Ready", 5, right=True),
                )
            with VerticalScroll(classes="detail"):
                yield button("Back to profiles", "back").add_class("back")
                yield Static("", id="profile-title")
                yield Grid(
                    "profile-items",
                    Column("", 1),
                    Column("Item"),
                    Column("Wanted", 8, optional=True),
                    Column("Found", 9, optional=True),
                    Column("Status", 17),
                ).add_class("gap")
                yield Static("", id="profile-reason", classes="note", markup=False)
                with Row(classes="actions"):
                    yield button("Queue missing", "profile-queue", "primary")
                    yield button("Compare", "profile-compare")
                    yield button("Save", "profile-save")
                with Row(classes="actions"):
                    yield button("Edit", "profile-edit")
                    yield button("Edit item", "profile-item")
                    yield button("Copy", "profile-clone")
                    yield button("Export", "manifest-export")
                    yield button("Delete", "profile-delete", "error")

    def sync(self) -> None:
        app = self.workbench
        rows = []
        for key, report in app.profile_reports():
            rows.append(
                (
                    key,
                    (
                        report.manifest.name,
                        key.partition(":")[0],
                        f"{report.ready}/{report.total}"
                        if report.scanned
                        else app.glyphs.none,
                    ),
                )
            )
        table = self.query_one("#profiles", Grid)
        table.fill(rows)
        table.select(app.profile_key)
        self.details()

    def details(self) -> None:
        app = self.workbench
        report = app.drift
        manifest = report.manifest
        title = heading(manifest.name, manifest.description, app.tokens.muted)
        if app.profile_key.startswith("draft"):
            title.append("\nUnsaved copy", style=app.tokens.warning)
        title.append("\n" + report.summary)
        self.query_one("#profile-title", Static).update(title)
        self.query_one("#profile-items", Grid).fill(
            (
                item.key,
                (
                    app.glyphs.marked if item.key in app.profile_marks else "",
                    item.name,
                    item.requested,
                    item.observed or app.glyphs.none,
                    app.mark(*STATES[item.state]),
                ),
            )
            for item in report.items
        )
        saved = app.profile_key.startswith("saved")
        self.query_one("#profile-delete", Button).disabled = not saved
        self.query_one(
            "#profile-save", Button
        ).disabled = not app.profile_key.startswith("draft")
        selectable = [i for i in report.items if i.selectable]
        marked = [i for i in selectable if i.key in app.profile_marks]
        queue = self.query_one("#profile-queue", Button)
        queue.label = f"Queue {len(marked)} selected" if marked else "Queue missing"
        queue.disabled = not selectable
        self.reason()

    def item(self) -> DriftItem | None:
        key = self.query_one("#profile-items", Grid).selected
        return next((i for i in self.workbench.drift.items if i.key == key), None)

    def reason(self) -> None:
        item = self.item()
        self.query_one("#profile-item", Button).disabled = (
            item is None or item.kind != "package"
        )
        text = "This profile has no items. Edit it to add tools."
        if item is not None:
            text = f"{item.name}: {item.reason}"
            if item.blocked:
                text += f" Blocked: {item.blocked}"
        self.query_one("#profile-reason", Static).update(text)
