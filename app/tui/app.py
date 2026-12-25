"""Keyboard-first application shell. Blocking services run in cancellable workers."""

from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock
from typing import Any, ClassVar, TypeVar

from rich.text import Text
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import Screen
from textual.scrollbar import ScrollBar, ScrollBarRender
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    ContentSwitcher,
    DataTable,
    Input,
    Label,
    ListItem,
    ListView,
    Select,
    Static,
    TextArea,
)

from application.session import Session
from models.discovery import LivePackage
from models.environment import (
    ConfigPlan,
    Manifest,
    RuntimePlan,
    RuntimeRequest,
    RuntimeResult,
)
from models.errors import ErrorCode
from models.lifecycle import LifecycleRecord
from models.operations import OperationState, ProgressEvent
from models.planning import OperationAction
from package_managers.base import AdapterError
from persistence.store import DesktopSettings, StateError
from services.browse import Toolbox, ToolState, ToolView
from services.desktop import DesktopServices, DesktopSnapshot, UpdateReport
from services.diagnostics import DiagnosticReport, diagnostic_json
from services.discovery import SearchSnapshot
from services.environments import starter_presets
from services.manifests import file_error_message
from services.profiles import DriftReport, RuntimeFacts, compare_profile
from services.records import ExecutionReport, PackageRequest, ReviewedPlan
from system.commands import OutputSnapshot

from .actions import Actions
from .forms import Field, Form, Help, Values
from .pages import GROUPS, LABELS, PAGES, pages
from .pages.explore import Explore
from .presentation import config_review, package_review, runtime_review
from .review import Decision, Review, plain
from .styles import CSS as WORKBENCH_CSS
from .theme import TOKENS, Symbols, Tokens, status, symbols, theme_name, themes
from .widgets import Grid, KeyBar, Page

T = TypeVar("T")

STATE_MARKS = {
    ToolState.INSTALLED: ("ok", "Installed"),
    ToolState.OBSERVED: ("warn", "On PATH"),
    ToolState.AVAILABLE: ("todo", "Available"),
    ToolState.BLOCKED: ("none", "Blocked"),
    ToolState.UNSUPPORTED: ("none", "Not supported"),
}
PHASES = {
    OperationState.QUEUED: ("todo", "Waiting"),
    OperationState.RESOLVING: ("busy", "Checking plan"),
    OperationState.AWAITING_CONSENT: ("busy", "Approved"),
    OperationState.DOWNLOADING: ("busy", "Downloading"),
    OperationState.INSTALLING: ("busy", "Running"),
    OperationState.VERIFYING: ("busy", "Command ended"),
    OperationState.SUCCEEDED: ("ok", "Succeeded"),
    OperationState.FAILED: ("bad", "Failed"),
    OperationState.CANCELLED: ("warn", "Cancelled"),
    OperationState.SKIPPED: ("none", "Skipped"),
}


@dataclass
class OperationRow:
    """Command progress and native verification are deliberately separate."""

    name: str
    action: str
    phase: tuple[str, str] = PHASES[OperationState.QUEUED]
    verification: tuple[str, str] = ("none", "Not started")


@dataclass(frozen=True)
class RuntimeListing:
    manager: str
    runtime: str
    installed: tuple[str, ...]
    available: tuple[str, ...] = ()
    note: str = ""


class AsciiScrollBar(ScrollBarRender):
    """Whole-cell bars need no block-drawing characters."""

    VERTICAL_BARS: ClassVar[list[str]] = [" "] * 8
    HORIZONTAL_BARS: ClassVar[list[str]] = [" "] * 8


