"""Portable collections and explicit project-local file changes."""

import hashlib
import json
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from uuid import uuid4

from models.environment import (
    ConfigPlan,
    EnvironmentChoice,
    Manifest,
    ManifestPackage,
    ProjectConfigChoice,
)
from models.platform import Platform
from models.specs import InstallSpec
from services.catalog.service import CatalogService
from services.manifests import EnvironmentError as EnvironmentError
from services.manifests import load_manifest as load_manifest
from services.manifests import save_manifest as save_manifest
from services.manifests import validated as _validated
from services.planning import Planner
from services.records import PackageRequest, ReviewedPlan


@dataclass(frozen=True)
class ManifestPreview:
    manifest: Manifest
    reviewed: ReviewedPlan
    unsupported: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not self.unsupported and self.reviewed.plan.ready


@dataclass(frozen=True)
class Resolution:
    """One portable choice on one host. A preference is never silently replaced."""

    spec: InstallSpec | None
    reason: str = ""
    applicable: bool = True


def resolve_package(
    package: ManifestPackage, catalog: CatalogService, host: Platform
) -> Resolution:
    if package.platforms and host.os.value not in package.platforms:
        return Resolution(
            None,
            f"This profile limits the item to {', '.join(package.platforms)}.",
            False,
        )
    definition = catalog.get(package.package_id)
    if definition is None:
        return Resolution(None, "This ID is not in the curated catalog.")
    compatible = tuple(s for s in definition.install_specs if s.support.supports(host))
    if not compatible:
        return Resolution(
            None, "No reviewed mapping exists for this system. Nothing was substituted."
        )
    if package.sources:
        preferred = {(s.backend, s.source_id) for s in package.sources}
        chosen = tuple(s for s in compatible if (s.backend, s.source.id) in preferred)
        if not chosen:
            return Resolution(
                None,
                "The preferred source is not reviewed for this system. Available here: "
                + ", ".join(f"{s.backend}/{s.source.id}" for s in compatible)
                + ". Nothing was substituted.",
            )
        compatible = chosen
    if len(compatible) > 1:
        return Resolution(
            None,
            "Several reviewed sources match. Choose one: "
            + ", ".join(f"{s.backend}/{s.source.id}" for s in compatible)
            + ".",
        )
    return Resolution(compatible[0])


def preview_manifest(
    manifest: Manifest, planner: Planner, cancel: Event | None = None
) -> ManifestPreview:
    requests = []
    unsupported = []
    for package in manifest.packages:
        if not package.sources and not package.platforms:
            requests.append(PackageRequest(package.package_id, version=package.version))
            continue
        resolution = resolve_package(package, planner.catalog, planner.host)
        if resolution.spec is not None:
            requests.append(
                PackageRequest(
                    package.package_id,
                    backend=resolution.spec.backend,
                    source_id=resolution.spec.source.id,
                    version=package.version,
                )
            )
        elif resolution.applicable:
            unsupported.append(f"{package.package_id}: {resolution.reason}")
    reviewed = planner.preview(tuple(requests), cancel=cancel)
    unsupported.extend(issue.message for issue in reviewed.plan.issues)
    if manifest.runtimes:
        unsupported.append(
            "Runtime selections require separate native-manager review; package installation does not execute them."
        )
    if manifest.configurations or manifest.environment:
        unsupported.append(
            "Project configuration requires a selected local project and separate file consent."
        )
    return ManifestPreview(manifest, reviewed, tuple(unsupported))


def starter_presets() -> tuple[Manifest, ...]:
    rows = (
        ("General Developer", ("git", "vscode", "ripgrep"), "Reviewed everyday tools."),
        (
            "C/C++ Developer",
            ("git", "gcc", "cmake", "vscode"),
            "Compiler and build tools; debugger and platform SDK selection remain separate.",
        ),
        (
            "Python Developer",
            ("git", "python", "uv", "vscode"),
            "Python and uv; project dependencies are managed separately.",
        ),
        (
            "Backend Developer",
            ("git", "nodejs", "postgresql"),
            "Backend starter subset; database initialization and credentials remain separate.",
        ),
        (
            "Frontend Developer",
            ("git", "nodejs", "vscode"),
            "Node.js starter subset; framework tooling remains separate.",
        ),
        (
            "Java/Spring Developer",
            ("git", "java", "vscode"),
            "JDK starter subset; Maven is available separately in Explore; Gradle and Spring tooling are not curated.",
        ),
        (
            "Flutter/Mobile Developer",
            ("git", "android-platform-tools", "vscode"),
            "Mobile starter subset; Flutter, full Android SDK and Xcode are not included.",
        ),
        (
            "Data Science / ML",
            ("git", "python", "uv"),
            "Python starter subset; Jupyter, scientific libraries and GPU drivers are not included.",
        ),
        (
            "DevOps / Cloud",
            ("git", "github-cli"),
            "Cloud starter subset; provider CLIs and container platform selection remain separate.",
        ),
        (
            "Systems Programming",
            ("git", "gcc", "cmake", "ripgrep"),
            "Systems starter subset; Rust toolchains require separate runtime-manager review.",
        ),
    )
    return tuple(
        Manifest(
            name, tuple(ManifestPackage(p) for p in packages), description=description
        )
        for name, packages, description in rows
    )


HEADER = "# Managed by Dev Setup (project-local)\n"


