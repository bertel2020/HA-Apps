"""Werkzeug der Übersetzungskataloge (scripts/i18n/catalog.py, Roadmap 1.53 Phase 2).

Läuft in der CI als Prüfung jedes vorhandenen Katalogs: Fehler in en.json oder einer freigegebenen Sprache
lassen den Test scheitern, eine noch nicht freigegebene Sprache darf Lücken haben.
"""

from __future__ import annotations

import json
import re
import shutil

import pytest

from _paths import APP
from app import i18n, locales
from scripts.i18n import catalog


def test_the_english_catalog_passes_the_check() -> None:
    errors = [str(f) for f in catalog.check("en") if f.level == "error"]
    assert not errors, "\n".join(errors[:30])


@pytest.mark.parametrize("lang", [code for code in locales.LOCALES if code not in ("de", "en")])
def test_every_catalog_of_a_released_language_passes_the_check(lang: str) -> None:
    if not catalog.catalog_path(lang).exists():
        pytest.skip(f"noch kein Katalog für {lang}")
    errors = [str(f) for f in catalog.check(lang) if f.level == "error"]
    if locales.LOCALES[lang].released:
        assert not errors, "\n".join(errors[:30])


def test_new_languages_keep_stored_texts_in_their_own_language() -> None:
    """``retranslate()`` bildet gespeicherte Texte über alle Kataloge auf den deutschen Schlüssel zurück.
    Gleiche Zeichenfolgen für verschiedene Schlüssel lassen sich zwischen Sprachen nicht vermeiden
    („Nombre“: spanisch Name, französisch Anzahl; „Lignes“: Zeilen und Linien). Entscheidend ist: Ein Text
    einer Sprache bleibt in dieser Sprache, wie er ist."""
    i18n._retranslate.cache_clear()  # noqa: SLF001
    changed = []
    for lang in (code for code in locales.LOCALES if code != "de" and catalog.catalog_path(code).exists()):
        for key, entry in catalog.load(lang)["app"].items():
            for text in catalog._forms(entry):  # noqa: SLF001
                sample = re.sub(r"\{(\w+)(?::[^}]*)?\}", lambda m: f"<{m.group(1)}7>", text)
                if i18n._retranslate(sample, lang) != sample:  # noqa: SLF001
                    changed.append((lang, key, sample))
    assert not changed, changed[:20]


def test_a_stored_text_with_number_formats_is_translated_back() -> None:
    i18n._retranslate.cache_clear()  # noqa: SLF001
    stored = "Vorwert 101.5 → 0; Rückgang um 101.5 (100.0 %)"
    assert i18n._retranslate(stored, "fr") == "Valeur précédente 101.5 → 0 ; baisse de 101.5 (100.0 %)"  # noqa: SLF001
    assert i18n._retranslate(stored, "de") == stored  # noqa: SLF001


def test_a_homograph_is_read_in_the_display_language() -> None:
    i18n._retranslate.cache_clear()  # noqa: SLF001
    assert catalog.load("es")["app"]["Name"] == catalog.load("fr")["app"]["Anzahl"] == "Nombre"
    assert i18n._retranslate("Nombre", "es") == "Nombre"  # noqa: SLF001
    assert i18n._retranslate("Nombre", "fr") == "Nombre"  # noqa: SLF001
    assert i18n._retranslate("Nombre", "de") in ("Name", "Anzahl")  # noqa: SLF001
    assert i18n._retranslate("Di", "fr") == "Di"  # noqa: SLF001  dimanche bleibt dimanche
    assert i18n._retranslate("Di", "de") == "Di"  # noqa: SLF001  Dienstag bleibt Dienstag


