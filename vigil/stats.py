"""Uptime, latency and incident summaries for the API and status page."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from vigil.db import Check, Incident, Monitor, now, utc

BAR_SLOTS = 48  # the status page's 24h bar, half an hour per slot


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
    # Per half hour over the last day: "up", "partial", "down" or None for no data.
    bar: list[str | None] = field(default_factory=list)
    latencies: list[float | None] = field(default_factory=list)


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
    day_start = t - timedelta(days=1)
    rows = (
        await s.execute(
            select(Check.at, Check.ok, Check.latency_ms).where(
                Check.monitor_id == m.id, Check.at >= day_start
            )
        )
    ).all()
    bar, latencies = slots(rows, day_start, timedelta(days=1) / BAR_SLOTS)
    spec = m.parsed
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
        bar=bar,
        latencies=latencies,
    )
