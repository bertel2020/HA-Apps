# Architektur

*[English version](en/architecture.md)*

## Prozessmodell

Ein Container, zwei Prozesse, ein Anwendungscode:

```text
┌─────────────────────────────────────────────────────────────┐
│ Container                                                    │
│                                                               │
│  nginx (Gateway)                    uvicorn (app.main:app)   │
│  ├─ :8099  Ingress-Server    ──►    :8128 (127.0.0.1, intern)│
│  │  IP-Allowlist: Supervisor,                                │
│  │  localhost. Alles / → App.                                │
│  │                                                            │
│  └─ :8127  Öffentlicher Server ──►  :8128                    │
│     Nur /api/health, /api/write,                             │
│     /api/notices proxied. Alles                              │
│     andere → 404 direkt am Gateway,                          │
│     erreicht die App nie.                                    │
└─────────────────────────────────────────────────────────────┘
```

`run.sh` startet beide Prozesse und beendet den Container, sobald einer der
beiden unerwartet endet (kein halb-gesunder Zustand). Siehe
`nginx.conf`/`run.sh` im Repo-Root für die exakte Konfiguration.

**Wichtig:** Die Trennung zwischen Ingress- und öffentlichem Zugriff ist eine
reine Gateway-Entscheidung. `app/main.py` registriert alle Routen (UI +
`/api/*`) auf **einer** FastAPI-Instanz; es gibt keine zweite App-Instanz und
keine routenseitige Netzwerk-Prüfung. Wer nginx umgeht und direkt
`127.0.0.1:8128` erreicht, sieht die volle App ohne IP-Filter (siehe
[security.md](security.md) für die Verteidigungslinien, die dann noch
greifen: Bearer-Token auf `/api/*`, sonst keine).

## Demo-Modus: BASE_DIR/DATA_DIR-Auflösung

`main.py` löst das tatsächliche Datenverzeichnis beim Modulimport einmalig
in drei Schritten auf (`main.py:169-172`):

```python
BASE_DIR = Path(os.environ.get("ZEITARCHIV_DATA_DIR", "/data"))
_OPTIONS = demo_mode.load_options(BASE_DIR)
DEMO_MODE = demo_mode.resolve_demo_mode(_OPTIONS)
DATA_DIR = demo_mode.demo_dir(BASE_DIR) if DEMO_MODE else BASE_DIR
```

`BASE_DIR` bleibt der vom Supervisor gemountete, feste Pfad — unabhängig
davon, ob diese Instanz gerade im Demo-Modus läuft. `demo_mode.load_options()`
liest `options.json` deshalb **immer** aus `BASE_DIR`, nie aus `DATA_DIR`:
`DATA_DIR` hängt selbst erst von einer in `options.json` stehenden Option
(`demo_mode`) ab, ein Zugriff über `DATA_DIR` wäre also zirkulär bzw. läse im
Demo-Modus aus dem falschen, leeren Unterordner. `resolve_demo_mode()` prüft
zusätzlich `ZEITARCHIV_DEMO_MODE=1` als Fallback für Docker-Compose-/
venv-Betrieb ohne Supervisor, analog zu `ZEITARCHIV_TIMEZONE`.

Alles, was danach im Modul gebaut wird — `Index`, `StorageCoordinator`,
`IngestionService`, jede Route — verwendet ausschließlich `DATA_DIR`. Der
restliche Code kennt den Demo-Modus dadurch strukturell nicht: er sieht
einfach ein Datenverzeichnis, in dem entweder echte oder synthetische Werte
liegen, ohne eigene Fallunterscheidung.

**Kein Laufzeit-Umschalter.** `DATA_DIR` & Co. sind Prozess-Globale, die kein
Dependency-Injection-Layer zur Laufzeit neu binden könnte — ein Wechsel
zwischen Demo- und Normalbetrieb bedeutet deshalb immer einen vollständigen
Prozessneustart (Supervisor: automatisch nach einer Konfigurationsänderung),
nie einen In-App-Klick.

