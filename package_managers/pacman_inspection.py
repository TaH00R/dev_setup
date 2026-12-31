"""Review one Arch Extra package against the current local sync database."""

import re
from dataclasses import replace
from threading import Event

from models.inventory import NativeReview
from models.planning import OperationAction
from models.specs import InstallSpec

from .inspection import _digest, _fail
from .inventory import ReadOnlyInventory


class PacmanInspector(ReadOnlyInventory):
    def review(
        self, spec: InstallSpec, action: OperationAction, cancel: Event | None = None
    ) -> NativeReview:
        show = self.adapter.show(spec)
        name = spec.native_id
        args: tuple[str, ...]
        if action == OperationAction.INSTALL:
            # Print only. Never refresh sync databases or perform partial upgrades.
            args = (
                "-Sp",
                "--needed",
                "--print-format",
                "%r|%n|%v|%a|%h",
                "--",
                "extra/" + name,
            )
            pattern = rf"extra\|{re.escape(name)}\|([0-9A-Za-z.+:~_-]+)\|x86_64\|[0-9a-f]{{64}}"
        elif action == OperationAction.UNINSTALL:
            args = ("-Rp", "--print-format", "%n|%v|%a", "--", name)
            pattern = rf"{re.escape(name)}\|([0-9A-Za-z.+:~_-]+)\|x86_64"
        else:
            raise _fail("Pacman requires a separate full system upgrade.")
        preview = replace(show, argv=(show.argv[0], *args))
        output = self.read(preview, cancel).removesuffix("\n")
        match = re.fullmatch(pattern, output)
        if not match:
            raise _fail(
                "Pacman must resolve exactly the selected x86_64 package without additional changes."
            )
        version = match[1]
        if action == OperationAction.UNINSTALL:
            return NativeReview(
                None,
                _digest(output),
                (
                    f"Remove installed {name} {version}. Pacman does not record its original repository.",
                ),
            )
        metadata = self.read(show, cancel)
        for label in ("Conflicts With", "Replaces"):
            if re.findall(rf"^{label} +: (.+)$", metadata, re.MULTILINE) != ["None"]:
                raise _fail("Pacman conflicts or replacements require separate review.")
        return NativeReview(
            version,
            _digest((output, metadata)),
            (
                f"Install extra/{name} {version} on an already up-to-date Arch system.",
                "No sync database refresh or system upgrade. Native hooks may run.",
            ),
        )
