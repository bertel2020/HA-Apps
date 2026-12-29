"""Zentrale Ressourcenlimits für öffentliche und Ingress-Eingaben."""

MAX_WRITE_EVENTS = 1_000

# Grenzen für ein einzelnes Ingest-Event (EventIn in api_routes.py).
#
# Ein Zeitstempel außerhalb dieses Fensters ist kein Messwert, sondern ein
# Fehler an der Quelle: Millisekunden statt Sekunden (2026 wären rund
# 1,79e12, also weit über der Obergrenze), ein Rechenfehler oder ein leeres
# Feld, das als 0 durchgereicht wurde. /api/write ist der Live-Weg aus Home
# Assistant — Historie kommt über die Import-Assistenten, die eigene Regeln
# haben. Deshalb sind die Grenzen hier bewusst eng.
# Wie weit ein Live-Event in der Zukunft liegen darf (Uhrenabweichung zwischen Quelle und Add-on).
# Alles dahinter ist ein Fehler an der Quelle und wird nicht gespeichert: Ein einziger Wert im
# Jahr 2050 würde die Hot-Datei dieses Monats anlegen, die Rotation der echten Monatsdatei
# auslösen und den laufenden Monat für Abfragen unsichtbar machen (Code-Review S4).
MAX_EVENT_FUTURE_SECONDS = 15 * 60
MIN_EVENT_TS = 946_684_800.0    # 2000-01-01T00:00:00Z
MAX_EVENT_TS = 4_102_444_800.0  # 2100-01-01T00:00:00Z
# domain/state_class/unit/friendly_name. Eine gemeinsame, großzügige Grenze
# statt vier fachlich hergeleiteter: es geht darum, dass Index und Logs nicht
# durch ein 100.000 Zeichen langes Feld aufgebläht werden, nicht darum, HAs
# Vokabular nachzubilden.
MAX_EVENT_TEXT_LENGTH = 255
# Entitäten je Abfrage (/api/query-multi, /api/entity-stats) und je Vergleichstabelle, die in einer Abfrage lädt.
MAX_MULTI_QUERY_ENTITIES = 25
# Entitäten je Chart, mehr als eine Abfrage nimmt: Chart-Seite und Kachel (static/js/series-loader.js) und Karte
# (card_routes.py) laden in Blöcken zu CHART_BLOCK_ENTITIES. Jede Abfrage sperrt ihre Entitäten, bis sie fertig ist;
# zwischen kleinen Blöcken kommt die Aufnahme neuer Werte an die Reihe.
MAX_CHART_ENTITIES = 50
CHART_BLOCK_ENTITIES = 10
# Spalten einer Vergleichstabelle (Abfrage und Speichern): dieselbe Grenze an beiden Stellen, sonst ließe sich eine
# Tabelle speichern, die danach nie mehr geladen werden kann.
MAX_TABLE_COLUMNS = 100
# Mehrjahresvergleich im Chart-Editor ("Jahre: Alle"): höchstens so viele
# Vorjahre. Jedes Jahr kostet bis zu zwei Jahresabfragen (Werte + "bis zum
# gleichen Tag"); die Grenze fängt ein fehlerhaftes, uralt wirkendes first_ts
# ab, nicht eine echte Historie.
MAX_COMPARE_YEARS = 50
MAX_RAW_QUERY_POINTS = 100_000
# Freies Zeitfenster der Rohwert-Abfrage (from_ts/to_ts, Zoom auf der Chart-Seite, Roadmap 1.100): höchstens so lang.
# Passt zu den Zeiträumen mit Rohwerten (Stunde, Tag, Woche) und hält die Lesekosten je Zoomschritt begrenzt.
MAX_RAW_WINDOW_SECONDS = 8 * 86400
# Mit px (Ausdünnen auf die Chartbreite) darf eine Entität so viele Rohzeilen DURCHLAUFEN, statt bei MAX_RAW_QUERY_POINTS
# abzubrechen; darüber bleibt sie leer (limit_exceeded). Begrenzt die Rechenzeit, nicht die Antwortgröße.
MAX_RAW_SCAN_ROWS = 1_000_000
# Rohzeilen, die eine Abfrage über alle ihre Entitäten zusammen liest (query.RowBudget). Was nicht mehr hineinpasst,
# trägt limit_exceeded, der Rest kommt. Gemessen: 1 Mio. Zeilen dauern auf einem schnellen Rechner rund 1,5 s, auf einem
# kleinen Gerät ein Vielfaches; so lange sind die Entitäten der Abfrage gesperrt.
MAX_RAW_REQUEST_ROWS = 1_000_000
# Zeilen je Parquet-Zeilengruppe in Archivdateien. Parquet merkt sich je Gruppe kleinsten und größten ts, der Zoom auf
# einen Ausschnitt liest nur die Gruppen, die ihn berühren; mit dem Standard von pyarrow (1 Mio) liegt ein ganzer
# Sekundentakt-Monat in 2-3 Gruppen und wird fast immer ganz gelesen. 50.000 Zeilen sind bei Sekundentakt etwa 14 Stunden.
ARCHIVE_ROW_GROUP_ROWS = 50_000
# Wie viele zusammenhängende Markierungs-Bänder ein Chart höchstens zeichnet.
# Gekappt werden BÄNDER, nicht Markierungen: benachbarte Zeitstempel werden
# vorher zu einem Block zusammengefasst (siehe marked_ranges_in_window() in
# storage/query.py), aus 44.000 Markierungen werden dadurch typischerweise eine
# Handvoll Bänder. Der Wert greift nur bei über den ganzen Zeitraum verstreuten
# Einzelmarkierungen — und dort ist er ein Anzeige-, kein Ressourcenlimit:
# jenseits von ein paar hundert senkrechten Streifen ist das kein Hinweis mehr,
# sondern eine zweite Fläche über der Kurve. Die ANGEZEIGTE Gesamtzahl bleibt
# unberührt (marked_total kommt aus dem Index).
MAX_MARKED_RANGES = 200
MAX_UI_ANALYSIS_ROWS = 500_000
MAX_EXPORT_ROWS = 10_000_000
MAX_IMPORT_ROWS_PER_ENTITY = 10_000_000

