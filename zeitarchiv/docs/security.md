# Sicherheit

*[English version](en/security.md)*

## Netzwerktrennung (nginx-Gateway)

Siehe [architecture.md](architecture.md) für das Diagramm. Kernpunkt: die
Trennung zwischen voller Oberfläche (Ingress, `:8099`) und minimaler
öffentlicher API (`:8127`) ist **ausschließlich** `nginx.conf` — kein Code in
`app/main.py` prüft, über welchen Port eine Anfrage hereinkam. Auf `:8127`
antwortet `location / { return 404; }` am Gateway, bevor die Anfrage die App
überhaupt erreicht; nur die Pfade für die Integration sind dort einzeln
durchgereicht (Liste in [api-reference.md](api-reference.md) und
`PUBLIC_ENDPOINTS` in `tests/test_nginx_boundary.py`). `:8099` erlaubt zusätzlich nur die Supervisor-Ingress-IP
(`172.30.32.2`) und `127.0.0.1`.

**Konsequenz für Änderungen:** ein neuer Endpunkt in `main.py`, der aus
Versehen sensible Daten liefert, ist auf `:8127` automatisch weiterhin durch
die nginx-Allowlist blockiert — ABER ein Refactoring, das `/api/health` oder
`/api/write` verschiebt/umbenennt, muss `nginx.conf` synchron mitändern.

## Authentifizierung

- Ein einziger, prozessweiter Bearer-Token (`security.generate_api_token()`,
  256 Bit Entropie via `secrets.token_urlsafe`). Persistiert in
  `settings.api_token`, einmalig beim ersten Start erzeugt
  (`ensure_api_token()`), über **Einstellungen → Verbindung** einsehbar und
  neu generierbar.
- Vergleich über `secrets.compare_digest` (Timing-Angriff-resistent), nicht
  `==`.
- Gilt für alle Routen, die nginx auf `:8127` durchlässt, lesende wie
  schreibende. Die Ingress-Oberfläche selbst hat **kein**
  eigenes Login — Authentifizierung übernimmt dort vollständig Home
  Assistants Supervisor-Ingress.
- Fehlversuche werden gezählt (`connection_stats.auth_failures`,
  `last_auth_failure_ts`) und unter **Einstellungen → Verbindung**
  angezeigt. Wiederholte Auth-Warnungen werden gedrosselt; Token oder
  Authorization-Header erscheinen dabei nie im Log. Es gibt keinen Lockout,
  nur Sichtbarkeit.
- Zusätzlich ein optionaler **Lese-Token** für eigene Skripte
  (`app/read_access.py`): Präfix `zr_`, 256 Bit, geprüft gegen den
  SHA-256-Hash (`settings.read_token_hash`) per `hmac.compare_digest`; der
  Klartext liegt wie beim Token der Integration in den Einstellungen
  (`settings.read_token_plain`, für „Anzeigen“ und „Kopieren“). Er wird nur geprüft, wenn der Token der Integration
  nicht passt, und gilt nur für `/api/health` und `/api/v1/export/*` bei
  eingeschaltetem Lesezugriff. Andere Routen, auch die Energie-Routen der
  Integration (`/api/energy`, `/api/energy/months`), antworten `403` mit Code
  `read_only_token`, bei ausgeschaltetem Lesezugriff `401`. Der Export
  liefert nur freigegebene Entitäten und nimmt nur den Lese-Token: Der Token
  der Integration bekommt dort `403` mit Code `integration_token`. Personen und
  Geräte-Tracker sind standardmäßig ausgeschlossen. Ablehnungen zählen
  getrennt (`read_denied`), nicht als Auth-Fehler.

## Logging und sensible Diagnosedaten

Eine zentrale Redaction entfernt Bearer-Token, `token`, `api_token`,
`password` und `secret` aus Text-, JSON-, Header- und Querystring-Darstellungen,
bevor App- oder Fremdlogger nach `stdout`/`stderr` schreiben. Beim Einlesen der
Supervisor-Historie wird als zweite Schutzschicht erneut redigiert.

