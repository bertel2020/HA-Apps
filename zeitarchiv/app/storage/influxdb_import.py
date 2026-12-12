"""InfluxDB-Rohdaten importieren (einmaliger Backfill, InfluxDB 1.x): liest die
von der Home-Assistant-Integration ``influxdb`` (``api_version: 1``)
geschriebene Historie über die InfluxQL-HTTP-API (``/query``) ein — Pendant zu
vm_import.py für ein eigenständiges InfluxDB.

Datenlage (gegen eine echte InfluxDB 1.8 geprüft, nicht nur der Doku
entnommen): Die Integration legt je Zustandswechsel einen Punkt an.

- Measurement: ``override_measurement`` → ``measurement_attr`` (Standard: die
  Einheit, z. B. ``W``, ``%``) → ``default_measurement`` → volle Entity-ID. Eine
  Entität kann deshalb in MEHREREN Measurements liegen (Einheitenwechsel), und
  es gibt keine Abfrage "alle Measurements durchsuchen" — der Regex-``FROM /.*/``
  ersetzt sie.
- Tags: ``domain`` und ``entity_id``; ``entity_id`` enthält nur den
  Objektteil OHNE Domain (``sensor.wohnzimmer_temperatur`` →
  ``domain=sensor``, ``entity_id=wohnzimmer_temperatur``). Alle weiteren Tags
  (``friendly_name`` mit ``tags_attributes``, ``source`` …) sind für die
  Zuordnung belanglos: wird eine Entität umbenannt, entsteht eine neue Serie
  mit demselben ``domain``/``entity_id`` — hier wird deshalb nie nach Serie
  getrennt, sondern nach Zeitstempel zu einer Zeitreihe zusammengeführt.
- Felder: Zahl → ``value``; Schalterzustände (on/off, open/closed …) →
  ``value`` 1/0 UND ``state`` (Text); sonstiger Text → nur ``state``.
  ``unknown``/``unavailable`` werden gar nicht erst geschrieben.

Zustands-Entitäten (Typ "state") werden über das Textfeld ``state`` und den
Zustandsindex abgebildet (``ha_import.state_mapper_for()``), alle anderen über
das Zahlenfeld ``value``.

Abruf: ``chunked=true`` liefert die Antwort in Teilen (``chunk_size`` Punkte
je Zeile) und wird zeilenweise gelesen — gemessen 3 Mio Punkte in 1,9 s statt
10,4 s mit ``LIMIT``/``OFFSET``. Zusätzlich wird in Zeitfenstern abgefragt,
damit auch eine mehrjährige Historie nie als eine einzige Abfrage läuft.

Große Entitäten: Statt eine Historie mit mehr als ``max_rows`` Punkten
abzuweisen, wird sie in Abschnitte geteilt (``plan_sections``): vorab zählt
``fetch_monthly_counts`` die Punkte je Tag, daraus werden ganze lokale Monate
zu Abschnitten von etwa ``SECTION_TARGET_ROWS`` Punkten gepackt. Die Grenzen
liegen zwingend an Monatsanfängen in der lokalen Zeit: der generische Importkern
überspringt einen Monat, für den es schon eine Archivdatei gibt, ein
Abschnittsende mitten im Monat würde den Rest dieses Monats also still
verwerfen. ``max_rows`` gilt dadurch je Abschnitt, als harte Sicherung für den
Arbeitsspeicher.

Gibt wie vm_import.py bereits geparste (ts, value)-Zeilen zurück, die
unverändert an symcon_import.py::plan_import_rows()/import_rows()
weitergereicht werden; die Ergebnistypen sind die aus ha_import.py.

InfluxDB 2.x ist hier NICHT abgedeckt (Token statt Benutzer/Passwort, Zugriff
über ein DBRP-Mapping) — die Abfrageschicht wäre dieselbe."""

from __future__ import annotations

import base64
import json
import logging
import math
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..i18n import tr
from ..limits import MAX_IMPORT_ROWS_PER_ENTITY
from .ha_import import EntityAvailability, HistoryFetchResult

# Wie vm_import.py: nur DEBUG, Fehler meldet die aufrufende Route.
logger = logging.getLogger(__name__)

