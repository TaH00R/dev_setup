"""Keep native preview support scoped to the exercised source and action."""

import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from models.package import TrustLevel
from models.planning import OperationAction as Action
from models.planning import utc_now
from models.platform import (
    Architecture,
    LinuxDistribution,
    LinuxFamily,
    OperatingSystem,
    Platform,
)
from models.specs import PrivilegeRequirement
from package_managers.base import AdapterError
from package_managers.linux import Pacman
from package_managers.pacman_inspection import PacmanInspector
from scripts.qualify_native import disposable_guard, manager_version
from services.catalog.loader import load_catalog
from services.support import pending_native_qualification
from system.commands import CommandResult


class UnixActionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs = [
            s
            for p in load_catalog()
            for s in p.install_specs
            if s.backend in {"homebrew", "pacman", "apt"}
        ]
        cls.fzf = next(
            s for s in cls.specs if s.backend == "pacman" and s.native_id == "fzf"
        )
        cls.host = Platform(
            OperatingSystem.LINUX,
            Architecture.X86_64,
            LinuxDistribution("arch", LinuxFamily.ARCH),
        )

    def test_only_exercised_actions_pass_policy(self):
        for action in (Action.INSTALL, Action.UNINSTALL, Action.UPGRADE):
            expected = {("apt", "git")}
            if action != Action.UPGRADE:
                expected |= {
                    ("apt", "cmake"),
                    ("pacman", "fzf"),
                    ("homebrew", "ripgrep"),
                }
            self.assertEqual(
                {
                    (s.backend, s.native_id)
                    for s in self.specs
                    if pending_native_qualification(s, action) is None
                },
                expected,
            )

    def test_scope_cannot_be_widened_by_catalog_changes(self):
        for spec in self.specs:
            if pending_native_qualification(spec, Action.INSTALL):
                continue
            for altered in (
                replace(spec, review=None),
                replace(spec, privilege=PrivilegeRequirement.NATIVE_PROMPT),
                replace(spec, source=replace(spec.source, trust=TrustLevel.UNKNOWN)),
                replace(spec, source=replace(spec.source, url="https://example.org/")),
                replace(
                    spec,
                    support=replace(
                        spec.support,
                        architectures=(Architecture.ARM64, Architecture.X86_64),
                    ),
                ),
            ):
                self.assertIsNotNone(
                    pending_native_qualification(altered, Action.INSTALL)
                )
        other = replace(
            self.fzf, support=replace(self.fzf.support, distributions=("cachyos",))
        )
        self.assertIsNotNone(pending_native_qualification(other, Action.INSTALL))

    def test_pacman_smoke_needs_disposable_arch_root_and_approval(self):
        env = {"DEV_SETUP_DISPOSABLE_CONTAINER": "1"}
        disposable_guard(
            "pacman", self.host, env, container=True, root=True, approved=True
        )
        for container, root, approved in [
            (False, True, True),
            (True, False, True),
            (True, True, False),
        ]:
            with self.assertRaises(ValueError):
                disposable_guard(
                    "pacman",
                    self.host,
                    env,
                    container=container,
                    root=root,
                    approved=approved,
                )
        self.assertEqual(
            manager_version("pacman", "\n .--. Pacman v7.1.0 - libalpm v16.0.1"),
            "7.1.0",
        )

    def setUp(self):
        self.row = "extra|fzf|1.2-1|x86_64|" + "a" * 64
        self.metadata = "Conflicts With  : None\nReplaces        : None\n"
        self.runner = Mock()
        self.runner.run.side_effect = self.read
        self.reader = PacmanInspector(
            Pacman(self.host, find=lambda name: str(Path.cwd() / name)), self.runner
        )

    def read(self, command, **kwargs):
        self.assertFalse(command.requires_consent)
        self.assertIn(command.argv[1], ("-Si", "-Sp", "-Rp"))
        data = self.metadata if command.argv[1] == "-Si" else self.row
        return CommandResult(command.preview(), utc_now(), utc_now(), 0, data)

    def test_install_binds_payload_and_rejects_replacements(self):
        review = self.reader.review(self.fzf, Action.INSTALL)
        self.assertEqual(review.version, "1.2-1")
        self.row = self.row[:-1] + "b"
        self.assertNotEqual(
            review.fingerprint, self.reader.review(self.fzf, Action.INSTALL).fingerprint
        )
        self.metadata = self.metadata.replace("None", "other")
        with self.assertRaises(AdapterError):
            self.reader.review(self.fzf, Action.INSTALL)

    def test_ambiguous_or_unreviewed_transaction_is_rejected(self):
        row = self.row
        for self.row in (
            "",
            row + "\n" + row,
            row.replace("extra", "core"),
            row.replace("fzf", "other"),
            row.replace("x86_64", "any"),
            row[:-1],
        ):
            with self.assertRaises(AdapterError):
                self.reader.review(self.fzf, Action.INSTALL)

    def test_remove_only_selected_package_and_refuse_upgrade(self):
        self.row = "fzf|1.2-1|x86_64\n"
        self.assertIsNone(self.reader.review(self.fzf, Action.UNINSTALL).version)
        self.row += "other|2|x86_64\n"
        for action in (Action.UNINSTALL, Action.UPGRADE):
            with self.assertRaises(AdapterError):
                self.reader.review(self.fzf, action)
