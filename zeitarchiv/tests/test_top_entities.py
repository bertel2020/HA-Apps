"""Statistik-Seite: „Größte Entitäten“ (Top 10 nach Größe bzw. Datensätzen)."""

from __future__ import annotations

from _paths import STATIC, page_text


class _FakeIndex:
    def __init__(self, entities: list[dict]) -> None:
        self.entities = entities

    def get_top_entities(self, order_by: str, limit: int = 10) -> list[dict]:
        key = "size_bytes" if order_by == "bytes" else "rows"
        return sorted(self.entities, key=lambda e: (-e[key], e["entity_id"]))[:limit]


def _entity(entity_id: str, rows: int, size: int) -> dict:
    return {"entity_id": entity_id, "friendly_name": entity_id.upper(), "custom_name": None,
            "aggregation_type": "standard", "rows": rows, "size_bytes": size}


def test_both_orders_are_limited_to_ten_and_sorted() -> None:
    from app import top_entities

    entities = [_entity(f"sensor.e{i:02d}", rows=1000 - i, size=i * 100) for i in range(15)]
    result = top_entities.context(_FakeIndex(entities), archive_bytes=sum(e["size_bytes"] for e in entities))
    assert [r["entity_id"] for r in result["bytes"]][:2] == ["sensor.e14", "sensor.e13"]
    assert [r["entity_id"] for r in result["rows"]][:2] == ["sensor.e00", "sensor.e01"]
    assert len(result["bytes"]) == len(result["rows"]) == 10


def test_bar_is_relative_to_the_largest_row_and_empty_entities_do_not_divide_by_zero() -> None:
    from app import top_entities

    result = top_entities.context(_FakeIndex([_entity("sensor.a", 10, 400), _entity("sensor.b", 0, 0)]), archive_bytes=800)
    big, empty = result["bytes"]
    assert big["bar_percent"] == 100 and empty["bar_percent"] == 0
    assert big["bytes_per_row_raw"] == 40 and empty["bytes_per_row"] is None
    assert top_entities.context(_FakeIndex([]), archive_bytes=0) == {"bytes": [], "rows": []}


def test_index_query_orders_by_size_and_by_records_without_deleted_rows() -> None:
    from app.main import index as app_index

    # Werte weit über allem, was andere Tests anlegen, damit die drei vorn stehen;
    # vorhandene Entitäten bleiben unangetastet.
    huge = 10**15
    with app_index._conn:
        for entity_id, rows, deleted, size in [("sensor.big", huge, 0, huge * 9), ("sensor.many", huge * 50, huge * 10, huge * 5), ("sensor.small", huge * 2, 0, huge)]:
            app_index._conn.execute(
                "INSERT INTO entities (entity_id, aggregation_type, row_count, deleted_count, size_bytes, updated_at) VALUES (?, 'standard', ?, ?, ?, 0)",
                (entity_id, rows, deleted, size),
            )
    try:
        assert [e["entity_id"] for e in app_index.get_top_entities("bytes", 2)] == ["sensor.big", "sensor.many"]
        by_rows = app_index.get_top_entities("rows", 10)
        assert by_rows[0]["entity_id"] == "sensor.many" and by_rows[0]["rows"] == huge * 40
    finally:
        with app_index._conn:
            app_index._conn.execute("DELETE FROM entities WHERE entity_id IN ('sensor.big', 'sensor.many', 'sensor.small')")


def test_template_renders_both_lists_and_the_toggle_switches_tbodies() -> None:
    source = page_text("statistik.html")
    js = (STATIC / "js" / "pages" / "statistik.js").read_text(encoding="utf-8")
    assert "function setTopEntitiesOrder(order)" in js and "body.hidden = body.dataset.order !== order" in js
    assert 'id="top-entities-seg"' in source
    assert '<tbody data-order="{{ order }}"{% if order != "bytes" %} hidden{% endif %}>' in source
    assert "{{ app_root }}/entities/{{ row.entity_id }}" in source
