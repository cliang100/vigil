"""HTTP API, status page and /metrics."""

import os
import secrets
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from vigil import chart
from vigil.config import Config, MonitorSpec, load_config
from vigil.db import Check, Incident, Monitor, connect, create_tables, now, utc
from vigil.metrics import forget
from vigil.notify import duration
from vigil.scheduler import Scheduler, set_paused, sync_config
from vigil.stats import HISTORY_WIDTH, failure_runs, overview, percentiles, summarize

HERE = Path(__file__).parent
HISTORY_DAYS = 7  # days of incident history on the status page, empty ones included
templates = Jinja2Templates(directory=HERE / "templates")


def pct(value: float | None) -> str:
    if value is None:
        return "\u2013"
    return "100%" if value == 100 else f"{value:.2f}%"


def ms(value: float | None) -> str:
    return "\u2013" if value is None else chart.ms(value)


templates.env.filters.update(pct=pct, ms=ms, duration=duration)


def by_day(incidents: list[dict], today: date, days: int) -> list[tuple[date, list[dict]]]:
    """The last `days` days, newest first, each with the incidents that started on it."""
    grouped: dict[date, list[dict]] = {today - timedelta(days=n): [] for n in range(days)}
    for i in incidents:
        if (day := grouped.get(i["opened_at"].date())) is not None:
            day.append(i)
    return list(grouped.items())


