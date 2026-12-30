# Datenmodell

*[English version](en/data-model.md)*

Zeitreihen-Rohdaten leben in Dateien (CSV/Parquet); alles Strukturelle
(Metadaten, gespeicherte Charts/Tabellen/Dashboards, Einstellungen, Job-
Historie) liegt in einer einzigen SQLite-Datei, `index.sqlite`. Diese Trennung
ist zentral: Rohdaten wachsen unbegrenzt und werden nie in SQLite gehalten,
der Index bleibt dadurch klein und schnell abfragbar.

## Verzeichnislayout

```text
$ZEITARCHIV_DATA_DIR/
  index.sqlite            SQLite-Index (siehe unten)
  hot/
    <entity_id>-<YYYY-MM>.csv       laufender Monat, unkomprimiert, append-only
  archive/
    <entity_id>/
      <YYYY-MM>.parquet             abgeschlossene Monate, zstd-komprimiert
  rollup/
    <entity_id>/
      stunde.parquet | tag.parquet   feine Rollup-Stufe (siehe unten)
      monat.parquet
      jahr.parquet
  backups/                          erzeugte, herunterladbare ZIP-Backups
  symcon_import/, csv_import/       temporäre Upload-Zwischenablage (nicht Teil des Backups)
```

Alle Pfade werden über `storage/paths.py` aufgelöst, das jede Entity-ID gegen
`^[a-z][a-z0-9_]*\.[a-z0-9_]+$` validiert und jeden konstruierten Pfad per
`Path.resolve()` gegen Verlassen des jeweiligen Storage-Bereichs prüft (auch
über bereits vorhandene Symlinks). Kein Code-Pfad baut Dateinamen aus
Nutzereingaben ohne diese Validierung.

Eine leere Parquet-Datei (0 Bytes, etwa nach hartem Abbruch beim Schreiben) ist kein
gültiges Parquet. `paths.parquet_files()` lässt sie aus jeder Dateiliste weg, sie zählt wie
eine fehlende Datei und blockiert weder Neuaufbau noch Abgleich oder Energiedashboard;
gewarnt wird je Pfad einmal pro Prozess (`event=empty_parquet_skipped`).

## Hot Buffer (laufender Monat)

- Format: CSV, eine Zeile `ts,value[,event_id[,min_value,max_value]]` pro
  Messpunkt. `min_value`/`max_value` stehen nur bei Zeilen, die die
  Auflösung als Ø mehrerer Rohwerte eines Zeitfensters geschrieben hat
  (Standard-Entitäten, siehe unten) — bei jeder anderen Zeile leer, und bei
  älteren Zeilen ohne die beiden Spalten liest `hotbuffer.iter_records()`
  sie als `None` nach.
- Bewusst **unkomprimiert**: Parquet lässt sich nicht beliebig fortlaufend
  anhängen; ein Absturz mitten im Schreiben macht ein CSV nicht unlesbar,
  eine Parquet-Datei ohne Footer schon.
- Ein neuer Wert landet immer hier, nie direkt im Archiv.
- Live-Abfragen des laufenden Zeitraums lesen und aggregieren diese Datei
  direkt (kein Rollup existiert für unabgeschlossene Perioden).

## Auflösung (Schreib-Drossel)

`Index.should_accept_write()` entscheidet vor jedem Schreiben, ob ein
eintreffender Wert überhaupt in den Hot Buffer wandert — abhängig von
`entities.resolution` und, seit 0.98.0, vom Aggregationstyp:

- **Zähler:** festes Uhrzeit-Raster (`ceil(ts/interval)*interval`) statt
  relativ zum zuletzt gespeicherten Wert — kein Phasendrift mehr nach
  Neustarts/Verbindungsaussetzern. Werte zwischen zwei Rasterpunkten werden
  verworfen, nicht gemittelt (Teleskopsumme bleibt exakt).
