"""One check of a monitor's target: is it up, and how fast did it answer."""

import asyncio
import ssl
import time
from dataclasses import dataclass

import httpx

from vigil.config import HttpMonitor, MonitorSpec, TcpMonitor, TlsMonitor


@dataclass
class Result:
    ok: bool
    latency_ms: float | None = None
    error: str | None = None


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


async def check_http(m: HttpMonitor, client: httpx.AsyncClient) -> Result:
    start = time.perf_counter()
    try:
        res = await client.request(
            m.method, m.url, headers=m.headers, timeout=m.timeout, follow_redirects=True
        )
    except httpx.TimeoutException:
        return Result(False, error=f"Timed out after {m.timeout:g}s")
    except httpx.HTTPError as e:
        return Result(False, error=f"{type(e).__name__}: {e}".rstrip(": "))
    latency = _ms(start)
    if m.expect_status is not None and res.status_code != m.expect_status:
        return Result(False, latency, f"HTTP {res.status_code}, expected {m.expect_status}")
    if m.expect_status is None and res.status_code >= 400:
        return Result(False, latency, f"HTTP {res.status_code}")
    if m.contains is not None and m.contains not in res.text:
        return Result(False, latency, f"Response doesn't contain {m.contains!r}")
    return Result(True, latency)


async def check_tcp(m: TcpMonitor) -> Result:
    start = time.perf_counter()
    try:
        async with asyncio.timeout(m.timeout):
            _, writer = await asyncio.open_connection(m.host, m.port)
    except TimeoutError:
        return Result(False, error=f"Timed out after {m.timeout:g}s")
    except OSError as e:
        return Result(False, error=f"Connection failed: {e.strerror or e}")
    latency = _ms(start)
    writer.close()
    return Result(True, latency)


async def check_tls(m: TlsMonitor) -> Result:
    """Connects with full certificate verification and fails when expiry is close."""
    start = time.perf_counter()
    context = ssl.create_default_context()
    try:
        async with asyncio.timeout(m.timeout):
            _, writer = await asyncio.open_connection(
                m.host, m.port, ssl=context, server_hostname=m.host
            )
    except TimeoutError:
        return Result(False, error=f"Timed out after {m.timeout:g}s")
    except ssl.SSLCertVerificationError as e:
        return Result(False, error=f"Certificate invalid: {e.verify_message}")
    except (ssl.SSLError, OSError) as e:
        return Result(False, error=f"TLS handshake failed: {e}")
    latency = _ms(start)
    cert = writer.get_extra_info("peercert")
    writer.close()
    days = days_left(cert["notAfter"], time.time())
    if days < m.min_days:
        return Result(False, latency, f"Certificate expires in {days} days")
    return Result(True, latency)


def days_left(not_after: str, now: float) -> int:
    return int((ssl.cert_time_to_seconds(not_after) - now) // 86_400)


async def run_check(m: MonitorSpec, client: httpx.AsyncClient) -> Result:
    match m:
        case HttpMonitor():
            return await check_http(m, client)
        case TcpMonitor():
            return await check_tcp(m)
        case TlsMonitor():
            return await check_tls(m)
