"""Eine Kachel mit unerwarteten Daten fehlt, statt die ganze Dashboard-Seite zu stoppen (dashboard_tiles.py)."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from app import dashboard_tiles
from app.storage.index import Index

TZ = ZoneInfo("Europe/Berlin")


def test_a_failing_tile_is_skipped_and_the_others_stay(tmp_path, monkeypatch) -> None:
    index = Index(tmp_path / "index.sqlite")
    try:
        dashboard_id = index.get_default_dashboard_id()
        monkeypatch.setattr(
            index, "list_dashboard_pins",
            lambda _id: [
                {"item_type": "cleanup", "item_id": 1, "id": 1, "grid_cols": 1, "grid_rows": 1},
                {"item_type": "cleanup", "item_id": 2, "id": 2, "grid_cols": 1, "grid_rows": 1},
            ],
        )
        calls = []

        def build(_index, _tz, pin):
            calls.append(pin["item_id"])
            if pin["item_id"] == 1:
                raise KeyError("kaputt")
            return {"kind": "cleanup", "pin_id": pin["item_id"]}

        monkeypatch.setattr(dashboard_tiles.cleanup_tile, "build", build)
        context = dashboard_tiles.tiles_context(index, TZ, dashboard_id)
    finally:
        index.close()
    assert calls == [1, 2]
    assert [t["pin_id"] for g in context["groups"] for t in g["tiles"]] == [2]
