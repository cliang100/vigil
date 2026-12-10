import re
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from vigil.app import Settings, by_day, create_app
from vigil.config import Config, TcpMonitor
from vigil.db import Check, Incident, Monitor, now

KEY = {"Authorization": "Bearer secret-key"}
NEW = {"name": "new", "type": "tcp", "host": "127.0.0.1", "port": 1}


@pytest.fixture
async def app(database_url):
    app = create_app(
        Settings(
            config_path=None,
            database_url=database_url,
            api_key="secret-key",
            run_checks=False,
            title="Acme status",
            config=Config(monitors=[TcpMonitor(name="db", host="db.test", port=5432)]),
        )
    )
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def api(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c


async def seed(app, name: str, results: list[bool], incident: bool = False):
    async with app.state.sessions() as s, s.begin():
        monitor = await s.scalar(select(Monitor).where(Monitor.name == name))
        for i, ok in enumerate(results):
            at = now() - timedelta(minutes=len(results) - i)
            s.add(
                Check(
                    monitor_id=monitor.id,
                    at=at,
                    ok=ok,
                    latency_ms=20 + i,
                    error=None if ok else "Connection failed",
                )
            )
        if incident:
            s.add(
                Incident(
                    monitor_id=monitor.id,
                    opened_at=now() - timedelta(minutes=2),
                    cause="Connection failed",
                )
            )


async def test_status_page_and_json_show_uptime_and_incidents(app, api):
    await seed(app, "db", [True, True, True, False], incident=True)
    page = await api.get("/")
    assert page.status_code == 200
    assert "Acme status" in page.text and "1 of 1 monitors down" in page.text
    assert "Ongoing" in page.text
    assert page.text.count('class="seg"') == 90
    assert 'href="/monitors/db"' in page.text
    assert '<span class="badge-text">Down</span>' in page.text

    [db] = (await api.get("/api/status")).json()
    assert db["target"] == "db.test:5432"
    assert db["uptime"]["24h"] == 75.0
    assert db["up"] is False and db["last_error"] == "Connection failed"
    assert len(db["bar"]) == 48
    assert db["state"] == "outage"
    assert len(db["history"]) == 90 and db["history"][-1]["state"] == "outage"
    # The four checks all land in the last slot or two; one failed, so it isn't all green.
    assert {"partial", "down"} & set(db["bar"])

    open_incidents = (await api.get("/api/incidents", params={"open": True})).json()
    assert [i["monitor"] for i in open_incidents] == ["db"]
    checks = (await api.get("/api/monitors/db/checks", params={"limit": 2})).json()
    assert [c["ok"] for c in checks] == [False, True]


async def test_empty_status_page_explains_how_to_add_monitors(database_url):
    app = create_app(Settings(database_url=database_url, run_checks=False))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as api:
            assert "No monitors yet" in (await api.get("/")).text


async def test_write_api_needs_the_key(api):
    assert (await api.post("/api/monitors", json=NEW)).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert (await api.post("/api/monitors", json=NEW, headers=bad)).status_code == 401


async def test_write_api_is_off_without_a_configured_key(database_url):
    app = create_app(Settings(database_url=database_url, run_checks=False))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as api:
            assert (await api.post("/api/monitors", json=NEW, headers=KEY)).status_code == 403


async def test_add_pause_resume_and_delete_monitors(api):
    added = await api.post("/api/monitors", json=NEW, headers=KEY)
    assert added.status_code == 201 and added.json()["interval"] == 60
    assert (await api.post("/api/monitors", json=NEW, headers=KEY)).status_code == 409
    invalid = {**NEW, "name": "x", "port": 70000}
    assert (await api.post("/api/monitors", json=invalid, headers=KEY)).status_code == 422

    assert (await api.post("/api/monitors/new/pause", headers=KEY)).json()["paused"] is True
    names = {m["name"]: m for m in (await api.get("/api/status")).json()}
    assert names["new"]["paused"] is True
    assert (await api.post("/api/monitors/new/resume", headers=KEY)).json()["paused"] is False

    assert (await api.delete("/api/monitors/db", headers=KEY)).status_code == 409
    assert (await api.delete("/api/monitors/new", headers=KEY)).status_code == 204
    assert (await api.get("/api/monitors/new/checks")).status_code == 404


async def test_health_and_metrics(api):
    assert (await api.get("/healthz")).json() == {"ok": True}
    metrics = await api.get("/metrics")
    assert "vigil_open_incidents" in metrics.text


async def test_status_page_makes_no_third_party_requests(app, api):
    await seed(app, "db", [True])
    page = (await api.get("/")).text
    assert re.findall(r'(?:src|href)="(?:https?:)?//', page) == []


async def test_fonts_are_served_locally(api):
    font = await api.get("/static/fonts/ibm-plex-sans-latin-400-normal.woff2")
    assert font.status_code == 200 and font.headers["content-type"] == "font/woff2"


async def test_monitor_page_shows_latency_failures_and_incidents(app, api):
    await seed(app, "db", [True, True, False, False, False], incident=True)
    page = await api.get("/monitors/db")
    assert page.status_code == 200
    assert "<h1>db</h1>" in page.text
    assert "TCP db.test:5432" in page.text
    assert 'class="series"' in page.text  # the latency line
    assert "p50 20.5 ms" in page.text  # the passing checks took 20 and 21 ms
    # Three failures in a row with the same error fold into one line.
    assert '<td class="num">3</td>' in page.text
    assert "Connection failed" in page.text and "so far" in page.text


async def test_monitor_page_for_a_new_monitor_has_empty_states(api):
    page = await api.get("/monitors/db")
    assert page.status_code == 200
    assert "No passing checks in the last 24 hours" in page.text
    assert "No failed checks on record" in page.text


async def test_monitor_page_for_an_unknown_monitor_is_404(api):
    page = await api.get("/monitors/nope")
    assert page.status_code == 404
    assert "No monitor named" in page.text


def test_by_day_lists_every_day_newest_first():
    today = date(2026, 12, 9)
    at = datetime(2026, 12, 8, 23, 59, tzinfo=UTC)
    old = {"opened_at": datetime(2026, 11, 1, tzinfo=UTC)}
    days = by_day([{"opened_at": at}, old], today, 3)
    assert [d for d, _ in days] == [date(2026, 12, 9), date(2026, 12, 8), date(2026, 12, 7)]
    assert [len(items) for _, items in days] == [0, 1, 0]


async def test_status_page_pins_open_incidents_and_groups_history(app, api):
    await seed(app, "db", [False, False, False], incident=True)
    async with app.state.sessions() as s, s.begin():
        s.add(
            Incident(
                monitor_id=1,
                opened_at=now() - timedelta(days=2, minutes=30),
                resolved_at=now() - timedelta(days=2),
                cause="Connection refused",
            )
        )
    page = (await api.get("/")).text
    assert "Ongoing incident<" in page and "db</a> is down" in page
    assert page.count("Resolved</span>") == 1 and "30m" in page
    assert "No incidents</p>" in page  # the quiet days are listed too


async def test_status_page_without_incidents_says_so(app, api):
    await seed(app, "db", [True])
    page = (await api.get("/")).text
    assert "No incidents in the last 7 days" in page
    assert 'aria-labelledby="ongoing-title" hidden>' in page
