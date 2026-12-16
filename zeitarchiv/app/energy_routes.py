"""Monatswerte der Energiebilanz über den Token-Port (``GET /api/energy/months?year=``).

Für andere Integrationen in Home Assistant, die ältere Jahre zeigen wollen, als dessen Langzeitstatistik reicht.
Je Aufruf ein Kalenderjahr: Ein Monat kostet einen Durchlauf von compute_flow(), viele Jahre auf einmal dauerten zu
lange. Es sind die Zahlen des Energiedashboards, eine zweite Rechnung gibt es nicht. Wie die Routen der Karte prüft
diese das Token (der Port 8127 ist von außen erreichbar) und hat in nginx.conf ein exaktes ``location =``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request

from . import card_elements, energie_langzeit
from .i18n import tr
from .storage import query as query_mod
from .storage.index import Index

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

    return router
