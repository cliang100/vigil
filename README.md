# Vigil

A self-hosted uptime and incident monitor you can point at anything: websites, APIs, databases, any TCP port, and TLS certificates. Define monitors in one YAML file (or add them over the API), and Vigil checks them on a schedule, opens an incident when something stays down, alerts Slack, Discord or any webhook, and closes the incident when it recovers. It serves a public status page, a JSON API and Prometheus metrics.

![Status page](docs/status-page.png)

## Features

- **Check types:** HTTP(S) (status code, expected text in the body, custom method and headers), TCP connect (databases, caches, mail, game servers...), and TLS certificate validity and expiry.
- **Incidents, not noise:** an incident opens only after `fail_after` failures in a row and resolves after `recover_after` passes, so a single dropped packet doesn't page anyone.
- **Alerts** on open and resolve to Slack, Discord, or a generic JSON webhook. A broken channel is logged and never stops the checks.
- **Status page** with an overall banner, one row per monitor (state as icon and text, 24h / 7d / 30d uptime, a 90-segment bar of the last 24 hours with a tooltip per segment), open incidents pinned at the top and a week of incident history. It updates itself every 30 seconds without reloading, works with JavaScript off, follows the OS light or dark theme (with a toggle), and makes no third-party requests.
- **Monitor page** at `/monitors/{name}` for the engineer on call: a response-time chart with p50 and p95, incidents shaded and failed checks marked, recent failures with repeated errors folded together, and the monitor's incidents.
- **API** to read status, checks and incidents, and to add, pause, resume or delete monitors at runtime (behind an API key).
- **Prometheus metrics** at `/metrics`, with an optional Prometheus and Grafana stack and a provisioned dashboard.
- **Postgres in production, SQLite for a quick start.** Check history is pruned after 30 days.

## Quick start

```bash
docker compose up -d --build
```

Then open http://localhost:8000. That runs Vigil and Postgres with the monitors in [`monitors.example.yaml`](monitors.example.yaml), including one that always fails, so you can watch an incident open. To use your own:

```bash
cp monitors.example.yaml monitors.yaml   # edit it
VIGIL_MONITORS=./monitors.yaml docker compose up -d
```

Add Prometheus (`:9090`) and Grafana (`:3000`, dashboard "Vigil"):

```bash
docker compose --profile observability up -d
```

Without Docker (uses SQLite):

```bash
python -m venv venv && venv/bin/pip install -r requirements.txt
VIGIL_CONFIG=monitors.example.yaml venv/bin/uvicorn vigil.app:create_app --factory
```

### Demo data

To see the status page with a week of history (two resolved incidents, one open, a slow spell)
without waiting for real checks:

```bash
venv/bin/python scripts/seed_demo.py demo.db --serve
```

That recreates `demo.db` and serves it on http://localhost:8000 with the scheduler off, so the
made-up hosts are never checked. The data is relative to when the script ran; re-run it before a
demo.

## Deploying

One small VM is enough (the author runs it on a Google Cloud e2-micro). `deploy/compose.prod.yml` adds Caddy in front for automatic HTTPS and keeps Vigil and Postgres off the internet; `deploy/monitors.yaml` is the deployed monitor list. On a fresh Debian VM with ports 80 and 443 open:

```bash
git clone <this repo> vigil && cd vigil
sh deploy/setup.sh   # installs Docker, names the host <ip>.sslip.io, starts everything
```

After that it updates itself: a cron job runs `deploy/update.sh` every 5 minutes, which pulls new commits on main and rebuilds (log in `~/vigil-update.log`).

## Configuration

```yaml
monitors:
  - name: Checkout API
    type: http
    url: https://shop.example.com/health
    contains: '"status":"ok"'
    interval: 30
  - name: Orders database
    type: tcp
    host: db.internal
    port: 5432
  - name: shop.example.com certificate
    type: tls
    host: shop.example.com
    min_days: 21
    interval: 3600

alerts:
  - type: slack
    url: ${SLACK_WEBHOOK_URL}
```

`${VAR}` in any value is replaced with that environment variable, so secrets stay out of the file (put them in `.env`; Compose loads it).

| Field | Applies to | Default | Meaning |
| --- | --- | --- | --- |
| `name` | all | required | Unique name, shown everywhere |
| `type` | all | required | `http`, `tcp` or `tls` |
| `interval` | all | `60` | Seconds between checks (10 to 86400) |
| `timeout` | all | `10` | Seconds before a check counts as failed |
| `fail_after` | all | `3` | Failures in a row that open an incident |
| `recover_after` | all | `2` | Passes in a row that resolve it |
| `url` | http | required | `http://` or `https://` URL |
| `method` | http | `GET` | `GET`, `HEAD` or `POST` |
| `expect_status` | http | any below 400 | Exact status code required |
| `contains` | http | none | Text the body must contain |
| `headers` | http | none | Extra request headers |
| `host`, `port` | tcp, tls | required (tls port 443) | Where to connect |
| `min_days` | tls | `14` | Fail when the certificate expires sooner |

Environment variables:

