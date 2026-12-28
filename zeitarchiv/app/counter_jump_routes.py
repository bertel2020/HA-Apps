"""Zählersprung ausgleichen (storage/counter_jump.py): JSON-Routen für Dialog, Ausgleichen, Rückgängig und die Anzeige der
vorhandenen Ausgleiche. Texte zu den Fehlercodes stehen in der Oberfläche."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from . import counter_jump_view, incidents
from .i18n import tr
from .notices import counter_value_label
from .route_support import STORAGE_LOCKED_TIMEOUT_SECONDS
from .storage import counter_jump
from .storage.coordinator import StorageCoordinator
from .storage.counter_jump import JumpError
from .storage.index import Index

#: Zeigt die Oberfläche einen Stand, den es so nicht mehr gibt: 409, sonst 422.
_CONFLICTS = ("already_balanced", "changed", "not_found")


@dataclass(frozen=True)
class CounterJumpDependencies:
    index: Index
    data_dir: Path
    tz: ZoneInfo
    coordinator: StorageCoordinator
    templates: Jinja2Templates


class BalanceBody(BaseModel):
    ts: float
    consumed: float = 0.0
    #: Letzter Wert des Anstiegs, wenn er über mehrere Werte geht.
    until: float | None = None
    #: Der in der Vorschau gezeigte Sprung (``jump``); weicht er ab, wird nichts geändert.
    jump: float | None = None


class UndoBody(BaseModel):
    ts: float


def _refused(error: JumpError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=409 if error.code in _CONFLICTS else 422)


def _labelled(entry: dict, entity: dict) -> dict:
    """Dazu die Werte als Text in der Einheit und mit den Stellen der Entität."""
    names = [key for key in ("value", "previous_value", "jump", "offset", "consumed") if key in entry]
    result = {**entry, "labels": {key: counter_value_label(entry[key], entity) for key in names}}
    if "periods" in entry:
        result["periods"] = {
            name: {
                **period, "before_label": counter_value_label(period["before"], entity),
                "after_label": counter_value_label(period["after"], entity),
            }
            for name, period in entry["periods"].items()
        }
    return result


def create_counter_jump_router(deps: CounterJumpDependencies) -> APIRouter:
    router = APIRouter()
    # Für _rows_table.html: „Sprung ausgeglichen“ und „Sprung ausgleichen …“ je Zeile.
    deps.templates.env.globals["counter_jump_marks"] = lambda entity_id, rows, start, end: counter_jump_view.row_marks(
        deps.data_dir, deps.index, deps.tz, entity_id, rows, start, end
    )

    def now() -> datetime:
        return datetime.now(deps.tz)

    def entity_or_404(entity_id: str) -> dict:
        entity = deps.index.get_entity(entity_id)
        if entity is None:
            raise HTTPException(status_code=404, detail=tr("Unbekannte Entität"))
        return dict(entity)

    @router.get("/entities/{entity_id}/counter-jumps")
    def list_jumps(entity_id: str, start: float | None = None, end: float | None = None):
        entity = entity_or_404(entity_id)
        found = counter_jump.listing(deps.data_dir, deps.index, deps.tz, entity_id, now(), start, end)
        return {"jumps": [_labelled(entry, entity) for entry in found]}

    @router.get("/entities/{entity_id}/counter-jump")
    def preview_jump(entity_id: str, ts: float, consumed: float = 0.0, until: float | None = None):
        entity = entity_or_404(entity_id)
        try:
            found = counter_jump.preview(deps.data_dir, deps.index, deps.tz, entity_id, ts, consumed, now(), until)
        except JumpError as error:
            return _refused(error)
        return {**_labelled(found, entity), "times": counter_jump_view.times(found, deps.tz)}

    @router.post("/entities/{entity_id}/counter-jump")
    def balance_jump(entity_id: str, body: BalanceBody):
        entity = entity_or_404(entity_id)
        if body.jump is not None and not math.isfinite(body.jump):
            return _refused(JumpError("changed"))
        with deps.coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            try:
                entry = counter_jump.balance(
                    deps.data_dir, deps.index, deps.tz, entity_id, body.ts, body.consumed, now(), expected_jump=body.jump,
                    until=body.until,
                )
            except JumpError as error:
                return _refused(error)
            incidents.refresh_entity(deps.data_dir, deps.index, deps.tz, entity_id, now())
        return _labelled(entry, entity)

    @router.post("/entities/{entity_id}/counter-jump/undo")
    def undo_jump(entity_id: str, body: UndoBody):
        entity = entity_or_404(entity_id)
        with deps.coordinator.entity(entity_id, timeout=STORAGE_LOCKED_TIMEOUT_SECONDS):
            entry = counter_jump.undo(deps.data_dir, deps.index, deps.tz, entity_id, body.ts)
            if entry is None:
                return _refused(JumpError("not_found"))
            incidents.refresh_entity(deps.data_dir, deps.index, deps.tz, entity_id, now())
        return _labelled(entry, entity)

    return router