`app/demo_mode.py` kennt bewusst **nur das Dateisystem**, nie den laufenden
`Index` einer Demo-Instanz: `demo_dir_info()`/`remove_demo_dir()` müssen auch
dann sicher aufrufbar sein, wenn der aktuell laufende Prozess NICHT im
Demo-Modus läuft (Housekeeping-Zustand „ungenutzt") und deshalb keine offene
Verbindung zur Demo-`index.sqlite` hat — `Index.__init__()` öffnet seine
Datei immer lese-schreibend und legt sie bei Bedarf sogar neu an, ein bloßer
Blick von außen wäre also ein echter, ungewollter Schreibzugriff auf ein
Verzeichnis, das gerade niemand aktiv verwendet. Die Erzeugung selbst
(`run_generation()`) liegt in `app/demo_generation.py`, nicht im CLI-Skript
`scripts/generate_demo_data.py` — dieses importiert seither umgekehrt aus
`app/`, damit die Housekeeping-Routen denselben Simulationskern ohne eine
rückwärts gerichtete Abhängigkeit `app/` → `scripts/` aufrufen können (siehe
[demo-data.md](demo-data.md)).

## Request-Fluss (Schreibpfad)

```text
Zeitarchiv-Integration (Home Assistant)
   │ POST /api/write  { events: [...] }
   │ Authorization: Bearer <token>
   ▼
nginx :8127  (Allowlist: nur /api/write, /api/health)
   ▼
app.api_routes.write()
   │ Token-Prüfung (secrets.compare_digest)
   │ pro Event:
   ▼
storage.ingestion.IngestionService.ingest()
   │ StorageCoordinator.entity(entity_id)  ← serialisiert je Entität
   │ Idempotenz-Claim (SQLite ingested_events)
   │ Dedup (Event-ID, dann Zeitstempel)
   │ Werte ignorieren, Auflösungs-/Wertänderungsfilter
   │ Zähler-Rückgang-Erkennung (nur protokolliert, nicht blockiert)
   ▼
storage.rotate.rotate_if_needed()   ← Monatswechsel? Hot → Archiv + Rollup
   ▼
storage.hotbuffer.append()          ← CSV-Append, laufender Monat
```

Details zu jedem Schritt: [ingestion.md](ingestion.md).

## Request-Fluss (Lesepfad, Chart/Tabelle)

```text
Browser (Alpine.js-Komponente)
   │ GET /api/query-multi?... (Charts)
   │ POST /api/query-table {...} (Vergleichstabellen)
   ▼
app.api_routes.api_query_multi() / api_query_table()
   │ @locked(...)  ← Entitäts-Lesesperre (verhindert Lesen während Rewrite)
   ▼
storage.query.query_series()  je Entität
   │ Zeitfenster aus range_key + offset (query._window())
   │ Innerhalb des laufenden Zeitraums: live aus Hot Buffer
   │ Abgeschlossene Perioden: aus vorberechnetem Rollup (rollup.py)
   ▼
JSON {series: [{points: [...]}]}  → ECharts im Browser
JSON {columns: [{series: [{aggregates: {...}}]}]} → Tabellen-Renderer
```

Vergleichstabellen (`table-compute.js`) senden alle benötigten Entitäten und
Zeiträume gemeinsam an `/api/query-table`. Ein request-lokaler Lese-Cache
verhindert, dass dieselbe Hot-Buffer-Datei für mehrere Spalten erneut geparst
wird. Der Server gibt pro Entität und Zeitraum nur `auto`/`avg`/`min`/`max`/
`sum` zurück; Gruppen- und Formelzeilen bleiben Darstellungslogik im Browser.
Gespeichert wird weiterhin nur die Spalten-/Zeilen-Struktur (`saved_tables`,
siehe [data-model.md](data-model.md)).

## Nebenläufigkeit

`storage/coordinator.py` (`StorageCoordinator`) ist die einzige
Synchronisationsprimitive für Dateizugriffe:

- **`entity(id)` / `entities(ids)`** — pro-Entität-Sperren (RLock), beliebig
  viele verschiedene Entitäten laufen parallel. Mehrfach-Sperren (`entities`)
  sortieren die IDs vor dem Acquire, um Deadlocks bei überlappenden
  Operationen auszuschließen.
- **`exclusive()`** — globale Wartungssperre für Backup, Restore, Retention-
  Durchsetzung, Rotation-Batch und Purge. Wartet, bis alle laufenden
  Entitäts-Operationen abgeschlossen sind, UND blockiert währenddessen neue
  Entitäts-Operationen (kein Verhungern durch Dauerschreibverkehr).

Das Modell ist bewusst kein globaler Lock: Home-Assistant-Schreibverkehr auf
Entität A darf weiterlaufen, während Entität B im Bereinigungs-Werkzeug
bearbeitet wird. Nur echte Wartungsvorgänge (die den GESAMTEN Datenbestand
anfassen können) pausieren alles andere.

Alle drei Methoden akzeptieren seit 0.80.2 einen optionalen `timeout`
(Default weiterhin `None` = unbegrenzt, unverändert für Backup/Retention/
Rotation/Purge/Import). Synchrone HTTP-Routen laufen über
`storage_locked()` (`route_support.py`) mit einem Default von 30s: hält ein
Aufrufer eine Sperre und hängt, scheitert der wartende Request nach
Ablauf sichtbar mit `CoordinatorBusy` (503) statt den anfragenden
HTTP-Worker-Thread für immer zu blockieren — analog zu `IndexBusy`/
`_TimeoutLock` beim SQLite-Index (`storage/index.py`).

Diese Sperren sind **prozessintern** (In-Memory, `threading`). Es gibt genau
einen App-Prozess pro Container — ein zweiter Prozess auf denselben Daten
(z. B. zwei Container gegen dasselbe `/data`-Volume) würde die Coordinator-
Garantien umgehen. Das ist kein unterstütztes Deployment.

## Ereignisgesteuerter Hintergrundplaner

`background.py:BackgroundService._maintenance_scheduler_loop()` läuft als
Daemon-Thread, geprüft alle 30 Sekunden, unabhängig von Seitenaufrufen:

- stündlicher Statistik-Schnappschuss (`stats_snapshots`)
- stündlicher RAM-Schnappschuss (Supervisor-API, falls verfügbar)
- Retention-Übersicht/Duplikat-Übersicht/Bereinigungsvorschau: höchstens
  einmal pro Stunde neu berechnet, aus SQLite `settings` gecacht (siehe
  [data-model.md](data-model.md) → "Gecachte Vorschauen")
- geplante Backups, geplante Retention-Durchsetzung (beide: verpasster Lauf
  nach Downtime wird nachgeholt, nie mehrfach parallel)
- Host-Speicherplatz (`shutil.disk_usage(DATA_DIR)`) und die verfügbare
  Integrations-Version (GitHub-Raw-Abruf, höchstens einmal täglich,
  `ha_integration.py`) — beide rein informativ, ihr Ausfall (z. B. kein
  Internet) blockiert nie den Schreibpfad

Jeder Schritt läuft in einem eigenen `with self._maintenance_step("<name>")`:
ein Fehler wird dort abgefangen und geloggt (gedrosselt, siehe
[operations.md](operations.md#wartungsplaner)), die übrigen Schritte des
Durchlaufs laufen weiter. Das äußere `except Exception` der Schleife bleibt
als Rückfall. Ein neuer Schritt gehört in so einen `with`-Block —
`tests/test_maintenance_step_isolation.py` prüft das per AST.

Ein zweiter, unabhängiger Daemon-Thread
(`background.py:BackgroundService._background_storage_reconciliation()`)
gleicht beim Start
einmalig (danach beendet er sich) den Speicherindex entitätsweise mit
Archiv/Hot Buffer ab (siehe `storage/reconcile.py`) — läuft nur bei sauber
beendetem letzten Shutdown im Hintergrund, sonst (Restore/Crash) synchron
vor dem ersten Request.

Beide Threads gehören seit 0.85.0 dem `BackgroundService` in
`background.py` statt main.py — mit ihnen ist auch ihr gesamter Zustand
(Backup-/Retention-Fortschritt, gecachte Vorschauen, Heartbeats) dorthin
umgezogen. main.py hält nur noch die Instanz; die Bereichsmodule bekommen sie
über ihr `*Dependencies`-Dataclass. Das Modul kennt main.py nicht (ein Test
prüft, dass es weder `from .main import` noch überhaupt ein `global`
enthält), damit zwei Dienste in einem Prozess einander nicht überschreiben.

Beide Threads schreiben bei jedem Durchlauf bzw. jeder geprüften Entität
einen Zeitstempel (`last_scheduler_tick` / `last_reconcile_tick`). Bleibt
einer davon länger als 5 Minuten ohne Fortschritt stehen (Deadlock am
Index- oder Storage-Lock), erscheint eine Meldung im Meldungs-Center
(`system.scheduler_stalled` / `system.storage_reconcile_stalled`,
`notices.py`) — die App bleibt für alle anderen Requests weiter
erreichbar, nur der jeweilige Thread hängt.

## Rückmeldung für lange Aktionen

Gemessen (0.84.0, Bestand mit 163 Monaten Historie) brauchen mehrere Aktionen
deutlich länger als die fünf bis zehn Sekunden, ab denen ein Klick ohne
Rückmeldung wie ein Hänger wirkt: Symcon-Probelauf über 233 Variablen rund
1,7 Minuten, Bereinigung rund 20 Sekunden (davon 15,6 s Rollup-Neuberechnung),
CSV-Parsen von 104 MB 6,0 Sekunden, Rollup-Neuaufbau nach Typwechsel gut
5 Sekunden. Die ausführlichste Fortschrittsanzeige der App saß dabei
ausgerechnet auf der schnellsten dieser Aktionen (Backup, 2,4 s).

`progress.py` ist die gemeinsame Grundlage, damit dieses Muster —
Hintergrund-Thread, geteilter Zustand hinter einem Lock, htmx-Polling — nicht
zum sechsten Mal von Hand entsteht:

- **`JobProgress`** hält den Zustand genau eines Auftrags (läuft er, welche
  Phase, wie weit, was kam heraus). Gelesen wird nur über `snapshot()`, damit
  kein Aufrufer zwei Felder aus zwei Momenten verrechnet.
- **Lebenszyklus:** `claim()` belegt (im Request-Thread, damit ein zweiter
  Klick sofort eine Antwort bekommt) und wirft sonst `JobBusy`; `run()` führt
  aus und hinterlässt in jedem Fall einen Endzustand; `start()` ist beides
  zusammen in einem Daemon-Thread. `claim()` allein gibt bei sauberem
  Verlassen **nicht** frei — das tut allein `run()` in seinem `finally`.
- **`track()`** für Arbeit, die im Request-Thread bleibt (Rotation,
  Index-Optimierung, Rollup-Neuaufbau): gibt immer frei, lässt die Ausnahme
  aber durch (der Aufrufer ist ein Request-Handler mit eigener
  Fehlerbehandlung) und wirft bei einem bereits laufenden Auftrag kein
  `JobBusy` — die Reihenfolge regeln die Sperren des `StorageCoordinator`,
  nicht diese Anzeige.
- **Registratur:** `register_source(kennung, label, lesen)` und
  `activity_snapshot()`. Ein `JobProgress` meldet sich selbst an, sobald es
  ein `label` bekommt; die zwei älteren Zustände (Symcon-Import, Backup)
  melden sich mit einem kleinen Adapter an, statt umgeschrieben zu werden.
  `activity_snapshot()` liefert nur die LAUFENDEN Vorgänge und wirft nie:
  Der Kontextprozessor ruft es bei jeder Antwort auf, eine defekte Quelle
  darf nicht jede Seite mitreißen.

Angemeldet sind alle neunzehn langen Aktionen:

| Auftrag | Läuft | Ausgelöst durch |
| --- | --- | --- |
| Symcon-Vorschau, Symcon-Import | Hintergrund-Thread | Klick |
| CSV-Import, Home-Assistant-Import | Hintergrund-Thread | Klick |
| VictoriaMetrics-Import, InfluxDB-Import | Hintergrund-Thread | Klick |
| Bereinigung, Zurücksetzen | Hintergrund-Thread | Klick |
| Backup, Aufbewahrung | Hintergrund-Thread | Klick oder Zeitplan |
| Rotation, Index-Optimierung | Request-Thread (`track()`) | Klick |
| Speicherabgleich | Daemon-Thread beim Start | nichts |
| Stunden-Rollup-Backfill | Wartungsplaner | Konfigurationsänderung, Minuten vorher |
| Einschaltungen nachrechnen | Wartungsplaner (je Takt eine Entität) oder Request-Thread | nach dem Update von selbst, oder Klick „Aus dem Archiv nachrechnen“ |
| Mittelwerte nachrechnen | Wartungsplaner (je Takt eine Entität) | nach dem Update von selbst |
| Frühere Monate prüfen (Schalter, Text-Zustände) | Wartungsplaner (je Takt eine Entität) | nach dem Update einmalig von selbst |
| Rollup-Neuaufbau | Schreibpfad (`/api/write`) | Home Assistant |
| Demo-Daten-Erzeugung | Hintergrund-Thread (`demo_mode.demo_progress`, siehe oben) | Klick, Zeitplan oder Erststart im Demo-Modus |

Die Zeilen ohne Klick (Speicherabgleich, Stunden-Rollup-Backfill, Einschaltungen und
Mittelwerte nachrechnen, frühere Monate prüfen, Rollup-Neuaufbau) sind der eigentliche Grund für die Registratur: Wer nichts
gedrückt hat, sucht für einen zähen Server auch keine Erklärung. Mehrere der
Aufträge — Bereinigung, Zurücksetzen, Backup, Aufbewahrung, Rotation, Index-Optimierung und
Teile der Importe — halten dabei `StorageCoordinator.exclusive()` und legen
die gesamte Anwendung einschließlich der Aufnahme still. Sichtbar wird das
nur in der Kopfleiste: Der eigene Ladezustand des Browsers erreicht immer nur
den Tab, in dem geklickt wurde.

**Für neue lange Aktionen:** ein `JobProgress` mit `label` im eigenen Modul
anlegen (nicht in main.py — das hat ein Zeilenbudget, siehe
[testing.md](testing.md)), die Arbeit in `start()` oder `track()` fassen. Die
Anzeige entsteht daraus von selbst. `test_long_running_feedback.py` führt die
erwarteten Anmeldungen ausdrücklich auf: Wer eine lange Aktion baut und sie
nicht anmeldet, muss diese Liste bewusst ändern. Wie Knopf, Balken und Glocke
im Browser aussehen: [frontend.md](frontend.md).

## Frontend-Rendering

Server-Side-Rendering (Jinja2) für den initialen Seitenaufbau, htmx für
partielle Neuladungen (Formulare, Polling), Alpine.js für clientseitigen
Zustand (Tabellen-/Chart-Editoren, Dropdown-Picker), ECharts für Diagramme.
Kein Build-Schritt, keine Bundler — alle JS-Dateien werden unverändert unter
`static/js/` ausgeliefert. Alle Vollseiten erben ihren Rahmen von
`templates/base.html`; jeder Pfad im HTML trägt das Präfix `{{ app_root }}`,
das ein Kontext-Prozessor aus dem `X-Ingress-Path`-Header ableitet. Details:
[frontend.md](frontend.md).
