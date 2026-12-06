"""Werkzeug für die Übersetzungskataloge (Roadmap 1.53): finden, prüfen, Arbeitspakete, einfügen, Drift.

Aufruf aus ``addon/``::

    python -m scripts.i18n.catalog check fr          # Prüfung eines Katalogs (Exit 1 bei Fehlern)
    python -m scripts.i18n.catalog pending fr --limit 200 --out /tmp/fr-001.json
    python -m scripts.i18n.catalog merge fr /tmp/fr-001.done.json
    python -m scripts.i18n.catalog drift fr [--apply]

Der deutsche Text ist der Schlüssel (siehe ``app/i18n/__init__.py``). ``en.json`` legt fest, welche
Schlüssel es gibt; die anderen Kataloge folgen ihm. Neben ``<sprache>.json`` liegt ``<sprache>.meta.json``
mit dem Stand je Eintrag::

    {"app": {"<deutscher Schlüssel>": {"status": "machine", "source": "<Prüfsumme>"}}, "js": {...}}

``status``: ``machine`` (maschinell übersetzt), ``reviewed`` (von einem Menschen geprüft), ``stale``
(der deutsche Text hat sich geändert, die Übersetzung stammt vom alten). ``keep: true`` markiert einen
Text, der in der Zielsprache bewusst gleich bleibt (Produktnamen, Einheiten). ``source`` ist die
Prüfsumme des deutschen Textes (bei Mehrzahl samt Mehrzahlform); weicht sie ab, ist die Übersetzung
veraltet, ohne dass sich der Schlüssel geändert haben muss.

Übersetzt wird in einer Claude-Sitzung (Entscheidung 6. Dezember 2026): ``pending`` schreibt ein
Arbeitspaket mit englischer Vorlage, Platzhaltern und Glossar-Treffern, ``merge`` liest das Ergebnis,
prüft es und trägt es ein.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app import locales

ADDON = Path(__file__).resolve().parents[2]
APP = ADDON / "app"
I18N = APP / "i18n"
REFERENCE = "en"
SECTIONS = ("app", "js")

Entry = str | dict[str, str]
Catalog = dict[str, dict[str, Entry]]

# --- Schlüssel im Code finden ------------------------------------------------------------------

_Q = r"""(?P<q>['"])(?P<text>(?:\\.|(?!(?P=q)).)*)(?P=q)"""
_Q2 = r"""(?P<q2>['"])(?P<other>(?:\\.|(?!(?P=q2)).)*)(?P=q2)"""
TEMPLATE_CALL = re.compile(r"\b_\(\s*" + _Q, re.S)
TEMPLATE_PLURAL = re.compile(r"\b_n\(\s*" + _Q + r"\s*,\s*" + _Q2, re.S)
SCRIPT_CALL = re.compile(r"""(?<![\w.$])t\(\s*(?P<q>['"])(?P<text>.+?)(?P=q)\s*[,)]""")
SCRIPT_PLURAL = re.compile(r"(?<![\w$])t\.n\(\s*" + _Q + r"\s*,\s*" + _Q2, re.S)


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


@dataclass
class Usage:
    """Im Code benutzte Schlüssel je Bereich; bei Mehrzahl die deutsche Mehrzahl dazu."""

    keys: dict[str, set[str]] = field(default_factory=lambda: {section: set() for section in SECTIONS})
    plurals: dict[str, dict[str, str]] = field(default_factory=lambda: {section: {} for section in SECTIONS})

    def add(self, section: str, key: str, other: str | None = None) -> None:
        self.keys[section].add(key)
        if other is not None:
            self.plurals[section][key] = other


def _all_sources() -> str:
    """Alle Quelltexte in einem Text, die zweiten Argumente von Mehrzahl-Aufrufen ausgenommen (die deutsche
    Mehrzahl ist kein eigener Schlüssel). Für die Suche nach toten Einträgen: Schlüssel werden auch über
    Variablen abgefragt (Listen mit ``N_``, ``t(label)``), das findet nur eine Textsuche."""
    parts = []
    for suffix in (".html", ".js", ".py"):
        for path in _source_files(suffix):
            text = PLURAL_OTHER.sub(r"\1''", path.read_text(encoding="utf-8"))
            parts.append(text.replace('\\"', '"').replace("\\'", "'"))
    return "\n".join(parts)


PLURAL_OTHER = re.compile(
    r"""((?:\b_n|(?<![\w$])t\.n|\btrn)\(\s*(['"])(?:\\.|(?!\2).)*\2\s*,\s*)(['"])(?:\\.|(?!\3).)*\3""", re.S
)


def _source_files(suffix: str) -> Iterable[Path]:
    return (p for p in sorted(APP.rglob(f"*{suffix}")) if "vendor" not in p.parts)


def extract() -> Usage:
    """Alle übersetzbaren Texte aus Templates, Skripten und Python."""
    usage = Usage()
    for path in _source_files(".html"):
        text = path.read_text(encoding="utf-8")
        for m in TEMPLATE_CALL.finditer(text):
            usage.add("app", _unescape(m.group("text")))
        for m in TEMPLATE_PLURAL.finditer(text):
            usage.add("app", _unescape(m.group("text")), _unescape(m.group("other")))
        _scan_script(text, usage)
    for path in _source_files(".js"):
        if path.name == "i18n.js":
            continue
        _scan_script(path.read_text(encoding="utf-8"), usage)
    for path in _source_files(".py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            args = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in node.args[:2]]
            if node.func.id in {"tr", "N_"} and args and args[0] is not None:
                usage.add("app", args[0])
            elif node.func.id == "trn" and len(args) == 2 and None not in args:
                usage.add("app", args[0], args[1])
    return usage


def _scan_script(text: str, usage: Usage) -> None:
    for m in SCRIPT_CALL.finditer(text):
        usage.add("js", _unescape(m.group("text")))
    for m in SCRIPT_PLURAL.finditer(text):
        usage.add("js", _unescape(m.group("text")), _unescape(m.group("other")))


# --- Kataloge, Meta-Datei, Glossar -------------------------------------------------------------


def catalog_path(lang: str) -> Path:
    return I18N / f"{lang}.json"


def meta_path(lang: str) -> Path:
    return I18N / f"{lang}.meta.json"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load(lang: str) -> Catalog:
    data = _read(catalog_path(lang))
    return {section: data.get(section, {}) for section in SECTIONS}


def load_meta(lang: str) -> dict[str, dict[str, dict[str, Any]]]:
    data = _read(meta_path(lang))
    return {section: data.get(section, {}) for section in SECTIONS}


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save(lang: str, catalog: Catalog, meta: dict | None = None) -> None:
    """Schreibt den Katalog in der Reihenfolge von ``en.json`` (Diffs bleiben lesbar)."""
    reference = load(REFERENCE)
    ordered: Catalog = {}
    for section in SECTIONS:
        entries = catalog[section]
        ordered[section] = {key: entries[key] for key in reference[section] if key in entries}
        ordered[section].update({key: value for key, value in entries.items() if key not in ordered[section]})
    _write(catalog_path(lang), ordered)
    if meta is not None:
        _write(meta_path(lang), {section: {k: meta[section][k] for k in ordered[section] if k in meta[section]}
                                 for section in SECTIONS})


def load_glossary() -> dict[str, dict[str, str]]:
    return _read(I18N / "glossary.json").get("terms", {})


def source_hash(key: str, reference_entry: Entry | None) -> str:
    """Prüfsumme des deutschen Textes; bei Mehrzahl mit der deutschen Mehrzahlform."""
    other = reference_entry.get("source_other", "") if isinstance(reference_entry, dict) else ""
    return hashlib.sha1(f"{key}\x00{other}".encode()).hexdigest()[:12]


# --- Prüfung -----------------------------------------------------------------------------------

PLACEHOLDER = re.compile(r"\{(\w+)\}")
# Verglichen werden Tags und die Entities, ohne die das HTML bräche. Typografische Entities (Anführungszeichen,
# Striche, &amp; für „und“, Abstände) sind je Sprache verschieden und zählen nicht.
MARKUP = re.compile(r"</?[a-zA-Z][\w-]*|&(?:lt|gt);")
GERMAN_HINT = re.compile(
    r"[äöüÄÖÜß]|\b(der|die|das|und|oder|nicht|kein|keine|wird|werden|ist|mit|für|von|bei|Wert|Werte|Zeit|Tag|"
    r"Tage|Woche|Monat|Jahr|Stunde|Fehler|Einheit|Summe|Auswahl|Alle)\b"
)


def _markup(text: str) -> list[str]:
    return sorted(MARKUP.findall(text))


def _forms(entry: Entry) -> list[str]:
    """Alle übersetzten Texte eines Eintrags (bei Mehrzahl jede Form, ohne die deutsche Mehrzahl)."""
    return [text for form, text in entry.items() if form != "source_other"] if isinstance(entry, dict) else [entry]


def _plural_forms(lang: str) -> tuple[str, ...]:
    """Formen, die ein Mehrzahl-Eintrag in ``lang`` braucht (Polnisch: one, few, many, other)."""
    return locales.plural_forms(lang)


@dataclass
class Finding:
    level: str  # "error" oder "warning"
    section: str
    key: str
    message: str

    def __str__(self) -> str:
        return f"{self.level:7} {self.section}: {self.message}: {self.key[:90]!r}"


def check(lang: str, usage: Usage | None = None) -> list[Finding]:
    """Prüft ``lang`` gegen den Code (nur ``en``) bzw. gegen ``en.json`` (alle anderen)."""
    usage = usage or extract()
    catalog, reference = load(lang), load(REFERENCE)
    sources = _all_sources() if lang == REFERENCE else ""
    meta = load_meta(lang)
    findings: list[Finding] = []

    def add(level: str, section: str, key: str, message: str) -> None:
        findings.append(Finding(level, section, key, message))

    for section in SECTIONS:
        entries = catalog[section]
        expected = usage.keys[section] if lang == REFERENCE else set(reference[section])
        for key in sorted(expected - set(entries)):
            add("error", section, key, "fehlt")
        for key in sorted(set(entries) - expected):
            if lang != REFERENCE or key not in sources:
                add("error", section, key, "tot (kein Schlüssel mehr dazu)")
        for key, entry in entries.items():
            ref = reference[section].get(key)
            plural_other = usage.plurals[section].get(key)
            if lang != REFERENCE and ref is not None and isinstance(ref, dict) != isinstance(entry, dict):
                add("error", section, key, "Mehrzahl-Form passt nicht zu en.json")
                continue
            if isinstance(entry, dict):
                forms = _plural_forms(lang)
                if set(entry) != {"source_other", *forms} or not all(str(v).strip() for v in entry.values()):
                    add("error", section, key, f"Mehrzahl unvollständig (source_other/{'/'.join(forms)})")
                    continue
                if plural_other is not None and entry["source_other"] != plural_other:
                    add("error", section, key, f"deutsche Mehrzahl geändert: {plural_other!r}")
                if any(
                    PLACEHOLDER.findall(entry[form])
                    and set(PLACEHOLDER.findall(entry[form])) != set(PLACEHOLDER.findall(entry["source_other"]))
                    for form in forms if form != "one"
                ):
                    add("error", section, key, "Platzhalter der Mehrzahl weichen ab")
                if not set(PLACEHOLDER.findall(entry["one"])) <= set(PLACEHOLDER.findall(entry["source_other"])) | set(
                    PLACEHOLDER.findall(key)
                ):
                    add("error", section, key, "fremder Platzhalter in der Einzahl")
            else:
                if not entry.strip():
                    add("error", section, key, "leer")
                if set(PLACEHOLDER.findall(entry)) != set(PLACEHOLDER.findall(key)):
                    add("error", section, key, "Platzhalter weichen ab")
            for form in _forms(entry):
                if _markup(form) != _markup(key):
                    add("error", section, key, f"HTML-Tags/Entities weichen ab: {_markup(form)} statt {_markup(key)}")
                    break
            if lang != REFERENCE:
                info = meta[section].get(key, {})
                if not info.get("keep") and any(f == key for f in _forms(entry)) and GERMAN_HINT.search(key):
                    add("error", section, key, "unübersetzt (deutsch geblieben)")
                if ref is not None and info.get("source") not in (None, source_hash(key, ref)):
                    add("warning", section, key, "deutscher Text geändert seit der Übersetzung")
                if info.get("status") == "stale":
                    add("warning", section, key, "als veraltet markiert")
    return findings


# --- Arbeitspakete -----------------------------------------------------------------------------


def pending(lang: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Offene Einträge (fehlend oder veraltet) mit allem, was zum Übersetzen nötig ist."""
    catalog, reference, meta = load(lang), load(REFERENCE), load_meta(lang)
    glossary = load_glossary()
    items: list[dict[str, Any]] = []
    for section in SECTIONS:
        for key, ref in reference[section].items():
            info = meta[section].get(key, {})
            current = catalog[section].get(key)
            outdated = info.get("status") == "stale" or info.get("source") not in (None, source_hash(key, ref))
            if current is not None and not outdated:
                continue
            item: dict[str, Any] = {"section": section, "key": key, "en": ref}
            if isinstance(ref, dict):
                item["de_other"] = ref["source_other"]
                if _plural_forms(lang) != ("one", "other"):
                    item["forms"] = list(_plural_forms(lang))
            if current is not None:
                item["previous"] = current
            german = f"{key} {item.get('de_other', '')}"
            # Am Wortanfang: „Zähler“ trifft „Zählerstand“, aber nicht „Zwischenzähler“; „Raum“ nicht „Zeitraum“.
            hits = {term: forms[lang] for term, forms in glossary.items()
                    if lang in forms and re.search(rf"(?<!\w){re.escape(term)}", german, re.I)}
            if hits:
                item["glossary"] = hits
            items.append(item)
            if limit is not None and len(items) >= limit:
                return items
    return items


def merge(lang: str, done: dict[str, dict[str, Entry]], status: str = "machine") -> list[Finding]:
    """Trägt übersetzte Einträge ein (``{"app": {key: text|{one, other}}, "js": {...}}``; Polnisch mit
    ``one``, ``few``, ``many``, ``other``).

    Ein Eintrag mit falschen Platzhaltern oder Tags wird nicht übernommen, sondern gemeldet."""
    catalog, reference, meta = load(lang), load(REFERENCE), load_meta(lang)
    rejected: list[Finding] = []
    for section in SECTIONS:
        for key, value in done.get(section, {}).items():
            ref = reference[section].get(key)
            if ref is None:
                rejected.append(Finding("error", section, key, "kein Schlüssel in en.json"))
                continue
            if isinstance(ref, dict):
                forms = _plural_forms(lang)
                if not (isinstance(value, dict) and all(value.get(form) for form in forms)):
                    rejected.append(Finding("error", section, key, f"Mehrzahl braucht {', '.join(forms)}"))
                    continue
                value = {"source_other": ref["source_other"], **{form: value[form] for form in forms}}
                placeholder_ok = all(
                    set(PLACEHOLDER.findall(value[form])) == set(PLACEHOLDER.findall(ref["source_other"]))
                    for form in forms if form != "one"
                )
            else:
                placeholder_ok = isinstance(value, str) and set(PLACEHOLDER.findall(value)) == set(PLACEHOLDER.findall(key))
            if not placeholder_ok:
                rejected.append(Finding("error", section, key, "Platzhalter weichen ab, nicht übernommen"))
                continue
            if any(_markup(form) != _markup(key) for form in _forms(value)):
                rejected.append(Finding("error", section, key, "HTML-Tags/Entities weichen ab, nicht übernommen"))
                continue
            catalog[section][key] = value
            keep = meta[section].get(key, {}).get("keep")
            meta[section][key] = {"status": status, "source": source_hash(key, ref), **({"keep": True} if keep else {})}
    save(lang, catalog, meta)
    return rejected


# --- Drift -------------------------------------------------------------------------------------


def drift(lang: str, threshold: float = 0.8) -> list[tuple[str, str, str, float]]:
    """Tote Einträge, deren deutscher Schlüssel einem fehlenden ähnelt: vermutlich umformulierter Text.

    Liefert (Bereich, alter Schlüssel, neuer Schlüssel, Ähnlichkeit); die alte Übersetzung taugt dann als
    Ausgangspunkt für die neue."""
    catalog, reference = load(lang), load(REFERENCE)
    pairs: list[tuple[str, str, str, float]] = []
    for section in SECTIONS:
        dead = [key for key in catalog[section] if key not in reference[section]]
        missing = [key for key in reference[section] if key not in catalog[section]]
        for old in dead:
            scored = [(difflib.SequenceMatcher(None, old, new).ratio(), new) for new in missing]
            if scored:
                ratio, new = max(scored)
                if ratio >= threshold:
                    pairs.append((section, old, new, round(ratio, 3)))
    return pairs


def apply_drift(lang: str, pairs: list[tuple[str, str, str, float]]) -> None:
    """Hängt die alte Übersetzung an den neuen Schlüssel, markiert sie ``stale`` und entfernt den alten."""
    catalog, meta = load(lang), load_meta(lang)
    for section, old, new, _ratio in pairs:
        catalog[section][new] = catalog[section].pop(old)
        meta[section].pop(old, None)
        meta[section][new] = {"status": "stale", "source": ""}
    save(lang, catalog, meta)


# --- Kommandozeile -----------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    c = commands.add_parser("check", help="Katalog prüfen")
    c.add_argument("lang")
    c.add_argument("--warnings", action="store_true", help="auch Warnungen ausgeben")
    p = commands.add_parser("pending", help="Arbeitspaket mit offenen Einträgen schreiben")
    p.add_argument("lang")
    p.add_argument("--limit", type=int)
    p.add_argument("--out", type=Path)
    m = commands.add_parser("merge", help="übersetztes Arbeitspaket eintragen")
    m.add_argument("lang")
    m.add_argument("file", type=Path)
    m.add_argument("--status", default="machine", choices=["machine", "reviewed"])
    d = commands.add_parser("drift", help="umformulierte deutsche Texte finden")
    d.add_argument("lang")
    d.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "check":
        findings = check(args.lang)
        errors = [f for f in findings if f.level == "error"]
        for finding in findings:
            if finding.level == "error" or args.warnings:
                print(finding)
        print(f"{args.lang}: {len(errors)} Fehler, {len(findings) - len(errors)} Warnungen")
        return 1 if errors else 0
    if args.command == "pending":
        items = pending(args.lang, args.limit)
        text = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            args.out.write_text(text, encoding="utf-8")
            print(f"{len(items)} Einträge nach {args.out}")
        else:
            sys.stdout.write(text)
        return 0
    if args.command == "merge":
        rejected = merge(args.lang, json.loads(args.file.read_text(encoding="utf-8")), args.status)
        for finding in rejected:
            print(finding)
        return 1 if rejected else 0
    pairs = drift(args.lang)
    for section, old, new, ratio in pairs:
        print(f"{section} {ratio}: {old[:60]!r} -> {new[:60]!r}")
    if args.apply and pairs:
        apply_drift(args.lang, pairs)
        print(f"{len(pairs)} Übersetzungen umgehängt (status stale)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
