"""Offline contract checks for every version-controlled catalog entry."""

import unittest

from models.package import SourceKind
from models.platform import (
    Architecture,
    LinuxDistribution,
    LinuxFamily,
    OperatingSystem,
    Platform,
)
from services.catalog.loader import load_catalog
from services.catalog.service import CatalogService


class ShippedCatalogTests(unittest.TestCase):
    def test_initial_package_set_and_platform_limits(self):
        packages = load_catalog()
        self.assertEqual(
            {package.id for package in packages},
            {
                "git",
                "python",
                "nodejs",
                "dotnet-sdk",
                "java",
                "gcc",
                "cmake",
                "vscode",
                "docker-desktop",
                "docker-engine",
                "postgresql",
                "github-cli",
                "uv",
                "go",
                "deno",
                "bun",
                "ninja",
                "neovim",
                "ripgrep",
                "android-platform-tools",
                "rustup",
                "llvm",
                "make",
                "git-lfs",
                "jq",
                "fzf",
                "tmux",
                "sqlite",
                "redis",
                "maven",
                "powershell",
            },
        )
        service = CatalogService(packages)
        for distro, version in [("ubuntu", "22.04"), ("debian", "24.04")]:
            host = Platform(
                OperatingSystem.LINUX,
                Architecture.X86_64,
                LinuxDistribution(distro, LinuxFamily.DEBIAN, version=version),
            )
            with self.subTest(distro=distro, version=version):
                self.assertFalse(service.browse(target=host, mapped_only=True))
        intel_mac = Platform(OperatingSystem.MACOS, Architecture.X86_64)
        self.assertFalse(service.browse(target=intel_mac, mapped_only=True))

    def test_later_windows_mappings_stay_gated_until_qualified(self):
        """Adding catalog metadata must never widen the reviewed mutation list."""
        from models.planning import OperationAction
        from services.support import pending_native_qualification

        reviewed = {
            spec.native_id
            for package in load_catalog()
            for spec in package.install_specs
            if spec.backend == "winget"
            and pending_native_qualification(spec, OperationAction.INSTALL) is None
        }
        self.assertEqual(len(reviewed), 19)
        self.assertNotIn("Rustlang.Rustup", reviewed)
        self.assertNotIn("Microsoft.PowerShell", reviewed)

    def test_docker_command_on_linux_is_not_reported_as_docker_desktop(self):
        desktop = CatalogService(load_catalog()).get("docker-desktop")
        self.assertEqual(
            {rule.support.os for rule in desktop.detection},
            {OperatingSystem.WINDOWS, OperatingSystem.MACOS},
        )

    def test_docker_products_and_database_side_effects_are_explicit(self):
        service = CatalogService(load_catalog())
        desktop = service.get("docker-desktop")
        engine = service.get("docker-engine")
        self.assertNotEqual(desktop.id, engine.id)
        self.assertEqual(engine.detection[0].executable, "dockerd")
        self.assertEqual(engine.detection[0].support.os, OperatingSystem.LINUX)
        self.assertEqual(
            {spec.support.os for spec in engine.install_specs}, {OperatingSystem.LINUX}
        )
        self.assertNotIn(
            OperatingSystem.LINUX, {spec.support.os for spec in desktop.install_specs}
        )
        notes = " ".join(note for spec in desktop.install_specs for note in spec.notes)
        self.assertIn("subscription", notes)
        self.assertIn("virtualization", notes)
        postgres = service.get("postgresql")
        for spec in postgres.install_specs:
            with self.subTest(backend=spec.backend):
                self.assertTrue(
                    any("data" in note or "cluster" in note for note in spec.notes)
                )

    def test_all_entries_have_reviewed_mappings_and_safe_detection(self):
        packages = load_catalog()
        self.assertTrue(packages)
        for package in packages:
            with self.subTest(package=package.id):
                self.assertTrue(package.install_specs)
                self.assertTrue(package.detection)
                self.assertTrue(package.license)
                self.assertTrue(package.vendor)
                for spec in package.install_specs:
                    self.assertIsNotNone(spec.review)
                    self.assertEqual(spec.source.kind, SourceKind.CURATED)
                    self.assertTrue(spec.source.url.startswith("https://"))
                    if spec.support.os == OperatingSystem.LINUX:
                        self.assertTrue(
                            spec.support.distribution_versions
                            or spec.support.distributions
                            in {("arch",), ("opensuse-tumbleweed",)}
                        )
                    host = Platform(
                        spec.support.os,
                        spec.support.architectures[0],
                        LinuxDistribution(
                            spec.support.distributions[0],
                            version=next(
                                iter(spec.support.distribution_versions), None
                            ),
                        )
                        if spec.support.os == OperatingSystem.LINUX
                        else None,
                    )
                    self.assertTrue(
                        any(
                            rule.support is None or rule.support.supports(host)
                            for rule in package.detection
                        )
                    )

    def test_language_and_runtime_ids_are_searchable_on_windows(self):
        service = CatalogService(load_catalog())
        target = Platform(OperatingSystem.WINDOWS, Architecture.X86_64)
        for package_id in ("python", "nodejs", "java", "gcc"):
            with self.subTest(package_id=package_id):
                matches = service.search(package_id, target=target)
                self.assertEqual(matches[0].package.id, package_id)
                self.assertTrue(matches[0].matching_specs)

    def test_sources_are_explicit_about_runtime_and_toolchain_differences(self):
        service = CatalogService(load_catalog())
        for package_id, phrase in [
            ("nodejs", "npm"),
            ("gcc", "Clang"),
            ("java", "JAVA_HOME"),
        ]:
            package = service.get(package_id)
            self.assertIn(
                phrase,
                " ".join(note for spec in package.install_specs for note in spec.notes),
            )

    def test_developer_tools_and_vscode_repository_limit(self):
        service = CatalogService(load_catalog())
        for package_id in ("git", "cmake", "vscode"):
            with self.subTest(package_id=package_id):
                self.assertIsNotNone(service.get(package_id))
        linux = Platform(
            OperatingSystem.LINUX,
            Architecture.X86_64,
            LinuxDistribution("ubuntu", LinuxFamily.DEBIAN, version="24.04"),
        )
        match = service.search("vscode", target=linux)[0]
        self.assertEqual(
            tuple(spec.backend for spec in match.matching_specs), ("flatpak",)
        )
        self.assertFalse(any(spec.backend == "apt" for spec in match.matching_specs))
        self.assertIn("Microsoft", match.package.license)

    def test_all_ten_catalog_groups_have_reviewed_starter_entries(self):
        categories = {package.category for package in load_catalog()}
        for group in (
            {"languages", "runtimes"},
            {"compilers", "build-tools"},
            {"editors"},
            {"databases"},
            {"containers"},
            {"cloud-devops"},
            {"api-network"},
            {"data-ml"},
            {"mobile"},
            {"utilities"},
        ):
            self.assertTrue(categories & group)
