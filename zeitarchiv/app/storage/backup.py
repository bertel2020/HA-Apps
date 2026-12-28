"""Backup: exportiert den kompletten Datenbestand (Index + Archiv + Rollups +
Hot Buffer + Import-Reports) als eine herunterladbare ZIP-Datei — zusätzlich zu, nicht statt
der automatischen Snapshots des Home-Assistant-Supervisors (die /data ohnehin
mit erfassen, siehe Konzept "Backups"). Sinnvoll für eine explizite, portable
Kopie: Umzug auf eine neue HA-Instanz, Restore-Test, oder wenn
Supervisor-Snapshots nicht genutzt werden.

Bewusst NICHT im Backup enthalten: symcon_import/ und csv_import/ (temporäre
Einlese-Ordner für laufende Importe — potenziell groß, jederzeit neu
hochladbar, kein Teil des eigentlichen Archivs) sowie server.log (reine
Diagnose, kein Datenbestand).

Kein zusätzliches Komprimieren der Parquet-Dateien im ZIP (ZIP_STORED statt
ZIP_DEFLATED) — sie sind bereits zstd-komprimiert (Konzept Abschnitt 02), ein
zweiter Kompressionslauf kostet nur CPU-Zeit für kaum messbaren Größengewinn.
"""

from __future__ import annotations

from ..i18n import tr

import sqlite3
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import zip_guard
from .atomic import replace_durably
from .coordinator import StorageCoordinator
from .paths import entity_dir, storage_area_dir, validate_entity_id
from ..limits import (
    MAX_ZIP_COMPRESSION_RATIO,
    MAX_ZIP_MEMBERS,
    MAX_ZIP_UNCOMPRESSED_BYTES,
)

# Diese Top-Level-Einträge unter DATA_DIR gehören zum eigentlichen Datenbestand
# — alles andere (symcon_import/, csv_import/, server.log, .dev-token, ...)
# bleibt bewusst außen vor (siehe Moduldocstring).
BACKUP_ENTRIES = ["index.sqlite", "archive", "rollup", "hot", "reports", "symcon_names.json"]
# Sidecar-Dateien des WAL-Modus (Index._conn läuft seit Phase 1 des
# Index-Lock-Umbaus, ROADMAP.md 1.14, mit journal_mode=WAL). Nicht Teil von
# BACKUP_ENTRIES/eines Backups — ein Backup entsteht ausschließlich über
# _copy_sqlite_database()/create_source_snapshot() (SQLites eigene
# Backup-API, WAL-bewusst, liefert immer eine einzelne, bereits
# konsolidierte Datei ohne offene WAL). Bei apply_pending_restore() müssen
# sie trotzdem behandelt werden: bliebe eine ALTE index.sqlite-wal neben der
# frisch eingespielten index.sqlite liegen, würde SQLite beim nächsten
# Öffnen versuchen, darin stehende (zur neuen Datei nicht mehr passende)
# Seiten hineinzuspielen — mit Beschädigung als mögliche Folge.
_INDEX_SQLITE_WAL_SIDECARS = ["index.sqlite-wal", "index.sqlite-shm"]
BACKUP_MANIFEST_NAME = "zeitarchiv-manifest.json"
BACKUP_FORMAT_VERSION = 1
RESTORE_REQUEST_NAME = ".zeitarchiv-restore-request.json"
RESTORE_ROLLBACK_RE = re.compile(r"^\.zeitarchiv-restore-rollback-\d{8}T\d{6}Z$")
# Liegt INNERHALB eines Rollback-Verzeichnisses (siehe apply_pending_restore()) —
# hält fest, was gerade eingespielt wurde, damit list_restore_events() daraus
# Zeilen für den Ausführungsverlauf bauen kann. Ältere, vor dieser Ergänzung
# angelegte Rollbacks haben keine — list_restore_events() zeigt sie trotzdem,
# nur ohne bekannte Quelle.
RESTORE_INFO_NAME = "restore-info.json"
# Jedes Rollback ist eine volle Kopie von BACKUP_ENTRIES — bei einem großen
# Archiv real spürbarer Speicherplatz. Fest auf 1 begrenzt statt konfigurierbar
# (anders als bei den Backup-ZIPs, siehe prune_backups()): ein Rollback dient
# nur dem Rückgängigmachen des LETZTEN Restores, nicht der langfristigen
# Aufbewahrung wie ein echtes Backup — alles, was weiter zurückliegt, holt man
# sich über ein echtes Backup zurück, nicht über eine Rollback-Kette. Dafür
# braucht es keine eigene Einstellung.
RESTORE_ROLLBACK_KEEP_COUNT = 1
BACKUP_FILENAME_RE = re.compile(
    r"^zeitarchiv-backup-\d{4}-\d{2}-\d{2}-\d{6}\.zip$"
)
BACKUP_SOURCE_SNAPSHOT_RE = re.compile(r"^\.backup-source-\d+-[0-9a-f]{12}$")