# Hostname des Community-Add-ons (Slug mit Bindestrich); der Repo-Hash ist
# installationsabhängig und nicht geprüft, deshalb muss die Adresse
# überschreibbar sein.
DEFAULT_BASE_URL = "http://a0d7b954-influxdb:8086"
DEFAULT_DATABASE = "homeassistant"
REQUEST_TIMEOUT = 60
# Ein Jahr je Abfrage: das Fenster ist nicht der Engpass (siehe Docstring), es
# begrenzt nur, wie viel eine einzelne Abfrage durchsuchen muss.
HISTORY_CHUNK = timedelta(days=365)
# Punkte je Antwortzeile bei chunked=true (InfluxDB-Standard ist 10 000).
CHUNK_SIZE = 20_000
# Verfügbarkeit: so viele Entitäten je Abfrage (Regex auf den Tag entity_id).
ENTITY_BATCH_SIZE = 40

# Zielgröße eines Abschnitts in Punkten. Die harte Grenze je Abschnitt bleibt
# MAX_IMPORT_ROWS_PER_ENTITY; der Abstand fängt ab, dass die Tageszählung in UTC
# an den lokalen Monatsgrenzen um Stunden danebenliegt. Gemessen an einem echten
# Bestand (Raspberry Pi 4): Quartale mit rund 1,8 Mio Punkten brauchten 3 bis 6
# Minuten und liefen sauber durch.
SECTION_TARGET_ROWS = 2_000_000

# Auswahlwert "alle Retention Policies" (Formularwert; leer = Standard des Servers).
ALL_POLICIES = "*"

VALUE_FIELD = "value"
STATE_FIELD = "state"
# Zahlenfelder in Lesereihenfolge: ``value`` schreibt die HA-Integration; die
# beiden anderen entstehen, wenn eine Continuous Query in eine weitere
# Retention Policy verdichtet (``SELECT mean(value) AS mean_value`` bzw. ohne
# Alias ``mean``). Trägt ein Punkt mehrere davon, gilt das erste.
VALUE_FIELDS = (VALUE_FIELD, "mean_value", "mean")


def _fields(state: bool) -> tuple[str, ...]:
    return (STATE_FIELD,) if state else VALUE_FIELDS


def _count_sum(row: list) -> int:
    """Summe der count()-Spalten einer Zeile (je Feld eine, ``null`` wo das
    Feld im Measurement fehlt)."""
    return sum(int(n) for n in row[1:] if isinstance(n, (int, float)) and not isinstance(n, bool))


class InfluxApiError(RuntimeError):
    """InfluxDB nicht erreichbar oder die Anfrage schlägt fehl."""


class ImportCancelled(Exception):  # noqa: N818 — Abbruch durch den Nutzer, kein Fehler
    """Der Nutzer hat den Import abgebrochen (siehe ``should_cancel``)."""


def normalize_base_url(base_url: str | None) -> str:
    url = (base_url or "").strip() or DEFAULT_BASE_URL
    if "://" not in url:
        url = "http://" + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise InfluxApiError(tr("Ungültige InfluxDB-Adresse"))
    return url.rstrip("/")


def split_entity_id(entity_id: str) -> tuple[str, str]:
    """``sensor.foo`` → (``sensor``, ``foo``): Domain und Objektteil stehen in
    InfluxDB in zwei getrennten Tags."""
    domain, _, object_id = entity_id.partition(".")
    if not domain or not object_id:
        raise ValueError(tr("Ungültige Entitäts-ID: {entity_id}", entity_id=entity_id))
    return domain, object_id


def _quote(value: str) -> str:
    """Zeichenkette als InfluxQL-Literal in einfachen Anführungszeichen."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _regex_escape(value: str) -> str:
    # Nur für das /…/-Literal von InfluxQL: Schrägstrich und Regex-Zeichen.
    return re.sub(r"([\\/.^$*+?()\[\]{}|])", r"\\\1", value)


def _ident(value: str) -> str:
    """Bezeichner (Datenbank, Retention Policy) in doppelten Anführungszeichen."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass(frozen=True)
class RetentionPolicy:
    name: str
    duration: str  # "0s" = unbegrenzt
    default: bool