# Kurze Labels, die bewusst länger bleiben als die Regel erlaubt: das Englische ist ungewöhnlich knapp,
# eine kürzere Fassung wäre unklar oder fachlich falsch.
_LONG_ON_PURPOSE = {
    ("fr", "app", "E-Auto"), ("es", "app", "E-Auto"), ("pt", "app", "E-Auto"),  # „EV“; ausgeschrieben üblich
    ("es", "app", "Sicherung"), ("pt", "app", "Sicherung"),  # „copia/cópia de seguridad/segurança“ ist der feste Begriff
    ("es", "app", "Aus"), ("es", "js", "Aus"), ("es", "js", "aus"),  # Gegenstück zu „Activado“
    ("pt", "js", "stürmischer Wind"), ("pt", "js", "schwerer Sturm"),  # Beaufort-Bezeichnungen
    ("pt", "js", "Heiß"),  # „Quente“ ist schon „Warm“
    ("pl", "app", "E-Auto"),  # „Samochód elektryczny“, wie fr/es/pt ausgeschrieben
    ("pl", "app", "Raum"), ("pl", "js", "Raum"),  # „Pomieszczenie“ (Glossar, wie in Home Assistant)
    ("pl", "app", "Einspeisung"), ("pl", "js", "Einspeisung"), ("pl", "js", "Hohe Einspeisung"),  # „oddawanie do sieci“ (Glossar)
    ("pl", "app", "Grundlast"),  # „Obciążenie podstawowe“, ein Zeichen über der Grenze
    ("pl", "app", "Schneeregen"), ("pl", "js", "Schneeregen"),  # „Deszcz ze śniegiem“ ist der Wetterbegriff
    ("pl", "js", "schwerer Sturm"),  # Beaufort 10; „silny sztorm“ ist schon Stufe 9
}


def test_short_labels_stay_short_enough_for_the_layout() -> None:
    """Kurze Labels (englisch bis 20 Zeichen) dürfen höchstens 1,6-mal so lang sein wie Englisch plus
    6 Zeichen; sonst sprengen sie Knöpfe, Reiter und Tabellenköpfe (Roadmap 1.53, Phase 5)."""
    reference = catalog.load("en")
    too_long = []
    for lang in (code for code in locales.LOCALES if code not in ("de", "en") and catalog.catalog_path(code).exists()):
        translated = catalog.load(lang)
        for section in ("app", "js"):
            for key, entry in translated[section].items():
                if (lang, section, key) in _LONG_ON_PURPOSE:
                    continue
                for english, text in zip(catalog._forms(reference[section][key]), catalog._forms(entry)):  # noqa: SLF001
                    if len(english) <= 20 and len(text) > 1.6 * len(english) + 6:
                        too_long.append((lang, section, key, text))
    assert not too_long, too_long[:20]


def test_the_glossary_has_every_language_for_every_term() -> None:
    for term, forms in catalog.load_glossary().items():
        assert set(forms) == {code for code in locales.LOCALES if code != "de"}, term
        assert all(value.strip() for value in forms.values()), term


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """Kataloge in einem eigenen Verzeichnis: en.json und Glossar als Kopie, fr entsteht im Test."""
    for name in ("en.json", "glossary.json"):
        shutil.copy(APP / "i18n" / name, tmp_path / name)
    monkeypatch.setattr(catalog, "I18N", tmp_path)
    return tmp_path


def _a_plural_key() -> str:
    return next(key for key, entry in catalog.load("en")["app"].items() if isinstance(entry, dict) and "{count}" in key)


def test_merge_takes_good_entries_and_rejects_broken_ones(workspace) -> None:
    plural = _a_plural_key()
    rejected = catalog.merge("fr", {"app": {
        "Übersicht": "Vue d'ensemble",
        "{done} von {total}": "{done} sur {total}",
        plural: {"one": "{count} x", "other": "{count} xs"},
        # falsche Platzhalter
        "Seite {page} von {pages}": "Page {page} sur {total}",
    }})
    assert [f.key for f in rejected] == ["Seite {page} von {pages}"]
    fr, meta = catalog.load("fr"), catalog.load_meta("fr")
    assert fr["app"]["Übersicht"] == "Vue d'ensemble"
    assert fr["app"][plural]["source_other"] == catalog.load("en")["app"][plural]["source_other"]
    assert meta["app"]["Übersicht"] == {"status": "machine", "source": catalog.source_hash("Übersicht", "Overview")}
    assert "Seite {page} von {pages}" not in fr["app"]


def test_check_finds_untranslated_and_missing_entries(workspace) -> None:
    catalog.merge("fr", {"app": {"Übersicht": "Vue d'ensemble", "Gibt es nicht": "x"}})
    catalog.save("fr", {"app": {**catalog.load("fr")["app"], "Alle Werte löschen": "Alle Werte löschen"}, "js": {}})
    findings = catalog.check("fr")
    messages = {(f.key, f.message) for f in findings}
    assert ("Alle Werte löschen", "unübersetzt (deutsch geblieben)") in messages
    assert ("Gibt es nicht", "kein Schlüssel in en.json") not in messages  # merge lässt es gar nicht erst hinein
    assert any(f.message == "fehlt" for f in findings)
    assert ("Übersicht", "fehlt") not in messages