def cleanup_stale_source_snapshots(backups_dir: Path) -> int:
    """Entfernt ausschließlich abgebrochene interne Backup-Snapshots."""
    if not backups_dir.is_dir():
        return 0
    removed = 0
    for path in backups_dir.iterdir():
        if path.is_dir() and BACKUP_SOURCE_SNAPSHOT_RE.fullmatch(path.name):
            shutil.rmtree(path)
            removed += 1
    return removed


def _copy_sqlite_database(source_path: Path, destination_path: Path) -> None:
    """Erzeugt über SQLite selbst einen transaktionskonsistenten Snapshot."""
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{source_path.resolve()}?mode=ro", uri=True)
    destination = sqlite3.connect(destination_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()


#: Index-Tabellen, die je Entität festhalten, was mit deren Dateien geschehen ist. Anders als first_ts/last_ts/Größe
#: sind sie nicht ableitbar: ohne ``deleted_points`` kämen gelöschte Zeilen zurück, ohne ``compacted_months``
#: würde ein verdichteter Monat noch einmal verdichtet, ohne ``entity_states`` fehlten die Zustandstexte, ohne
#: ``value_outages`` zählte ein neu gerechneter Monat Ausfälle wieder als gehaltenen Wert, ohne
#: ``counter_jumps`` zählte ein ausgeglichener Zählersprung wieder als Verbrauch.
ENTITY_STATE_TABLES = (
    "deleted_points", "compacted_months", "entity_states", "counter_mark_ignored", "duplicate_auto_ignored",
    "value_outages", "counter_jumps",
)


def _refresh_entity_state(live: sqlite3.Connection, snapshot: sqlite3.Connection, entity_id: str) -> None:
    """Ersetzt im Snapshot-Index den Zustand einer Entität durch den aktuellen aus dem laufenden Index.

    Aufrufen, solange die Sperre der Entität gehalten wird, also zum selben Zeitpunkt, an dem ihre Dateien kopiert
    werden: Dann gehören Dateien und Zustand im Backup zusammen (Code-Review S17)."""
    for table in ENTITY_STATE_TABLES:
        cursor = live.execute(f"SELECT * FROM {table} WHERE entity_id = ?", (entity_id,))  # noqa: S608 - feste Namen
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        snapshot.execute(f"DELETE FROM {table} WHERE entity_id = ?", (entity_id,))  # noqa: S608
        if rows:
            snapshot.executemany(
                f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",  # noqa: S608
                rows,
            )


def _copy_tree(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, destination, copy_function=shutil.copy2)


def create_source_snapshot(
    data_dir: Path,
    snapshot_dir: Path,
    entity_ids: list[str],
    coordinator: StorageCoordinator,
    on_entity_done: Callable[[int, int], None] | None = None,
) -> None:
    """Kopiert eine stabile Backup-Quelle mit kurzen, gezielten Sperren.

    SQLite und die kleinen globalen Dateien werden unter einer kurzen globalen
    Sperre kopiert. Archiv, Rollups und Hot Buffer werden danach pro Entität
    unter deren eigener Sperre kopiert. So bleiben die Dateien einer Entität
    untereinander konsistent, während Writes anderer Entitäten weiterlaufen.

    Der SQLite-Index kann gegenüber später kopierten Entitäten einen etwas
    älteren Stand enthalten. Die abgeleiteten Werte (Zeitspannen, Größen, Zähler)
    werden nach einem Restore beim Start gegen die kopierten Dateien reconciliert.
    Was der Index über die Dateien einer Entität festhält (gelöschte Zeilen,
    verdichtete Monate, Zustandstexte), ist dagegen maßgeblich: Es wird je
    Entität unter deren Sperre aus dem laufenden Index in den Snapshot
    übernommen, zusammen mit ihren Dateien (siehe _refresh_entity_state()).

    on_entity_done(done, total) wird nach jeder kopierten Entität aufgerufen —
    analog zu on_progress in create_backup(), hier als Lebenszeichen für den
    Backup-Hintergrund-Thread gedacht (siehe _last_backup_worker_tick in
    main.py): genau die Phase, in der ein hängendes Entitäts-Lock sonst
    unbeobachtet bliebe.
    """
    if snapshot_dir.exists():
        raise ValueError(tr("Backup-Snapshot-Verzeichnis existiert bereits"))
    snapshot_dir.mkdir(parents=True)

    ids = sorted(set(entity_ids))
    for entity_id in ids:
        validate_entity_id(entity_id)

    # Diese Dateien sind global, aber klein. Nur für ihre kurze Kopie müssen
    # sämtliche Storage-Operationen pausieren.
    with coordinator.exclusive():
        index_path = data_dir / "index.sqlite"
        if index_path.is_file():
            _copy_sqlite_database(index_path, snapshot_dir / "index.sqlite")
        _copy_tree(data_dir / "reports", snapshot_dir / "reports")
        names_path = data_dir / "symcon_names.json"
        if names_path.is_file():
            shutil.copy2(names_path, snapshot_dir / names_path.name)

    hot_root = storage_area_dir(data_dir, "hot")
    live_index: sqlite3.Connection | None = None
    snapshot_index: sqlite3.Connection | None = None
    if (snapshot_dir / "index.sqlite").is_file():
        live_index = sqlite3.connect(f"file:{(data_dir / 'index.sqlite').resolve()}?mode=ro", uri=True, timeout=30)
        snapshot_index = sqlite3.connect(snapshot_dir / "index.sqlite")
        snapshot_index.execute("PRAGMA synchronous = OFF")  # nur ein Zwischenstand; bei einem Abbruch entsteht kein Backup
    try:
        _copy_entities(data_dir, snapshot_dir, ids, coordinator, hot_root, live_index, snapshot_index, on_entity_done)
        if snapshot_index is not None:
            snapshot_index.commit()
    finally:
        if snapshot_index is not None:
            snapshot_index.close()
        if live_index is not None:
            live_index.close()


def _copy_entities(
    data_dir: Path,
    snapshot_dir: Path,
    ids: list[str],
    coordinator: StorageCoordinator,
    hot_root: Path,
    live_index: sqlite3.Connection | None,
    snapshot_index: sqlite3.Connection | None,
    on_entity_done: Callable[[int, int], None] | None,
) -> None:
    for done, entity_id in enumerate(ids, start=1):
        with coordinator.entity(entity_id):
            if live_index is not None and snapshot_index is not None:
                _refresh_entity_state(live_index, snapshot_index, entity_id)
            _copy_tree(
                entity_dir(data_dir, "archive", entity_id),
                snapshot_dir / "archive" / entity_id,
            )
            _copy_tree(
                entity_dir(data_dir, "rollup", entity_id),
                snapshot_dir / "rollup" / entity_id,
            )
            if hot_root.is_dir():
                hot_destination = snapshot_dir / "hot"
                for source in sorted(hot_root.glob(f"{entity_id}-*.csv")):
                    if not source.is_file():
                        continue
                    hot_destination.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, hot_destination / source.name)
        if on_entity_done is not None:
            on_entity_done(done, len(ids))


