"""Mehrsprachigkeit (Roadmap 1.21): Deutsch ist der Quelltext, Englisch ein Katalog."""

from __future__ import annotations

import ast
import json
import re

import pytest

from _paths import APP
from app import i18n

CATALOG = json.loads((APP / "i18n" / "en.json").read_text(encoding="utf-8"))
TEMPLATE_CALL = re.compile(r"""\b_\(\s*(?P<q>['"])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)""", re.S)
SCRIPT_CALL = re.compile(r"""(?<![\w.$])t\(\s*(?P<q>['"])(?P<text>.+?)(?P=q)\s*[,)]""")
# Mehrzahl: _n("Einzahl", "Mehrzahl", n …) in Templates, trn(…) in Python, t.n(…) in Skripten.
_PLURAL_ARGS = r"""\(\s*(?P<q>['"])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)\s*,\s*(?P<q2>['"])(?P<other>(?:\\.|(?!(?P=q2)).)*)(?P=q2)"""
TEMPLATE_PLURAL_CALL = re.compile(r"\b_n" + _PLURAL_ARGS, re.S)
SCRIPT_PLURAL_CALL = re.compile(r"(?<![\w$])t\.n" + _PLURAL_ARGS, re.S)


def _literals(folder: str, suffixes: tuple[str, ...], pattern: re.Pattern[str]) -> set[str]:
    found: set[str] = set()
    for path in (APP / folder).rglob("*"):
        if path.suffix in suffixes and "vendor" not in path.parts:
            found.update(re.sub(r"\\(.)", r"\1", m.group("text")) for m in pattern.finditer(path.read_text(encoding="utf-8")))
    return found


def _plural_pairs(folder: str, suffixes: tuple[str, ...], pattern: re.Pattern[str]) -> dict[str, set[str]]:
    """Deutsche Einzahl → deutsche Mehrzahl(en) aus _n(...)/t.n(...)."""
    found: dict[str, set[str]] = {}
    for path in (APP / folder).rglob("*"):
        if path.suffix in suffixes and "vendor" not in path.parts:
            for m in pattern.finditer(path.read_text(encoding="utf-8")):
                unescape = lambda text: re.sub(r"\\(.)", r"\1", text)  # noqa: E731
                found.setdefault(unescape(m.group("text")), set()).add(unescape(m.group("other")))
    return found


def _python_calls():
    for path in APP.rglob("*.py"):
        if "i18n" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                yield node


def _python_literals() -> set[str]:
    """Erste Textargumente von tr(...)/N_(...)/trn(...) in app/**/*.py (Python-seitige Texte)."""
    return {
        node.args[0].value for node in _python_calls()
        if node.func.id in {"tr", "N_", "trn"}
        and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
    }


def _python_plural_pairs() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for node in _python_calls():
        if node.func.id == "trn" and len(node.args) >= 2 and all(
            isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in node.args[:2]
        ):
            found.setdefault(node.args[0].value, set()).add(node.args[1].value)
    return found


def _app_plural_pairs() -> dict[str, set[str]]:
    pairs = _plural_pairs("templates", (".html",), TEMPLATE_PLURAL_CALL)
    for one, others in _python_plural_pairs().items():
        pairs.setdefault(one, set()).update(others)
    return pairs


def _script_plural_pairs() -> dict[str, set[str]]:
    pairs = _plural_pairs("static/js", (".js",), SCRIPT_PLURAL_CALL)
    for one, others in _plural_pairs("templates", (".html",), SCRIPT_PLURAL_CALL).items():
        pairs.setdefault(one, set()).update(others)
    return pairs


def _placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", text))


def test_untranslated_text_stays_german_and_values_are_filled() -> None:
    assert i18n.translate("Gibt es nicht im Katalog", "en") == "Gibt es nicht im Katalog"
    assert i18n.translate("Übersicht", "de") == "Übersicht"
    assert i18n.translate("Übersicht", "en") == "Overview"
    assert i18n.translate("{done} von {total}", "en", done="1", total="2") == "1 of 2"
    assert i18n.translate("Übersicht", "fr") == "Vue d'ensemble"
    assert i18n.translate("Übersicht", "xx") == "Übersicht"


