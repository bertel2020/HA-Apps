# API-Referenz

*[English version](en/api-reference.md)*

Zwei Zielgruppen, zwei Erreichbarkeiten (siehe [security.md](security.md)):

- **Öffentlich, Port `8127`** (nur für die Zeitarchiv-Integration, alle mit Token):
  - Schreiben und Status: `/api/write`, `/api/health`, `/api/notices`
  - Auswahl-Assistent: `/api/catalog`, `/api/selection/jobs`, `/api/selection/ack`
  - Lovelace-Karte: `/api/card/*` (je Route einzeln freigegeben)
  - Energie für andere Integrationen: `/api/energy/months`, `/api/energy`
  - Export für Skripte und Grafana: `/api/v1/export/entities`, `/api/v1/export/query`, `/api/v1/export/readings`, `/api/v1/export/report` (nur mit dem Lese-Token)
  - KI-Zugriff: `/api/ai/*` (zusätzlich hinter dem Schalter „KI-Zugriff“)

  Der Token der Integration berechtigt zum Lesen und zum Schreiben. Für
  eigene Skripte gibt es zusätzlich einen Lese-Token (siehe unten).
- **Nur Ingress, Port `8099`**: alles andere, inklusive `/api/query`,
  `/api/query-multi` und `/api/query-table` — diese sind KEINE öffentliche
  API, sondern werden vom Browser-JS derselben Ingress-Session aufgerufen.
  Kein SemVer-Stabilitätsversprechen; sie können sich zwischen Versionen
  ändern.

Alle Endpunkte in `app/api_routes.py`; Implementierung siehe dort.

## Lese-Token für Skripte

Unter **Einstellungen → Verbindung → API-Zugriff (nur lesen)** lässt sich ein zweiter Token erzeugen (`app/read_access.py`).
Er beginnt mit `zr_`, lässt sich wie der API-Token anzeigen und kopieren und wird gegen einen SHA-256-Hash geprüft.

- Gilt nur für `/api/health` und `/api/v1/export/*`, und nur, solange „Lesezugriff erlauben“ an ist.
- Auf allen anderen Routen von Port `8127`, auch auf `/api/energy` und `/api/energy/months`: `403` mit `{"detail": {"code": "read_only_token", "message": …}}`.
- Bei ausgeschaltetem Lesezugriff: `401` wie bei einem falschen Token.
- Der Export liefert nur freigegebene Entitäten (eigene Auswahl, unabhängig vom KI-Zugriff).
- Die Energie-Routen gehören der Integration: Ihre Antwort ist auf andere Integrationen wie das Home Energy Center
  zugeschnitten und kann sich mit der Integration ändern. Für Skripte ist der Export gedacht.
- Zugriffe und Ablehnungen seit dem Start zeigt derselbe Abschnitt in den Einstellungen.

```bash
curl http://homeassistant.local:8127/api/health -H "Authorization: Bearer zr_…"
```

## `POST /api/write`

Authentifizierung: `Authorization: Bearer <token>` (siehe
[security.md](security.md)).

```json
{
  "events": [
    {
      "event_id": "optional-stabile-id",
      "entity_id": "sensor.aussentemperatur",
      "domain": "sensor",
      "ts": 1755000000,
      "value": 21.4,
      "state_class": "measurement",
      "unit": "°C",
      "friendly_name": "Außentemperatur"
    }
  ]
}
```

| Feld | Pflicht | Hinweis |
| --- | --- | --- |
| `event_id` | nein | 1–80 Zeichen, `[A-Za-z0-9_-]+`. Fehlt sie, wird sie deterministisch aus den übrigen Feldern abgeleitet (siehe [ingestion.md](ingestion.md)) |
| `entity_id` | ja | Home-Assistant-Format, 3–240 Zeichen, `^[a-z][a-z0-9_]*\.[a-z0-9_]+$` |
| `domain` | ja | Home-Assistant-Domain (`sensor`, `binary_sensor`, …) |
| `ts` | ja | Unix-Timestamp (Sekunden, float) |
| `value` | ja | Numerisch. Schalter werden als `0.0`/`1.0` übertragen |
| `state_class` | nein | u. a. `total_increasing` steuert die Zähler-Semantik |
| `unit`, `friendly_name` | nein | Nur Anzeige, fließen in keine Berechnung ein |
| `outages` | nein | `true`, wenn der Absender Ausfälle dieser Entität meldet (siehe unten) |

**Ausfall eines Messwerts:** `"state": "unavailable"` (oder `"unknown"`) statt `value` hält fest, dass der Wert ab `ts` nicht mehr
galt. Es entsteht kein Rohwert; der nächste empfangene Wert beendet den Ausfall. Ausfälle unter 60 Sekunden werden verworfen, die
Antwort zählt die Meldung als `skipped`. Die App bietet das mit der Fähigkeit `outages` in `/api/health` an.

**Ältere Zeitstempel:** Wer Werte nachträglich mit einem Zeitpunkt in der Vergangenheit schickt, stellt den
**Wertänderungsfilter** der Entität vorher auf „Aus“. Ist er aktiv, speichert die App nach Ablauf des eingestellten
Lebenszeichens (Standard sechs Stunden) von selbst den letzten Wert mit dem aktuellen Zeitpunkt. Ein danach mit älterem
Zeitstempel gesendeter Wert liegt dann vor diesem alten Stand; bei Zählern sieht das wie ein Rückgang aus, und der
Verbrauch landet im falschen Zeitraum. Für von Hand abgelesene Zähler gibt es stattdessen die **Art der Erfassung**
„Manuell abgelesen“: Sie datiert Ablesungen selbst zurück und braucht kein `/api/write`.

Maximal `MAX_WRITE_EVENTS` (1.000) Events pro Batch (`app/limits.py`).

**Antwort:** Zähler je Ergebnis-Kategorie, aggregiert über den Batch:

```json
{"written": 8, "skipped": 0, "filtered": 1, "duplicate": 0, "recovered": 0}
```

Kategorien und ihre Bedeutung: [ingestion.md](ingestion.md).

## `GET /api/health`

Authentifiziert wie `/api/write`. Antwort: `{"status": "ok", "version":
"<aktuelle App-Version>", "demo_mode": bool}` (z. B. `"0.60.0"`) —
`version` wird zur Laufzeit aus der installierten App gelesen, nicht fest
kodiert. Von der Integration für den Reauth-Fluss genutzt (falscher Token
→ 401).

`demo_mode` steht hier — anders als bei den übrigen Feldern — bewusst
**auch im 401-Fall** im Body (`detail` wird dafür zu
`{"message": "...", "demo_mode": bool}` statt eines bloßen Strings): der
einzige Endpunkt, den eine Integration mit einem gerade abgelehnten Token
noch erreichen kann, und damit die einzige Stelle, an der sie vor einem
Reauth unterscheiden kann, ob die Ablehnung an einem echten Tokenproblem
liegt oder daran, dass die Instanz gerade im Demo-Modus läuft (siehe
`custom_components/zeitarchiv/queue_writer.py::_probe_demo_mode()` dort).

