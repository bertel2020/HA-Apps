"""Zentrale Sprachliste (Roadmap 1.53): eine Stelle für alles, was je Sprache verschieden ist.

Daraus leiten sich ab: die wählbaren Sprachen (``i18n.LANGUAGES``), das Standardformat für einen
Sprachcode ohne Region und die wählbaren Formate (``formats``), die Pluralregel
(``i18n.translate_plural``, ``static/js/i18n.js``) und die Fallback-Kette, wenn einem Katalog ein
Eintrag fehlt.

Eine Sprache ist erst wählbar, wenn ``released`` gesetzt ist; ihr Zahlen- und Datumsformat ebenso. Vorher
ist sie hier nur angelegt, damit Pluralregel, Fallback-Kette, Format und Tests sie schon kennen; in der
Oberfläche taucht sie nicht auf.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

SOURCE_LANGUAGE = "de"


def _one_if_exactly_one(n: float) -> str:
    """Deutsch, Englisch, Spanisch, europäisches Portugiesisch, Niederländisch, Italienisch: nur genau 1 ist Einzahl."""
    return "one" if n == 1 else "other"


def _one_below_two(n: float) -> str:
    """Französisch: 0 und 1 (auch 1,5) sind Einzahl — „0 entité“, „1,5 heure“."""
    return "one" if 0 <= n < 2 else "other"


def _polish(n: float) -> str:
    """Polnisch (Roadmap 1.90): 1 plik · 2–4, 22–24 … pliki · 0, 5–21, 25 … plików · Brüche 1,5 pliku.

    ``few`` für Endziffer 2 bis 4 außer 12 bis 14, ``many`` für alle anderen ganzen Zahlen außer 1,
    ``other`` nur für Zahlen mit Nachkommastellen (wie die CLDR-Regel)."""
    if n != int(n):
        return "other"
    whole = int(n)
    if whole == 1:
        return "one"
    if 2 <= whole % 10 <= 4 and not 12 <= whole % 100 <= 14:
        return "few"
    return "many"


PLURAL_RULES: dict[str, Callable[[float], str]] = {
    "one_if_exactly_one": _one_if_exactly_one,
    "one_below_two": _one_below_two,
    "polish": _polish,
}

# Formen, die ein Mehrzahl-Eintrag einer Sprache mit dieser Regel braucht. ``one`` und ``other`` haben alle;
# Sprachen mit zwei Formen nehmen für ``few``/``many`` einer anderen Sprache ``other`` (siehe ``form_or_other``).
PLURAL_FORMS: dict[str, tuple[str, ...]] = {
    "one_if_exactly_one": ("one", "other"),
    "one_below_two": ("one", "other"),
    "polish": ("one", "few", "many", "other"),
}


@dataclass(frozen=True)
class Locale:
    code: str
    name: str
    """Eigenname, so wie er in der Auswahl steht (nicht übersetzt)."""
    format: str
    """Zahlen- und Datumsformat für den Sprachcode ohne Region."""
    plural: str
    """Schlüssel in ``PLURAL_RULES``; dieselbe Regel kennt ``static/js/i18n.js``."""
    fallback: tuple[str, ...]
    """Kataloge, die nach dem eigenen gefragt werden; Deutsch (der Schlüssel selbst) kommt immer zuletzt."""
    released: bool
    beta: bool = False
    """Maschinell übersetzt, ohne muttersprachliche Prüfung: die Auswahl zeigt „(Beta)“ hinter dem Namen."""

    @property
    def label(self) -> str:
        return f"{self.name} (Beta)" if self.beta else self.name


LOCALES: dict[str, Locale] = {
    locale.code: locale
    for locale in (
        Locale("de", "Deutsch", "de-DE", "one_if_exactly_one", (), True),
        Locale("en", "English", "en-GB", "one_if_exactly_one", (), True),
        Locale("fr", "Français", "fr-FR", "one_below_two", ("en",), True, beta=True),
        Locale("es", "Español", "es-ES", "one_if_exactly_one", ("en",), True, beta=True),
        Locale("pt", "Português", "pt-PT", "one_if_exactly_one", ("en",), True, beta=True),
        Locale("pl", "Polski", "pl-PL", "polish", ("en",), True, beta=True),  # Roadmap 1.90
        # Roadmap 1.91: angelegt, noch nicht freigegeben (Kataloge folgen).
        Locale("nl", "Nederlands", "nl-NL", "one_if_exactly_one", ("en",), False, beta=True),
        Locale("it", "Italiano", "it-IT", "one_if_exactly_one", ("en",), False, beta=True),
    )
}

RELEASED: dict[str, Locale] = {code: locale for code, locale in LOCALES.items() if locale.released}


def base_code(tag: str) -> str:
    """``pt-PT`` → ``pt``; Groß-/Kleinschreibung egal."""
    return tag.strip().lower().replace("_", "-").split("-")[0]


def lookup_chain(lang: str) -> tuple[str, ...]:
    """Kataloge in Abfragereihenfolge, ohne Deutsch: ``pt-PT`` → (``pt``, ``en``).

    Unbekannte Sprachen haben keine Kette — der Text bleibt deutsch."""
    locale = LOCALES.get(base_code(lang)) if lang else None
    if locale is None or locale.code == SOURCE_LANGUAGE:
        return ()
    return (locale.code, *locale.fallback)


def _locale_or_source(lang: str) -> Locale:
    locale = LOCALES.get(base_code(lang)) if lang else None
    return locale or LOCALES[SOURCE_LANGUAGE]


def plural_category(lang: str, n: float) -> str:
    """Form für die Zahl ``n`` in ``lang`` (``one``/``other``, im Polnischen auch ``few``/``many``);
    unbekannte Sprachen wie Deutsch."""
    return PLURAL_RULES[_locale_or_source(lang).plural](abs(n))


def plural_forms(lang: str) -> tuple[str, ...]:
    """Formen, die ein Mehrzahl-Eintrag im Katalog von ``lang`` braucht."""
    return PLURAL_FORMS[_locale_or_source(lang).plural]


def form_or_other(entry: dict, form: str) -> str:
    """Text der Form ``form`` aus einem Mehrzahl-Eintrag; fehlt sie (``few``/``many`` in einem Katalog mit
    zwei Formen), gilt ``other``. Das ist für zwei Formen richtig: Polnisch zählt nur genau 1 zu ``one``."""
    return entry.get(form) or entry["other"]