def resolve_backup_path(backups_dir: Path, filename: str) -> Path | None:
    """Löst ausschließlich von Zeitarchiv erzeugte Backup-Dateinamen auf."""
    if Path(filename).name != filename or not BACKUP_FILENAME_RE.fullmatch(filename):
        return None
    path = backups_dir / filename
    try:
        if path.resolve().parent != backups_dir.resolve():
            return None
    except OSError:
        return None
    return path


def delete_backup(backups_dir: Path, filename: str) -> bool:
    """Löscht genau ein vorhandenes Backup; ungültige Namen bleiben No-op."""
    path = resolve_backup_path(backups_dir, filename)
    if path is None or not path.is_file():
        return False
    path.unlink()
    return True


def delete_all_backups(backups_dir: Path, protected: set[str] | None = None) -> int:
    """Löscht alle vorhandenen Backup-ZIPs (nicht Rollbacks/Ausführungsverlauf,
    siehe delete_restore_rollback()); gibt die Anzahl gelöschter Dateien zurück.

    protected: Dateinamen, die stehen bleiben (noch nicht auf das externe Ziel übertragene Backups, wie bei
    prune_backups()). Ist das Ziel ausgefallen, gäbe es diese Sicherungen sonst nirgends mehr."""
    if not backups_dir.exists():
        return 0
    files = [
        p for p in backups_dir.glob("zeitarchiv-backup-*.zip")
        if p.is_file() and p.name not in (protected or ())
    ]
    for path in files:
        path.unlink()
    return len(files)


def _iter_backup_files(data_dir: Path) -> list[Path]:
    files: list[Path] = []
    for name in BACKUP_ENTRIES:
        path = data_dir / name
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(sorted(p for p in path.rglob("*") if p.is_file()))
    return files


def estimate_file_count(data_dir: Path) -> int:
    return len(_iter_backup_files(data_dir))


def estimate_size_bytes(data_dir: Path) -> int:
    return sum(path.stat().st_size for path in _iter_backup_files(data_dir))


