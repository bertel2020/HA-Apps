"""„Größte Entitäten“ der Statistik-Seite: die zehn Entitäten mit der größten
Archivgröße und die zehn mit den meisten Datensätzen, fertig formatiert. Beide
Listen werden mit der Seite ausgeliefert; die Umschaltung Größe | Datensätze
blendet nur um (statistik.js), ohne eigene Route."""

from __future__ import annotations

from .formatting import entity_display_name, format_int, format_size, format_type, format_value

LIMIT = 10


def _row(entity: dict, archive_bytes: int, largest_bytes: int) -> dict:
    size = entity["size_bytes"] or 0
    rows = entity["rows"] or 0
    return {
        "entity_id": entity["entity_id"],
        "name": entity_display_name(entity["entity_id"], entity["friendly_name"], entity["custom_name"]),
        "type": format_type(entity["aggregation_type"]),
        "rows": format_int(rows),
        "rows_raw": rows,
        "size": format_size(size),
        "size_raw": size,
        # Anteil am ganzen Archiv; der Balken misst dagegen an der größten
        # Entität der Liste, sonst wären bei 178 Entitäten alle Balken winzig.
        "percent": format_value(size / archive_bytes * 100, 1) if archive_bytes else format_value(0, 1),
        "bar_percent": round(size / largest_bytes * 100, 1) if largest_bytes else 0,
        "bytes_per_row": format_value(size / rows, 1) if rows else None,
        "bytes_per_row_raw": size / rows if rows else 0,
    }


def context(index, archive_bytes: int) -> dict:
    """{"bytes": [...], "rows": [...]} — je höchstens LIMIT Zeilen."""
    result = {}
    for order in ("bytes", "rows"):
        entities = index.get_top_entities(order, LIMIT)
        largest = max((e["size_bytes"] or 0 for e in entities), default=0)
        result[order] = [_row(e, archive_bytes, largest) for e in entities]
    return result
