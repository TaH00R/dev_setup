"""Preferences, local data, diagnostics and application updates."""

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Label, Static, TextArea

from app import __version__

from ..widgets import Page, Row, Toggle, button, choice, facts, text_input


class Settings(Page):
    HOME = "#theme-choice"

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="scroll", can_focus=False):
            with Horizontal(classes="columns"):
                with Vertical(classes="column"):
                    yield Static("Appearance", classes="title first")
                    with Horizontal(classes="field"):
                        yield Label("Theme")
                        yield choice(
                            "theme-choice",
                            [
                                ("Dark", "dark"),
                                ("Light", "light"),
                                ("High contrast", "contrast"),
                            ],
                            "dark",
                        )
                    with Horizontal(classes="field"):
                        yield Label("Symbols")
                        yield choice(
                            "symbols-choice",
                            [
                                ("Automatic", "auto"),
                                ("Unicode", "unicode"),
                                ("ASCII only", "ascii"),
                            ],
                            "auto",
                        )
                    yield Static("Discovery", classes="title")
                    yield Toggle(
                        "Search package managers while typing",
                        True,
                        id="live-search",
                    )
                    with Horizontal(classes="field"):
                        yield Label("Search delay")
                        yield text_input("search-delay", "150 to 1000 ms", "250")
                    with Row(classes="actions"):
                        yield button("Save settings", "settings-save", "primary")
                with Vertical(classes="column"):
                    yield Static("Local data", classes="title first")
                    yield Static("", id="local-data")
                    yield Static("Application updates", classes="title")
                    yield Static(
                        "Disabled until a trusted signed release channel is configured. Nothing is downloaded or installed automatically.",
                        classes="note",
                        id="update-channel",
                        markup=False,
                    )
                    with Row(classes="actions"):
                        yield button("Check channel status", "app-updates")
            yield Static("Diagnostics", classes="title")
            yield Static(
                "Excludes paths, environment values and command output. Nothing is uploaded.",
                classes="note",
                markup=False,
            )
            with Row(classes="actions"):
                yield button("Preview diagnostics", "diagnostics-preview")
                yield button("Export preview", "diagnostics-export", disabled=True)
            yield TextArea(
                "", id="support-details", read_only=True, compact=True
            ).add_class("gap")

    def sync(self) -> None:
        app = self.workbench
        session = app.session
        self.query_one("#local-data", Static).update(
            facts(
                (
                    ("Version", __version__),
                    (
                        "Storage",
                        "Not saved in this session"
                        if session.path is None
                        else "Unavailable. Package changes are blocked."
                        if session.store is None
                        else "Ready",
                    ),
                    ("Location", session.path or "memory only"),
                    ("Profiles", len(session.profiles)),
                    ("History", f"{len(session.history)} records"),
                ),
                app.tokens.muted,
            )
        )
        self.query_one("#diagnostics-export", Button).disabled = app.diagnostics is None