- **Standard:** kein Verwerfen mehr, sondern `storage/resolution.py` —
  jeder Rohwert wird sofort in den Hot Buffer geschrieben (nie im RAM
  gepuffert, dadurch neustart-sicher); beim Überschreiten der nächsten
  Fenstergrenze fasst ein Hintergrund-Mechanismus die Rohzeilen des
  abgeschlossenen Fensters zu einer Ø/Min/Max-Zeile zusammen (Zeitstempel
  = Fenster-**Ende**, nicht -Anfang). Das Ø ist nach Dauer gewichtet. Gilt danach
  ein anderer Wert weiter, folgt eine **Haltezeile**: der letzte Rohwert, 1/1024 s
  hinter dem Fensterende (`rollup.CARRY_OFFSET`, erkannt mit `rollup.is_carry()`).
  Sie zählt für das Mittel, aber nicht als Meldung, und entfällt, wenn das nächste
  Fenster direkt anschließt. Sicherheitsnetz für verstummte
  Entitäten: `_flush_stale_resolution_windows()`, alle 5 Minuten im
  Wartungsplaner geprüft.
- **Switch:** `resolution` fest auf `raw` gesperrt (Formularfeld
  deaktiviert, Server validiert zusätzlich) — ein echter Zustandswechsel
  darf nie durch ein Zeitfenster verworfen werden. Duplikate (unveränderter
  Zustand) fängt weiterhin der unabhängige, zeitfensterfreie
  `should_accept_value()` ab.

## Rotation (Hot → Archiv)

`storage/rotate.py`: beim ersten Schreibvorgang einer Entität in einen neuen
Kalendermonat (oder manuell unter **Housekeeping → Rotation**) wird die
Hot-Datei des/der Vormonate(s) als Parquet ins Archiv geschrieben, ihre
Rollup-Zeilen berechnet (`rollup.append_completed_month()`), und die
Hot-CSV-Datei gelöscht. Eine Entität, die aufhört zu senden, würde ihre
letzte Hot-Datei sonst nie automatisch archivieren — daher der manuelle
Nachzieh-Mechanismus.

Gibt es für den Monat schon ein Archiv (verspätete Werte legen die Hot-Datei
eines vergangenen Monats neu an), wird es **ergänzt**: beide Bestände nach Zeit
zusammengeführt, vollständig identische Zeilen nur einmal, die Rollup-Zeilen des
Monats über `rollup.replace_month()` aus dem Ergebnis neu berechnet. Das
Archiv wird dabei nie durch die wenigen späten Zeilen ersetzt.

## Rollups (vorberechnete Aggregate)

Nur **abgeschlossene** Perioden werden vorberechnet; die laufende Periode
berechnet `query.py` immer live aus dem Hot Buffer. Bucket-Größe hängt vom
Aggregationstyp der Entität ab:

| Aggregationstyp | Persistierte Bucket-Größe | Datei | Bedient |
| --- | --- | --- | --- |
| `counter` (Zähler, `total`/`total_increasing`) | 1 Tag | `tag.parquet` | Woche, Monat |
| `standard` / `switch` (Messwert/Schalter) | 1 Stunde | `stunde.parquet` | Woche, Monat |

(Die feineren Buckets der Stunden- und Tagesansicht, 1 bzw. 5 Min. bei
Messwerten und 5 Min. bzw. 1 Std. bei Zählern, werden nicht persistiert,
sondern live aus dem Hot Buffer bzw. dem Archiv berechnet.)

Zusätzlich je Entität `monat.parquet` (bedient Jahr, bei Standard/Schalter
auch Dekade) und nur bei Zählern `jahr.parquet` (bedient Dekade). Jede
Zeile trägt `bucket_start` (Unix-Timestamp UTC) plus, je nach Typ,
`value`/`min_value`/`max_value` (Zähler: Summe bzw. Bucket-Extremwerte;
Standard: Mittelwert bzw. Extremwerte) oder `on_seconds` (Schalter:
Einschaltdauer im Bucket) samt `on_count` (Schalter: Zahl der Einschaltungen, siehe unten). `min_value`/`max_value` werden aus den
tatsächlichen Rohwerten des Buckets berechnet — Vergleichstabellen mit
Aggregation "Min"/"Max" lesen daher das echte Extremum, nicht das Extremum
der Bucket-Durchschnitte.

