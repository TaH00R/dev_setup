"""Current application entry point; catalog commands never launch installers."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from services.catalog.loader import load_catalog
from services.catalog.schema import CATEGORIES, CatalogValidationError
from services.catalog.service import CatalogService


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dev-setup",
        description="Dev Setup: manage developer tools in your terminal; bundled releases require no Python installation.",
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("tui", help="Open the terminal interface")
    from app import __version__

    parser.add_argument("--version", action="version", version=__version__)
    catalog = commands.add_parser(
        "catalog", help="Read or validate local package metadata"
    )
    catalog_commands = catalog.add_subparsers(dest="catalog_command", required=True)
    validate = catalog_commands.add_parser(
        "validate", help="Check all package definitions"
    )
    search = catalog_commands.add_parser(
        "search", help="Search the curated catalog offline"
    )
    search.add_argument(
        "query", nargs="?", default="", help="Name, tag or native package ID"
    )
    search.add_argument("--category", choices=sorted(CATEGORIES))
    for command in (validate, search):
        command.add_argument(
            "--directory", type=Path, help="Read another local catalog directory"
        )
    from app.cli import COMMANDS, add_commands

    add_commands(commands)
    commands.add_parser(
        "legacy", help="Open the preserved installer menu (can change your system)"
    )
    args = parser.parse_args(argv)
    if args.command is None and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        parser.print_help()
        return 0
    if args.command in {None, "tui"}:
        try:
            from app.bootstrap import launch

            return launch()
        except ModuleNotFoundError as error:
            if error.name is None or not error.name.startswith("textual"):
                raise
            print(
                "Source development needs requirements-tui.txt. Standalone releases bundle all runtime dependencies.",
                file=sys.stderr,
            )
            return 1
    if args.command == "legacy":
        if getattr(sys, "frozen", False):
            print(
                "The preserved legacy menu is source-only. Use the terminal workflows in this standalone build.",
                file=sys.stderr,
            )
            return 1
        # Keep old dependencies and installer import side effects out of normal
        # startup, catalog commands, and the UI-independent core.
        try:
            from app.legacy.cli import main as legacy_main
        except ModuleNotFoundError as error:
            if error.name not in {"requests", "distro"}:
                raise
            print(
                "The legacy menu needs its optional dependencies. Run: python -m pip install -r requirements.txt",
                file=sys.stderr,
            )
            return 1
        legacy_main()
        return 0
    if args.command in COMMANDS:
        from app.cli import run

        return run(args)
    try:
        packages = load_catalog(args.directory)
    except CatalogValidationError as error:
        print(f"Catalog validation failed: {error}", file=sys.stderr)
        return 1
    if args.catalog_command == "validate":
        count = sum(len(package.install_specs) for package in packages)
        print(f"Validated {len(packages)} packages and {count} reviewed mappings.")
        return 0
    matches = CatalogService(packages).search(args.query, category=args.category)
    if not matches:
        print("No packages found.")
    for match in matches:
        package = match.package
        print(f"{package.name} ({package.id})")
        print(f"  {package.summary}")
        for spec in package.install_specs:
            print(
                f"  {spec.support.os.value} / {spec.backend} / {spec.source.id}: {spec.native_id}"
            )
    if matches:
        print(
            "\nCatalog mappings describe reviewed metadata; backend availability and installability still need a plan."
        )
    return 0
