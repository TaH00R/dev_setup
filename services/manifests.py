"""Portable manifest codec shared by files, saved profiles and command output.

Schema 1 remains the written format whenever it can express a manifest, so older
versions keep reading those files. Schema 2 adds explicit source preferences and
platform limits. Unknown fields are refused in both versions.
"""

import errno
import json
import os
import stat
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

from models.environment import (
    EnvironmentChoice,
    Manifest,
    ManifestPackage,
    ProjectConfigChoice,
    RuntimeRequest,
    SourcePreference,
)
from models.errors import ErrorCode
from models.package import PackageVersion
from package_managers.base import AdapterError

LIMIT = 262144


class EnvironmentError(AdapterError):
    """Expected, safe-to-display refusal; never includes file contents or paths."""

    def __init__(self, message: str) -> None:
        super().__init__(ErrorCode.UNSUPPORTED_OPERATION, message)


P = ParamSpec("P")
T = TypeVar("T")


def validated(function: Callable[P, T]) -> Callable[P, T]:
    @wraps(function)
    def wrapped(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return function(*args, **kwargs)
        except EnvironmentError:
            raise
        except (ValueError, TypeError, RecursionError) as exc:
            raise EnvironmentError(
                "Invalid environment data; review the supported schema, exact versions and project paths."
            ) from exc

    return wrapped


def file_error_message(error: OSError) -> str:
    """Name the fixable cause without echoing a path or native exception text."""
    if isinstance(error, FileExistsError):
        return "A file already exists at that path. Choose a new filename; nothing was overwritten."
    if isinstance(error, FileNotFoundError):
        return "That file or its folder does not exist. Check the path and try again."
    if isinstance(error, IsADirectoryError):
        return "That path is a folder. Enter a filename."
    if isinstance(error, NotADirectoryError):
        return "Part of that path is a file, not a folder."
    if isinstance(error, PermissionError):
        return "Permission was denied for that path. Choose a location you can access."
    if error.errno == errno.ENOSPC:
        return "The disk is full. Free some space, then try again."
    return "The file could not be read or written. Check the location and try again."


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise EnvironmentError("Duplicate manifest keys are unsupported.")
        result[key] = value
    return result


def _fields(value: object, keys: set[str], schema: int = 1) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != keys:
        raise EnvironmentError(
            f"Manifest fields do not match schema version {schema}. "
            "Unknown fields are refused."
        )
    return value


def _bounded(value: object, limit: int = 200) -> list[Any]:
    if not isinstance(value, list) or len(value) > limit:
        raise EnvironmentError("Manifest collections must be bounded arrays.")
    return value


@validated
def parse_manifest(raw: str | bytes) -> Manifest:
    if len(raw.encode() if isinstance(raw, str) else raw) > LIMIT:
        raise EnvironmentError("Manifest exceeds 256 KiB.")
    try:
        document = json.loads(raw, object_pairs_hook=_object)
        schema = document.get("schema_version") if isinstance(document, dict) else None
        if type(schema) is not int or schema not in (1, 2):
            raise EnvironmentError(
                "Unsupported manifest schema version. This version reads schemas 1 and 2."
            )
        obj = _fields(
            document,
            {
                "schema_version",
                "name",
                "description",
                "packages",
                "runtimes",
                "configurations",
                "environment",
            },
            schema,
        )
        packages = []
        for value in _bounded(obj["packages"]):
            keys = {"id", "version"} | (
                {"sources", "platforms"} if schema == 2 else set()
            )
            item = _fields(value, keys, schema)
            version = item["version"]
            if version is not None:
                v = _fields(version, {"value", "channel"}, schema)
                version = PackageVersion(v["value"], v["channel"])
            packages.append(
                ManifestPackage(
                    item["id"],
                    version,
                    tuple(
                        SourcePreference(**_fields(s, {"backend", "source_id"}, schema))
                        for s in _bounded(item.get("sources", []), 16)
                    ),
                    tuple(_bounded(item.get("platforms", []), 3)),
                )
            )
        return Manifest(
            obj["name"],
            tuple(packages),
            tuple(
                RuntimeRequest(**_fields(v, {"manager", "runtime", "version"}, schema))
                for v in _bounded(obj["runtimes"])
            ),
            obj["description"],
            tuple(
                ProjectConfigChoice(**_fields(v, {"kind", "version"}, schema))
                for v in _bounded(obj["configurations"])
            ),
            tuple(
                EnvironmentChoice(**_fields(v, {"name", "relative_path"}, schema))
                for v in _bounded(obj["environment"])
            ),
        )
    except (TypeError, KeyError, RecursionError, UnicodeError) as exc:
        raise EnvironmentError("Invalid portable manifest.") from exc


def manifest_json(manifest: Manifest) -> str:
    schema = 2 if any(p.sources or p.platforms for p in manifest.packages) else 1
    packages: list[dict[str, object]] = []
    for p in manifest.packages:
        item: dict[str, object] = {
            "id": p.package_id,
            "version": None
            if p.version is None
            else {"value": p.version.value, "channel": p.version.channel},
        }
        if schema == 2:
            item["sources"] = [
                {"backend": s.backend, "source_id": s.source_id} for s in p.sources
            ]
            item["platforms"] = list(p.platforms)
        packages.append(item)
    raw = (
        json.dumps(
            {
                "schema_version": schema,
                "name": manifest.name,
                "description": manifest.description,
                "packages": packages,
                "runtimes": [
                    {"manager": r.manager, "runtime": r.runtime, "version": r.version}
                    for r in manifest.runtimes
                ],
                "configurations": [
                    {"kind": c.kind, "version": c.version}
                    for c in manifest.configurations
                ],
                "environment": [
                    {"name": e.name, "relative_path": e.relative_path}
                    for e in manifest.environment
                ],
            },
            indent=2,
            ensure_ascii=True,
        )
        + "\n"
    )
    if len(raw.encode()) > LIMIT:
        raise EnvironmentError("Manifest exceeds 256 KiB.")
    return raw


def checked_path(path: Path) -> Path:
    if not str(path).strip() or str(path) == ".":
        raise EnvironmentError("Enter a manifest file path.")
    if ".." in path.parts:
        raise EnvironmentError(
            "Paths containing '..' are refused. Enter the full destination path."
        )
    return path


def load_manifest(path: Path) -> Manifest:
    """Read one bounded regular file; links, pipes and devices are refused."""
    path = checked_path(path)
    if path.is_symlink():
        raise EnvironmentError(
            "Symbolic links are refused. Select the manifest itself."
        )
    if path.exists() and not stat.S_ISREG(path.stat().st_mode):
        raise EnvironmentError("Select a regular manifest file.")
    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise EnvironmentError("Select a regular manifest file.")
        raw = stream.read(LIMIT + 1)
    return parse_manifest(raw)


def save_manifest(manifest: Manifest, path: Path) -> None:
    raw = manifest_json(manifest)
    # Exclusive creation refuses existing files and dangling symbolic links.
    with checked_path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(raw)