@dataclass
class Settings:
    config_path: str | None = None
    database_url: str = "sqlite+aiosqlite:///vigil.db"
    api_key: str | None = None
    retention_days: int = 30
    title: str = "Status"
    run_checks: bool = True
    config: Config = field(default_factory=Config)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            config_path=os.environ.get("VIGIL_CONFIG", "monitors.yaml"),
            database_url=os.environ.get("DATABASE_URL", cls.database_url),
            api_key=os.environ.get("VIGIL_API_KEY") or None,
            retention_days=int(os.environ.get("VIGIL_RETENTION_DAYS", "30")),
            title=os.environ.get("VIGIL_TITLE", "Status"),
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    # Load at startup so a bad config file stops the app with a clear error.
    if settings.config_path and Path(settings.config_path).exists():
        settings.config = load_config(settings.config_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine, sessions = connect(settings.database_url)
        await create_tables(engine)
        await sync_config(sessions, settings.config.monitors)
        async with httpx.AsyncClient(headers={"User-Agent": "vigil-monitor"}) as client:
            scheduler = Scheduler(sessions, settings.config.alerts, client, settings.retention_days)
            if settings.run_checks:
                await scheduler.start()
            app.state.sessions = sessions
            app.state.scheduler = scheduler
            yield
            await scheduler.stop()
        await engine.dispose()

    app = FastAPI(title="vigil", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    def require_key(authorization: str | None = Header(None)) -> None:
        if not settings.api_key:
            raise HTTPException(403, "Set VIGIL_API_KEY to enable the write API")
        given = (authorization or "").removeprefix("Bearer ")
        if not secrets.compare_digest(given.encode(), settings.api_key.encode()):
            raise HTTPException(401, "Missing or wrong API key")

    async def find(request: Request, name: str) -> Monitor:
        async with request.app.state.sessions() as s:
            monitor = await s.scalar(select(Monitor).where(Monitor.name == name))
        if monitor is None:
            raise HTTPException(404, f"No monitor named {name!r}")
        return monitor

    async def summaries(request: Request):
        async with request.app.state.sessions() as s:
            monitors = (await s.scalars(select(Monitor).order_by(Monitor.name))).all()
            return [await summarize(s, m) for m in monitors]

    async def incidents(
        request: Request,
        open_only: bool,
        limit: int,
        monitor_id: int | None = None,
        since: datetime | None = None,
    ):
        query = (
            select(Incident, Monitor.name)
            .join(Monitor)
            .order_by(Incident.opened_at.desc())
            .limit(limit)
        )
        if open_only:
            query = query.where(Incident.resolved_at.is_(None))
        if monitor_id is not None:
            query = query.where(Incident.monitor_id == monitor_id)
        if since is not None:
            query = query.where(Incident.opened_at >= since)
        async with request.app.state.sessions() as s:
            rows = (await s.execute(query)).all()
        return [
            {
                "id": i.id,
                "monitor": name,
                "cause": i.cause,
                "opened_at": utc(i.opened_at),
                "resolved_at": utc(i.resolved_at) if i.resolved_at else None,
            }
            for i, name in rows
        ]

    @app.get("/", response_class=HTMLResponse)
    async def status_page(request: Request):
        monitors = await summaries(request)
        t = now()
        ongoing = await incidents(request, open_only=True, limit=500)
        since = datetime.combine(t.date() - timedelta(days=HISTORY_DAYS - 1), time(), UTC)
        recent = await incidents(request, False, 500, since=since)
        for i in ongoing + recent:
            i["lasted"] = (i["resolved_at"] or t) - i["opened_at"]
        return templates.TemplateResponse(
            request,
            "status.html",
            {
                "title": settings.title,
                "now": t,
                "monitors": monitors,
                "overview": overview(monitors),
                "segment_minutes": int(HISTORY_WIDTH.total_seconds() // 60),
                "open_incidents": ongoing,
                "history": by_day(recent, t.date(), HISTORY_DAYS),
            },
        )

    @app.get("/monitors/{name:path}", response_class=HTMLResponse)
    async def monitor_page(request: Request, name: str):
        t = now()
        start = t - timedelta(days=1)
        async with request.app.state.sessions() as s:
            monitor = await s.scalar(select(Monitor).where(Monitor.name == name))
            if monitor is None:
                return templates.TemplateResponse(
                    request, "not_found.html", {"title": settings.title, "name": name}, 404
                )
            summary = await summarize(s, monitor)
            day = (
                await s.execute(
                    select(Check.at, Check.ok, Check.latency_ms)
                    .where(Check.monitor_id == monitor.id, Check.at >= start)
                    .order_by(Check.at)
                )
            ).all()
            failures = (
                await s.execute(
                    select(Check.at, Check.error)
                    .where(Check.monitor_id == monitor.id, Check.ok.is_(False))
                    .order_by(Check.at.desc())
                    .limit(500)
                )
            ).all()
        history = await incidents(request, False, 50, monitor_id=monitor.id)
        for i in history:
            i["lasted"] = (i["resolved_at"] or t) - i["opened_at"]
        spec = monitor.parsed
        p = percentiles([lat for _, ok, lat in day if ok and lat is not None])
        p50, p95 = p or (None, None)
        windows = [(i["opened_at"], i["resolved_at"]) for i in history]
        return templates.TemplateResponse(
            request,
            "monitor.html",
            {
                "title": settings.title,
                "now": t,
                "m": summary,
                "spec": spec,
                "segment_minutes": int(HISTORY_WIDTH.total_seconds() // 60),
                "p50": p50,
                "p95": p95,
                "chart": chart.latency_chart(day, windows, start, t, p50, p95),
                "failures": failure_runs(failures, timedelta(seconds=spec.interval))[:20],
                "incidents": history,
            },
        )

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/metrics")
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/api/status")
    async def status(request: Request):
        return [asdict(m) for m in await summaries(request)]

    @app.get("/api/incidents")
    async def list_incidents(
        request: Request,
        open: bool = False,
        limit: int = Query(50, ge=1, le=500),
    ):
        return await incidents(request, open, limit)

    @app.get("/api/monitors/{name}/checks")
    async def checks(request: Request, name: str, limit: int = Query(100, ge=1, le=1000)):
        monitor = await find(request, name)
        async with request.app.state.sessions() as s:
            rows = (
                await s.scalars(
                    select(Check)
                    .where(Check.monitor_id == monitor.id)
                    .order_by(Check.at.desc())
                    .limit(limit)
                )
            ).all()
        return [
            {"at": utc(c.at), "ok": c.ok, "latency_ms": c.latency_ms, "error": c.error}
            for c in rows
        ]

    @app.post("/api/monitors", status_code=201, dependencies=[Depends(require_key)])
    async def add_monitor(request: Request, spec: MonitorSpec):
        try:
            async with request.app.state.sessions() as s, s.begin():
                monitor = Monitor(name=spec.name, spec=spec.model_dump(), source="api")
                s.add(monitor)
        except IntegrityError:
            raise HTTPException(409, f"A monitor named {spec.name!r} already exists") from None
        if settings.run_checks:
            request.app.state.scheduler.watch(monitor.id, spec)
        return {"id": monitor.id, **spec.model_dump()}

    @app.delete("/api/monitors/{name}", status_code=204, dependencies=[Depends(require_key)])
    async def delete_monitor(request: Request, name: str):
        monitor = await find(request, name)
        if monitor.source == "config":
            raise HTTPException(409, "This monitor comes from the config file; remove it there")
        request.app.state.scheduler.unwatch(monitor.id)
        forget(name)
        async with request.app.state.sessions() as s, s.begin():
            await s.delete(await s.get(Monitor, monitor.id))

    @app.post("/api/monitors/{name}/pause", dependencies=[Depends(require_key)])
    async def pause(request: Request, name: str):
        monitor = await find(request, name)
        request.app.state.scheduler.unwatch(monitor.id)
        await set_paused(request.app.state.sessions, monitor.id, True)
        return {"name": name, "paused": True}

    @app.post("/api/monitors/{name}/resume", dependencies=[Depends(require_key)])
    async def resume(request: Request, name: str):
        monitor = await find(request, name)
        await set_paused(request.app.state.sessions, monitor.id, False)
        if settings.run_checks:
            request.app.state.scheduler.watch(monitor.id, monitor.parsed)
        return {"name": name, "paused": False}

    return app
