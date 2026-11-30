"""Sends incident alerts to Slack, Discord or any webhook."""

import logging
from datetime import datetime, timedelta

import httpx

from vigil.config import Alert

log = logging.getLogger("vigil.notify")


def duration(span: timedelta) -> str:
    minutes = int(span.total_seconds() // 60)
    if minutes < 1:
        return "under a minute"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def message(event: str, monitor: str, cause: str, down_for: timedelta | None) -> str:
    if event == "opened":
        return f"{monitor} is DOWN: {cause}"
    return f"{monitor} is back up after {duration(down_for or timedelta())}"


def payload(alert: Alert, text: str, event: str, monitor: str, cause: str, at: datetime) -> dict:
    match alert.type:
        case "slack":
            return {"text": text}
        case "discord":
            return {"content": text}
        case "webhook":
            return {
                "event": event,
                "monitor": monitor,
                "cause": cause,
                "at": at.isoformat(),
                "text": text,
            }


async def send_alerts(
    alerts: list[Alert],
    client: httpx.AsyncClient,
    event: str,
    monitor: str,
    cause: str,
    at: datetime,
    down_for: timedelta | None = None,
) -> None:
    text = message(event, monitor, cause, down_for)
    for alert in alerts:
        try:
            res = await client.post(
                alert.url, json=payload(alert, text, event, monitor, cause, at), timeout=10
            )
            res.raise_for_status()
        except httpx.HTTPError as e:
            # One broken channel shouldn't stop the others or the monitor itself.
            log.warning("alert to %s failed: %s", alert.type, e)