| Variable | Default | |
| --- | --- | --- |
| `VIGIL_CONFIG` | `monitors.yaml` | Path to the monitors file |
| `DATABASE_URL` | `sqlite+aiosqlite:///vigil.db` | e.g. `postgresql+asyncpg://user:pass@host/db` |
| `VIGIL_API_KEY` | unset | Enables the write API; send it as `Authorization: Bearer <key>` |
| `VIGIL_RETENTION_DAYS` | `30` | How long individual check results are kept |
| `VIGIL_TITLE` | `Status` | Status page heading |

## API

| Method and path | Auth | |
| --- | --- | --- |
| `GET /` | | Status page |
| `GET /monitors/{name}` | | Monitor page: response time, failures, incidents |
| `GET /api/status` | | Every monitor: state, latency, uptime, last error, 24h history in 16-minute segments |
| `GET /api/incidents?open=true&limit=50` | | Incidents, newest first |
| `GET /api/monitors/{name}/checks?limit=100` | | Recent check results |
| `POST /api/monitors` | key | Add a monitor (same fields as the YAML) |
| `POST /api/monitors/{name}/pause` and `/resume` | key | Stop or restart checking |
| `DELETE /api/monitors/{name}` | key | Delete a monitor added through the API |
| `GET /metrics` | | Prometheus metrics |
| `GET /healthz` | | Liveness |

```bash
curl -X POST localhost:8000/api/monitors \
  -H "Authorization: Bearer $VIGIL_API_KEY" -H "Content-Type: application/json" \
  -d '{"name": "Redis", "type": "tcp", "host": "redis", "port": 6379}'
```

Webhook alerts are posted as JSON:

```json
{"event": "opened", "monitor": "Checkout API", "cause": "HTTP 503", "at": "2026-11-30T18:20:23+00:00", "text": "Checkout API is DOWN: HTTP 503"}
```

## How it works

```
monitors.yaml ──► sync_config ──► monitors table ◄── POST /api/monitors
                                       │
                          Scheduler: one asyncio task per monitor
                                       │  every `interval` seconds
                                       ▼
                     run_check (http / tcp / tls) ──► Result(ok, latency, error)
                                       │
                     Tracker (consecutive fails/passes) ──► opened / resolved?
                                       │                        │
                            checks + incidents tables     send_alerts (Slack, Discord, webhook)
                                       │
                 status page · /api/* · /metrics (Prometheus ──► Grafana)
```

Design choices:

- **The YAML file is the source of truth for the monitors it defines.** On startup they're inserted, updated, or deleted to match it. Monitors added over the API are stored with `source = "api"` and survive restarts and config changes.
- **One asyncio task per monitor** on a shared `httpx` client, so a slow target never delays the others. A failure inside a check loop is logged and the loop keeps going.
- **State survives restarts:** an unresolved incident in the database starts that monitor's tracker in the "down" state, so a restart doesn't re-alert or lose the incident.
- **"Down" follows the incident.** While an incident is open the monitor shows down, even if one check has passed, until `recover_after` passes close it.
- Every check result is stored; summaries are computed from them per request, which stays fast at this scale because of a `(monitor_id, at)` index and 30-day pruning.

## Development

```bash
venv/bin/pip install -r requirements-dev.txt
venv/bin/pytest            # SQLite
TEST_DATABASE_URL=postgresql+asyncpg://postgres:pass@localhost/postgres venv/bin/pytest
venv/bin/ruff check . && venv/bin/ruff format --check .
```

`tests/test_browser.py` drives the status page in Chromium (live updates, keyboard navigation,
theme toggle, no JavaScript, phone width). It's skipped unless Playwright is installed, which is
kept out of the requirements files:

```bash
venv/bin/pip install playwright && venv/bin/playwright install chromium
venv/bin/pytest tests/test_browser.py
venv/bin/python scripts/screenshots.py docs/design/after http://localhost:8000/
```

Design notes, references and before/after screenshots are in [`docs/design/`](docs/design/style-guide.md).

CI runs lint, the test suite on both SQLite and Postgres, and a Docker build on every push.

```
vigil/
  config.py     monitor and alert models, YAML loading
  checks.py     HTTP, TCP and TLS checks
  incidents.py  when results open or resolve an incident
  scheduler.py  per-monitor loops, recording, alerts, pruning, config sync
  notify.py     Slack, Discord and webhook alerts
  stats.py      uptime, the 24h history, banner text, percentiles, failure runs
  chart.py      geometry for the response-time chart
  app.py        FastAPI app: status and monitor pages, API, metrics
  db.py         SQLAlchemy models
  templates/    Jinja templates
  static/       CSS, the page script, favicon and self-hosted IBM Plex fonts
scripts/
  seed_demo.py    a week of demo data, optionally served
  screenshots.py  page screenshots at several widths and both themes
```

## Limitations

- Single instance: running two copies would check everything twice. Scaling out would need a lock per monitor (e.g. Postgres advisory locks).
- Tables are created with `create_all`; schema changes will need Alembic migrations.
- Checks run from one location, so a network problem on the Vigil host looks like an outage everywhere.