**Mittelwerte nach Dauer.** `rollup.compute_duration_rollup()` gewichtet jeden Messwert mit der Zeit, die er
galt. Rollup-Zeilen von `standard` tragen dafür zusätzlich `covered_seconds` (abgedeckte Zeit, Gewicht beim
Zusammenfassen) und `reports` (Zahl der Meldungen; 0 heißt, der Wert ist nur gehalten).

- **Halten:** Der letzte Wert gilt weiter, auch über den Monatswechsel. Ändert sich ein archivierter Monat, wird
  deshalb der folgende mitgerechnet (`rollup.following_month_current()`).
- **Ausfälle** stehen in der Tabelle `value_outages` und zählen nicht mit. Ab `entities.outages_since` heißt Stille
  „unverändert“, davor gilt ein Wert höchstens 12 Stunden (der Wert 0: 24 Stunden).
- **Min/Max** kommen nur aus Zeilen mit Meldung (`rollup.rows_for_extremes()`). In Serien tragen gehaltene Punkte
  `held: true` (`query.points_for_extremes()`, im Browser `legend-render.js`).
- **Nachlauf je Monat:** Monate ohne `covered_seconds` rechnet `storage/duration_backfill.py` nach dem Update im
  Wartungsplaner nach (Setting `duration_means_backfill_pending`, je Takt eine Entität, Sperre je Monat). Die Entität
  verlässt die Warteschlange erst, wenn sie fertig ist. Monate ohne Rohdaten bleiben unangetastet. Ein selektiver
  Restore stellt seine Entitäten erneut an.

**Ausgeglichene Zählersprünge.** Die Tabelle `counter_jumps` hält je Eintrag fest, um wie viel (`offset_value`) der
Zuwachs des ersten Werts ab `ts` kleiner zählt. Rohwerte ändern sich nicht, Rückgängig löscht die Zeile.

- **Eine Rechenstelle:** `counter_rule.counter_deltas()` kürzt den Zuwachs, für Rollup und laufenden Monat gleich. In einem
  archivierten Monat wird dessen Rollup beim Ausgleichen und Zurücknehmen neu gerechnet (`storage/counter_jump.py`).
- **`row_value`/`previous_value`** sind die Werte beim Ausgleichen. Passen sie nicht mehr, meldet die Oberfläche den
  Eintrag als veraltet; abgezogen wird höchstens der vorhandene Zuwachs.
- **Sprung über mehrere Werte:** je Schritt ein Eintrag, alle mit demselben `created_at`. Sie werden nur gemeinsam
  zurückgenommen.
- **Teil des Archivs:** keine abgeleiteten Daten, aus Rohwerten nicht wiederherstellbar.
- **Folgemonat:** Der erste Zuwachs eines Monats zählt ab dem letzten Wert davor. Ändert sich ein archivierter Monat,
  rechnet `rollup.following_month_current()` deshalb auch bei Zählern den folgenden mit.

**Einschaltungen (`on_count`).** Bei Schaltern trägt jede Rollup-Zeile zusätzlich `on_count`
(`int32`): wie oft der Schalter im Bucket auf „an“ gewechselt hat. Gezählt wird nur ein
Wechsel; der vom Fensteranfang übernommene Zustand und ein doppelt gemeldetes „an“ zählen
nicht, ohne bekannten Vorzustand zählt das erste „an“. Ein Bucket mit Einschaltung, aber ohne
Dauer bekommt trotzdem eine Zeile.

- **`null` ist „nicht erfasst“, nie 0.** Segmente aus der Zeit vor der Zählung haben die Spalte
  nicht. `rollup.read_rollup_table()` vereinheitlicht das Schema der Segmente, sonst
  verschwände die Spalte, solange das älteste Segment sie nicht kennt. `rollup.sum_counts()`
  ist unbekannt, sobald ein Teil unbekannt ist; eine Teilsumme wäre falsch niedrig.
