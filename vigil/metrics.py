"""Prometheus metrics, served at /metrics."""

from contextlib import suppress

from prometheus_client import Counter, Gauge

UP = Gauge("vigil_up", "1 if the last check passed, else 0", ["monitor"])
LATENCY = Gauge("vigil_latency_ms", "Latency of the last check in ms", ["monitor"])
CHECKS = Counter("vigil_checks_total", "Checks run", ["monitor", "result"])
OPEN_INCIDENTS = Gauge("vigil_open_incidents", "Incidents not yet resolved")


def record_check(monitor: str, ok: bool, latency_ms: float | None) -> None:
    UP.labels(monitor).set(1 if ok else 0)
    if latency_ms is not None:
        LATENCY.labels(monitor).set(latency_ms)
    CHECKS.labels(monitor, "pass" if ok else "fail").inc()


def set_open_incidents(count: int) -> None:
    OPEN_INCIDENTS.set(count)


def forget(monitor: str) -> None:
    for gauge in (UP, LATENCY):
        with suppress(KeyError):
            gauge.remove(monitor)
    for result in ("pass", "fail"):
        with suppress(KeyError):
            CHECKS.remove(monitor, result)
