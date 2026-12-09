"""Uptime, latency and incident summaries for the API and status page."""

import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from vigil.db import Check, Incident, Monitor, now, utc

BAR_SLOTS = 48  # the API's 24h bar, half an hour per slot
HISTORY_SLOTS = 90
HISTORY_WIDTH = timedelta(minutes=16)  # 90 x 16 minutes is the last 24 hours
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass
class Segment:
    start: datetime
    end: datetime
    checks: int
    failed: int
    incidents: int
    uptime: float | None
    # "operational", "degraded" (failed checks, no incident), "outage" (an incident overlaps)
    # or None when there were no checks.
    state: str | None


@dataclass
class Summary:
    id: int
    name: str
    type: str
    target: str
    paused: bool
    up: bool | None
    last_checked: datetime | None
    latency_ms: float | None
    last_error: str | None
    uptime: dict[str, float | None]
    open_incident: datetime | None
    # "operational", "degraded", "outage", "maintenance" (paused) or "unknown" (never checked)
    state: str
    # Per half hour over the last day: "up", "partial", "down" or None for no data.
    bar: list[str | None] = field(default_factory=list)
    latencies: list[float | None] = field(default_factory=list)
    history: list[Segment] = field(default_factory=list)


async def uptime_since(s: AsyncSession, monitor_id: int, since: datetime) -> float | None:
    total, passed = (
        await s.execute(
            select(func.count(), func.sum(case((Check.ok, 1), else_=0))).where(
                Check.monitor_id == monitor_id, Check.at >= since
            )
        )
    ).one()
    return round(100 * passed / total, 2) if total else None


def slots(rows: list[tuple[datetime, bool, float | None]], start: datetime, width: timedelta):
    oks: list[list[bool]] = [[] for _ in range(BAR_SLOTS)]
    lat: list[list[float]] = [[] for _ in range(BAR_SLOTS)]
    for at, ok, latency in rows:
        i = int((utc(at) - start) / width)
        if 0 <= i < BAR_SLOTS:
            oks[i].append(ok)
            if latency is not None:
                lat[i].append(latency)
    bar = [None if not o else "up" if all(o) else "down" if not any(o) else "partial" for o in oks]
    latencies = [round(sum(v) / len(v), 1) if v else None for v in lat]
    return bar, latencies