def _request(
    base_url: str,
    database: str,
    query: str,
    auth: tuple[str, str] | None,
    extra: dict[str, str] | None = None,
) -> urllib.request.Request:
    """GET /query — Zugangsdaten nie in der URL, nur als Authorization-Header."""
    params = {"db": database, "q": query, "epoch": "ms"}
    if extra:
        params.update(extra)
    url = normalize_base_url(base_url) + "/query?" + urllib.parse.urlencode(params)
    headers = {"Accept": "application/json", "User-Agent": "Zeitarchiv/InfluxImport"}
    if auth and (auth[0] or auth[1]):
        raw = f"{auth[0]}:{auth[1]}".encode()
        headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
    return urllib.request.Request(url, headers=headers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Folgt keiner Weiterleitung: urllib schickt den Authorization-Header sonst
    auch an den neuen Host mit, und die Zugangsdaten gehören nur zur
    eingegebenen Adresse."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _opener(verify_tls: bool) -> urllib.request.OpenerDirector:
    if verify_tls:
        return urllib.request.build_opener(_NoRedirect)
    # Selbstsigniertes Zertifikat (typisch bei einer eigenen InfluxDB): nur auf
    # ausdrücklichen Wunsch ungeprüft, siehe Schalter in der Oberfläche.
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))


def _error_for(exc: urllib.error.HTTPError) -> InfluxApiError:
    try:
        detail = exc.read().decode("utf-8", errors="replace").strip()[:200]
    except OSError:
        detail = ""
    if exc.code == 401:
        return InfluxApiError(tr("InfluxDB lehnt die Zugangsdaten ab (Benutzer oder Passwort falsch)"))
    return InfluxApiError(
        tr("InfluxDB antwortete mit Fehler {code}", code=exc.code) + (f": {detail}" if detail else "")
    )


def _open_lines(request: urllib.request.Request, verify_tls: bool = True) -> Iterator[bytes]:
    """Antwort zeilenweise: bei chunked=true ist jede Zeile ein eigenes
    JSON-Dokument, sonst steht die ganze Antwort in einer Zeile. Nie den
    Authorization-Header loggen."""
    logger.debug("InfluxDB-Anfrage · %s", request.selector.split("?", 1)[0])
    try:
        with _opener(verify_tls).open(request, timeout=REQUEST_TIMEOUT) as response:
            yield from response
    except urllib.error.HTTPError as exc:
        # Vor URLError prüfen (Unterklasse), sonst ginge der Statuscode verloren.
        raise _error_for(exc) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise InfluxApiError(
            tr("InfluxDB nicht erreichbar: {v}", v=exc.reason if isinstance(exc, urllib.error.URLError) else exc)
        ) from exc


def _results(lines: Iterator[bytes]) -> Iterator[dict]:
    """Die ``results``-Einträge aller Antwortzeilen; Fehler von InfluxDB
    (häufig mit Status 200 ausgeliefert) werden zu InfluxApiError."""
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except ValueError as exc:
            raise InfluxApiError(tr("InfluxDB lieferte keine gültige Antwort")) from exc
        if not isinstance(payload, dict):
            raise InfluxApiError(tr("InfluxDB lieferte keine gültige Antwort"))
        if payload.get("error"):
            raise InfluxApiError(_explain(str(payload["error"])))
        for result in payload.get("results") or []:
            if isinstance(result, dict) and result.get("error"):
                raise InfluxApiError(_explain(str(result["error"])))
            yield result


def _explain(message: str) -> str:
    if "database not found" in message.lower():
        return tr("Die Datenbank wurde in InfluxDB nicht gefunden. Bitte den Namen prüfen: {message}", message=message)
    return tr("InfluxDB meldet: {message}", message=message[:200])


def fetch_retention_policies(
    base_url: str | None,
    database: str,
    auth: tuple[str, str] | None,
    verify_tls: bool = True,
) -> list[RetentionPolicy]:
    """Retention Policies der Datenbank (``SHOW RETENTION POLICIES``). Eine
    Abfrage ohne Angabe liest nur die Standard-Policy; weitere (z. B. eine
    unbegrenzte für Langzeitwerte) sind nur über ``FROM "policy"./.*/``
    erreichbar."""
    request = _request(base_url or DEFAULT_BASE_URL, database, f"SHOW RETENTION POLICIES ON {_ident(database)}", auth)
    policies: list[RetentionPolicy] = []
    for result in _results(_open_lines(request, verify_tls)):
        for series in result.get("series") or []:
            columns = series.get("columns") or []
            try:
                name_at, duration_at, default_at = (columns.index(c) for c in ("name", "duration", "default"))
            except ValueError:
                continue
            for row in series.get("values") or []:
                if isinstance(row, list) and len(row) > max(name_at, duration_at, default_at) and isinstance(row[name_at], str):
                    policies.append(RetentionPolicy(row[name_at], str(row[duration_at]), bool(row[default_at])))
    return policies