Alle drei öffentlichen Endpunkte akzeptieren zusätzlich den optionalen
Header `X-Zeitarchiv-Integration-Version` — die Integration schickt darüber
ihre eigene Version mit (`app/ha_integration.py`). Rein informativ: die App
zeigt sie in Einstellungen → Verbindung an und meldet per Notice, wenn die
Integration veraltet ist oder eine neuere Version verfügbar wäre. Kein
Einfluss auf Auth oder Schreibpfad, fehlt er, ändert sich nichts.

**Keine erzwungene Versionsabhängigkeit zwischen App und Integration, in
keine Richtung.** `MIN_SUPPORTED_INTEGRATION_VERSION`
(`app/ha_integration.py`) ist ein rein informativer Mindestwert für die
oben genannte Notice, kein Gate — Auth entscheidet ausschließlich über den
Bearer-Token. Umgekehrt liest die Integration das `version`-Feld aus
`/api/health` nirgends aus. `scripts/sync_versions.py` prüft die
Integrationsversion (`manifest.json`) nur auf gültiges SemVer, gleicht sie
aber nicht an die App-Version an (siehe [operations.md](operations.md)).
Jedes neue Feld auf dieser Seite (`demo_mode` hier und in `/api/notices`
unten, `latest_backup`) ist deshalb bewusst so codiert, dass eine ältere
Integration gegen eine neuere App (fehlendes Feld → definierter
Default/`None`) und eine neuere Integration gegen eine ältere App
(fehlendes Feld → Rückfall auf bisheriges Verhalten) gleichermaßen
funktionieren, ohne dass eine Seite die Version der anderen kennen muss.

## `GET /api/notices`

Authentifiziert wie `/api/write`. Antwort: `{"notices": [...], "latest_backup":
{...} | null, "demo_mode": bool}`.

`notices` ist dieselbe gefilterte (stummschaltungsbereinigte) Meldungsliste
wie im Glocken-Icon der Zeitarchiv-UI (siehe `notices.py`,
`collect_notices()`). Jede Meldung: `id`, `severity` (`info`/`warn`/`error`),
`title`, `detail`, `meta`, `link`, `mutable`.

`latest_backup` beschreibt das letzte **erfolgreiche** Backup —
`filename`, `size_bytes`, `finished_at` (Unix-Zeitstempel) — oder `null`,
wenn noch keines gelungen ist (siehe `notices.latest_backup_info()`,
`Index.get_last_successful_backup_job()`). Bewusst nur der letzte
erfolgreiche Lauf, nicht der letzte Lauf überhaupt: ein fehlgeschlagener
oder noch laufender Job hat keine reale, kopierbare Datei. Ist ein externes
Ziel eingerichtet, enthält es zusätzlich `external` (`status`: `ok`, `failed`
oder `running`; `target`; `finished_at`) — rein additiv, ältere Integrationen
ignorieren das Feld.

