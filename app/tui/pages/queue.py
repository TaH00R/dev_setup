"""Requests, live phases, session output and interrupted work."""

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Static, TextArea

from ..widgets import Column, Grid, Page, Row, button, say


class Queue(Page):
    HOME = "#cart"

    def compose(self) -> ComposeResult:
        with Row(classes="bar"):
            yield button("Review queue", "queue-review", "primary")
            yield button("Remove", "queue-remove")
            yield button("Clear", "queue-clear")
            yield button("Cancel work", "cancel", "warning")
        with VerticalScroll(classes="scroll gap", can_focus=False):
            yield Static("Requests", classes="title first")
            yield Grid(
                "cart",
                Column("Tool"),
                Column("Action", 9),
                Column("Version", 13, optional=True),
                Column("Source", 14, optional=True),
            )
            yield Static("", id="queue-empty", classes="note", markup=False)
            with Vertical(id="recovery", classes="hidden"):
                yield Static("Interrupted work", classes="title")
                yield Static(
                    "Inspect the current state, then acknowledge it. Nothing is repeated or rolled back.",
                    classes="note",
                    markup=False,
                )
                yield Grid(
                    "recovery-table",
                    Column("Tool"),
                    Column("Action", 9),
                    Column("Outcome", 13, optional=True),
                    Column("Inspection", 18),
                )
                with Row(classes="actions"):
                    yield button("Inspect", "recovery-inspect", "primary")
                    yield button("Acknowledge", "recovery-ack")
            yield Static("Operation", classes="title")
            yield Static(
                "No operation has run in this session.",
                id="operation-status",
                classes="note",
                markup=False,
            )
            yield Grid(
                "operations",
                Column("Tool"),
                Column("Action", 9, optional=True),
                Column("Command", 14),
                Column("Verification", 16),
            )
            yield Static("Session output", classes="title")
            yield Static(
                "Kept in memory only and cleared when you quit.",
                classes="note",
                markup=False,
            )
            yield TextArea("", id="logs", read_only=True, compact=True)

    def sync(self) -> None:
        app = self.workbench
        rows = []
        for key, request in app.cart.items():
            package = app.services.catalog.get(request.package_id)
            rows.append(
                (
                    key,
                    (
                        package.name if package else request.package_id,
                        request.action.value,
                        request.version.value if request.version else "current offer",
                        request.backend or "automatic",
                    ),
                )
            )
        self.query_one("#cart", Grid).fill(rows)
        self.query_one("#cart").set_class(not rows, "hidden")
        say(
            self.query_one("#queue-empty", Static),
            "" if rows else "The queue is empty. Add tools from Explore or a profile.",
        )
        for identity in ("queue-review", "queue-remove", "queue-clear"):
            self.query_one("#" + identity, Button).disabled = not rows or app.busy
        self.query_one("#cancel", Button).disabled = not app.busy
        operations = self.query_one("#operations", Grid)
        operations.set_class(not app.operations, "hidden")
        operations.fill(
            (
                key,
                (
                    row.name,
                    row.action,
                    app.mark(*row.phase),
                    app.mark(*row.verification),
                ),
            )
            for key, row in app.operations.items()
        )
        self.query_one("#recovery").set_class(not app.recovery_rows, "hidden")
        self.query_one("#recovery-table", Grid).fill(
            (
                record.operation_id,
                (
                    record.package_id,
                    record.action,
                    app.mark("warn", record.state.value),
                    record.verification.replace("_", " ")
                    if record.inspected_at
                    else "needed",
                ),
            )
            for record in app.recovery_rows.values()
        )
