"""Genuine manager offers only; versions are never compared or guessed."""

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static

from ..widgets import Column, Grid, Page, button


class Updates(Page):
    HOME = "#updates-table"
    BINDINGS = [Binding("space", "app.mark_row", "Select")]

    def compose(self) -> ComposeResult:
        with Horizontal(classes="bar"):
            yield button("Check for upgrades", "tool-updates")
            yield button(
                "Review all offers", "review-updates", "primary", disabled=True
            )
        yield Grid(
            "updates-table",
            Column("", 1),
            Column("Tool"),
            Column("Installed", 12),
            Column("Offered", 14),
            Column("Source", 9, optional=True),
            Column("Restart", 7, optional=True),
        ).add_class("gap")
        with VerticalScroll(classes="scroll gap"):
            yield Static("", id="update-errors", markup=False)

    def sync(self) -> None:
        app = self.workbench
        report = app.offers
        rows = []
        for index, offer in enumerate(report.candidates if report else ()):
            package = app.services.catalog.get(offer.package_id)
            rows.append(
                (
                    str(index),
                    (
                        app.glyphs.marked
                        if offer.package_id in app.update_marks
                        else "",
                        package.name if package else offer.package_id,
                        ", ".join(offer.installed),
                        f"{app.glyphs.arrow} {offer.candidate}",
                        offer.spec.backend,
                        "yes" if offer.spec.restart_required else "unknown",
                    ),
                )
            )
        self.query_one("#updates-table", Grid).fill(rows)
        review = self.query_one("#review-updates", Button)
        marked = len(app.update_marks)
        review.label = f"Review {marked} selected" if marked else "Review all offers"
        review.disabled = not rows or bool(report and report.cancelled)
        if report is None:
            text = "Not checked yet. Check for upgrades to read current offers."
        else:
            lines = [
                "The check was cancelled. Results are incomplete."
                if report.cancelled
                else f"{len(rows)} {'upgrade' if len(rows) == 1 else 'upgrades'} available."
                if rows
                else "No upgrades found for checked tools."
            ]
            if report.errors:
                lines += [
                    "",
                    "Not included:",
                    *(f"  {error}" for error in report.errors),
                ]
            text = "\n".join(lines)
        self.query_one("#update-errors", Static).update(text)