def create_backup(
    data_dir: Path,
    dest_path: Path,
    on_progress: Callable[[int, int], None] | None = None,
    *,
    consistent_sqlite: bool = False,
    metadata: dict | None = None,
) -> dict:
    """Schreibt ein ZIP mit dem kompletten Datenbestand nach dest_path.
    on_progress(done, total) wird nach jeder geschriebenen Datei aufgerufen —
    für die Fortschrittsanzeige im Einstellungen-Bereich, analog zum Symcon-
    Import (Konzept Abschnitt 04). Schreibt zuerst in eine .part-Datei und
    benennt erst bei Erfolg um, damit ein abgebrochener Lauf (z. B. Neustart
    mitten im Schreiben) nie ein halbfertiges, als vollständig aussehendes
    Backup hinterlässt."""
    files = _iter_backup_files(data_dir)
    total = len(files)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    sqlite_snapshot = dest_path.with_suffix(dest_path.suffix + ".sqlite-snapshot")
    try:
        if consistent_sqlite and (data_dir / "index.sqlite").exists():
            _copy_sqlite_database(data_dir / "index.sqlite", sqlite_snapshot)

        manifest_files: list[dict] = []
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for done, file_path in enumerate(files, start=1):
                if consistent_sqlite and file_path == data_dir / "index.sqlite":
                    source_path = sqlite_snapshot
                    archive_name = "index.sqlite"
                else:
                    source_path = file_path
                    archive_name = file_path.relative_to(data_dir).as_posix()
                digest = hashlib.sha256()
                size = 0
                info = zipfile.ZipInfo.from_file(source_path, arcname=archive_name)
                with source_path.open("rb") as source, zf.open(info, "w") as destination:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        destination.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
                manifest_files.append(
                    {
                        "path": archive_name,
                        "size_bytes": size,
                        "sha256": digest.hexdigest(),
                    }
                )
                if on_progress is not None:
                    on_progress(done, total)
            manifest = {
                "format": "zeitarchiv-portable-backup",
                "format_version": BACKUP_FORMAT_VERSION,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "consistent_sqlite": consistent_sqlite,
                "files": manifest_files,
                **(metadata or {}),
            }
            zf.writestr(
                BACKUP_MANIFEST_NAME,
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
            )
        # verify_checksums=False: die SHA256-Summen wurden gerade erst beim
        # Schreiben oben berechnet (siehe manifest_files) — ein zweiter voller
        # SHA256-Durchlauf über dieselben, gerade selbst geschriebenen Bytes
        # ist reine Doppelarbeit (siehe PERFORMANCE.md, ZP-009). zf.testzip()
        # liest zwar ebenfalls jede Datei komplett, prüft aber nur die viel
        # billigere CRC32-Prüfsumme des ZIP-Formats selbst — das genügt, um
        # eine während des Schreibens beschädigte Datei zu erkennen, ohne den
        # SHA256-Aufwand ein zweites Mal zu zahlen. Volle Re-Verifikation
        # bleibt für fremde/importierte Backups Default (siehe
        # backup_verify()/prepare_restore()/apply_pending_restore()).
        validate_backup(tmp_path, check_sqlite=consistent_sqlite, verify_checksums=False)
        replace_durably(tmp_path, dest_path)
        return manifest
    finally:
        sqlite_snapshot.unlink(missing_ok=True)
        tmp_path.unlink(missing_ok=True)


#: So viele Zeilen der SQLite-Prüfung kommen in die Fehlermeldung (integrity_check liefert bis zu 100).
SQLITE_DETAIL_LINES = 5


def _with_sqlite_detail(message: str, findings: list[str]) -> str:
    """Hängt an, was SQLite selbst bemängelt: Ohne das lässt sich aus der Ferne nicht sagen, ob nur ein Suchindex
    oder die Daten beschädigt sind (HA-Apps#70). Der Text bleibt unübersetzt, so wie SQLite ihn liefert."""
    detail = "; ".join(findings[:SQLITE_DETAIL_LINES])
    if len(findings) > SQLITE_DETAIL_LINES:
        detail += f"; … (+{len(findings) - SQLITE_DETAIL_LINES})"
    return f"{message}: {detail}" if detail else message


