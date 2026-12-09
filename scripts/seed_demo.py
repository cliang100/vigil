"""Fills a SQLite database with a week of demo checks, so the status page has something to show.

    venv/bin/python scripts/seed_demo.py demo.db            # write the database
    venv/bin/python scripts/seed_demo.py demo.db --serve    # write it and serve it on :8000

The data is relative to the moment the script runs: two resolved incidents, one still open,
a slow spell on one monitor and the odd failed check that doesn't open an incident. --serve runs
the app without the scheduler, so the fake targets are never actually checked.
"""

import argparse
import asyncio
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import insert

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vigil.config import HttpMonitor, MonitorSpec, TcpMonitor, TlsMonitor  # noqa: E402
from vigil.db import Base, Check, Incident, Monitor, connect, create_tables, now  # noqa: E402
from vigil.incidents import Tracker  # noqa: E402

WEEK = timedelta(days=7)


@dataclass
class Outage:
    start: timedelta  # how long before now it started
    length: timedelta | None  # None: still going
    error: str


@dataclass
class Demo:
    spec: MonitorSpec
    latency: float  # typical latency in ms
    outages: list[Outage]
    blips: int = 0  # single failed checks over the week, too short to open an incident
    blip_error: str = ""
    # (start, length) before now during which latency runs several times higher
    slow: tuple[timedelta, timedelta] | None = None


def h(hours: float) -> timedelta:
    return timedelta(hours=hours)


DEMOS = [
    Demo(
        HttpMonitor(name="Website", url="https://www.example.com", interval=60),
        latency=140,
        outages=[],
        blips=5,
        blip_error="Timed out after 10s",
    ),
    Demo(
        HttpMonitor(
            name="Checkout API", url="https://api.example.com/v2/health", interval=60, timeout=5
        ),
        latency=85,
        outages=[Outage(timedelta(minutes=23), None, "HTTP 503")],
        blips=2,
        blip_error="HTTP 502",
    ),
    Demo(
        HttpMonitor(name="Search API", url="https://search.example.com/healthz", interval=60),
        latency=210,
        outages=[],
        slow=(h(11), h(2.5)),
    ),
    Demo(
        TcpMonitor(name="Orders database", host="orders-db.internal", port=5432, interval=30),
        latency=2.5,
        outages=[
            Outage(h(3 * 24 + 4.3), timedelta(minutes=47), "Connection failed: Connection refused")
        ],
    ),
    Demo(
        HttpMonitor(
            name="Payments webhook",
            url="https://hooks.example.com/payments/ping",
            method="POST",
            interval=60,
        ),
        latency=320,
        outages=[Outage(h(7.2), timedelta(minutes=18), "Timed out after 10s")],
        blips=3,
        blip_error="HTTP 504",
    ),
    Demo(
        TlsMonitor(name="shop.example.com certificate", host="shop.example.com", interval=3600),
        latency=95,
        outages=[],
    ),
]


def results(demo: Demo, t: datetime, rng: random.Random):
    """Yields (at, ok, latency_ms, error) for every check over the last week."""
    step = timedelta(seconds=demo.spec.interval)
    count = int(WEEK / step)
    blips = set(rng.sample(range(count), demo.blips))
    for n in range(count):
        at = t - WEEK + n * step
        ago = t - at
        down = next(
            (
                o
                for o in demo.outages
                if o.start >= ago and (o.length is None or ago > o.start - o.length)
            ),
            None,
        )
        latency = demo.latency * rng.lognormvariate(0, 0.25)
        if demo.slow and demo.slow[0] >= ago > demo.slow[0] - demo.slow[1]:
            latency *= rng.uniform(4, 7)
        if down:
            timed_out = down.error.startswith("Timed out")
            yield at, False, None if timed_out else round(latency, 1), down.error
        elif n in blips:
            yield at, False, None, demo.blip_error
        else:
            yield at, True, round(latency, 1), None


async def seed(url: str) -> None:
    engine, sessions = connect(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await create_tables(engine)
    rng = random.Random(7)
    t = now()
    async with sessions() as s, s.begin():
        for demo in DEMOS:
            # "api" so the monitors survive the app's sync with whatever config file it loads.
            monitor = Monitor(name=demo.spec.name, spec=demo.spec.model_dump(), source="api")
            s.add(monitor)
            await s.flush()
            tracker = Tracker(demo.spec.fail_after, demo.spec.recover_after)
            checks, incident = [], None
            for at, ok, latency, error in results(demo, t, rng):
                checks.append(
                    dict(monitor_id=monitor.id, at=at, ok=ok, latency_ms=latency, error=error)
                )
                match tracker.record(ok):
                    case "opened":
                        incident = Incident(monitor_id=monitor.id, opened_at=at, cause=error)
                        s.add(incident)
                    case "resolved":
                        incident.resolved_at = at
            await s.execute(insert(Check), checks)
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", default="demo.db", help="SQLite file to (re)create")
    parser.add_argument("--serve", action="store_true", help="serve it afterwards")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    url = f"sqlite+aiosqlite:///{Path(args.path).resolve()}"
    asyncio.run(seed(url))
    print(f"Seeded {args.path}")
    if args.serve:
        import uvicorn

        from vigil.app import Settings, create_app

        app = create_app(
            Settings(config_path=None, database_url=url, run_checks=False, title="Acme status")
        )
        uvicorn.run(app, port=args.port)


if __name__ == "__main__":
    main()