def history_end(t: datetime) -> datetime:
    """The end of the current segment. Segments sit on a fixed grid so they don't shift between
    page loads; the last one is still filling up."""
    return EPOCH + ((t - EPOCH) // HISTORY_WIDTH + 1) * HISTORY_WIDTH


def history(
    rows: list[tuple[datetime, bool, float | None]],
    incidents: list[tuple[datetime, datetime | None]],
    end: datetime,
    interval: timedelta,
) -> list[Segment]:
    """Per-segment checks, failures and incidents. A monitor checked less often than once per
    segment still has a result covering the empty ones, so a check carries over into later
    segments for one interval (plus slack for a late run) instead of showing as no data."""
    start = end - HISTORY_SLOTS * HISTORY_WIDTH
    checks = [0] * HISTORY_SLOTS
    failed = [0] * HISTORY_SLOTS
    last: list[tuple[datetime, bool] | None] = [None] * HISTORY_SLOTS
    carried: tuple[datetime, bool] | None = None
    for at, ok, _ in sorted(rows, key=lambda r: utc(r[0])):
        i = (utc(at) - start) // HISTORY_WIDTH
        if i < 0:
            carried = (utc(at), ok)
        elif i < HISTORY_SLOTS:
            checks[i] += 1
            failed[i] += not ok
            last[i] = (utc(at), ok)
    segments = []
    for i in range(HISTORY_SLOTS):
        a = start + i * HISTORY_WIDTH
        b = a + HISTORY_WIDTH
        overlapping = sum(
            1
            for opened, resolved in incidents
            if utc(opened) < b and (resolved is None or utc(resolved) > a)
        )
        n, bad = checks[i], failed[i]
        if n:
            level = "degraded" if bad else "operational"
        elif carried and a - carried[0] < interval * 1.5:
            level = "operational" if carried[1] else "degraded"
        else:
            level = None
        if overlapping:
            level = "outage"
        uptime = round(100 * (n - bad) / n, 2) if n else None
        segments.append(Segment(a, b, n, bad, overlapping, uptime, level))
        carried = last[i] or carried
    return segments


def state(paused: bool, last: Check | None, open_incident: bool) -> str:
    if paused:
        return "maintenance"
    if last is None:
        return "unknown"
    if open_incident:
        return "outage"
    return "operational" if last.ok else "degraded"


async def summarize(s: AsyncSession, m: Monitor) -> Summary:
    t = now()
    last = await s.scalar(
        select(Check).where(Check.monitor_id == m.id).order_by(Check.at.desc()).limit(1)
    )
    opened = await s.scalar(
        select(Incident.opened_at).where(
            Incident.monitor_id == m.id, Incident.resolved_at.is_(None)
        )
    )
    end = history_end(t)
    since = end - HISTORY_SLOTS * HISTORY_WIDTH
    spec = m.parsed
    interval = timedelta(seconds=spec.interval)
    # Reaches back far enough for the 48-slot bar and for a check that covers the first segment.
    day_start = min(t - timedelta(days=1), since - interval * 1.5)
    rows = (
        await s.execute(
            select(Check.at, Check.ok, Check.latency_ms).where(
                Check.monitor_id == m.id, Check.at >= day_start
            )
        )
    ).all()
    incidents = (
        await s.execute(
            select(Incident.opened_at, Incident.resolved_at).where(
                Incident.monitor_id == m.id,
                Incident.opened_at < end,
                or_(Incident.resolved_at.is_(None), Incident.resolved_at > since),
            )
        )
    ).all()
    bar, latencies = slots(rows, t - timedelta(days=1), timedelta(days=1) / BAR_SLOTS)
    return Summary(
        id=m.id,
        name=m.name,
        type=spec.type,
        target=spec.target,
        paused=m.paused,
        # An open incident means down even if the very last check happened to pass.
        up=None if last is None else (last.ok and opened is None),
        last_checked=utc(last.at) if last else None,
        latency_ms=last.latency_ms if last else None,
        last_error=last.error if last and not last.ok else None,
        uptime={
            label: await uptime_since(s, m.id, t - span)
            for label, span in (
                ("24h", timedelta(days=1)),
                ("7d", timedelta(days=7)),
                ("30d", timedelta(days=30)),
            )
        },
        open_incident=utc(opened) if opened else None,
        state=state(m.paused, last, opened is not None),
        bar=bar,
        latencies=latencies,
        history=history(rows, incidents, end, interval),
    )


@dataclass
class Overview:
    state: str
    headline: str
    detail: str


def overview(summaries: list[Summary]) -> Overview:
    """The banner at the top of the status page. The page's script mirrors this for live updates."""
    total = len(summaries)
    names = {
        level: [m.name for m in summaries if m.state == level]
        for level in ("outage", "degraded", "maintenance", "unknown")
    }
    down, failing, paused = names["outage"], names["degraded"], names["maintenance"]
    parts = []
    if down:
        parts.append(f"{len(down)} of {total} monitors down: {', '.join(down)}.")
    if failing:
        parts.append(f"Failing checks: {', '.join(failing)}.")
    if paused:
        parts.append(f"Paused: {', '.join(paused)}.")
    checked = total - len(paused) - len(names["unknown"])
    if down:
        headline = "Major outage" if len(down) == checked else "Partial outage"
        return Overview("outage", headline, " ".join(parts))
    if failing:
        return Overview("degraded", "Degraded service", " ".join(parts))
    if not checked:
        return Overview("unknown", "Waiting for the first checks", " ".join(parts))
    parts.insert(0, f"{checked} of {total} monitors passing their checks.")
    return Overview("operational", "All systems operational", " ".join(parts))


def percentiles(values: list[float]) -> tuple[float, float] | None:
    """p50 and p95."""
    if not values:
        return None
    if len(values) == 1:
        return values[0], values[0]
    q = statistics.quantiles(values, n=100, method="inclusive")
    return round(q[49], 1), round(q[94], 1)


@dataclass
class FailureRun:
    error: str
    first: datetime
    last: datetime
    count: int


def failure_runs(
    failures: list[tuple[datetime, str | None]], interval: timedelta
) -> list[FailureRun]:
    """Folds failed checks, newest first, into runs of the same error, so twenty "HTTP 503"s in a
    row read as one line. A gap of more than 1.5 intervals between failures starts a new run."""
    runs: list[FailureRun] = []
    for at, error in failures:
        at, error = utc(at), error or "Failed"
        run = runs[-1] if runs else None
        if run and run.error == error and run.first - at <= interval * 1.5:
            run.first = at
            run.count += 1
        else:
            runs.append(FailureRun(error, at, at, 1))
    return runs