def validate_backup(path: Path, *, check_sqlite: bool = True, verify_checksums: bool = True) -> dict:
    """Prüft ZIP-Struktur, Manifest, Prüfsummen und den SQLite-Schnappschuss.

    Ältere Zeitarchiv-ZIPs ohne Manifest bleiben lesbar und werden als
    Legacy-Backup ausgewiesen. Neu erzeugte Archive müssen das vollständige
    Manifest enthalten.

    verify_checksums=False überspringt den vollen SHA256-Vergleich pro Datei
    (nur Dateigröße wird dann noch gegen das Manifest geprüft) — gedacht für
    ein Backup, das der Aufrufer im selben Atemzug selbst geschrieben hat
    (siehe create_backup()) und dessen Prüfsummen deshalb schon bekannt sind.
    Für alles andere (Upload, Restore) bleibt der Default True.
    """
    try:
        # Vor dem Öffnen: der ZipFile-Konstruktor baut sonst erst das komplette
        # Zentralverzeichnis auf (619 Byte je Eintrag), und die Grenze darunter
        # käme zu spät. Siehe zip_guard.
        zip_guard.ensure_entry_count_allowed(
            path, MAX_ZIP_MEMBERS, tr("Backup enthält zu viele Dateien")
        )
        with zipfile.ZipFile(path) as zf:
            members = zf.infolist()
            # Auffangnetz für den Fall, dass die Zahl vorab nicht lesbar war.
            if len(members) > MAX_ZIP_MEMBERS:
                raise ValueError(tr("Backup enthält zu viele Dateien"))
            uncompressed = sum(member.file_size for member in members)
            if uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError(tr("Entpackter Backup-Inhalt ist zu groß"))
            if any(
                member.file_size > 0
                and member.file_size / max(1, member.compress_size) > MAX_ZIP_COMPRESSION_RATIO
                for member in members
            ):
                raise ValueError(tr("Backup überschreitet das erlaubte Kompressionsverhältnis"))
            names = zf.namelist()
            if any(name.startswith("/") or ".." in Path(name).parts for name in names):
                raise ValueError(tr("Backup enthält einen unsicheren Dateipfad"))
            broken = zf.testzip()
            if broken is not None:
                raise ValueError(tr("Beschädigte ZIP-Datei: {broken}", broken=broken))

            if BACKUP_MANIFEST_NAME in names:
                try:
                    manifest = json.loads(zf.read(BACKUP_MANIFEST_NAME))
                except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                    raise ValueError(tr("Backup-Manifest ist ungültig")) from exc
                if manifest.get("format") != "zeitarchiv-portable-backup":
                    raise ValueError(tr("Unbekanntes Backup-Format"))
                entries = manifest.get("files")
                if not isinstance(entries, list):
                    raise ValueError(tr("Backup-Manifest enthält keine Dateiliste"))
                for entry in entries:
                    name = entry.get("path") if isinstance(entry, dict) else None
                    if not name or name not in names:
                        raise ValueError(tr("Datei aus Manifest fehlt: {v}", v=name or '?'))
                    if verify_checksums:
                        digest = hashlib.sha256()
                        size = 0
                        with zf.open(name) as source:
                            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                                size += len(chunk)
                                digest.update(chunk)
                        if size != entry.get("size_bytes") or digest.hexdigest() != entry.get("sha256"):
                            raise ValueError(tr("Prüfsumme stimmt nicht: {name}", name=name))
                    elif zf.getinfo(name).file_size != entry.get("size_bytes"):
                        raise ValueError(tr("Dateigröße stimmt nicht: {name}", name=name))
            else:
                manifest = {
                    "format": "zeitarchiv-portable-backup",
                    "format_version": 0,
                    "legacy": True,
                    "files": [{"path": name} for name in names],
                }

            if not check_sqlite:
                return manifest
            if "index.sqlite" not in names:
                raise ValueError(tr("index.sqlite fehlt im Backup"))
            # Neben dem Backup statt in /tmp: Das ist die Platte mit den Daten, und /tmp ist im Container oft klein.
            with tempfile.NamedTemporaryFile(
                suffix=".sqlite", prefix=".validate-", dir=path.parent, delete=False
            ) as tmp:
                sqlite_path = Path(tmp.name)
                try:
                    with zf.open("index.sqlite") as source:
                        shutil.copyfileobj(source, tmp)
                except BaseException:
                    # Volle Platte o. Ä. beim Kopieren: sonst bliebe jedes Mal eine Teil-Datei liegen.
                    sqlite_path.unlink(missing_ok=True)
                    raise
        try:
            # immutable=1: Die Datei ist eine Kopie nur für diese Prüfung. Der Snapshot trägt den WAL-Modus der Quelle;
            # ein bloßes mode=ro legte dafür -shm/-wal an, die beim Schließen bleiben (Code-Review-Nachtrag, Sichtprüfung).
            connection = sqlite3.connect(f"file:{sqlite_path}?mode=ro&immutable=1", uri=True)
            try:
                findings = [str(row[0]) for row in connection.execute("PRAGMA integrity_check")]
                if findings != ["ok"]:
                    raise ValueError(_with_sqlite_detail(tr("SQLite-Integritätsprüfung fehlgeschlagen"), findings))
            finally:
                connection.close()
        except sqlite3.DatabaseError as exc:
            message = tr("index.sqlite ist keine gültige SQLite-Datenbank")
            raise ValueError(_with_sqlite_detail(message, [str(exc)])) from exc
        finally:
            # Auch die Nebendateien: Sie gehören zu dieser einen Prüfkopie und blieben sonst für immer liegen.
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(f"{sqlite_path}{suffix}").unlink(missing_ok=True)
        return manifest
    except zipfile.BadZipFile as exc:
        raise ValueError(tr("Datei ist kein gültiges ZIP-Backup")) from exc