def _from_clause(
    retention_policy: str | None,
    base_url: str | None,
    database: str | None,
    auth: tuple[str, str] | None,
    verify_tls: bool,
) -> str:
    """FROM-Quelle der Abfragen: ohne Angabe wie bisher ``/.*/`` (Standard-Policy
    des Servers), mit Namen ``"policy"./.*/``, mit ``ALL_POLICIES`` alle
    Policies der Datenbank. Gleiche Zeitstempel aus mehreren Policies
    kollabieren beim Abruf auf den ersten Punkt (siehe fetch_history_rows)."""
    if not retention_policy:
        return "/.*/"
    if retention_policy == ALL_POLICIES:
        names = [p.name for p in fetch_retention_policies(base_url, database or DEFAULT_DATABASE, auth, verify_tls)]
        if len(names) > 1:
            return ", ".join(f"{_ident(name)}./.*/" for name in names)
        return "/.*/"
    return f"{_ident(retention_policy)}./.*/"


def check_connection(
    base_url: str | None,
    database: str,
    auth: tuple[str, str] | None,
    verify_tls: bool = True,
) -> tuple[str, list[str]]:
    """Verbindungstest ohne Import. Liefert (Version, Domains mit Daten); die
    Version ist leer, wenn der Server sie nicht verrät (z. B. hinter einem
    Proxy). ``/ping`` braucht keine Anmeldung, die eigentliche Abfrage prüft
    dann Zugangsdaten und Datenbank. Eine InfluxDB 2.x meldet sich schon im
    Ping mit ``v2…`` und wird hier abgewiesen, statt später mit einem
    unverständlichen Fehler zu scheitern. Ein Treffer-loser Tag ``domain``
    heißt: die Datenbank existiert, stammt aber nicht von der HA-Integration."""
    version = ""
    ping = urllib.request.Request(
        normalize_base_url(base_url) + "/ping", headers={"User-Agent": "Zeitarchiv/InfluxImport"}
    )
    try:
        with _opener(verify_tls).open(ping, timeout=REQUEST_TIMEOUT) as response:
            version = (response.headers.get("X-Influxdb-Version") or "").strip()
    except urllib.error.HTTPError:
        pass  # Ping verlangt Anmeldung oder fehlt hinter einem Proxy: Version bleibt leer
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise InfluxApiError(
            tr("InfluxDB nicht erreichbar: {v}", v=exc.reason if isinstance(exc, urllib.error.URLError) else exc)
        ) from exc
    if version.lstrip("vV").startswith(("2", "3")):
        raise InfluxApiError(tr("InfluxDB {version} erkannt: Unterstützt wird nur InfluxDB 1.x", version=version))
    request = _request(base_url or DEFAULT_BASE_URL, database, 'SHOW TAG VALUES WITH KEY = "domain"', auth)
    domains: set[str] = set()
    for result in _results(_open_lines(request, verify_tls)):
        for series in result.get("series") or []:
            for row in series.get("values") or []:
                if isinstance(row, list) and len(row) > 1 and isinstance(row[1], str):
                    domains.add(row[1])
    if not domains:
        raise InfluxApiError(
            tr("Datenbank erreichbar, enthält aber keine Daten der Home-Assistant-Integration (Tag „domain“ fehlt)")
        )
    return version, sorted(domains)


def _clean_value(value: object) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    value = float(value)
    return round(value, 3) if math.isfinite(value) else None


def _entity_filter(entity_id: str) -> str:
    """Filter auf Domain und Objektteil. Ein fehlender Tag ``domain`` gilt als
    Treffer: Continuous Queries mit ``GROUP BY time(…), entity_id`` (statt
    ``*``) schreiben nur ``entity_id`` weiter; InfluxDB vergleicht einen
    fehlenden Tag als leeren Text. Die HA-Integration selbst setzt ``domain``
    immer, in der Rohhistorie ändert sich dadurch nichts."""
    domain, object_id = split_entity_id(entity_id)
    return f'("domain" = {_quote(domain)} OR "domain" = \'\') AND "entity_id" = {_quote(object_id)}'


DAY_MS = 86_400_000


