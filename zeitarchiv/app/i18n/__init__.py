"""Oberflächensprache: Deutsch ist der Quelltext, weitere Sprachen sind Kataloge.

Der deutsche Text selbst ist der Schlüssel (``_("Übersicht")``), wie bei gettext.
Das hält die Templates lesbar und macht die Umstellung schrittweise möglich: was
im Katalog fehlt, erscheint unverändert auf Deutsch — die App bleibt in jeder
Zwischenstufe benutzbar, und ein Test findet die Lücken.

Katalog ``<sprache>.json`` hat zwei Abschnitte:

- ``"app"``: Texte der Templates und (später) des Python-Codes.
- ``"js"``: Texte der Skripte. Sie werden nur für Nicht-Deutsch inline in die Seite
  geschrieben (``window.ZA_CATALOG``, siehe ``static/js/i18n.js``).

Sprachwahl: Einstellung ``language`` (``auto`` oder eine freigegebene Sprache, Standard ``auto``).
``auto`` folgt dem ``Accept-Language`` des Browsers; ohne passende Sprache bleibt es Deutsch.

Welche Sprachen es gibt, ihre Pluralregel und Fallback-Kette stehen in ``app/locales.py``. Fehlt einem
Katalog ein Eintrag, wird die Kette abgefragt (``pt`` → ``en``), am Ende bleibt der deutsche Text.

Mehrzahl: ``_n("{count} Entität", "{count} Entitäten", n)`` (Templates), ``trn(...)`` (Python),
``t.n(...)`` (Skripte). Schlüssel ist die deutsche Einzahl; der Katalogeintrag ist ein Objekt
``{"source_other": <deutsche Mehrzahl>, "one": …, "other": …}`` (Polnisch zusätzlich ``few``/``many``). ``count`` wird mit ``n`` gefüllt,
wenn nicht ausdrücklich ein anderer Wert (etwa eine formatierte Zahl) übergeben wird.
"""

from __future__ import annotations

import contextvars
import time
import json
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from jinja2 import pass_context
from markupsafe import Markup

from .. import currency, formats, locales

SOURCE_LANGUAGE = locales.SOURCE_LANGUAGE
LANGUAGES = {code: locale.label for code, locale in locales.RELEASED.items()}
# Reihenfolge der Auswahl; "auto" ist keine Sprache, sondern die Regel.
LANGUAGE_CHOICES = {"auto": "Automatisch (Browser)", **LANGUAGES}
SETTING_KEY = "language"
DEFAULT_SETTING = "auto"

_CATALOG_DIR = Path(__file__).parent

# Sprache der gerade bearbeiteten Anfrage. Der Kontextprozessor setzt sie beim Rendern; Makros,
# die per `{% from … import … %}` OHNE Kontext geladen werden (z. B. _hints.html), sehen `lang`
# nicht im Seitenkontext und lesen sie deshalb hier. Ohne Anfrage (Hintergrundaufgaben, Scheduler)
# ist sie nicht gesetzt; active_language() fragt dann die Hintergrundsprache (siehe unten).
current_language: contextvars.ContextVar[str | None] = contextvars.ContextVar("zeitarchiv_language", default=None)

LAST_SEEN_KEY = "language_last_seen"
_background_provider: Callable[[], str] | None = None
_last_seen: str | None = None
# Hintergrundläufe rufen tr() zeilenweise auf; der Sprach-Lookup (SQLite unter dem Index-Lock)
# wird deshalb kurz zwischengespeichert statt pro Text neu gelesen.
_BACKGROUND_TTL = 5.0
_background_cache: tuple[float, str] | None = None