def install_validated_backup(upload_path: Path, backups_dir: Path, created_at: datetime) -> Path:
    """Übernimmt einen bereits validierten Upload unter kollisionsfreiem Namen."""
    backups_dir.mkdir(parents=True, exist_ok=True)
    for offset in range(1000):
        timestamp = created_at.timestamp() + offset
        name = f"zeitarchiv-backup-{datetime.fromtimestamp(timestamp, created_at.tzinfo).strftime('%Y-%m-%d-%H%M%S')}.zip"
        destination = backups_dir / name
        if not destination.exists():
            upload_path.replace(destination)
            return destination
    raise ValueError(tr("Kein freier Backup-Dateiname verfügbar"))


def prepare_restore(data_dir: Path, backups_dir: Path, filename: str) -> dict:
    """Validiert ein lokales Backup und merkt es für den nächsten Start vor."""
    path = resolve_backup_path(backups_dir, filename)
    if path is None or not path.is_file():
        raise ValueError(tr("Backup nicht gefunden"))
    manifest = validate_backup(path)
    request_path = data_dir / RESTORE_REQUEST_NAME
    tmp_path = request_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps({"filename": filename}), encoding="utf-8")
    tmp_path.replace(request_path)
    return manifest


def prepare_restore_from_rollback(data_dir: Path, name: str) -> None:
    """Merkt einen vorhandenen Rollback-Stand für den nächsten Start vor —
    dasselbe Vormerk-Prinzip wie prepare_restore(), nur mit einem
    Rollback-Verzeichnis statt einem Backup-ZIP als Quelle. Bislang ließ sich
    ein Rollback nur löschen, nie tatsächlich einspielen (Konzept
    "Restore-Rollbacks", 22.09.2026)."""
    if not RESTORE_ROLLBACK_RE.fullmatch(name) or Path(name).name != name:
        raise ValueError(tr("Ungültiger Rollback-Name"))
    if not (data_dir / name).is_dir():
        raise ValueError(tr("Rollback nicht gefunden"))
    request_path = data_dir / RESTORE_REQUEST_NAME
    tmp_path = request_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps({"rollback": name}), encoding="utf-8")
    tmp_path.replace(request_path)


def _reserve_rollback_dir(data_dir: Path) -> Path:
    """Der Name kodiert den UTC-Zeitpunkt nur auf die Sekunde genau — zwei
    Restores in derselben Sekunde (z. B. ein gerade zurückgespielter
    Rollback wird gleich darauf selbst wieder zurückgespielt) würden sonst
    denselben Verzeichnisnamen treffen. Bei Kollision eine Sekunde
    weiterzählen statt fehlzuschlagen, derselbe Ausweich-Ansatz wie bei
    install_validated_backup() für Backup-Dateinamen."""
    now = datetime.now(timezone.utc)
    for offset in range(1000):
        candidate = data_dir / (
            f".zeitarchiv-restore-rollback-{(now + timedelta(seconds=offset)).strftime('%Y%m%dT%H%M%SZ')}"
        )
        if not candidate.exists():
            return candidate
    raise ValueError(tr("Kein freier Rollback-Verzeichnisname verfügbar"))