def test_a_missing_entry_falls_back_along_the_chain(monkeypatch) -> None:
    """Fehlt einer Sprache ein Eintrag, fragt sie ihre Fallback-Kette (fr → en), nach deren Pluralregel."""
    real = i18n.load_catalog
    monkeypatch.setattr(i18n, "load_catalog", lambda lang: {"app": {}, "js": {}} if lang == "fr" else real(lang))
    assert i18n.translate("Übersicht", "fr") == "Overview"
    assert i18n.translate_plural("{count} Entität", "{count} Entitäten", 0, "fr") == "0 entities"


@pytest.mark.parametrize("lang,n,expected", [
    ("de", 1, "1 Entität"), ("de", 0, "0 Entitäten"), ("de", 2, "2 Entitäten"),
    ("en", 1, "1 entity"), ("en", 0, "0 entities"), ("en", 2, "2 entities"),
    # Französisch zählt 0 und 1,5 zur Einzahl.
    ("fr", 0, "0 entité"), ("fr", 1.5, "1.5 entité"), ("fr", 2, "2 entités"), ("xx", 1, "1 Entität"),
])
def test_plural_picks_the_form_by_the_rule_of_the_language(lang: str, n: int, expected: str) -> None:
    assert i18n.translate_plural("{count} Entität", "{count} Entitäten", n, lang) == expected


def test_plural_uses_an_explicit_count_value_instead_of_n() -> None:
    assert i18n.translate_plural("{count} Entität", "{count} Entitäten", 1234, "en", count="1,234") == "1,234 entities"
    html = i18n.translate_plural_html("Charge vom {label} · {count} Wert", "Charge vom {label} · {count} Werte", 2, "de", label="<b>")
    assert str(html) == "Charge vom &lt;b&gt; · 2 Werte"


def test_plain_lookup_of_a_plural_entry_gives_the_singular() -> None:
    assert i18n.translate("{count} Entität", "en", count=1) == "1 entity"


def test_plural_rules_of_all_languages() -> None:
    from app import locales

    assert [locales.plural_category("fr", n) for n in (0, 1, 1.5, 2)] == ["one", "one", "one", "other"]
    for lang in ("de", "en", "es", "pt", "pt-PT", "nl", "it"):
        assert [locales.plural_category(lang, n) for n in (0, 1, 1.5, 2)] == ["other", "one", "other", "other"], lang


# Polnisch (Roadmap 1.90): 1 plik · 2–4 pliki (ohne 12–14) · 0, 5–21, 25 plików · Brüche 1,5 pliku.
POLISH_FORMS = {0: "many", 1: "one", 2: "few", 4: "few", 5: "many", 11: "many", 12: "many", 14: "many",
                21: "many", 22: "few", 24: "few", 25: "many", 102: "few", 112: "many", 1.5: "other", 0.5: "other"}


def test_the_polish_plural_rule() -> None:
    from app import locales

    rule = locales.PLURAL_RULES["polish"]
    assert {n: rule(n) for n in POLISH_FORMS} == POLISH_FORMS
    assert locales.PLURAL_FORMS["polish"] == ("one", "few", "many", "other")


def test_a_two_form_entry_answers_few_and_many_with_other() -> None:
    """Fehlt im polnischen Katalog ein Eintrag, kommt der englische (Fallback) — ohne few/many."""
    from app import locales

    entry = {"source_other": "{count} Entitäten", "one": "{count} entity", "other": "{count} entities"}
    assert [locales.form_or_other(entry, form) for form in ("one", "few", "many")] == [
        "{count} entity", "{count} entities", "{count} entities"]


