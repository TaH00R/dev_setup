"""The nine Workbench destinations, in navigation order."""

from textual.app import ComposeResult

from .dashboard import Dashboard
from .explore import Explore
from .history import History
from .installed import Installed
from .profiles import Profiles
from .queue import Queue
from .runtimes import Runtimes
from .settings import Settings
from .updates import Updates

PAGES = (
    "Dashboard",
    "Explore",
    "Installed",
    "Updates",
    "Queue",
    "Presets",
    "Runtimes",
    "History",
    "Settings",
)
LABELS = {"Presets": "Profiles"}
# Pages that begin a visual group in the navigation list.
GROUPS = ("Presets", "History")


def pages() -> ComposeResult:
    yield Dashboard("dashboard")
    yield Explore("explore")
    yield Installed("installed")
    yield Updates("updates")
    yield Queue("queue")
    yield Profiles("presets")
    yield Runtimes("runtimes")
    yield History("history")
    yield Settings("settings")