def apply_pending_restore(data_dir: Path, backups_dir: Path) -> dict | None:
    """Spielt einen bestätigten Restore vor dem Öffnen der Datenbank ein.

    Zwei mögliche Quellen im Vormerk-Request: ein Backup-ZIP ({"filename":
    ...}, siehe prepare_restore()) oder ein bestehendes Rollback-Verzeichnis
    ({"rollback": ...}, siehe prepare_restore_from_rollback()) — z. B. um
    eine vorherige Wiederherstellung rückgängig zu machen. Beide Wege laufen
    ab der Validierung identisch weiter.

    Die bisherigen Daten werden nicht gelöscht, sondern in ein NEUES,
    datiertes Rollback-Verzeichnis verschoben — auch wenn die Quelle selbst
    bereits ein Rollback war: so verliert man beim Zurückspielen eines
    Rollbacks nie versehentlich den Zwischenstand. Schlägt ein Schritt fehl,
    werden bereits verschobene Einträge sofort zurückgesetzt.
    """
    request_path = data_dir / RESTORE_REQUEST_NAME
    if not request_path.is_file():
        return None
    staging = data_dir / ".zeitarchiv-restore-staging"
    rollback = _reserve_rollback_dir(data_dir)
    moved_old: list[tuple[Path, Path]] = []
    installed: list[Path] = []
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
        filename = request.get("filename")
        rollback_source = request.get("rollback")
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        if isinstance(rollback_source, str):
            source_dir = data_dir / rollback_source
            if not RESTORE_ROLLBACK_RE.fullmatch(rollback_source) or not source_dir.is_dir():
                raise ValueError(tr("Vorgemerkter Rollback wurde nicht gefunden"))
            for name in BACKUP_ENTRIES:
                source = source_dir / name
                if not source.exists():
                    continue
                target = staging / name
                if source.is_dir():
                    shutil.copytree(source, target)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
            restore_source_label = f"Rollback {rollback_source}"
            format_version = 0
        elif isinstance(filename, str):
            path = resolve_backup_path(backups_dir, filename)
            if path is None or not path.is_file():
                raise ValueError(tr("Vorgemerktes Backup wurde nicht gefunden"))
            manifest = validate_backup(path)
            with zipfile.ZipFile(path) as zf:
                for info in zf.infolist():
                    parts = Path(info.filename).parts
                    if not parts or parts[0] not in BACKUP_ENTRIES or info.is_dir():
                        continue
                    target = staging.joinpath(*parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as source, target.open("wb") as destination:
                        shutil.copyfileobj(source, destination)
            restore_source_label = filename
            format_version = manifest.get("format_version", 0)
        else:
            raise ValueError(tr("Vorgemerkter Restore hat weder Backup noch Rollback als Quelle"))

        restored_index = staging / "index.sqlite"
        connection = sqlite3.connect(f"file:{restored_index}?mode=ro", uri=True)
        try:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError(tr("Wiederhergestellter SQLite-Index ist beschädigt"))
        finally:
            connection.close()
        installed_size_bytes = restored_index.stat().st_size

        rollback.mkdir(parents=True)
        for name in [*BACKUP_ENTRIES, *_INDEX_SQLITE_WAL_SIDECARS]:
            current = data_dir / name
            if current.exists():
                old_target = rollback / name
                old_target.parent.mkdir(parents=True, exist_ok=True)
                current.replace(old_target)
                moved_old.append((old_target, current))
        for name in BACKUP_ENTRIES:
            restored = staging / name
            if restored.exists():
                target = data_dir / name
                restored.replace(target)
                installed.append(target)
        (rollback / RESTORE_INFO_NAME).write_text(
            json.dumps({
                "source": restore_source_label,
                "format_version": format_version,
                "restored_at": datetime.now(timezone.utc).isoformat(),
                "installed_size_bytes": installed_size_bytes,
            }),
            encoding="utf-8",
        )
        request_path.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        prune_restore_rollbacks(data_dir)
        return {
            "success": True,
            "source": restore_source_label,
            "format_version": format_version,
            "rollback": rollback.name,
        }
    except Exception as exc:
        for target in reversed(installed):
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)
        for old_target, original in reversed(moved_old):
            if old_target.exists():
                old_target.replace(original)
        request_path.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(rollback, ignore_errors=True)
        return {"success": False, "error": str(exc)[:2000] or exc.__class__.__name__}


def list_restore_rollbacks(data_dir: Path) -> list[str]:
    return sorted(
        (path.name for path in data_dir.glob(".zeitarchiv-restore-rollback-*")
         if path.is_dir() and RESTORE_ROLLBACK_RE.fullmatch(path.name)),
        reverse=True,
    )


def prune_restore_rollbacks(data_dir: Path, keep_count: int = RESTORE_ROLLBACK_KEEP_COUNT) -> int:
    """Entfernt die ältesten Rollback-Verzeichnisse über keep_count hinaus —
    dieselbe "neueste zuerst, Rest weg"-Regel wie prune_backups() mit
    keep_count, nur ohne Alters-Variante (siehe RESTORE_ROLLBACK_KEEP_COUNT).
    Läuft nach jedem neu angelegten Rollback in apply_pending_restore()."""
    names = list_restore_rollbacks(data_dir)
    removed = 0
    for name in names[keep_count:]:
        if delete_restore_rollback(data_dir, name):
            removed += 1
    return removed


def list_restore_rollback_details(data_dir: Path) -> list[dict]:
    """Rollback-Verzeichnisse mit Größe, neueste zuerst — für die
    Restore-Rollbacks-Tabelle (look & feel wie die Backup-Liste) und für die
    Speicherplatzberechnung in der Statistik (_storage_breakdown()). Größe
    über dieselbe estimate_size_bytes()-Zählung wie bei einem Backup, nur
    auf dem Rollback-Verzeichnis statt auf data_dir selbst — ein Rollback
    spiegelt exakt dieselbe BACKUP_ENTRIES-Struktur."""
    details = []
    for name in list_restore_rollbacks(data_dir):
        try:
            created_at = datetime.strptime(
                name.removeprefix(".zeitarchiv-restore-rollback-"), "%Y%m%dT%H%M%SZ"
            ).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            created_at = None
        details.append({
            "name": name,
            "size_bytes": _rollback_size(data_dir / name),
            "created_at": created_at,
        })
    return details