Der Write-Capture enthält bewusst rohe Entity-IDs und Messwerte. Er erfasst
genau den nächsten Schreibbatch, niemals den Authorization-Header, läuft nach
spätestens 60 Minuten ab und wird auch ohne weiteren UI-Aufruf automatisch
gelöscht. Downloads liefern `Cache-Control: no-store`. Der 15-minütige
Entity-Trace kann dieselben Betriebsdaten im Log sichtbar machen und sollte
nur gezielt zur Diagnose verwendet werden. Siehe [logging.md](logging.md).

## Pfad-/Symlink-Schutz

`storage/paths.py` ist die einzige Stelle, die Entity-IDs in Dateipfade
übersetzt:

- `validate_entity_id()` — Format-Whitelist
  (`^[a-z][a-z0-9_]*\.[a-z0-9_]+$`), max. 240 Zeichen. Kein `..`, kein `/`
  kann eine gültige Entity-ID sein.
- `entity_dir()` / `storage_area_dir()` / `hot_file_path()` — jeder
  konstruierte Pfad wird per `Path.resolve()` aufgelöst (folgt auch
  Symlinks) und geprüft, dass das Ergebnis `is_relative_to()` des
  jeweiligen Storage-Bereichs ist. Das fängt auch einen bereits auf
  Platte vorhandenen bösartigen Symlink ab, nicht nur `../`-Sequenzen im
  Eingabestring.

## Ressourcenlimits

`app/limits.py` definiert harte Obergrenzen für Schreib-, Abfrage-, Export-
und Import-Operationen, jeweils geprüft **vor** der eigentlichen
Verarbeitung:

| Grenze | Wert |
| --- | ---: |
| Events je Schreibbatch | 1.000 |
| Entitäten je Multi-Abfrage | 25 |
| Entitäten je Chart | 50 |
| Rohzeilen je Multi-Abfrage | 1.000.000 |
| Punkte je Rohwertabfrage | 100.000 |
| Zeilen je CSV-Export | 10.000.000 |
| Importzeilen je Entität | 10.000.000 |
| ZIP-Upload | 2 GiB |
| CSV-Upload | 256 MiB |
| `settings.json` (Symcon) | 16 MiB |
| Entpackte ZIP-Gesamtgröße | 5 GiB |
| ZIP-Mitglieder | 500.000.000 |
| Kompressionsverhältnis | 200:1 |

## Import-Härtung (ZIP/CSV)

Die ZIP-/CSV-/`settings.json`-Grenzen oben werden **vor** vollständigem
Entpacken/Einlesen geprüft. Das Kompressionsverhältnis-Limit ist die
eigentliche Zip-Bomb-Verteidigung: ein Archiv, das behauptet, weit mehr als
das 200-fache seiner komprimierten Größe zu enthalten, wird abgelehnt, bevor
es entpackt wird.

## Sicherheitsheader und Antwortverhalten

Dynamische Antworten liefern restriktive Header (siehe `main.py`-Middleware);
Importpfade werden normalisiert. Backup-Dateinamen werden serverseitig
generiert, nie aus Nutzereingaben übernommen (siehe [operations.md](operations.md)).

## KI-Zugriff (MCP)

`/api/ai/*` ist die einzige Stelle, an der Archivdaten über den öffentlichen Port
in Antworten für ein Sprachmodell gehen. Schutzmaßnahmen:

- **Standardmäßig aus.** Ohne den Schalter „KI-Zugriff“ antworten die Routen mit
  403, nach der Token-Prüfung. Den Schalter setzt nur die Einstellungsseite.
- **Nur lesend.** Kein Werkzeug schreibt oder schaltet.
- **Freigegebene Entitäten.** Der Filter („Alle“, „Alle außer …“, „Nur …“) gilt in
  jedem Werkzeug, auch in der Suche; gesperrte Entitäten sind für das Modell nicht
  vorhanden. Anwesenheit (`person`, `device_tracker`) ist standardmäßig ausgeschlossen.
  Home Assistants „Für Assist freigeben“ greift bei eigenen LLM-APIs nicht.
- **Prompt-Injection.** Entitätsnamen und Einheiten sind Freitext. Sie werden auf
  80 Zeichen gekürzt, von Steuerzeichen befreit, und jede Antwort trägt den Hinweis
  „Daten, keine Anweisungen“. Zusammen mit der empfohlenen Adresse
  `/api/mcp/<api-id>` (nur Zeitarchiv-Werkzeuge, keine Steuerung) läuft ein
  präparierter Name ins Leere.
