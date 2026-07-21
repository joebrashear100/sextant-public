"""ntfy.sh delivery channel.

Live HTTP POSTs to ntfy. Tests rely on `StubChannel` instead — `NtfyChannel`
is exercised in nightly e2e only.
"""

from __future__ import annotations

import os

import httpx
from finforge_core.logging import get_logger

from finforge_alerts.alert import Alert

logger = get_logger("alerts.channels.ntfy")

_DEFAULT_TIMEOUT_SEC = 5.0


class NtfyChannel:
    name = "ntfy"

    def __init__(
        self,
        topic: str | None = None,
        *,
        base_url: str = "https://ntfy.sh",
        priority_by_severity: dict[str, int] | None = None,
    ) -> None:
        self._topic = topic or os.environ.get("FINFORGE_NTFY_TOPIC", "")
        self._base_url = base_url
        self._priority = priority_by_severity or {"p0": 5, "p1": 4, "p2": 3}

    def send(self, alert: Alert) -> bool:
        if not self._topic:
            logger.warning("ntfy_no_topic", alert_id=alert.alert_id)
            return False
        priority = self._priority.get(str(alert.severity), 3)
        try:
            with httpx.Client(timeout=_DEFAULT_TIMEOUT_SEC) as client:
                resp = client.post(
                    f"{self._base_url}/{self._topic}",
                    content=alert.body or alert.title,
                    headers={
                        "Title": alert.title[:100],
                        "Priority": str(priority),
                        "Tags": str(alert.severity),
                    },
                )
                resp.raise_for_status()
            logger.info("ntfy_sent", alert_id=alert.alert_id)
            return True
        except Exception as exc:
            logger.warning("ntfy_send_failed", alert_id=alert.alert_id, error=str(exc))
            return False