#: Größe je Rollback-Verzeichnis. Ein Rollback entsteht beim Start in einem Zug und wird danach nicht mehr
#: verändert, nur gelöscht; gezählt wurde er trotzdem bei jedem Aufruf der Backup-Seite (60–90 ms je Rollback
#: auf den Testdaten) und der Statistik. Die Änderungszeit des Verzeichnisses sichert den Fall ab, dass doch
#: jemand darin etwas anlegt oder entfernt.
_ROLLBACK_SIZES: dict[Path, tuple[int, int]] = {}


def _rollback_size(path: Path) -> int:
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return 0
    cached = _ROLLBACK_SIZES.get(path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    size = estimate_size_bytes(path)
    _ROLLBACK_SIZES[path] = (mtime, size)
    return size


def list_restore_events(data_dir: Path) -> list[dict]:
    """Wiederherstellungen für den Ausführungsverlauf — aus den
    Rollback-Verzeichnissen selbst abgeleitet, nicht aus einer eigenen
    Historientabelle: der Verzeichnisname trägt bereits den exakten
    UTC-Zeitpunkt (kein neuer Speicherplatz nötig), restore-info.json
    (falls vorhanden) liefert Quelle und Größe dazu. Nur erfolgreiche
    Wiederherstellungen hinterlassen ein Rollback-Verzeichnis — ein
    gescheiterter Versuch bricht in apply_pending_restore() vorher ab und
    taucht hier bewusst nicht auf."""
    events = []
    for name in list_restore_rollbacks(data_dir):
        try:
            created_at = datetime.strptime(
                name.removeprefix(".zeitarchiv-restore-rollback-"), "%Y%m%dT%H%M%SZ"
            ).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        info_path = data_dir / name / RESTORE_INFO_NAME
        source = None
        size_bytes = None
        if info_path.is_file():
            try:
                info = json.loads(info_path.read_text(encoding="utf-8"))
                source = info.get("source")
                size_bytes = info.get("installed_size_bytes")
            except (OSError, ValueError):
                pass
        events.append({
            "created_at": created_at,
            "source": source,
            "size_bytes": size_bytes,
            "rollback": name,
        })
    return events


def delete_restore_rollback(data_dir: Path, name: str) -> bool:
    if not RESTORE_ROLLBACK_RE.fullmatch(name) or Path(name).name != name:
        return False
    path = data_dir / name
    if not path.is_dir():
        return False
    shutil.rmtree(path)
    return True


def list_backups(backups_dir: Path) -> list[dict]:
    """Neueste zuerst — reines Verzeichnis-Listing statt eines eigenen
    Index-Eintrags, dieselbe Herangehensweise wie beim Archiv/Rollup (die
    Dateien selbst sind die Quelle der Wahrheit)."""
    if not backups_dir.exists():
        return []
    files = sorted(
        (p for p in backups_dir.glob("zeitarchiv-backup-*.zip") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [{"filename": p.name, "size_bytes": p.stat().st_size, "created_at": p.stat().st_mtime} for p in files]


def prune_backups(
    backups_dir: Path,
    keep_count: int | None,
    keep_days: int | None,
    now: float,
    protected: set[str] | None = None,
) -> int:
    """Entfernt ältere Backups nach den beiden unabhängig wirksamen Regeln
    (None = die jeweilige Regel ist aus): die neuesten keep_count Backups
    bleiben unabhängig vom Alter erhalten, zusätzlich fällt jedes Backup weg,
    das älter als keep_days ist — ein Backup verschwindet also, sobald
    IRGENDEINE der beiden aktiven Regeln zutrifft. Das neueste Backup bleibt
    immer liegen, auch wenn es älter als keep_days ist: Die Bereinigung läuft
    auch ohne neues Backup in der Wartung, und dort dürfte „Max. Alter“ sonst
    bei seltenen manuellen Backups den einzigen Stand löschen. Gibt die Anzahl
    der gelöschten Dateien zurück.

    protected: Dateinamen, die nie gelöscht werden (noch nicht auf das externe
    Ziel übertragene Backups, siehe BACKUP_EXTERN_KONZEPT.md). Sie zählen für
    keep_count mit, damit „Anzahl behalten“ die Zahl der übrigen Backups nicht
    stillschweigend um die geschützten erhöht."""
    if keep_count is None and keep_days is None:
        return 0
    files = sorted(
        (p for p in backups_dir.glob("zeitarchiv-backup-*.zip") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for i, path in enumerate(files):
        if i == 0:
            continue
        exceeds_count = keep_count is not None and i >= keep_count
        exceeds_age = keep_days is not None and (now - path.stat().st_mtime) / 86400 > keep_days
        if (exceeds_count or exceeds_age) and path.name not in (protected or ()):
            path.unlink()
            removed += 1
    return removed