def active_language() -> str:
    """Sprache der laufenden Anfrage; ohne Anfrage die Hintergrundsprache, sonst Deutsch."""
    language = current_language.get()
    if language:
        return language
    if _background_provider is not None:
        now = time.monotonic()
        if _background_cache is not None and now - _background_cache[0] < _BACKGROUND_TTL:
            return _background_cache[1]
        try:
            value = _background_provider()
        except Exception:  # eine Anzeigesprache darf nie einen Hintergrundlauf abbrechen
            return SOURCE_LANGUAGE
        _set_background_cache((now, value))
        return value
    return SOURCE_LANGUAGE


def _set_background_cache(entry: tuple[float, str] | None) -> None:
    global _background_cache
    _background_cache = entry


def set_background_language(get_index: Callable[[], Any]) -> None:
    """Legt fest, in welcher Sprache Hintergrundaufgaben Texte schreiben (Fehlermeldungen von
    Backup-/Retention-Läufen u. Ä.): bei fester Spracheinstellung diese; bei „Automatisch“ die
    Sprache, die ein Browser zuletzt angefragt hat (es gibt dort keinen ``Accept-Language``),
    ohne bisherige Anfrage Deutsch."""

    def provider() -> str:
        index = get_index()
        setting = _selected_setting(index.get_setting(SETTING_KEY, DEFAULT_SETTING))
        if setting in LANGUAGES:
            return setting
        remembered = _last_seen or index.get_setting(LAST_SEEN_KEY, "")
        return remembered if remembered in LANGUAGES else SOURCE_LANGUAGE

    global _background_provider
    _background_provider = provider
    _set_background_cache(None)


def _remember_language(index, setting: str, accept_language: str) -> None:
    """Merkt sich bei „Automatisch“ die vom Browser gewünschte Sprache für Hintergrundaufgaben.

    Nur eine tatsächlich passende Browsersprache zählt — ein Skript ohne Header würde sonst die
    Sprache überschreiben, die jemand im Browser gewählt hat. Geschrieben wird nur bei Änderung."""
    global _last_seen
    if setting != "auto":
        return
    language = matched_language(accept_language)
    if language and language != _last_seen:
        _last_seen = language
        _set_background_cache(None)
        if index.get_setting(LAST_SEEN_KEY, "") != language:
            index.set_setting(LAST_SEEN_KEY, language)


def remembered_for_scripts(index, accept_language: str) -> str | None:
    """Für Antworten mit Text an Aufrufer ohne Sprachwunsch (Skripte, Home Assistant): bei „Automatisch“ die Sprache,
    die ein Browser zuletzt angefragt hat. ``None``, wenn die Anfrage selbst entscheidet."""
    if _selected_setting(index.get_setting(SETTING_KEY, DEFAULT_SETTING)) != "auto" or matched_language(accept_language):
        return None
    remembered = _last_seen or index.get_setting(LAST_SEEN_KEY, "")
    return remembered if remembered in LANGUAGES else None


# Katalogwert: Text, oder bei Mehrzahl {"source_other": …, "one": …, "other": …}.
Entry = str | dict[str, str]


@lru_cache(maxsize=None)
def load_catalog(lang: str) -> dict[str, dict[str, Entry]]:
    """Katalog einer Sprache, ohne Fallback; leer für die Quellsprache und ohne Katalogdatei."""
    path = _CATALOG_DIR / f"{lang}.json"
    if lang == SOURCE_LANGUAGE or lang not in locales.LOCALES or not path.exists():
        return {"app": {}, "js": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"app": data.get("app", {}), "js": data.get("js", {})}


def _lookup(text: str, lang: str, section: str = "app") -> tuple[str, Entry] | None:
    """(Katalogsprache, Eintrag) des ersten Katalogs der Fallback-Kette, der ``text`` kennt."""
    for code in locales.lookup_chain(lang):
        entry = load_catalog(code)[section].get(text)
        if entry is not None:
            return code, entry
    return None


def _entry_text(text: str, lang: str) -> str:
    found = _lookup(text, lang)
    if found is None:
        return text
    entry = found[1]
    # Ein Mehrzahl-Eintrag, der ohne Zahl abgefragt wird: die Einzahl ist der deutsche Schlüssel.
    return entry["one"] if isinstance(entry, dict) else entry


