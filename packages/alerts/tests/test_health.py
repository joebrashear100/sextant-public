"""HealthMonitor tests."""

from __future__ import annotations

from finforge_alerts.alert import Alert
from finforge_alerts.channels.pushover import PushoverChannel
from finforge_alerts.health import HealthMonitor
from finforge_core.enums import AlertSeverity


def test_first_failure_is_degraded() -> None:
    h = HealthMonitor()
    s = h.record_probe("ntfy", ok=False)
    assert s.status == "degraded"
    assert s.consecutive_failures == 1
    assert h.should_failover("ntfy") is False


def test_three_failures_trip_failover() -> None:
    h = HealthMonitor()
    for _ in range(3):
        h.record_probe("ntfy", ok=False)
    assert h.should_failover("ntfy") is True


def test_success_resets_counter() -> None:
    h = HealthMonitor()
    h.record_probe("ntfy", ok=False)
    h.record_probe("ntfy", ok=False)
    s = h.record_probe("ntfy", ok=True)
    assert s.consecutive_failures == 0
    assert h.should_failover("ntfy") is False


def test_independent_per_channel() -> None:
    h = HealthMonitor()
    for _ in range(3):
        h.record_probe("ntfy", ok=False)
    h.record_probe("pushover", ok=True)
    assert h.should_failover("ntfy") is True
    assert h.should_failover("pushover") is False


def test_pushover_no_creds_returns_false() -> None:
    ch = PushoverChannel(app_token="", user_key="")
    ok = ch.send(Alert(severity=AlertSeverity.P0, title="x"))
    assert ok is False