def test_the_polish_rule_in_javascript_matches_python() -> None:
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node fehlt")
    script = (APP / "static" / "js" / "i18n.js").read_text(encoding="utf-8")
    rules = re.search(r"window\.ZA_PLURAL_RULES = (\{.*?\n\});", script, re.S).group(1)
    numbers = json.dumps(list(POLISH_FORMS))
    run = subprocess.run(["node", "-e", f"const r = {rules}; console.log(JSON.stringify({numbers}.map(r.polish)));"],
                         check=True, capture_output=True, text=True)
    assert json.loads(run.stdout) == list(POLISH_FORMS.values())


def test_fallback_chain_keeps_the_region_and_ends_in_english() -> None:
    from app import locales

    assert locales.lookup_chain("pt-PT") == ("pt", "en")
    assert locales.lookup_chain("fr") == ("fr", "en")
    assert locales.lookup_chain("en") == ("en",)
    assert locales.lookup_chain("de") == ()
    assert locales.lookup_chain("xx") == ()


def test_only_released_languages_are_selectable() -> None:
    from app import locales

    assert set(i18n.LANGUAGES) == {code for code, locale in locales.LOCALES.items() if locale.released}
    # Maschinell übersetzte Sprachen tragen „(Beta)“ in der Auswahl; Deutsch und Englisch nicht.
    assert i18n.LANGUAGES["fr"] == "Français (Beta)" and i18n.LANGUAGES["en"] == "English"


def test_javascript_knows_the_same_plural_rules() -> None:
    from app import locales

    script = (APP / "static" / "js" / "i18n.js").read_text(encoding="utf-8")
    assert set(re.findall(r"^\s+(\w+): n =>", script, re.M)) == set(locales.PLURAL_RULES)


def test_retranslate_finds_stored_plural_texts_in_both_directions() -> None:
    i18n._retranslate.cache_clear()  # noqa: SLF001
    assert i18n._retranslate("3 Entitäten", "en") == "3 entities"  # noqa: SLF001
    assert i18n._retranslate("3 entities", "de") == "3 Entitäten"  # noqa: SLF001
    assert i18n._retranslate("1 Entität", "en") == "1 entity"  # noqa: SLF001


@pytest.mark.parametrize("header,expected", [
    ("", "de"), ("en-US,en;q=0.9", "en"), ("sv-SE,sv;q=0.9,en;q=0.8", "en"), ("nl-BE,nl;q=0.9", "nl"), ("it-IT", "it"),
    ("de-DE,de;q=0.9", "de"), ("sv", "de"), ("EN", "en"), ("fr-CA,fr;q=0.9", "fr"), ("pt-BR", "pt"),
])
def test_accept_language_picks_the_first_supported_language(header: str, expected: str) -> None:
    assert i18n.from_accept_language(header) == expected


def test_language_setting_resolution() -> None:
    assert i18n.resolve_language("en") == "en"
    assert i18n.resolve_language("de", "en-US") == "de"
    assert i18n.resolve_language("auto", "en-GB") == "en"
    assert i18n.resolve_language("xx", "en-GB") == "de"
    assert i18n.resolve_language(None) == "de"


def test_every_text_marked_for_translation_has_an_english_entry() -> None:
    fehlend_app = (
        _literals("templates", (".html",), TEMPLATE_CALL) | _python_literals() | set(_app_plural_pairs())
    ) - set(CATALOG["app"])
    fehlend_js = (
        _literals("static/js", (".js",), SCRIPT_CALL) | _literals("templates", (".html",), SCRIPT_CALL)
        | set(_script_plural_pairs())
    ) - set(CATALOG["js"])
    assert not fehlend_app, f"fehlt in en.json/app: {sorted(fehlend_app)}"
    assert not fehlend_js, f"fehlt in en.json/js: {sorted(fehlend_js)}"


@pytest.mark.parametrize("section,pairs", [("app", _app_plural_pairs), ("js", _script_plural_pairs)])
def test_plural_entries_match_the_german_forms_in_the_code(section: str, pairs) -> None:
    """Ein Mehrzahl-Eintrag ist ein Objekt mit beiden englischen Formen; ``source_other`` hält die deutsche
    Mehrzahl fest, damit eine Änderung daran auffällt (der Schlüssel allein ist nur die Einzahl)."""
    for one, others in pairs().items():
        assert len(others) == 1, f"{one!r}: verschiedene Mehrzahlen {sorted(others)}"
        entry = CATALOG[section][one]
        assert isinstance(entry, dict) and set(entry) == {"source_other", "one", "other"}, one
        assert entry["source_other"] == next(iter(others)), one


