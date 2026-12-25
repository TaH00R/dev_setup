"""Render labelled terminal screenshots from fixture data; no native tool runs.

The pictures show synthetic packages and results. They document layout and are not
native qualification evidence.
"""

import argparse
import asyncio
import subprocess
import sys
import tempfile
from collections.abc import Awaitable, Callable
from importlib import import_module
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from textual.pilot import Pilot  # noqa: E402

from app.tui.app import DevSetupApp  # noqa: E402
from app.tui.pages import LABELS, PAGES  # noqa: E402
from app.tui.widgets import Grid  # noqa: E402
from models.errors import ErrorCode  # noqa: E402
from models.planning import OperationAction  # noqa: E402
from persistence.store import DesktopSettings  # noqa: E402
from services.records import PackageRequest  # noqa: E402

WIDE, COMPACT = (120, 36), (80, 24)
Scene = Callable[[DevSetupApp, Pilot[None], Any], Awaitable[None]]


async def idle(app: DevSetupApp, pilot: Pilot[None]) -> None:
    for _ in range(600):
        await pilot.pause(0.02)
        if not app.busy:
            break
    else:
        raise RuntimeError("The fixture task did not finish.")
    await pilot.pause(0.1)


async def capture(
    directory: Path, name: str, size: tuple[int, int], scene: Scene, **settings: str
) -> None:
    with tempfile.TemporaryDirectory(prefix="dev-setup-fixture-") as temporary:
        root = Path(temporary)
        fixture: Any = import_module("tests.fixtures.desktop").DesktopFixture(root)
        for native_id, version in (("git", "1.0"), ("cmake", "1.0"), ("jq", "2.0")):
            fixture.install(native_id, version)
        app = DevSetupApp(fixture.services, state_path=root / "state.sqlite3")
        async with app.run_test(size=size) as pilot:
            for _ in range(600):
                await pilot.pause(0.02)
                if app.snapshot is not None and not app.busy:
                    break
            app.appearance(DesktopSettings(**{"symbols": "unicode", **settings}))  # type: ignore[arg-type]
            await scene(app, pilot, fixture)
            await pilot.pause(0.2)
            svg = app.export_screenshot(
                title=f"{name}, {size[0]} by {size[1]}, fixture data"
            )
            (directory / f"{name}.svg").write_text(svg, encoding="utf-8")
            fixture.release.set()
            app.action_request_quit()
            await pilot.pause()


