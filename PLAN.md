# Overnight plan: Vigil status page redesign

Vigil is a self-hosted uptime and incident monitor (FastAPI, async SQLAlchemy, Jinja). The monitoring engine is done and tested. The public status page (`vigil/templates/status.html`, served by `status_page` in `vigil/app.py`) still looks like a default prototype. Goal: a status page that holds up next to GitHub Status, Atlassian Statuspage, Better Stack and incident.io, and a monitor detail view an engineer would actually use during an incident.

It's a portfolio piece for backend and production-support roles, so the page should look like a serious ops tool, not a landing page.

## How to work (read this first)

You're running unattended overnight in a cloud session. Nobody will answer questions, so make reasonable calls, write them down in `PROGRESS.md`, and keep going.

- **Branch:** work on `overnight/vigil-ui`, branched off `main`. Never push to `main`. Open a draft PR to `main` after the first step and keep pushing to it.
- **Commits:** one logical change per commit, tests passing at every commit. Push after every commit so nothing is lost if the session stops on a usage limit. If you're resuming, read `PROGRESS.md` and `git log` first and continue where it stopped.
- **Git identity** (set before the first commit): `git config user.name "Christopher Liang"` and `git config user.email "98251425+cliang100@users.noreply.github.com"`. No `Co-Authored-By` or "Generated with" lines in commits or PRs.
- **Code style:** it must read as hand-written by a careful engineer. No comments that narrate the code, no banner comments, no emoji, no speculative abstractions, options or "for later" code. Comment only the non-obvious why. Prefer the standard library and existing code; never add a dependency for a few lines. Known shortcuts get `// shortcut: <limit>, <when to upgrade>`.
- **Tests:** every non-trivial piece of logic gets a test. Run the full test suite and linters before each commit.
- **`PROGRESS.md`** at the repo root: for each step, done / skipped (and why) / questions for the owner, plus how to run what exists so far. Update it in the same commit as the step.
- **Off limits:** secrets, deploys, paid services, creating accounts, force-pushing, touching other repos. If a step needs one of these, stub it, document what the owner must do, and move on.
- **Stuck** on one thing for long? Write down what you tried in `PROGRESS.md` and go to the next step.
- **Done** when every step is finished or written up, the README is accurate, and the PR description summarizes what was built, how it was tested, and what's left.

## Setup

- `python3 -m venv venv && venv/bin/pip install -r requirements-dev.txt` (the folder must be `venv/`, not `.venv/`).
- Run the tests (`venv/bin/pytest`) and the linter from `pyproject.toml` before changing anything, and note the baseline in `PROGRESS.md`.
- Run the app on SQLite with `monitors.example.yaml` (see the README). For screenshots you need data: write a small seed script (`scripts/seed_demo.py`) that fills a SQLite database with a week of realistic checks for 5-6 monitors, including two resolved incidents, one open incident and one slow-latency spell. Keep it; it's also how the owner will demo the page.
- Screenshots: Playwright with headless Chromium (`pip install playwright && playwright install chromium` in the dev environment only; don't add it to `requirements.txt`).

## Steps

1. **Baseline.** Screenshot the current page at 390, 1440 and 2560 px wide into `docs/design/before/`.
2. **References.** Screenshot 5-8 real public status pages and incident tools: githubstatus.com, a Better Stack hosted status page, an incident.io status page, an Atlassian Statuspage customer (status.atlassian.com), Vercel or Linear status, and one Grafana dashboard for the detail view. Save them in `docs/design/references/`, with `docs/design/references/README.md` giving one line per image: what to take and what to skip.
3. **Style guide.** Write `docs/design/style-guide.md` from the references: 4-6 color tokens per theme, type scale, spacing, radius, status colors (operational, degraded, outage, maintenance, no data), and a short list of banned AI-template looks (purple gradients, identical rounded cards with soft shadows, emoji icons, fade-up on every section, Inter/Roboto by default). Self-host any font under `vigil/static/` (add a StaticFiles mount); the page must make no third-party requests.
4. **Status page rebuild.** Overall banner (all operational / N degraded / outage) with the last-updated time. One row per monitor: name, current state with icon *and* text (never color alone), uptime 24h/7d/30d, and a 90-segment history bar (one segment per day, or per 16 minutes for the 24h view if daily data is too thin; pick from what `stats.py` can compute cheaply, adding a query in `stats.py` if needed, with a test). Hover or focus on a segment shows the exact window, uptime and incident count. Dark and light themes from `prefers-color-scheme` plus a toggle saved in `localStorage`.
5. **Monitor detail.** `/monitors/{name}` page: response-time chart (inline SVG, no chart library) from `/api/monitors/{name}/checks`, p50/p95 latency, recent failures with their error text, and this monitor's incidents. Link each row on the status page to it. Route tests for the page and for a missing monitor (404).
6. **Incidents.** Open incidents pinned at the top with a live duration; history grouped by day with cause, duration and affected monitor. Empty state when there are none.
7. **Live updates.** Poll `/api/status` every 30 s and update rows in place (no full reload, no layout jump); show "updated 12 s ago". Stop polling when the tab is hidden. Works with JavaScript off (server-rendered first).
8. **Accessibility and polish.** WCAG AA contrast in both themes, keyboard focus styles, `prefers-reduced-motion`, sensible `<title>` and favicon, works at 390 px with no sideways scrolling.
9. **Screenshot loop.** Screenshot at 390/1440/2560 in both themes, compare against the references and the style guide, fix the 2-3 worst things, repeat at least twice. Save the final set in `docs/design/after/` and replace `docs/status-page.png` used by the README.
10. **Wrap up.** README: update the screenshot, mention the detail page and the seed script. PR description with before/after screenshots.

## Out of scope

The scheduler, checks, incident logic, alerting, the API's shape (only add read endpoints if a view needs one), auth, deploys.
