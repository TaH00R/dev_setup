"""Exact language runtimes, and separately reviewed project files."""

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Label, Select, Static

from ..widgets import Column, Grid, Page, Row, button, choice, say, text_input


class Runtimes(Page):
    HOME = "#runtime-manager"

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="scroll", can_focus=False):
            with Horizontal(classes="columns"):
                with Vertical(classes="column"):
                    yield Static("Runtime", classes="title first")
                    with Horizontal(classes="field"):
                        yield Label("Manager")
                        yield choice(
                            "runtime-manager",
                            [(v, v) for v in ("mise", "uv", "rustup")],
                            "mise",
                        )
                    with Horizontal(classes="field"):
                        yield Label("Runtime")
                        yield text_input(
                            "runtime-name", "python, node, go or rust", "python"
                        )
                    with Horizontal(classes="field"):
                        yield Label("Exact version")
                        yield text_input("runtime-version", "For example 3.14.0")
                    yield Static("", id="runtime-note", classes="note", markup=False)
                    with Row(classes="actions"):
                        yield button("Review install", "runtime-preview", "primary")
                        yield button("Add to profile", "runtime-add")
                    yield Static("Versions", classes="title")
                    with Horizontal(classes="bar"):
                        yield button("List versions", "runtime-list")
                    yield Grid(
                        "runtime-versions", Column("Version"), Column("Status", 14)
                    )
                    yield Static("", id="runtime-empty", classes="note", markup=False)
                with Vertical(classes="column"):
                    yield Static("Project files", classes="title first")
                    yield Static(
                        "Each file is previewed before it is written. PATH and shell files are never changed.",
                        classes="note",
                        markup=False,
                    )
                    with Horizontal(classes="field"):
                        yield Label("Project folder")
                        yield text_input("project-path", "Existing folder path")
                    with Horizontal(classes="field gap"):
                        yield Label("Version file")
                        yield choice(
                            "config-kind",
                            [
                                (".python-version", "python"),
                                ("rust-toolchain.toml", "rust"),
                                ("mise.toml: python", "mise-python"),
                                ("mise.toml: node", "mise-node"),
                            ],
                            "python",
                        )
                    with Horizontal(classes="field"):
                        yield Label("Version")
                        yield text_input("config-version", "Exact version")
                    with Row(classes="actions"):
                        yield button("Review file", "config-preview")
                        yield button("Add to profile", "config-add")
                    with Horizontal(classes="field gap"):
                        yield Label("Path setting")
                        yield choice(
                            "env-name",
                            [
                                (v, v)
                                for v in (
                                    "JAVA_HOME",
                                    "PYTHONPATH",
                                    "GOPATH",
                                    "CARGO_HOME",
                                )
                            ],
                            "JAVA_HOME",
                        )
                    with Horizontal(classes="field"):
                        yield Label("Project path")
                        yield text_input("env-path", "For example tools/java")
                    with Row(classes="actions"):
                        yield button("Review setting", "env-preview")
                        yield button("Add to profile", "env-add")

    def sync(self) -> None:
        app = self.workbench
        manager = str(self.query_one("#runtime-manager", Select).value)
        availability = next(
            (m for m in app.session.runtime_availability if m.backend == manager), None
        )
        if availability is None:
            note = "Runtime managers have not been checked yet."
        elif availability.available:
            adapter = app.session.runtimes.adapters[manager]
            note = f"{manager} is available. Runtimes: {', '.join(adapter.runtimes)}."
        else:
            note = f"{manager} was not found. Install it yourself first; Dev Setup does not set up runtime managers."
        self.query_one("#runtime-note", Static).update(note)
        ready = bool(availability and availability.available)
        for identity in ("runtime-preview", "runtime-list"):
            self.query_one("#" + identity, Button).disabled = not ready
        listing = app.runtime_listing
        rows = []
        empty = "List versions to see what is installed."
        if listing and listing.manager == manager:
            rows = [
                (v, (v, app.mark("ok", "Installed")))
                for v in reversed(listing.installed)
            ] + [
                (v, (v, app.mark("todo", "Offered")))
                for v in listing.available
                if v not in listing.installed
            ]
            empty = listing.note or (
                "" if rows else f"No {listing.runtime} versions are installed."
            )
        self.query_one("#runtime-versions", Grid).fill(rows)
        self.query_one("#runtime-versions").set_class(not rows, "hidden")
        say(self.query_one("#runtime-empty", Static), empty)
