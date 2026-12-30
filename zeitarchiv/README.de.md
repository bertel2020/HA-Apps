<p align="center">
  <img src="https://raw.githubusercontent.com/bertel2020/HA-Apps/main/zeitarchiv/logo.png" alt="Zeitarchiv" width="160">
</p>

<h1 align="center">Zeitarchiv App</h1>

<p align="center">
  Langfristige, kompakte Zeitreihen für Home Assistant.<br>
  <sub>PARQUET + ZSTD · INGRESS · ENERGIEDASHBOARD · CHARTS · TABELLEN · IMPORT · BACKUP · DEMO-MODUS</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/aarch64-yes-green.svg" alt="Supports aarch64 Architecture">
  <img src="https://img.shields.io/badge/amd64-yes-green.svg" alt="Supports amd64 Architecture">
  <img src="https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fbertel2020%2FHA-Apps%2Fmain%2Fzeitarchiv%2Fconfig.yaml&query=%24.version&label=version&color=007ec6" alt="Version">
  <a href="https://github.com/bertel2020/HA-Apps/actions/workflows/zeitarchiv-tests.yml"><img src="https://github.com/bertel2020/HA-Apps/actions/workflows/zeitarchiv-tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/bertel2020/HA-Apps/actions/workflows/zeitarchiv-image.yml"><img src="https://github.com/bertel2020/HA-Apps/actions/workflows/zeitarchiv-image.yml/badge.svg" alt="Image"></a>
  <a href="https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/LICENSE"><img src="https://img.shields.io/github/license/bertel2020/HA-Apps" alt="License"></a>
</p>

<p align="center">
  <a href="https://buymeacoffee.com/bertel2020"><img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buy-me-a-coffee&logoColor=black" alt="Buy Me a Coffee"></a>
  <a href="https://ko-fi.com/bertel2020"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi"></a>
  <a href="https://paypal.me/RobertoMartins"><img src="https://img.shields.io/badge/PayPal-donate-00457C?logo=paypal&logoColor=white" alt="PayPal"></a>
</p>

<p align="center"><em><a href="README.md">English version</a></em></p>

