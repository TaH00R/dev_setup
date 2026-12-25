"""Native WinGet review contracts; no real packages, agreements or installations."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest import mock

from app.tui.presentation import transaction_inspection
from models.errors import ErrorCode, OperationError
from models.operations import OperationState
from models.package import PackageVersion
from models.planning import OperationAction, utc_now
from models.platform import Architecture, OperatingSystem, Platform
from package_managers.base import AdapterError
from package_managers.winget import WinGet
from package_managers.winget_inspection import WinGetInspector
from services.catalog.loader import load_catalog
from services.catalog.service import CatalogService
from services.desktop import DesktopServices
from services.records import PackageRequest, PlanConsent
from services.support import pending_native_qualification
from system.commands import CommandResult
from system.runner import CommandRunner

SOURCE = {
    "Name": "winget",
    "Arg": "https://cdn.winget.microsoft.com/cache",
    "Type": "Microsoft.PreIndexed.Package",
    "Identifier": "Microsoft.Winget.Source_8wekyb3d8bbwe",
    "Data": "Microsoft.Winget.Source_8wekyb3d8bbwe",
    "TrustLevel": ["Trusted", "StoreOrigin"],
}
SHOW = """Found Git [Git.Git]
Version: 2.50.0
Publisher: Example vendor
Description:
  Version: this indented description is not a candidate version
Installer:
  Installer Type: inno
  Installer Url: https://example.org/git.exe
  Installer SHA256: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
  Dependencies:
    Package Dependencies:
      Example.Dependency
