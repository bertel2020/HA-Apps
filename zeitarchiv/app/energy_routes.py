"""Monatswerte über den Token-Port: die Energiebilanz (``GET /api/energy/months?year=``) und ein einzelner
Energiezähler (``GET /api/energy/entity?entity_id=&year=``).

Für andere Integrationen in Home Assistant, die ältere Jahre zeigen wollen, als dessen Langzeitstatistik reicht.
Je Aufruf ein Kalenderjahr: Ein Monat kostet einen Durchlauf von compute_flow(), viele Jahre auf einmal dauerten zu
lange. Es sind die Zahlen des Energiedashboards, eine zweite Rechnung gibt es nicht. Wie die Routen der Karte prüfen
diese das Token (der Port 8127 ist von außen erreichbar) und haben in nginx.conf je ein exaktes ``location =``.

Die Bilanz (PV, Bezug, Einspeisung, Haus, Preise) kommt nur aus ``/api/energy/months``. ``/api/energy/entity`` ist für
einzelne Zähler ohne Rolle dort (z. B. die Wallbox): eine Entität je Aufruf, nur Energiezähler (Wh, kWh, MWh).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request

from . import card_elements, energie_langzeit
from .energy_units import ENERGY_UNITS
from .i18n import tr
from .storage import query as query_mod
from .storage.index import Index, entity_last_seen
from .storage.paths import validate_entity_id

#: Fassung der Antwort; die Gegenseite rechnet mit einer unbekannten nicht.
SPEC_VERSION = 1

#: Schlüssel der Antwort -> Kennzahl aus compute_flow().
_ENERGY_KEYS = {
    "pv": "erzeugung", "house": "verbrauch", "import": "netzbezug", "export": "einspeisung",
    "battery_in": "speicher_laden", "battery_out": "speicher_entladen",
}
#: Dazu der Preis, der fehlen kann. Fehlt er für einen Teil der Energie, wäre der Betrag zu klein: dann None.
_COST_KEYS = {
    "import_cost": ("netzbezug_cost", "netzbezug"), "avoided_cost": ("vermiedene_kosten", "netzbezug"),
    "feed_in": ("einspeisung_revenue", "einspeisung"),
}


def first_day(index: Index, config: dict, tz: ZoneInfo) -> datetime | None:
    """Ab wann sich das Haus rechnen lässt: mit dem Netzzähler, ohne ihn mit dem ersten Erzeuger."""
    roles = energie_langzeit.role_entities(config)
    starts = [
        entity["first_ts"] for entity_id in roles["netzbezug"] or roles["erzeugung"]
        if (entity := index.get_entity(entity_id)) is not None and entity["first_ts"]
    ]
    return datetime.fromtimestamp(min(starts), tz) if starts else None


def months_of(energy: Any, config: dict, year: int, first: datetime, now: datetime) -> list[dict]:
    """Die Monate des Jahres mit Daten, der laufende bis jetzt."""
    read_cache = query_mod.QueryReadCache()
    months = []
    for month in range(1, 13):
        if not (first.year, first.month) <= (year, month) <= (now.year, now.month):
            continue
        offset = (year - now.year) * 12 + month - now.month
        kpi = energy.compute_flow(config, "month", offset, read_cache=read_cache)["kpi"]
        gaps = {gap.get("key") for gap in kpi.get("kosten_luecke") or []}
        months.append({
            "month": f"{year}-{month:02d}",
            **{key: kpi.get(name) for key, name in _ENERGY_KEYS.items()},
            **{key: None if price in gaps else kpi.get(name) for key, (name, price) in _COST_KEYS.items()},
        })
    return months


#: Ohne empfangenen Wert seit so vielen Tagen gilt ein Zähler als beendet (getauscht, entfernt): Monate nach seinem letzten
#: Wert sind dann null statt 0. Dieselbe Schwelle wie die schwerste Stufe der Meldung „Inaktive Entitäten“
#: (notices.INACTIVE_ENTITY_ERROR_DAYS). Kürzer ginge nicht: Home Assistant meldet einen unveränderten Zähler nicht, eine
#: Wallbox ohne Ladung bleibt also tagelang still und hat trotzdem 0 kWh verbraucht. Als „historisch“ markiert gilt sofort.
ENDED_AFTER_DAYS = 7

#: Nachkommastellen der Monatswerte (wie die Periodensummen des Energiedashboards, 1 Wh).
_DIGITS = 3

#: Jahre, die die Route annimmt (wie ``/api/energy/months``).
_YEARS = range(1970, 2201)


def entity_end(entity: Any, now: datetime, tz: ZoneInfo) -> datetime | None:
    """Zeitpunkt des letzten Werts, wenn der Zähler nichts mehr liefert (historisch oder seit ENDED_AFTER_DAYS still);
    sonst None, dann reichen die Monate bis jetzt."""
    if not entity["last_ts"]:
        return None
    seen = entity_last_seen(entity) or entity["last_ts"]
    if entity["historic"] or now.timestamp() - seen > ENDED_AFTER_DAYS * 86400:
        return datetime.fromtimestamp(entity["last_ts"], tz)
    return None


def entity_answer(energy: Any, index: Index, tz: ZoneInfo, entity_id: str, year: int, now: datetime) -> dict:
    """Antwort von ``/api/energy/entity``: zwölf Monate in kWh, oder ohne Monate mit dem Grund in ``status``."""
    answer: dict[str, Any] = {
        "spec_version": SPEC_VERSION, "year": year, "tz": tz.key, "unit": "kWh", "entity_id": entity_id,
    }
    entity = index.get_entity(entity_id)
    if entity is None or not entity["first_ts"]:
        # Unbekannt oder nie ein Wert: 200 statt 404, die Gegenseite liest 404 als fehlende Route.
        status = {"status": "unknown"} if entity is None else {"status": "unknown", "source_unit": entity["unit"] or None}
        return {**answer, **status, "months": []}
    source_unit = entity["unit"] or None
    # Zustände und Schalter liefert query_series in einem anderen Format, Messwerte als Mittelwert: nie abfragen.
    if entity["aggregation_type"] != "counter":
        return {**answer, "status": "not_energy_counter", "source_unit": source_unit, "months": []}
    if source_unit not in ENERGY_UNITS:
        return {**answer, "status": "unit", "source_unit": source_unit, "months": []}

    first, end = datetime.fromtimestamp(entity["first_ts"], tz), entity_end(entity, now, tz)
    last = end or now
    values = (
        energy.entity_year_months(entity_id, year, now, query_mod.QueryReadCache())
        if first.year <= year <= last.year else {}
    )
    months = []
    for month in range(1, 13):
        start = datetime(year, month, 1, tzinfo=tz)
        stop = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=tz)
        # null: vor dem Archivbeginn, nach dem letzten Wert eines beendeten Zählers, in der Zukunft. Dazwischen heißt ein
        # Monat ohne Bucket 0 (eine Empfangslücke landet als Delta im nächsten Monat mit Wert).
        inside = stop > first and start <= last
        months.append({"month": f"{year}-{month:02d}", "value": round(values.get(month, 0.0), _DIGITS) if inside else None})
    return {
        **answer, "status": "ok", "source_unit": source_unit, "aggregation": "sum",
        "first_day": first.date().isoformat(), "last_day": end.date().isoformat() if end else None, "months": months,
    }


def create_energy_router(index: Index, tz: ZoneInfo, check_auth: Callable[..., None]) -> APIRouter:
    router = APIRouter()
    # Eine Abfrage zur Zeit: sie rechnet bis zu zwölf Monate und soll die Oberfläche nicht ausbremsen.
    slot = threading.BoundedSemaphore(1)

    @router.get("/api/energy/months")
    def energy_months(
        request: Request,
        year: int = Query(ge=1970, le=2200),
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> dict:
        """Energie (kWh) und Beträge je Monat eines Jahres, dazu der erste Tag mit Daten."""
        check_auth(authorization, getattr(request.state, "request_id", "-"), x_zeitarchiv_integration_version)
        from . import currency  # noqa: PLC0415
        from .energiedashboard_routes import _load_config  # noqa: PLC0415 — zieht fast die ganze App nach sich

        energy, config = card_elements.CONTEXT.energie, _load_config(index)
        if energy is None or not energie_langzeit.is_configured(config):
            raise HTTPException(status_code=409, detail=tr("Im Energiedashboard nicht eingerichtet"))
        if not slot.acquire(blocking=False):
            raise HTTPException(status_code=429, detail=tr("Zu viele gleichzeitige Abfragen"))
        try:
            now, first = datetime.now(tz), first_day(index, config, tz)
            return {
                "spec_version": SPEC_VERSION, "unit": "kWh", "currency": currency._currency_for(index)[1],  # noqa: SLF001
                "first_day": first.date().isoformat() if first else None, "year": year, "tz": tz.key,
                "months": months_of(energy, config, year, first, now) if first else [],
            }
        finally:
            slot.release()

    # Eigener Platz, nicht der von /api/energy/months: eine Bilanz-Abfrage soll die Zähler der Gegenseite nicht aussperren.
    entity_slot = threading.BoundedSemaphore(1)

    @router.get("/api/energy/entity")
    def energy_entity(
        request: Request,
        entity_id: str = Query(),
        year: int = Query(),
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> dict:
        """Energie (kWh) eines Zählers je Monat eines Jahres, dazu Beginn und gegebenenfalls Ende seines Archivs."""
        check_auth(authorization, getattr(request.state, "request_id", "-"), x_zeitarchiv_integration_version)
        try:
            validate_entity_id(entity_id)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from None
        # Erst nach dem Token geprüft (sonst verriete ein 422 vor dem 401 die Route), deshalb nicht über Query(ge=, le=).
        if year not in _YEARS:
            raise HTTPException(status_code=400, detail=tr("Ungültiger Monat oder ungültiges Jahr"))
        energy = card_elements.CONTEXT.energie
        if energy is None:
            raise HTTPException(status_code=409, detail=tr("Im Energiedashboard nicht eingerichtet"))
        if not entity_slot.acquire(blocking=False):
            raise HTTPException(status_code=429, detail=tr("Zu viele gleichzeitige Abfragen"))
        try:
            return entity_answer(energy, index, tz, entity_id, year, datetime.now(tz))
        finally:
            entity_slot.release()

    return router
