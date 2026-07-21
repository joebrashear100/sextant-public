"""AlertRouter tests."""

from __future__ import annotations

from finforge_alerts.alert import Alert, AlertRouter
from finforge_alerts.channels.stub import StubChannel
from finforge_core.enums import AlertSeverity
from finforge_store.db import EvidenceStore


def _store(tmp_path):  # type: ignore[no-untyped-def]
    return EvidenceStore(tmp_path / "evidence.db")


def test_emit_persists_alert(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    router = AlertRouter(store)
    a = Alert(severity=AlertSeverity.P1, title="Test")
    router.emit(a)
    rows = store.conn.execute("SELECT * FROM alerts").fetchall()
    assert len(rows) == 1
    assert rows[0]["severity"] == "p1"
    store.close()


def test_emit_routes_to_severity_channels(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    p0_ch, p1_ch = StubChannel(), StubChannel()
    router = AlertRouter(
        store,
        channels_by_severity={
            AlertSeverity.P0: [p0_ch],
            AlertSeverity.P1: [p1_ch],
        },
    )
    router.emit(Alert(severity=AlertSeverity.P0, title="Critical"))
    router.emit(Alert(severity=AlertSeverity.P1, title="Warning"))
    assert len(p0_ch.sent) == 1
    assert len(p1_ch.sent) == 1
    assert p0_ch.sent[0].severity is AlertSeverity.P0
    store.close()


def test_failover_records_first_successful(tmp_path) -> None:  # type: ignore[no-untyped-def]
    class FailingChannel:
        name = "failing"

        def send(self, alert):  # type: ignore[no-untyped-def]
            return False

    store = _store(tmp_path)
    fail = FailingChannel()
    success = StubChannel()
    router = AlertRouter(
        store,
        channels_by_severity={AlertSeverity.P0: [fail, success]},
    )
    a = Alert(severity=AlertSeverity.P0, title="X")
    results = router.emit(a)
    assert results == {"failing": False, "stub": True}
    row = store.conn.execute(
        "SELECT delivery_channel FROM alerts WHERE alert_id = ?", (a.alert_id,)
    ).fetchone()
    assert row["delivery_channel"] == "stub"
    store.close()


def test_no_channels_for_severity(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    router = AlertRouter(store)
    results = router.emit(Alert(severity=AlertSeverity.P2, title="info"))
    assert results == {}
    # but still persisted
    rows = store.conn.execute("SELECT * FROM alerts").fetchall()
    assert len(rows) == 1
    store.close()


def test_correlation_id_persisted(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = _store(tmp_path)
    router = AlertRouter(store)
    router.emit(Alert(severity=AlertSeverity.P1, title="x", correlation_id="trace-1"))
    row = store.conn.execute("SELECT correlation_id FROM alerts").fetchone()
    assert row["correlation_id"] == "trace-1"
    store.close()
