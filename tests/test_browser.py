"""The status page's script, in a real browser. Skipped unless Playwright is installed, which it
isn't in CI: `venv/bin/pip install playwright && venv/bin/playwright install chromium`.
Set VIGIL_TEST_CHROMIUM to use a Chromium binary other than Playwright's own."""

import asyncio
import os
import socket
import threading
import time

import pytest
import uvicorn

from scripts.seed_demo import seed
from vigil.app import Settings, create_app

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def base_url(tmp_path_factory):
    url = f"sqlite+aiosqlite:///{tmp_path_factory.mktemp('db')}/demo.db"
    # Playwright's sync API keeps an event loop running in this thread, so seed in another one.
    seeding = threading.Thread(target=asyncio.run, args=(seed(url),))
    seeding.start()
    seeding.join()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app = create_app(Settings(config_path=None, database_url=url, run_checks=False))
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("VIGIL_TEST_CHROMIUM"))
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    yield page
    page.close()


def test_refresh_updates_rows_in_place(page, base_url):
    page.goto(base_url)
    status = page.evaluate("fetch('/api/status').then(r => r.json())")
    website = next(m for m in status if m["name"] == "Website")
    website.update(state="outage", last_error="HTTP 500", open_incident=website["last_checked"])
    website["history"][-1].update(state="outage", incidents=1)
    open_incidents = [
        {"monitor": "Website", "cause": "HTTP 500", "opened_at": "2026-12-09T07:00:00Z"}
    ]
    page.route("**/api/status", lambda route: route.fulfill(json=status))
    page.route("**/api/incidents?open=true", lambda route: route.fulfill(json=open_incidents))

    row = page.locator('.monitor[data-name="Website"]')
    before = row.bounding_box()["height"]
    page.evaluate("refresh()")

    assert row.locator(".badge-text").text_content() == "Down"
    assert row.locator(".seg").last.get_attribute("data-state") == "outage"
    assert row.locator(".monitor-error").text_content() == "HTTP 500"
    assert page.locator(".banner h1").text_content() == "Partial outage"
    assert "Website" in page.locator(".banner-detail").text_content()
    assert page.locator(".open-incident").count() == 1
    assert page.locator(".ongoing h2").text_content() == "Ongoing incident"
    assert page.title().startswith("Partial outage")
    assert page.locator("[data-updated]").text_content() == "just now"
    # The error line is the only thing allowed to change the row's height.
    error_height = row.locator(".monitor-error").bounding_box()["height"]
    assert row.bounding_box()["height"] <= before + error_height + 10


def test_segment_tooltip_on_keyboard_focus(page, base_url):
    page.goto(base_url)
    bar = page.locator(".monitor").first.locator(".bar")
    last = bar.locator(".seg").last
    last.focus()
    page.keyboard.press("ArrowLeft")
    focused = bar.locator(".seg").nth(88)
    assert focused.evaluate("el => el === document.activeElement")
    assert focused.get_attribute("tabindex") == "0" and last.get_attribute("tabindex") == "-1"
    assert focused.locator(".tip").is_visible()
    assert "uptime" in focused.locator(".tip").text_content()


def test_theme_toggle_is_remembered(page, base_url):
    page.goto(base_url)
    page.emulate_media(color_scheme="light")
    page.click(".theme")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.reload()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    assert page.locator(".theme").get_attribute("aria-label") == "Switch to light mode"
    assert page.locator(".theme .sun").is_visible()
    assert not page.locator(".theme .moon").is_visible()


def test_page_works_without_javascript(browser, base_url):
    page = browser.new_page(java_script_enabled=False)
    page.goto(base_url)
    assert page.locator(".monitor").count() == 6
    assert page.locator(".banner h1").text_content() == "Partial outage"
    assert not page.locator(".theme").is_visible()
    page.close()


@pytest.mark.parametrize("path", ["/", "/monitors/Payments%20webhook", "/monitors/Checkout%20API"])
def test_no_sideways_scrolling_on_a_phone(browser, base_url, path):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(base_url + path)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.close()