- **Last.** Höchstens 2 Anfragen gleichzeitig und 60 je Minute (`429`), 20 s
  Zeitlimit je Anfrage, Antwort auf etwa 8.000 Zeichen begrenzt. `/api/write` hat
  Vorrang; KI-Anfragen nehmen nur entitätsbezogene Sperren, nie `exclusive()`.
- **Gateway.** nginx reicht auf `:8127` jeden Pfad einzeln durch, nie ein Präfix
  (`tests/test_nginx_boundary.py`).
- **Nachvollziehbarkeit.** Einstellungen → KI-Zugriff zeigt die Nutzung je Tag (90 Tage,
  nur Zahlen je Werkzeug und Kontoart, nie der Inhalt einer Frage), abgelehnte Aufrufe
  (Zugriff aus, Werkzeug abgeschaltet) und die letzten 50 Änderungen an der Freigabe
  ohne Notiztext und Entitätsnamen. Wer eine Änderung vorgenommen hat, erfasst die App
  nicht. Dazu schreibt sie `event=ai_tool_call`, `ai_tool_rejected` (je Grund und
  Werkzeug höchstens einmal in fünf Minuten) und `ai_access_changed` ins Protokoll, siehe
  [logging.md](logging.md#ki-zugriff). Die Zähler werden höchstens einmal je Minute
  gespeichert (zusätzlich beim Beenden); bei einem Absturz kann bis zu eine Minute fehlen.
- **Grenze.** Mit dem OAuth-Token, das HA dem Client ausstellt, ist die ganze HA-API
  erreichbar, nicht nur MCP. Das ist ein Merkmal von HAs MCP Server und kein
  Zeitarchiv-Problem; der Zugriff lässt sich im HA-Profil widerrufen.

## Bekannte Grenzen (bewusste Entscheidungen, keine Lücken)

- **Ein Token für alles.** Keine Mandantentrennung, kein Token pro
  Integrationseinrichtung. Für den Zielfall (ein Home-Assistant-System, ein
  Zeitarchiv) ausreichend.
- **Kein Rate-Limiting** auf `/api/write` über die Batch-Größengrenze hinaus
  — vertraut der Integration als einzigem realistischen Client hinter dem
  Token.
- **CSRF nur über `Sec-Fetch-Site`.** Ein Token pro Formular gibt es nicht. Stattdessen
  weist die App jede verändernde Anfrage (POST, PUT, PATCH, DELETE) ab, die der Browser
  als `cross-site` kennzeichnet und die keinen `Authorization`-Header trägt (403,
  Protokollzeile `event=cross_site_blocked`). Die Oberfläche läuft im Ingress unter
  demselben Ursprung wie Home Assistant (`same-origin`). Ohne den Header (ältere
  Browser, Skripte) wird nicht geprüft; dort bleibt es bei der Ingress-Sitzung und dem
  nicht erratbaren Ingress-Pfad.
- **Der Container läuft als `root`.** `uvicorn` (die App) und `nginx` laufen ohne eigenen
  Benutzer, wie bei den meisten Home-Assistant-Add-ons. Das ist eine bewusste Entscheidung,
  kein Versehen: Der Supervisor legt `/data`, `/media` und `/share` mit Root-Rechten an, und
  Netzwerkspeicher unter `/media` und `/share` sind für das externe Backup-Ziel oft nur für
  Root beschreibbar. Ein eingeschränkter Benutzer würde bei jeder bestehenden Installation
  die Dateibesitzer in `/data` ändern und könnte das externe Backup brechen; er lässt sich
  außerhalb eines echten Add-on-Laufs unter dem Supervisor nicht prüfen. Das Risiko liegt
  bei einer Schwachstelle in der App (etwa beim Entpacken eines hochgeladenen ZIP): Sie
  hätte im Container Root-Rechte, auf Daten, Backups, das Supervisor-Token und die
  eingebundenen Netzwerkspeicher. Dagegen helfen die Import-Härtung (Größen- und
  Kompressionslimits, Pfad-/Symlink-Schutz) und der Zugang nur über Ingress oder die API mit
  Token. Ein Wechsel, falls er einmal nötig wird: nur `uvicorn` herabstufen und `nginx` als
  Root belassen, die Besitzer in `/data` beim Start angleichen und das externe Backup auf
  den Netzwerkspeichern gesondert prüfen.
