from datetime import UTC, datetime, timedelta

import pytest

from vigil.db import Check
from vigil.stats import (
    HISTORY_SLOTS,
    HISTORY_WIDTH,
    Summary,
    failure_runs,
    history,
    history_end,
    overview,
    percentiles,
    state,
)

END = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
START = END - HISTORY_SLOTS * HISTORY_WIDTH
MINUTE = timedelta(minutes=1)


def at(segment: int, minute: int = 0) -> datetime:
    return START + segment * HISTORY_WIDTH + timedelta(minutes=minute)


def test_history_end_sits_on_a_fixed_grid():
    t = datetime(2026, 12, 9, 12, 5, 30, tzinfo=UTC)
    end = history_end(t)
    assert end == datetime(2026, 12, 9, 12, 16, tzinfo=UTC)
    assert history_end(t + timedelta(minutes=10)) == end
    assert history_end(end) == end + HISTORY_WIDTH


def test_history_counts_checks_per_segment():
    rows = [(at(0, 1), True, 10.0), (at(0, 5), False, None), (at(89, 15), True, 10.0)]
    segments = history(rows, [], END, MINUTE)
    assert len(segments) == HISTORY_SLOTS
    assert segments[0].start == START and segments[-1].end == END
    assert (segments[0].checks, segments[0].failed, segments[0].uptime) == (2, 1, 50.0)
    assert segments[0].state == "degraded"
    assert segments[89].state == "operational" and segments[89].uptime == 100.0
    assert segments[1].state is None and segments[1].uptime is None


def test_a_check_covers_empty_segments_for_one_interval():
    hourly = timedelta(hours=1)
    rows = [(at(0, 0), True, 10.0), (at(10, 0), False, None)]
    states = [s.state for s in history(rows, [], END, hourly)]
    # Segments start every 16 minutes; a check covers those starting less than 90 minutes later.
    assert states[:7] == ["operational"] * 6 + [None]
    assert states[10:17] == ["degraded"] * 6 + [None]
    before = [(START - timedelta(minutes=30), True, 10.0)]
    assert [s.state for s in history(before, [], END, hourly)][:5] == ["operational"] * 4 + [None]


def test_history_ignores_checks_outside_the_window():
    rows = [(START - timedelta(seconds=1), False, None), (END, False, None)]
    assert all(s.checks == 0 for s in history(rows, [], END, MINUTE))


def test_an_overlapping_incident_marks_a_segment_as_outage():
    rows = [(at(i, 3), True, 10.0) for i in range(HISTORY_SLOTS)]
    incidents = [
        (at(10, 8), at(12, 1)),  # resolved in the third segment it touches
        (at(11, 0), at(11, 4)),  # a second incident inside segment 11
        (at(88, 2), None),  # still open
        (START - timedelta(hours=1), START),  # resolved exactly as the window starts
    ]
    segments = history(rows, incidents, END, MINUTE)
    outage = [i for i, s in enumerate(segments) if s.state == "outage"]
    assert outage == [10, 11, 12, 88, 89]
    assert segments[11].incidents == 2
    assert segments[0].incidents == 0


def test_history_accepts_naive_sqlite_datetimes():
    naive = at(5, 1).replace(tzinfo=None)
    segments = history([(naive, False, None)], [(naive, None)], END, MINUTE)
    assert segments[5].checks == 1 and segments[5].state == "outage"


def test_monitor_state():
    passed, failed = Check(ok=True), Check(ok=False)
    assert state(paused=True, last=failed, open_incident=True) == "maintenance"
    assert state(paused=False, last=None, open_incident=False) == "unknown"
    assert state(paused=False, last=passed, open_incident=True) == "outage"
    assert state(paused=False, last=failed, open_incident=False) == "degraded"
    assert state(paused=False, last=passed, open_incident=False) == "operational"


def summary(name: str, level: str) -> Summary:
    return Summary(
        1, name, "http", "", level == "maintenance", None, None, None, None, {}, None, level
    )


def test_overview_headlines():
    up = [summary("a", "operational"), summary("b", "operational")]
    assert overview(up).headline == "All systems operational"
    assert overview(up).detail == "2 of 2 monitors passing their checks."

    paused = overview([*up, summary("c", "maintenance")])
    assert paused.state == "operational" and paused.detail.endswith("Paused: c.")

    partial = overview([*up, summary("c", "outage"), summary("d", "degraded")])
    assert (partial.state, partial.headline) == ("outage", "Partial outage")
    assert partial.detail == "1 of 4 monitors down: c. Failing checks: d."

    major = overview([summary("a", "outage"), summary("p", "maintenance")])
    assert major.headline == "Major outage"

    assert overview([*up, summary("d", "degraded")]).state == "degraded"
    assert overview([summary("n", "unknown")]).state == "unknown"


def test_percentiles():
    assert percentiles([]) is None
    assert percentiles([42.0]) == (42.0, 42.0)
    assert percentiles([float(v) for v in range(1, 101)]) == pytest.approx((50.5, 95.05), abs=0.1)


def test_failure_runs_fold_repeated_errors():
    t = END
    failures = [
        (t, "HTTP 503"),
        (t - MINUTE, "HTTP 503"),
        (t - 2 * MINUTE, "HTTP 503"),
        (t - 3 * MINUTE, "Timed out after 10s"),
        (t - 60 * MINUTE, "Timed out after 10s"),  # same error, but an hour earlier
        (t - 61 * MINUTE, None),
    ]
    runs = failure_runs(failures, MINUTE)
    assert [(r.error, r.count) for r in runs] == [
        ("HTTP 503", 3),
        ("Timed out after 10s", 1),
        ("Timed out after 10s", 1),
        ("Failed", 1),
    ]
    assert (runs[0].first, runs[0].last) == (t - 2 * MINUTE, t)