"""


class WinGetInspectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "winget.exe").write_bytes(b"Synthetic executable; never run")
        self.adapter = WinGet(
            Platform(OperatingSystem.WINDOWS, Architecture.X86_64),
            find=lambda name: str(self.root / name),
        )
        self.runner = mock.create_autospec(CommandRunner, instance=True)
        self.source = dict(SOURCE)
        self.output = SHOW
        self.upgrades = "Name Id Version Available\n-------------------------\nGit Git.Git 2.49.0 2.50.0\n1 upgrades available."
        self.installed = [{"PackageIdentifier": "Git.Git", "Version": "2.49.0"}]
        self.truncated = False
        self.read_error = None
        self.commands = []

        def run(command, **kwargs):
            self.commands.append(command)
            self.assertFalse(
                command.requires_consent, "Inspection attempted a mutation"
            )
            args = command.argv
            if args[1:3] == ("source", "export"):
                output = json.dumps(self.source)
            elif args[1] == "export":
                path = Path(args[args.index("--output") + 1])
                path.write_text(
                    json.dumps({"Sources": [{"Packages": self.installed}]}),
                    encoding="utf-8",
                )
                output = ""
            elif args[1] == "list":
                output = self.upgrades
            elif args[1] == "show":
                output = self.output
            else:
                self.fail("Unexpected native action")
            return CommandResult(
                command.preview(),
                utc_now(),
                utc_now(),
                0,
                output,
                output_truncated=self.truncated,
                error=self.read_error,
            )

        self.runner.run.side_effect = run
        self.catalog = CatalogService(load_catalog())
        self.spec = next(
            s for s in self.catalog.get("git").install_specs if s.backend == "winget"
        )
        self.inspector = WinGetInspector(self.adapter, self.runner)
        self.services = DesktopServices(
            self.catalog,
            self.adapter.host,
            (self.adapter,),
            (self.inspector,),
            self.runner,
        )

    def test_inspection_has_source_installed_candidate_command_and_no_execution(self):
        request = PackageRequest("git", OperationAction.UPGRADE, "winget", "winget")
        value = self.services.inspect_transaction(request, Event())
        self.assertEqual(value.review.version, "2.50.0")
        self.assertEqual(value.installed.versions, ("2.49.0",))
        self.assertIn("--version", value.command.display_args)
        self.assertIn("2.50.0", value.command.display_args)
        self.assertIsNone(value.qualification_reason)
        self.assertIn("Example.Dependency", transaction_inspection(value))
        self.assertEqual(value.privilege.value, "native_prompt")
        self.assertFalse(hasattr(value.command, "argv"))
        self.assertTrue(self.services.planner.preview((request,)).plan.ready)
        self.assertTrue(all(not command.mutates for command in self.commands))

    def test_each_reviewed_windows_install_reaches_review_and_later_ones_stay_gated(
        self,
    ):
        self.installed = []
        ready = gated = 0
        for package in self.catalog.packages:
            for spec in package.install_specs:
                if spec.backend != "winget" or not spec.support.supports(
                    self.adapter.host
                ):
                    continue
                with self.subTest(package=package.id):
                    self.output = SHOW.replace("[Git.Git]", f"[{spec.native_id}]")
                    plan = self.services.planner.preview((PackageRequest(package.id),))
                    if pending_native_qualification(spec, OperationAction.INSTALL):
                        gated += 1
                        self.assertFalse(plan.plan.ready)
                        self.assertFalse(plan.prepared)
                        self.assertIn(
                            "awaiting native qualification", plan.plan.issues[0].message
                        )
                        continue
                    ready += 1
                    self.assertTrue(plan.plan.ready, plan.plan.issues)
                    self.assertIn(spec.native_id, plan.prepared[-1].command.argv)
                    self.assertTrue(plan.plan.requires_consent)
        self.assertEqual((ready, gated), (19, 7))
        self.assertTrue(all(not c.mutates for c in self.commands))

    def test_no_native_offer_skips_upgrade_and_malformed_response_blocks_it(self):
        request = PackageRequest("git", OperationAction.UPGRADE)
        self.upgrades = "No installed package found matching input criteria."
        plan = self.services.planner.preview((request,))
        self.assertTrue(plan.plan.ready)
        self.assertTrue(plan.plan.items[0].skip_reason)
        self.assertIsNone(plan.prepared[0].command)
        self.upgrades = "unexpected response"
        self.assertFalse(self.services.planner.preview((request,)).plan.ready)

    def test_unknown_or_unreviewed_mapping_cannot_enable_install(self):
        for spec in (
            replace(self.spec, native_id="Unreviewed.Tool"),
            replace(self.spec, review=None),
        ):
            reason = pending_native_qualification(spec, OperationAction.INSTALL)
            self.assertIsNotNone(reason)
            self.assertIn(spec.native_id, reason)

    def test_source_url_identity_type_and_trust_must_match(self):
        for key, value in [
            ("Arg", "https://example.org/cache"),
            ("Identifier", "Other"),
            ("Type", "Microsoft.Rest"),
            ("Data", "Other"),
            ("TrustLevel", []),
            ("TrustLevel", [{}]),
        ]:
            with self.subTest(key=key, value=value):
                self.source = {**SOURCE, key: value}
                with self.assertRaises(AdapterError):
                    self.inspector.review(self.spec, OperationAction.INSTALL)

    def test_wrong_identity_locale_duplicate_version_installer_or_controls_are_rejected(
        self,
    ):
        invalid = [
            SHOW.replace("[Git.Git]", "[Other.Git]"),
            SHOW.replace("Version: 2.50.0", "Versión: 2.50.0"),
            SHOW + "Version: 2.51.0\n",
            SHOW + "Installer:\n",
            "\x1b[31m" + SHOW,
            SHOW.replace("Installer SHA256: " + "a" * 64, "Installer SHA256: bad"),
            SHOW.replace("https://example.org/git.exe", "http://example.org/git.exe"),
            SHOW.replace(
                "https://example.org/git.exe",
                "https://user:password@example.org/git.exe",
            ),
        ]
        for output in invalid:
            with self.subTest(output=output[:40]):
                self.output = output
                with self.assertRaises(AdapterError):
                    self.inspector.review(self.spec, OperationAction.INSTALL)

    def test_exact_version_must_match_and_metadata_changes_change_fingerprint(self):
        value = self.inspector.review(self.spec, OperationAction.INSTALL)
        self.output = SHOW.replace("Example.Dependency", "Other.Dependency")
        changed = self.inspector.review(self.spec, OperationAction.INSTALL)
        self.assertNotEqual(value.fingerprint, changed.fingerprint)
        with self.assertRaises(AdapterError):
            self.inspector.review(
                replace(self.spec, version=PackageVersion("9.0")),
                OperationAction.INSTALL,
            )

    def test_native_portable_archive_installer_type_is_supported(self):
        self.output = SHOW.replace(
            "Installer Type: inno", "Installer Type: portable (zip)"
        )
        review = self.inspector.review(self.spec, OperationAction.INSTALL)
        self.assertIn("Selected installer type: portable (zip)", review.changes)

    def test_removal_uses_one_installed_version_and_no_installer_lookup(self):
        value = self.services.inspect_transaction(
            PackageRequest("git", OperationAction.UNINSTALL, "winget", "winget"),
            Event(),
        )
        self.assertIsNone(value.review.version)
        self.assertTrue(all(command.argv[1] != "show" for command in self.commands))
        self.installed = []
        with self.assertRaises(AdapterError):
            self.inspector.review(self.spec, OperationAction.UNINSTALL)
        self.installed = [
            {"PackageIdentifier": "Git.Git", "Version": "1"},
            {"PackageIdentifier": "Git.Git", "Version": "2"},
        ]
        with self.assertRaises(AdapterError):
            self.inspector.review(self.spec, OperationAction.UNINSTALL)

    def test_missing_installation_cancelled_failed_and_truncated_reads_fail(self):
        self.installed = []
        with self.assertRaises(AdapterError):
            self.services.inspect_transaction(
                PackageRequest("git", OperationAction.UPGRADE, "winget", "winget"),
                Event(),
            )
        cancel = Event()
        cancel.set()
        with self.assertRaises(AdapterError):
            self.services.inspect_transaction(PackageRequest("git"), cancel)
        self.truncated = True
        with self.assertRaises(AdapterError):
            self.inspector.review(self.spec, OperationAction.INSTALL)
        self.truncated = False
        self.read_error = OperationError(ErrorCode.TIMEOUT, "Timed out")
        with self.assertRaises(AdapterError) as error:
            self.inspector.review(self.spec, OperationAction.INSTALL)
        self.assertEqual(error.exception.error.code, ErrorCode.TIMEOUT)

    def test_additional_tools_resolve_to_reviewed_winget_installs(self):
        self.installed = []
        for package_id, native_id in (
            ("go", "GoLang.Go"),
            ("deno", "DenoLand.Deno"),
            ("bun", "Oven-sh.Bun"),
            ("ninja", "Ninja-build.Ninja"),
            ("neovim", "Neovim.Neovim"),
        ):
            with self.subTest(package_id=package_id):
                match = self.catalog.search(package_id, target=self.adapter.host)[0]
                self.assertEqual(match.package.id, package_id)
                self.assertEqual(match.matching_specs[0].native_id, native_id)
                self.output = SHOW.replace("Git.Git", native_id)
                preview = self.services.planner.preview((PackageRequest(package_id),))
                self.assertTrue(preview.plan.ready)
                self.assertTrue(all(not cmd.mutates for cmd in self.commands))

    def test_starter_install_revalidates_metadata_before_any_mutation(self):
        self.installed = []
        service = self.services
        plan = service.planner.preview((PackageRequest("git"),))
        self.assertTrue(plan.plan.ready)
        self.output = SHOW.replace("Example.Dependency", "Other.Dependency")
        report = service.operations.execute(plan, consent=PlanConsent(plan, True, True))
        self.assertEqual(report.operations[0].state, OperationState.FAILED)
        self.assertTrue(all(not command.mutates for command in self.commands))

    def test_approved_starter_install_dispatches_pinned_command_and_verifies(self):
        self.installed = []
        self.output = SHOW.replace("git.exe", "git.exe#winget")
        read = self.runner.run.side_effect
        mutations = []

        def dispatch(command, **kwargs):
            if not command.mutates:
                return read(command, **kwargs)
            self.assertTrue(kwargs["approval"].permits(command))
            self.assertEqual(
                command.argv[1:],
                (
                    "install",
                    "--id",
                    "Git.Git",
                    "--exact",
                    "--version",
                    "2.50.0",
                    "--source",
                    "winget",
                    "--disable-interactivity",
                ),
            )
            mutations.append(command)
            self.installed.append({"PackageIdentifier": "Git.Git", "Version": "2.50.0"})
            return CommandResult(command.preview(), utc_now(), utc_now(), 0)

        self.runner.run.side_effect = dispatch
        plan = self.services.planner.preview((PackageRequest("git"),))
        self.assertTrue(plan.plan.ready)
        report = self.services.operations.execute(
            plan, consent=PlanConsent(plan, True, True)
        )
        self.assertEqual(report.operations[0].state, OperationState.SUCCEEDED)
        self.assertEqual(len(mutations), 1)

    def test_approved_upgrade_then_removal_verify_native_inventory(self):
        read = self.runner.run.side_effect
        mutations = []

        def dispatch(command, **kwargs):
            if not command.mutates:
                return read(command, **kwargs)
            self.assertTrue(kwargs["approval"].permits(command))
            mutations.append(command.argv[1:])
            self.installed = (
                [{"PackageIdentifier": "Git.Git", "Version": "2.50.0"}]
                if command.argv[1] == "upgrade"
                else []
            )
            return CommandResult(command.preview(), utc_now(), utc_now(), 0)

        self.runner.run.side_effect = dispatch
        for action in (OperationAction.UPGRADE, OperationAction.UNINSTALL):
            plan = self.services.planner.preview((PackageRequest("git", action),))
            self.assertTrue(plan.plan.ready)
            self.assertTrue(plan.plan.requires_consent)
            report = self.services.operations.execute(
                plan, consent=PlanConsent(plan, True, True)
            )
            self.assertEqual(report.operations[0].state, OperationState.SUCCEEDED)
        self.assertEqual(
            mutations,
            [
                (
                    "upgrade",
                    "--id",
                    "Git.Git",
                    "--exact",
                    "--version",
                    "2.50.0",
                    "--source",
                    "winget",
                    "--disable-interactivity",
                ),
                (
                    "uninstall",
                    "--id",
                    "Git.Git",
                    "--exact",
                    "--source",
                    "winget",
                    "--disable-interactivity",
                ),
            ],
        )