SCRIPT_LITERAL = re.compile(r"""(?P<q>['"])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)""")
GERMAN_HINT = re.compile(
    r"[äöüÄÖÜß]|\b(Stunde|Tag|Tage|Woche|Monat|Jahr|Minute|Sekunde|der|die|das|und|oder|nicht|kein|keine|"
    r"Fehler|Wert|Werte|Zeit|Auswahl|wird|werden|ist|mit|für|von|bei|Alle|Neu|Name|Einheit|Summe)\b"
)
# Bewusst deutsch gelassene Literale (Datei -> Texte); neue Einträge brauchen eine Begründung.
UNTRANSLATED_SCRIPT_TEXT_OK: dict[str, set[str]] = {
    # Name der Tab-Taste in e.key, kein sichtbarer Text — gleicht nur zufällig dem Katalogschlüssel "Tab".
    "dd-picker.js": {"Tab"},
    # Einheit kWh als Achsenname: gleicht einem Katalogschlüssel, ist aber in jeder Sprache gleich.
    "wetter.js": {"kWh"},
    # Schlüssel des Kenntags „sonnig“ im Energie-Langzeitvergleich (case-Marke), kein sichtbarer Text; der Katalog
    # kennt das Wort seit der Wetterlage („sonnig“ als Himmelsklasse).
    "energie-langzeit.js": {"sonnig"},
}


def test_no_german_script_text_is_left_outside_t() -> None:
    """Deutsche Texte in den Skripten ohne t(...) fielen bisher erst im Browser auf.

    Gemeldet wird, was wie ein sichtbarer Text aussieht: ein Literal, das einem Katalogschlüssel
    gleicht, oder ein mehrwortiges mit deutschem Wort/Umlaut. Kommentarzeilen zählen nicht.
    """
    schluessel = set(CATALOG["js"]) | set(CATALOG["app"])
    gefunden: list[str] = []
    for path in sorted((APP / "static" / "js").rglob("*.js")):
        if "vendor" in path.parts or path.name == "i18n.js":
            continue
        erlaubt = UNTRANSLATED_SCRIPT_TEXT_OK.get(path.name, set())
        for nummer, zeile in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if zeile.strip().startswith(("//", "*", "/*")):
                continue
            code = re.sub(r"\s//[^'\"`]*$", "", zeile)
            for treffer in SCRIPT_LITERAL.finditer(code):
                text = treffer.group("text")
                davor = code[max(0, treffer.start() - 300) : treffer.start()]
                if davor.endswith("t(") or re.search(r"(?<![\w$])t\.n\(\s*(?:'(?:[^'\\]|\\.)*'\s*,\s*)?$", davor):
                    continue
                if len(text) < 3 or not re.search("[A-Za-zäöü]{3}", text) or text in erlaubt:
                    continue
                if text in schluessel or (GERMAN_HINT.search(text) and " " in text):
                    gefunden.append(f"{path.name}:{nummer}: {text[:60]!r}")
    assert not gefunden, "deutscher Text ohne t(): " + "; ".join(gefunden)


ALPINE_ATTRIBUTE = re.compile(r"""(?<![\w-])(?:x-[\w:.-]+|@[\w:.-]+|:[\w-]+)\s*=\s*(?:"(?P<d>[^"]*)"|'(?P<s>[^']*)')""", re.S)
WRAPPED_TEXT = re.compile(
    r"""(?<![A-Za-z0-9])(?:[t_]\(|t\.n\()\s*(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`)"""
    r"""(?:\s*,\s*(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"))?"""
)
# Bewusst deutsch gelassene Literale in Template-Attributen (Datei -> Texte), mit Begründung.
UNTRANSLATED_ATTRIBUTE_TEXT_OK: dict[str, set[str]] = {
    # Einheit in einer Zahlenklammer, "(12,3 kWh)" — nichts zu übersetzen; der Schlüssel stammt aus einem anderen Satz.
    "_energiedashboard_view.html": {" kWh)"},
}


