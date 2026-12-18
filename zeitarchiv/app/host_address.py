"""Adressen für die Beispiele unter Einstellungen → Verbindung → Lesezugriff (ROADMAP 1.65 Schritt B4).

Die Beispiele zeigen statt eines festen ``homeassistant.local`` die Adressen dieses Systems:

- ``host``: Hostname aus ``GET /host/info`` mit ``.local`` (mDNS), für Skripte im selben Netz.
- ``ip``: IPv4 der Hauptschnittstelle aus ``GET /network/info``, falls ``.local`` im Netz nicht auflöst.
- ``internal``: Hostname dieser App aus ``GET /addons/self/info``. Er gilt nur im internen Docker-Netz von Home
  Assistant und erreicht die App deshalb nur aus einer anderen App auf demselben System (Grafana-App). Von außen ist
  er nicht erreichbar; der erste Plan hatte ihn fälschlich für alle Beispiele vorgesehen.

Die Rolle ``default`` darf alle drei lesen (``/.+/info`` und ``/addons/self/…``). Abgefragt wird einmal, in einem
Hintergrund-Thread beim Start, mit kurzem Timeout; was fehlt, bleibt ``None`` und die Beispiele nehmen
``homeassistant.local``. Das Ergebnis steht einmal je Start als Info-Zeile im Log (``event=example_addresses``),
mit dem Grund für jede fehlende Adresse. Ohne ``SUPERVISOR_TOKEN`` (Testinstanz, Standalone) wird nichts abgefragt.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger(__name__)

SUPERVISOR = "http://supervisor"
TIMEOUT = 3
FALLBACK_HOST = "homeassistant.local"


@dataclass(frozen=True)
class Addresses:
    host: str | None = None
    ip: str | None = None
    internal: str | None = None

    @property
    def lan(self) -> str:
        """Adresse für Skripte und Grafana außerhalb von Home Assistant."""
        return self.host or self.ip or FALLBACK_HOST


_current = Addresses()
_started = threading.Lock()


def _get(path: str, token: str) -> dict:
    request = urllib.request.Request(
        SUPERVISOR + path,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "Zeitarchiv/Address"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        data = json.loads(response.read()).get("data")
    return data if isinstance(data, dict) else {}


def _host(info: dict) -> str | None:
    name = str(info.get("hostname") or "").strip().lower()
    if not name or not all(part and part.replace("-", "").isalnum() for part in name.split(".")):
        return None
    return name if name.endswith(".local") else f"{name}.local"


def _ip(info: dict) -> str | None:
    """Erste IPv4 der Hauptschnittstelle (``primary``), ohne Präfixlänge."""
    interfaces = [item for item in info.get("interfaces") or [] if isinstance(item, dict)]
    interfaces.sort(key=lambda item: not item.get("primary"))
    for interface in interfaces:
        for address in (interface.get("ipv4") or {}).get("address") or []:
            ip = str(address).split("/", 1)[0]
            if ip.count(".") == 3 and not ip.startswith("127."):
                return ip
    return None


def _internal(info: dict) -> str | None:
    name = str(info.get("hostname") or "").strip().lower()
    return name if name and name.replace("-", "").replace("_", "").isalnum() else None


def _reason(exc: Exception) -> str:
    """Kurzer Grund für das Log, ohne Antworttext: ``HTTP 403`` oder der Name der Ausnahme."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    return type(exc).__name__


def _read(path: str, token: str, parse, problems: list[str]) -> str | None:
    try:
        value = parse(_get(path, token))
    except Exception as exc:  # Netzwerk, HTTP (auch 403 bei fehlender Rolle), JSON: das Beispiel nimmt den Platzhalter
        problems.append(f"{path}:{_reason(exc)}")
        return None
    if value is None:
        problems.append(f"{path}:leer")
    return value


def _load(token: str) -> None:
    global _current
    problems: list[str] = []
    _current = Addresses(
        host=_read("/host/info", token, _host, problems),
        ip=_read("/network/info", token, _ip, problems),
        internal=_read("/addons/self/info", token, _internal, problems),
    )
    # Einmal je Start auf Info-Stufe: Nur so sieht man ohne Debug-Log, warum die Beispiele den Platzhalter zeigen.
    logger.info(
        "Adressen für die API-Beispiele · event=example_addresses host=%s ip=%s internal=%s problems=%s",
        _current.host or "-", _current.ip or "-", _current.internal or "-", ",".join(problems) or "-",
    )


def start() -> None:
    """Einmal je Prozess im Hintergrund abfragen; ohne Supervisor nichts tun."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token or not _started.acquire(blocking=False):
        return
    threading.Thread(target=_load, args=(token,), name="zeitarchiv-address", daemon=True).start()


def current() -> Addresses:
    return _current
