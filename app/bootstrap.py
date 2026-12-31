"""Wire the terminal interface to the existing core; no imports run native commands."""

from models.diagnostics import DiagnosticCode, DiagnosticComponent
from models.platform import OperatingSystem
from services.catalog.loader import load_catalog
from services.catalog.service import CatalogService
from services.desktop import DesktopServices
from services.discovery import DiscoveryService
from services.inventory import Inspector, InventoryReader, InventorySource
from system.diagnostics import record_diagnostic
from system.platform import detect_platform
from system.runner import CommandRunner


def create_services() -> DesktopServices:
    from package_managers.apt import APT
    from package_managers.discovery import providers_for
    from package_managers.homebrew import Homebrew
    from package_managers.inspection import (
        APTInspector,
        HomebrewInspector,
        NativeInspector,
    )
    from package_managers.inventory import ReadOnlyInventory
    from package_managers.linux import Pacman
    from package_managers.pacman_inspection import PacmanInspector
    from package_managers.registry import adapters_for
    from package_managers.winget import WinGet
    from package_managers.winget_inspection import WinGetInspector

    host = detect_platform()
    runner = CommandRunner()
    adapters = adapters_for(host)
    inspectors: list[Inspector] = []
    sources: list[InventorySource] = []
    verification_readers: list[InventoryReader] = []
    inventory_runner = CommandRunner(capture_bytes=8 * 1024 * 1024)
    reader: NativeInspector
    for adapter in adapters:
        if isinstance(adapter, APT):
            reader = APTInspector(adapter, inventory_runner)
            inspectors.append(reader)
        elif isinstance(adapter, Homebrew):
            reader = HomebrewInspector(adapter, inventory_runner)
            inspectors.append(reader)
        elif isinstance(adapter, Pacman):
            reader = PacmanInspector(adapter, inventory_runner)
            inspectors.append(reader)
        elif isinstance(adapter, WinGet):
            reader = WinGetInspector(adapter, inventory_runner)
            inspectors.append(reader)
        else:
            reader = ReadOnlyInventory(adapter, inventory_runner)
            verification_readers.append(reader)
        sources.append(InventorySource(adapter.id, reader.inventory))
    if host.os == OperatingSystem.WINDOWS:
        from system.software import windows_applications

        sources.append(InventorySource("windows-registry", windows_applications))
    catalog = CatalogService(load_catalog())
    return DesktopServices(
        catalog,
        host,
        adapters,
        tuple(inspectors),
        runner,
        DiscoveryService(catalog, host, providers_for(adapters, runner)),
        inventory_sources=tuple(sources),
        verification_readers=tuple(verification_readers),
    )


def launch() -> int:
    import sys

    from app.tui.app import DevSetupApp
    from system.state import default_state_path

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(
            "Open Dev Setup in an interactive terminal, or use catalog commands / --smoke-test.",
            file=sys.stderr,
        )
        return 1
    try:
        services = create_services()
    except Exception:
        record_diagnostic(DiagnosticCode.STARTUP_FAILED, DiagnosticComponent.STARTUP)
        print(
            "The catalog or platform could not be loaded. Run catalog validate.",
            file=sys.stderr,
        )
        return 1
    DevSetupApp(services, state_path=default_state_path()).run()
    return 0