def test_no_german_text_is_left_outside_t_in_template_attributes() -> None:
    """Alpine-Ausdrücke in x-text/@click/:title/... sehen weder der Katalogtest noch der Skripttest.

    Gemeldet wird derselbe Verdacht wie bei den Skripten: ein Literal, das einem Katalogschlüssel
    gleicht, oder ein mehrwortiges mit deutschem Wort/Umlaut — nach Abzug von t(...)/_(...).
    """
    schluessel = set(CATALOG["js"]) | set(CATALOG["app"])
    gefunden: list[str] = []
    for path in sorted((APP / "templates").rglob("*.html")):
        # Kommentare und Jinja-Blöcke fallen weg, ihre Zeilenumbrüche bleiben (Zeilennummern).
        quelltext = re.sub(
            r"<!--.*?-->|\{#.*?#\}|\{\{.*?\}\}|\{%.*?%\}",
            lambda m: "\n" * m.group().count("\n"),
            path.read_text(encoding="utf-8"), flags=re.S,
        )
        erlaubt = UNTRANSLATED_ATTRIBUTE_TEXT_OK.get(path.name, set())
        for attribut in ALPINE_ATTRIBUTE.finditer(quelltext):
            wert = attribut.group("d") if attribut.group("d") is not None else attribut.group("s")
            wert = re.sub(r"(?m)^\s*//.*$", "", wert)
            wert = WRAPPED_TEXT.sub("", wert)
            for treffer in SCRIPT_LITERAL.finditer(wert):
                text = treffer.group("text")
                if len(text) < 3 or not re.search("[A-Za-zäöü]{3}", text) or text in erlaubt:
                    continue
                if text in schluessel or (GERMAN_HINT.search(text) and " " in text):
                    nummer = quelltext.count("\n", 0, attribut.start()) + 1
                    gefunden.append(f"{path.name}:{nummer}: {text[:60]!r}")
    assert not gefunden, "deutscher Text ohne t() in Template-Attributen: " + "; ".join(gefunden)


FABRIK = re.compile(r"^(create_\w*router|register\w*)$")
PYTHON_TEXT_KEYS = {"label", "title", "message", "detail", "error", "msg", "text", "description", "hint"}
# Bewusst unübersetzte Python-Texte (Datei -> Texte); Produktname oder in beiden Sprachen gleich.
UNTRANSLATED_PYTHON_TEXT_OK: dict[str, set[str]] = {
    "main.py": {"Zeitarchiv", "Rollups", "Backups"},
}
# Dateien, deren Texte bewusst Englisch bleiben: die OpenAPI-Beschreibung der Export-API (ROADMAP 1.65 B3) ist ein
# Vertrag für Skripte, Postman und Client-Generatoren, wie ihre Fehlermeldungen; die Oberfläche zeigt sie nur in Swagger.
UNTRANSLATED_PYTHON_FILES = {"export_api_routes.py"}


def _python_modules():
    for path in sorted(APP.rglob("*.py")):
        if "i18n" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for knoten in ast.walk(tree):
            for kind in ast.iter_child_nodes(knoten):
                kind.parent = knoten  # type: ignore[attr-defined]
        yield path, tree


def _enclosing_function(knoten: ast.AST):
    while hasattr(knoten, "parent"):
        knoten = knoten.parent  # type: ignore[attr-defined]
        if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return knoten
    return None


