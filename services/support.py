"""Workflow support is separate from adapter command construction and presence."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from models.package import SourceKind, TrustLevel
from models.planning import OperationAction
from models.platform import Architecture, OperatingSystem
from models.specs import InstallSpec, PlatformSupport, PrivilegeRequirement

MutationPolicy = Callable[[InstallSpec, OperationAction], str | None]


class SupportLevel(str, Enum):
    AVAILABLE = "available"
    COMMAND_ONLY = "command_only"
    READ_ONLY = "read_only"
    UNQUALIFIED = "unqualified"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class WorkflowSupport:
    backend: str
    action: OperationAction
    level: SupportLevel
    reason: str


def _reviewed_unix_action(spec: InstallSpec, action: OperationAction) -> bool:
    if spec.review is None or spec.source.kind != SourceKind.CURATED:
        return False
    install_remove = {OperationAction.INSTALL, OperationAction.UNINSTALL}
    if spec.backend == "homebrew":
        return (
            action in install_remove
            and spec.support
            == PlatformSupport(OperatingSystem.MACOS, (Architecture.ARM64,))
            and spec.native_id == "ripgrep"
            and spec.source.id == "homebrew-core"
            and spec.source.url == "https://github.com/Homebrew/homebrew-core"
            and spec.source.trust == TrustLevel.COMMUNITY_REPOSITORY
            and spec.privilege == PrivilegeRequirement.NONE
        )
    if (
        spec.source.trust != TrustLevel.OFFICIAL_REPOSITORY
        or spec.privilege != PrivilegeRequirement.REQUIRED
    ):
        return False
    if spec.backend == "pacman":
        return (
            action in install_remove
            and spec.support
            == PlatformSupport(OperatingSystem.LINUX, (Architecture.X86_64,), ("arch",))
            and spec.native_id == "fzf"
            and spec.source.id == "arch-extra"
            and spec.source.url == "https://archlinux.org/packages/"
        )
    if spec.backend == "apt":
        return (
            spec.support
            == PlatformSupport(
                OperatingSystem.LINUX, (Architecture.X86_64,), ("ubuntu",), ("24.04",)
            )
            and spec.source.id == "ubuntu-noble"
            and spec.source.url == "https://packages.ubuntu.com/noble/"
            and (
                (spec.native_id in {"cmake", "git"} and action in install_remove)
                or (spec.native_id == "git" and action == OperationAction.UPGRADE)
            )
        )
    return False


def pending_native_qualification(
    spec: InstallSpec, action: OperationAction
) -> str | None:
    if action == OperationAction.VERIFY or _reviewed_unix_action(spec, action):
        return None
    if (
        action
        in {OperationAction.INSTALL, OperationAction.UPGRADE, OperationAction.UNINSTALL}
        and spec.support.os == OperatingSystem.WINDOWS
        and spec.support.architectures == (Architecture.X86_64,)
        and spec.backend == spec.source.id == "winget"
        and spec.source.kind == SourceKind.CURATED
        and spec.source.url == "https://github.com/microsoft/winget-pkgs"
        and spec.review is not None
        and spec.native_id
        in {
            "astral-sh.uv",
            "GoLang.Go",
            "DenoLand.Deno",
            "Oven-sh.Bun",
            "Ninja-build.Ninja",
            "Neovim.Neovim",
            "BrechtSanders.WinLibs.POSIX.UCRT",
            "BurntSushi.ripgrep.MSVC",
            "Docker.DockerDesktop",
            "Git.Git",
            "GitHub.cli",
            "Google.PlatformTools",
            "Kitware.CMake",
            "Microsoft.VisualStudioCode",
            "PostgreSQL.PostgreSQL.17",
            "Python.Python.3.14",
            "OpenJS.NodeJS.LTS",
            "Microsoft.OpenJDK.21",
            "Microsoft.DotNet.SDK.10",
        }
    ):
        return None
    return (
        f"{spec.backend} {action.value} for {spec.native_id} from {spec.source.id} is awaiting native qualification for this platform and source. "
        "Search, inventory and read-only verification remain available."
    )


def workflow_support(
    backend: str,
    action: OperationAction,
    *,
    inspector: bool,
    command: bool,
    spec: InstallSpec | None = None,
) -> WorkflowSupport:
    if not inspector:
        return WorkflowSupport(
            backend,
            action,
            SupportLevel.COMMAND_ONLY if command else SupportLevel.UNSUPPORTED,
            "Discovery and command construction only; package management is unavailable.",
        )
    if action == OperationAction.VERIFY:
        return WorkflowSupport(
            backend,
            action,
            SupportLevel.READ_ONLY,
            "Read-only installed-package verification is implemented.",
        )
    if not command:
        return WorkflowSupport(
            backend,
            action,
            SupportLevel.UNSUPPORTED,
            "The native backend does not support this action.",
        )
    if spec and pending_native_qualification(spec, action) is None:
        return WorkflowSupport(
            backend,
            action,
            SupportLevel.AVAILABLE,
            f"Available with reviewed {spec.source.id} source and explicit consent.",
        )
    return WorkflowSupport(
        backend,
        action,
        SupportLevel.UNQUALIFIED,
        "Review and verification are implemented; native installation, update and removal qualification is pending.",
    )
