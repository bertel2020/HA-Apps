"""Verknüpfte Dashboards: Format der Spalte dashboards.links.

Eine JSON-Liste in der gewählten Reihenfolge. Ein Ziel ist die ID eines eigenen Dashboards (Zahl) oder der Schlüssel
einer der beiden festen Seiten. IDs statt Namen, weil Namen sich ändern; sie werden nie neu vergeben (AUTOINCREMENT)."""

from __future__ import annotations

import json

FIXED_TARGETS = ("energie", "wetter")
MAX_LINKS = 6


def is_target(value: object) -> bool:
    return value in FIXED_TARGETS if isinstance(value, str) else type(value) is int


def parse_links(raw: object) -> list[int | str]:
    """Gespeicherte Ziele; Unlesbares ergibt keine Links, nie einen Fehler auf der Seite."""
    try:
        values = json.loads(raw) if isinstance(raw, str) else []
    except json.JSONDecodeError:
        return []
    return [v for v in values if is_target(v)] if isinstance(values, list) else []


def dump_links(links: list[int | str]) -> str:
    return json.dumps(links)
