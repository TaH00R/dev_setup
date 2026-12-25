"""Searchable output-free audit records."""

from datetime import timedelta

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Select, Static

from models.planning import utc_now

from ..widgets import Column, Grid, Page, Row, button, choice, facts, text_input

OUTCOMES = {"succeeded": "ok", "failed": "bad", "cancelled": "warn", "skipped": "none"}


class History(Page):
    FILTER = "#history-filter"
    HOME = "#history-table"

    def compose(self) -> ComposeResult:
        with Vertical(classes="browse-only", id="history-tools"):
            with Horizontal(classes="bar"):
                yield text_input(
                    "history-filter", "Filter by tool, action or operation ID"
                )
            with Horizontal(classes="bar gap"):
                yield choice(
                    "history-outcome",
                    [("Any outcome", "all"), *((o.title(), o) for o in OUTCOMES)],
                    "all",
                )
                yield choice("history-backend", [("Any source", "all")], "all")
                yield choice(
                    "history-date",
                    [
                        ("Any date", "0"),
                        ("Last 24 hours", "1"),
                        ("Last 7 days", "7"),
                        ("Last 30 days", "30"),
                    ],
                    "0",
                )
        with Horizontal(classes="split"):
            with Vertical(classes="main"):
                yield Grid(
                    "history-table",
                    Column("Tool"),
                    Column("Action", 15),
                    Column("Result", 12),
                    Column("Finished", 16, optional=True),
                )
                yield Static("", id="history-status", classes="note", markup=False)
                with Row(classes="actions browse-only"):
                    yield button("Clear history", "history-clear", "warning")
            with VerticalScroll(classes="detail"):
                yield button("Back to history", "back").add_class("back")
                yield Static("", id="history-details")
                with Row(classes="actions"):
                    yield button("Review fresh retry", "history-retry", "primary")
                    yield button("Open recovery", "history-recovery")

    def sync(self) -> None:
        app = self.workbench
        history = app.session.history
        backends = self.query_one("#history-backend", Select)
        options = tuple(sorted({r.backend for r in history}))
        if getattr(self, "_backends", None) != options:
            self._backends = options
            chosen = backends.value
            backends.set_options([("Any source", "all"), *((b, b) for b in options)])
            backends.value = chosen if chosen in options else "all"
        needle = self.query_one("#history-filter", Input).value.casefold().strip()
        outcome = self.query_one("#history-outcome", Select).value
        days = int(str(self.query_one("#history-date", Select).value))
        since = utc_now() - timedelta(days=days)
        rows = []
        for index, r in enumerate(history):
            if (
                (outcome != "all" and r.state != outcome)
                or (backends.value != "all" and r.backend != backends.value)
                or (days and r.finished_at < since)
                or needle
                not in f"{r.package_id} {r.action} {r.operation_id}".casefold()
            ):
                continue
            rows.append(
                (
                    str(index),
                    (
                        r.package_id,
                        r.action,
                        app.mark(OUTCOMES.get(r.state, "unknown"), r.state.title()),
                        r.finished_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                    ),
                )
            )
        self.query_one("#history-table", Grid).fill(rows)
        self.query_one("#history-status", Static).update(
            f"{len(rows)} of {len(history)} records"
            if history
            else "No operations yet. Reviewed changes appear here after they finish."
        )
        self.query_one("#history-clear", Button).disabled = not history
        self.details()

    def details(self) -> None:
        app = self.workbench
        key = self.query_one("#history-table", Grid).selected
        record = app.session.history[int(key)] if key else None
        recovery = record is not None and record.operation_id in app.recovery_rows
        self.query_one("#history-retry", Button).disabled = record is None or recovery
        self.query_one("#history-recovery", Button).set_class(not recovery, "hidden")
        details = self.query_one("#history-details", Static)
        if record is None:
            details.update("Select a record to see its evidence.")
            return
        lifecycle = next(
            (r for r in app.session.records() if r.operation_id == record.operation_id),
            None,
        )
        details.update(
            facts(
                (
                    ("Tool", record.package_id),
                    ("Action", record.action),
                    (
                        "Result",
                        app.mark(
                            OUTCOMES.get(record.state, "unknown"), record.state.title()
                        ),
                    ),
                    (
                        "Verified",
                        lifecycle.verification.replace("_", " ")
                        if lifecycle
                        else "not retained",
                    ),
                    ("Version", record.version),
                    ("Source", f"{record.backend} / {record.source_id}"),
                    (
                        "Approved",
                        record.approved_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
                        if record.approved_at
                        else "not required",
                    ),
                    (
                        "Finished",
                        record.finished_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                    ),
                    (
                        "Exit code",
                        "none" if record.exit_code is None else record.exit_code,
                    ),
                    (
                        "Detail",
                        lifecycle.detail.replace("_", " ") if lifecycle else "none",
                    ),
                    ("Operation", record.operation_id),
                ),
                app.tokens.muted,
            )
        )