def translate(text: str, lang: str, **values: Any) -> str:
    """Übersetzt ``text``; ohne Eintrag bleibt er deutsch. ``values`` füllen ``{name}``."""
    result = _entry_text(text, lang)
    return result.format(**_translated_values(values, lang)) if values else result


def _plural_text(one: str, other: str, n: float, lang: str) -> str:
    """Passende Form für ``n``: aus dem ersten Katalog der Kette, nach dessen Pluralregel; sonst deutsch.

    Keine Zahl (etwa eine undefinierte Template-Variable) ergibt die Mehrzahl — wie der ``else``-Zweig
    der früheren ``== 1``-Weichen."""
    try:
        number: float | None = float(n)
    except Exception:  # noqa: BLE001 — jinja2.Undefined wirft beim Umwandeln eine eigene Ausnahme
        number = None

    def category(code: str) -> str:
        return "other" if number is None else locales.plural_category(code, number)

    found = _lookup(one, lang)
    if found is not None:
        code, entry = found
        if isinstance(entry, dict):
            return locales.form_or_other(entry, category(code))
    return one if category(SOURCE_LANGUAGE) == "one" else other


def translate_plural(one: str, other: str, n: float, lang: str, /, **values: Any) -> str:
    """Mehrzahl: ``one``/``other`` sind die deutschen Formen, ``n`` wählt aus. ``count`` ist ``n``,
    wenn nicht ausdrücklich übergeben (z. B. als formatierte Zahl)."""
    values.setdefault("count", n)
    return _plural_text(one, other, n, lang).format(**_translated_values(values, lang))


def _translated_values(values: dict[str, Any], lang: str) -> dict[str, Any]:
    """Eingesetzte ``Lazy``-Texte (Beschriftungen aus ``N_``) in der Zielsprache einsetzen."""
    return {key: (translate(str(v), lang) if isinstance(v, Lazy) else v) for key, v in values.items()}


def matched_language(header: str) -> str | None:
    """Erste unterstützte Sprache des ``Accept-Language``-Headers, ohne Treffer ``None``."""
    for part in header.split(","):
        tag = part.split(";")[0].strip()
        # Die Region zuerst (``pt-PT``), dann die Sprache allein: so kann eine regionale Variante
        # später einen eigenen Eintrag bekommen, ohne dass sich hier etwas ändert.
        for code in (tag.lower(), locales.base_code(tag)):
            if code in LANGUAGES:
                return code
    return None


def from_accept_language(header: str) -> str:
    """Erste unterstützte Sprache des ``Accept-Language``-Headers, sonst Deutsch."""
    return matched_language(header) or SOURCE_LANGUAGE


def resolve_language(setting: str | None, accept_language: str = "") -> str:
    if setting == "auto":
        return from_accept_language(accept_language)
    return setting if setting in LANGUAGES else SOURCE_LANGUAGE


def _selected_setting(raw: str | None) -> str:
    return raw if raw in LANGUAGE_CHOICES else DEFAULT_SETTING


def translate_html(text: str, lang: str, **values: Any) -> Markup:
    """Wie ``translate``, für Templates: der Schlüssel ist HTML-Quelltext (``&hellip;``,
    ``<strong>`` …) und das Ergebnis ein ``Markup`` — Kataloge sind vertrauenswürdig.
    Eingesetzte Werte werden dagegen maskiert, außer sie sind selbst ``Markup``."""
    result = Markup(_entry_text(text, lang))
    return result.format(**_translated_values(values, lang)) if values else result


def translate_plural_html(one: str, other: str, n: float, lang: str, /, **values: Any) -> Markup:
    """``translate_plural`` für Templates (HTML-Schlüssel, eingesetzte Werte maskiert)."""
    values.setdefault("count", n)
    return Markup(_plural_text(one, other, n, lang)).format(**_translated_values(values, lang))