def test_pending_lists_open_entries_with_glossary_and_skips_done_ones(workspace) -> None:
    catalog.merge("fr", {"app": {"Übersicht": "Vue d'ensemble"}})
    items = catalog.pending("fr")
    keys = {item["key"] for item in items}
    assert "Übersicht" not in keys
    with_term = next(item for item in items if item["key"].startswith("Zählerrückgang"))
    assert with_term["glossary"]["Zählerrückgang"] == "baisse du compteur"
    assert all("Zeitraum" not in item["key"] or "Raum" not in item.get("glossary", {}) for item in items)


@pytest.fixture
def polish_forms(monkeypatch):
    """Eine Sprache mit vier Mehrzahlformen, noch ohne Eintrag in ``LOCALES`` (Roadmap 1.90)."""
    forms = ("one", "few", "many", "other")
    real = locales.plural_forms
    monkeypatch.setattr(locales, "plural_forms", lambda lang: forms if lang == "pl" else real(lang))
    return forms


def test_a_four_form_language_needs_every_form(workspace, polish_forms) -> None:
    plural = _a_plural_key()
    assert next(item for item in catalog.pending("pl") if item["key"] == plural)["forms"] == list(polish_forms)
    rejected = catalog.merge("pl", {"app": {plural: {"one": "{count} plik", "other": "{count} pliku"}}})
    assert [f.key for f in rejected] == [plural]
    catalog.merge("pl", {"app": {plural: {"one": "{count} plik", "few": "{count} pliki", "many": "{count} plików", "other": "{count} pliku"}}})
    assert catalog.load("pl")["app"][plural]["few"] == "{count} pliki"
    assert not [f for f in catalog.check("pl") if f.key == plural]
    # Ein Eintrag mit nur zwei Formen ist im Polnischen unvollständig, im Französischen richtig.
    pl = catalog.load("pl")
    pl["app"][plural] = {key: pl["app"][plural][key] for key in ("source_other", "one", "other")}
    catalog.save("pl", pl)
    assert any(f.key == plural and "unvollständig" in f.message for f in catalog.check("pl"))
    assert "forms" not in next(item for item in catalog.pending("fr") if item["key"] == plural)


def test_a_changed_german_plural_makes_the_translation_pending_again(workspace) -> None:
    plural = _a_plural_key()
    catalog.merge("fr", {"app": {plural: {"one": "{count} x", "other": "{count} xs"}}})
    en = json.loads((workspace / "en.json").read_text(encoding="utf-8"))
    en["app"][plural]["source_other"] += " (neu)"
    (workspace / "en.json").write_text(json.dumps(en, ensure_ascii=False), encoding="utf-8")
    assert plural in {item["key"] for item in catalog.pending("fr")}
    assert any(f.key == plural and f.level == "warning" for f in catalog.check("fr"))


def test_drift_moves_a_translation_to_the_reworded_key_and_marks_it_stale(workspace) -> None:
    en = json.loads((workspace / "en.json").read_text(encoding="utf-8"))
    old = "Alle Werte dieser Entität endgültig löschen"
    new = "Alle Werte dieser Entität endgültig entfernen"
    en["app"][new] = "Permanently remove all values of this entity"
    (workspace / "en.json").write_text(json.dumps(en, ensure_ascii=False), encoding="utf-8")
    catalog.save("fr", {"app": {old: "Supprimer définitivement toutes les valeurs de cette entité"}, "js": {}},
                  {"app": {old: {"status": "machine", "source": "x"}}, "js": {}})
    pairs = catalog.drift("fr")
    assert [(old_key, new_key) for _s, old_key, new_key, _r in pairs] == [(old, new)]
    catalog.apply_drift("fr", pairs)
    fr, meta = catalog.load("fr"), catalog.load_meta("fr")
    assert old not in fr["app"] and fr["app"][new].startswith("Supprimer")
    assert meta["app"][new]["status"] == "stale"
    assert new in {item["key"] for item in catalog.pending("fr")}


def test_the_command_line_check_fails_on_errors(workspace, capsys) -> None:
    assert catalog.main(["check", "en"]) == 0
    catalog.save("fr", {"app": {"Übersicht": "Vue {x}"}, "js": {}})
    assert catalog.main(["check", "fr"]) == 1
    assert "Platzhalter weichen ab" in capsys.readouterr().out
