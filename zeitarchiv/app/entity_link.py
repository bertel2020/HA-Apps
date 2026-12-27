"""Eigener Link an der Entität (ROADMAP 1.104): Prüfung der Adresse und Werte für Formular und Verlaufsseite.

Die fertige Adresse entsteht im Browser (``static/js/entity-link.js``), weil sie dem angezeigten Zeitraum folgt.
Dort gelten dieselben Regeln noch einmal. Ein neuer Platzhalter braucht einen Eintrag in TOKENS und einen dort.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from fastapi import HTTPException

from .i18n import tr

MAX_LABEL_LENGTH = 40
MAX_URL_LENGTH = 1000

TOKENS = (
    "{start:YYYY-MM-DD}", "{end:YYYY-MM-DD}", "{start:YYYY}", "{start:M}", "{start:D}",
    "{start:unix}", "{end:unix}", "{start:ms}", "{end:ms}", "{entity_id}", "{name}",
)

_TOKEN_RE = re.compile(r"\{[^{}]*\}")
# Browser machen aus „\“ ein „/“ und streichen Tabulator und Zeilenumbruch: „/\host“ und „/<Tab>/host“ wären „//host“.
_FORBIDDEN_RE = re.compile(r"[\\\x00-\x1f\x7f-\x9f]")
_WEB_RE = re.compile(r"https?://", re.I)
_HOST_RE = re.compile(r"[\w.-]+|[0-9a-f:.]+", re.I)


class InvalidLinkError(ValueError):
    """Abgelehnter Link; der Text ist die Meldung für den Nutzer."""


def check_url(url: str) -> None:
    """Erlaubt sind Pfade mit genau einem „/“ am Anfang und http(s)://. Alles andere wirft InvalidLinkError."""
    if len(url) > MAX_URL_LENGTH:
        raise InvalidLinkError(tr("Die Adresse darf höchstens {max} Zeichen lang sein", max=MAX_URL_LENGTH))
    if _FORBIDDEN_RE.search(url):
        raise InvalidLinkError(tr("Rückwärtsschrägstriche und Steuerzeichen sind in der Adresse nicht erlaubt."))
    web = _WEB_RE.match(url)
    if not web and (not url.startswith("/") or url.startswith("//")):
        raise InvalidLinkError(tr("Die Adresse muss mit http://, https:// oder genau einem / beginnen, ohne Leerzeichen davor."))
    for token in _TOKEN_RE.findall(url):
        if token not in TOKENS:
            raise InvalidLinkError(tr("Unbekannter Platzhalter: {token}", token=token))
    if re.search(r"[{}]", _TOKEN_RE.sub("", url)):
        raise InvalidLinkError(tr("Geschweifte Klammern sind nur für Platzhalter erlaubt."))
    if web:
        _check_host(url, re.split(r"[/?#]", url[web.end():], maxsplit=1)[0])


def _check_host(url: str, authority: str) -> None:
    if "{" in authority:
        raise InvalidLinkError(tr("Im Servernamen sind keine Platzhalter erlaubt. Sie gehören hinter den ersten / danach."))
    try:
        parts = urlsplit(url)
        valid = bool(_HOST_RE.fullmatch(parts.hostname or "")) and (parts.port is None or parts.port > 0)
    except ValueError:  # Port keine Zahl, kaputte IPv6-Klammern
        valid = False
    if not valid:
        raise InvalidLinkError(tr("Die Adresse hat keinen gültigen Servernamen."))


def _valid(column: str, value) -> bool:
    if not value:
        return True
    if column == "link_label":
        return isinstance(value, str) and len(value) <= MAX_LABEL_LENGTH
    try:
        check_url(value)
    except (InvalidLinkError, TypeError):
        return False
    return True


def without_invalid(row: dict) -> dict:
    """Zeile aus einem Backup ohne Link-Felder, die beim Speichern abgelehnt würden (restore_selective.py)."""
    return {k: v for k, v in row.items() if k not in ("link_label", "link_url") or _valid(k, v)}


def validate(form) -> dict[str, str]:
    """Mitgeschickte Felder geprüft, als Argumente für Index.set_config(). Leer löscht das Feld."""
    values: dict[str, str] = {}
    if (label := form.get("link_label")) is not None:
        values["link_label"] = " ".join(label.split())
        if len(values["link_label"]) > MAX_LABEL_LENGTH:
            raise HTTPException(
                status_code=400, detail=tr("Die Beschriftung darf höchstens {max} Zeichen lang sein", max=MAX_LABEL_LENGTH))
    if (url := form.get("link_url")) is not None:
        values["link_url"] = url.rstrip()
        if values["link_url"]:
            try:
                check_url(values["link_url"])
            except InvalidLinkError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from None
    return values


def context(entity) -> dict:
    """Abschnitt „Eigener Link“ der Konfiguration."""
    return {
        "link_label": entity["link_label"] or "", "link_url": entity["link_url"] or "", "link_tokens": TOKENS,
        "link_label_max_length": MAX_LABEL_LENGTH, "link_url_max_length": MAX_URL_LENGTH,
    }


def page(entity) -> dict[str, str] | None:
    """Knopf der Verlaufsseite. Erneut geprüft: Ein Voll-Backup bringt Werte an validate() vorbei in die Datenbank."""
    url = entity["link_url"]
    if not url or not _valid("link_url", url):
        return None
    return {"label": str(entity["link_label"] or "")[:MAX_LABEL_LENGTH] or tr("Link öffnen"), "url": url}
