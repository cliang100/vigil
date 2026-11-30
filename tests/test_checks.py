import asyncio
import calendar

import httpx
import pytest
import respx

from vigil.checks import check_http, check_tcp, days_left
from vigil.config import HttpMonitor, TcpMonitor


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as c:
        yield c


@respx.mock
async def test_http_passes_on_2xx_and_checks_body_and_status(client):
    respx.get("https://up.test/").respond(200, text="all good")
    respx.get("https://down.test/").respond(503)
    respx.get("https://moved.test/").respond(301)

    assert (await check_http(HttpMonitor(name="a", url="https://up.test/"), client)).ok
    down = await check_http(HttpMonitor(name="a", url="https://down.test/"), client)
    assert not down.ok and down.error == "HTTP 503"
    wrong_body = await check_http(
        HttpMonitor(name="a", url="https://up.test/", contains="healthy"), client
    )
    assert wrong_body.error == "Response doesn't contain 'healthy'"
    redirect = await check_http(
        HttpMonitor(name="a", url="https://moved.test/", expect_status=200), client
    )
    assert redirect.error == "HTTP 301, expected 200"


@respx.mock
async def test_http_reports_timeouts_and_connection_errors(client):
    respx.get("https://slow.test/").mock(side_effect=httpx.ReadTimeout("slow"))
    respx.get("https://gone.test/").mock(side_effect=httpx.ConnectError("refused"))
    slow = await check_http(HttpMonitor(name="a", url="https://slow.test/", timeout=2), client)
    assert slow.error == "Timed out after 2s"
    gone = await check_http(HttpMonitor(name="a", url="https://gone.test/"), client)
    assert gone.error == "ConnectError: refused"


async def test_tcp_connects_to_a_listening_port_and_fails_on_a_closed_one():
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        up = await check_tcp(TcpMonitor(name="a", host="127.0.0.1", port=port))
        assert up.ok and up.latency_ms is not None
    server.close()
    await server.wait_closed()
    down = await check_tcp(TcpMonitor(name="a", host="127.0.0.1", port=port, timeout=2))
    assert not down.ok and down.error.startswith("Connection failed")


def test_days_left_on_a_certificate():
    now = calendar.timegm((2030, 1, 1, 0, 0, 0))
    assert days_left("Jan 11 00:00:00 2030 GMT", now) == 10
