"""Explicit keyboard-accessible consent with separate elevation approval."""

from dataclasses import dataclass

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Label, TextArea

from app.text import plain as plain

from .widgets import Toggle, button


@dataclass(frozen=True)
class Decision:
    elevation: bool = False


class Review(ModalScreen[Decision | None]):
    BINDINGS = [
        Binding("escape", "decline", "Cancel"),
        Binding("ctrl+q", "app.request_quit", "Quit", show=False, priority=True),
    ]

    def __init__(
        self,
        title: str,
        content: str,
        *,
        ready: bool = True,
        elevation: bool = False,
        install_button: bool = False,
        approve_label: str | None = None,
        danger: bool = False,
        display_only: bool = False,
    ) -> None:
        super().__init__(classes="dialog")
        self.title_text, self.content = title, content
        self.approve_label = approve_label or (
            "Install" if install_button else "Approve changes"
        )
        self.ready, self.elevation = ready, elevation
        self.danger, self.display_only = danger, display_only

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(plain(self.title_text), markup=False, classes="dialog-title")
            yield TextArea(
                plain(self.content), read_only=True, id="review-text", compact=True
            )
            yield Toggle(
                "Allow the administrator prompt for this plan",
                id="elevation",
                disabled=not self.elevation,
            )
            with Horizontal(classes="actions"):
                yield button("Close" if self.display_only else "Cancel", "decline")
                yield button(
                    self.approve_label,
                    "approve",
                    "error" if self.danger else "primary",
                    disabled=True,
                )

    def on_mount(self) -> None:
        self.set_class(bool(getattr(self.app, "ascii_only", False)), "-ascii")
        self.set_class(self.danger, "-danger")
        self.query_one("#elevation", Checkbox).display = self.elevation
        self.query_one("#approve", Button).display = not self.display_only
        self.on_checkbox_changed()
        self.query_one("#decline", Button).focus()

    def on_checkbox_changed(self) -> None:
        self.query_one("#approve", Button).disabled = not (
            self.ready
            and not self.display_only
            and (not self.elevation or self.query_one("#elevation", Checkbox).value)
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "approve" and not event.button.disabled:
            self.dismiss(Decision(self.query_one("#elevation", Checkbox).value))
        else:
            self.dismiss(None)

    def action_decline(self) -> None:
        self.dismiss(None)
