"""Strict native WinGet transaction evidence; no installer is downloaded or run."""

import hashlib
import json
import re
from dataclasses import replace
from threading import Event
from urllib.parse import urlsplit

from models.errors import ErrorCode
from models.inventory import Inventory, NativeReview
from models.package import PackageVersion
from models.planning import OperationAction
from models.specs import InstallSpec
from system.runner import CommandRunner

from .base import AdapterError, BackendAction
from .inspection import NativeInspector
from .inventory import ReadOnlyInventory
from .winget import WinGet


def _fail(message: str) -> AdapterError:
    return AdapterError(ErrorCode.VERIFICATION_FAILED, message)


class WinGetInspector(NativeInspector):
    def __init__(self, adapter: WinGet, runner: CommandRunner) -> None:
        super().__init__(adapter, runner)

    def inventory(self, cancel: Event | None = None) -> Inventory:
        return ReadOnlyInventory(self.adapter, self.runner).inventory(cancel)

    def review(
        self, spec: InstallSpec, action: OperationAction, cancel: Event | None = None
    ) -> NativeReview:
        if action not in {
            OperationAction.INSTALL,
            OperationAction.UPGRADE,
            OperationAction.UNINSTALL,
        }:
            raise AdapterError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Select an installation, upgrade or removal inspection.",
            )
        self.adapter.validate_spec(BackendAction(action.value), spec)
        base = self.adapter.show(spec)
        source = self.json(
            replace(
                base,
                argv=(
                    base.argv[0],
                    "source",
                    "export",
                    "--name",
                    "winget",
                    "--disable-interactivity",
                ),
            ),
            cancel,
        )
        expected = {
            "Name": "winget",
            "Arg": "https://cdn.winget.microsoft.com/cache",
            "Type": "Microsoft.PreIndexed.Package",
            "Identifier": "Microsoft.Winget.Source_8wekyb3d8bbwe",
            "Data": "Microsoft.Winget.Source_8wekyb3d8bbwe",
        }
        trust = source.get("TrustLevel")
        if (
            any(source.get(key) != value for key, value in expected.items())
            or not isinstance(trust, list)
            or not all(isinstance(value, str) for value in trust)
            or set(trust) != {"Trusted", "StoreOrigin"}
        ):
            raise _fail(
                "WinGet's configured source does not match the reviewed Microsoft community source."
            )
        if action == OperationAction.UPGRADE:
            # Only WinGet can decide version ordering, pins and source eligibility.
            query = replace(
                base,
                argv=(
                    base.argv[0],
                    "list",
                    "--id",
                    spec.native_id,
                    "--exact",
                    "--upgrade-available",
                    "--source",
                    "winget",
                    "--disable-interactivity",
                ),
            )
            output = self.read(query, cancel).strip()
            if output == "No installed package found matching input criteria.":
                reason = "WinGet offers no upgrade for this installed package."
                if spec.version:
                    raise AdapterError(ErrorCode.VERSION_MISMATCH, reason)
                return NativeReview(None, "no-winget-upgrade", (), skip_reason=reason)
            offer_lines = [line.split() for line in output.splitlines()]
            if len(offer_lines) < 3 or offer_lines[0] != [
                "Name",
                "Id",
                "Version",
                "Available",
            ]:
                raise _fail("WinGet returned an unsupported upgrade listing.")
            rows = [
                row
                for row in offer_lines[2:]
                if len(row) >= 4 and row[-3] == spec.native_id
            ]
            if len(rows) != 1:
                raise _fail("WinGet did not identify one exact upgrade offer.")
            offered = rows[0][-1]
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+:~_-]*", offered):
                raise _fail("WinGet returned an unsupported upgrade version.")
            if spec.version and spec.version.value != offered:
                raise AdapterError(
                    ErrorCode.VERSION_MISMATCH,
                    "WinGet does not offer the requested upgrade version.",
                )
            spec = replace(spec, version=PackageVersion(offered))
            base = self.adapter.show(spec)
        evidence: object
        changes: tuple[str, ...]
        if action == OperationAction.UNINSTALL:
            installed = self.inventory(cancel).get(spec.native_id)
            if installed is None or len(installed.versions) != 1:
                raise _fail(
                    "Removal inspection requires one unambiguous installed native version."
                )
            evidence = (expected, installed.native_id, installed.versions)
            version = None
            changes = (
                f"Remove {spec.native_id} at native version {installed.versions[0]} using WinGet's registered uninstaller.",
            )
        else:
            output = self.read(base, cancel)
            if len(output.encode("utf-8")) > 65536:
                raise _fail("WinGet metadata exceeded the supported inspection bound.")
            if any(ord(c) < 32 and c not in "\r\n\t" or ord(c) == 127 for c in output):
                raise _fail(
                    "WinGet metadata contains terminal controls or unsupported progress output."
                )
            lines = output.splitlines()
            if (
                not lines
                or re.fullmatch(
                    r"Found .+ \[" + re.escape(spec.native_id) + r"\]", lines[0]
                )
                is None
            ):
                raise _fail(
                    "WinGet did not return one exact package in the supported English metadata format."
                )
            versions = [
                line[len("Version: ") :]
                for line in lines
                if line.startswith("Version: ")
            ]
            if (
                len(versions) != 1
                or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+:~_-]*", versions[0]) is None
            ):
                raise _fail("WinGet did not resolve one safe exact candidate version.")
            version = versions[0]
            if spec.version and spec.version.value != version:
                raise _fail(
                    "WinGet resolved a different candidate version from the request."
                )
            if lines.count("Installer:") != 1:
                raise _fail("WinGet did not report one selected installer.")
            installer = lines[lines.index("Installer:") + 1 :]
            fields = {}
            for key in ("Installer Type", "Installer Url", "Installer SHA256"):
                values = [
                    line[len("  " + key + ": ") :]
                    for line in installer
                    if line.startswith("  " + key + ": ")
                ]
                if len(values) != 1 or not values[0]:
                    raise _fail("WinGet installer metadata is missing or ambiguous.")
                fields[key] = values[0]
            try:
                url = urlsplit(fields["Installer Url"])
                valid_url = (
                    url.scheme == "https"
                    and bool(url.hostname)
                    and not url.username
                    and not url.password
                    and url.fragment in ("", "winget")
                    and url.port in (None, 443)
                    and "\\" not in fields["Installer Url"]
                    and not any(c.isspace() for c in fields["Installer Url"])
                )
            except ValueError:
                valid_url = False
            if not valid_url:
                raise _fail(
                    "WinGet installer metadata must identify a credential-free HTTPS location."
                )
            if re.fullmatch(r"[0-9a-fA-F]{64}", fields["Installer SHA256"]) is None:
                raise _fail("WinGet did not report a valid installer SHA-256.")
            if (
                re.fullmatch(
                    r"[a-z][a-z0-9-]{0,31}(?: \([a-z][a-z0-9-]{0,31}\))?",
                    fields["Installer Type"],
                )
                is None
            ):
                raise _fail("WinGet reported an unsupported installer type format.")
            # Fingerprint the complete output, including native dependency and
            # agreement sections. Any metadata drift requires a new review.
            evidence = (expected, lines)
            changes = (
                f"Native {action.value} {spec.native_id} at exact version {version}.",
                "Selected installer type: " + fields["Installer Type"],
                "Native installer URL: " + fields["Installer Url"],
                "Native installer SHA256: " + fields["Installer SHA256"].lower(),
                "Native dependency/installer details: "
                + " | ".join(line.strip() for line in installer),
            )
        fingerprint = hashlib.sha256(
            json.dumps(evidence, sort_keys=True).encode()
        ).hexdigest()
        return NativeReview(
            version,
            fingerprint,
            changes
            + (
                "WinGet/native installers may change dependencies, files, PATH, registry, services and restart requirements; exact file-level effects are unavailable.",
                "Scope and installer selection follow native WinGet policy. No source/package agreements are accepted automatically and elevation remains a native prompt.",
                "This inspection is not native mutation qualification or proof of historical download provenance; no rollback is implemented.",
            ),
        )