MAX_ZIP_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_CSV_UPLOAD_BYTES = 256 * 1024 * 1024
MAX_SETTINGS_UPLOAD_BYTES = 16 * 1024 * 1024
# Obergrenze für die Zahl der Einträge in einem hochgeladenen ZIP (Backup oder
# Symcon-Export). Stand bis September 2026 auf 500.000.000 und konnte damit
# gar nicht auslösen: ein Eintrag kostet auch leer 87,6 Byte, in
# MAX_ZIP_UPLOAD_BYTES (2 GiB) passen also höchstens rund 24,5 Millionen.
#
# Der neue Wert ist an gemessenen Beständen hergeleitet, nicht geschätzt: ein
# echtes Zeitarchiv-Backup (9 Entitäten, 3,6 GB) enthält 1.395 Einträge, ein
# echter Symcon-Export 47.494. Eine halbe Million lässt damit auch einen um
# eine Größenordnung größeren Bestand durch und begrenzt zugleich, was das
# Zählen selbst kostet (rund 310 MB für die Eintragsliste — siehe
# storage/zip_guard.py, das die Grenze prüft, BEVOR diese Liste entsteht).
MAX_ZIP_MEMBERS = 500_000
MAX_ZIP_UNCOMPRESSED_BYTES = 5 * 1024 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 200
# Feste Gruppierung der Charts mit Bereichen (bucket in /api/query-multi): Abschnitte in Sekunden. Eine Stunde und ein Tag
# folgen dem Kalender der App (Tage mit 23 oder 25 Stunden).
BUCKET_SECONDS = (60, 300, 900, 3600, 86400)
# Abschnitte je Serie und je Chart. Mehr zeichnet der Browser nicht flüssig, und kein Bildschirm hat so viele Spalten.
# Gleiche Zahlen in static/js/chart-areas.js, dort steht auch, welche Stufen das Menü sperrt.
MAX_BUCKET_POINTS = 50_000
MAX_CHART_BUCKET_POINTS = 500_000