@pass_context
def _gettext(context, text: str, **values: Any) -> Markup:
    """Jinja-Funktion ``_()``: Sprache aus dem Seitenkontext (siehe ``make_context_processor``)."""
    return translate_html(text, context.get("lang") or active_language(), **values)


@pass_context
def _ngettext(context, one: str, other: str, n: float, /, **values: Any) -> Markup:
    """Jinja-Funktion ``_n()``: Mehrzahl, sonst wie ``_()``."""
    return translate_plural_html(one, other, n, context.get("lang") or active_language(), **values)


def _language_for(request: Request, index) -> tuple[str, str]:
    """(Auswahl, Sprache) dieser Anfrage aus Einstellung und Browser-Header."""
    setting = _selected_setting(index.get_setting(SETTING_KEY, DEFAULT_SETTING))
    return setting, resolve_language(setting, request.headers.get("accept-language", ""))


def tr(text: str, **values: Any) -> str:
    """Übersetzt Python-Text für die Sprache der laufenden Anfrage (Klartext, kein HTML)."""
    return translate(text, active_language(), **values)


def trn(one: str, other: str, n: float, /, **values: Any) -> str:
    """Mehrzahl für Python-Text in der Sprache der laufenden Anfrage (siehe ``translate_plural``)."""
    return translate_plural(one, other, n, active_language(), **values)


# Ziel im Rückwärts-Index: (deutscher Schlüssel, Mehrzahl-Form oder None, deutsche Mehrzahl oder None).
_Target = tuple[str, str | None, str | None]


def _stored_forms(key: str, entry: Entry, translated: bool) -> list[tuple[str, _Target]]:
    """Texte eines Eintrags mit ihrem Ziel im Rückwärts-Index: die deutschen (Schlüssel, Mehrzahl) oder
    die übersetzten."""
    if isinstance(entry, dict):
        other = entry["source_other"]
        if translated:
            return [(text, (key, form, other)) for form, text in entry.items() if form != "source_other"]
        return [(key, (key, "one", other)), (other, (key, "other", other))]
    return [(entry if translated else key, (key, None, None))]


class _StoredValue(str):
    """Ein aus einem gespeicherten Text herausgelöster Wert: schon fertig formatiert, Zahlenformat und
    ``!r`` im Platzhalter (``{value:.12g}``) gelten für ihn nicht mehr."""

    __slots__ = ()

    def __format__(self, _spec: str) -> str:
        return str(self)

    def __repr__(self) -> str:
        return str(self)


def _retranslate_entry(target: _Target, lang: str, values: dict[str, str]) -> str:
    key, form, source_other = target
    values = {name: _StoredValue(value) for name, value in values.items()}
    if form is None:
        return translate(key, lang, **values)
    # Die Zahl steckt nur noch als Text in ``values``; die Form des gespeicherten Textes wird übernommen.
    found = _lookup(key, lang)
    if found is not None and isinstance(found[1], dict):
        text = locales.form_or_other(found[1], form)
    else:
        text = key if form == "one" else source_other
    return text.format(**values) if values else text


_Index = tuple[dict[str, _Target], list[tuple[re.Pattern[str], _Target]]]