- **Nachlauf je Monat:** `rollup.backfill_switch_counts()` rechnet jeden archivierten Monat
  ohne die Spalte aus dem Archiv neu (`replace_month()`), nicht den ganzen Rollup — Monate,
  deren Rohdaten es nicht mehr gibt, bleiben unangetastet. Ein Monat gilt als erfasst, wenn sein
  Segment in `monat.parquet` die Spalte hat (`switch_count_months()`).
- **Auslöser:** nach dem Update der Wartungsplaner (Setting `switch_count_backfill_pending`,
  Warteschlange der Schalter; höchstens eine Entität je 30-Sekunden-Takt, vor dem Rechnen aus
  der Liste genommen, damit ein Fehler nicht endlos wiederholt wird) und der Knopf „Aus dem
  Archiv nachrechnen“ in der Entitäts-Konfiguration (`POST /entities/{entity_id}/switch-counts/rebuild`;
  `GET …/switch-counts` liefert den Stand). Beides nur für Schalter (sonst `400`).

**Anfangszustand früherer Monate.** Bei Schaltern und Text-Zuständen gilt bis zum ersten Wechsel eines Monats der
Zustand davor. Früher archivierte Monate können ihn falsch enthalten. `storage/boundary_backfill.py` prüft sie nach dem
Update einmal im Wartungsplaner (Setting `month_start_backfill_pending`, je Takt eine Entität):

- **Vergleich statt Spalte:** Ein falscher Monat ist nur durch Nachrechnen zu erkennen. Verglichen wird ohne Sperre.
  Ersetzt wird ein Monat nur, wenn eine Zeile um mehr als 1 s oder in der Anzahl abweicht, unter der Sperre der Entität.
- **Ausgenommen:** der erste Archivmonat und einer, vor dem Rohwerte fehlen, deren Rollup es noch gibt. Der Zustand davor
  ist dort nicht mehr bekannt.
- **Selektiver Restore:** stellt seine Schalter und Text-Zustände erneut an.

Ein Aggregationstyp-Wechsel einer Entität (selten, z. B. wenn Home Assistant
eine `device_class` ändert) löst `rollup.rebuild_entity_rollups()` aus —
komplette Neuberechnung aus dem Archiv, da die Bucket-Größen nicht kompatibel
sind.

**Zusätzliche Stunden-Stufe für Energiedashboard-Zählerrollen.** Ist eine
`counter`-Entität als Energiedashboard-Rolle zugeordnet (`entities
.hourly_rollup`, automatisch beim Speichern der Energiedashboard-Konfiguration
gesetzt/gelöscht, siehe `energiedashboard_routes.sync_hourly_rollup_flags()`),
schreibt `rollup.append_completed_month()` **additiv** zusätzlich zu
`tag.parquet` auch `stunde.parquet` fort — `tag.parquet` bleibt für diese
Entitäten unverändert bestehen, kein bestehender Lesepfad (Wochen-/Monats-
Balkendiagramm, Aufbewahrung) muss davon wissen. Grundlage für die
wochentagsweise Aggregation des Tageslastprofils (Energiedashboard) über
Monats-/Jahreszeiträume (`query.query_hourly_counter_series()`). Neu
geflaggte Entitäten bekommen ihre bereits archivierten Monate rückwirkend
nachgebaut: eine Warteschlange (Setting
`energiedashboard_hourly_backfill_pending`) wird vom Wartungsplaner mit einer
Entität je 30-Sekunden-Tick abgearbeitet
(`energiedashboard_routes.process_pending_hourly_backfill()`, nutzt
`rollup.rebuild_entity_rollups(..., hourly_rollup=True)`).