def page(name: str) -> Scene:
    async def show(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
        if name in {"Queue", "Dashboard"}:
            for package in ("python", "ripgrep"):
                app.cart[package] = PackageRequest(package)
        if name == "Updates":
            app.actions.handle("tool-updates")
            await idle(app, pilot)
        if name == "History":
            await run_plan(app, pilot, ("ripgrep", "jq"))
        app.sync()
        app.navigate(name)
        await pilot.pause(0.1)
        if name == "Explore":
            app.query_one("#catalog", Grid).select("p-ripgrep")
        if name == "Presets":
            app.query_one("#profiles", Grid).select("starter:2")

    return show


async def run_plan(
    app: DevSetupApp, pilot: Pilot[None], packages: tuple[str, ...], wait: bool = True
) -> None:
    for package in packages:
        app.cart[package] = PackageRequest(package)
    app.preview(tuple(app.cart.values()), from_queue=True)
    await idle(app, pilot)
    await pilot.press("tab", "enter")
    if wait:
        await pilot.pause(0.1)
        await idle(app, pilot)
        await idle(app, pilot)


async def detail(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    await page("Explore")(app, pilot, f)
    await pilot.press("enter")


async def review(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    app.navigate("Explore")
    app.preview((PackageRequest("python"),), direct_install=True)
    await idle(app, pilot)


async def removal(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    app.navigate("Installed")
    app.preview((PackageRequest("cmake", OperationAction.UNINSTALL),))
    await idle(app, pilot)


async def elevation(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    app._show_review(
        "Install Example",
        "Summary: 1 install\n\nEffects\n  Install example 2.0\n\nBefore you approve\n"
        "  An administrator prompt can appear. It needs its own approval below.",
        lambda decision: None,
        elevation=True,
        approve_label="Install",
    )


async def active(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    f.block = True
    await run_plan(app, pilot, ("python", "ripgrep"), wait=False)
    await asyncio.to_thread(f.entered.wait, 10)
    await pilot.pause(0.3)


async def failure(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    f.failure = ErrorCode.NETWORK
    await run_plan(app, pilot, ("python", "ripgrep"))


async def recovery(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    f.block = True
    await run_plan(app, pilot, ("ripgrep",), wait=False)
    await asyncio.to_thread(f.entered.wait, 10)
    app.action_cancel()
    await idle(app, pilot)
    await idle(app, pilot)


async def new_profile(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    app.navigate("Presets")
    app.actions.handle("profile-new")


async def help_screen(app: DevSetupApp, pilot: Pilot[None], f: Any) -> None:
    app.action_help()


def scenes() -> list[tuple[str, tuple[int, int], Scene, dict[str, str]]]:
    result: list[tuple[str, tuple[int, int], Scene, dict[str, str]]] = []
    for name in PAGES:
        label = LABELS.get(name, name).lower()
        result += [
            (f"{label}-wide", WIDE, page(name), {}),
            (f"{label}-compact", COMPACT, page(name), {}),
        ]
    for name, scene in (
        ("review-install", review),
        ("review-removal", removal),
        ("review-elevation", elevation),
        ("queue-active", active),
        ("queue-failure", failure),
        ("queue-recovery", recovery),
        ("profile-form", new_profile),
        ("help", help_screen),
    ):
        result += [
            (f"{name}-wide", WIDE, scene, {}),
            (f"{name}-compact", COMPACT, scene, {}),
        ]
    result += [
        ("explore-detail-compact", COMPACT, detail, {}),
        ("explore-detail-minimum", (60, 16), detail, {}),
        ("review-minimum", (60, 16), review, {}),
        ("dashboard-light", WIDE, page("Dashboard"), {"theme": "light"}),
        ("explore-light", WIDE, page("Explore"), {"theme": "light"}),
        ("dashboard-contrast", WIDE, page("Dashboard"), {"theme": "contrast"}),
        ("explore-ascii", WIDE, page("Explore"), {"symbols": "ascii"}),
    ]
    return result


def convert(source: Path) -> None:
    """Render a PNG with the external rsvg-convert tool."""
    # Fonts with a 0.6 em advance need this size to fill the 12.2 pixel cell.
    svg = (
        source.read_text(encoding="utf-8")
        .replace("<text ", '<text xml:space="preserve" ')
        .replace("font-size: 20px", "font-size: 20.333px")
        .replace("Fira Code", "JetBrains Mono, JetBrainsMono Nerd Font Mono")
    )
    subprocess.run(
        ["rsvg-convert", "--width", "1200", "--output", source.with_suffix(".png")],
        input=svg.encode(),
        check=True,
        timeout=60,
    )
    source.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Folder for the SVG files")
    parser.add_argument("--only", help="Render scenes whose name contains this text")
    parser.add_argument("--part", default="1/1", help="Render one part, such as 2/4")
    parser.add_argument(
        "--png", action="store_true", help="Write PNG files (needs rsvg-convert)"
    )
    args = parser.parse_args()
    part, _, parts = args.part.partition("/")
    args.directory.mkdir(parents=True, exist_ok=True)
    chosen = [s for s in scenes() if not args.only or args.only in s[0]]
    chosen = chosen[int(part) - 1 :: int(parts or 1)]
    with mock.patch("services.inventory.shutil.which", return_value=None):
        for name, size, scene, settings in chosen:
            asyncio.run(capture(args.directory, name, size, scene, **settings))
            if args.png:
                convert(args.directory / f"{name}.svg")
            print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
