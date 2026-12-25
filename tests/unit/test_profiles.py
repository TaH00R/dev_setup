"""Profile comparison, inventory snapshots, browsing filters and stored profiles."""

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from models.environment import (
    Manifest,
    ManifestPackage,
    ProjectConfigChoice,
    RuntimeRequest,
    SourcePreference,
)
from models.inventory import InstalledPackage
from models.package import PackageVersion
from models.platform import Architecture, OperatingSystem, Platform
from package_managers.base import AdapterError
from persistence.store import SCHEMA_VERSION, DesktopSettings, StateError, StateStore
from runtimes.adapters import Mise, Rustup, Uv
from services.browse import Toolbox, ToolState, filter_views
from services.desktop import observed_version
from services.manifests import manifest_json, parse_manifest
from services.profiles import DriftState, compare_profile, inventory_manifest
from tests.fixtures.desktop import DesktopFixture
from tests.fixtures.lifecycle import restore_v4_tables


class ProfileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fixture = DesktopFixture(self.root)
        which = mock.patch("services.inventory.shutil.which", return_value=None)
        which.start()
        self.addCleanup(which.stop)

    def tools(self):
        services = self.fixture.services
        return Toolbox(services, services.refresh(threading.Event()))

    def drift(self, manifest, facts=None):
        report = compare_profile(manifest, self.tools(), facts)
        return report, {item.id: item for item in report.items}

    def test_every_drift_state_is_reported_with_a_reason(self):
        self.fixture.install("git", "1.0")
        self.fixture.install("cmake", "1.0")
        report, items = self.drift(
            Manifest(
                "All",
                (
                    ManifestPackage("git"),
                    ManifestPackage("cmake", PackageVersion("9.9")),
                    ManifestPackage("jq"),
                    ManifestPackage("dotnet-sdk"),
                    ManifestPackage("not-in-catalog"),
                    ManifestPackage("ripgrep", platforms=("windows",)),
                ),
                (
                    RuntimeRequest("uv", "python", "3.14.0"),
                    RuntimeRequest("mise", "node", "24.0.0"),
                ),
                configurations=(ProjectConfigChoice("python", "3.14.0"),),
            ),
            {("uv", "python"): ("3.14.0",)},
        )
        self.assertEqual(
            {key: item.state for key, item in items.items()},
            {
                "git": DriftState.INSTALLED,
                "cmake": DriftState.MISMATCH,
                "jq": DriftState.MISSING,
                "dotnet-sdk": DriftState.UNSUPPORTED,
                "not-in-catalog": DriftState.UNSUPPORTED,
                "ripgrep": DriftState.NOT_APPLICABLE,
                "uv/python": DriftState.INSTALLED,
                "mise/node": DriftState.UNKNOWN,
                "python": DriftState.SEPARATE,
            },
        )
        self.assertTrue(all(item.reason for item in report.items))
        self.assertEqual((report.ready, report.total), (2, 7))
        self.assertFalse(report.matches)
        self.assertTrue(items["jq"].selectable)
        # Homebrew cannot select exact versions, so the mismatch is not actionable.
        self.assertFalse(items["cmake"].selectable)
        self.assertIn("exact version", items["cmake"].blocked)
        self.assertFalse(self.fixture.mutations)

    def test_failed_inventory_is_unknown_and_never_missing(self):
        from models.errors import ErrorCode

        self.fixture.inventory_error = ErrorCode.COMMAND_FAILED
        report, items = self.drift(Manifest("One", (ManifestPackage("git"),)))
        self.assertEqual(items["git"].state, DriftState.UNKNOWN)
        self.assertFalse(items["git"].selectable)
        self.assertFalse(report.matches)

    def test_comparison_before_a_scan_makes_no_claim(self):
        report = compare_profile(
            Manifest("One", (ManifestPackage("git"),)),
            Toolbox(self.fixture.services, None),
        )
        self.assertEqual(report.items[0].state, DriftState.UNKNOWN)
        self.assertIn("Not compared", report.summary)

    def test_source_preference_is_not_silently_replaced(self):
        self.fixture.install("git", "1.0")
        wanted = ManifestPackage("git", sources=(SourcePreference("winget", "winget"),))
        _, items = self.drift(Manifest("Other source", (wanted,)))
        self.assertNotEqual(items["git"].state, DriftState.INSTALLED)
        self.assertFalse(items["git"].selectable)

    def test_inventory_snapshot_round_trips_without_paths_or_unknown_apps(self):
        self.fixture.install("git", "1.0")
        self.fixture.installed["private-app"] = InstalledPackage("private-app", ("3",))
        snapshot = self.tools().snapshot
        plain = inventory_manifest(snapshot, "Mine")
        exact = inventory_manifest(snapshot, "Mine", pin_versions=True)
        self.assertEqual([p.package_id for p in plain.packages], ["git"])
        self.assertIsNone(plain.packages[0].version)
        self.assertEqual(exact.packages[0].version.value, "1.0")
        self.assertEqual(exact.packages[0].sources[0].backend, "homebrew")
        for manifest, schema in ((plain, 1), (exact, 2)):
            text = manifest_json(manifest)
            self.assertEqual(json.loads(text)["schema_version"], schema)
            self.assertEqual(parse_manifest(text), manifest)
            self.assertNotIn("private-app", text)
            self.assertNotIn(str(self.root), text)
        self.assertTrue(compare_profile(exact, self.tools()).matches)

    def test_manifest_parser_rejects_malformed_and_unknown_data(self):
        good = json.loads(manifest_json(Manifest("Ok", (ManifestPackage("git"),))))
        for change in (
            {"schema_version": 99},
            {"unexpected": True},
            {"packages": "git"},
            {"name": ""},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_manifest(json.dumps({**good, **change}))
        for raw in ("", "[]", "{", "null", "[" * 5000):
            with self.subTest(raw=raw[:5]), self.assertRaises(ValueError):
                parse_manifest(raw)

    def test_filters_keep_relevance_and_report_states(self):
        self.fixture.install("git", "1.0")
        views = self.tools().views()
        self.assertEqual(filter_views(views), views)
        installed = filter_views(views, state="installed")
        self.assertEqual([v.package.id for v in installed], ["git"])
        self.assertEqual(filter_views(views, sort="status")[0].package.id, "git")
        names = [v.package.name.casefold() for v in filter_views(views, sort="name")]
        self.assertEqual(names, sorted(names))
        only = filter_views(views, backend="winget", state="unsupported")
        self.assertTrue(only)
        self.assertTrue(all(v.state == ToolState.UNSUPPORTED for v in only))

    def test_path_observations_expose_only_a_version_token(self):
        self.assertEqual(
            observed_version("tool 1.2.3 (/home/someone/.local/bin)"), ("1.2.3",)
        )
        self.assertEqual(observed_version("built in /home/someone"), ())

    def test_saved_profiles_persist_and_reject_name_conflicts(self):
        path = self.root / "state.sqlite3"
        store = StateStore(path)
        first = Manifest("Team", (ManifestPackage("git"),))
        store.save_profile(first)
        with self.assertRaises(StateError):
            store.save_profile(Manifest("TEAM", ()))
        store.save_profile(Manifest("Other", ()))
        with self.assertRaises(StateError):
            store.save_profile(Manifest("other", ()), replacing="Team")
        renamed = Manifest("Group", first.packages)
        store.save_profile(renamed, replacing="Team")
        store.close()
        store = StateStore(path)
        self.addCleanup(store.close)
        self.assertEqual({p.name for p in store.load_profiles()}, {"Group", "Other"})
        store.delete_profile("Other")
        with self.assertRaises(StateError):
            store.delete_profile("Other")
        self.assertEqual(store.load_profiles(), (renamed,))

    def test_version_four_state_migrates_without_losing_settings(self):
        path = self.root / "state.sqlite3"
        store = StateStore(path)
        store.save_settings(DesktopSettings("light", 400, False))
        store.close()
        with closing(sqlite3.connect(path)) as database:
            restore_v4_tables(database)
            database.execute("PRAGMA user_version=4")
            database.commit()
        store = StateStore(path)
        self.addCleanup(store.close)
        self.assertEqual(
            store.load_settings(), DesktopSettings("light", 400, False, "auto")
        )
        self.assertEqual(store.load_profiles(), ())
        store.save_settings(DesktopSettings("contrast", 250, True, "ascii"))
        with closing(sqlite3.connect(path)) as database:
            self.assertEqual(
                database.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION
            )

    def test_runtime_version_listing_is_host_specific_or_refused(self):
        host = Platform(OperatingSystem.LINUX, Architecture.X86_64)

        def find(name):
            return str(self.root / name)

        uv = Uv(host, find=find)
        rows = [
            {"key": f"cpython-{v}-{o}-{a}-gnu", "version": v}
            for v, o, a in (
                ("3.14.1", "linux", "x86_64"),
                ("3.9.20", "linux", "x86_64"),
                ("3.13.1", "linux", "aarch64"),
                ("3.12.1", "windows", "x86_64"),
            )
        ]
        self.assertEqual(uv.parse_available(json.dumps(rows)), ("3.14.1", "3.9.20"))
        for bad in ("{}", "x", '[{"key": 1}]'):
            with self.subTest(bad=bad), self.assertRaises(AdapterError):
                uv.parse_available(bad)
        for manager in (Mise(host, find=find), Rustup(host, find=find)):
            with self.assertRaises(AdapterError):
                manager.parse_available("[]")