def _policy_sources(
    retention_policy: str | None,
    base_url: str | None,
    database: str | None,
    auth: tuple[str, str] | None,
    verify_tls: bool,
) -> tuple[list[str], list[str]]:
    """(Quellen mit Rohdaten, Quellen mit verdichteten Daten). Die zweite
    Liste gibt es nur bei ``ALL_POLICIES``, wenn genau eine Policy Standard
    ist: dorthin schreibt die HA-Integration, alle anderen füllt in der Regel
    eine Continuous Query mit Mittel- oder Tageswerten. Diese werden je
    Entität nur VOR dem ersten Rohpunkt gelesen (siehe ``_first_raw``) — im
    Überlappungsbereich würden sich Tageswerte (Tagesendstand auf 00:00) mit
    den Rohwerten desselben Tages abwechseln, ein Zähler liefe im Zickzack."""
    if retention_policy == ALL_POLICIES:
        policies = fetch_retention_policies(base_url, database or DEFAULT_DATABASE, auth, verify_tls)
        if len(policies) > 1:
            defaults = [p for p in policies if p.default]
            if len(defaults) == 1:
                return (
                    [f"{_ident(defaults[0].name)}./.*/"],
                    [f"{_ident(p.name)}./.*/" for p in policies if not p.default],
                )
            return [", ".join(f"{_ident(p.name)}./.*/" for p in policies)], []
        return ["/.*/"], []
    return [_from_clause(retention_policy, base_url, database, auth, verify_tls)], []


def _first_raw(
    sources: list[str],
    entity_id: str,
    fields: tuple[str, ...],
    base_url: str | None,
    database: str | None,
    auth: tuple[str, str] | None,
    verify_tls: bool,
) -> datetime | None:
    """Zeitpunkt des ersten Rohpunkts der Entität (über die ganze Historie,
    nicht nur das Abrufsfenster: bei geteilter Historie muss jeder Abschnitt
    dieselbe Grenze sehen). ``None``: keine Rohdaten, verdichtete Daten
    gelten dann überall."""
    query = "; ".join(
        f"SELECT first({_ident(f)}) FROM {source} WHERE {_entity_filter(entity_id)}"
        for source in sources for f in fields
    )
    request = _request(base_url or DEFAULT_BASE_URL, database or DEFAULT_DATABASE, query, auth)
    first: float | None = None
    for res in _results(_open_lines(request, verify_tls)):
        for series in res.get("series") or []:
            for row in series.get("values") or []:
                try:
                    stamp = float(row[0])
                except (IndexError, TypeError, ValueError):
                    continue
                first = stamp if first is None else min(first, stamp)
    return None if first is None else datetime.fromtimestamp(first / 1000.0, timezone.utc)


def _is_daily_series(stamps: list[int]) -> bool:
    """Tageswerte einer Continuous Query (``GROUP BY time(1d)``): InfluxDB
    stempelt jeden Wert auf den Beginn seines UTC-Tags. Rohpunkte der
    HA-Integration liegen praktisch nie alle millisekundengenau auf
    Mitternacht; verlangt werden mindestens zwei Punkte."""
    return len(stamps) >= 2 and all(stamp % DAY_MS == 0 for stamp in stamps)


