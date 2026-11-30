from datetime import timedelta

import respx
from sqlalchemy import select

from vigil.config import Alert, HttpMonitor, TcpMonitor
from vigil.db import Check, Incident, Monitor, now
from vigil.incidents import Tracker
from vigil.notify import duration
from vigil.scheduler import Scheduler, sync_config

URL = "https://svc.test/health"


async def add_monitor(db, spec):
    async with db() as s, s.begin():
        row = Monitor(name=spec.name, spec=spec.model_dump(), source="config")
        s.add(row)
    return row.id


@respx.mock
async def test_records_checks_opens_and_resolves_an_incident_with_alerts(db, client):
    hook = respx.post("https://hooks.test/x").respond(200)
    health = respx.get(URL)
    spec = HttpMonitor(name="svc", url=URL, fail_after=2, recover_after=1)
    monitor_id = await add_monitor(db, spec)
    sched = Scheduler(db, [Alert(type="webhook", url="https://hooks.test/x")], client)
    sched.trackers[monitor_id] = tracker = Tracker(spec.fail_after, spec.recover_after)

    health.respond(500)
    await sched.tick(monitor_id, spec)
    assert not hook.called
    await sched.tick(monitor_id, spec)
    assert tracker.down
    assert hook.call_count == 1
    assert hook.calls[0].request.content.startswith(b'{"event":"opened"')

    health.respond(200)
    await sched.tick(monitor_id, spec)
    assert hook.call_count == 2

    async with db() as s:
        checks = (await s.scalars(select(Check).order_by(Check.id))).all()
        incident = await s.scalar(select(Incident))
    assert [c.ok for c in checks] == [False, False, True]
    assert incident.cause == "HTTP 500" and incident.resolved_at is not None


async def test_a_broken_alert_channel_doesnt_break_the_check(db, client):
    spec = TcpMonitor(name="closed", host="127.0.0.1", port=1, fail_after=1, timeout=2)
    monitor_id = await add_monitor(db, spec)
    sched = Scheduler(db, [Alert(type="slack", url="http://127.0.0.1:1/nope")], client)
    sched.trackers[monitor_id] = Tracker(1, 1)
    result = await sched.tick(monitor_id, spec)
    assert not result.ok
    async with db() as s:
        assert await s.scalar(select(Incident.cause)) == result.error


async def test_sync_config_adds_updates_and_removes_only_config_monitors(db):
    a = TcpMonitor(name="a", host="x", port=1)
    b = TcpMonitor(name="b", host="y", port=2)
    await sync_config(db, [a, b])
    async with db() as s, s.begin():
        s.add(Monitor(name="from-api", spec=a.model_dump() | {"name": "from-api"}, source="api"))
    await sync_config(db, [a.model_copy(update={"port": 9})])
    async with db() as s:
        rows = {m.name: m for m in await s.scalars(select(Monitor))}
    assert set(rows) == {"a", "from-api"}
    assert rows["a"].parsed.port == 9


async def test_prunes_checks_older_than_retention(db, client):
    monitor_id = await add_monitor(db, TcpMonitor(name="a", host="x", port=1))
    async with db() as s, s.begin():
        s.add(Check(monitor_id=monitor_id, ok=True, at=now() - timedelta(days=40)))
        s.add(Check(monitor_id=monitor_id, ok=True, at=now()))
    assert await Scheduler(db, [], client, retention_days=30).prune() == 1


def test_duration_wording():
    assert duration(timedelta(seconds=20)) == "under a minute"
    assert duration(timedelta(minutes=5)) == "5m"
    assert duration(timedelta(minutes=125)) == "2h 5m"
