"""Curated and live discovery beside capability-aware package details."""

import hashlib

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, Select, Static

from app.text import plain
from models.discovery import LivePackage
from models.planning import OperationAction
from models.specs import InstallSpec
from services.browse import ToolState, ToolView, filter_views
from services.catalog.schema import CATEGORIES

from ..widgets import (
    Column,
    Fold,
    Grid,
    Page,
    Row,
    button,
    choice,
    facts,
    heading,
    say,
    text_input,
)

ANY_VERSION = "Exact version, or empty for the current offer"


class Explore(Page):
    FILTER = "#search"
    HOME = "#catalog"
    BINDINGS = [Binding("space", "app.mark_row", "Queue tool")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="browse-only", id="explore-tools"):
            with Horizontal(classes="bar"):
                yield text_input("search", "Search tools, tags or package IDs")
                yield button("Filters", "toggle-filters")
            with Horizontal(id="explore-filters", classes="bar gap"):
                yield choice(
                    "category",
                    [("All categories", "all"), *((c, c) for c in sorted(CATEGORIES))],
                    "all",
                )
                yield choice(
                    "source-filter",
                    [("All sources", "all")],
                    "all",
                )
                yield choice(
                    "state-filter",
                    [
                        ("Any status", "all"),
                        ("Installed", ToolState.INSTALLED.value),
                        ("Available", ToolState.AVAILABLE.value),
                        ("Blocked", ToolState.BLOCKED.value),
                        ("Not for this system", ToolState.UNSUPPORTED.value),
                        ("Live results", "live"),
                    ],
                    "all",
                )
                yield choice(
                    "sort",
                    [
                        ("Sort: relevance", "relevance"),
                        ("Sort: name", "name"),
                        ("Sort: status", "status"),
                    ],
                    "relevance",
                )
                yield button("Reset", "reset-filters")
        with Horizontal(classes="split"):
            with Vertical(classes="main"):
                yield Grid(
                    "catalog",
                    Column("", 1),
                    Column("Name"),
                    Column("Version", 11, optional=True),
                    Column("Status", 15),
                )
                yield Static("", id="search-status", classes="note", markup=False)
            with VerticalScroll(classes="detail"):
                yield button("Back to results", "back").add_class("back")
                yield Static("Select a tool to see its details.", id="tool-heading")
                with Row(classes="actions", id="install-actions"):
                    yield button("Review install", "install-now", "primary")
                    yield button("Queue install", "add-install")
                with Row(classes="actions", id="installed-actions"):
                    yield button("Verify", "verify")
                    yield button("Upgrade", "add-upgrade")
                    yield button("Remove", "add-uninstall", "warning")
                yield Static("", id="action-reason", classes="reason gap", markup=False)
                yield Static("", id="details", classes="gap")
                with Fold("Source and version", "advanced-tools"):
                    with Horizontal(classes="field"):
                        yield Label("Source")
                        yield choice("source", [("Choose a tool", "none")], "none")
                    with Horizontal(classes="field"):
                        yield Label("Version")
                        yield text_input("package-version", ANY_VERSION)
                    with Horizontal(classes="field"):
                        yield Label("Inspect")
                        yield choice(
                            "inspect-action",
                            [
                                ("Installation", "install"),
                                ("Upgrade", "upgrade"),
                                ("Removal", "uninstall"),
                            ],
                            "install",
                        )
                    with Row(classes="actions"):
                        yield button(
                            "Inspect native transaction", "inspect-transaction"
                        )

    blocked: str = ""

    def _filter(self, identity: str) -> str:
        return str(self.query_one("#" + identity, Select).value)

    def sync(self) -> None:
        app = self.workbench
        result = app.search_result
        if result is None:
            return
        state, source = self._filter("state-filter"), self._filter("source-filter")
        rows: list[tuple[str, tuple[object, ...]]] = []
        found: dict[str, str | LivePackage] = {}
        views = filter_views(
            (app.tools.view(match.package) for match in result.curated),
            state=state,
            backend=source,
            sort=self._filter("sort"),
        )
        for view in views if state != "live" else ():
            key = "p-" + view.package.id
            found[key] = view.package.id
            rows.append(
                (
                    key,
                    (
                        app.glyphs.marked if view.package.id in app.cart else "",
                        view.package.name,
                        view.version or app.glyphs.none,
                        app.state(view),
                    ),
                )
            )
        for live in result.live if state in {"all", "live"} else ():
            if source not in {"all", live.backend}:
                continue
            key = "l-" + hashlib.sha256(repr(live.key).encode()).hexdigest()
            found[key] = live
            rows.append(
                (
                    key,
                    (
                        "",
                        live.name,
                        app.glyphs.none,
                        app.mark("unknown", "Browse only"),
                    ),
                )
            )
        app.search_rows = found
        table = self.query_one("#catalog", Grid)
        table.fill(rows)
        failed = [
            f"{s.provider_id}: {s.state.value.replace('_', ' ')}"
            for s in result.providers
            if s.state.value in {"unavailable", "failed", "cancelled", "timeout"}
        ]
        text = f"{len(rows)} results" if rows else "No tools match. Reset the filters."
        self.query_one("#search-status", Static).update(
            plain("; ".join((text, *failed)))
        )
        if table.selected is None:
            app.selection = None
            self.details()
        elif table.selected == "p-" + (app.selection or ""):
            self.details()

    def select_row(self, key: str) -> None:
        app = self.workbench
        item = app.search_rows.get(key)
        if isinstance(item, str) and item == app.selection:
            return
        self.query_one("#package-version", Input).value = ""
        app.selection = item if isinstance(item, str) else None
        package = app.services.catalog.get(app.selection) if app.selection else None
        if package is not None:
            view = app.tools.view(package)
            source = self.query_one("#source", Select)
            source.set_options(
                [
                    (f"{s.support.os.value} / {s.backend} / {s.native_id}", str(i))
                    for i, s in enumerate(package.install_specs)
                ]
            )
            source.value = str(
                next(
                    (i for i, s in enumerate(package.install_specs) if s is view.spec),
                    0,
                )
            )
        self.details()

    def spec(self) -> InstallSpec | None:
        app = self.workbench
        package = app.services.catalog.get(app.selection) if app.selection else None
        chosen = self.query_one("#source", Select).value
        if package is None or not isinstance(chosen, str) or not chosen.isdigit():
            return None
        return (
            package.install_specs[int(chosen)]
            if int(chosen) < len(package.install_specs)
            else None
        )

    def details(self) -> None:
        app = self.workbench
        package = app.services.catalog.get(app.selection) if app.selection else None
        self.query_one("#advanced-tools").set_class(package is None, "hidden")
        if package is None:
            self._live_details()
            return
        view, spec = app.tools.view(package), self.spec()
        self.query_one("#tool-heading", Static).update(
            heading(package.name, package.summary, app.tokens.muted)
        )
        rows: list[tuple[str, object]] = [("Status", app.state(view))]
        if view.versions:
            rows.append(("Installed", view.version))
        if spec is not None:
            download = (
                f"{spec.estimated_size_bytes / 1_000_000:.0f} MB"
                if spec.estimated_size_bytes
                else "not reported"
            )
            rows += [
                ("Source", f"{spec.backend} / {spec.source.id}"),
                ("Package ID", spec.native_id),
                ("Privileges", spec.privilege.value.replace("_", " ")),
                ("Download", download),
                (
                    "Restart",
                    "may be needed" if spec.restart_required else "not declared",
                ),
            ]
        rows += [
            (
                "Requires",
                ", ".join(d.package_id for d in package.dependencies)
                or "none declared",
            ),
            ("Category", package.category),
            ("Vendor", package.vendor or "unknown"),
            ("License", package.license or "unknown"),
            ("Website", package.homepage),
            ("Docs", package.documentation or "not supplied"),
        ]
        if spec is not None:
            rows += [("Note", note) for note in spec.notes]
        self.query_one("#details", Static).update(facts(rows, app.tokens.muted))
        self._buttons(view, spec)

    def _live_details(self) -> None:
        app = self.workbench
        item = app.search_rows.get(self.query_one("#catalog", Grid).selected or "")
        self.query_one("#install-actions").display = False
        self.query_one("#installed-actions").display = False
        self.blocked = ""
        title: object = "Select a tool to see its details."
        rows: list[tuple[str, object]] = []
        if isinstance(item, LivePackage):
            self.blocked = "Browse only. No reviewed installation mapping exists."
            title = heading(item.name, item.summary, app.tokens.muted)
            rows = [
                ("Origin", "Live search result"),
                ("Source", f"{item.backend} / {item.source_id}"),
                ("Package ID", item.native_id),
                *(("Note", caveat) for caveat in item.caveats),
            ]
        self.query_one("#tool-heading", Static).update(title)  # type: ignore[arg-type]
        self.query_one("#details", Static).update(facts(rows, app.tokens.muted))
        say(self.query_one("#action-reason", Static), self.blocked)

    def _buttons(self, view: ToolView, spec: InstallSpec | None) -> None:
        """Offer only actions that fit the tool, and explain disabled ones."""
        app = self.workbench
        native = view.state == ToolState.INSTALLED
        unknown = app.snapshot is None
        reasons: dict[str, None] = {}
        self.query_one("#install-actions").display = unknown or not native
        self.query_one("#installed-actions").display = unknown or native
        for identity, action in ACTIONS.items():
            wanted = action == OperationAction.INSTALL
            button = self.query_one("#" + identity, Button)
            shown = unknown or wanted != native
            reason = (
                app.tools.reason(spec, action) if spec else "No source is selected."
            )
            button.disabled = reason is not None
            if reason and shown:
                reasons[reason] = None
        if view.state == ToolState.OBSERVED:
            reasons[view.reason] = None
        self.blocked = " ".join(reasons)
        say(self.query_one("#action-reason", Static), "\n".join(reasons))


ACTIONS = {
    "install-now": OperationAction.INSTALL,
    "add-install": OperationAction.INSTALL,
    "verify": OperationAction.VERIFY,
    "add-upgrade": OperationAction.UPGRADE,
    "add-uninstall": OperationAction.UNINSTALL,
}
