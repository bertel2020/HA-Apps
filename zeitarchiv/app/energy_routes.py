"""Energiewerte über den Token-Port: die Monate der Energiebilanz (``GET /api/energy/months?year=``) und einzelne
Energiezähler je Stunde, Tag, Monat oder Jahr (``GET /api/energy``).

Für andere Integrationen in Home Assistant, die ältere Zeiträume zeigen wollen, als dessen Langzeitstatistik reicht.
Die Bilanz kostet je Monat einen Durchlauf von compute_flow(), deshalb ein Kalenderjahr je Aufruf; es sind die Zahlen
des Energiedashboards, eine zweite Rechnung gibt es nicht. Die Zähler rechnet energy_series.py aus Stunden-Rollup und
Rohwerten. Wie die Routen der Karte prüfen beide das Token (der Port 8127 ist von außen erreichbar) und haben in
nginx.conf je ein exaktes ``location =``.

Die Bilanz (PV, Bezug, Einspeisung, Haus, Preise) kommt nur aus ``/api/energy/months``. ``/api/energy`` ist für einzelne
Zähler, mit oder ohne Rolle dort (z. B. die Wallbox): bis zu 16 Entitäten je Aufruf, nur Energiezähler (Wh, kWh, MWh).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request

from . import card_elements, energie_langzeit, energy_series
from .i18n import tr
from .storage import query as query_mod
from .storage.index import Index
from .storage.paths import InvalidEntityIdError, validate_entity_id

#: Fassung der Antwort; die Gegenseite rechnet mit einer unbekannten nicht.
SPEC_VERSION = 1
#: So lange wartet eine Zähler-Abfrage auf die laufende, bevor sie mit 429 abgewiesen wird.
SERIES_WAIT_SECONDS = 5.0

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


def series_answer(
    data_dir: Path, index: Index, app_tz: ZoneInfo, window: energy_series.Window, entity_ids: list[str], now: datetime,
    *, include_gaps: bool = True,
) -> dict:
    """Antwort von ``/api/energy``: die Abschnitte und je Entität ihre Werte (siehe energy_series.entity_answer)."""
    read_cache = query_mod.QueryReadCache()
    return {
        "spec_version": SPEC_VERSION, "tz": window.tz.key, "unit": "kWh", "resolution": window.resolution,
        "from": window.from_value, "to": window.to_value, "buckets": window.labels,
        "entities": {
            entity_id: energy_series.entity_answer(
                data_dir, index, app_tz, window, entity_id, now, read_cache, include_gaps=include_gaps,
            )
            for entity_id in entity_ids
        },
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
        """Energie (kWh) und Beträge je Monat eines Jahres, dazu der erste Tag mit Daten. Auch mit dem Lese-Token:
        nur Summen über die Rollen des Energiedashboards, keine einzelnen Entitäten (Entscheidung 18.12.2026)."""
        check_auth(
            authorization, getattr(request.state, "request_id", "-"), x_zeitarchiv_integration_version, level="read",
        )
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
    series_slot = threading.BoundedSemaphore(1)

    @router.get("/api/energy")
    def energy_series_route(
        request: Request,
        entity_id: list[str] | None = Query(default=None),
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        resolution: str | None = Query(default=None),
        tz_name: str | None = Query(default=None, alias="tz"),
        gaps: str | None = Query(default=None),
        authorization: str | None = Header(default=None),
        x_zeitarchiv_integration_version: str | None = Header(default=None),
    ) -> dict:
        """Energie (kWh) einzelner Zähler je Stunde, Tag, Monat oder Jahr, dazu Abdeckung und Lücken. Mit dem
        Lese-Token sieht eine nicht freigegebene Entität aus wie eine unbekannte (ohne Einheit)."""
        grant = check_auth(
            authorization, getattr(request.state, "request_id", "-"), x_zeitarchiv_integration_version, level="read",
        )
        # Alles erst nach dem Token geprüft (sonst verriete ein 422 vor dem 401 die Route), deshalb ohne Pflichtfelder.
        try:
            entity_ids = list(dict.fromkeys(entity_id or []))
            if not entity_ids:
                raise energy_series.RequestError(tr("Ungültige Entitäts-ID"))
            if len(entity_id or []) > energy_series.MAX_ENTITIES:
                raise energy_series.RequestError(tr("Zu viele Entitäten ausgewählt"))
            for item in entity_ids:
                validate_entity_id(item)
            if gaps not in (None, "0", "1"):
                raise energy_series.RequestError(f"{tr('Ungültige Eingabe')}: gaps")
            window = energy_series.parse_window(resolution, from_, to, energy_series.parse_tz(tz_name, tz))
            if (len(window.bounds) - 1) * len(entity_ids) > energy_series.MAX_CELLS:
                raise energy_series.RequestError(f"{tr('Ungültiger Zeitraum')} (> {energy_series.MAX_CELLS})")
        except (energy_series.RequestError, InvalidEntityIdError) as err:
            raise HTTPException(status_code=400, detail=str(err)) from None
        energy = card_elements.CONTEXT.energie
        if energy is None:
            raise HTTPException(status_code=409, detail=tr("Im Energiedashboard nicht eingerichtet"))
        # Kurz warten statt sofort 429: die Gegenseite fragt oft mehrere Zeiträume nacheinander, eine Abfrage dauert
        # meist weniger als eine Sekunde. Die Route ist synchron und läuft im Threadpool, das Warten blockiert keine
        # andere Anfrage.
        if not series_slot.acquire(timeout=SERIES_WAIT_SECONDS):
            raise HTTPException(status_code=429, detail=tr("Zu viele gleichzeitige Abfragen"))
        try:
            allowed = entity_ids if grant is None else [item for item in entity_ids if grant.allows(item)]
            answer = series_answer(
                energy.deps.data_dir, index, tz, window, allowed, datetime.now(tz), include_gaps=gaps != "0",
            )
            if len(allowed) < len(entity_ids):
                hidden = energy_series.unknown_answer(include_gaps=gaps != "0")
                answer["entities"] = {item: answer["entities"].get(item) or hidden for item in entity_ids}
            return answer
        finally:
            series_slot.release()

    return router