`demo_mode` spiegelt die Add-on-Option gleichen Namens (siehe
[Benutzerhandbuch → Demo-Modus](user-guide.md#demo-modus)) — `true`, solange
diese App-Instanz mit synthetischen Vorführ-/Testdaten statt der echten
Archivdaten läuft. Fehlt das Feld (ältere App-Version vor 0.91.0), gilt für
Konsumenten `false`.

Grundlage für die HA-Integration: sie pollt diesen Endpunkt (60s) und macht
aus `notices` Home-Assistant-Repairs (kritische Fälle) sowie
`binary_sensor`-Entities (automatisierbare Dauerzustände) am
Zeitarchiv-Gerät, aus `latest_backup` die Sensor-Entity „Letztes
Backup" — Grundlage für ein Automations-Blueprint, das ein Offsite-Ziel
für die Backup-Datei anstößt (Zeitarchiv selbst spricht kein
S3/WebDAV/SMB) — und aus `demo_mode` die Sensor-Entity „Betriebsmodus".

## `GET /api/query` (Ingress-intern)

Einzelentität, für die Entitäts-eigene Chart-Seite.

| Parameter | Default | Bedeutung |
| --- | --- | --- |
| `entity_id` | — | Pflicht |
| `range` | `day` | `hour`\|`day`\|`week`\|`month`\|`year`\|`decade` |
| `offset` | `0` | `0` = aktuelle Periode, `-1` = vorherige, nie positiv |
| `continuous` | `false` | `true` = rollierendes Fenster (z. B. "letzte 24 h" statt "heute Kalendertag") |
| `compare` | `false` | Zusätzlich `compare_points` für Vorperiode/Vorjahr |
| `compare_mode` | `previous` | `previous`\|`year` — `year` bleibt für jeden Zeitraum gültig; die Oberfläche bietet ihn bei `year`/`decade` nicht an (dort doppelt bzw. überlappend) |
| `raw` | `false` | Rohwerte statt Bucket-Aggregation (`query_raw_series`, begrenzt auf `MAX_RAW_QUERY_POINTS`) |
| `chart_type` | `null` | `line`\|`bar`, überschreibt die automatische Wahl |

**Antwort** (Kernfelder): `points` (`[{ts, value, min, max}]` — `min`/`max`
nur bei aggregierten Buckets, aus den tatsächlichen Rohwerten des Buckets,
siehe [data-model.md](data-model.md)), `window_start`/`window_end`,
`period_end`, `is_current`, `aggregation_type`, `chart_type`. Bei Schaltern
trägt jeder Punkt zusätzlich `count`: wie oft der Schalter im Bucket
eingeschaltet wurde (Wechsel auf „an“); `null` heißt „nicht erfasst“ (Rollup
aus der Zeit vor der Zählung), nie 0.

## `GET /api/query-multi` (Ingress-intern)

Wie `/api/query`, aber `entity_ids` (kommagetrennt, max.
`MAX_MULTI_QUERY_ENTITIES` = 25) statt `entity_id`, zusätzlich `year_over_year`
(bool). Von Multi-Entitäts-Charts genutzt. Antwort:
`{series: [...], window_start, window_end, period_end,
is_current}`, ein Eintrag in `series` je Entität mit `friendly_name`, `unit`,
`decimals`, `display_mode`, `aggregation_type`, `chart_type`, `points`.

Mit `raw=true` lesen alle Entitäten einer Abfrage zusammen höchstens
`MAX_RAW_REQUEST_ROWS` = 1.000.000 Rohzeilen, die mit den wenigsten Werten
zuerst. Was nicht mehr hineinpasst oder über der Grenze je Entität (100.000)
liegt, kommt mit leeren `points` und `limit_exceeded: true`, der Rest
vollständig. 413 gibt es nur, wenn keine Entität passt.

Ein Chart hat bis zu 50 Entitäten (`MAX_CHART_ENTITIES`). Chart-Seite und
Kachel (`series-loader.js`) und die Karte (`card_routes.load_blocks()`) laden
es in Blöcken zu 10, im Browser höchstens zwei Anfragen zugleich.
`/api/card/chart` nennt in `data.failed` und `data.limited` die Entitäten, die
fehlen.

**Freies Rohwert-Fenster** (Zoom auf der Chart-Seite): `from_ts` und `to_ts` (Unix-Sekunden, Ende ausgeschlossen)
liefern die Rohwerte genau dieses Fensters, zusammen mit `raw=true`. Mit `bucket` siehe „Feste Gruppierung“.

- Das Fenster ist mindestens 1 Sekunde und höchstens `MAX_RAW_WINDOW_SECONDS` (8 Tage) lang. Verstöße ergeben `400`: nur
  einer der beiden Werte, nicht endlich, ohne `raw` und ohne `bucket`, zusammen mit `compare`, `heatmap` oder `columns`.
- `range`, `offset`, `continuous`, `previous_years`, `kinds` und `metrics` haben dann keine Wirkung. Das Ende wird bei „jetzt“ gekappt
  (`window_end`), `period_end` ist das angefragte Ende. Liegt der erste Wert nach dem Beginn, steht davor ein Haltepunkt (`held: true`).
- Zusätzliche Felder je Serie: `raw_count` (gelieferte Rohwerte ohne Haltepunkt), `thinned`, `limit_exceeded`, `window_start`, `window_end`.
- Mit `px` (Chartbreite in Pixeln, 50 bis 4000) werden die Rohwerte auf die Breite ausgedünnt: je Bildpunkt der erste, letzte,
  kleinste und größte Wert, also nur echte Rohwerte (`thinned: true`). Statt `413` bei mehr als `MAX_RAW_QUERY_POINTS` Werten
  durchläuft der Server bis zu `MAX_RAW_SCAN_ROWS` (1 Mio.) Zeilen je Entität; darüber ist nur diese Serie leer
  (`limit_exceeded: true`). Zustände werden nie ausgedünnt. Ohne `px` gilt unverändert die Grenze mit `413`.

**Feste Gruppierung** (Charts mit Bereichen): `bucket` = `60`, `300`, `900`, `3600`, `86400` (Sekunden) oder `raw` ersetzt die Abschnitte,
die sonst der Zeitraum vorgibt.

- Je Abschnitt: Messwerte als Mittel, Zähler als Zuwachs mit ihrer Zählerregel, Schalter als Einschaltdauer. Stunde und Tag folgen dem
  Kalender der App (Tage mit 23 oder 25 Stunden).
- `raw`: Linien von Messwerten ungruppiert, alles andere in Minuten; höchstens 8 Tage.
- Höchstens `MAX_BUCKET_POINTS` = 50.000 Abschnitte je Serie und `MAX_CHART_BUCKET_POINTS` = 500.000 je Abfrage, sonst `400`. Ebenfalls
  `400`: unbekannte Stufe, zusammen mit `raw=true`, `compare`, `heatmap` oder `columns`.
- Mit `from_ts` und `to_ts` (Balken beim Zoomen) wächst das Fenster nach außen auf ganze Abschnitte; `kinds` und `metrics` gelten weiter.
- `partial: true` am Punkt: Der Abschnitt ist nicht vollständig, weil er noch läuft oder über den Beginn des Zeitraums hinausragt. Der Wert
  zählt nur den Teil im Fenster.

`metrics` (optional, kommagetrennt `entity_id:wert`) wählt je Schalter, was die
Serie zeigt: `duration` (Einschaltdauer in Sekunden, Vorgabe), `count` (Anzahl
der Einschaltungen) oder `both`. Ohne Eintrag gilt der Anzeigemodus der Entität
(`display_mode` `count` bzw. `both`; `onoff` und `time` zeigen die Dauer); die
Serie nennt ihn als `default_metric`. Für andere Entitätstypen und bei
`raw=true` hat die Angabe keine Wirkung, ein ungültiger Wert ergibt `400`.

- `count`: Die Dauer-Serie wird durch eine Zähler-Serie ersetzt. `points[].value`
  ist die Anzahl, `unit` ist „Einschaltungen“, `aggregation_type` ist `counter`,
  `source_type` nennt weiter `switch`. `compare_points`, `compare_cut_points` und
  `years` sind entsprechend umgerechnet.
- `both`: wie `count`, zusätzlich hängen die Dauer-Punkte als `duration_points` an der Serie. Gezeichnet wird nur
  die Anzahl; die Legende zeigt Ø und Σ der Dauer in einer Zeile darunter (keine Zusatzserie, keine zweite Achse).
- Eine unbekannte Anzahl steht als `null`, nie als 0.

`compare_mode` kennt hier zusätzlich `longterm` (im Chart-Editor
„Langzeit“), zusammen mit `previous_years` (Default `1`, `0` = alle
Vorjahre, negativ → `400`). Es greift nur bei `compare=true`, `range=year`,
nicht `continuous`, ohne `raw` und mit genau einer Entität; sonst entfällt
der Vergleich. Statt `compare_points` trägt der Eintrag dann `years`:
`[{year, points, cut_points}]`, neuestes Vorjahr zuerst, Jahre ganz ohne Werte
fehlen. `cut_points` ist nur im laufenden Jahr (`offset=0`) gesetzt und
enthält jedes Vorjahr bis zum gleichen Tag, sonst `null`.

`at` (`JJJJ-MM-TT`, optional): Stichtag der Zeitraum-Navigation eines
Dashboards. Kalendarische Zeiträume wandern auf die Periode, die diesen Tag
enthält (zusätzlich zu `offset`, vollständig, nicht am Tag gekappt),
rollierende enden am Ende des Tages. Heute oder später ändert nichts, ein
anderes Format → `400`. Dasselbe Feld kennen `/api/query-table` (im Body, für
alle Spalten; Tabellenspalten sind immer kalendarisch) und
`/api/entity-stats` (dort ist `last` dann der Stand am Ende des Fensters).

## `POST /api/query-table` (Ingress-intern)

Lädt alle Zeiträume einer Vergleichstabelle in einer gemeinsamen Anfrage
(maximal 25 Entitäten und 100 Spalten). Beispiel:

```json
{
  "entity_ids": ["sensor.ertrag", "sensor.verbrauch"],
  "columns": [
    {"range_key": "day", "offset": 0, "year_over_year": false},
    {"range_key": "day", "offset": -1, "year_over_year": false, "same_elapsed": true}
  ]
}
```

Die Antwort enthält je Spalte das aufgelöste Zeitfenster und je Entität die
Metadaten sowie `aggregates` mit `auto`, `avg`, `min`, `max` und `sum`. Bei
Schaltern kommen `count_last`, `count_avg`, `count_min`, `count_max` und
`count_sum` (Einschaltungen) dazu; `count_sum` und `count_avg` sind `null`,
sobald die Anzahl auch nur eines Punkts unbekannt ist (eine Teilsumme wäre zu
niedrig).
Vollständige Punktreihen werden nicht übertragen. Ein request-lokaler
Lese-Cache verwendet Quelldateien über alle Spalten wieder; Gruppen und
Formelzeilen berechnet anschließend `table-compute.js` im Browser.

`same_elapsed` (bool, Vorgabe `false`) kappt bei einer vergangenen Spalte
(Versatz < 0) deren Zeitfenster auf dieselbe verstrichene Dauer wie eine
gleichzeitig abgefragte Spalte desselben Zeitraum-Typs mit Versatz 0 — der
"Gleiche Zeitpunkt"-Vergleich (z. B. "Vortag bis 14 Uhr" statt ganzer
Vortag, wenn der aktuelle Tag noch läuft). `table-compute.js` setzt das Flag
automatisch, `table_editor.html` braucht dafür keine eigene Option.

## `/api/ai/*` — KI-Lesezugriff (Port `8127`)

Lesende Werkzeuge für KI-Clients, die die Integration als LLM-API von Home
Assistant anbietet (MCP). Alle hinter dem API-Token; implementiert in
`app/ai_routes.py` und `app/ai_tools.py`.

| Endpunkt | Zweck |
|---|---|
| `GET /api/ai/config` | Schalter, `config_rev`, angebotene Werkzeuge mit Titeln und Beschreibungen, API-Prompt. Auch bei ausgeschaltetem Zugriff erreichbar. Der Parameter `api_id` merkt sich die ID der LLM-API für die Einrichtungshilfe. |
| `POST /api/ai/search_entities` | Name → `entity_id`, Überblick über das Archiv |
| `POST /api/ai/get_summary` | Kennzahl je Entität für einen Zeitraum |
| `POST /api/ai/get_series` | Verlauf innerhalb eines Zeitraums (`metric` wählbar) |
| `POST /api/ai/compare_periods` | Zwei Zeiträume im Vergleich (fair bei laufender Periode) |
| `POST /api/ai/get_energy_overview` | Energiebilanz mit Kosten; 409 ohne Energiedashboard |
| `POST /api/ai/get_meter_readings` | Zählerstände zum Ende eines Tages (`date`, `entity_ids` optional; ohne sie die Liste der Seite „Zählerstände“) |
| `POST /api/ai/get_notices` | Zustand des Archivs |

Der Zeitraum kommt als `period` (`hour` … `decade`) plus `date` (JJJJ-MM-TT,
irgendein Tag der Periode). Die Kennzahl folgt dem Typ: Zähler `total`, Sensor
`avg`/`min`/`max` mit `min_at`/`max_at`, Schalter `on_hours`/`on_share`.
Antworten tragen `as_of`, `coverage`, `marked` und `period_running`.
Schlüssel, Fehlercodes und Hinweise sind fest Englisch.

Abgeschaltete Werkzeuge (Einstellungen → KI-Zugriff) fehlen in `/api/ai/config`; ruft
man sie trotzdem auf, kommt `403` `tool_disabled`. Die Hinweise des Besitzers stehen im
`api_prompt` der Konfiguration und als `owner_notes` in der Antwort von `search_entities`.
Der Kopf `X-Zeitarchiv-Ai-User` (`admin` oder `user`) sagt, mit welchem Konto der Client in
Home Assistant angemeldet ist. Für `user` lehnt die App die Werkzeuge ab, die einzelne Entitäten
abfragen (`search_entities`, `get_summary`, `get_series`, `compare_periods`, `get_meter_readings`; `ENTITY_TOOLS` in
`app/ai_tools.py`): `403` `admin_only`. Das ist dieselbe Regel wie bei der Karte, wo „Entitäten direkt“
Administratoren vorbehalten sind; die Integration bietet diese Werkzeuge solchen Konten gar nicht erst an
(`ai.py`). Ohne Kopf (etwa der lokale Gesprächsagent) und für `admin` gilt keine Einschränkung.
Energieübersicht und Meldungen stehen allen Konten offen.

Die Freigabe des Besitzers (Einstellungen → KI-Zugriff, Bereich „alle / alle außer / nur diese“) gilt in
jedem Werkzeug: `get_energy_overview` fasst Verbraucher und Erzeuger, die nicht freigegeben sind, in
`Other (not shared)` zusammen (die Summen bleiben vollständig, Gruppen und die Grundlast stehen unverändert da),
und `get_notices` lässt bei eingeschränktem Bereich die Meldungen weg, deren Text Entitäten nennt
(`ENTITY_NOTICE_PREFIXES`); `healthy` gilt weiter für alle Meldungen.

Abgelehnte Aufrufe (`403`) werden je Tag gezählt und in Einstellungen → KI-Zugriff
angezeigt; Aufrufe gelten als Nutzung nur, wenn sie ein Werkzeug ausgeführt haben.

Fehler: `{"error": code, "message": …}`. `401` falscher Token, `403`
`ai_disabled` (Schalter aus), `tool_disabled` (Werkzeug abgeschaltet) oder `admin_only` (Konto ohne Administratorrechte, Werkzeug für einzelne Entitäten), `429` `busy`/`rate_limited` (höchstens 2 gleichzeitig,
60 je Minute; mit `Retry-After`), `504` `timeout` (nach 20 s). Die Antwort ist auf
etwa 8.000 Zeichen begrenzt und sagt `truncated`, wenn sie gekürzt wurde.
`/api/notices` trägt `ai_config_rev`; ändert sich der Wert, holt die Integration
`/api/ai/config` neu. `/api/health` und `/api/notices` melden die Fähigkeit `"ai"`.

## `/api/card/*` — Lovelace-Karte (Port `8127`)

Routen für die Karte der Integration (`custom:zeitarchiv-card`); implementiert in `app/card_routes.py`. Anders als die
Ingress-internen Abfrage-Routen prüfen sie den API-Token, denn der Port ist von außen erreichbar. Jede Route hat in
`nginx.conf` einen eigenen exakten `location =`. Die Fähigkeiten stehen in `/api/health` (`cards`, `card_series`, `card_spark`, `card_table`,
`card_elements`).

| Endpunkt | Zweck |
|---|---|
| `GET /api/card/items` | gespeicherte Charts und Tabellen für die Auswahl |
| `GET /api/card/chart?id=`, `GET /api/card/table?id=` | ein Chart mit Daten bzw. eine gespeicherte Vergleichstabelle |
| `GET /api/card/entities`, `GET /api/card/series` | archivierte Entitäten und Daten ohne gespeichertes Chart |
| `GET /api/card/spark` | kurze Reihe für die Verlaufslinie unter einer Kachelkarte |
| `GET /api/card/elements` | die Dashboard-Bausteine, die in dieser App eingerichtet sind, mit ihren Optionen |
| `GET /api/card/element?key=` | ein Baustein mit seinen Zahlen |

`/api/card/element` nimmt den Schlüssel (`energie.kennzahlen`, `wetter.matrix` …) und feste Wörter als Optionen:
`columns`, `vorjahr`, `mode` (`bis_jetzt`/`komplett`), `at`, `role`, `years`, `group`, `metric`, `range`
(`day`/`week`/`month`/`year`), `offset` (0 bis −60), `side`, `values`, `sparkline`, `limit` (1 bis 20). Was ein Baustein
nicht kennt, ignoriert er. Die Antwort trägt `renderer`, `kind` (`table`, `chart`, `kpi`) und die Zahlen derselben
Funktionen wie die Dashboards (`app/card_elements.py`); gezeichnet wird in der Karte. Ist der Baustein nicht eingerichtet,
antwortet die Route `409` mit dem Grund, bei unbekanntem Schlüssel `404`, bei ungültigen Angaben `400`.

## `GET /api/energy/months` — Energiebilanz je Monat (Port `8127`)

Für andere Integrationen, die ältere Jahre zeigen wollen, als die Langzeitstatistik von Home Assistant reicht
(`app/energy_routes.py`). Prüft den API-Token (der Lese-Token bekommt `403`), Fähigkeit `energy_months`. `year` wählt das Kalenderjahr.

Die Antwort trägt `first_day` (erster Tag mit Daten), `tz` (Zeitzone, nach der die Monate geschnitten sind), `currency` und `months`: je Monat mit Daten `month` (`2025-11`), in kWh `pv`,
`house`, `import`, `export`, `battery_in`, `battery_out` sowie die Beträge `import_cost`, `avoided_cost` und `feed_in`. Es
sind die Zahlen des Energiedashboards. `null` heißt: nicht eingerichtet, oder für einen Teil des Monats fehlt der Preis.

`409`, wenn das Energiedashboard nicht eingerichtet ist, `429`, wenn schon eine solche Abfrage läuft.

## `GET /api/energy` — Energiezähler je Stunde, Tag, Monat oder Jahr (Port `8127`)

Für andere Integrationen, die einzelne Zähler über ältere Zeiträume zeigen wollen, als die Langzeitstatistik von Home
Assistant reicht, z. B. die Wallbox (`app/energy_routes.py`, gerechnet in `app/energy_series.py`). Prüft den API-Token (der Lese-Token bekommt `403`),
Fähigkeit `energy`. Für die Bilanz (PV, Bezug, Einspeisung, Haus, Preise) bleibt `/api/energy/months` zuständig; diese
Route liefert einzelne Entitäten, mit oder ohne Rolle im Energiedashboard. Das Energiedashboard muss dafür nicht
eingerichtet sein.

```
GET /api/energy?entity_id=sensor.wallbox&entity_id=sensor.netz&resolution=day&from=2025-03-01&to=2025-04-01&tz=Europe/Berlin
```

| Parameter | Bedeutung |
|---|---|
| `entity_id` | 1 bis 16 Entitäten, als wiederholter Parameter |
| `resolution` | `hour`, `day`, `month` oder `year` |
| `from`, `to` | halboffenes Intervall `[from, to)`, Schreibweise je Auflösung (siehe unten) |
| `tz` | IANA-Zeitzone für Tage, Monate und Jahre; ohne Angabe die Zeitzone der App |
| `gaps` | `1` (Standard) oder `0`; bei `0` fehlt das Feld `gaps` je Entität, alles andere bleibt gleich |

Grenzen je Auflösung:

| `resolution` | `from`/`to` | Abschnitte |
|---|---|---|
| `hour` | UTC-Sekunden auf voller Stunde (`1740787200`) oder ein Datum `YYYY-MM-DD` (Tagesbeginn in `tz`) | UTC-Stunden |
| `day` | `YYYY-MM-DD` | lokale Tage in `tz` (23 oder 25 Stunden bei Zeitumstellung) |
| `month` | `YYYY-MM` | lokale Monate in `tz` |
| `year` | `YYYY` | lokale Jahre in `tz` |

Bei `hour` sind die Abschnitte immer UTC-Stunden; in Zonen mit halbem Stundenversatz (z. B. `Asia/Kolkata`) liegt
Mitternacht nicht auf einer UTC-Stunde, ein Datum als Grenze ergibt dort `400`. Jahre 1970 bis 2200, höchstens 9.000
Abschnitte je Anfrage und höchstens 20.000 Werte (Abschnitte × Entitäten), also etwa ein Monat in Stunden für 16 Zähler.

Gerechnet wird einmal der Zuwachs je UTC-Stunde (in Zonen mit Viertel- oder Halbstunden-Versatz je UTC-Viertelstunde);
Tage, Monate und Jahre sind Summen davon. Die Stunden eines Tages ergeben deshalb immer den Tag, die Tage den Monat.
Quelle ist die Stunden-Stufe des Rollups, wo es sie gibt (Rollen des Energiedashboards, abgeschlossene Monate) und sie
nach der aktuellen Zählerregel gebaut ist, sonst die Rohwerte, vollständig und ohne als gelöscht markierte Werte. Beide
Wege rechnen mit derselben Regel (`app/storage/counter_rule.py`) und ergeben dieselben Stunden.

Der Zuwachs ist die Differenz des Zählerstands zum vorigen Wert; der erste Wert eines Zählers zählt 0 (Anfangsstand).
Rückgänge je nach `state_class`:

- `total_increasing` wie die Langzeitstatistik von Home Assistant: Fällt ein Wert unter 90 % des vorigen, beginnt ein
  neuer Zyklus bei 0 und der neue Wert zählt ganz (100 → 0,8 ergibt 0,8). Ein kleinerer Rückgang ist kein Rücksetzer
  und zählt **negativ** (100 → 99,5 → 100,2 ergibt −0,5 und +0,7). **Einzelne Stunden (und selten Tage) können deshalb
  negativ sein**; wer nur Zuwächse zeigen will, kappt selbst, wie Home Assistant in seiner Energieansicht.
- `total` und Zähler ohne `state_class`: ein Rückgang zählt 0, der Anfangsstand nach einem Rücksprung geht verloren.

Bekannte Abweichungen zu Home Assistant: Bei `total` rechnet Home Assistant netto (Rückgänge zählen negativ) und
beginnt bei einem neuen `last_reset` einen neuen Zyklus; das Archiv kennt `last_reset` nicht und bleibt hier bei
„Rückgang zählt 0“. Negative Zählerstände verwirft Home Assistant bei `total_increasing`, das Archiv rechnet mit ihnen.
Und Home Assistant sieht nur die Werte, die der Recorder hat: Der Wertänderungsfilter des Archivs (bei Energiezählern
nie gröber als 1 Wh) kann einzelne Stunden um Bruchteile einer Wh verschieben.

```json
{"spec_version": 1, "tz": "Europe/Berlin", "unit": "kWh", "resolution": "day", "from": "2025-03-01", "to": "2025-04-01",
 "buckets": ["2025-03-01", "2025-03-02", …],
 "entities": {
   "sensor.wallbox": {"status": "ok", "source_unit": "Wh", "aggregation": "sum",
     "rule": "ha_total_increasing", "rollup_current": false,
     "first_ts": 1684015200.0, "last_ts": 1741600000.0, "ended": false,
     "values": [0.0, 12.4, …], "complete": [true, true, …],
     "covered_from": 1684015200.0, "complete_until": 1741600000.0,
     "gaps_known_since": 1735689600.0, "gaps": [[1740990000.0, 1741004400.0]]}}}
```

`buckets` nennt den Beginn jedes Abschnitts: UTC-Sekunden bei `hour`, sonst das lokale Datum, den Monat oder das Jahr.
`values` und `complete` haben je Entität dieselbe Länge.

- `values`: kWh je Abschnitt. `null` vor dem ersten Wert, nach dem letzten Wert eines beendeten Zählers, in der Zukunft
  und für einen Abschnitt, der ganz in einer bekannten Lücke liegt; `0.0` heißt: Daten vorhanden, kein Zuwachs. Bei
  `total_increasing` kann ein Wert negativ sein (siehe oben).
- `rule`: die Zählerregel der Entität, `ha_total_increasing` (`total_increasing`, wie Home Assistant) oder `clip`
  (sonst, Rückgang zählt 0); siehe oben.
- `rollup_current`: `true`, wenn mindestens ein Monat der Antwort aus der Stunden-Stufe des Rollups nach dieser Regel
  kam; `false`, wenn alles aus den Rohwerten gerechnet ist (keine Stunden-Stufe, laufender Monat, Viertelstunden-Raster,
  oder das Rollup ist noch nach einer älteren Regel gebaut). Die Werte sind in beiden Fällen dieselben.
- `ended`: die Entität ist als historisch markiert oder hat seit sieben Tagen keinen Wert mehr geschickt.
- `complete`: der Abschnitt liegt ganz im bekannten Bereich (ab `covered_from`, bis `complete_until`) und keine bekannte
  Lücke reicht über eine seiner Grenzen. Eine Lücke ganz innerhalb des Abschnitts ändert seine Summe nicht (der Zuwachs
  landet beim Wert, der sie beendet). Der laufende Abschnitt ist nie vollständig.
- `covered_from` = `first_ts`, der erste gespeicherte Wert. `complete_until`: der zuletzt empfangene Wert (auch ein vom
  Filter verworfener), höchstens jetzt.
- `gaps`: Empfangspausen `[Start, Ende]` (UTC-Sekunden), die länger sind als die Lücken-Schwelle der Entität, ab
  `gaps_known_since`. Steht die Schwelle auf „Aus“ oder gibt es noch keine Aufzeichnung, sind `gaps` leer und
  `gaps_known_since` ist `null`: Über Lücken ist dann nichts bekannt. Mit `gaps=0` fehlt das Feld ganz; `values`,
  `complete`, `complete_until` und `gaps_known_since` berücksichtigen die Lücken trotzdem.

Andere `status` kommen ohne Werte (`values: []`, `rule: null`, `rollup_current: false`), mit `source_unit`, soweit
bekannt:

| `status` | Bedeutung |
|---|---|
| `unknown` | Entität nicht im Archiv oder noch ohne Wert |
| `not_energy_counter` | kein Zähler (Messwert, Leistung, Schalter, Zustand) |
| `unit` | Zähler, aber keine Energieeinheit (Wh, kWh, MWh), z. B. `m³` |

`400` bei ungültiger Entitäts-ID, Auflösung, Zeitzone, Grenze, `gaps` oder zu großer Anfrage (geprüft nach dem Token),
`409`, wenn der Dienst des Energiedashboards fehlt, `429`, wenn schon eine solche Abfrage läuft und nach 5 Sekunden
Warten noch nicht fertig ist. Eine unbekannte Entität ergibt `200`
mit `status` `unknown`, nicht `404`.

### Wer fragt: `X-Zeitarchiv-Caller`

Andere Integrationen rufen beide Energie-Routen über den Client der Zeitarchiv-Integration auf
(`entry.runtime_data.client.get_energy(...)` bzw. `get_energy_months(...)`). Mit `caller="Name 1.0"` nennen sie sich; die
Integration schickt das als Kopf `X-Zeitarchiv-Caller` mit (Buchstaben, Ziffern, Leerzeichen, `._/-`, höchstens 64
Zeichen). Die App zählt damit unter Einstellungen → Verbindung → „Abfragen über die Integration“ je Abnehmer
(`app/consumers.py`); ohne Namen zählt die Abfrage nach ihrer Art. Auf Antwort und Berechtigung hat der Kopf keinen
Einfluss.

## Export-API für Skripte und Grafana (Port `8127`)

Lesender Zugriff auf das Archiv (`app/export_api.py`, Routen in `app/export_api_routes.py`), nur mit dem
[Lese-Token](#lese-token-für-skripte) und nur für freigegebene Entitäten. Gedacht für Skripte (`curl`, Python, Node-RED)
und Grafana (Infinity-Plugin). Formate `long` und `wide`, Auflösungen `raw`, `1min`, `5min`, `15min`, `1h`, `1d` und `1M`.

- Jede Antwort trägt den Kopf `X-Zeitarchiv-Api-Version: 1`.
- Zeiten gehen als Unix-Zeit hinein (Sekunden; Werte ab 10¹¹ gelten als Millisekunden, wie Grafana sie mit
  `${__from}`/`${__to}` schickt) und kommen als `ts` (Unix-Zeit) und `time` (ISO 8601 **mit Versatz**) zurück.
- Fehler: `{"detail": {"code": "…", "message": "…"}}`. `message` ist immer Englisch; Skripte werten nur `code` aus.

### `GET /api/v1/export/entities`

Was der Lese-Token sehen darf, nach `entity_id` sortiert:

```json
{"api_version": "1", "time_zone": "Europe/Berlin", "entities": [
  {"entity_id": "sensor.strom", "name": "Strom", "kind": "counter", "unit": "kWh",
   "default_agg": "delta", "aggs": ["delta"],
   "first_ts": 1793487600, "first": "2026-11-01T00:00:00+01:00",
   "last_ts": 1793595600, "last": "2026-11-02T06:00:00+01:00"}
]}
```

`kind`: `measurement` (Messwert), `counter` (Zähler), `switch` (Schalter), `state` (Zustand). `unit` ist die gespeicherte
Einheit der Entität; der Export rechnet nicht um (anders als `/api/energy`).

### `GET /api/v1/export/query`

| Parameter | Pflicht | Werte | Standard |
|---|---|---|---|
| `entity_ids` | ja | durch Komma getrennt, höchstens 16 | – |
| `start`, `end` | ja | Unix-Zeit in s oder ms, halboffen `[start, end)` | – |
| `resolution` | nein | `auto`, `raw`, `1min`, `5min`, `15min`, `1h`, `1d`, `1M` (Kalendermonat) | `auto` |
| `agg` | nein | `mean`, `min`, `max` (Messwert), `delta` (Zähler), `on_time` (Schalter) | je Art `default_agg` |
| `format` | nein | `long` (eine Zeile je Wert), `wide` (eine Spalte je Entität) | `long` |
| `max_points` | nein | 1 bis 20 000, mindestens die Zahl der Entitäten | 5 000 |
| `tz` | nein | IANA-Name; wirkt nur auf `1d` und `1M` | Zeitzone der App |

- `auto` nimmt die feinste Stufe von `1min` bis `1h`, bei der die Abschnitte mal Zahl der Entitäten höchstens
  `max_points` sind, sonst `1d`; nie `1M`, längere Fenster kommen in Teilen. Ein Tag ergibt `1min`, eine Woche `5min`.
  Nur Zustände: `raw`.
- `1min` bis `1h` liegen in absoluter Zeit: ein Umstellungstag hat 23 oder 25 Stunden (92 oder 100 Viertelstunden),
  `time` bleibt durch den Versatz eindeutig. `1d` und `1M` beginnen um Mitternacht in `tz`.
- Jeder Abschnitt, der `[start, end)` berührt, kommt ganz; `start` und `end` der Antwort nennen das ausgerichtete Fenster.
- Werte je Art:
  - Messwert: `value` nach `agg`, dazu immer `min` und `max`. `1min`/`5min`/`15min` nach Dauer aus den Rohwerten wie
    die Charts in der Ansicht Stunde und Tag, `1h` wie in den Charts, `1d` wie im Wetterdashboard (Ø der
    Stunden-Ø, echte Min/Max), `1M` wie die Linien der Jahresansicht.
  - Zähler: `raw` sind die Zählerstände; sonst der Verbrauch je Abschnitt (`agg` `delta`), dieselben Zahlen wie
    im Energiedashboard, in der Einheit der Entität.
  - Schalter: `raw` als `1`/`0`; sonst die Einschaltdauer in Sekunden (`unit` `s`, `agg` `on_time`).
  - Zustand: nur `raw`, `value` ist der Zustand als Text (`"heat"`, `"unavailable"`).
- Zeilen mit `raw` haben kein `agg`, `min` und `max`.
- Leere Abschnitte fehlen (vor dem ersten Wert, nach dem Ende einer Entität, in der Zukunft, ganz in einer bekannten Lücke).
  Ein Zähler ohne Verbrauch oder ein ganz ausgeschalteter Schalter ergibt `0`.
- `flags` ist für später reserviert (z. B. Ausfall, bereinigt) und fehlt in dieser Fassung.

```json
{"api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin",
 "start": 1793487600, "end": 1793660400, "complete_until": 1794308400, "next_start": null,
 "data": [
  {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "entity_id": "sensor.strom", "name": "Strom",
   "unit": "kWh", "agg": "delta", "value": 1.5}
 ]}
```

**`format=wide`:** eine Zeile je Zeitpunkt, eine Spalte je Entität; nur mit fester Auflösung (`raw` ergibt
`resolution_not_supported`). `columns` beschreibt die Spalten. Schlüssel ist die unveränderte `entity_id`; Messwerte
bekommen dazu `<entity_id>.min` und `<entity_id>.max`. Eine Zeile gibt es, sobald mindestens eine Entität dort einen
Wert hat; die übrigen Spalten sind `null`. Die Hülle ist dieselbe wie bei `long`, `max_points` zählt Werte (Zeilen mal
Entitäten, Min/Max nicht extra).

```json
{"api_version": "1", "resolution": "1d", "time_zone": "Europe/Berlin",
 "start": 1793487600, "end": 1793660400, "complete_until": 1794308400, "next_start": null,
 "columns": [
  {"key": "sensor.strom", "entity_id": "sensor.strom", "name": "Strom", "unit": "kWh", "agg": "delta"},
  {"key": "sensor.temp", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "mean"},
  {"key": "sensor.temp.min", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "min"},
  {"key": "sensor.temp.max", "entity_id": "sensor.temp", "name": "sensor.temp", "unit": "°C", "agg": "max"}],
 "data": [
  {"time": "2026-11-01T00:00:00+01:00", "ts": 1793487600, "sensor.strom": 1.5,
   "sensor.temp": null, "sensor.temp.min": null, "sensor.temp.max": null}
 ]}
```

Die Punkte in den Spaltennamen liest JSONPath ohne Anführungszeichen als Verschachtelung: in Infinity und `jq` daher
`$["sensor.strom"]` bzw. `jq '.data[]["sensor.strom"]'` schreiben.

**`complete_until`:** Bis hierhin sind alle Werte endgültig, höchstens jetzt. Ein Abschnitt, der danach endet, ist
vorläufig (laufende Stunde, laufender Tag); wer Werte speichert, holt ihn später noch einmal. Messwerte zählen bis zu
ihrem letzten empfangenen Wert. Zähler, Schalter und Zustände meldet Home Assistant nur bei einer Änderung: Für sie gilt
der letzte Wert, der von Home Assistant überhaupt ankam (solange etwas ankommt, steht die Verbindung). Beendete
Entitäten zählen nicht mit.

**In Teilen abholen:** `data` ist nach Zeit, dann nach Entität sortiert. Bekäme die Antwort mehr als `max_points` Zeilen,
endet sie vor einem Zeitpunkt, und `next_start` nennt, wo es weitergeht; Zeilen mit gleicher Zeit landen nie in zwei
Teilen. Erneut mit `start=next_start` fragen, bis `next_start` `null` ist:

```python
import requests

URL = "http://homeassistant.local:8127/api/v1/export/query"
AUTH = {"Authorization": "Bearer zr_…"}
rows, start = [], 1672527600
while start is not None:
    body = requests.get(URL, headers=AUTH, timeout=60, params={
        "entity_ids": "sensor.strom", "start": start, "end": 1798758000, "resolution": "1h"}).json()
    rows += body["data"]
    start = body["next_start"]
```

```bash
curl "http://homeassistant.local:8127/api/v1/export/query?entity_ids=sensor.strom&start=1796079600&end=1798758000&resolution=1d" \
  -H "Authorization: Bearer zr_…"
```

**Grafana (Infinity):** Typ JSON, URL `…/api/v1/export/query?entity_ids=…&start=${__from}&end=${__to}`, Root/Rows `data`,
Spalte `time` als Zeit, `value` als Zahl; Kopf `Authorization` in der Datenquelle. Grafana als App in Home Assistant
erreicht Zeitarchiv unter `http://c1c17729-zeitarchiv:8127` (nicht `localhost`); diese Adresse unter „Allowed hosts“
eintragen. Die Zeitzone des Dashboards verschiebt nur die Anzeige: Tagesbalken richten sich nach `tz`.

| HTTP | `code` | Wann |
|---|---|---|
| `401` | `unauthorized` | Token fehlt oder ist falsch, Lesezugriff aus |
| `403` | `integration_token` | Token der Integration statt Lese-Token |
| `400` | `bad_parameter` | fehlender oder ungültiger Wert |
| `400` | `too_many_entities` | mehr als 16 Entitäten |
| `400` | `agg_not_supported` | `agg` passt nicht zur Art, z. B. `delta` auf einem Messwert |
| `400` | `resolution_not_supported` | Zustand ohne `raw`, `wide` mit `raw` |
| `404` | `unknown_entity` | unbekannt **oder** nicht freigegeben (absichtlich gleich) |
| `429` | `busy` | schon zwei Abfragen laufen und keine wird binnen 5 s frei; mit `Retry-After` |
| `503` | `demo_mode` | Zeitarchiv läuft im Demo-Modus (vor der Token-Prüfung) |

Parameter werden erst nach dem Token geprüft.

### `GET /api/v1/export/readings`

Zählerstände zu einem Zeitpunkt: je Zähler der letzte gespeicherte Wert bis dahin, nie interpoliert.

| Parameter | Bedeutung |
|---|---|
| `date` | `JJJJ-MM-TT`, gemeint ist das Ende dieses Tages (Zeitzone der App); nicht in der Zukunft |
| `at` | statt `date`: Unix-Zeit in Sekunden oder Millisekunden |
| `entity_ids` | optional, kommagetrennt, nur Zähler; ohne die Angabe die freigegebenen Zähler der Seite „Zählerstände“ |

Ohne `date` und `at` gilt jetzt. Antwort: `at_ts`, `at`, `time_zone` und `meters` mit `entity_id`, `name`,
`meter_number`, `unit`, `value`, `ts`, `time` (`value` ist `null`, wenn es bis dahin keinen Wert gibt).
Fehler zusätzlich: `400` `not_a_counter`.

Bei `date` ist `at` der Beginn des Folgetags (= Ende des Stichtags). `entity_ids` höchstens 16.

### `GET /api/v1/export/report`

„Verbrauch im Zeitraum“ für die freigegebenen Zähler der Seite „Zählerstände“.

| Parameter | Bedeutung |
|---|---|
| `period` | `month` (Vorgabe), `quarter` oder `year` |
| `date` | `JJJJ-MM-TT`, ein Tag im gewünschten Zeitraum; ohne Angabe der letzte abgeschlossene |
| `from`, `to` | statt `period`/`date`: freier Zeitraum, beide Tage zählen mit |

Antwort: `from`, `to`, `running`, `time_zone`, `meters` mit `entity_id`, `name`, `meter_number`, `unit`, `start`,
`end`, `gain`, `prior`, `change_percent`, `note` (fehlende Werte sind `null`) und `text`: derselbe Inhalt als fertiger
Text in der Sprache der App. Unklare Zeiträume ergeben `400` `bad_parameter`.

### `GET /api/v1/export/openapi.json`

Maschinenlesbare Beschreibung (OpenAPI 3.1) von `/api/health` und dem Export, zum Import in Postman, Insomnia oder einen
Client-Generator. Ohne Token, weil sie keine Daten enthält; `404` (`not_found`), solange der Lesezugriff aus ist,
`503` (`demo_mode`) im Demo-Modus. Die Beschreibung entsteht aus den Routen selbst und kann also nicht veralten; das
Bearer-Schema `readToken` steht für den Lese-Token.

```bash
curl -s http://homeassistant.local:8127/api/v1/export/openapi.json
```

### Grafana (Infinity)

Einstellungen → Verbindung → API-Zugriff (nur lesen) → **Beispiele** zeigt die fertigen Adressen dieses Systems
(Hostname und IP vom Supervisor, für die Grafana-App der interne Name dieser App) und die erste freigegebene Entität.

1. Plugin **Infinity** installieren (ID `yesoreyeram-infinity-datasource`; in der Grafana-App von Home Assistant unter
   `plugins` genau so eintragen, `infinity` allein findet Grafana nicht), Datenquelle anlegen.
2. Authentifizierung **Bearer Token** mit dem Lese-Token. Unter **Allowed hosts** die Adresse eintragen:
   - Grafana als App auf demselben Home Assistant: `http://<interner Name der App>:8127` (steht in den Beispielen; nur im
     internen Netz von Home Assistant gültig).
   - Grafana woanders: `http://<hostname>.local:8127` oder die IP-Adresse.
3. Abfrage: Typ **JSON**, Parser **Backend**, Quelle **URL**:
   `…/api/v1/export/query?entity_ids=sensor.x&start=${__from}&end=${__to}&format=wide&tz=Europe/Berlin`.
   Grafana schickt `${__from}`/`${__to}` in Millisekunden, die API erkennt das. Ohne `resolution` wählt sie die feinste
   Stufe, die in eine Antwort passt.
4. Root-Selektor `data`. Spalten leer lassen, dann übernimmt Infinity alle; eine einzelne Spalte, deren Name Punkte
   enthält (`sensor.x`, `sensor.x.min`), als `$['sensor.x']` angeben.

### API ausprobieren

Einstellungen → Verbindung → API-Zugriff (nur lesen) → **API ausprobieren** öffnet bei eingeschaltetem Lesezugriff
Swagger UI mit derselben Beschreibung: oben „Authorize“, Lese-Token eintragen, dann bei einer Abfrage „Try it out“.
Die Seite gibt es nur in der App; die Abfragen gehen über Ingress an dieselben Routen (Home Assistant reicht den Kopf
`Authorization` durch). Der Token bleibt nur bis zum Verlassen der Seite im Browser. Swagger UI liegt in der App selbst,
nichts wird von außen geladen. Die Standardseiten von FastAPI (`/docs`, `/redoc`, `/openapi.json`) gibt es nicht.

## Fehlerformate

FastAPI-Standard: `4xx`/`5xx` mit `{"detail": "..."}`. Auth-Fehler immer
`401`. Validierungsfehler (Pydantic) `422`. Zu große Batches/Abfragen `413`.
Beim Speichern von Dashboards, Charts und Tabellen: bereits vergebener Name
`409`, zu langer Name `400` (siehe [data-model.md](data-model.md#eindeutige-namen-dashboards-saved_charts-saved_tables)).
Die `detail`-Meldung ist in beiden Fällen für die direkte Anzeige in der
Oberfläche formuliert.

### Sprache der Fehlertexte

Die Texte (`detail` sowie Titel und Beschreibung der Meldungen aus
`/api/notices`) kommen in der Sprache der Anfrage:

1. Steht die Einstellung `language` fest auf Deutsch oder Englisch, gilt sie.
2. Bei „Automatisch“ (Standard) entscheidet der Header `Accept-Language`
   (`en`, `en-GB`, `de-DE` …).
3. Ohne passenden Header — also bei Skripten, die keinen senden — antwortet die
   App auf **Deutsch**. Wer englische Texte will, sendet `Accept-Language: en`.

Die Integration sendet die Sprache von Home Assistant mit, damit
Reparaturmeldungen und Sensor-Attribute in dessen Sprache erscheinen.
Ausgenommen sind Fehler, die FastAPI selbst erzeugt: Validierungsfehler (`422`,
Liste statt Text), „Not Found“ und „Method Not Allowed“ sind immer englisch.
Für die Auswertung in Skripten ist der HTTP-Status maßgeblich, nicht der Text.
