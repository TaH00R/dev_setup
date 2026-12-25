"""Read-only commands: stable JSON, documented exit codes and no mutation."""

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from argparse import ArgumentParser
from pathlib import Path
from unittest import mock

from app.cli import add_commands, run
from models.environment import Manifest, ManifestPackage
from models.errors import ErrorCode
from services.manifests import save_manifest
from tests.fixtures.desktop import DesktopFixture


class CliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fixture = DesktopFixture(self.root)
        self.fixture.install("git", "1.0")
        which = mock.patch("services.inventory.shutil.which", return_value=None)
        which.start()
        self.addCleanup(which.stop)

    def command(self, *argv):
        parser = ArgumentParser()
        add_commands(parser.add_subparsers(dest="command"))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = run(parser.parse_args(argv), lambda: self.fixture.services)
        self.assertFalse(self.fixture.mutations)
        return status, out.getvalue(), err.getvalue()

    def data(self, *argv):
        status, out, _ = self.command(*argv, "--json")
        document = json.loads(out)
        self.assertEqual(document["schema_version"], 1)
        self.assertEqual(
            set(document), {"schema_version", "command", "platform", "data", "errors"}
        )
        return status, document

    def test_every_command_has_a_stable_json_envelope_and_readable_text(self):
        for argv in (
            ("inventory",),
            ("inspect", "git"),
            ("updates",),
            ("capabilities",),
            ("profile", "list"),
            ("profile", "show", "Python Developer"),
            ("profile", "snapshot"),
        ):
            with self.subTest(argv=argv):
                status, _ = self.data(*argv)
                self.assertEqual(status, 0)
                status, out, _ = self.command(*argv)
                self.assertEqual(status, 0)
                self.assertTrue(out.strip())
                self.assertNotIn("\x1b", out)

    def test_profile_comparison_exit_codes(self):
        same, different = self.root / "same.json", self.root / "other.json"
        save_manifest(Manifest("Same", (ManifestPackage("git"),)), same)
        save_manifest(Manifest("Other", (ManifestPackage("jq"),)), different)
        self.assertEqual(self.data("profile", "compare", str(same))[0], 0)
        self.assertEqual(self.data("profile", "compare", str(different))[0], 4)
        self.fixture.inventory_error = ErrorCode.COMMAND_FAILED
        status, document = self.data("profile", "compare", str(same))
        self.assertEqual(status, 3)
        self.assertTrue(document["errors"])

    def test_failures_are_plain_messages_with_status_one(self):
        for argv in (
            ("inspect", "not-a-tool"),
            ("profile", "show", str(self.root / "missing.json")),
        ):
            with self.subTest(argv=argv):
                status, out, err = self.command(*argv)
                self.assertEqual(status, 1)
                self.assertTrue(err.strip())
                self.assertNotIn("Traceback", err + out)

    def test_incomplete_inventory_has_its_own_status(self):
        self.fixture.inventory_error = ErrorCode.COMMAND_FAILED
        status, document = self.data("inventory")
        self.assertEqual(status, 3)
        self.assertTrue(document["errors"])

    def test_commands_do_not_load_the_terminal_interface(self):
        script = (
            "import sys; from app.main import main; code = main(['profile', 'list', "
            "'--json']); assert code == 0; "
            "assert not {'textual', 'rich', 'app.tui'} & set(sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", script],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
