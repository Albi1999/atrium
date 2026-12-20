"""The fake Workspace server is test infrastructure for every suite: it gets tests too."""

from datetime import date

import pytest
from testkit.fake_workspace_mcp import _matches, load_dataset

DATA = load_dataset(date(2026, 3, 16))
BY_ID = {m["id"]: m for m in DATA.emails}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("is:unread", {"m1", "m2"}),
        ("newer_than:1d", {"m1", "m2", "m3", "m4", "m5"}),
        ("newer_than:1d -category:promotions -category:updates", {"m1", "m2", "m5"}),
        ("from:priya", {"m1", "m6"}),
        ("ACME", {"m1", "m6"}),
        ("subject:budget", {"m2"}),
        ("newer_than:4h", {"m1"}),
    ],
)
def test_gmail_query_subset(query: str, expected: set[str]) -> None:
    assert {i for i, m in BY_ID.items() if _matches(m, query)} == expected


def test_relative_dates_resolve_against_today() -> None:
    events = {e["id"]: e for e in DATA.events}
    assert events["e1"]["start"] == "2026-03-16T09:30"
    assert events["e4"]["start"] == "2026-03-18T10:00"
    tasks = {t["id"]: t for t in DATA.tasks}
    assert tasks["t2"]["due"] == "2026-03-15"  # overdue