def fetch_history_rows(
    entity_id: str,
    start: datetime,
    end: datetime,
    base_url: str | None = None,
    database: str | None = None,
    auth: tuple[str, str] | None = None,
    verify_tls: bool = True,
    state_mapper: Callable[[str, float], float | None] | None = None,
    max_rows: int = MAX_IMPORT_ROWS_PER_ENTITY,
    should_cancel: Callable[[], bool] | None = None,
    retention_policy: str | None = None,
    counter: bool = False,
) -> HistoryFetchResult:
    """Liest die Rohpunkte einer Entität zeitfensterweise über GET /query.
    Mehrere Serien und Measurements derselben Entität (Umbenennung,
    Einheitenwechsel, siehe Moduldocstring) werden nach Zeitstempel
    zusammengeführt; gleichzeitige Punkte kollabieren auf den ersten, damit
    der generische Importkern strikt aufsteigende Zeitstempel bekommt.

    Mit ``state_mapper`` (Zustands-Entität) wird das Textfeld ``state``
    gelesen, sonst das Zahlenfeld ``value``. ``max_rows`` gilt für diesen
    Aufruf (bei geteilter Historie je Abschnitt); ``should_cancel`` wird je
    Antwortzeile geprüft und beendet den Abruf mit ``ImportCancelled``.

    ``counter``: Tageswerte (siehe ``_is_daily_series``) tragen bei einem
    Zähler den Stand vom Tagesende (``last()``/``max()``), aber den Stempel
    des Tagesbeginns — sie werden auf 23:59:59 UTC desselben Tages gelegt,
    sonst rechnete Zeitarchiv jede Tagesmenge dem Vortag zu. Damit ein
    verschobener Punkt an einer Abschnittsgrenze nicht verloren geht, wird
    dafür ab einem Tag vor ``start`` gelesen und danach auf ``[start, end)``
    gekürzt."""
    fields = _fields(state_mapper is not None)
    result = HistoryFetchResult()
    where = _entity_filter(entity_id)
    raw_sources, condensed_sources = _policy_sources(retention_policy, base_url, database, auth, verify_tls)
    cutoff = end
    if condensed_sources:
        first_raw = _first_raw(raw_sources, entity_id, fields, base_url, database, auth, verify_tls)
        if first_raw is not None:
            cutoff = min(end, first_raw)
    shift = counter and state_mapper is None
    query_start = start - timedelta(days=1) if shift else start
    # Je Quelle und Measurement erst sammeln: ob eine Serie aus Tageswerten
    # besteht, lässt sich nur an all ihren Punkten erkennen.
    collected: list[tuple[list[tuple[int, object]], datetime]] = []
    # Sicherung für den Arbeitsspeicher schon beim Sammeln (gleiche Zeitstempel
    # aus mehreren Policies zählen einmal, wie im Ergebnis).
    # Beim Verschieben wird ein Tag vor ``start`` mitgelesen und erst danach
    # gekürzt; die genaue Grenze prüft dann das Ergebnis.
    stamps_seen: set = set()
    collect_limit = 2 * max_rows if shift else max_rows

    def too_many() -> ValueError:
        return ValueError(
            tr("InfluxDB-Historie enthält mehr als {limit} Datenpunkte", limit=f"{max_rows:,}".replace(",", "."))
        )

    def collect(source: str, until: datetime) -> None:
        by_series: dict[str, list[tuple[int, object]]] = {}
        window_start = query_start
        while window_start < until:
            window_end = min(window_start + HISTORY_CHUNK, until)
            query = (
                f"SELECT {', '.join(_ident(f) for f in fields)} FROM {source} WHERE {where} "
                f"AND time >= {int(window_start.timestamp() * 1000)}ms "
                f"AND time < {int(window_end.timestamp() * 1000)}ms"
            )
            request = _request(
                base_url or DEFAULT_BASE_URL, database or DEFAULT_DATABASE, query, auth,
                {"chunked": "true", "chunk_size": str(CHUNK_SIZE)},
            )
            for res in _results(_open_lines(request, verify_tls)):
                if should_cancel is not None and should_cancel():
                    raise ImportCancelled
                for series in res.get("series") or []:
                    name = series.get("name")
                    name = name if isinstance(name, str) else ""
                    if name and name not in result.source_units:
                        result.source_units.append(name)
                    columns = series.get("columns") or []
                    positions = [columns.index(f) for f in fields if f in columns]
                    rows = by_series.setdefault(name, [])
                    for row in series.get("values") or []:
                        if not isinstance(row, list) or not row:
                            continue
                        raw = next((row[i] for i in positions if i < len(row) and row[i] is not None), None)
                        rows.append((row[0], raw))
                        if raw is not None:
                            stamps_seen.add(row[0])
                            if len(stamps_seen) > collect_limit:
                                raise too_many()
            window_start = window_end
        for rows in by_series.values():
            if shift and _is_daily_series([stamp for stamp, _ in rows if isinstance(stamp, int)]):
                rows = [(stamp + DAY_MS - 1000, raw) for stamp, raw in rows]
            collected.append((rows, until))

    for source in raw_sources:
        collect(source, end)
    if cutoff > query_start:
        for source in condensed_sources:
            collect(source, cutoff)

    points: dict[float, float] = {}
    low = start.timestamp() * 1000
    for rows, until in collected:
        high = until.timestamp() * 1000
        for stamp, raw in rows:
            if shift and not (isinstance(stamp, (int, float)) and low <= stamp < high):
                continue  # Vortag nur für die Verschiebung gelesen, oder nach dem Verschieben draußen
            ts = stamp / 1000.0
            if state_mapper is not None:
                value = state_mapper(raw, ts) if isinstance(raw, str) else None
            else:
                value = _clean_value(raw)
            if value is None:
                result.skipped += 1
                result.discarded.append({"reason": tr("Wert ist nicht importierbar"), "timestamp_ms": stamp})
                continue
            if ts in points:
                result.discarded.append(
                    {"reason": tr("Zeitstempel ist doppelt oder nicht aufsteigend"), "timestamp_ms": stamp}
                )
                continue
            points[ts] = value
            if len(points) > max_rows:
                raise too_many()
    result.rows = sorted(points.items())
    return result