@lru_cache(maxsize=None)
def _stored_text_index(code: str) -> _Index:
    """Rückwärts-Index für ``retranslate`` je Sprache: fertige Texte → (deutscher Schlüssel,
    Mehrzahl-Form), bei Platzhaltern als Muster, das die Werte wieder herausholt. ``de`` enthält die
    deutschen Schlüssel (aus allen Katalogen), jede andere Sprache ihre Übersetzungen."""
    catalogs = [load_catalog(other)["app"] for other in locales.LOCALES] if code == SOURCE_LANGUAGE else [
        load_catalog(code)["app"]
    ]
    translated = code != SOURCE_LANGUAGE
    exact: dict[str, _Target] = {}
    patterns: list[tuple[int, re.Pattern[str], _Target]] = []
    for catalog in catalogs:
        for key, value in catalog.items():
            for text, target in dict.fromkeys(_stored_forms(key, value, translated)):
                if "{" not in text:
                    exact.setdefault(text, target)
                    continue
                parts = re.split(r"\{(\w+)(?:!r)?(?::[^{}]*)?\}", text)
                seen: set[str] = set()
                regex = ""
                for position, part in enumerate(parts):
                    if position % 2 == 0:
                        regex += re.escape(part)
                    elif part in seen:
                        regex += f"(?P={part})"
                    else:
                        seen.add(part)
                        regex += f"(?P<{part}>.+?)"
                literal = sum(len(part) for part in parts[::2])
                if literal >= 3:  # reine Platzhalter-Muster ("{a}: {b}") würden jeden Text verschlucken
                    patterns.append((literal, re.compile(regex, re.S), target))
    # Genaueste zuerst: ein Text mit viel festem Wortlaut gehört zum spezifischeren Eintrag.
    patterns.sort(key=lambda item: -item[0])
    return exact, [(pattern, key) for _, pattern, key in patterns]


def _index_order(lang: str) -> tuple[str, ...]:
    """Reihenfolge, in der die Sprachen nach einem gespeicherten Text gefragt werden: zuerst die
    Anzeigesprache, dann Deutsch, dann der Rest.

    Dieselbe Zeichenfolge kann in zwei Sprachen Verschiedenes heißen („Nombre“ ist spanisch Name,
    französisch Anzahl; „Di“ ist deutsch Dienstag, französisch dimanche). Ein gespeicherter Text stammt
    meist aus der Sprache, die auch jetzt angezeigt wird; so bleibt er in ihr unverändert."""
    own = locales.base_code(lang) if lang else ""
    rest = [code for code in locales.LOCALES if code not in (SOURCE_LANGUAGE, own)]
    return tuple(dict.fromkeys([*([own] if own in locales.LOCALES else []), SOURCE_LANGUAGE, *rest]))


@lru_cache(maxsize=2048)
def _retranslate(text: str, lang: str) -> str:
    indexes = [_stored_text_index(code) for code in _index_order(lang)]
    for exact, _patterns in indexes:
        target = exact.get(text)
        if target is not None:
            return _retranslate_entry(target, lang, {})
    for _exact, patterns in indexes:
        for pattern, target in patterns:
            match = pattern.fullmatch(text)
            if match:
                return _retranslate_entry(target, lang, match.groupdict())
    return text


def retranslate(text: str | None) -> str | None:
    """Gespeicherten Freitext in der Sprache der Anfrage anzeigen.

    Fehlermeldungen von Läufen, Import-Reports und Stummschaltungen liegen als fertiger Text vor, in der
    Sprache, die beim Schreiben galt. Hier wird ein Text, der einem Katalogeintrag entspricht (deutsch
    oder übersetzt, ggf. mit Platzhalterwerten), über den deutschen Schlüssel in die Anzeigesprache
    gebracht — ohne das gespeicherte Format zu ändern und auch für ältere Einträge. Alles andere
    (rohe Ausnahmetexte, eigene Namen) bleibt unverändert."""
    if not text:
        return text
    return _retranslate(text, active_language())


class Lazy(str):
    """Ein deutscher Text, der erst beim Anzeigen übersetzt wird.

    Ist ein ``str`` mit dem deutschen Wortlaut (Vergleiche, ``in``, Dict-Zugriffe und JSON-Ausgabe
    sehen den deutschen Text), erscheint im Template aber in der Sprache der Anfrage: Jinja ruft
    bei ``{{ wert }}`` ``__html__`` auf."""

    __slots__ = ()

    def __html__(self) -> Markup:
        return translate_html(str(self), active_language())


