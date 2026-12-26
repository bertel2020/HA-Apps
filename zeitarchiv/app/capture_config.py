"""Formularteil „Art der Erfassung“ der Entitäts-Konfiguration (Regeln: ``storage/manual_reading.py``)."""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException

from . import formats
from .formatting import CAPTURE_MODE_LABELS, reading_days_label
from .i18n import tr
from .storage.manual_reading import READING_DAYS, is_manual, next_reading


def context(entity, now: datetime) -> dict:
    deadline, month_end = next_reading(now, entity["last_ts"], entity["reading_days"])
    return {
        "is_counter": entity["aggregation_type"] == "counter",
        "manual_capture": is_manual(entity),
        "capture_mode_options": list(CAPTURE_MODE_LABELS.items()),
        "reading_days": entity["reading_days"],
        "reading_days_label": reading_days_label(entity["reading_days"]),
        "reading_days_options": [(day, reading_days_label(day)) for day in READING_DAYS],
        "reading_deadline": formats.format_date(deadline),
        "reading_stored_as": formats.format_datetime(month_end, seconds=False, comma=True),
    }


def validate(form) -> None:
    mode, days = form.get("capture_mode"), form.get("reading_days")
    if mode is not None and mode not in CAPTURE_MODE_LABELS:
        raise HTTPException(status_code=400, detail=tr("Ungültige Art der Erfassung"))
    if days is not None and days not in {str(day) for day in READING_DAYS}:
        raise HTTPException(status_code=400, detail=tr("Ungültige Frist für die Ablesung"))


def save(index, entity, form) -> None:
    """Nur Zähler haben die Felder; trotzdem mitgeschickte Werte werden sonst verworfen."""
    mode, days = form.get("capture_mode"), form.get("reading_days")
    if entity["aggregation_type"] == "counter" and (mode is not None or days is not None):
        index.set_capture_mode(
            entity["entity_id"], mode or entity["capture_mode"], int(days) if days is not None else entity["reading_days"]
        )
