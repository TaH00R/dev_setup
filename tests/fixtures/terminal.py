"""Terminal test harness over fixture services; no native tool runs."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from textual.widgets import Button

from app.tui.app import DevSetupApp
from app.tui.forms import Form
from app.tui.review import Review
from tests.fixtures.desktop import DesktopFixture


class TerminalCase(unittest.IsolatedAsyncioTestCase):
    SIZE = (130, 55)

    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.fixture = DesktopFixture(self.root)
        detector = mock.patch("services.inventory.shutil.which", return_value=None)
        detector.start()
        self.addCleanup(detector.stop)
        self.app = DevSetupApp(
            self.fixture.services,
            state_path=self.root / "state.sqlite3",
            auto_refresh=False,
        )
        self.context = self.app.run_test(size=self.SIZE)
        self.pilot = await self.context.__aenter__()
        await self.idle()

    async def asyncTearDown(self):
        self.fixture.release.set()
        self.app.cancel_event.set()
        await self.idle()
        self.app.action_request_quit()
        await self.pilot.pause()
        await self.context.__aexit__(None, None, None)
        self.directory.cleanup()

    async def idle(self):
        async def wait_for_jobs():
            await self.pilot.pause(0.01)
            while self.app.busy:
                await self.pilot.pause(0.05)

        await asyncio.wait_for(wait_for_jobs(), timeout=30)

    async def click(self, identity):
        widget = self.app.screen.query_one(identity)
        widget.focus(scroll_visible=False)
        widget.scroll_visible(immediate=True)
        await self.pilot.pause()
        await self.pilot.wait_for_scheduled_animations()
        self.assertTrue(await self.pilot.click(identity, offset=(2, 0)))
        await self.pilot.pause()

    async def consent(self, *, elevation=False):
        await self.pilot.pause()
        self.assertIsInstance(self.app.screen, Review)
        self.assertEqual(self.app.focused.id, "decline")
        if elevation:
            self.assertTrue(self.app.screen.query_one("#approve", Button).disabled)
            await self.click("#elevation")
        self.assertFalse(self.app.screen.query_one("#approve", Button).disabled)
        await self.click("#approve")

    async def fill(self, *submit, **values):
        await self.pilot.pause()
        self.assertIsInstance(self.app.screen, Form)
        for identity, value in values.items():
            self.app.screen.query_one("#" + identity).value = value
        await self.click("#form-submit")
        await self.pilot.pause()
