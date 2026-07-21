"""Pushover.net delivery channel — Phase 4 failover for ntfy.

Free for personal use, $5 lifetime per device. Used as P0 failover when
ntfy reports down via the health-check pinger.
"""

from __future__ import annotations

import os

import httpx
from finforge_core.logging import get_logger

from finforge_alerts.alert import Alert

logger = get_logger("alerts.channels.pushover")

_API_URL = "https://api.pushover.net/1/messages.json"
_DEFAULT_TIMEOUT_SEC = 5.0

_PRIORITY_MAP = {
    "p0": 2,  # emergency: requires acknowledgement
    "p1": 1,  # high
    "p2": 0,  # normal
}


class PushoverChannel:
    name = "pushover"

    def __init__(
        self,
        *,
        app_token: str | None = None,
        user_key: str | None = None,
    ) -> None:
        self._app_token = app_token or os.environ.get("FINFORGE_PUSHOVER_APP_TOKEN", "")
        self._user_key = user_key or os.environ.get("FINFORGE_PUSHOVER_USER_KEY", "")

    def send(self, alert: Alert) -> bool:
        if not (self._app_token and self._user_key):
            logger.warning("pushover_no_creds", alert_id=alert.alert_id)
            return False
        priority = _PRIORITY_MAP.get(str(alert.severity), 0)
        payload = {
            "token": self._app_token,
            "user": self._user_key,
            "title": alert.title[:250],
            "message": (alert.body or alert.title)[:1024],
            "priority": priority,
        }
        # P0 (priority 2) requires retry / expire window; spec values per docs.
        if priority == 2:
            payload["retry"] = 60
            payload["expire"] = 3600
        try:
            with httpx.Client(timeout=_DEFAULT_TIMEOUT_SEC) as client:
                resp = client.post(_API_URL, data=payload)
                resp.raise_for_status()
            logger.info("pushover_sent", alert_id=alert.alert_id, priority=priority)
            return True
        except Exception as exc:
            logger.warning("pushover_send_failed", alert_id=alert.alert_id, error=str(exc))
            return False