**Tagesreihe (`query.query_daily_series()`).** Für Auswertungen über viele Jahre
(Wetterdashboard) verdichtet diese Funktion die feine Rollup-Stufe zu Tageswerten
je lokalem Kalendertag: bei Messwerten Ø, Min und Max, bei Zählern die
Tagessumme, bei Schaltern die Einschaltdauer. Ein Messwert-Tag gilt nur bei
mindestens 18 Stunden mit Werten als belegt (`covered`). Vollständige,
abgeschlossene Kalenderjahre hält ein Speicher-Cache; er prüft bei jedem Aufruf
Name, Änderungszeit und Größe der zwölf Monatssegmente und rechnet neu, sobald
eines davon neu geschrieben wurde (Löschen markierter Werte, Neuberechnung,
Import, Typwechsel). Ein Jahr, dessen Dezember noch nicht rotiert ist, wird nie
zwischengespeichert. Zehn Jahre Stundendaten (rund 87.600 Zeilen) kosten kalt
etwa 0,4 s, aus dem Cache etwa 0,06 s (Messung auf einem Entwicklungsrechner).

## Soft-Delete und Purge

Bereinigung (Ausreißer/Lücken/Duplikate/Wiederholungen markieren) ist
**nie destruktiv**: `deleted_points` in SQLite speichert eine Zeile pro
gelöschtem *Vorkommen* (nicht pro eindeutigem Zeitstempel — ein Duplikat mit
zwei identischen Zeitstempeln lässt sich so gezielt nur einmal entfernen).

- **Ansicht/Abfrage:** `filter_deleted_occurrences()` filtert markierte
  Vorkommen aus jeder Anzeige/Berechnung heraus, ohne die Rohdatei
  anzufassen.
- **Rückgängig:** Löschen aus `deleted_points`, Rohdatei bleibt unverändert
  — jederzeit möglich, solange nicht purged wurde.
- **Purge** (`cleanup.purge_hot_buffer()` / `purge_archived_months()`):
  entfernt die markierten Zeilen physisch. Für den laufenden Monat ein
  CSV-Rewrite; für bereits archivierte Monate ein Parquet-Rewrite **plus**
  Neuberechnung der betroffenen Rollup-Zeilen (`rollup.replace_month()` /
  `remove_month()`). Danach ist der Vorgang endgültig. Manuell über
  **Housekeeping → Speicherplatz** (explizite Bestätigung), oder
  automatisch ab einem einstellbaren Mindestalter der Markierung
  (`older_than`-Parameter, bezogen auf `deleted_points.deleted_at` statt
  auf den Zeitpunkt des Datenpunkts selbst — ein Sicherheitsfenster, damit
  „Rückgängig" eine gerade erst markierte Charge noch zurückholen kann).
- **Verdichten** und **Aufbewahrung** entfernen Markierungen ebenfalls, als
  Nebeneffekt einer Auflösungsänderung bzw. einer Monats-Löschung statt
  eines expliziten Löschvorgangs — siehe unten.

## Verdichten (rückwirkende Kompaktierung archivierter Monate)

Anders als Auflösung (wirkt nur auf neu eintreffende Werte) und Rollups
(Lesepfad, ändert das Archiv nicht): `cleanup.compact_raw_values()`
schreibt einen bereits archivierten Monat tatsächlich neu, mit gröberer
Auflösung — typabhängig (Zähler: letzter Wert je Bucket plus jeder
erkannte Zählerrücksprung als eigene Rohzeile; Standard: Ø nach Dauer/Min/Max je
Bucket, dazu Haltezeilen wie bei der Auflösung; Switch ausgeschlossen). Gesteuert über `entities.compact_target`
(Default `off`), ausgelöst manuell (Bearbeitungsbereich der Entität) oder
automatisch (`background._run_automatic_compaction_if_due()`, Housekeeping
→ Verdichten, höchstens einmal täglich). `compacted_months` verhindert
eine zweite Verdichtung desselben Monats (Standard-Entitäten: nie erneut;
Zähler: nur auf ein noch gröberes Ziel).

Da die Archivdatei beim Verdichten komplett neu geschrieben wird, entfernt
`compact_raw_values()` dabei automatisch auch `deleted_points`-Markierungen
des betroffenen Monats — sonst blieben sie dauerhaft als „Löschmarkierung
ohne passende Rohdatenzeile" liegen (die Zeitstempel, auf die sie zeigen,
existieren nach der Neuberechnung nicht mehr). Ein einmaliger Lauf beim
App-Start (`remove_deleted_points_for_already_compacted_months()`) räumt
denselben Bestand auch für bereits vor diesem Fix verdichtete Monate auf.

