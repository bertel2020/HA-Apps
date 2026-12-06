"""Zahlen-, Datums- und Uhrzeitformat (de-DE / en-GB / en-US), getrennt von der Sprache."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app import formats
from app.formatting import format_int, format_size, format_time, format_timestamp, format_value, parse_localized_number

MOMENT = datetime(2026, 10, 7, 8, 41, 7, tzinfo=ZoneInfo("Europe/Berlin"))
AFTERNOON = datetime(2026, 10, 7, 15, 5, 9, tzinfo=ZoneInfo("Europe/Berlin"))


@pytest.fixture
def locale():
    """Setzt das Format der „Anfrage“ und stellt es danach wieder zurück."""
    token = None

    def use(name: str) -> None:
        nonlocal token
        token = formats.current_format.set(name)

    yield use
    if token is not None:
        formats.current_format.reset(token)


@pytest.mark.parametrize(
    ("setting", "header", "language", "expected"),
    [
        # feste Auswahl gewinnt immer
        ("en-US", "de-DE,de;q=0.9", "de", "en-US"),
        ("de-DE", "en-GB", "en", "de-DE"),
        # auto: Region im Header
        ("auto", "en-GB,en;q=0.9", "en", "en-GB"),
        ("auto", "en-US,en;q=0.9", "en", "en-US"),
        ("auto", "en-AU", "en", "en-GB"),
        ("auto", "en-CA", "en", "en-US"),
        ("auto", "de-AT,de;q=0.9", "de", "de-DE"),
        # auto: nur Sprache → britisch, weil Tag vor Monat und 24-Stunden-Uhr zum Rest der App passen
        ("auto", "en", "en", "en-GB"),
        # auto: unbekannte Sprache im Header → nach Oberflächensprache
        ("auto", "sv-SE,sv;q=0.9", "en", "en-GB"),
        ("auto", "sv-SE", "de", "de-DE"),
        ("auto", "", "de", "de-DE"),
        (None, "en-US", "en", "en-US"),
        ("unbekannt", "en-GB", "en", "en-GB"),
    ],
)
def test_the_format_follows_the_setting_then_the_browser_then_the_language(setting, header, language, expected) -> None:
    assert formats.resolve_format(setting, header, language) == expected


def test_every_choice_is_a_known_format_or_auto() -> None:
    assert set(formats.format_choices()) == {"auto", *(name for name in formats.FORMATS if formats.available(name))}


@pytest.fixture
def released(monkeypatch):
    """Setzt die Freigabe für die Dauer eines Tests: genau die genannten Sprachen (dazu de/en) sind wählbar."""
    import dataclasses

    from app import locales

    def use(*codes: str) -> None:
        patched = {code: dataclasses.replace(loc, released=code in ("de", "en", *codes)) for code, loc in locales.LOCALES.items()}
        monkeypatch.setattr(locales, "LOCALES", patched)

    return use


def test_formats_of_unreleased_languages_are_neither_offered_nor_picked(released) -> None:
    released()
    for name in ("fr-FR", "es-ES", "pt-PT", "pl-PL", "nl-NL", "it-IT"):
        assert not formats.available(name)
        assert name not in formats.format_choices()
        assert formats.resolve_format(name, "", "de") == "de-DE"
    assert formats.resolve_format("auto", "fr-FR,fr;q=0.9", "en") == "en-GB"
    assert formats.resolve_format("auto", "pt", "de") == "de-DE"


def test_polish_is_offered_as_a_beta() -> None:
    """Roadmap 1.90 P5: Polnisch ist freigegeben (Beta), sein Format wählbar und aus dem Browser erkannt."""
    from app import i18n, locales

    assert locales.LOCALES["pl"].released and i18n.LANGUAGES["pl"] == "Polski (Beta)"
    assert "pl-PL" in formats.format_choices()
    assert formats.resolve_format("auto", "pl-PL,pl;q=0.9", "de") == "pl-PL"
    assert i18n.matched_language("pl-PL,pl;q=0.9") == "pl"


@pytest.mark.parametrize(
    ("header", "language", "expected"),
    [("fr-FR,fr;q=0.9", "de", "fr-FR"), ("fr-CA", "de", "fr-FR"), ("es", "en", "es-ES"), ("pt-PT", "de", "pt-PT"),
     ("", "fr", "fr-FR"), ("pl-PL,pl;q=0.9", "de", "pl-PL"), ("pl", "en", "pl-PL"),
     ("nl-NL,nl;q=0.9", "de", "nl-NL"), ("nl-BE", "en", "nl-NL"), ("it", "de", "it-IT"), ("", "it", "it-IT")],
)
def test_a_released_language_brings_its_format(released, header, language, expected) -> None:
    released("fr", "es", "pt", "pl", "nl", "it")
    assert formats.resolve_format("auto", header, language) == expected
    assert expected in formats.format_choices()


@pytest.mark.parametrize("name", ["fr-FR", "es-ES", "pt-PT", "it-IT"])
def test_romance_formats_group_with_a_dot_and_write_the_day_first(locale, name) -> None:
    locale(name)
    assert format_int(5570121) == "5.570.121"
    assert format_int(1234) == "1.234"
    assert format_value(1234.5) == "1.234,5"
    assert parse_localized_number(format_value(1234.5)) == 1234.5
    assert formats.format_date(MOMENT) == "07/10/2026"
    assert formats.format_day_month(MOMENT) == "07/10"
    assert formats.format_clock(AFTERNOON) == "15:05"
    assert formats.FORMATS[name]["intl_number"] == "de-DE"


def test_polish_groups_with_a_dot_and_writes_the_date_with_dots(locale) -> None:
    locale("pl-PL")
    assert format_int(5570121) == "5.570.121"
    assert format_value(1234.5) == "1.234,5"
    assert parse_localized_number(format_value(1234.5)) == 1234.5
    assert formats.format_date(MOMENT) == "07.10.2026"
    assert formats.format_day_month(MOMENT) == "07.10"
    assert formats.format_clock(AFTERNOON) == "15:05"
    assert formats.FORMATS["pl-PL"]["intl_number"] == "de-DE"


def test_dutch_groups_with_a_dot_and_writes_the_date_with_hyphens(locale) -> None:
    """Roadmap 1.91: nl-NL ist das einzige Format mit Bindestrich im Datum."""
    locale("nl-NL")
    assert format_int(5570121) == "5.570.121"
    assert format_value(1234.5) == "1.234,5"
    assert parse_localized_number(format_value(1234.5)) == 1234.5
    assert formats.format_date(MOMENT) == "07-10-2026"
    assert formats.format_day_month(MOMENT) == "07-10"
    assert formats.format_clock(AFTERNOON) == "15:05"
    assert formats.format_datetime(MOMENT, seconds=False, comma=True) == "07-10-2026, 08:41"
    assert formats.day_month_label(7, "okt") == "7 okt"
    assert formats.FORMATS["nl-NL"]["intl_number"] == "de-DE"


def test_dutch_and_italian_are_offered_as_a_beta() -> None:
    """Roadmap 1.91 P4: beide Sprachen sind freigegeben (Beta), ihr Format wählbar und aus dem Browser erkannt."""
    from app import i18n, locales

    assert i18n.LANGUAGES["nl"] == "Nederlands (Beta)" and i18n.LANGUAGES["it"] == "Italiano (Beta)"
    for code, name in (("nl", "nl-NL"), ("it", "it-IT")):
        assert locales.LOCALES[code].released and name in formats.format_choices()
        assert formats.resolve_format("auto", f"{name},{code};q=0.9", "de") == name
        assert i18n.matched_language(f"{name},{code};q=0.9") == code


@pytest.mark.parametrize(
    ("name", "integer", "decimal", "size"),
    [("de-DE", "5.570.121", "1.234,5", "1,5 MB"), ("en-GB", "5,570,121", "1,234.5", "1.5 MB"), ("en-US", "5,570,121", "1,234.5", "1.5 MB")],
)
def test_numbers_use_the_separators_of_the_format(locale, name, integer, decimal, size) -> None:
    locale(name)
    assert format_int(5570121) == integer
    assert format_value(1234.5) == decimal
    assert format_size(int(1.5 * 1024 * 1024)) == size


@pytest.mark.parametrize("name", ["de-DE", "en-GB", "en-US"])
def test_a_formatted_number_parses_back_in_the_same_format(locale, name) -> None:
    locale(name)
    assert parse_localized_number(format_value(1234.5)) == 1234.5


@pytest.mark.parametrize(
    ("name", "date", "day_month", "clock", "evening"),
    [
        ("de-DE", "07.10.2026", "07.10.", "08:41:07", "15:05:09"),
        ("en-GB", "07/10/2026", "07/10", "08:41:07", "15:05:09"),
        ("en-US", "10/07/2026", "10/07", "8:41:07 AM", "3:05:09 PM"),
    ],
)
def test_dates_and_times_use_the_pattern_of_the_format(locale, name, date, day_month, clock, evening) -> None:
    locale(name)
    tz = ZoneInfo("Europe/Berlin")
    assert format_timestamp(MOMENT.timestamp(), tz) == date
    assert formats.format_day_month(MOMENT) == day_month
    assert format_time(MOMENT.timestamp(), tz) == clock
    assert format_time(AFTERNOON.timestamp(), tz) == evening
    assert formats.format_datetime(MOMENT) == f"{date} {clock}"


def test_the_short_datetime_has_a_comma_and_no_seconds(locale) -> None:
    locale("de-DE")
    assert formats.format_datetime(MOMENT, seconds=False, comma=True) == "07.10.2026, 08:41"
    locale("en-US")
    assert formats.format_datetime(MOMENT, seconds=False, comma=True) == "10/07/2026, 8:41 AM"


def test_midnight_and_noon_read_as_twelve_in_a_twelve_hour_format(locale) -> None:
    locale("en-US")
    assert formats.format_clock(datetime(2026, 1, 1, 0, 5)) == "12:05 AM"
    assert formats.format_clock(datetime(2026, 1, 1, 12, 5)) == "12:05 PM"


@pytest.mark.parametrize(("name", "label"), [("de-DE", "7. Okt"), ("en-GB", "7 Okt"), ("en-US", "Okt 7")])
def test_the_compact_day_label_orders_day_and_month_per_format(locale, name, label) -> None:
    locale(name)
    assert formats.day_month_label(7, "Okt") == label


# --- Seiten: Einstellung, Browser-Header und <html data-format> ----------------------------------


@pytest.fixture
def auto_again(client):
    yield
    client.post("/settings/regional-format", data={"regional_format": "auto"})


def test_automatic_format_follows_the_browser(client, auto_again) -> None:
    client.post("/settings/regional-format", data={"regional_format": "auto"})
    assert 'data-format="en-GB"' in client.get("/uebersicht", headers={"Accept-Language": "en-GB,en;q=0.9"}).text
    assert 'data-format="en-US"' in client.get("/uebersicht", headers={"Accept-Language": "en-US,en;q=0.9"}).text
    assert 'data-format="de-DE"' in client.get("/uebersicht", headers={"Accept-Language": "de-DE,de;q=0.9"}).text


def test_a_fixed_format_overrides_the_browser(client, auto_again) -> None:
    response = client.post("/settings/regional-format", data={"regional_format": "en-US"})
    assert response.status_code == 204 and response.headers["HX-Refresh"] == "true"
    assert 'data-format="en-US"' in client.get("/uebersicht", headers={"Accept-Language": "de-DE"}).text


def test_unknown_format_is_rejected(client) -> None:
    assert client.post("/settings/regional-format", data={"regional_format": "sv-SE"}).status_code == 400


def test_settings_page_offers_the_format_choice(client, auto_again) -> None:
    html = client.get("/settings").text
    assert "regional-format-input" in html and "English UK (1,234.5 · 07/10/2026)" in html


def test_scripts_read_the_format_instead_of_a_fixed_locale() -> None:
    from _paths import APP

    for path in (APP / "static" / "js").rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        if path.name in {"i18n.js", "import.js"}:
            continue
        assert "'de-DE'" not in text, f"{path.name} formatiert mit festem de-DE"


@pytest.mark.parametrize(
    ("seconds", "german", "english"),
    [
        (12, "12 Sek.", "12 sec"),
        (45 * 60, "45 Min.", "45 min"),
        (3600, "1 Std.", "1 hr"),
        (3600 + 5 * 60, "1 Std. 5 Min.", "1 hr 5 min"),
        (86400, "1 Tag", "1 day"),
        (2 * 86400 + 3 * 3600, "2 Tage 3 Std.", "2 days 3 hr"),
    ],
)
def test_durations_are_translated(seconds, german, english) -> None:
    from app import i18n
    from app.formatting import format_uptime

    for language, expected in (("de", german), ("en", english)):
        token = i18n.current_language.set(language)
        try:
            assert format_uptime(seconds) == expected
        finally:
            i18n.current_language.reset(token)


def test_the_error_text_of_the_setting_routes_follows_the_request_language(client) -> None:
    for route, field, german, english in (
        ("/settings/regional-format", "regional_format", "Ungültiges Format", "Invalid format"),
        ("/settings/currency", "currency", "Ungültige Währung", "Invalid currency"),
        ("/settings/language", "language", "Ungültige Sprache", "Invalid language"),
    ):
        assert client.post(route, data={field: "xx"}, headers={"Accept-Language": "de"}).json()["detail"] == german
        assert client.post(route, data={field: "xx"}, headers={"Accept-Language": "en"}).json()["detail"] == english


def test_the_page_tells_the_scripts_which_locale_writes_numbers(client, auto_again) -> None:
    """Datum über ``data-format``, Zahlen über ``data-number-format``: für fr/es/pt ist das de-DE (siehe FORMATS)."""
    html = client.get("/uebersicht", headers={"Accept-Language": "en-US"}).text
    assert 'data-format="en-US"' in html and 'data-number-format="en-US"' in html
    from _paths import APP

    script = (APP / "static" / "js" / "number-format.js").read_text(encoding="utf-8")
    assert "const LOCALE = (window.ZA_NUMBER_FORMAT || window.ZA_FORMAT);" in script