def test_tr_is_not_called_when_the_module_is_loaded() -> None:
    """tr() liefert den Text in der Sprache der laufenden Anfrage — beim Laden des Moduls oder beim
    Aufbau des Routers gibt es keine, es käme immer Deutsch heraus und bliebe so stehen (so erschienen
    die Housekeeping-Filter in der englischen Oberfläche deutsch). Dort gehört N_() hin."""
    gefunden: list[str] = []
    for path, tree in _python_modules():
        for knoten in ast.walk(tree):
            if not (isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Name) and knoten.func.id == "tr"):
                continue
            funktion = _enclosing_function(knoten)
            beim_laden = funktion is None
            if isinstance(funktion, (ast.FunctionDef, ast.AsyncFunctionDef)) and FABRIK.match(funktion.name):
                beim_laden = isinstance(getattr(funktion, "parent", None), ast.Module)
            if beim_laden:
                gefunden.append(f"{path.name}:{knoten.lineno}")
    assert not gefunden, "tr() beim Laden/Router-Aufbau (stattdessen N_()): " + ", ".join(gefunden)


def _text_of(wert: ast.AST) -> str | None:
    if isinstance(wert, ast.Constant) and isinstance(wert.value, str):
        return wert.value
    if isinstance(wert, ast.JoinedStr):
        return "".join(t.value if isinstance(t, ast.Constant) else "{}" for t in wert.values)
    return None


def test_python_texts_for_the_page_go_through_tr() -> None:
    """Ein Literal als label=/title=/message=/detail=/... ohne tr()/N_() bleibt in jeder Sprache deutsch.

    Gemeldet wird derselbe Verdacht wie bei Skripten und Template-Attributen: mehrwortig, mit Großbuchstaben
    am Anfang oder gleich einem Katalogschlüssel. Zeichenketten in tr()/N_() zählen nicht, weil sie als
    Aufruf keine Konstante sind.
    """
    schluessel = set(CATALOG["js"]) | set(CATALOG["app"])
    gefunden: list[str] = []
    for path, tree in _python_modules():
        if path.name in UNTRANSLATED_PYTHON_FILES:
            continue
        erlaubt = UNTRANSLATED_PYTHON_TEXT_OK.get(path.name, set())
        for knoten in ast.walk(tree):
            kandidaten: list[tuple[ast.AST, str]] = []
            if isinstance(knoten, ast.keyword) and knoten.arg in PYTHON_TEXT_KEYS:
                kandidaten.append((knoten.value, knoten.arg))
            if isinstance(knoten, ast.Dict):
                kandidaten += [
                    (wert, schl.value) for schl, wert in zip(knoten.keys, knoten.values)
                    if isinstance(schl, ast.Constant) and schl.value in PYTHON_TEXT_KEYS
                ]
            for wert, name in kandidaten:
                text = _text_of(wert)
                if text is None or len(re.findall("[A-Za-zäöüÄÖÜ]", text)) < 3 or text in erlaubt:
                    continue
                if text in schluessel or " " in text.strip() or text[:1].isupper():
                    gefunden.append(f"{path.name}:{wert.lineno}: {name}={text[:50]!r}")
    assert not gefunden, "Python-Text ohne tr()/N_(): " + "; ".join(gefunden)


# Zweites Textargument von _n()/t.n()/trn(): die deutsche Mehrzahl, kein eigener Katalogschlüssel.
_PLURAL_OTHER = re.compile(
    r"""((?:\b_n|(?<![\w$])t\.n|\btrn)\(\s*(['"])(?:\\.|(?!\2).)*\2\s*,\s*)(['"])(?:\\.|(?!\3).)*\3""", re.S
)


def test_catalog_has_no_dead_entries() -> None:
    texte = [
        path.read_text(encoding="utf-8")
        for path in APP.rglob("*")
        if path.suffix in {".html", ".js", ".py"} and "vendor" not in path.parts
    ]
    quellen = "\n".join(text.replace('\\"', '"').replace("\\'", "'") for text in texte)
    # Ein einfacher Eintrag, dessen Text nur als Mehrzahl-Form vorkommt, wird nie abgefragt.
    ohne_mehrzahl = "\n".join(
        _PLURAL_OTHER.sub(r"\1''", text).replace('\\"', '"').replace("\\'", "'") for text in texte
    )
    tot = [
        key for section in CATALOG.values() for key, entry in section.items()
        if key not in (quellen if isinstance(entry, dict) else ohne_mehrzahl)
    ]
    tot += [
        f"{key} (Mehrzahl {entry['source_other']!r})" for section in CATALOG.values() for key, entry in section.items()
        if isinstance(entry, dict) and entry["source_other"] not in quellen
    ]
    assert not tot, f"Einträge ohne Verwendung: {tot}"