## Aufbewahrung (Retention)

Anders als Purge (einzelne, vorher markierte Werte) betrifft Retention ganze,
**nie markierte** Zeiträume: Werte älter als die je Entität konfigurierte
Frist werden bei aktivierter Durchsetzung endgültig gelöscht
(`storage/retention.py`). Arbeitet ausschließlich auf **ganzen Monaten** —
ein archivierter Monat wird komplett gelöscht statt teilweise umgeschrieben,
wodurch Rollup-Zeilen anhand ihres `bucket_start` konsistent mitentfernt
werden können, ohne einen riskanten Parquet-Rewrite. Entitäten mit
Aufbewahrung `unlimited` sind von jeder automatischen Durchsetzung
ausgenommen.

Ein gelöschter Monat kann trotzdem bereits markierte (aber noch nicht
purgte) Zeilen enthalten haben — `enforce_retention_for_entity()` entfernt
deshalb dieselben `deleted_points`-Markierungen mit
(`cleanup.remove_deleted_points_for_month()`, dasselbe Muster wie beim
Verdichten oben), sowohl für komplett gelöschte Archiv-Monate als auch für
per Aufbewahrung abgelaufene Zeilen im laufenden Hot-Buffer-Monat. Anders
als beim Verdichten gibt es für bereits VOR diesem Fix per Aufbewahrung
gelöschte Monate keine Tabelle, die festhält, welche das waren — der
einmalige Nachzieh-Lauf beim App-Start
(`cleanup.remove_deleted_points_with_no_matching_row()`) prüft deshalb
direkt gegen die Realität (Hot Buffer + noch vorhandene Archiv-Monate,
dieselbe Abgleichslogik wie `preview_purge()`) statt gegen eine Monatsliste
— und deckt dadurch auch jede andere, noch unbekannte Ursache für verwaiste
Markierungen mit ab.

## SQLite-Schema (`index.sqlite`)

Migrationen laufen additiv beim Start (`ALTER TABLE ... ADD COLUMN`, geprüft
über `PRAGMA table_info`) — es gibt kein Versions-/Migrationsnummern-System,
jede neue Spalte bekommt einen Default und einen expliziten
Existenz-Check in `Index.__init__()`.

