"""Lebenszeichen des Wertänderungsfilters auch für Entitäten, die gar nichts mehr senden.

Der Filter prüft das Lebenszeichen nur, wenn ein Wert eintrifft. Ein Zähler, der tagelang unverändert bleibt, sendet
aber nichts (Home Assistant meldet bei gleichem Wert kein ``state_changed``): in der Tabelle erschien „–“ statt
0 kWh, weil im Zeitraum kein Messpunkt lag. Dieser Lauf schreibt für Entitäten mit aktivem Filter den letzten
gespeicherten Wert nach, sobald das eingestellte Lebenszeichen abgelaufen ist.

Der Wert läuft durch denselben Schreibpfad wie ein empfangener (Auflösung, Wert ignorieren, Rotation, Duplikat-
prüfung), ist aber als ``synthetic`` gekennzeichnet: ``last_seen_ts`` und die Empfangs-Pausen rücken nicht vor. Die
Meldung „Keine neuen Werte“ und die Lücken-Erkennung zeigen damit weiter den echten Empfang, ein Lebenszeichen
verdeckt keine ausgefallene Entität."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable

from .storage.index import Index, heartbeat_seconds
from .storage.ingestion import IngestEvent
from .storage.manual_reading import is_manual

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 300
_TYPES = ("standard", "counter")


def due_entities(index: Index, now: float) -> list:
    """Entitäten mit aktivem Wertänderungsfilter, deren letzter gespeicherter Wert älter als ihr Lebenszeichen ist."""
    due = []
    for entity in index.list_entities():
        if entity["value_filter"] != "decimals" or entity["aggregation_type"] not in _TYPES:
            continue
        if entity["last_value"] is None or entity["last_ts"] is None:
            continue
        if is_manual(entity):  # der alte Stand am Monatsersten läge hinter der zurückdatierten Ablesung
            continue
        if now - entity["last_ts"] >= heartbeat_seconds(entity["value_filter_heartbeat"]):
            due.append(entity)
    return due


def write_due(index: Index, ingest: Callable[[IngestEvent], str], now: float | None = None) -> int:
    """Schreibt die fälligen Lebenszeichen; liefert die Zahl der tatsächlich gespeicherten."""
    now = time.time() if now is None else now
    written = 0
    for entity in due_entities(index, now):
        event = IngestEvent(
            event_id=uuid.uuid4().hex,
            entity_id=entity["entity_id"],
            # "sensor" ergibt aus state_class denselben Typ wie bisher (Standard oder Zähler): kein Typwechsel.
            domain="sensor",
            ts=now,
            value=entity["last_value"],
            state_class=entity["state_class"],
            unit=entity["unit"],
            friendly_name=entity["friendly_name"],
            synthetic=True,
        )
        try:
            if ingest(event) == "written":
                written += 1
        except Exception:
            logger.exception(
                "Lebenszeichen konnte nicht geschrieben werden · event=heartbeat_auto_failed entity_id=%s",
                entity["entity_id"],
            )
    if written:
        logger.debug("Lebenszeichen nachgeschrieben · event=heartbeat_auto_written entities=%d", written)
    return written