def _safe(path: Path) -> None:
    for item in (path, *path.parents):
        if item.exists() or item.is_symlink():
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(
                info, "st_file_attributes", 0
            ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                raise EnvironmentError(
                    "Project configuration refuses symbolic links and reparse points."
                )
            if item == path and stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
                raise EnvironmentError(
                    "Project configuration refuses hard-linked files."
                )


def _read(path: Path) -> tuple[str | None, str | None]:
    _safe(path)
    if not path.exists():
        return None, None
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise EnvironmentError("Existing project configuration exceeds its size limit.")
    return hashlib.sha256(data).hexdigest(), data.decode("utf-8")


class ProjectConfigService:
    def __init__(self) -> None:
        self._plans: dict[str, ConfigPlan] = {}

    def _preview(
        self,
        project: Path,
        filename: str,
        content: str,
        digest: str | None,
        previous: str | None,
        notes: tuple[str, ...] = (),
    ) -> ConfigPlan:
        plan = ConfigPlan(
            str(uuid4()), project, project / filename, content, digest, previous, notes
        )
        self._plans[plan.id] = plan
        return plan

    @staticmethod
    def _project(project: Path) -> Path:
        project = project.absolute()
        _safe(project)
        if not project.is_dir():
            raise EnvironmentError("Select an existing project directory.")
        return project

    @_validated
    def preview(self, project: Path, kind: str, version: str) -> ConfigPlan:
        choice = ProjectConfigChoice(kind, version)
        project = self._project(project)
        filename = {
            "python": ".python-version",
            "rust": "rust-toolchain.toml",
            "mise-python": "mise.toml",
            "mise-node": "mise.toml",
        }[choice.kind]
        digest, previous = _read(project / filename)
        if kind == "python":
            if previous is not None:
                ProjectConfigChoice("python", previous.strip())
            content = version + "\n"
        elif kind == "rust":
            if previous is not None:
                old = self._managed(previous, "[toolchain]\n", {"channel", "profile"})
                if set(old) != {"channel", "profile"} or old["profile"] != "minimal":
                    raise EnvironmentError(
                        "Existing Rust configuration contains unmanaged settings."
                    )
                ProjectConfigChoice("rust", old["channel"])
            content = (
                HEADER
                + "[toolchain]\nchannel = "
                + json.dumps(version)
                + '\nprofile = "minimal"\n'
            )
        else:
            values = self._managed(previous, "[tools]\n", {"python", "node"})
            for key, value in values.items():
                ProjectConfigChoice(f"mise-{key}", value)
            values[kind.removeprefix("mise-")] = version
            content = (
                HEADER
                + "[tools]\n"
                + "".join(
                    f"{key} = {json.dumps(value)}\n"
                    for key, value in sorted(values.items())
                )
            )
        return self._preview(
            project,
            filename,
            content,
            digest,
            previous,
            (
                "Changes only the reviewed project file; runtime installation is separate.",
            ),
        )

    @staticmethod
    def _managed(
        previous: str | None, section: str, allowed: set[str]
    ) -> dict[str, str]:
        if previous is None:
            return {}
        if not previous.startswith(HEADER + section):
            raise EnvironmentError(
                "Existing configuration is not managed by Dev Setup."
            )
        values = {}
        for line in previous[len(HEADER + section) :].splitlines():
            key, sep, raw = line.partition(" = ")
            if not sep or key not in allowed or key in values:
                raise EnvironmentError(
                    "Existing configuration contains unmanaged settings."
                )
            value = json.loads(raw)
            if not isinstance(value, str):
                raise EnvironmentError(
                    "Existing configuration contains unmanaged settings."
                )
            values[key] = value
        return values

    @_validated
    def preview_environment(
        self, project: Path, name: str, relative_path: str
    ) -> ConfigPlan:
        choice = EnvironmentChoice(name, relative_path)
        project = self._project(project)
        _safe(project / choice.relative_path)
        digest, previous = _read(project / ".dev-setup.env")
        values = self._managed(
            previous, "", {"JAVA_HOME", "PYTHONPATH", "GOPATH", "CARGO_HOME"}
        )
        for key, value in values.items():
            EnvironmentChoice(key, value)
        values[name] = relative_path
        content = HEADER + "".join(
            f"{key} = {json.dumps(value)}\n" for key, value in sorted(values.items())
        )
        return self._preview(
            project,
            ".dev-setup.env",
            content,
            digest,
            previous,
            (
                "Declarative project path choices only; this file is not automatically loaded into any shell or process.",
            ),
        )

    @_validated
    def apply(self, plan: ConfigPlan, confirmed: bool) -> Path:
        if confirmed is not True or self._plans.get(plan.id) != plan:
            raise EnvironmentError(
                "Applying configuration requires approval of an exact preview from this service."
            )
        self._project(plan.project)
        if (
            plan.path.parent != plan.project
            or _read(plan.path)[0] != plan.previous_digest
        ):
            raise EnvironmentError(
                "Project configuration changed; review a fresh preview."
            )
        # Recheck declared relative paths immediately before writing.
        if plan.path.name == ".dev-setup.env":
            for value in self._managed(
                plan.content, "", {"JAVA_HOME", "PYTHONPATH", "GOPATH", "CARGO_HOME"}
            ).values():
                _safe(plan.project / value)
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=plan.project, delete=False
            ) as stream:
                temporary = stream.name
                stream.write(plan.content)
                stream.flush()
                os.fsync(stream.fileno())
            if _read(plan.path)[0] != plan.previous_digest:
                raise EnvironmentError(
                    "Project configuration changed during write; review again."
                )
            os.replace(temporary, plan.path)
            temporary = None
            del self._plans[plan.id]
            return plan.path
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
