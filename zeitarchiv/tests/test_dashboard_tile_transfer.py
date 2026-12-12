"""Werte-Kachel auf ein anderes Dashboard kopieren oder verschieben (Index und Routen)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.storage.index import Index


@pytest.fixture
def index(tmp_path: Path):
    idx = Index(tmp_path / "index.sqlite")
    idx.get_or_create_entity("sensor.one", "sensor", "measurement", "°C")
    yield idx
    idx.close()


def _tiles(idx: Index, dashboard_id: int) -> list[str]:
    """Reihenfolge eines Dashboards als Liste: Sektionsnamen und 'tile:<Titel>'."""
    return [
        ("section:" + (p["title"] or "")) if p["item_type"] == "section" else "tile:" + (p["title"] or "")
        for p in idx.list_dashboard_pins(dashboard_id)
    ]


def _pin(idx: Index, dashboard_id: int, title: str) -> int:
    pin_id = idx.pin_entity_to_dashboard(dashboard_id, "sensor.one")
    idx.set_dashboard_entity_pin_title(dashboard_id, pin_id, title)
    return pin_id


def test_copy_keeps_the_original_and_takes_every_setting_along(index: Index) -> None:
    source = index.get_default_dashboard_id()
    target = index.create_dashboard("Ziel")
    pin = _pin(index, source, "Original")
    index.set_dashboard_entity_pin_metrics(source, pin, primary_metric="avg")
    index.set_dashboard_entity_pin_size(source, pin, 2, 1)

    new_id = index.transfer_entity_pin(source, pin, target, None, move=False)

    assert new_id != pin
    assert _tiles(index, source) == ["tile:Original"]
    copied = index.list_dashboard_pins(target)[0]
    assert (copied["title"], copied["primary_metric"], copied["grid_cols"], copied["grid_rows"]) == ("Original", "avg", 2, 1)
    assert copied["item_id"] == copied["id"] == new_id


def test_move_removes_the_original(index: Index) -> None:
    source = index.get_default_dashboard_id()
    target = index.create_dashboard("Ziel")
    pin = _pin(index, source, "A")
    index.transfer_entity_pin(source, pin, target, None, move=True)
    assert _tiles(index, source) == []
    assert _tiles(index, target) == ["tile:A"]


def test_the_tile_lands_at_the_end_of_the_chosen_section(index: Index) -> None:
    source = index.get_default_dashboard_id()
    target = index.create_dashboard("Ziel")
    index.add_dashboard_section(target, "S1")
    _pin(index, target, "in-S1")
    index.add_dashboard_section(target, "S2")
    _pin(index, target, "in-S2")
    s1 = [p["id"] for p in index.list_dashboard_pins(target) if p["title"] == "S1"][0]
    pin = _pin(index, source, "neu")

    index.transfer_entity_pin(source, pin, target, s1, move=False)
    assert _tiles(index, target) == ["section:S1", "tile:in-S1", "tile:neu", "section:S2", "tile:in-S2"]

    # „ohne Sektion“ = vor der ersten Sektion, bei einem Dashboard ohne Sektionen ans Ende
    index.transfer_entity_pin(source, pin, target, None, move=False)
    assert _tiles(index, target)[0] == "tile:neu"
    plain = index.create_dashboard("Schlicht")
    _pin(index, plain, "x")
    index.transfer_entity_pin(source, pin, plain, None, move=False)
    assert _tiles(index, plain) == ["tile:x", "tile:neu"]


def test_move_into_a_duplicated_dashboard_does_not_hit_the_unique_rule(index: Index) -> None:
    """duplicate_dashboard() übernimmt item_id des Originals; ein UPDATE der dashboard_id liefe in die UNIQUE-Regel."""
    source = index.get_default_dashboard_id()
    pin = _pin(index, source, "A")
    copy_id = index.duplicate_dashboard(source)
    index.transfer_entity_pin(source, pin, copy_id, None, move=True)
    assert _tiles(index, copy_id) == ["tile:A", "tile:A"]
    assert _tiles(index, source) == []


def test_a_full_target_refuses_but_a_move_inside_the_dashboard_still_works(index: Index) -> None:
    source = index.get_default_dashboard_id()
    target = index.create_dashboard("Voll")
    for i in range(index.DASHBOARD_TILE_LIMIT):
        _pin(index, target, f"t{i}")
    pin = _pin(index, source, "A")
    with pytest.raises(OverflowError):
        index.transfer_entity_pin(source, pin, target, None, move=False)
    index.add_dashboard_section(target, "S")
    section = [p["id"] for p in index.list_dashboard_pins(target) if p["item_type"] == "section"][0]
    inner = index.list_dashboard_pins(target)[0]["item_id"]
    index.transfer_entity_pin(target, inner, target, section, move=True)
    assert _tiles(index, target)[-1] == "tile:t0"
    assert len(_tiles(index, target)) == index.DASHBOARD_TILE_LIMIT + 1


def test_locked_dashboards_and_unknown_ids_are_refused(index: Index) -> None:
    source = index.get_default_dashboard_id()
    target = index.create_dashboard("Ziel")
    pin = _pin(index, source, "A")
    index.set_dashboard_locked(target, True)
    with pytest.raises(PermissionError):
        index.transfer_entity_pin(source, pin, target, None, move=False)
    index.set_dashboard_locked(target, False)
    index.set_dashboard_locked(source, True)
    with pytest.raises(PermissionError):
        index.transfer_entity_pin(source, pin, target, None, move=True)
    index.transfer_entity_pin(source, pin, target, None, move=False)  # Kopieren aus fixiertem Dashboard ist erlaubt
    with pytest.raises(LookupError):
        index.transfer_entity_pin(source, 9999, target, None, move=False)
    with pytest.raises(LookupError):
        index.transfer_entity_pin(source, pin, 9999, None, move=False)
    with pytest.raises(LookupError):
        index.transfer_entity_pin(source, pin, target, 9999, move=False)


def test_size_follows_the_precise_mode_of_the_target(index: Index) -> None:
    source = index.get_default_dashboard_id()
    precise = index.create_dashboard("Präzise")
    index.set_dashboard_precise_mode(precise, True)
    pin = _pin(index, source, "A")
    index.set_dashboard_entity_pin_size(source, pin, 3, 2)
    index.transfer_entity_pin(source, pin, precise, None, move=False)
    assert [(p["grid_cols"], p["grid_rows"]) for p in index.list_dashboard_pins(precise)] == [(6, 4)]
    back = index.list_dashboard_pins(precise)[0]["item_id"]
    index.transfer_entity_pin(precise, back, source, None, move=False)
    sizes = [(p["grid_cols"], p["grid_rows"]) for p in index.list_dashboard_pins(source)]
    assert (3, 2) in sizes


def test_routes_transfer_and_report_errors(client) -> None:
    from app.main import index as app_index

    app_index.get_or_create_entity("sensor.transfer", "sensor", "measurement", "°C")
    source = app_index.create_dashboard("Quelle")
    target = app_index.create_dashboard("Ziel")
    pin = app_index.pin_entity_to_dashboard(source, "sensor.transfer")
    try:

        targets = client.get("/dashboard/transfer-targets").json()
        assert targets["limit"] == app_index.DASHBOARD_TILE_LIMIT
        assert any(t["id"] == target and t["used"] == 0 and not t["locked"] for t in targets["targets"])

        res = client.post(
            f"/dashboard/entity/{pin}/transfer?dashboard_id={source}",
            data={"target_dashboard_id": str(target), "section_id": "", "mode": "move"},
        )
        assert res.status_code == 200
        assert '"tileTransferred"' in res.headers["HX-Trigger"]
        assert len(app_index.list_dashboard_pins(target)) == 1
        assert app_index.list_dashboard_pins(source) == []

        gone = client.post(
            f"/dashboard/entity/{pin}/transfer?dashboard_id={source}",
            data={"target_dashboard_id": str(target), "section_id": "", "mode": "copy"},
        )
        assert gone.status_code == 404
        bad = client.post(
            f"/dashboard/entity/{pin}/transfer?dashboard_id={source}", data={"target_dashboard_id": "x", "section_id": ""}
        )
        assert bad.status_code == 422
    finally:
        # Das gemeinsame Test-Index bleibt sauber: Dashboards tauchen als Kacheln der Übersicht auf.
        app_index.delete_dashboard(source)
        app_index.delete_dashboard(target)


def test_a_vanished_target_or_section_is_reported_as_such(client) -> None:
    from app.main import index as app_index

    app_index.get_or_create_entity("sensor.vanish", "sensor", "measurement", "°C")
    source = app_index.create_dashboard("Quelle2")
    target = app_index.create_dashboard("Ziel2")
    try:
        pin = app_index.pin_entity_to_dashboard(source, "sensor.vanish")
        for form in (
            {"target_dashboard_id": "999999", "section_id": ""},
            {"target_dashboard_id": str(target), "section_id": "999999"},
        ):
            res = client.post(f"/dashboard/entity/{pin}/transfer?dashboard_id={source}", data={**form, "mode": "copy"})
            assert res.status_code == 404
            assert res.json()["detail"].startswith("Ziel nicht gefunden")
        assert app_index.list_dashboard_pins(target) == []
    finally:
        app_index.delete_dashboard(source)
        app_index.delete_dashboard(target)


def test_value_tile_menu_offers_copy_and_move(client) -> None:
    from app.main import index as app_index

    app_index.get_or_create_entity("sensor.menu", "sensor", "measurement", "°C")
    dashboard = app_index.create_dashboard("Menü")
    try:
        pin = app_index.pin_entity_to_dashboard(dashboard, "sensor.menu")
        page = client.get(f"/dashboards/{dashboard}").text
        assert f"tileTransfer({pin}, {dashboard}," in page
        assert "Kopieren nach …" in page and "Verschieben nach …" in page
        # tojson maskiert keine doppelten Anführungszeichen: Die Attribute müssen einfach gequotet sein,
        # sonst endet x-data/x-text mitten im Ausdruck und Alpine bricht ab.
        assert "x-data='tileTransfer(" in page
        assert 'x-text=\'mode === "copy" ?' in page
        assert 'x-data="tileTransfer(' not in page
        # Escape wird nur am Dialog behandelt (erst Zieldialog, dann Einstellungen), nicht zusätzlich am Overlay.
        assert page.count("@keydown.escape.window") >= 1 and ':inert="open"' in page
    finally:
        app_index.delete_dashboard(dashboard)
