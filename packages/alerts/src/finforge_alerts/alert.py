"""Alert envelope + router. Channels are pluggable."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from finforge_core.enums import AlertSeverity
from finforge_core.logging import get_logger
from finforge_store.db import EvidenceStore
from pydantic import BaseModel, ConfigDict, Field

logger = get_logger("alerts")


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alert_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    severity: AlertSeverity
    ticker: str | None = None
    title: str
    body: str = ""
    correlation_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))


class Channel(Protocol):
    name: str

    def send(self, alert: Alert) -> bool: ...


class AlertRouter:
    """Routes alerts to channels by severity."""

    def __init__(
        self,
        store: EvidenceStore,
        *,
        channels_by_severity: dict[AlertSeverity, Sequence[Channel]] | None = None,
    ) -> None:
        self._store = store
        self._channels = channels_by_severity or {}

    def emit(self, alert: Alert) -> dict[str, bool]:
        """Persist + dispatch. Returns channel-name -> delivery success map."""
        self._persist(alert)
        results: dict[str, bool] = {}
        for ch in self._channels.get(alert.severity, []):
            try:
                ok = ch.send(alert)
            except Exception as exc:
                logger.warning(
                    "alert_channel_failure",
                    alert_id=alert.alert_id,
                    channel=ch.name,
                    error=str(exc),
                )
                ok = False
            results[ch.name] = ok
        if results:
            self._mark_delivered(alert, results)
        return results

    def _persist(self, alert: Alert) -> None:
        with self._store.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO alerts "
                "(alert_id, severity, ticker, title, body, correlation_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    alert.alert_id,
                    str(alert.severity),
                    alert.ticker,
                    alert.title,
                    alert.body,
                    alert.correlation_id,
                    alert.created_at.isoformat(),
                ),
            )

    def _mark_delivered(self, alert: Alert, results: dict[str, bool]) -> None:
        first_ok = next((ch for ch, ok in results.items() if ok), None)
        if first_ok:
            with self._store.transaction() as conn:
                conn.execute(
                    "UPDATE alerts SET delivered_at = ?, delivery_channel = ? WHERE alert_id = ?",
                    (datetime.now(tz=UTC).isoformat(), first_ok, alert.alert_id),
                )