def fetch_monthly_counts(
    entity_id: str,
    start: datetime,
    end: datetime,
    tz: ZoneInfo,
    base_url: str | None = None,
    database: str | None = None,
    auth: tuple[str, str] | None = None,
    verify_tls: bool = True,
    state: bool = False,
    retention_policy: str | None = None,
) -> dict[tuple[int, int], int]:
    """Punkte je lokalem Monat im Fenster ``[start, end)``, über alle Serien und
    Measurements der Entität. Gezählt wird je UTC-Tag (``GROUP BY time(1d)``)
    und danach dem lokalen Monat des Tagesbeginns zugeschlagen — an den
    Monatsgrenzen kann ein Tag um die Zeitzonenverschiebung danebenliegen, das
    ist für die Abschnittsgröße unerheblich. Tage ohne Punkte fehlen
    (``fill(none)``). Antworten außerhalb des Fensters werden verworfen."""
    fields = _fields(state)
    counts = ", ".join(f"count({_ident(f)})" for f in fields)
    raw_sources, condensed_sources = _policy_sources(retention_policy, base_url, database, auth, verify_tls)
    cutoff = end
    if condensed_sources:
        first_raw = _first_raw(raw_sources, entity_id, fields, base_url, database, auth, verify_tls)
        if first_raw is not None:
            cutoff = min(end, first_raw)
    # Verdichtete Policies nur bis zum ersten Rohpunkt, wie in fetch_history_rows.
    plan = [(source, end) for source in raw_sources] + [(source, cutoff) for source in condensed_sources]
    low = start.timestamp() * 1000
    months: dict[tuple[int, int], int] = {}
    for source, until in plan:
        if until <= start:
            continue
        query = (
            f"SELECT {counts} FROM {source} WHERE {_entity_filter(entity_id)} "
            f"AND time >= {int(start.timestamp() * 1000)}ms AND time < {int(until.timestamp() * 1000)}ms "
            "GROUP BY time(1d) fill(none)"
        )
        request = _request(base_url or DEFAULT_BASE_URL, database or DEFAULT_DATABASE, query, auth)
        high = until.timestamp() * 1000
        for res in _results(_open_lines(request, verify_tls)):
            for series in res.get("series") or []:
                for row in series.get("values") or []:
                    try:
                        stamp, number = float(row[0]), _count_sum(row)
                    except (IndexError, TypeError, ValueError):
                        continue
                    if number <= 0 or not low <= stamp < high:
                        continue
                    local = datetime.fromtimestamp(stamp / 1000.0, tz)
                    key = (local.year, local.month)
                    months[key] = months.get(key, 0) + number
    return months


def plan_sections(
    months: dict[tuple[int, int], int],
    start: datetime,
    end: datetime,
    tz: ZoneInfo,
    target_rows: int | None = None,
) -> list[tuple[datetime, datetime]]:
    """Teilt ``[start, end)`` in aufeinanderfolgende Abschnitte.

    Ganze lokale Monate werden aufsteigend zusammengepackt, bis ein weiterer
    Monat ``target_rows`` überschritten hätte; ein einzelner Monat bleibt immer
    ganz. Abschnittsgrenzen sind lokale Monatsanfänge (siehe Moduldocstring),
    der erste Abschnitt beginnt bei ``start``, der letzte endet bei ``end``;
    das Ende eines Abschnitts ist der Anfang des nächsten, es gibt weder Lücken
    noch Überschneidungen. Ohne Zählung (oder bis ``target_rows``) ist es genau
    ein Abschnitt."""
    target_rows = target_rows or SECTION_TARGET_ROWS
    boundaries: list[datetime] = []
    running = 0
    for year, month in sorted(months):
        count = months[(year, month)]
        if running and running + count > target_rows:
            boundary = datetime(year, month, 1, tzinfo=tz)
            if start < boundary < end:
                boundaries.append(boundary)
                running = 0
        running += count
    edges = [start, *boundaries, end]
    return list(zip(edges[:-1], edges[1:], strict=True))


