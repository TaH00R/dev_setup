"""Bundle/release contracts without native installations or signing credentials."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import build_tui, release_manifest, sign_bundle, tui_entry


class PackagingTests(unittest.TestCase):
    def test_standalone_checks_remove_host_python_and_isolate_state(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "extracted" / "DevSetup.exe"
            executable.parent.mkdir()
            executable.write_bytes(b"mocked executable, never executed")
            with (
                mock.patch("scripts.build_tui.subprocess.run") as run,
                mock.patch.dict(
                    os.environ,
                    {"PYTHONPATH": "host", "PYTHONHOME": "host", "VIRTUAL_ENV": "host"},
                ),
            ):
                build_tui.verify_standalone(executable)
            self.assertEqual(len(run.call_args_list), 4)
            self.assertEqual(
                [call.args[0][1:] for call in run.call_args_list],
                [
                    ["--version"],
                    ["catalog", "validate"],
                    ["--self-check"],
                    ["--smoke-test"],
                ],
            )
            for call in run.call_args_list:
                self.assertEqual(call.args[0][0], str(executable.resolve()))
                self.assertEqual(call.kwargs["env"]["PATH"], "")
                for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
                    self.assertNotIn(name, call.kwargs["env"])
                for name in (
                    "HOME",
                    "USERPROFILE",
                    "LOCALAPPDATA",
                    "APPDATA",
                    "XDG_CONFIG_HOME",
                    "XDG_DATA_HOME",
                    "XDG_STATE_HOME",
                ):
                    self.assertTrue(
                        Path(call.kwargs["env"][name]).is_relative_to(
                            call.kwargs["cwd"]
                        )
                    )
                self.assertFalse(call.kwargs["shell"])
                self.assertTrue(call.kwargs["check"])
                self.assertEqual(call.kwargs["timeout"], 60)
                self.assertNotEqual(Path(call.kwargs["cwd"]), executable.parent)

    def test_standalone_failure_stops_qualification_and_cleans_temporary_state(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "DevSetup"
            executable.write_bytes(b"mock")
            with mock.patch(
                "scripts.build_tui.subprocess.run",
                side_effect=subprocess.CalledProcessError(1, "mock"),
            ) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    build_tui.verify_standalone(executable)
            self.assertEqual(run.call_count, 1)
            self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists())

    def test_standalone_refuses_missing_executable_before_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch("scripts.build_tui.subprocess.run") as run:
                with self.assertRaises(FileNotFoundError):
                    build_tui.verify_standalone(Path(directory) / "missing")
                with self.assertRaises(ValueError):
                    build_tui.verify_standalone(Path(directory))
            run.assert_not_called()

    def test_source_terminal_smoke_uses_no_native_process_or_user_state(self):
        with (
            mock.patch(
                "subprocess.Popen", side_effect=AssertionError("native command")
            ),
            mock.patch("sqlite3.connect", side_effect=AssertionError("state write")),
        ):
            self.assertEqual(tui_entry.smoke_test(), 0)

    def test_unattended_frozen_check_failure_returns_nonzero_without_stderr(self):
        with (
            mock.patch.object(
                tui_entry, "self_check", side_effect=RuntimeError("synthetic error")
            ),
            mock.patch("sys.argv", ["DevSetup", "--smoke-test"]),
            mock.patch("sys.stderr", None),
        ):
            self.assertEqual(tui_entry.main(), 1)

    def test_archive_and_metadata_hardlinks_are_refused_without_modifying_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "dist" / "DevSetup").mkdir(parents=True)
            outside = root / "external-file"
            outside.write_bytes(b"must remain unchanged")
            host = build_tui.detect_platform()
            suffix = ".zip" if sys.platform in {"darwin", "win32"} else ".tar.gz"
            artifact = (
                root
                / "dist"
                / f"DevSetup-{build_tui.__version__}-{host.os.value}-{host.architecture.value}{suffix}"
            )
            for leaf in (artifact, artifact.with_name(artifact.name + ".json")):
                os.link(outside, leaf)
                with mock.patch.object(build_tui, "ROOT", root):
                    with self.assertRaises(ValueError):
                        build_tui.archive_bundle()
                self.assertEqual(outside.read_bytes(), b"must remain unchanged")
                leaf.unlink()

    def test_archive_publication_hashes_actual_bytes_and_replaces_regular_outputs(self):
        if sys.platform == "darwin":
            self.skipTest("macOS ditto packaging is a native CI gate")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            bundle = root / "dist" / "DevSetup"
            bundle.mkdir(parents=True)
            (bundle / "synthetic-not-executed.txt").write_bytes(b"bundle data")
            with mock.patch.object(build_tui, "ROOT", root):
                artifact = build_tui.archive_bundle()
                first = artifact.read_bytes()
                artifact = build_tui.archive_bundle()
            metadata = json.loads(
                artifact.with_name(artifact.name + ".json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                metadata["sha256"], hashlib.sha256(artifact.read_bytes()).hexdigest()
            )
            self.assertTrue(first)
            self.assertFalse(list((root / "dist").glob(".dev-setup-archive-*")))

    def test_archive_symlink_leaves_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "dist").mkdir()
            target = root / "private-file"
            target.write_bytes(b"preserve")
            link = root / "dist" / "archive.zip"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("Symlink creation is unavailable on this host")
            with mock.patch.object(build_tui, "ROOT", root):
                with self.assertRaises(ValueError):
                    build_tui.checked_leaf(link)
            self.assertEqual(target.read_bytes(), b"preserve")

    def test_source_self_check_uses_no_native_process_or_user_state(self):
        with (
            mock.patch(
                "subprocess.Popen", side_effect=AssertionError("native command")
            ),
            mock.patch("sqlite3.connect", side_effect=AssertionError("state write")),
        ):
            tui_entry.self_check()

    def test_preview_entry_point_reports_embedded_version(self):
        result = subprocess.run(
            [sys.executable, "scripts/tui_entry.py", "--version"],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        self.assertEqual(result.stdout.strip(), tui_entry.__version__)

    def test_cleanup_paths_reject_outside_repository_and_symlinks(self):
        with self.assertRaises(ValueError):
            build_tui.checked_directory(build_tui.ROOT.parent / "outside")
        with self.assertRaises(ValueError):
            build_tui.checked_directory(build_tui.ROOT)
        self.assertEqual(
            build_tui.checked_directory(build_tui.ROOT / "build" / "test-cache"),
            build_tui.ROOT / "build" / "test-cache",
        )

    def test_pyinstaller_uses_scoped_cache_and_no_shell(self):
        with mock.patch("scripts.build_tui.subprocess.run") as run:
            build_tui.run(["python", "-m", "PyInstaller"])
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertEqual(
            Path(run.call_args.kwargs["env"]["PYINSTALLER_CONFIG_DIR"]),
            build_tui.ROOT / "build" / "pyinstaller-cache",
        )

    def test_preview_and_mismatched_versions_cannot_be_signed(self):
        for current, value in (
            ("0.1.0.dev0", "0.1.0.dev0"),
            ("1.0.0", "999.0.0"),
            ("1.0.0;echo bad", "1.0.0;echo bad"),
        ):
            with (
                self.subTest(value=value),
                mock.patch.object(release_manifest, "__version__", current),
                self.assertRaises(ValueError),
            ):
                release_manifest.release_version(value)

    def test_missing_native_signing_configuration_fails_closed(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            for platform in ("win32", "darwin"):
                with mock.patch("scripts.sign_bundle.sys.platform", platform):
                    with self.assertRaises(ValueError):
                        sign_bundle.check_credentials()

    def test_windows_signing_uses_thumbprint_not_password_arguments(self):
        environment = {
            "DEV_SETUP_WINDOWS_CERT_SHA1": "1" * 40,
            "DEV_SETUP_TIMESTAMP_URL": "https://timestamp.example.test/",
        }
        with (
            mock.patch.dict(os.environ, environment, clear=True),
            mock.patch("scripts.sign_bundle.sys.platform", "win32"),
            mock.patch("scripts.sign_bundle.shutil.which", return_value="signtool.exe"),
            mock.patch("scripts.sign_bundle.subprocess.run") as run,
        ):
            self.assertTrue(
                sign_bundle.sign_bundle(Path("bundle"), Path("bundle/DevSetup.exe"))
            )
        calls = [call.args[0] for call in run.call_args_list]
        self.assertEqual(
            calls[0],
            [
                "signtool.exe",
                "sign",
                "/sha1",
                "1" * 40,
                "/fd",
                "SHA256",
                "/tr",
                "https://timestamp.example.test/",
                "/td",
                "SHA256",
                str(Path("bundle/DevSetup.exe")),
            ],
        )
        self.assertEqual(calls[1][1:4], ["verify", "/pa", "/all"])
        self.assertTrue(
            all(call.kwargs["shell"] is False for call in run.call_args_list)
        )

    def test_signed_feed_requires_all_platforms_and_checks_actual_archive_hashes(self):
        try:
            import cryptography  # noqa: F401
        except ImportError:
            self.skipTest("Optional signature dependency is absent")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for platform in ("windows", "macos", "linux"):
                filename = f"DevSetup-1.0.0-{platform}-x86_64.zip"
                content = (platform + "-synthetic-not-executed").encode()
                (root / filename).write_bytes(content)
                (root / (filename + ".json")).write_text(
                    json.dumps(
                        {
                            "version": "1.0.0",
                            "os": platform,
                            "architecture": "x86_64",
                            "filename": filename,
                            "sha256": hashlib.sha256(content).hexdigest(),
                            "size": len(content),
                            "signed": platform != "linux",
                        }
                    ),
                    encoding="utf-8",
                )
            with (
                mock.patch("scripts.release_manifest.__version__", "1.0.0"),
                mock.patch.dict(
                    os.environ, {"DEV_SETUP_RELEASE_SIGNING_KEY": "01" * 32}
                ),
            ):
                manifest, signature = release_manifest.produce(
                    root, "1.0.0", 3, "https://releases.example.test/stable/"
                )
                self.assertEqual(len(signature), 64)
                self.assertEqual(len(json.loads(manifest)["artifacts"]), 3)
                (root / "DevSetup-1.0.0-linux-x86_64.zip").write_bytes(b"modified")
                with self.assertRaises(ValueError):
                    release_manifest.produce(
                        root, "1.0.0", 3, "https://releases.example.test/stable/"
                    )
