"""Sortierpfeile: überall dieselbe Regel wie in app.css — aufsteigend ↓, absteigend ↑.

Vorher zeigten Backup-Liste, Berichte, das Sortiermenü der Kartenansicht und der
Energie-Langzeitvergleich die Gegenrichtung; das Kartenmenü sogar bei derselben
Tabelle anders als ihr Spaltenkopf."""

from __future__ import annotations

import re

from _paths import APP, APP_CSS, STATIC

SERVER_RULE = '"arrow": ("↓" if direction == "asc" else "↑") if sort == key else ""'


def test_css_rule_is_ascending_down() -> None:
    css = APP_CSS.read_text(encoding="utf-8")
    assert 'table.dt th.dt-sort-asc::after{content:" ↓";}' in css
    assert 'table.dt th.dt-sort-desc::after{content:" ↑";}' in css


def test_every_server_side_arrow_follows_the_rule() -> None:
    found = 0
    for path in APP.rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r'"arrow":\s*\(', line):
                assert SERVER_RULE in line, f"{path.name}: {line.strip()}"
                found += 1
    assert found >= 4  # Entitäten, Export, Backup-Liste, Berichte


def test_card_sort_menu_and_energy_longterm_follow_the_rule() -> None:
    cards = (STATIC / "js" / "table-cards.js").read_text(encoding="utf-8")
    assert "if (cell.classList.contains('dt-sort-asc')) return '↓';" in cards
    assert "if (cell.classList.contains('dt-sort-desc')) return '↑';" in cards
    longterm = (STATIC / "js" / "energie-langzeit.js").read_text(encoding="utf-8")
    assert "dir === 'desc' ? '↑' : '↓'" in longterm
    assert "▲" not in longterm.split("function sortHead", 1)[1].split("\n  }\n", 1)[0]
