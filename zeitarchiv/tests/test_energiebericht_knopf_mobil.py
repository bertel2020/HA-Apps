"""Der Bericht-Knopf wird auch auf dem Telefon angeboten.

Bis Dezember 2026 war er unter 700px ausgeblendet: Der Energiebericht hatte kein
mobiles Layout, bei 375px liefen 299px aus dem Fenster. Seit der Bericht auf
dem Handy zweispaltige Kennzahlen und untereinander stehende Karten hat
(gemessen: 375px Seite in 375px Fenster, ebenso bei 640 und 660px), führt der
Knopf in eine Seite, die dort funktioniert. Diese Tests halten beide Seiten
fest: der Knopf bleibt sichtbar, und der Bericht behält sein Handy-Layout.
"""

from __future__ import annotations

from _paths import APP


def _css(name: str) -> str:
    return (APP / f"static/css/pages/{name}").read_text(encoding="utf-8")


def test_the_report_button_is_not_hidden_on_small_screens() -> None:
    css = _css("energiedashboard.css").replace(" ", "")
    assert ".edash-report-btn{display:none;}" not in css


def test_on_a_phone_navigation_and_report_button_share_one_row() -> None:
    """Im Fluss stand der Knopf allein in einer dritten Zeile; das Raster setzt
    die Auswahl über die ganze Zeile und Navigation + Knopf darunter."""
    css = _css("energiedashboard.css")
    start = css.rindex("@media(max-width:560px){", 0, css.index(".edash-period-pills{grid-column"))
    mobil = css[start:]
    mobil = mobil[: mobil.index("\n  }\n")]
    assert "display:grid;grid-template-columns:minmax(0,1fr) auto;" in mobil
    # Seit der Woche (fünf Knöpfe, Roadmap 1.94) füllt die Auswahl die Zeile, die Knöpfe teilen sie sich.
    assert ".edash-period-pills{grid-column:1 / -1;justify-self:stretch;gap:2px;}" in mobil
    assert ".edash-period-pills button{flex:1 1 auto;" in mobil
    assert ".edash-period-nav-label{min-width:0;}" in mobil


def test_the_report_keeps_its_phone_layout() -> None:
    css = _css("energiedashboard_report.css")
    assert "@media (max-width:640px){.kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));}" in css
    # Muss hinter der Grundregel stehen, sonst gewinnt "1fr 1fr" und die Seite
    # wird bei 375px 639px breit.
    base = css.index(".two-col{display:grid;grid-template-columns:1fr 1fr;")
    mobile = css.index("@media (max-width:640px){.two-col{grid-template-columns:minmax(0,1fr);}}")
    assert mobile > base