| Tabelle | Zweck |
| --- | --- |
| `entities` | Eine Zeile je bekannter Entität: Aggregationstyp, Auflösung, `compact_target` (Verdichtungsziel, siehe oben), Aufbewahrung, Nachkommastellen, Wertfilter, „Werte ignorieren“ (`ignore_values_enabled`, `ignore_values`), eigener Link (`link_label`, `link_url`), Ausreißer-/Lücken-Schwellen, `first_ts`/`last_ts`/`last_value` (Zustand für Idempotenz- und Filterprüfungen), `row_count`/`size_bytes`/`deleted_count` (für die Statistik, inkrementell gepflegt statt bei jeder Anzeige neu gezählt bzw. gegen `deleted_points` gejoint), „Historisch“ (`historic`, dazu `historic_since`/`historic_rows` als Bezugspunkt für „liefert noch Werte“: Zeitpunkt und Zeilenzahl der Markierung; gesetzt/gelöscht nur über `Index.set_entity_historic`) |
| `deleted_points` | Soft-Delete-Markierungen, siehe oben. Indiziert auf `(entity_id, ts)` und `(entity_id, deleted_at)` |
| `counter_mark_ignored`, `duplicate_auto_ignored` | Zurückgenommene Zeitstempel, die die stündlichen automatischen Läufe (Zählerrückgänge, Duplikate) nicht erneut markieren |
| `entity_states` | Wörterbuch der Zustands-Entitäten: je Entität Index → Text, mit optionaler Bezeichnung und erstem Auftreten |
| `entity_categories`, `entity_category` | Selbst angelegte Kategorien (Name, Reihenfolge, Farbe) und die Zuordnung, höchstens eine je Entität |
| `receive_gaps` | Vorberechnete Empfangspausen je Entität (Lücken-Erkennung) |
| `compacted_months` | Ein Eintrag je bereits verdichtetem Monat (`entity_id, year, month` → `target_resolution`, `compacted_at`) — verhindert eine erneute Verdichtung (siehe oben) und ist Grundlage des Löschmarkierungs-Nachzieh-Laufs beim App-Start |
| `entity_actions` | Log der Korrektur-/Hinzufügen-/Bereinigen-/Verdichten-Vorgänge (Housekeeping → Aktivität): `entity_id` (nullable — Bereinigung/automatisches Verdichten betreffen oft mehrere), `action`/`trigger`/`status`/`rows_affected`, `detail` als freies JSON statt einer Spalte je Aktionstyp |
| `ingested_events` | Idempotenz-Ledger des Schreibpfads (siehe [ingestion.md](ingestion.md)); Einträge älter als 7 Tage werden periodisch geprunt |
| `settings` | Generischer Key-Value-Store: globale Auflösungs-/Aufbewahrungs-Standards, Loglevel, Farbschema, API-Token, sowie **gecachte teure Vorschauen** und **HA-Integrations-Status** (siehe unten) |
| `stats_snapshots`, `memory_snapshots` | Stündliche Schnappschüsse für Statistik-Verlaufsgrafiken |
| `backup_jobs`, `retention_jobs` | Dauerhafte Job-Historie (Status, Fehler, Kennzahlen) — überlebt Neustarts, im Gegensatz zu einem reinen "letzter Lauf"-Zeitstempel. `backup_jobs` ist außerdem Grundlage für `Index.get_last_successful_backup_job()` — das `latest_backup`-Feld in `/api/notices` (siehe [api-reference.md](api-reference.md)) |
| `saved_charts` | Gespeicherte Chart-**Abfragen** (Entitäten + Zeitraum-Einstellungen, Darstellungsoptionen wie `area_fill`, `show_points`), kein Datenschnappschuss — Werte werden bei jedem Aufruf live nachgeladen. `period_anchor` (JJJJ-MM-TT, optional) hält einen festen Zeitraum fest, leer = immer die laufende Periode. `compare_settings` (JSON) ist der gespeicherte Vergleich. `series_colors` (JSON `{entity_id: "palette:N" \| "#rrggbb"}`) hält eigene Serienfarben, fehlender Eintrag = Palettenfarbe nach Position. `series_style` (JSON `{entity_id: {…}}`) hält je Serie Abweichungen vom Standard; `metric` (`count`\|`both`) ist die gewählte Anzeige eines Schalters, fehlt der Schlüssel, folgt die Serie `entities.display_mode` (`onoff`, `time`, `count`, `both`) `chart_areas` (JSON `{"areas": [{"id", "title", "height"}], "members": {entity_id: id}, "bucket": 60…86400 \| "raw"}`) teilt ein Chart in höchstens 8 Bereiche, `{}` = eine Zeichenfläche; `bucket` ist die feste Gruppierung, fehlt sie, gilt „Automatisch“ |
| `saved_tables`, `table_columns`, `table_rows` | Vergleichstabellen: Struktur (Zeilen=Größen, Spalten=Zeiträume) getrennt von `style_json` (rein optische Darstellung, siehe [frontend.md](frontend.md)). `table_rows.aggregation` kennt neben `auto`/`avg`/`min`/`max`/`sum`/`last` auch `count_sum` (Einschaltungen eines Schalters); `table_rows.display_format` (`auto`\|`duration`) zeigt Stunden einer Zeile als „TT hh:mm“, rein optisch |
| `dashboards`, `dashboard_pins` | Mehrere benannte Dashboards (Favorit, Standard, Präziser Modus, Lücken auffüllen, Zeitraum-Navigation, `grid_columns` 3|4 = Kacheln pro Zeile bei breiter Darstellung); eine gemeinsame Pin-Tabelle für Charts, Tabellen, direkt gepinnte Entitäten ("Werte-Kacheln") UND Sektions-Trenner (`item_type`/`item_id`/`item_entity_id`; `item_type='section'` trägt den Sektionsnamen in `title`, ohne eigenen `item_entity_id`), da alle gemeinsam sortiert werden müssen. `dashboards.links` (JSON) hält die verknüpften Dashboards neben dem Titel |

