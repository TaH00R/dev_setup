"""Keyboard, layout and accessibility behavior of the Workbench interface."""

import asyncio
from unittest import mock

from textual.widgets import Button, Input, Select, Static

from app.tui.app import DevSetupApp
from app.tui.forms import Form, Help
from app.tui.pages import PAGES
from app.tui.review import Review
from app.tui.theme import TOKENS, symbols
from app.tui.widgets import Grid, KeyBar, Page
from models.environment import Manifest, ManifestPackage
from models.errors import ErrorCode
from models.planning import OperationAction
from package_managers.base import AdapterError
from services.environments import load_manifest
from services.inventory import InventorySource
from services.manifests import manifest_json
from services.records import PackageRequest
from tests.fixtures.terminal import TerminalCase


def contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts
        )
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class WorkbenchTests(TerminalCase):
    async def refresh(self):
        self.app.action_refresh()
        await self.idle()
        await self.pilot.pause()

    def text(self, identity):
        return str(self.app.screen.query_one(identity, Static).render())

    async def run_cart(self, *packages):
        for package in packages:
            self.app.cart[package] = PackageRequest(package)
        self.app.preview(tuple(self.app.cart.values()), from_queue=True)
        await self.idle()
        await self.consent()

    async def test_every_page_opens_by_digit_with_a_usable_focus_and_escape(self):
        for size in ((130, 40), (80, 24), (60, 16)):
            await self.pilot.resize_terminal(*size)
            for number, name in enumerate(PAGES, 1):
                with self.subTest(size=size, page=name):
                    # Digits belong to text fields while one is focused.
                    await self.pilot.press("escape", str(number))
                    await self.pilot.pause()
                    self.assertEqual(self.app.current_page, name)
                    focused = self.app.focused
                    self.assertIsNotNone(focused)
                    self.assertTrue(focused.focusable)
                    if not isinstance(focused, Input):
                        await self.pilot.press("escape")
                        self.assertEqual(self.app.focused.id, "navigation")

    async def test_no_page_control_is_clipped_horizontally(self):
        for size in ((120, 36), (100, 30), (80, 24), (60, 16)):
            await self.pilot.resize_terminal(*size)
            for name in PAGES:
                self.app.navigate(name)
                await self.pilot.pause()
                page = self.app.page
                for detail in (False, True):
                    if detail and not page.query(".detail"):
                        continue
                    page.set_class(detail, "-detail")
                    await self.pilot.pause()
                    for widget in page.query("Button, Input, Select, DataTable"):
                        if not widget.is_on_screen or not widget.region:
                            continue
                        with self.subTest(size=size, page=name, widget=widget.id):
                            self.assertLessEqual(widget.region.right, size[0])
                            container = widget.parent.region
                            self.assertLessEqual(widget.region.right, container.right)
                            if isinstance(widget, Grid):
                                self.assertFalse(widget.show_horizontal_scrollbar)
                page.remove_class("-detail")

    async def test_narrow_list_opens_details_and_escape_restores_selection(self):
        self.fixture.install("git", "1.0")
        await self.refresh()
        await self.pilot.resize_terminal(80, 24)
        self.app.navigate("Explore")
        table = self.app.query_one("#catalog", Grid)
        table.select("p-cmake")
        await self.pilot.pause()
        detail = self.app.query_one("#explore .detail")
        self.assertFalse(detail.display)
        await self.pilot.press("enter")
        await self.pilot.pause()
        self.assertTrue(detail.display)
        self.assertFalse(table.is_on_screen and table.region)
        self.assertEqual(self.app.focused.id, "install-now")
        await self.pilot.press("escape")
        await self.pilot.pause()
        self.assertIs(self.app.focused, table)
        self.assertEqual(table.selected, "p-cmake")

    async def test_filters_sort_reset_and_page_local_filter_key(self):
        self.fixture.install("git", "1.0")
        await self.refresh()
        self.app.navigate("Explore")
        await self.pilot.pause()
        await self.pilot.press("slash")
        await self.pilot.pause()
        self.assertEqual(self.app.focused.id, "search")

        async def filter_by(state):
            # Select.Changed reaches the app asynchronously. Wait for the new
            # result set before making assertions or changing the filter again.
            previous = self.app.search_rows
            self.app.query_one("#state-filter", Select).value = state
            while self.app.search_rows is previous:
                await self.pilot.pause(0.02)

        await asyncio.wait_for(filter_by("installed"), timeout=5)
        self.assertEqual(list(self.app.search_rows), ["p-git"])
        await asyncio.wait_for(filter_by("unsupported"), timeout=5)
        self.assertNotIn("p-git", self.app.search_rows)
        self.assertIn("p-dotnet-sdk", self.app.search_rows)
        await self.click("#reset-filters")
        self.assertEqual(
            len(self.app.search_rows), len(self.app.services.catalog.packages)
        )
        self.app.navigate("Installed")
        await self.pilot.pause()
        await self.pilot.press("slash")
        await self.pilot.pause()
        self.assertEqual(self.app.focused.id, "installed-filter")
        await self.pilot.press("z", "z")
        await self.pilot.pause()
        self.assertEqual(self.app.query_one("#installed-table", Grid).row_count, 0)
        self.assertIn("No tools match", self.text("#inventory-status"))

    async def test_space_queues_and_unqueues_the_selected_tool(self):
        self.app.navigate("Explore")
        self.app.query_one("#catalog", Grid).select("p-git")
        await self.pilot.pause()
        await self.pilot.press("space")
        self.assertEqual(list(self.app.cart), ["git"])
        await self.pilot.press("space")
        self.assertFalse(self.app.cart)
        self.app.query_one("#catalog", Grid).select("p-dotnet-sdk")
        await self.pilot.pause()
        await self.pilot.press("space")
        self.assertFalse(self.app.cart)
        self.assertTrue(self.app.query_one("#install-now", Button).disabled)
        self.assertIn("different system", self.text("#action-reason"))
        self.assertFalse(self.fixture.mutations)

    async def test_unknown_inventory_is_not_presented_as_zero_or_missing(self):
        summary = self.text("#summary")
        self.assertIn("not scanned", summary)
        self.assertIn("not checked", summary)

        def broken(cancel):
            raise AdapterError(ErrorCode.COMMAND_FAILED, "Inventory failed.")

        self.app.services.inventory.sources = (InventorySource("homebrew", broken),)
        await self.refresh()
        states = {item.state.value for item in self.app.drift.items}
        self.assertEqual(states, {"unknown"})
        self.app.navigate("Presets")
        await self.pilot.pause()
        self.assertTrue(self.app.query_one("#profile-queue", Button).disabled)

    async def test_selected_updates_only_are_reviewed(self):
        self.fixture.install("git", "1.0")
        self.fixture.install("cmake", "1.0")
        self.app.navigate("Updates")
        await self.click("#tool-updates")
        await self.idle()
        table = self.app.query_one("#updates-table", Grid)
        self.assertEqual(table.row_count, 2)
        table.focus()
        await self.pilot.press("space")
        chosen = self.app.offers.candidates[int(table.selected)].package_id
        self.assertEqual(self.app.update_marks, {chosen})
        await self.click("#review-updates")
        await self.idle()
        self.assertIn(f"Upgrade {chosen} 1.0 to 2.0", self.app.screen.content)
        other = {"git", "cmake"} - {chosen}
        self.assertNotIn(f"Upgrade {other.pop()}", self.app.screen.content)
        await self.pilot.press("escape")
        self.assertFalse(self.fixture.mutations)

    async def test_command_result_and_native_verification_are_reported_separately(self):
        # The native command succeeds, but inventory never shows the package.
        self.fixture.mutate = False
        await self.run_cart("git")
        await self.idle()
        row = self.app.operations["git"]
        self.assertEqual(row.phase[1], "Failed")
        self.assertEqual(row.verification[1], "Did not match")
        self.assertIn("git", self.app.cart)
        self.assertIn("Plan result: failed", self.text("#status"))

    async def test_active_operation_survives_resize_and_navigation(self):
        self.fixture.block = True
        await self.run_cart("git", "cmake")
        self.assertTrue(await asyncio.to_thread(self.fixture.entered.wait, 30))
        await self.pilot.pause()
        self.assertEqual(self.app.operations["git"].phase[1], "Running")
        self.assertEqual(self.app.operations["cmake"].phase[1], "Waiting")
        self.assertEqual(self.app.operations["git"].verification[1], "Not started")
        for size in ((80, 24), (60, 16), (30, 8), (130, 55)):
            await self.pilot.resize_terminal(*size)
        await self.pilot.pause()
        self.assertFalse(self.app.query_one("#too-small").display)
        self.app.navigate("Explore")
        await self.pilot.pause()
        self.assertTrue(self.app.check_action("cancel", ()))
        self.fixture.release.set()
        await self.idle()
        self.assertEqual(self.app.operations["cmake"].verification[1], "Verified")
        self.assertFalse(self.app.cart)

    async def test_review_and_forms_keep_focus_and_block_page_shortcuts(self):
        # The test sets its own focus. Avoid a queued navigation focus change.
        self.app.navigate("Explore", focus=False)
        await self.pilot.pause()
        self.app.query_one("#catalog", Grid).select("p-git")
        await self.pilot.pause()
        install = self.app.query_one("#install-now")
        install.focus()
        await self.pilot.pause()
        self.assertIs(self.app.focused, install)
        await self.pilot.press("enter")
        await self.idle()
        await self.pilot.pause()
        self.assertIsInstance(self.app.screen, Review)
        await self.pilot.resize_terminal(60, 16)
        self.assertEqual(self.app.focused.id, "decline")
        await self.pilot.press("2", "f5", "question_mark", "ctrl+f")
        self.assertIsInstance(self.app.screen, Review)
        self.assertFalse(self.app.busy)
        await self.pilot.resize_terminal(130, 55)
        await self.pilot.press("escape")
        await self.pilot.pause()
        self.assertEqual(self.app.focused.id, "install-now")
        await self.pilot.press("question_mark")
        await self.pilot.pause()
        self.assertIsInstance(self.app.screen, Help)
        await self.pilot.press("escape")
        await self.pilot.pause()
        self.assertEqual(self.app.focused.id, "install-now")

    async def test_review_shows_effects_before_commands_and_marks_removal(self):
        self.fixture.install("cmake", "1.0")
        self.app.preview((PackageRequest("cmake", OperationAction.UNINSTALL),))
        await self.idle()
        await self.pilot.pause()
        body = self.app.screen.content
        self.assertLess(body.index("Effects"), body.index("Before you approve"))
        self.assertLess(body.index("Before you approve"), body.index("Exact commands"))
        self.assertIn("uninstall", body[body.index("Exact commands") :])
        self.assertTrue(self.app.screen.has_class("-danger"))
        self.assertEqual(str(self.app.screen.query_one("#approve").label), "Remove")

    async def test_ascii_mode_has_no_symbols_outside_ascii(self):
        self.app.navigate("Settings")
        await self.pilot.pause()
        self.app.query_one("#symbols-choice", Select).value = "ascii"
        await self.click("#settings-save")
        await self.idle()
        self.assertEqual(self.app.session.store.load_settings().symbols, "ascii")
        self.fixture.install("git", "1.0")
        await self.refresh()
        for name in PAGES:
            self.app.navigate(name)
            await self.pilot.pause()
            await self.pilot.pause()
            lines = self.app.screen._compositor.render_strips()
            shown = "".join(segment.text for strip in lines for segment in strip)
            with self.subTest(page=name):
                self.assertEqual({c for c in shown if ord(c) > 126}, set())

    async def test_profile_flows_from_export_to_verified_installation(self):
        """Export, import, compare, queue, install and verify one profile."""
        self.app.navigate("Presets")
        await self.click("#profile-new")
        self.app.screen.chosen["packages"] = {"git", "cmake"}
        await self.fill(name="Team")
        await self.idle()
        path = self.root / "team.json"
        await self.click("#manifest-export")
        await self.fill(path=str(path))
        await self.consent()
        await self.idle()
        self.app.session.delete_profile("Team")
        self.app.select_profile("missing")
        self.fixture.install("git", "1.0")
        await self.refresh()
        await self.click("#manifest-import")
        await self.fill(path=str(path))
        await self.idle()
        self.assertIn("1 of 2 ready, 1 missing", self.app.screen.content)
        await self.consent()
        await self.idle()
        self.assertEqual(self.app.drift.summary, "1 of 2 ready, 1 missing")
        await self.click("#profile-queue")
        await self.click("#queue-review")
        await self.idle()
        await self.consent()
        await self.idle()
        await self.idle()
        self.assertTrue(self.app.drift.matches)
        self.assertEqual(len(self.fixture.mutations), 1)
        self.assertEqual(self.app.operations["cmake"].verification[1], "Verified")

    async def test_key_bar_shows_whole_hints_that_fit_and_keeps_help_and_quit(self):
        for width in (130, 80, 60):
            await self.pilot.resize_terminal(width, 24)
            for name in PAGES:
                with self.subTest(width=width, page=name):
                    self.app.navigate(name)
                    await self.pilot.pause()
                    bar = self.app.query_one(KeyBar)
                    text = str(bar.render())
                    self.assertLessEqual(len(text), bar.size.width)
                    self.assertIn("? Help", text)
                    self.assertTrue(text.endswith("Ctrl+Q Quit"), text)

    async def test_import_that_replaces_a_saved_profile_shows_the_difference(self):
        path = self.root / "team.json"
        self.app.session.save_profile(Manifest("Team", ()))
        path.write_text(manifest_json(Manifest("Team", (ManifestPackage("git"),))))
        self.app.navigate("Presets")
        await self.click("#manifest-import")
        await self.fill(path=str(path))
        await self.idle()
        body = self.app.screen.content
        self.assertIn("Approving replaces it", body)
        self.assertIn("+", body[: body.index("Items")])
        self.assertTrue(self.app.screen.has_class("-danger"))
        await self.pilot.press("escape")
        self.assertEqual(self.app.session.profiles[0].packages, ())
        await self.click("#manifest-import")
        await self.fill(path=str(path))
        await self.idle()
        await self.consent()
        await self.idle()
        self.assertEqual(self.app.session.profiles, (load_manifest(path),))

    async def test_invalid_form_input_stays_open_with_an_explanation(self):
        self.app.navigate("Presets")
        await self.click("#profile-new")
        await self.fill(name="")
        self.assertIsInstance(self.app.screen, Form)
        self.assertTrue(self.text("#form-error").strip())
        await self.pilot.press("escape")
        await self.click("#manifest-import")
        await self.fill(path=str(self.root / "missing.json"))
        await self.idle()
        self.assertNotIsInstance(self.app.screen, Review)
        self.assertNotIn("Traceback", self.text("#status"))
        self.assertTrue(self.app.query_one("#status").has_class("-error"))

    async def test_starter_edits_create_an_unsaved_copy_and_keep_the_starter(self):
        original = self.app.presets[0]
        self.app.navigate("Presets")
        await self.pilot.pause()
        self.app.query_one("#profile-items", Grid).select("package:git")
        await self.pilot.pause()
        await self.click("#profile-item")
        await self.fill(version="2.50")
        self.assertEqual(self.app.profile_key, "draft:")
        self.assertEqual(self.app.manifest.packages[0].version.value, "2.50")
        self.assertIs(self.app.presets[0], original)
        self.assertIsNone(original.packages[0].version)

    async def test_history_filters_and_details(self):
        await self.run_cart("git")
        await self.idle()
        self.app.navigate("History")
        await self.pilot.pause()
        self.assertEqual(self.app.query_one("#history-table", Grid).row_count, 1)
        self.app.query_one("#history-outcome", Select).value = "failed"
        await self.pilot.pause()
        self.assertEqual(self.app.query_one("#history-table", Grid).row_count, 0)
        self.assertTrue(self.app.query_one("#history-retry", Button).disabled)
        self.app.query_one("#history-outcome", Select).value = "succeeded"
        self.app.query_one("#history-filter", Input).value = "git"
        await self.pilot.pause()
        self.assertEqual(self.app.query_one("#history-table", Grid).row_count, 1)

    async def test_palette_offers_navigation_and_read_only_tasks(self):
        titles = {c.title for c in self.app.get_system_commands(self.app.screen)}
        self.assertTrue({"Open Explore", "Refresh inventory", "Help"} <= titles)
        for title in titles:
            for word in ("Install ", "Remove", "Upgrade tool", "Delete"):
                self.assertNotIn(word, title)

    async def test_late_table_events_after_quit_do_not_fail(self):
        self.app.navigate("Explore")
        self.app.query_one("#catalog", Grid).select("p-git")
        self.app.action_request_quit()
        await self.pilot.pause()
        self.assertTrue(self.app.closing)

    async def test_themes_meet_text_contrast(self):
        for name, t in TOKENS.items():
            for role in "foreground muted accent success warning danger info".split():
                for ground in ("background", "surface", "raised"):
                    with self.subTest(theme=name, role=role, ground=ground):
                        self.assertGreaterEqual(
                            contrast(getattr(t, role), getattr(t, ground)),
                            7 if name == "contrast" else 4.5,
                        )
            for ground in (t.cursor, t.selected):
                with self.subTest(theme=name, row=ground):
                    self.assertGreaterEqual(contrast(t.foreground, ground), 4.5)

    async def test_symbols_fall_back_for_other_encodings(self):
        self.assertIs(symbols("auto", "utf-8"), symbols("unicode"))
        self.assertIs(symbols("auto", "cp1252"), symbols("ascii"))
        self.assertIs(symbols("unicode", "cp1252"), symbols("unicode"))

    async def test_no_color_environment_still_labels_every_state(self):
        with mock.patch.dict("os.environ", {"NO_COLOR": "1"}):
            app = DevSetupApp(self.fixture.services, auto_refresh=False)
        self.assertTrue(app.no_color)
        for page in self.app.query(Page):
            page.sync()
        table = self.app.query_one("#catalog", Grid)
        for key, _ in table.data:
            self.assertRegex(table.cells(key)[3], r"[A-Za-z]{4}")
