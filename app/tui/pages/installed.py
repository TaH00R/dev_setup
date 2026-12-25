"""Recognized tools with exact native identity or an explicit PATH observation."""

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, Select, Static

from models.planning import OperationAction

from ..widgets import Column, Grid, Page, Row, button, choice, facts, say, text_input


class Installed(Page):
    FILTER = "#installed-filter"
    HOME = "#installed-table"
    BINDINGS = [Binding("s", "app.sort_installed", "Sort")]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="bar browse-only"):
            yield text_input("installed-filter", "Filter by name, version or source")
            yield choice(
                "installed-sort",
                [
                    ("Sort: name", "name"),
                    ("Sort: source", "source"),
                    ("Sort: status", "status"),
                ],
                "name",
            )
            yield button("Refresh", "refresh-installed")
        with Horizontal(classes="split"):
            with Vertical(classes="main"):
                yield Grid(
                    "installed-table",
                    Column("Name"),
                    Column("Version", 12),
                    Column("Source", 11, optional=True),
                    Column("Status", 11),
                )
                yield Static("", id="inventory-status", classes="note", markup=False)
            with VerticalScroll(classes="detail"):
                yield button("Back to list", "back").add_class("back")
                yield Static("", id="installed-details")
                with Row(classes="actions"):
                    yield button("Verify", "verify-installed", "primary")
                    yield button("Open in Explore", "inspect-installed")
                with Row(classes="actions"):
                    yield button("Queue upgrade", "queue-installed-upgrade")
                    yield button(
                        "Queue removal", "queue-installed-uninstall", "warning"
                    )
                yield Static(
                    "", id="installed-reason", classes="reason gap", markup=False
                )

    def sync(self) -> None:
        app = self.workbench
        snapshot = app.snapshot
        table = self.query_one("#installed-table", Grid)
        status = self.query_one("#inventory-status", Static)
        if snapshot is None:
            table.fill(())
            status.update("Not scanned yet. Press F5 to read installed tools.")
            self.details()
            return
        needle = self.query_one("#installed-filter", Input).value.casefold().strip()
        order = str(self.query_one("#installed-sort", Select).value)
        rows = []
        for index, row in enumerate(snapshot.installed):
            package = (
                app.services.catalog.get(row.package_id) if row.package_id else None
            )
            native = row.mapping is not None
            cells = (
                package.name if package else row.native_id,
                ", ".join(row.versions) or "unknown",
                row.backend,
                app.mark("ok", "Native") if native else app.mark("warn", "On PATH"),
            )
            if (
                needle
                and needle not in " ".join(map(str, (*cells, row.native_id))).casefold()
            ):
                continue
            rank = {"source": row.backend, "status": str(not native)}.get(order, "")
            rows.append(((rank, str(cells[0]).casefold()), str(index), cells))
        rows.sort(key=lambda item: item[0])
        table.fill((key, cells) for _, key, cells in rows)
        lines = []
        if not rows:
            lines.append(
                "No tools match this filter."
                if snapshot.installed
                else "No recognized tools were found. Open Explore to browse the catalog."
            )
        else:
            lines.append(f"{len(rows)} of {len(snapshot.installed)} recognized tools")
        lines += [
            f"{name}: {error.message}" for name, error in snapshot.inventory.errors
        ]
        failed = [
            d.package_id for d in snapshot.inventory.detections if d.present and d.error
        ]
        if failed:
            lines.append("Version could not be read: " + ", ".join(failed))
        status.update("\n".join(lines))
        self.details()

    def details(self) -> None:
        app = self.workbench
        key = self.query_one("#installed-table", Grid).selected
        row = app.snapshot.installed[int(key)] if app.snapshot and key else None
        reasons: dict[str, None] = {}
        for action, identity in (
            (OperationAction.VERIFY, "#verify-installed"),
            (OperationAction.UPGRADE, "#queue-installed-upgrade"),
            (OperationAction.UNINSTALL, "#queue-installed-uninstall"),
        ):
            if row is None:
                reason = ""
            elif row.mapping is None:
                reason = "No native package identity was found, so this tool cannot be verified, upgraded or removed here."
            else:
                reason = app.tools.reason(row.mapping, action) or ""
            self.query_one(identity).disabled = row is None or bool(reason)
            if reason:
                reasons[reason] = None
        self.query_one("#inspect-installed").disabled = (
            row is None or row.package_id is None
        )
        say(self.query_one("#installed-reason", Static), "\n".join(reasons))
        details = self.query_one("#installed-details", Static)
        if row is None:
            details.update("Select a tool to see its native identity.")
            return
        mapping = row.mapping
        details.update(
            facts(
                (
                    ("Native ID", row.native_id if mapping else "not established"),
                    ("Version", ", ".join(row.versions)),
                    ("Manager", row.backend),
                    ("Source", row.source_id or "unknown"),
                    ("Scope", "not reported by this reader"),
                    (
                        "Evidence",
                        "Native inventory"
                        if mapping
                        else "Executable found on PATH. This does not prove ownership.",
                    ),
                    (
                        "Read",
                        app.snapshot.collected_at.astimezone().strftime(
                            "%Y-%m-%d %H:%M"
                        )
                        if app.snapshot
                        else "",
                    ),
                ),
                app.tokens.muted,
            )
        )