def fetch_availability(
    entity_ids: list[str],
    start: datetime,
    end: datetime,
    base_url: str | None = None,
    database: str | None = None,
    auth: tuple[str, str] | None = None,
    verify_tls: bool = True,
    state_entity_ids: set[str] | None = None,
    retention_policy: str | None = None,
) -> dict[str, EntityAvailability]:
    """Verfügbarkeits-Vorschau für die Auswahltabelle: je Batch drei
    Abfragen (Anzahl, erster, letzter Zeitpunkt über das gesamte Fenster)
    statt eines Abrufs je Entität. Anzahl und Zeitpunkte stehen in getrennten
    Abfragen, weil InfluxDB bei count() zusammen mit first()/last() den
    Zeitstempel verwirft (immer 0). Serien und Measurements derselben Entität
    werden zusammengefasst (Summe bzw. frühester/spätester Punkt).
    ``state_entity_ids`` nennt die Zustands-Entitäten, deren Zeitreihe im
    Textfeld ``state`` liegt.

    Zahlen-Entitäten werden über alle ``VALUE_FIELDS`` gezählt; first()/last()
    sind Selektoren und vertragen kein zweites Feld in derselben Abfrage (der
    Zeitstempel wäre wieder 0), deshalb je Feld eine eigene Anweisung in
    derselben Anfrage. Serien ohne Tag ``domain`` (verdichtete Daten, siehe
    ``_entity_filter``) werden über den Objektteil zugeordnet, aber nur, wenn
    er in der Auswahl eindeutig ist."""
    state_entity_ids = state_entity_ids or set()
    source = _from_clause(retention_policy, base_url, database, auth, verify_tls)
    result = {eid: EntityAvailability(eid) for eid in entity_ids}
    time_clause = (
        f"time >= {int(start.timestamp() * 1000)}ms AND time < {int(end.timestamp() * 1000)}ms"
    )
    for fields, ids in (
        (_fields(False), [e for e in entity_ids if e not in state_entity_ids]),
        (_fields(True), [e for e in entity_ids if e in state_entity_ids]),
    ):
        for batch_start in range(0, len(ids), ENTITY_BATCH_SIZE):
            batch = ids[batch_start : batch_start + ENTITY_BATCH_SIZE]
            wanted: dict[tuple[str, str], str] = {}
            by_object: dict[str, list[str]] = {}
            for eid in batch:
                domain, object_id = split_entity_id(eid)
                wanted[(domain, object_id)] = eid
                by_object.setdefault(object_id, []).append(eid)
            domains = "|".join(sorted({_regex_escape(d) for d, _ in wanted}))
            objects = "|".join(sorted({_regex_escape(o) for _, o in wanted}))
            # Leere Alternative: Serien ohne Tag "domain" (siehe _entity_filter).
            where = f'"domain" =~ /^({domains}|)$/ AND "entity_id" =~ /^({objects})$/ AND {time_clause}'
            group = 'GROUP BY "domain", "entity_id"'
            counts = ", ".join(f"count({_ident(f)})" for f in fields)
            queries = {
                "count": f"SELECT {counts} FROM {source} WHERE {where} {group}",
                **{
                    key: "; ".join(f"SELECT {key}({_ident(f)}) FROM {source} WHERE {where} {group}" for f in fields)
                    for key in ("first", "last")
                },
            }
            found: dict[str, dict[str, float]] = {}
            for key, query in queries.items():
                request = _request(base_url or DEFAULT_BASE_URL, database or DEFAULT_DATABASE, query, auth)
                for res in _results(_open_lines(request, verify_tls)):
                    for series in res.get("series") or []:
                        tags = series.get("tags") or {}
                        if tags.get("domain"):
                            eid = wanted.get((tags.get("domain"), tags.get("entity_id")))
                        else:
                            matches = by_object.get(tags.get("entity_id") or "", [])
                            eid = matches[0] if len(matches) == 1 else None
                        if eid is None:
                            continue  # Domain und Objektteil passen nur einzeln zur Auswahl
                        for row in series.get("values") or []:
                            try:
                                # count: Spalte 1 ist die Anzahl (Zeit immer 0);
                                # first/last: Spalte 0 ist der Zeitpunkt des
                                # Punkts, Spalte 1 sein Wert (bei state ein Text).
                                stamp = float(row[0])
                                number = float(_count_sum(row)) if key == "count" else 0.0
                            except (IndexError, TypeError, ValueError):
                                continue
                            entry = found.setdefault(eid, {})
                            if key == "count":
                                entry["count"] = entry.get("count", 0.0) + number
                            elif key == "first":
                                entry["first"] = min(entry.get("first", math.inf), stamp / 1000.0)
                            else:
                                entry["last"] = max(entry.get("last", -math.inf), stamp / 1000.0)
            for eid in batch:
                data = found.get(eid)
                if not data or not data.get("count"):
                    continue
                avail = result[eid]
                avail.count = int(data["count"])
                avail.first_ts = data.get("first")
                avail.last_ts = data.get("last")
    return result
