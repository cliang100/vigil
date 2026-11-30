"""Runs every monitor on its own interval, records results and raises incidents."""

import asyncio
import logging
from datetime import timedelta

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from vigil.checks import Result, run_check
from vigil.config import Alert, MonitorSpec
from vigil.db import Check, Incident, Monitor, now, utc
from vigil.incidents import Tracker
from vigil.metrics import record_check, set_open_incidents
from vigil.notify import send_alerts

log = logging.getLogger("vigil.scheduler")


class Scheduler:
    def __init__(
        self,
        sessions: async_sessionmaker,
        alerts: list[Alert],
        client: httpx.AsyncClient,
        retention_days: int = 30,
    ):
        self.sessions = sessions
        self.alerts = alerts
        self.client = client
        self.retention = timedelta(days=retention_days)
        self.tasks: dict[int, asyncio.Task] = {}
        self.trackers: dict[int, Tracker] = {}

    async def start(self) -> None:
        async with self.sessions() as s:
            monitors = (await s.scalars(select(Monitor).where(Monitor.paused.is_(False)))).all()
            open_ids = set(
                await s.scalars(select(Incident.monitor_id).where(Incident.resolved_at.is_(None)))
            )
        set_open_incidents(len(open_ids))
        for m in monitors:
            self.watch(m.id, m.parsed, down=m.id in open_ids)
        self.tasks[0] = asyncio.create_task(self._prune_daily())

    def watch(self, monitor_id: int, spec: MonitorSpec, down: bool = False) -> None:
        self.unwatch(monitor_id)
        self.trackers[monitor_id] = Tracker(spec.fail_after, spec.recover_after, down=down)
        self.tasks[monitor_id] = asyncio.create_task(self._loop(monitor_id, spec))

    def unwatch(self, monitor_id: int) -> None:
        task = self.tasks.pop(monitor_id, None)
        if task:
            task.cancel()
        self.trackers.pop(monitor_id, None)

    async def stop(self) -> None:
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks.clear()

    async def _loop(self, monitor_id: int, spec: MonitorSpec) -> None:
        while True:
            try:
                await self.tick(monitor_id, spec)
            except Exception:
                # A database hiccup shouldn't kill this monitor's loop for good.
                log.exception("check of %s failed", spec.name)
            await asyncio.sleep(spec.interval)

    async def tick(self, monitor_id: int, spec: MonitorSpec) -> Result:
        result = await run_check(spec, self.client)
        record_check(spec.name, result.ok, result.latency_ms)
        tracker = self.trackers[monitor_id]
        transition = tracker.record(result.ok)
        at = now()
        down_for = None
        async with self.sessions() as s, s.begin():
            s.add(
                Check(
                    monitor_id=monitor_id,
                    at=at,
                    ok=result.ok,
                    latency_ms=result.latency_ms,
                    error=result.error,
                )
            )
            if transition == "opened":
                s.add(Incident(monitor_id=monitor_id, opened_at=at, cause=result.error or "down"))
            elif transition == "resolved":
                incident = await s.scalar(
                    select(Incident).where(
                        Incident.monitor_id == monitor_id, Incident.resolved_at.is_(None)
                    )
                )
                if incident:
                    incident.resolved_at = at
                    down_for = at - utc(incident.opened_at)
        if transition:
            await self._count_open()
            cause = result.error or ""
            log.info("%s %s %s", spec.name, transition, cause)
            await send_alerts(self.alerts, self.client, transition, spec.name, cause, at, down_for)
        return result

    async def _count_open(self) -> None:
        async with self.sessions() as s:
            rows = await s.scalars(select(Incident.id).where(Incident.resolved_at.is_(None)))
            set_open_incidents(len(rows.all()))

    async def prune(self) -> int:
        async with self.sessions() as s, s.begin():
            res = await s.execute(delete(Check).where(Check.at < now() - self.retention))
            return res.rowcount or 0

    async def _prune_daily(self) -> None:
        while True:
            try:
                await self.prune()
            except Exception:
                log.exception("pruning old checks failed")
            await asyncio.sleep(86_400)


async def sync_config(sessions: async_sessionmaker, specs: list[MonitorSpec]) -> None:
    """Makes the config-file monitors in the database match the file. API monitors are kept."""
    async with sessions() as s, s.begin():
        rows = {m.name: m for m in await s.scalars(select(Monitor))}
        wanted = {spec.name for spec in specs}
        for spec in specs:
            row = rows.get(spec.name)
            if row is None:
                s.add(Monitor(name=spec.name, spec=spec.model_dump(), source="config"))
            elif row.source == "config":
                row.spec = spec.model_dump()
            else:
                log.warning(
                    "%s is defined in the config and the API; keeping the API one", spec.name
                )
        gone = [m.id for m in rows.values() if m.source == "config" and m.name not in wanted]
        if gone:
            await s.execute(delete(Monitor).where(Monitor.id.in_(gone)))


async def set_paused(sessions: async_sessionmaker, monitor_id: int, paused: bool) -> None:
    async with sessions() as s, s.begin():
        await s.execute(update(Monitor).where(Monitor.id == monitor_id).values(paused=paused))
