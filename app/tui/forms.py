"""Focused input dialogs. Submitting a form never changes files or packages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Select, Static

from app.text import plain

from .widgets import Column, Grid, button, choice, text_input

Values = dict[str, object]


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    value: str = ""
    hint: str = ""
    options: Sequence[tuple[str, str]] = ()  # A single choice.
    items: Sequence[tuple[str, str]] = ()  # Several choices: (ID, name).
    chosen: frozenset[str] = field(default_factory=frozenset)


class Form(ModalScreen[Values | None]):
    BINDINGS = [
        Binding("escape", "decline", "Cancel"),
        Binding("space", "mark", "Select tool", show=False),
        Binding("ctrl+q", "app.request_quit", "Quit", show=False, priority=True),
    ]

    def __init__(
        self,
        title: str,
        fields: Sequence[Field],
        submit: str,
        check: Callable[[Values], object] | None = None,
    ) -> None:
        super().__init__(classes="dialog")
        self.title_text, self.fields = title, tuple(fields)
        self.submit_label, self.check = submit, check
        self.chosen = {f.id: set(f.chosen) for f in fields if f.items}

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label(plain(self.title_text), markup=False, classes="dialog-title")
            for item in self.fields:
                if item.items:
                    yield Label(
                        f"{item.label} (Space to select)",
                        classes="note gap",
                        markup=False,
                    )
                    grid = Grid(
                        item.id, Column("", 1), Column("Name"), Column("ID", 24)
                    )
                    grid.styles.max_height = 12
                    yield grid
                    continue
                with Horizontal(classes="field"):
                    yield Label(item.label, markup=False)
                    if item.options:
                        yield choice(item.id, item.options, item.value)
                    else:
                        yield text_input(item.id, item.hint, item.value)
            yield Static("", id="form-error", markup=False)
            with Horizontal(classes="actions"):
                yield button("Cancel", "form-cancel")
                yield button(self.submit_label, "form-submit", "primary")

    def on_mount(self) -> None:
        self.set_class(bool(getattr(self.app, "ascii_only", False)), "-ascii")
        self._items()
        first = self.query("Input, Select, DataTable")
        if first:
            first.first().focus()

    def _items(self) -> None:
        marked = getattr(self.app, "glyphs").marked
        for item in self.fields:
            if item.items:
                self.query_one("#" + item.id, Grid).fill(
                    (key, (marked if key in self.chosen[item.id] else "", name, key))
                    for key, name in item.items
                )

    def _toggle(self, grid: Grid) -> None:
        key = grid.selected
        if key is not None and grid.id in self.chosen:
            self.chosen[grid.id] ^= {key}
            self._items()

    def action_mark(self) -> None:
        if isinstance(self.focused, Grid):
            self._toggle(self.focused)

    def on_data_table_row_selected(self, event: Grid.RowSelected) -> None:
        event.stop()
        if isinstance(event.data_table, Grid):
            self._toggle(event.data_table)

    def on_data_table_row_highlighted(self, event: Grid.RowHighlighted) -> None:
        event.stop()

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()

    def on_select_changed(self, event: Select.Changed) -> None:
        event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "form-submit":
            self.submit()
        else:
            self.dismiss(None)

    def submit(self) -> None:
        values: Values = {}
        for item in self.fields:
            if item.items:
                values[item.id] = tuple(
                    key for key, _ in item.items if key in self.chosen[item.id]
                )
            elif item.options:
                values[item.id] = str(self.query_one("#" + item.id, Select).value)
            else:
                values[item.id] = self.query_one("#" + item.id, Input).value.strip()
        if self.check is not None:
            try:
                self.check(values)
            except ValueError as error:
                self.query_one("#form-error", Static).update(plain(error))
                return
        self.dismiss(values)

    def action_decline(self) -> None:
        self.dismiss(None)


HELP = """\
Move around
  Tab, Shift+Tab     Next or previous control
  Arrow keys, Enter  Move in a list, open the selected row
  1 to 9             Open a page in menu order
  Escape             Go back from details, then to the menu
  /                  Filter the current page
  Ctrl+F             Search the catalog
  Ctrl+P             Find a command
  Space              Select a row where a page supports it

Work
  F5                 Read installed tools again
  Ctrl+C             Ask running work to stop
  Ctrl+Q             Quit after running work stops

How changes work
  Every change opens a review first. Cancel has focus.
  Administrator access needs its own checkbox.
  Before running, the plan is checked again. If anything changed,
  it stops and needs a new review.
  A tool counts as installed only after its package manager confirms it.
  Stopping work can leave partial changes. Nothing is rolled back.

What the words mean
  Available         This system can review the action
  Blocked           A mapping exists, but the action is not enabled here
  Not supported     No reviewed mapping exists for this system
  On PATH           A command answered. Its owning package is not known
  Browse only       A live search result with no reviewed mapping
  Unknown           The information could not be read. It is not zero

If something looks wrong
  Missing package manager   See the Dashboard for its setup guide
  Tool not listed           Installed shows recognized developer tools only
  Interrupted work          Open Queue, inspect the item, then acknowledge it
  Unreadable symbols        Settings, Symbols, ASCII only
"""


class Help(ModalScreen[None]):
    BINDINGS = [
        Binding("escape,question_mark,q", "dismiss_help", "Close"),
        Binding("ctrl+q", "app.request_quit", "Quit", show=False, priority=True),
    ]

    def __init__(self, about: str) -> None:
        super().__init__(classes="dialog")
        self.about = about

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Label("Help", classes="dialog-title")
            with VerticalScroll(id="help-scroll"):
                yield Static(plain(HELP + "\nAbout\n" + self.about), markup=False)
            with Horizontal(classes="actions"):
                yield button("Close", "help-close", "primary")

    def on_mount(self) -> None:
        self.set_class(bool(getattr(self.app, "ascii_only", False)), "-ascii")
        self.query_one("#help-scroll").focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss()

    def action_dismiss_help(self) -> None:
        self.dismiss()
