"""Measure first render, page switching and local search with fixture data."""

import argparse
import asyncio
import json
import statistics
import subprocess
import sys
import tempfile
import time
from importlib import import_module
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LIMITS = {"startup_s": 2.0, "page_ms_p95": 100.0, "search_ms_p95": 100.0}


def p95(values: list[float]) -> float:
    return statistics.quantiles(values, n=20)[18]


async def painted(app: Any) -> None:
    """Wait until the visible page has a layout and its frame was rendered."""
    while True:
        done = asyncio.Event()
        app.call_after_refresh(done.set)
        await done.wait()
        if app.page.region and not app.screen._layout_required:
            return


async def interactions(rounds: int) -> dict[str, float]:
    from textual.widgets import Input

    from app.tui.app import DevSetupApp
    from app.tui.pages import PAGES

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        fixture: Any = import_module("tests.fixtures.desktop").DesktopFixture(root)
        fixture.install("git", "1.0")
        app = DevSetupApp(fixture.services)
        pages, searches = [], []
        async with app.run_test(size=(120, 36)) as pilot:
            while app.snapshot is None or app.busy:
                await pilot.pause(0.02)
            for _ in range(rounds):
                for name in PAGES:
                    start = time.perf_counter()
                    app.navigate(name)
                    await painted(app)
                    pages.append((time.perf_counter() - start) * 1000)
                    await pilot.pause()
            app.navigate("Explore")
            # The typing delay is a setting; this measures filtering and rendering.
            for query in ("", "g", "git", "python", "zzz", "data") * rounds:
                app.query_one("#search", Input).value = query
                if app.search_timer:
                    app.search_timer.stop()
                start = time.perf_counter()
                app._render_search(app.services.discovery.initial(query, enabled=False))
                await painted(app)
                searches.append((time.perf_counter() - start) * 1000)
                await pilot.pause()
            app.action_request_quit()
    return {"page_ms_p95": p95(pages), "search_ms_p95": p95(searches)}


FIRST_RENDER = """
import asyncio, sys, time
start = time.perf_counter()
from app.bootstrap import create_services
from app.tui.app import DevSetupApp
async def main():
    app = DevSetupApp(create_services(), auto_refresh=False)
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        print(time.perf_counter() - start)
        app.action_request_quit()
asyncio.run(main())
"""


def startup(samples: int) -> float:
    """Median time from interpreter imports to the first rendered page."""
    values = []
    for _ in range(samples):
        result = subprocess.run(
            [sys.executable, "-B", "-c", FIRST_RENDER],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        values.append(float(result.stdout.split()[-1]))
    return statistics.median(values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    with mock.patch("services.inventory.shutil.which", return_value=None):
        results = asyncio.run(interactions(args.rounds))
    results["startup_s"] = startup(args.samples)
    failed = [name for name, limit in LIMITS.items() if results[name] > limit]
    print(
        json.dumps(
            {
                "results": {k: round(v, 3) for k, v in results.items()},
                "limits": LIMITS,
                "failed": failed,
            },
            indent=2,
        )
    )
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