### Eindeutige Namen (`dashboards`, `saved_charts`, `saved_tables`)

Die drei Tabellen führen jeweils eindeutige, höchstens
`MAX_SAVED_NAME_LENGTH` (50) Zeichen lange Namen. Die Prüfung sitzt in
`Index._ensure_valid_name_locked()` und läuft innerhalb derselben
Transaktion wie das `INSERT`/`UPDATE`, das sie absichert — also nicht als
UNIQUE-Constraint in der Tabelle: verglichen wird ohne Groß-/Kleinschreibung
und ohne Randleerzeichen, und zwar mit Pythons `casefold()`. SQLite kennt
ohne ICU-Erweiterung nur ASCII-Faltung und hielte "Küche" und "KÜCHE"
deshalb für verschiedene Namen.

Verletzungen werfen `DuplicateNameError` bzw. `NameTooLongError` (beide
`InvalidNameError`); ein zentraler Exception-Handler in `main.py` übersetzt
sie nach `409` bzw. `400`. Die Duplizieren-Routen umgehen die Kollision
selbst, indem sie über `copy_name_for()` den ersten freien Namen der Reihe
"(Kopie)", "(Kopie 2)" … wählen und den Ursprungsnamen dabei so weit kürzen,
dass der Zusatz noch in die Längengrenze passt.

### Gecachte Vorschauen (`settings`-Tabelle)

Drei rechenintensive Vorschauen (Retention-Übersicht, Duplikat-Übersicht,
Bereinigungsvorschau) sind **nicht** live berechnet, sondern als JSON-Blob
mit `generated_at`-Zeitstempel in `settings` zwischengespeichert und werden
vom Wartungsplaner höchstens stündlich aktualisiert (bzw. sofort erzwungen
nach einer tatsächlichen Aktion wie einem Purge-Klick). Grund: eine naive
Live-Berechnung bei jedem Seitenaufruf skaliert mit der Anzahl markierter
Zeilen × Anzahl Archiv-Monate und wurde bei großen Entitäten (>500k markierte
Zeilen) zum spürbaren Ladezeit-Problem der Einstellungen-Seite (behoben in
0.40.0, siehe `CHANGELOG.md`).

### HA-Integration-Status (`settings`-Tabelle)

Zwei weitere JSON-Blobs, gleiches Grundmuster wie oben, gepflegt von
`app/ha_integration.py`:

- `ha_integration_info` — `{version, last_seen}` der zuletzt gesehenen
  Integrationsversion (aus dem Request-Header `X-Zeitarchiv-Integration-
  Version`, siehe [api-reference.md](api-reference.md)). Bei unveränderter
  Version höchstens alle 5 Minuten neu geschrieben (Throttle gegen unnötige
  Writes bei häufigen `/api/write`-Batches), ein Versionswechsel dagegen
  immer sofort.
- `integration_version_check_cache` — `{checked_at, latest_version}`, die
  auf GitHub veröffentlichte Integrationsversion, höchstens täglich per
  Hintergrundplaner aktualisiert (gleiches Muster wie `version_check_cache`
  für die App-eigene Update-Prüfung).

## Warum kein größeres RDBMS / keine Zeitreihen-DB?

Bewusste Entscheidung aus dem ursprünglichen Konzept: Parquet+zstd liefert
für ausschließlich-append-then-read-Workloads bessere Kompression als eine
Zeilen-DB, benötigt keinen laufenden Datenbank-Server-Prozess, und lässt sich
1:1 als Datei kopieren/sichern. SQLite übernimmt ausschließlich Metadaten und
strukturierte, kleine, oft geänderte Objekte — nie die eigentlichen
Zeitreihen.
