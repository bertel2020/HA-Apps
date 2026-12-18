"""Lesezugriff für Skripte (ROADMAP 1.65, Schritt 0): ein zweiter Token, der nur lesen darf.

Der Token der Integration darf alles (Schreiben, Katalog, Karte, KI). Wer Skripten,
Grafana oder anderen Werkzeugen Zugriff geben will, soll das ohne Schreibrechte tun
können. Dafür gibt es diesen Lese-Token:

- Er gilt nur auf den Routen, die ``check_auth(..., level="read")`` aufrufen: heute
  ``/api/health`` und ``/api/v1/export/*`` (export_api_routes.py). Überall sonst antwortet die App mit 403
  und dem Code ``read_only_token``. Die Energie-Routen (``/api/energy``,
  ``/api/energy/months``) gehören der Integration und bleiben ihm verschlossen
  (Entscheidung 18.12.2026): ihre Antwort ist auf das Home Energy Center zugeschnitten.
- Geprüft wird gegen den gespeicherten SHA-256-Hash (bei 256 Bit Zufall braucht es kein langsames Verfahren).
  Daneben liegt der Klartext, damit „Anzeigen“ und „Kopieren“ wie beim Token der Integration gehen
  (Entscheidung 18.12.2026: gleiches Verhalten, gleiche Schutzstufe wie der API-Token, der mehr darf). Ein vor
  dieser Entscheidung erzeugter Token hat keinen Klartext und braucht ein einmaliges „Neu generieren“.
- Ein Schalter (Standard: aus) und eine eigene Freigabe je Entität begrenzen, was er
  sieht. Die Freigabe ist unabhängig von der des KI-Zugriffs (andere Abnehmer).
- Die Einstellungen liegen in der Datenbank des Datenverzeichnisses. Im Demo-Modus
  gilt der echte Lese-Token deshalb von selbst nicht, wie der Token der Integration.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from .storage.index import PRESENCE_DOMAINS, Index

SETTING_ENABLED = "read_access_enabled"
SETTING_TOKEN_HASH = "read_token_hash"
SETTING_TOKEN_HINT = "read_token_hint"
SETTING_TOKEN_PLAIN = "read_token_plain"
SETTING_TOKEN_CREATED = "read_token_created"
SETTING_SCOPE = "read_access_scope"
SETTING_ENTITY_LIST = "read_access_entity_list"
SETTING_EXCLUDE_PRESENCE = "read_access_exclude_presence"

#: Wer darf gesehen werden: alles, alles außer der Liste, nur die Liste (wie beim KI-Zugriff).
SCOPES = ("all", "exclude", "include")
#: Obergrenze der Liste, wie beim KI-Zugriff.
MAX_LIST_ENTITIES = 2000

#: Erkennbar als Lese-Token, auch in einer Konfigurationsdatei: Der Token der Integration hat kein Präfix.
TOKEN_PREFIX = "zr_"
TOKEN_BYTES = 32

#: Code im 403, wenn der Lese-Token auf einer Route benutzt wird, die mehr als Lesen braucht.
CODE_READ_ONLY = "read_only_token"


def scope_allows(entity_id: str, scope: str, entities: frozenset[str], exclude_presence: bool) -> bool:
    """Gemeinsame Regel für den KI-Zugriff und den Lese-Token: Anwesenheit, dann die Liste."""
    if exclude_presence and entity_id.split(".", 1)[0] in PRESENCE_DOMAINS:
        return False
    if scope == "exclude":
        return entity_id not in entities
    if scope == "include":
        return entity_id in entities
    return True


@dataclass(frozen=True)
class ReadAccess:
    enabled: bool = False
    token_hash: str = ""
    token_hint: str = ""
    token_plain: str = ""
    token_created: float | None = None
    scope: str = "include"
    entities: frozenset[str] = frozenset()
    exclude_presence: bool = True

    @property
    def has_token(self) -> bool:
        return bool(self.token_hash)

    def allows(self, entity_id: str) -> bool:
        return scope_allows(entity_id, self.scope, self.entities, self.exclude_presence)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def load(index: Index) -> ReadAccess:
    scope = index.get_setting(SETTING_SCOPE, "include") or "include"
    try:
        listed = json.loads(index.get_setting(SETTING_ENTITY_LIST, "[]") or "[]")
    except ValueError:
        listed = []
    created = index.get_setting(SETTING_TOKEN_CREATED, "") or ""
    try:
        created_ts = float(created) if created else None
    except ValueError:
        created_ts = None
    return ReadAccess(
        enabled=index.get_setting(SETTING_ENABLED, "0") == "1",
        token_hash=index.get_setting(SETTING_TOKEN_HASH, "") or "",
        token_hint=index.get_setting(SETTING_TOKEN_HINT, "") or "",
        token_plain=index.get_setting(SETTING_TOKEN_PLAIN, "") or "",
        token_created=created_ts,
        scope=scope if scope in SCOPES else "include",
        entities=frozenset(item for item in listed if isinstance(item, str)),
        exclude_presence=index.get_setting(SETTING_EXCLUDE_PRESENCE, "1") != "0",
    )


def matches(access: ReadAccess, presented: str) -> bool:
    """Ob ``presented`` (ohne "Bearer ") der gespeicherte Lese-Token ist, in konstanter Zeit."""
    if not access.has_token or not presented:
        return False
    return hmac.compare_digest(hash_token(presented), access.token_hash)


def lookup(index: Index, presented: str) -> ReadAccess | None:
    """Die Freigabe, wenn ``presented`` der gespeicherte Lese-Token ist, sonst None. Liest zuerst nur den Hash:
    ein falscher Token (der häufige Fall auf dem öffentlichen Port) lädt den Rest der Einstellungen nicht."""
    stored = index.get_setting(SETTING_TOKEN_HASH) or ""
    if not stored or not presented or not hmac.compare_digest(hash_token(presented), stored):
        return None
    return load(index)


def generate(index: Index, now: float | None = None) -> str:
    """Erzeugt einen neuen Lese-Token, ersetzt den alten und gibt den Klartext zurück."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)
    index.set_settings({
        SETTING_TOKEN_HASH: hash_token(token),
        SETTING_TOKEN_HINT: f"{token[:7]}…{token[-2:]}",
        SETTING_TOKEN_PLAIN: token,
        SETTING_TOKEN_CREATED: str(time.time() if now is None else now),
    })
    return token


def remove_token(index: Index) -> None:
    index.set_settings({SETTING_TOKEN_HASH: "", SETTING_TOKEN_HINT: "", SETTING_TOKEN_PLAIN: "", SETTING_TOKEN_CREATED: ""})


def save(index: Index, *, enabled: bool, scope: str, entities: list[str], exclude_presence: bool) -> None:
    if scope not in SCOPES:
        raise ValueError("scope")
    unique = sorted({item for item in entities if item})[:MAX_LIST_ENTITIES]
    index.set_settings({
        SETTING_ENABLED: "1" if enabled else "0",
        SETTING_SCOPE: scope,
        SETTING_ENTITY_LIST: json.dumps(unique),
        SETTING_EXCLUDE_PRESENCE: "1" if exclude_presence else "0",
    })
