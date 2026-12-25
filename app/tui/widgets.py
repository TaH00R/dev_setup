"""Small reusable pieces shared by every Workbench page."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events
from textual.containers import Container, Horizontal
from textual.content import Content
from textual.geometry import Offset, Size
from textual.layout import ArrangeResult, Layout
from textual.layouts.horizontal import HorizontalLayout
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    Collapsible,
    DataTable,
    Input,
    Select,
    Static,
)

from app.text import plain

if TYPE_CHECKING:
    from .app import DevSetupApp


@dataclass(frozen=True)
class Column:
    label: str
    width: int = 0  # Zero shares the remaining space.
    right: bool = False
    optional: bool = False  # Hidden when the table is narrow; details keep it.


class Grid(DataTable[Text]):
    """A dense row table with fixed columns that never needs sideways scrolling."""

    MINIMUM = 8
    COMFORTABLE = 14

    def __init__(self, identity: str, *columns: Column) -> None:
        super().__init__(id=identity, cursor_type="row", zebra_stripes=False)
        self.specs = columns
        self.data: list[tuple[str, tuple[Text, ...]]] = []
        self._applied: tuple[int, ...] = ()

    def on_mount(self) -> None:
        self._layout_columns()

    def on_resize(self, event: events.Resize) -> None:
        self._layout_columns()

    def _widths(self) -> tuple[int, ...]:
        """Column widths, where zero means a hidden optional column."""

        def room(columns: list[Column]) -> int:
            fixed = sum(c.width + 2 * self.cell_padding for c in columns)
            # One cell is reserved so a scrollbar cannot change the layout.
            return (self.size.width - 1 - fixed) // max(
                1, sum(not c.width for c in columns)
            )

        shown = list(self.specs)
        for column in reversed(self.specs):
            if room(shown) < self.COMFORTABLE and column.optional:
                shown.remove(column)
        share = max(self.MINIMUM, room(shown))
        return tuple((c.width or share) if c in shown else 0 for c in self.specs)

    def _layout_columns(self) -> None:
        widths = self._widths()
        if widths == self._applied:
            return
        self._applied = widths
        selected = self.selected
        self.clear(columns=True)
        for spec, width in zip(self.specs, widths):
            label = Text(spec.label, justify="right" if spec.right else "left")
            if width:
                self.add_column(label, width=width)
        self._add(selected)

    def _add(self, selected: str | None) -> None:
        ellipsis = "…"
        app = self.app
        if hasattr(app, "glyphs"):
            ellipsis = app.glyphs.ellipsis
        for key, cells in self.data:
            self.add_row(
                *(
                    fit(cell, width, ellipsis, right=spec.right)
                    for cell, width, spec in zip(cells, self._applied, self.specs)
                    if width
                ),
                key=key,
            )
        if selected is not None and selected in {key for key, _ in self.data}:
            self.move_cursor(row=self.get_row_index(selected))

    def fill(self, rows: Iterable[tuple[str, Sequence[object]]]) -> None:
        """Replace rows while keeping the same selected identity."""
        selected = self.selected
        self.data = [
            (
                key,
                tuple(
                    value.copy() if isinstance(value, Text) else Text(plain(value))
                    for value in values
                ),
            )
            for key, values in rows
        ]
        if not self._applied:
            return
        self.clear()
        self._add(selected)

    def select(self, key: str) -> bool:
        if key not in {item for item, _ in self.data} or not self.row_count:
            return False
        self.move_cursor(row=self.get_row_index(key))
        return True

    @property
    def selected(self) -> str | None:
        if not self.row_count or not self.is_valid_coordinate(self.cursor_coordinate):
            return None
        return str(self.coordinate_to_cell_key(self.cursor_coordinate).row_key.value)

    def cells(self, key: str) -> tuple[str, ...]:
        """Untruncated values, for details and accessibility checks."""
        return next(
            (tuple(c.plain for c in row) for k, row in self.data if k == key), ()
        )


def fit(value: Text, width: int, ellipsis: str = "…", *, right: bool = False) -> Text:
    """Truncate by terminal cells, so wide characters cannot shift a column."""
    value = value.copy()
    value.plain = value.plain.replace("\n", " ").replace("\t", " ")
    if value.cell_len > width:
        value.truncate(max(0, width - len(ellipsis)))
        value.append(ellipsis[:width])
    if right:
        value.justify = "right"
    return value


def facts(rows: Iterable[tuple[str, object]], muted: str) -> Table:
    """Aligned label/value details whose long values wrap under themselves."""
    grid = Table.grid(padding=(0, 1))
    grid.add_column(width=12, style=muted, no_wrap=True)
    grid.add_column(ratio=1, overflow="fold")
    for label, value in rows:
        grid.add_row(
            label, value if isinstance(value, Text) else Text(plain(value) or "unknown")
        )
    grid.expand = True
    return grid


def say(widget: Static, text: object) -> None:
    """Show guidance, or remove its blank line when there is nothing to say."""
    widget.update(plain(text))
    widget.display = bool(text)


def heading(title: str, summary: str, muted: str) -> Text:
    result = Text()
    result.append(plain(title), style="bold")
    if summary:
        result.append("\n" + plain(summary), style=muted)
    return result


def button(
    label: str, identity: str, variant: str = "default", *, disabled: bool = False
) -> Button:
    return Button(
        label,
        id=identity,
        variant=variant,  # type: ignore[arg-type]
        disabled=disabled,
        compact=True,
    )


def text_input(identity: str, placeholder: str = "", value: str = "") -> Input:
    return Input(value=value, placeholder=placeholder, id=identity, compact=True)


def choice(
    identity: str, options: Sequence[tuple[str, str]], value: str
) -> Select[str]:
    return Select(options, value=value, allow_blank=False, id=identity, compact=True)


class Page(Container):
    """One destination. Pages render application state and never do blocking work."""

    FILTER: ClassVar[str | None] = None  # Input focused by "/".
    HOME: ClassVar[str] = ""  # First useful control when the page is opened.

    def __init__(self, identity: str) -> None:
        super().__init__(id=identity, classes="page")

    @property
    def workbench(self) -> DevSetupApp:
        from .app import DevSetupApp

        assert isinstance(self.app, DevSetupApp)
        return self.app

    def sync(self) -> None:
        """Render current application state."""

    def open_detail(self) -> None:
        if self.screen.has_class("-narrow") or self.screen.has_class("-tiny"):
            self.add_class("-detail")
        detail = self.query(".detail")
        if detail:
            self.call_after_refresh(self._focus_first, detail.first(Widget))

    @staticmethod
    def _focus_first(container: Widget) -> None:
        for widget in container.query("Button, Input, Select, DataTable"):
            if widget.focusable and widget.display and not widget.has_class("back"):
                widget.focus()
                return
        container.focus()

    def close_detail(self) -> bool:
        """Return to the list. False means there was no detail view to leave."""
        focused = self.screen.focused
        inside = focused is not None and any(
            node.has_class("detail") for node in focused.ancestors
        )
        if not inside and not self.has_class("-detail"):
            return False
        self.remove_class("-detail")
        self.focus_home()
        return True

    def focus_home(self) -> None:
        if self.HOME:
            target = self.query(self.HOME)
            if target:
                self.call_after_refresh(target.first(Widget).focus)


class Toggle(Checkbox):
    """A checkbox whose state is readable without color or special glyphs."""

    def render(self) -> Content:
        return Content(f"[{'x' if self.value else ' '}] ") + self._label

    def get_content_width(self, container: Size, viewport: Size) -> int:
        return 4 + self._label.cell_length


class Fold(Collapsible):
    """Collapsible section with plain keyboard-readable markers."""

    def __init__(self, title: str, identity: str) -> None:
        super().__init__(
            title=title, id=identity, collapsed_symbol="+", expanded_symbol="-"
        )


class FlowLayout(HorizontalLayout):
    """Left to right, wrapping to another line when a control does not fit."""

    def arrange(
        self, parent: Widget, children: list[Widget], size: Size, greedy: bool = True
    ) -> ArrangeResult:
        placed = []
        shift = line = 0
        for item in super().arrange(parent, children, size, greedy):
            region = item.region
            if region.right - shift > size.width and region.x > shift:
                shift, line = region.x, line + 1
            placed.append(item._replace(region=region.translate(Offset(-shift, line))))
        return placed


class Row(Horizontal):
    """Action controls that stay reachable at every supported width."""

    FLOW = FlowLayout()

    @property
    def layout(self) -> Layout:
        return self.FLOW


class KeyBar(Static):
    """Available keys in one line; much cheaper to update than a widget per key."""

    ORDER = ("mark_row", "sort_installed", "cancel", "filter", "search", "help")

    def on_mount(self) -> None:
        self.screen.bindings_updated_signal.subscribe(self, self.show_keys)

    def show_keys(self, screen: Screen[object]) -> None:
        if not screen.is_attached:
            return
        shown: dict[str, tuple[int, str, str]] = {}
        for _, binding, enabled, _ in screen.active_bindings.values():
            action = binding.action.removeprefix("app.")
            if binding.show and enabled and action not in shown:
                last = {"refresh": 90, "request_quit": 99}.get(action, 50)
                rank = self.ORDER.index(action) if action in self.ORDER else last
                shown[action] = (rank, binding.key, binding.description)
        keys = [
            (action, key, KEY_NAMES.get(key, key), description)
            for action, (_, key, description) in sorted(
                shown.items(), key=lambda item: item[1]
            )
        ]
        # Help lists every key, so whole hints can give way in a narrow terminal.
        for action in ("refresh", "search", "filter"):
            if sum(len(k[2]) + len(k[3]) + 3 for k in keys) - 2 > self.size.width:
                keys = [k for k in keys if k[0] != action]
        text = Text(no_wrap=True, overflow="crop")
        for _, key, name, description in keys:
            click = Style(meta={"@click": f"app.simulate_key('{key}')"})
            text.append("  " if text else "")
            text.append(name, Style(bold=True) + click)
            text.append(f" {description}", click)
        self.update(text)

    def on_resize(self) -> None:
        self.show_keys(self.screen)


KEY_NAMES = {
    "space": "Space",
    "slash": "/",
    "question_mark": "?",
    "f5": "F5",
    "ctrl+c": "Ctrl+C",
    "ctrl+f": "Ctrl+F",
    "ctrl+q": "Ctrl+Q",
}
