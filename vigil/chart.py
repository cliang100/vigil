"""Geometry for the response-time chart on the monitor page.

Everything is in percent of the plot area, so the template can draw lines in an SVG with
viewBox="0 0 100 100" stretched to any width, and place the axis labels as HTML that doesn't
stretch with it.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vigil.db import utc

BUCKETS = 288  # five minutes each over a day; one point per check would be noise at this width


@dataclass
class Chart:
    lines: list[str] = field(default_factory=list)  # SVG polyline points, split at gaps
    y_ticks: list[tuple[float, str]] = field(default_factory=list)  # (percent from top, label)
    x_ticks: list[tuple[float, str]] = field(default_factory=list)  # (percent from left, label)
    failures: list[float] = field(default_factory=list)  # left edge of buckets with a failure
    incidents: list[tuple[float, float]] = field(default_factory=list)  # (left, width)
    p50: float | None = None  # percent from top
    p95: float | None = None
    bucket_width: float = 100 / BUCKETS


def nice_step(top: float) -> float:
    """A round gridline step that splits 0..top into at most five parts."""
    raw = top / 5
    magnitude = 10 ** math.floor(math.log10(raw))
    return next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)


def ms(value: float) -> str:
    if value >= 1000:
        return f"{value / 1000:.3g} s"
    return f"{value:.3g} ms"


def latency_chart(
    checks: list[tuple[datetime, bool, float | None]],
    incidents: list[tuple[datetime, datetime | None]],
    start: datetime,
    end: datetime,
    p50: float | None,
    p95: float | None,
) -> Chart:
    width = (end - start) / BUCKETS
    sums = [0.0] * BUCKETS
    counts = [0] * BUCKETS
    failed = [False] * BUCKETS
    for at, ok, latency in checks:
        i = (utc(at) - start) // width
        if not 0 <= i < BUCKETS:
            continue
        if ok and latency is not None:
            sums[i] += latency
            counts[i] += 1
        failed[i] = failed[i] or not ok
    means = [s / c if c else None for s, c in zip(sums, counts, strict=True)]
    chart = Chart()
    present = [m for m in means if m is not None]
    if not present:
        return chart

    peak = max(max(present), p95 or 0) * 1.1
    step = nice_step(peak)
    top = step * math.ceil(peak / step)

    def y(v: float) -> float:
        return round(100 - 100 * v / top, 2)

    stretch: list[str] = []
    for i, mean in enumerate(means):
        if mean is None:
            if stretch:
                chart.lines.append(" ".join(stretch))
            stretch = []
            continue
        stretch.append(f"{round((i + 0.5) * 100 / BUCKETS, 2)},{y(mean)}")
    if stretch:
        chart.lines.append(" ".join(stretch))

    chart.y_ticks = [(y(v), ms(v)) for v in (step * k for k in range(round(top / step) + 1))]
    hour = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while hour < end:
        if hour.hour % 4 == 0:
            chart.x_ticks.append((round(100 * (hour - start) / (end - start), 2), f"{hour:%H:%M}"))
        hour += timedelta(hours=1)
    chart.failures = [round(i * 100 / BUCKETS, 3) for i, f in enumerate(failed) if f]
    for opened, resolved in incidents:
        a = max(utc(opened), start)
        b = min(utc(resolved) if resolved else end, end)
        if a < b:
            left = 100 * (a - start) / (end - start)
            chart.incidents.append((round(left, 2), round(100 * (b - a) / (end - start), 2)))
    chart.p50 = y(p50) if p50 is not None else None
    chart.p95 = y(p95) if p95 is not None else None
    return chart