class DevSetupApp(App[None]):
    TITLE = "Dev Setup"
    CSS = WORKBENCH_CSS
    AUTO_FOCUS = None  # Pages choose their first useful control.
    HORIZONTAL_BREAKPOINTS = [
        (0, "-micro"),
        (40, "-tiny"),
        (60, "-narrow"),
        (100, "-medium"),
        (120, "-wide"),
    ]
    VERTICAL_BREAKPOINTS = [(0, "-flat"), (12, "-short"), (30, "-tall")]
    BINDINGS = [
        Binding("ctrl+f", "search", "Search"),
        Binding("slash", "filter", "Filter"),
        Binding("f5", "refresh", "Refresh"),
        Binding("ctrl+c", "cancel", "Cancel work", priority=True),
        Binding("question_mark", "help", "Help"),
        Binding("escape", "back", "Back", show=False),
        Binding("ctrl+q", "request_quit", "Quit"),
        *(
            Binding(str(index), f"open_page('{name}')", name, show=False)
            for index, name in enumerate(PAGES, 1)
        ),
    ]

    def __init__(
        self,
        services: DesktopServices,
        *,
        state_path: Path | None = None,
        auto_refresh: bool = True,
    ) -> None:
        self.tokens: Tokens = TOKENS["dark"]
        self.glyphs: Symbols = symbols("auto")
        super().__init__()
        self.actions = Actions(self)
        self.session = Session(services, state_path)
        self.services = services
        self.refresh_on_start = auto_refresh
        for theme in themes():
            self.register_theme(theme)
        self.theme = theme_name("dark")
        self.busy = False
        self.busy_title = ""
        self.reviewing = False
        self.closing = False
        self.cancel_event = Event()
        self.search_events: dict[int, Event] = {}
        self.search_generation = 0
        self.search_timer: Timer | None = None
        self.search_result: SearchSnapshot | None = None
        self.snapshot: DesktopSnapshot | None = None
        self.offers: UpdateReport | None = None
        self.update_marks: set[str] = set()
        self.selection: str | None = None
        self.search_rows: dict[str, str | LivePackage] = {}
        self.cart: OrderedDict[str, PackageRequest] = OrderedDict()
        self.presets = starter_presets()
        self.draft: Manifest | None = None
        self.profile_key = "starter:0"
        self.profile_marks: set[str] = set()
        self.runtime_facts: RuntimeFacts = {}
        self.runtime_listing: RuntimeListing | None = None
        self.operations: OrderedDict[str, OperationRow] = OrderedDict()
        self.recovery_rows: dict[str, LifecycleRecord] = {}
        self.diagnostics: DiagnosticReport | None = None
        self.page_focus: dict[str, Widget] = {}
        self._tools: Toolbox | None = None
        self._reports: dict[str, tuple[Manifest, DriftReport]] = {}
        self._log_lock = Lock()
        self._logs: OrderedDict[tuple[str, str], str] = OrderedDict()
        self._logs_dirty = False
        self._log_names: dict[str, str] = {}
        self._nav_text: dict[str, str] = {}

    # Layout and appearance

    def get_theme_variable_defaults(self) -> dict[str, str]:
        t = TOKENS["dark"]
        return {
            "raised": t.raised,
            "line": t.border,
            "muted": t.muted,
            "cursor": t.cursor,
            "selected": t.selected,
        }

    def compose(self) -> ComposeResult:
        with Horizontal(id="header"):
            yield Static("", id="header-host", markup=False)
            yield Static("", id="header-state", markup=False)
        with Horizontal(id="layout"):
            yield ListView(
                *(
                    ListItem(
                        Label(LABELS.get(name, name), markup=False),
                        id="nav-" + name.lower(),
                        classes="-group" if name in GROUPS else "",
                    )
                    for name in PAGES
                ),
                id="navigation",
            )
            with ContentSwitcher(initial="dashboard", id="pages"):
                yield from pages()
        yield Static(
            "This terminal is too small. Enlarge it to at least 40 by 12, or press Ctrl+Q to quit.",
            id="too-small",
        )
        yield Static("Loading", id="status", markup=False)
        yield KeyBar(id="keys")

    @property
    def ascii_only(self) -> bool:
        return self.glyphs is not symbols("unicode")

    def appearance(self, settings: DesktopSettings) -> None:
        self.tokens = TOKENS[settings.theme]
        self.glyphs = symbols(settings.symbols)
        self.theme = theme_name(settings.theme)
        ScrollBar.renderer = AsciiScrollBar if self.ascii_only else ScrollBarRender
        self.screen.set_class(self.ascii_only, "-ascii")
        for arrow, plain_arrow in (("down", "v"), ("up", "^")):
            for widget in self.query(f".{arrow}-arrow").results(Static):
                shown = {"down": "▼", "up": "▲"}[arrow]
                widget.update(plain_arrow if self.ascii_only else shown)
        self.sync()

    def mark(self, kind: str, label: str) -> Text:
        return status(kind, plain(label), self.tokens, self.glyphs)

    def state(self, view: ToolView) -> Text:
        return self.mark(*STATE_MARKS[view.state])

    def get_system_commands(self, screen: Screen[Any]) -> Iterable[SystemCommand]:
        """Navigation and read-only tasks only; the palette never changes packages."""
        for index, name in enumerate(PAGES, 1):
            yield SystemCommand(
                f"Open {LABELS.get(name, name)}",
                f"Page {index}",
                lambda name=name: self.navigate(name),
            )
        yield SystemCommand(
            "Refresh inventory", "Read installed tools again", self.action_refresh
        )
        yield SystemCommand(
            "Search catalog", "Find a tool in Explore", self.action_search
        )
        yield SystemCommand(
            "Check for upgrades",
            "Read current package manager offers",
            lambda: self._intent("tool-updates"),
        )
        yield SystemCommand(
            "Compare profile",
            "Compare the selected profile with this machine",
            lambda: self._intent("profile-compare"),
        )
        yield SystemCommand("Help", "Keys, words and recovery", self.action_help)
        yield SystemCommand("Quit", "Stop work and close", self.action_request_quit)

    # State shared by pages

    @property
    def tools(self) -> Toolbox:
        if (
            self._tools is None
            or self._tools.snapshot is not self.snapshot
            or self._tools.services is not self.services
        ):
            self._tools = Toolbox(self.services, self.snapshot)
            self._reports.clear()
        return self._tools

    def profiles(self) -> dict[str, Manifest]:
        found = {f"starter:{i}": p for i, p in enumerate(self.presets)}
        found |= {f"saved:{p.name}": p for p in self.session.profiles}
        if self.draft is not None:
            found["draft:"] = self.draft
        return found

    def _report(self, key: str, manifest: Manifest) -> DriftReport:
        tools = self.tools
        cached = self._reports.get(key)
        if cached is None or cached[0] is not manifest:
            cached = (manifest, compare_profile(manifest, tools, self.runtime_facts))
            self._reports[key] = cached
        return cached[1]

    def profile_reports(self) -> tuple[tuple[str, DriftReport], ...]:
        return tuple((k, self._report(k, m)) for k, m in self.profiles().items())

    @property
    def manifest(self) -> Manifest:
        return self.profiles().get(self.profile_key, self.presets[0])

    @property
    def drift(self) -> DriftReport:
        return self._report(self.profile_key, self.manifest)

    def select_profile(self, key: str) -> None:
        if key not in self.profiles():
            key = "starter:0"
        if key != self.profile_key:
            self.profile_key = key
            self.profile_marks.clear()

    def set_runtime_facts(self, facts: RuntimeFacts) -> None:
        self.runtime_facts = facts
        self._reports.clear()

    def sync(self, *names: str) -> None:
        """Render changed application state. No names renders every page."""
        if not self.is_running or self.closing:
            return
        for page in self.query(Page):
            if not names or page.id in {name.lower() for name in names}:
                page.sync()
        self._chrome()

    def _chrome(self) -> None:
        host = self.services.host
        page = self.current_page
        label = LABELS.get(page, page)
        self.query_one("#header-host", Static).update(
            plain(f"DEV SETUP | {host.os.value} {host.architecture.value} | {label}")
        )
        if self.busy:
            state: Text = self.mark("busy", self.busy_title)
        elif self.snapshot is None:
            state = self.mark("unknown", "Not scanned")
        else:
            when = self.snapshot.collected_at.astimezone().strftime("%H:%M")
            failed = [
                name
                for name, error in self.snapshot.inventory.errors
                if error.code != ErrorCode.MISSING_BACKEND
            ]
            state = (
                self.mark("warn", f"Partly read {when}")
                if failed
                else self.mark("ok", f"Read {when}")
            )
        self.query_one("#header-state", Static).update(state)
        counts = {
            "Queue": len(self.cart),
            "Updates": len(self.offers.candidates) if self.offers else 0,
        }
        for name in PAGES:
            item = self.query_one("#nav-" + name.lower(), ListItem)
            item.set_class(name == page, "-current")
            text = LABELS.get(name, name)
            if counts.get(name):
                text += f" {counts[name]}"
            if name == "Queue" and self.recovery_rows:
                text += f" {self.glyphs.warn}"
            if self._nav_text.get(name) != text:
                self._nav_text[name] = text
                item.query_one(Label).update(text)
        self.refresh_bindings()

    def status(self, value: object, *, error: bool = False) -> None:
        widget = self.query_one("#status", Static)
        widget.update(plain(value))
        widget.set_class(error, "-error")

    # Navigation and focus

    def on_resize(self) -> None:
        """Keep a focused detail visible when a narrow layout hides its pane."""
        focused = self.screen_stack[0].focused if self.screen_stack else None
        if focused is not None and any(
            n.has_class("detail") for n in focused.ancestors
        ):
            for node in focused.ancestors:
                if isinstance(node, Page):
                    node.add_class("-detail")

    @property
    def current_page(self) -> str:
        current = self.query_one("#pages", ContentSwitcher).current
        return next((name for name in PAGES if name.lower() == current), PAGES[0])

    @property
    def page(self) -> Page:
        return self.query_one("#" + self.current_page.lower(), Page)

    def navigate(self, name: str, *, focus: bool = True) -> None:
        name = next(page for page in PAGES if page.lower() == name.lower())
        previous = self.current_page
        base = self.screen_stack[0]
        if base.focused is not None and base.focused in self.page.query("*"):
            self.page_focus[previous] = base.focused
        self.query_one("#pages", ContentSwitcher).current = name.lower()
        self.query_one("#navigation", ListView).index = PAGES.index(name)
        self._chrome()
        if focus:
            self.call_after_refresh(self._restore_focus, name)
        if (
            name in {"Dashboard", "Installed", "Updates"}
            and self.refresh_on_start
            and self.snapshot is None
            and not self.busy
        ):
            self.action_refresh()

    def _restore_focus(self, name: str) -> None:
        if name != self.current_page or self.closing:
            return
        target = self.page_focus.get(name)
        if target is not None and target.is_attached and target.focusable:
            self.screen_stack[0].set_focus(target)
        elif not self.reviewing:
            self.page.focus_home()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "navigation" and event.list_view.index is not None:
            self.navigate(PAGES[event.list_view.index])

    def action_open_page(self, name: str) -> None:
        self.navigate(name)

    async def action_back(self) -> None:
        if self.page.close_detail():
            return
        filters = self.query_one("#explore-filters")
        if self.current_page == "Explore" and filters.has_class("-open"):
            filters.remove_class("-open")
            self.page.focus_home()
            return
        navigation = self.query_one("#navigation", ListView)
        if navigation.display:
            navigation.focus()

    def action_filter(self) -> None:
        if self.page.FILTER:
            self.page.remove_class("-detail")
            self.call_after_refresh(self.query_one(self.page.FILTER).focus)

    def action_search(self) -> None:
        self.navigate("Explore", focus=False)
        self.page.remove_class("-detail")
        self.query_one("#search", Input).focus()

    def action_help(self) -> None:
        if not isinstance(self.screen, Help):
            host = self.services.host
            catalog = self.services.catalog.packages
            self.push_screen(
                Help(
                    f"  {host.os.value} {host.distribution or ''} {host.architecture.value}\n"
                    f"  {len(catalog)} catalog tools. Nothing is uploaded.\n"
                )
            )

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "cancel":
            return self.busy or bool(self.search_events)
        if len(self.screen_stack) > 1 and action not in {"cancel", "request_quit"}:
            # Page shortcuts must not act behind a review or form.
            return action not in {
                "back",
                "filter",
                "help",
                "mark_row",
                "open_page",
                "refresh",
                "search",
                "sort_installed",
            }
        if action == "filter":
            return self.is_running and self.page.FILTER is not None
        return True

    def action_mark_row(self) -> None:
        self._try(self.actions.mark_row)

    def action_sort_installed(self) -> None:
        select = self.query_one("#installed-sort", Select)
        order = ("name", "source", "status")
        select.value = order[(order.index(str(select.value)) + 1) % len(order)]

    # Startup, background work and shutdown

    def on_mount(self) -> None:
        self.appearance(DesktopSettings())
        backends = sorted(
            {
                s.backend
                for package in self.services.catalog.packages
                for s in package.install_specs
            }
        )
        self.query_one("#source-filter", Select).set_options(
            [("All sources", "all"), *((b, b) for b in backends)]
        )
        self.query_one("#source-filter", Select).value = "all"
        self._render_search(self.services.discovery.initial("", enabled=False))
        self.set_interval(0.15, self._drain_logs)
        self.run_job(
            "Open saved state", lambda cancel: self.session.open(), self._opened
        )

    def _opened(self, value: object) -> None:
        managers = self.session.runtime_availability
        if managers:
            self.query_one("#runtime-manager", Select).value = next(
                (m.backend for m in managers if m.available), managers[0].backend
            )
        settings = self.session.settings
        self.query_one("#theme-choice", Select).value = settings.theme
        self.query_one("#symbols-choice", Select).value = settings.symbols
        self.query_one("#live-search", Checkbox).value = settings.live_search
        self.query_one("#search-delay", Input).value = str(settings.search_delay_ms)
        self._recovery()
        self.appearance(settings)
        self.status(self.session.warning or "Ready. Press ? for help.")
        self._keep_focus()
        if (
            self.current_page in {"Dashboard", "Installed", "Updates"}
            and self.refresh_on_start
        ):
            self.action_refresh()

    def run_job(
        self,
        title: str,
        task: Callable[[Event], T],
        done: Callable[[T], object] | None = None,
    ) -> bool:
        if self.busy or self.reviewing or self.closing:
            self.notify("Finish or cancel the current task first.", severity="warning")
            return False
        for event in self.search_events.values():
            event.set()
        self.busy = True
        self.busy_title = title
        self.cancel_event = Event()
        self.status(title + self.glyphs.ellipsis)
        self.sync("Queue")

        def worker() -> None:
            value: Any = None
            failure = ""
            try:
                if self.cancel_event.is_set():
                    raise AdapterError(
                        ErrorCode.CANCELLED, "Cancelled before starting work."
                    )
                value = task(self.cancel_event)
            except AdapterError as error:
                failure = error.error.message
            except (StateError, ValueError) as error:
                failure = str(error)
            except OSError as error:
                failure = file_error_message(error)
            except Exception:
                failure = "The task could not be completed. Inspect native state before retrying; partial changes may remain."
            self.session.sync_records()
            self.call_from_thread(self._finished, title, value, failure, done)

        self.run_worker(worker, thread=True, group="operations", exit_on_error=False)
        return True

    def _finished(
        self, title: str, value: Any, failure: str, done: Callable[[Any], object] | None
    ) -> None:
        self.busy = False
        self._drain_logs()
        self.status(
            failure or self.session.warning or title + " completed",
            error=bool(failure),
        )
        self._recovery()
        if failure:
            self.notify(plain(failure), severity="error", timeout=10)
        elif done and not self.closing:
            done(value)
        self.sync()
        self._keep_focus()
        self._maybe_quit()

    def _keep_focus(self) -> None:
        """Controls can disable themselves after a task; never strand the keyboard."""
        if not self.closing and not self.reviewing and self.is_running:
            focused = self.screen_stack[0].focused
            if focused is None or not focused.focusable:
                self.page.focus_home()

    def action_cancel(self) -> None:
        self.cancel_event.set()
        for event in self.search_events.values():
            event.set()
        if self.busy:
            self.status(
                "Stopping. Waiting for native work to end; partial changes may remain."
            )

    def action_request_quit(self) -> None:
        if self.closing:
            return
        self.closing = True
        if self.search_timer:
            self.search_timer.stop()
        self.action_cancel()
        self._maybe_quit()

    async def action_quit(self) -> None:
        self.action_request_quit()

    def _maybe_quit(self) -> None:
        if self.closing and not self.busy and not self.search_events:
            self.session.close()
            self.exit()

    def on_unmount(self) -> None:
        self.cancel_event.set()
        for event in self.search_events.values():
            event.set()
        self.session.close()

    def action_refresh(self) -> None:
        self.run_job("Refresh inventory", self.services.refresh, self._refreshed)

    def _refreshed(self, value: object) -> None:
        if isinstance(value, DesktopSnapshot):
            self.snapshot = value
            self.offers = None
            self.update_marks.clear()

    # Catalog search

    def on_input_changed(self, event: Input.Changed) -> None:
        if self.closing:
            return
        if event.input.id == "search":
            if self.search_timer:
                self.search_timer.stop()
            for cancel in self.search_events.values():
                cancel.set()
            self.search_generation += 1
            self.search_timer = self.set_timer(
                self.session.settings.search_delay_ms / 1000, self._search
            )
        elif event.input.id == "installed-filter":
            self.sync("Installed")
        elif event.input.id == "history-filter":
            self.sync("History")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id in {"search", "installed-filter", "history-filter"}:
            self.page.focus_home()

    def _search(self) -> None:
        if self.closing:
            return
        query = self.query_one("#search", Input).value
        category = self.query_one("#category", Select).value
        category = str(category) if category != "all" else None
        initial = self.services.discovery.initial(
            query, category=category, enabled=False
        )
        self._render_search(initial)
        if self.busy or not self.session.settings.live_search or not query.strip():
            return
        self.search_generation += 1
        generation = self.search_generation
        cancel = Event()
        self.search_events[generation] = cancel
        self.query_one("#search-status", Static).update(
            f"{len(self.search_rows)} results. Searching package managers{self.glyphs.ellipsis}"
        )
        self.refresh_bindings()

        def worker() -> None:
            try:
                result = self.services.discovery.search(
                    query,
                    category=category,
                    cancel=cancel,
                    observe=lambda snapshot: self.call_from_thread(
                        self._search_partial, generation, snapshot
                    ),
                )
            except Exception:
                result = initial
            self.call_from_thread(self._search_finished, generation, result)

        self.run_worker(worker, thread=True, group="search", exit_on_error=False)

    def _search_partial(self, generation: int, result: SearchSnapshot) -> None:
        if generation == self.search_generation and not self.closing:
            self._render_search(result)

    def _search_finished(self, generation: int, result: SearchSnapshot) -> None:
        self.search_events.pop(generation, None)
        if generation == self.search_generation and not self.closing:
            self._render_search(result)
        self.refresh_bindings()
        self._maybe_quit()

    def _render_search(self, result: SearchSnapshot) -> None:
        self.search_result = result
        self.query_one(Explore).sync()

    def show_tool(self, package_id: str) -> None:
        """Open one catalog tool with filters that cannot hide it."""
        self.navigate("Explore")
        self._reset_filters()
        self._render_search(self.services.discovery.initial("", enabled=False))
        self.query_one("#catalog", Grid).select("p-" + package_id)

    def _reset_filters(self) -> None:
        for identity, value in (
            ("category", "all"),
            ("source-filter", "all"),
            ("state-filter", "all"),
            ("sort", "relevance"),
        ):
            self.query_one("#" + identity, Select).value = value
        self.query_one("#search", Input).value = ""

    # Table and control events

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        table = event.data_table
        key = str(event.row_key.value)
        if self.closing:
            return
        # Queued events can describe a row that is no longer selected.
        if not isinstance(table, Grid) or table.selected != key:
            return
        if table.id == "catalog":
            self.query_one(Explore).select_row(key)
        elif table.id == "profiles":
            if key != self.profile_key:
                self.select_profile(key)
                self.sync("Dashboard", "Presets")
        elif table.id in {
            "installed-table",
            "history-table",
            "managers",
            "profile-items",
        }:
            self.actions.row_changed(table.id)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.data_table.id and not self.closing:
            self._try(
                lambda: self.actions.open_row(
                    str(event.data_table.id), str(event.row_key.value)
                )
            )

    def on_select_changed(self, event: Select.Changed) -> None:
        if (
            self.closing
            or not event.select.is_attached
            or event.value != event.select.value
        ):
            return
        identity = event.select.id
        if identity == "category":
            for cancel in self.search_events.values():
                cancel.set()
            self.search_generation += 1
            self._search()
        elif identity in {"source-filter", "state-filter", "sort"}:
            self.sync("Explore")
        elif identity == "source":
            self.query_one(Explore).details()
        elif identity == "installed-sort":
            self.sync("Installed")
        elif identity in {"history-outcome", "history-backend", "history-date"}:
            self.sync("History")
        elif identity == "runtime-manager":
            manager = self.session.runtimes.adapters.get(str(event.value))
            name = self.query_one("#runtime-name", Input)
            if manager and name.value not in manager.runtimes:
                name.value = manager.runtimes[0]
            self.sync("Runtimes")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self._intent(event.button.id or "")

    def _intent(self, action: str) -> None:
        if (self.busy or self.reviewing) and action not in Actions.WHILE_BUSY:
            self.notify("Finish or cancel the current task first.", severity="warning")
            return
        self._try(lambda: self.actions.handle(action))

    def _try(self, task: Callable[[], object]) -> None:
        try:
            task()
        except (ValueError, IndexError) as error:
            self.notify(plain(error), severity="error")

    # Reviews and execution

    def preview(
        self,
        requests: tuple[PackageRequest, ...],
        *,
        direct_install: bool = False,
        from_queue: bool = False,
    ) -> None:
        if not requests:
            self.notify("Add packages to the queue first.", severity="warning")
            return
        observations = self.snapshot.inventory.detections if self.snapshot else ()
        requested = frozenset(request.package_id for request in requests)
        self.run_job(
            "Resolve plan",
            lambda cancel: self.services.planner.preview(
                requests, cancel=cancel, observations=observations
            ),
            lambda plan: self._package_plan(
                plan,
                direct_install=direct_install,
                from_queue=from_queue,
                requested=requested,
            ),
        )

    def _show_review(
        self,
        title: str,
        body: str,
        apply: Callable[[Decision], object],
        *,
        ready: bool = True,
        elevation: bool = False,
        install_button: bool = False,
        approve_label: str | None = None,
        danger: bool = False,
        display_only: bool = False,
    ) -> None:
        self.reviewing = True

        def decided(decision: Decision | None) -> None:
            self.reviewing = False
            if decision and not self.closing:
                apply(decision)
            self._keep_focus()

        self.push_screen(
            Review(
                title,
                body,
                ready=ready,
                elevation=elevation,
                install_button=install_button,
                approve_label=approve_label,
                danger=danger,
                display_only=display_only,
            ),
            decided,
        )

    def show_form(
        self,
        title: str,
        fields: tuple[Field, ...],
        submit: str,
        apply: Callable[[Values], object],
        check: Callable[[Values], object] | None = None,
    ) -> None:
        self.reviewing = True

        def decided(values: Values | None) -> None:
            self.reviewing = False
            if values is not None and not self.closing:
                self._try(lambda: apply(values))
            self._keep_focus()

        self.push_screen(Form(title, fields, submit, check), decided)

    def _package_plan(
        self,
        value: object,
        *,
        direct_install: bool = False,
        from_queue: bool = False,
        requested: frozenset[str] | None = None,
    ) -> None:
        if not isinstance(value, ReviewedPlan):
            return
        text, elevation = package_review(value, requested)
        items = value.plan.items
        actions = {item.action for item in items if not item.skip_reason}
        label = {
            OperationAction.INSTALL: "Install",
            OperationAction.UPGRADE: "Upgrade",
            OperationAction.UNINSTALL: "Remove",
            OperationAction.VERIFY: "Verify",
        }
        title = "Review plan"
        single = next(iter(actions)) if len(actions) == 1 else None
        if single and len(items) == 1:
            title = f"{label[single]} {self.tool_name(items[0].package_id)}"
        if direct_install and items:
            package = self.services.catalog.get(items[-1].package_id)
            name = package.name if package else items[-1].package_id
            title = f"Install {name}"
            if value.plan.ready and all(item.skip_reason for item in items):
                self.notify(f"{name} is already installed.")
                return
        self._show_review(
            title,
            text,
            lambda decision: self._execute(value, decision, from_queue=from_queue),
            ready=value.plan.ready,
            elevation=elevation,
            approve_label=label[single] if single else "Approve changes",
            danger=OperationAction.UNINSTALL in actions,
        )

    def tool_name(self, package_id: str) -> str:
        package = self.services.catalog.get(package_id)
        return package.name if package else package_id

    def _execute(
        self, plan: ReviewedPlan, decision: Decision, *, from_queue: bool = False
    ) -> None:
        self.operations = OrderedDict(
            (
                item.package_id,
                OperationRow(self.tool_name(item.package_id), item.action.value),
            )
            for item in plan.plan.items
        )
        with self._log_lock:
            self._logs.clear()
            self._logs_dirty = True
        self.navigate("Queue")
        self.run_job(
            "Run approved plan",
            lambda cancel: self.session.execute(
                plan,
                elevation=decision.elevation,
                cancel=cancel,
                observe=lambda event: self.call_from_thread(self._progress, event),
                logs=self._output,
            ),
            lambda report: self._executed(report, from_queue=from_queue),
        )

    def _progress(self, event: ProgressEvent) -> None:
        self._log_names[event.operation_id] = self.tool_name(event.package_id)
        row = self.operations.get(event.package_id)
        if row is not None:
            row.phase = PHASES[event.state]
            if event.state == OperationState.VERIFYING:
                row.verification = ("busy", "Checking")
        percent = f" {event.percent:.0f}%" if event.percent is not None else ""
        self.query_one("#operation-status", Static).update(
            plain(f"{self.tool_name(event.package_id)}: {event.message}{percent}")
        )
        self.sync("Queue")

    def _output(self, operation_id: str, output: OutputSnapshot) -> None:
        with self._log_lock:
            self._logs[(operation_id, output.stream)] = plain(output.text[-65536:])
            self._logs.move_to_end((operation_id, output.stream))
            while len(self._logs) > 32:
                self._logs.popitem(last=False)
            self._logs_dirty = True

    def _drain_logs(self) -> None:
        with self._log_lock:
            if not self._logs_dirty:
                return
            text = "\n\n".join(
                f"{self._log_names.get(key[0], key[0])} / {key[1]}\n{value}"
                for key, value in self._logs.items()
            )[-65536:]
            self._logs_dirty = False
        logs = self.query_one("#logs", TextArea)
        logs.load_text(text)
        logs.scroll_end(animate=False)

    def _executed(self, value: object, *, from_queue: bool) -> None:
        outcome = ""
        if isinstance(value, ExecutionReport):
            evidence = {r.operation_id: r.verification for r in value.lifecycle}
            messages = []
            for operation in value.operations:
                row = self.operations.get(operation.item.package_id)
                verified = evidence.get(operation.id, "")
                if row is not None:
                    row.phase = PHASES[operation.state]
                    if operation.state == OperationState.SUCCEEDED or (
                        verified == "verified"
                    ):
                        row.verification = ("ok", "Verified")
                    elif verified == "failed":
                        row.verification = ("bad", "Did not match")
                    elif operation.state == OperationState.SKIPPED:
                        row.verification = ("none", "Not needed")
                    else:
                        row.verification = ("unknown", "Unknown")
                if operation.result:
                    messages.append(
                        f"{self.tool_name(operation.item.package_id)}: {operation.result.message}"
                    )
            self.query_one("#operation-status", Static).update(
                plain("\n".join(messages))
            )
            outcome = "Plan result: " + value.outcome.value.replace("_", " ")
            outcome = "; ".join((outcome, *value.persistence_errors))
            self.status(outcome)
            if from_queue:
                for operation in value.operations:
                    if operation.state == OperationState.SUCCEEDED or (
                        operation.state == OperationState.SKIPPED
                        and operation.item.skip_reason
                    ):
                        self.cart.pop(operation.item.package_id, None)

        def refreshed(snapshot: DesktopSnapshot) -> None:
            self._refreshed(snapshot)
            if outcome:
                self.status(outcome)  # Keep the result visible after the re-read.

        if not self.closing:
            self.run_job("Refresh inventory", self.services.refresh, refreshed)

    def _recovery(self) -> None:
        try:
            records = self.session.records()
        except Exception:
            records = ()
        self.recovery_rows = {r.operation_id: r for r in records if r.needs_recovery}

    def _selected(self, identity: str) -> str | None:
        return self.query_one("#" + identity, Grid).selected

    # Runtimes, project files and diagnostics

    def _runtime_request(self) -> RuntimeRequest:
        return RuntimeRequest(
            str(self.query_one("#runtime-manager", Select).value),
            self.query_one("#runtime-name", Input).value.strip(),
            self.query_one("#runtime-version", Input).value.strip(),
        )

    def _runtime_plan(self, plan: object) -> None:
        if isinstance(plan, RuntimePlan):
            self._show_review(
                f"Install {plan.request.runtime} {plan.request.version}",
                runtime_review(plan),
                lambda decision: self.run_job(
                    "Install approved runtime",
                    lambda cancel: self.session.runtime_execute(
                        plan,
                        cancel,
                        observe=lambda snapshot: self._output("runtime", snapshot),
                    ),
                    self._runtime_result,
                ),
                approve_label="Install runtime",
            )

    def _runtime_result(self, result: RuntimeResult) -> None:
        message = f"{result.state.value}: {result.message}"
        self.runtime_listing = None
        self.set_runtime_facts({})
        self.status("; ".join((message, *result.persistence_errors)))
        self.query_one("#operation-status", Static).update(plain(message))

    def _config_plan(self, plan: object) -> None:
        if isinstance(plan, ConfigPlan):
            self._show_review(
                "Review project file",
                config_review(plan),
                lambda decision: self.run_job(
                    "Write approved project file",
                    lambda cancel: self.session.files.apply_config(
                        plan, confirmed=True, cancel=cancel
                    ),
                ),
                approve_label="Write file",
            )

    def _updates(self, value: object) -> None:
        if isinstance(value, UpdateReport):
            self.offers = value

    def _diagnostics(self, value: DiagnosticReport) -> None:
        self.diagnostics = value
        self.query_one("#support-details", TextArea).load_text(diagnostic_json(value))
