"""Semantic colors and status symbols. Meaning is always carried by text too."""

import sys
from dataclasses import dataclass

from rich.text import Text
from textual.theme import Theme


@dataclass(frozen=True)
class Tokens:
    background: str
    surface: str
    raised: str
    border: str
    foreground: str
    muted: str
    accent: str
    success: str
    warning: str
    danger: str
    info: str
    cursor: str  # Focused table row.
    selected: str  # Current row while another control has focus.
    dark: bool = True


TOKENS = {
    "dark": Tokens(
        background="#101318",
        surface="#171C23",
        raised="#202731",
        border="#35414E",
        foreground="#E8EDF3",
        muted="#A6B1BF",
        accent="#56B6C2",
        success="#83C99A",
        warning="#E5B567",
        danger="#F08D93",
        info="#8BA6E8",
        cursor="#24505A",
        selected="#26303B",
    ),
    "light": Tokens(
        background="#F4F6F8",
        surface="#FFFFFF",
        raised="#E6EBF0",
        border="#A9B5C1",
        foreground="#17202A",
        muted="#4A5866",
        accent="#0B6A78",
        success="#1D6B3A",
        warning="#7A4B00",
        danger="#A3262F",
        info="#2F4FA8",
        cursor="#BFE3E8",
        selected="#DDE4EB",
        dark=False,
    ),
    "contrast": Tokens(
        background="#000000",
        surface="#000000",
        raised="#1C1C1C",
        border="#FFFFFF",
        foreground="#FFFFFF",
        muted="#E0E0E0",
        accent="#5FF1FF",
        success="#7CFF9B",
        warning="#FFD75F",
        danger="#FF9C9C",
        info="#A9C1FF",
        cursor="#004C57",
        selected="#333333",
    ),
}


def theme_name(setting: str) -> str:
    return "workbench-" + setting


def themes() -> tuple[Theme, ...]:
    return tuple(
        Theme(
            name=theme_name(name),
            primary=t.accent,
            secondary=t.info,
            warning=t.warning,
            error=t.danger,
            success=t.success,
            accent=t.accent,
            foreground=t.foreground,
            background=t.background,
            surface=t.surface,
            panel=t.raised,
            boost=t.raised,
            dark=t.dark,
            variables={
                "raised": t.raised,
                "line": t.border,
                "muted": t.muted,
                "cursor": t.cursor,
                "selected": t.selected,
                "border": t.accent,
                "border-blurred": t.border,
                "footer-background": t.surface,
                "footer-key-foreground": t.accent,
                "footer-description-foreground": t.muted,
                "scrollbar": t.border,
                "scrollbar-background": t.surface,
                "scrollbar-corner-color": t.surface,
                "input-selection-background": t.accent + " 35%",
            },
        )
        for name, t in TOKENS.items()
    )


@dataclass(frozen=True)
class Symbols:
    ok: str = "✓"
    todo: str = "○"
    warn: str = "!"
    bad: str = "×"
    unknown: str = "?"
    busy: str = "›"
    none: str = "–"
    marked: str = "•"
    arrow: str = "→"
    ellipsis: str = "…"


UNICODE = Symbols()
ASCII = Symbols("+", "o", "!", "x", "?", ">", "-", "*", "->", "..")


def symbols(setting: str, encoding: str | None = None) -> Symbols:
    """Automatic mode falls back when the terminal encoding cannot show symbols."""
    if setting == "auto":
        encoding = encoding or getattr(sys.__stdout__, "encoding", None) or "ascii"
        setting = "unicode" if encoding.lower().replace("-", "") == "utf8" else "ascii"
    return ASCII if setting == "ascii" else UNICODE


# Kind of status: symbol field and semantic color. Labels are supplied by callers.
KINDS = {
    "ok": ("ok", "success"),
    "todo": ("todo", "foreground"),
    "warn": ("warn", "warning"),
    "bad": ("bad", "danger"),
    "unknown": ("unknown", "muted"),
    "busy": ("busy", "accent"),
    "none": ("none", "muted"),
}


def status(kind: str, label: str, tokens: Tokens, glyphs: Symbols) -> Text:
    symbol, color = KINDS[kind]
    return Text(f"{getattr(glyphs, symbol)} {label}", style=getattr(tokens, color))
