"""Create journaled fake native work; no manager commands or real app data."""

from uuid import uuid4

from models.lifecycle import LifecycleState
from models.operations import Operation
from services.lifecycle import package_run
from services.records import PackageRequest, PlanConsent


def active_run(fixture, store, packages=("git",)):
    reviewed = fixture.services.planner.preview(
        tuple(PackageRequest(package) for package in packages)
    )
    consent = PlanConsent(reviewed, True)
    operations = tuple(Operation(uuid4().hex, item) for item in reviewed.plan.items)
    run = package_run(reviewed, consent, operations, store)
    operation_id = operations[0].id
    for state in (
        LifecycleState.RESOLVING,
        LifecycleState.AWAITING_CONSENT,
        LifecycleState.INSTALLING,
    ):
        run.transition(operation_id, state)
    return run, operation_id


def restore_v4_tables(database):
    """Rebuild the exact settings table shipped before schema 5."""
    row = database.execute(
        "SELECT theme, search_delay_ms, live_search FROM settings"
    ).fetchone()
    database.execute("DROP TABLE profiles")
    database.execute("DROP TABLE settings")
    database.execute("""CREATE TABLE settings (
        singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
        theme TEXT NOT NULL CHECK(theme IN ('light','dark')),
        search_delay_ms INTEGER NOT NULL CHECK(search_delay_ms BETWEEN 150 AND 1000),
        live_search INTEGER NOT NULL CHECK(live_search IN (0,1)))""")
    database.execute("INSERT INTO settings VALUES(1,?,?,?)", row)
