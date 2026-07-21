"""StubChannel: in-memory channel used by tests + dev."""

from __future__ import annotations

from finforge_alerts.alert import Alert


class StubChannel:
    name = "stub"

    def __init__(self) -> None:
        self.sent: list[Alert] = []

    def send(self, alert: Alert) -> bool:
        self.sent.append(alert)
        return True