def test_translations_keep_the_placeholders_of_the_german_text() -> None:
    for section in CATALOG.values():
        for german, english in section.items():
            if isinstance(english, dict):
                # Die Einzahl darf die Zahl weglassen („Stunde“), aber keine fremden Platzhalter haben.
                assert _placeholders(english["one"]) <= _placeholders(english["source_other"]) | _placeholders(german), german
                assert _placeholders(english["other"]) == _placeholders(english["source_other"]), german
                assert english["one"].strip() and english["other"].strip(), german
                continue
            assert _placeholders(german) == _placeholders(english), german
            assert english.strip(), german


@pytest.fixture()
def german_again(client):
    """Stellt die Spracheinstellung von vor dem Test wieder her. Vorher fest auf „de“: Der Standard ist aber „auto“
    (folgt dem Browser), danach blieben spätere Tests mit Accept-Language: en auf Deutsch hängen (test_formats,
    test_currency, sobald sie nach dieser Datei liefen)."""
    from app import i18n, main

    before = main.index.get_setting(i18n.SETTING_KEY, i18n.DEFAULT_SETTING)
    yield
    client.post("/settings/language", data={"language": before})


def test_default_language_is_german_and_ships_no_script_catalog(client, german_again) -> None:
    html = client.get("/uebersicht").text
    assert '<html lang="de"' in html
    assert "ZA_CATALOG" not in html
    assert ">Übersicht<" in html


def test_setting_english_translates_pages_and_ships_the_script_catalog(client, german_again) -> None:
    response = client.post("/settings/language", data={"language": "en"})
    assert response.status_code == 204
    assert response.headers["HX-Refresh"] == "true"
    html = client.get("/uebersicht").text
    assert '<html lang="en"' in html
    assert "</svg>Overview</a>" in html and "</svg>Entities</a>" in html
    assert "</svg>Entitäten</a>" not in html and "</svg>Einstellungen</a>" not in html
    assert "window.ZA_CATALOG" in html and "tasks running" in html
    # Makros ohne Seitenkontext (hint_button aus _hints.html) übersetzen über die Anfrage-Sprache.
    settings = client.get("/settings").text
    assert "Hint about" in settings and "Hinweis zu" not in settings


def test_automatic_language_follows_the_browser(client, german_again) -> None:
    client.post("/settings/language", data={"language": "auto"})
    assert '<html lang="en"' in client.get("/uebersicht", headers={"Accept-Language": "en-US,en;q=0.9"}).text
    assert '<html lang="de"' in client.get("/uebersicht", headers={"Accept-Language": "sv-SE"}).text
    assert '<html lang="fr"' in client.get("/uebersicht", headers={"Accept-Language": "fr-FR"}).text


def test_unknown_language_is_rejected(client) -> None:
    assert client.post("/settings/language", data={"language": "klingon"}).status_code == 400


def test_settings_page_offers_the_language_choice(client, german_again) -> None:
    html = client.get("/settings").text
    assert 'id="language-input"' in html and 'hx-post="settings/language"' in html
    client.post("/settings/language", data={"language": "en"})
    assert "English" in client.get("/settings").text


def test_python_texts_follow_the_language_of_the_request(client, german_again) -> None:
    """Meldungen und Tipps entstehen in Python (tr()/N_()) — sie folgen der Anfrage-Sprache."""
    client.post("/settings/language", data={"language": "en"})
    panel = client.get("/notices/panel").text
    assert "Tip:" in panel and "Tipp:" not in panel
    client.post("/settings/language", data={"language": "de"})
    panel = client.get("/notices/panel").text
    assert "Tipp:" in panel and "Tip:" not in panel