def N_(text: str) -> Lazy:
    """Markiert einen Text als übersetzbar, ohne ihn sofort zu übersetzen (gettext-„noop“).

    Für Konstanten, die beim Import angelegt werden (Beschriftungslisten): die Sprache der Anfrage
    gibt es dann noch nicht. Im Template genügt ``{{ label }}`` — ``Lazy`` übersetzt beim Anzeigen;
    in Python-Code ``tr(label)``."""
    return Lazy(text)


def dependencies(get_index: Callable[[], Any]) -> list:
    """App-weite Abhängigkeit: setzt die Sprache für jede Anfrage, BEVOR die Route läuft.

    Eine ``async``-Abhängigkeit, damit der ContextVar-Wert in den Kontext übergeht, den FastAPI
    für synchrone Routen an den Threadpool weitergibt."""
    async def set_language(request: Request) -> None:
        index = get_index()
        accept_language = request.headers.get("accept-language", "")

        def resolve() -> tuple[str, str, str]:
            # Drei bis vier Einstellungsabfragen (Index-Sperre, bis 8 s bei VACUUM) und gegebenenfalls ein Netzzugriff
            # für die Währung: im Threadpool, nicht auf dem Event-Loop, der sonst für ALLE Anfragen stünde, auch für
            # /api/write und den Healthcheck (Code-Review B-M9).
            setting, language = _language_for(request, index)
            _remember_language(index, setting, accept_language)
            return language, formats._format_for(request, index, language)[1], currency._currency_for(index)[1]  # noqa: SLF001

        language, locale, code = await run_in_threadpool(resolve)
        # Die ContextVars hier setzen, nicht im Thread: Nur so gelten sie für die Route.
        current_language.set(language)
        formats.current_format.set(locale)
        currency.current_currency.set(code)

    return [Depends(set_language)]


def make_context_processor(get_index: Callable[[], Any]) -> Callable[[Request], dict]:
    """Kontextprozessor: ``lang``, die Auswahl für die Einstellungen und der JS-Katalog.

    ``get_index`` statt des Index selbst: die Templates werden in main.py angelegt, bevor der
    Index existiert."""

    def context(request: Request) -> dict:
        index = get_index()
        setting, lang = _language_for(request, index)
        current_language.set(lang)
        return {
            **formats.context_values(request, index, lang, translate),
            **currency.context_values(index, lang, translate),
            "lang": lang,
            "language_setting": setting,
            "language_options": [(key, translate(label, lang)) for key, label in LANGUAGE_CHOICES.items()],
            "js_catalog": js_catalog(lang),
            "js_plural_rule": locales.LOCALES[lang].plural if lang in locales.LOCALES else "one_if_exactly_one",
        }

    return context


def js_catalog(lang: str) -> dict[str, Entry]:
    """Skript-Katalog der Seite: die Fallback-Kette zu einem Katalog zusammengelegt (eigene Sprache gewinnt)."""
    merged: dict[str, Entry] = {}
    for code in reversed(locales.lookup_chain(lang)):
        merged.update(load_catalog(code)["js"])
    return merged


def make_router(get_index: Callable[[], Any]) -> APIRouter:
    router = APIRouter()
    router.include_router(formats.make_router(get_index))
    router.include_router(currency.make_router(get_index))

    @router.post("/settings/language")
    def set_language(language: str = Form(...)) -> Response:
        """Speichert die Sprache und lädt die Seite neu (alle Texte ändern sich)."""
        if language not in LANGUAGE_CHOICES:
            raise HTTPException(status_code=400, detail=tr("Ungültige Sprache"))
        get_index().set_setting(SETTING_KEY, language)
        return Response(status_code=204, headers={"HX-Refresh": "true"})

    return router


def install(templates) -> None:
    """Macht ``_()`` in allen Templates verfügbar."""
    templates.env.globals["_"] = _gettext
    templates.env.globals["_n"] = _ngettext
