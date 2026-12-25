"""WinGet exact-ID commands restricted to the reviewed community source."""

import ctypes
import os
import re
import shutil
from pathlib import Path

from models.errors import ErrorCode
from models.platform import OperatingSystem, Platform
from models.specs import InstallSpec, PrivilegeRequirement
from system.commands import Command

from .base import AdapterError, BackendAction, Capabilities, Finder, PackageManager


def find_winget(name: str) -> str | None:
    """Resolve App Installer's registered binary so review can hash the executable."""
    if os.name != "nt":
        return shutil.which(name)
    kernel = getattr(ctypes, "windll").kernel32  # Absent from non-Windows stubs.
    family = "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe"
    count = ctypes.c_uint32()
    length = ctypes.c_uint32()
    ref = ctypes.byref
    insufficient_buffer = 122
    packages = kernel.GetPackagesByPackageFamily
    if packages(family, ref(count), None, ref(length), None) == insufficient_buffer:
        names = (ctypes.c_wchar_p * count.value)()
        buffer = ctypes.create_unicode_buffer(length.value)
        if packages(family, ref(count), names, ref(length), buffer) == 0:
            for full_name in names:
                size = ctypes.c_uint32()
                path_for = kernel.GetPackagePathByFullName
                if path_for(full_name, ref(size), None) != insufficient_buffer:
                    continue
                directory = ctypes.create_unicode_buffer(size.value)
                if path_for(full_name, ref(size), directory) == 0:
                    candidate = Path(directory.value) / name
                    if candidate.is_file():
                        return str(candidate)
    return shutil.which(name)


class WinGet(PackageManager):
    id = "winget"
    os = OperatingSystem.WINDOWS
    executables = ("winget.exe",)
    capabilities = Capabilities(
        frozenset(BackendAction),
        frozenset({BackendAction.INSTALL, BackendAction.UPGRADE, BackendAction.SHOW}),
    )

    def __init__(self, host: Platform, *, find: Finder | None = None) -> None:
        super().__init__(host, find=find or find_winget)

    def validate_spec(self, action: BackendAction, spec: InstallSpec) -> None:
        super().validate_spec(action, spec)
        if (
            spec.source.id != "winget"
            or spec.source.url != "https://github.com/microsoft/winget-pkgs"
        ):
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Only the explicitly selected WinGet community source is supported.",
            )
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", spec.native_id) is None:
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION, "Invalid exact WinGet identifier."
            )

    def _build(
        self,
        action: BackendAction,
        paths: dict[str, str],
        spec: InstallSpec | None,
        query: str | None,
    ) -> Command:
        prefix = (paths["winget.exe"],)
        if action == BackendAction.VERSION:
            return self.request(prefix + ("--version",), action)
        base = prefix + (action.value if action != BackendAction.LIST else "list",)
        args: tuple[str, ...]
        if action == BackendAction.SEARCH:
            assert query is not None
            args = ("--query", query)
        elif action == BackendAction.LIST:
            args = ()
        else:
            assert spec is not None
            args = ("--id", spec.native_id, "--exact")
            if spec.version is not None:
                args += ("--version", spec.version.value)
        # Do not silently accept source/package agreements or bypass elevation.
        args += ("--source", "winget", "--disable-interactivity")
        return self.request(
            base + args,
            action,
            spec,
            privilege=PrivilegeRequirement.NATIVE_PROMPT
            if action
            in {BackendAction.INSTALL, BackendAction.UNINSTALL, BackendAction.UPGRADE}
            else PrivilegeRequirement.NONE,
        )