> **Neu hier?** Überblick, Screenshots, Videos und die Installation beider
> Teile stehen in der
> [Haupt-README von Zeitarchiv](https://github.com/bertel2020/HA-Zeitarchiv/blob/main/README.de.md). Diese Seite
> beschreibt die App im Detail.

Zeitarchiv bewahrt ausgewählte Zustandsänderungen unabhängig vom
Home-Assistant-Recorder auf, für Auswertungen über Monate und Jahre. Es besteht
aus zwei Teilen mit eigenen Versionsnummern:

- Die **[Zeitarchiv-Integration](https://github.com/bertel2020/HA-Zeitarchiv)**
  läuft in Home Assistant, wählt die Entitäten aus und bringt die
  [Lovelace-Karte](https://github.com/bertel2020/HA-Zeitarchiv/blob/main/docs/integration.de.md#karte-im-dashboard) mit.
- Diese **App** speichert die Werte dauerhaft und stellt Auswertung und
  Datenpflege über den Ingress bereit.

[Neu](#neu) · [Funktionen](#kernfunktionen) · [Installation](#installation) · [Sicherheit](#sicherheit-und-netzwerk) · [Benutzerhandbuch](docs/user-guide.md)

## Neu

*Kommt mit der nächsten Version (nach 1.71.0).*

| | |
| --- | --- |
| 📊 **Charts mit Bereichen** | Mehrere Bereiche mit gemeinsamer Zeitachse und gemeinsamem Zoom, je Bereich eigene Y-Achsen; bis zu 50 Entitäten je Chart |
| 🔎 **Zoomen und weiterklicken** | Zoom-Knöpfe; ein Klick auf Balken, Linie oder Tabellenwert öffnet die Entität im passenden Zeitraum |
| 🔗 **Eigener Link je Entität** | Vom Verlauf zu Grafana oder zu einer Seite in Home Assistant, mit demselben Zeitraum |
| 🩹 **Zählersprung ausgleichen** | Einen Sprung nach oben aus dem Verbrauch nehmen; die gespeicherten Werte bleiben |
| 🧭 **Verknüpfte Dashboards** | Links neben dem Titel, der gewählte Tag wandert mit |

Alle Änderungen: [Changelog](CHANGELOG.de.md)

## Kernfunktionen

Die Bedienung jeder Seite beschreibt das [Benutzerhandbuch](docs/user-guide.md).

### Charts, Tabellen, Dashboards

- **Charts:** mehrere Entitäten mit verschiedenen Einheiten überlagern oder in Bereiche aufteilen
- **Vergleichstabellen:** Entitäten, Summengruppen und Formeln über frei gewählte Zeitspalten
- **Schalter:** Einschaltdauer, Anzahl der Einschaltungen oder beides
- **Dashboards:** beliebig viele, mit Charts und Tabellen als Kacheln, Suche, Sortierung und „Favoriten zuerst“
- **Verlauf je Entität:** von Stunde bis Dekade, Vergleich mit Vorperiode oder Vorjahr; Textwerte als Zeitstrahl

### Energiedashboard

Per Kachel auf der Dashboard-Übersicht aktivierbar, von Stunde bis Jahr:

- **Energiefluss** als Sankey mit beliebig vielen Erzeugern, Speichern und Verbrauchern, auch gruppiert
- **Kennzahlen und Ringe:** Autarkie, Eigenverbrauch, Speicherstand und Wirkungsgrad, mit Monatstrend
- **Kosten und CO₂** aus einer Preis- bzw. CO₂-Entität oder einem Festpreis
- **PV-Ertragsprognose** und **Tageslastprofil**
- **Status-Check:** Plausibilität der Bilanz, veraltete Sensoren, ungewöhnlich hohe Verbraucher
- **Langzeit und Bericht:** Vergleich über Jahre; Monats- oder Jahresbericht zum Drucken oder als PDF

### Wetterdashboard

Ebenfalls per Kachel aktivierbar: Wetterlage und aktuelle Werte,
Vorjahresvergleich, Niederschlag, Sonne und Tageslicht, Kenntage je Jahr,
Heizgradtage und Heizkurve (mit zugeordneten Energiezählern der Heizung).

### Datenpflege und Überblick

- **Erkennen und korrigieren:** Ausreißer, Lücken, Zählerrückgänge, Duplikate und gerundet gleiche Wiederholungen
- **Sicher entfernen:** erst als rückgängig machbare Markierung, endgültig nur in einem eigenen Schritt
- **Housekeeping:** Datenqualität, Schwellen-Empfehlungen, inaktive Entitäten, ungenutzte Charts, Speicherplatz, Aufbewahrung und Rotation
- **Meldungen:** die Glocke bündelt Hinweise, Fehler und laufende Vorgänge; dieselben Hinweise erreichen Home Assistant als Repairs und `binary_sensor`
- **Ordnung:** Kategorien, eigene Anzeigenamen und der Auswahl-Assistent für weitere Entitäten
- **Statistik:** Bestand, Speicherbedarf und Wachstum, Optimierung des Index

### Import, Export, Schnittstellen

- **Import:** aus Home Assistant, InfluxDB, VictoriaMetrics, Symcon oder CSV, mit Dry Run und Report; vorhandene Zeitstempel werden nie doppelt angelegt
- **Home-Assistant-Vollimport:** verbindet ältere Stundenstatistik ohne Überschneidung mit der Rohhistorie
- **CSV-Export:** unter System → Export, wahlweise auf Minute, Stunde oder Tag verdichtet
- **Export-API:** [für Skripte und Grafana](docs/api-reference.md#export-api-für-skripte-und-grafana-port-8127)
- **KI-Zugriff:** über den MCP Server von Home Assistant

Export-API und KI-Zugriff sind nur lesend und ab Werk ausgeschaltet.

### Außerdem

- **[Demo-Modus](docs/user-guide.md#demo-modus):** synthetische Vorführdaten, getrennt von den echten
- **Sprachen:** Deutsch und Englisch; Französisch, Spanisch, Portugiesisch, Polnisch, Niederländisch und Italienisch als Beta

## Installation

### 1. App installieren

[![Add-on-Repository zu My Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbertel2020%2FHA-Apps)
[![Zeitarchiv in My Home Assistant öffnen](https://my.home-assistant.io/badges/supervisor_addon.svg)](https://my.home-assistant.io/redirect/supervisor_addon/?addon=c1c17729_zeitarchiv&repository_url=https%3A%2F%2Fgithub.com%2Fbertel2020%2FHA-Apps)

Der erste Button trägt das Repository im App-Store ein, der zweite öffnet
direkt die Installationsseite von Zeitarchiv. Alternativ von Hand:

**Über den App-Store:** In Home Assistant **Einstellungen → Apps →
App-Store → ⋮ → Repositories** öffnen, `https://github.com/bertel2020/HA-Apps`
eintragen und hinzufügen. **Zeitarchiv** erscheint danach im Store; installieren
und starten.

Installation und Updates laufen über vorgebaute Images für `amd64` und
`aarch64` (`ghcr.io/bertel2020/zeitarchiv-{arch}`), die ein GitHub-Workflow
bei jedem Release erzeugt. Der Home-Assistant-Host baut also nichts lokal;
Updates sind entsprechend schnell und der Supervisor zeigt den Fortschritt an.

**Manuell:** Alternativ den Inhalt dieses Verzeichnisses als
`/addons/zeitarchiv` auf den Home-Assistant-Host kopieren und den Store neu
laden. Auch dann zieht der Supervisor das vorgebaute Image; wer das
Dockerfile wirklich lokal bauen will, entfernt dafür die Zeile `image:` aus
der `config.yaml`.

Nach dem Start erscheint Zeitarchiv in der Home-Assistant-Seitenleiste. Die
vollständige Oberfläche läuft über den authentifizierten Supervisor-Ingress;
ein separates Benutzerkonto ist nicht erforderlich.

### 2. API-Token kopieren

Zeitarchiv öffnen (Seitenleiste oder **Einstellungen → Apps → Zeitarchiv →
Oberfläche öffnen**; die App muss gestartet sein, und **In der Seitenleiste
anzeigen** muss aktiv sein, damit der Eintrag erscheint) und unter
**Einstellungen → Verbindung** den automatisch
erzeugten API-Token kopieren. Der Token kann dort später neu generiert werden.

### 3. Integration verbinden

Die [Zeitarchiv-Integration](https://github.com/bertel2020/HA-Zeitarchiv)
installieren (über HACS oder manuell, siehe [Integration
installieren](https://github.com/bertel2020/HA-Zeitarchiv/blob/main/README.de.md#2-integration-installieren))
und in Home Assistant über **Einstellungen → Geräte & Dienste → Integration
hinzufügen → Zeitarchiv** einrichten. Benötigt werden Host, Port `8127` und der
API-Token.

### 4. Archivfilter festlegen

Auf der Integrationskachel **Konfigurieren → Archivfilter bearbeiten** öffnen
und Labels, Entitäten, Bereiche, Geräte oder Muster auswählen. Ohne passende Filter
wartet die App auf Daten, archiviert aber nichts.

### Aktualisieren

Zeitarchiv lässt sich ohne Datenverlust aktualisieren — die archivierten Daten
liegen im Datenordner der App und bleiben bei einem Update erhalten:

1. Optional vorab ein Backup unter **System → Backup / Restore** erstellen.
2. In Home Assistant unter **Einstellungen → Apps → Zeitarchiv** auf
   **Aktualisieren** klicken (erscheint, sobald eine neue Version verfügbar ist).
3. Die [Integration](https://github.com/bertel2020/HA-Zeitarchiv) in HACS
   ebenfalls aktualisieren und Home Assistant neu starten.

**Die App nicht deinstallieren und neu installieren: Beim Deinstallieren
löscht Home Assistant den Datenordner der App.**

## Speicherung und Aufbewahrung

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/bertel2020/HA-Apps/main/zeitarchiv/docs/img/speicherung-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/bertel2020/HA-Apps/main/zeitarchiv/docs/img/speicherung-light.svg">
    <img src="https://raw.githubusercontent.com/bertel2020/HA-Apps/main/zeitarchiv/docs/img/speicherung-light.svg" alt="Der laufende Monat liegt als CSV-Datei vor und bedient den laufenden Zeitraum. Abgeschlossene Monate werden verlustfrei als Parquet mit zstd archiviert und bedienen Stunde und Tag. Daraus vorberechnete Rollups bedienen Woche bis Dekade. Die Aufbewahrung ist je Entität unbegrenzt oder hat eine Frist von 30 Tagen bis 5 Jahren; automatisch gelöscht wird nur bei eingeschaltetem Zeitplan." width="720">
  </picture>
</p>

Der laufende Monat liegt als anhängbare CSV-Datei vor. Abgeschlossene Monate
werden spaltenorientiert und verlustfrei komprimiert; daraus vorberechnete
Rollups (Stunde bis Jahr) machen Langzeitauswertungen schnell, ohne bei jeder
Abfrage über Rohdaten aggregieren zu müssen. Die automatische, standardmäßig
deaktivierte Aufbewahrungs-Durchsetzung entfernt Werte jenseits der je
Entität konfigurierten Frist; als **Unbegrenzt** markierte Entitäten bleiben
unangetastet.

## Backup und Wiederherstellung

Vollständige, portable ZIP-Backups (Index, Hot Buffer, Monatsarchive,
Rollups) lassen sich erstellen, planen, prüfen und wiederherstellen —
zusätzlich zu, nicht statt der automatischen Home-Assistant-Snapshots. Ein
Backup von anderswo (z. B. einer anderen Installation oder vor einem
Geräteumzug extern aufbewahrt) lässt sich per Ziehen &amp; Ablegen
importieren. Eine Wiederherstellung wird vor der Anwendung geprüft
(Prüfsummen, ZIP-Struktur, Index-Integrität) und ist rollback-fähig: Der
bisherige Datenbestand wird vor dem Überschreiben verschoben, nicht
gelöscht.

Als **externes Ziel** kopiert die App jedes erfolgreiche Backup zusätzlich auf
einen Netzwerkspeicher (NFS oder SMB/CIFS), den Home Assistant unter
*Einstellungen → System → Speicher → Netzwerkspeicher* mit der Verwendung
„Medien“ oder „Share“ einbindet. Zeitarchiv bindet nichts selbst ein, die
Zugangsdaten bleiben bei Home Assistant. Alternativ lädt die App Backups per
**WebDAV** hoch (z. B. Nextcloud oder ein NAS); das Passwort steht dafür nur in
den App-Optionen. Für andere Ziele (S3, Cloud) meldet die App das letzte erfolgreiche Backup an die Home-Assistant-Integration,
die daraus eine Sensor-Entity und ein Automations-Blueprint macht (siehe
[Offsite-Backup per Automation](https://github.com/bertel2020/HA-Zeitarchiv/blob/main/docs/integration.de.md#offsite-backup-per-automation)); die Übertragung übernimmt dann eine eigene Automation,
z. B. mit `rclone`.

## Sicherheit und Netzwerk

| Zugang | Erreichbarer Umfang |
| --- | --- |
| Supervisor-Ingress, intern Port `8099` | Vollständige Oberfläche und Verwaltung |
| Veröffentlichter Port `8127` | Nur die Endpunkte für die Integration: Schreiben, Status und Meldungen, Lesen für Lovelace-Karte, Energie und KI-Zugriff, Entitäten-Katalog; dazu die Export-API für eigene Skripte und Grafana |

Alle Endpunkte auf Port `8127` benötigen einen Bearer-Token, bis auf die
Beschreibung der Export-API (`/api/v1/export/openapi.json`, enthält keine Daten
und antwortet nur bei eingeschaltetem Lesezugriff). Der API-Token berechtigt zum
Lesen und zum Schreiben; er gehört nur in die Integration. Für eigene Skripte
gibt es einen Lese-Token für den Verbindungstest und die Export-API
freigegebener Entitäten (Einstellungen → Verbindung, standardmäßig aus); den
API-Token der Integration nimmt die Export-API nicht an. Oberfläche, freie
Abfragen, CSV-Export der Oberfläche, Backups, Importe und Verwaltungsrouten
antworten dort mit HTTP 404. Importpfade werden normalisiert, Archive auf
Zip-Bomb-Muster geprüft und dynamische Inhalte mit restriktiven
Sicherheitsheadern ausgeliefert.

## Einstellungen und Konfiguration

Darstellung, Archivierungs-Standards, Verbindung, Diagnose und mehr werden
vollständig in der App verwaltet und im Zeitarchiv-Index gespeichert — siehe
[Benutzerhandbuch → Einstellungen im
Detail](docs/user-guide.md#einstellungen-im-detail). Speicherplatz,
Aufbewahrung und Rotation liegen im eigenen [Housekeeping-Bereich](docs/user-guide.md#housekeeping).
Die Supervisor-Optionen sind `timezone` (IANA-Zeitzone, Standard
`Europe/Berlin`), `webdav_password` (Passwort für ein WebDAV-Ziel der
Backups) und `demo_mode` (schaltet die App auf eine synthetische
Vorführ-/Testinstanz um, siehe [Benutzerhandbuch →
Demo-Modus](docs/user-guide.md#demo-modus)) — alle brauchen nach einer
Änderung einen Neustart der App.

Beim Start sowie nach Datenimporten gleicht Zeitarchiv die abgeleiteten
Indexkennzahlen automatisch mit Parquet-Archiv und Hot Buffer ab, um
Inkonsistenzen früh sichtbar zu machen.

Für die Diagnose stehen ein begrenzter lokaler Live-Logpuffer und die
Supervisor-Historie zur Verfügung. Secrets werden vor der Ausgabe maskiert;
Request-IDs, stabile Ereigniscodes und zusammengefasste Ingest-Kennzahlen
erleichtern die Fehlersuche ohne ein dauerhaftes Log pro Messwert. Details:
[Logging-Betrieb](docs/logging.md).

## Bekannte Grenzen

- Die App ist für ein einzelnes lokales Home-Assistant-System und einen
  gemeinsamen API-Token ausgelegt; Mehrbenutzer- oder Mandantentrennung gibt
  es derzeit nicht.
- Die Ingress-Seiten sind nicht als öffentliche Chart-URLs gedacht. Für
  Dashboards gibt es die Karte der Integration.
- Manuelle Lösch- und Retention-Aktionen können endgültig sein. Vor größeren
  Eingriffen sollte ein geprüftes Backup erstellt werden.

## Warum Zeitarchiv?

<details>
<summary>Warum gibt es Zeitarchiv – trotz Home-Assistant-Langzeitstatistik, Energiedashboard und InfluxDB/Grafana?</summary>

Zeitarchiv ist nicht entstanden, weil ich die vorhandenen Lösungen nicht
kannte. Im Gegenteil: Ich habe mich lange und intensiv mit InfluxDB,
VictoriaMetrics und Grafana beschäftigt und verschiedene Ansätze
ausprobiert. Diese Systeme sind sehr leistungsfähig, waren für meinen
Anwendungsfall aber zu aufwendig und führten trotz des erheblichen
Einrichtungsaufwands nicht zu dem Bedienkomfort, den ich gesucht habe.

### Home-Assistant-Recorder und Langzeitstatistik

Der Recorder von Home Assistant ist in erster Linie die Betriebsdatenbank
des Systems. Er versorgt unter anderem die Verlaufsansicht, das Logbuch,
Dashboard-Karten und die Langzeitstatistik.

Die vollständige Zustandshistorie wird standardmäßig nur für einen
begrenzten Zeitraum aufbewahrt. Dieser Zeitraum kann verlängert werden,
dadurch wächst jedoch auch die operative Datenbank.

Für geeignete numerische Sensoren bietet Home Assistant zusätzlich eine
Langzeitstatistik. Diese ist für viele Anwendungen vollkommen ausreichend,
speichert langfristig aber statistische Verdichtungen beziehungsweise
Summen und nicht zwingend sämtliche ursprünglichen Zustandsänderungen in
ihrer ursprünglichen zeitlichen Auflösung. Außerdem müssen Entitäten
bestimmte Voraussetzungen erfüllen, beispielsweise eine passende
`state_class`. Andere Sensoren und nicht numerische Zustände können nicht
in gleicher Weise langfristig ausgewertet werden.

Zeitarchiv verfolgt deshalb einen anderen Ansatz:

- Es werden nur ausdrücklich ausgewählte Entitäten archiviert.
- Die übertragenen Zustandsänderungen bleiben zunächst vollständig
  erhalten.
- Auflösung, Rundung und Aufbewahrung lassen sich pro Entität
  konfigurieren.
- Entitäten können bei Bedarf unbegrenzt aufbewahrt werden.
- Das Archiv ist unabhängig von der Aufbewahrungsdauer des
  Home-Assistant-Recorders.

Ein wichtiger Schwerpunkt ist dabei die kompakte Speicherung großer
Datenmengen. Abgeschlossene Monate werden spaltenorientiert mit Parquet
und Zstandard komprimiert. Zusätzlich sorgen vorberechnete Rollups dafür,
dass Auswertungen über Monate oder Jahre nicht jedes Mal sämtliche
Rohdaten verarbeiten müssen. Dadurch ist Zeitarchiv auf Archive über viele
Jahre und Datenbestände mit vielen Millionen bis hin zu mehreren hundert
Millionen Messwerten ausgelegt.

Zeitarchiv soll also keine zweite vollständige Home-Assistant-Datenbank
sein, sondern ein bewusst ausgewähltes und langfristig nutzbares
Messwertarchiv.

### Visualisierung und langfristige Vergleiche

Home Assistant bietet gute Standarddarstellungen für den aktuellen und
kurzfristigen Verlauf. Auch die Langzeitstatistik kann für viele Sensoren
sinnvoll visualisiert werden.

Sobald ich jedoch komplexere und regelmäßig wiederkehrende Vergleiche
erstellen wollte, wurde die Umsetzung deutlich aufwendiger. Dazu gehören
beispielsweise:

- aktueller Zeitraum im Vergleich zum Vorjahr
- mehrere Jahre nebeneinander
- Monatsvergleiche über unterschiedliche Jahre
- mehrere Entitäten mit verschiedenen Einheiten in einem Chart
- Tabellen mit frei wählbaren Zeitspalten
- Summen aus mehreren Entitäten
- berechnete Werte und eigene Formeln
- dauerhaft gespeicherte, thematisch getrennte Auswertungen

Genau an diesem Punkt hat mich auch Grafana nicht vollständig überzeugt.
Grafana kann grundsätzlich Zeitverschiebungen und Vergleiche abbilden. Ein
komfortabler Vorjahresvergleich ist jedoch kein allgemeines eingebautes
Feature, das sich für beliebige Datenreihen einfach einschalten lässt. Je
nach Datenquelle und gewünschter Darstellung benötigt man dafür angepasste
Abfragen, Zeitverschiebungen, Transformationen oder mehrfach konfigurierte
Datenreihen und Panels.

Bei einfachen Abfragen ist das machbar. Sobald mehrere Entitäten,
unterschiedliche Zeiträume, Summen oder wechselnde Auswertungen beteiligt
sind, entsteht jedoch schnell erheblicher Konfigurations- und
Pflegeaufwand.

Mein Ziel war eine Bedienung, bei der ich einen Zeitraum auswähle und
anschließend einfach „Vorjahr vergleichen" aktiviere. Die dafür benötigten
Abfragen und Zeitverschiebungen soll die Anwendung selbst erzeugen.

Zeitarchiv bietet deshalb:

- Vergleich mit Vorperiode oder Vorjahr direkt in der Verlaufsansicht
- Navigation von einer Stunde bis zu einer Dekade
- Charts mit mehreren Entitäten und unterschiedlichen Einheiten
- frei konfigurierbare Vergleichstabellen
- Summengruppen und eigene Formeln
- frei benennbare Dashboards
- wiederverwendbare Charts und Tabellen
- direkten Wechsel zwischen Kennzahl und Entitätsverlauf

### Bereinigung und Pflege historischer Daten

Ein weiterer wichtiger Punkt ist die Datenqualität. Sensoren liefern
gelegentlich falsche Werte, springen kurzzeitig auf null oder erzeugen
unplausible Zählerstände. Auch Duplikate, Datenlücken und dauerhaft
wiederholte Werte kommen vor.

Home Assistant besitzt Werkzeuge zur Prüfung und Korrektur bestimmter
Statistikwerte. Es gibt jedoch keinen durchgängigen Arbeitsbereich, in dem
sich die ursprüngliche Historie ausgewählter Entitäten systematisch
untersuchen, korrigieren und bereinigen lässt.

Auch InfluxDB oder VictoriaMetrics speichern Zeitreihen sehr effizient.
Das gezielte Auffinden und komfortable Korrigieren einzelner
Home-Assistant-Messwerte ist jedoch nicht ihr primärer Anwendungsfall.
Dafür benötigt man Abfragen, Datenbankwerkzeuge oder eigene
Wartungsprozesse. Grafana visualisiert die Daten, ist aber keine
Oberfläche zur eigentlichen Datenpflege.

Zeitarchiv stellt diese Aufgaben deshalb direkt in der Oberfläche bereit:

- Ausreißer, Lücken und Duplikate erkennen
- einzelne Messwerte nachträglich korrigieren
- verdächtige Werte zunächst per Soft Delete ausblenden
- Änderungen prüfen, bevor Daten endgültig entfernt werden
- inaktive Entitäten erkennen (stillgelegte als „Historisch“ ausnehmen)
- historische Lücken durch Importe schließen
- vorhandene Zeitstempel beim Import nicht erneut anlegen
- widersprüchliche Einstellungen und ungenutzte Auswertungen anzeigen
- Import-, Backup- und Wartungsvorgänge nachvollziehbar dokumentieren

Ein einzelner defekter Sensorwert soll nicht noch Jahre später Summen,
Diagramme oder Vergleiche verfälschen.

### Energiedashboard

Das Energiedashboard von Home Assistant ist eine gute Standardlösung und
für die meisten Installationen der richtige Ausgangspunkt. Zeitarchiv
soll es nicht ersetzen.

Das Zeitarchiv-Energiedashboard legt den Schwerpunkt stärker auf
langfristige Vergleiche und zusätzliche Auswertungen:

- Sankey-Darstellung mit mehreren Erzeugern und Speichern
- frei benennbare Verbrauchergruppen
- Autarkie und Eigenverbrauch
- Speicherfüllstand und Wirkungsgrad
- Kosten- und CO₂-Bilanz
- PV-Ertragsprognose
- Tageslastprofil
- Navigation von der Stunde bis zum Jahr
- Monatstrends über mehrere Jahre
- direkter Wechsel von einer Kennzahl zum langfristigen Entitätsverlauf
- Plausibilitätsprüfung der Energiebilanz
- Hinweise auf veraltete Sensorwerte
- Erkennung ungewöhnlich hoher Verbraucher

Beide Energiedashboards können problemlos parallel verwendet werden.

### Warum nicht InfluxDB, VictoriaMetrics und Grafana?

InfluxDB, VictoriaMetrics und Grafana sind mächtige und bewährte Systeme.
Wer sie bereits eingerichtet hat, die Abfragesprachen beherrscht und
seine gewünschten Auswertungen damit komfortabel abbilden kann, benötigt
Zeitarchiv möglicherweise nicht.

Für meine Anforderungen bedeuteten diese Lösungen jedoch:

- mehrere eigenständige Komponenten installieren und betreiben
- Datenübertragung und Filter konfigurieren
- Abfragen in InfluxQL, Flux, SQL, MetricsQL oder PromQL erstellen
- Zeitverschiebungen und Vorjahresvergleiche selbst konstruieren
- Panels und Dashboards einzeln konfigurieren und pflegen
- Aufbewahrungsregeln festlegen
- Datenbank, Benutzer und Zugriffsrechte verwalten
- eigene Sicherungs- und Wiederherstellungsprozesse einrichten
- für Datenkorrekturen zusätzliche Werkzeuge oder Abfragen verwenden

Trotz langer Beschäftigung mit diesen Systemen erreichte ich damit nicht
die Kombination aus einfacher Bedienung, langfristigen Vergleichen,
Datenpflege und Home-Assistant-Integration, die ich mir vorgestellt hatte.

Zwei Dinge unterscheiden Zeitarchiv im Alltag:

- **Kompakt:** Abgeschlossene Monate liegen in einem spaltenorientierten,
  verlustfreien Format (Parquet mit zstd). Eine lange Historie bleibt klein,
  ohne zu Durchschnittswerten ausgedünnt zu werden.
- **Änderbar:** Das Archiv lässt sich nachträglich korrigieren. Ausreißer,
  Lücken, Duplikate und Zählerrückgänge werden erkannt und lassen sich je
  Entität bereinigen, korrigieren oder ergänzen, in derselben Oberfläche und
  ohne Abfragen zu schreiben.

Zeitarchiv ist bewusst weniger universell. Dafür sind Archivierung,
Visualisierung, Vorjahresvergleich, Datenpflege, Import, Export, Backup
und Wiederherstellung in einer auf Home Assistant zugeschnittenen
Oberfläche zusammengefasst.

### Mein persönlicher Hintergrund

Ich nutze seit etwa 13 Jahren Symcon und habe dort inzwischen mehr als 130
Millionen Messwerte aus den Bereichen Energie, Temperatur, Wetter und
Betrieb gespeichert.

Home Assistant verwende ich hauptsächlich für Steuerung, Automatisierungen
und die Integration unterschiedlichster Systeme. Bei Symcon schätze ich
dagegen die unkomplizierte Langzeitspeicherung, schnelle Vergleiche und
die Möglichkeit, fehlerhafte historische Werte nachträglich zu
korrigieren.

Zeitarchiv ist aus dem Wunsch entstanden, diese Arbeitsweise direkt in
Home Assistant zu ermöglichen – mit deutlich weniger Einrichtungs- und
Pflegeaufwand als bei einer selbst zusammengestellten Lösung aus
externer Zeitreihendatenbank und Grafana.

Kurz gesagt: Zeitarchiv richtet sich an Anwender, die ausgewählte Daten
nicht nur langfristig und platzsparend aufbewahren, sondern sie auch
komfortabel vergleichen, visualisieren, kontrollieren, sichern und bei
Bedarf korrigieren möchten.

</details>

## Haftungsausschluss

Zeitarchiv ist ein privat entwickeltes, kostenloses Open-Source-Projekt und
wird ohne Gewährleistung oder Garantie bereitgestellt. Die Nutzung erfolgt
auf eigene Verantwortung; insbesondere kann keine Garantie für einen
fehlerfreien Betrieb sowie für die Richtigkeit, Vollständigkeit,
Verfügbarkeit oder den dauerhaften Erhalt gespeicherter Daten übernommen
werden. Erstelle daher regelmäßig unabhängige Backups deiner Daten.

## Lizenz

Dieses Projekt steht unter der [MIT-Lizenz](LICENSE).
Copyright 2026 bertel2020.

Die verwendeten Drittanbieter-Komponenten und deren Lizenzen sind in
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) aufgeführt.

---

<p align="center">
  <a href="https://github.com/bertel2020/HA-Zeitarchiv">Integration einrichten</a>
  ·
  <a href="https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/CHANGELOG.de.md">Changelog</a>
  ·
  <a href="https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/DOCS.md">App-Store-Dokumentation</a>
</p>
