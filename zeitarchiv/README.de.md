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

Zeitarchiv bewahrt ausgewählte Zustandsänderungen unabhängig von der
Aufbewahrungsdauer des Home-Assistant-Recorders auf. Die
[Zeitarchiv-Integration](https://github.com/bertel2020/HA-Zeitarchiv) sammelt
die gewünschten Werte; diese App speichert, verdichtet, durchsucht und
visualisiert sie.

Ausführliches, aufgabenorientiertes Benutzerhandbuch:
[docs/user-guide.md](docs/user-guide.md).

## Zeitarchiv im Video

Zwei unabhängige Kanäle zeigen Zeitarchiv von der Installation bis zu den
Auswertungen:

<table>
  <tr>
    <td align="center" valign="top" width="300">
      <a href="https://www.youtube.com/watch?v=_zp80wayg1Q"><img src="https://i.ytimg.com/vi/_zp80wayg1Q/maxresdefault.jpg" alt="Video von T-Flow Smart Home: Zeitarchiv ausprobiert" width="270"></a>
      <br><strong>Zeitarchiv ausprobiert</strong>
      <br><sub>T-Flow Smart Home · 25 min · September 2026</sub>
      <br><sub>Schritt für Schritt von der Installation bis zum Energiedashboard, mit Auswahl über Labels, Tabellen mit Formeln, Anwesenheit als Zeitstrahl und Backups.</sub>
      <br><br><a href="https://www.youtube.com/watch?v=_zp80wayg1Q"><img src="https://img.shields.io/badge/Video_ansehen-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="Video auf YouTube ansehen" height="22"></a>
    </td>
    <td align="center" valign="top" width="300">
      <a href="https://www.youtube.com/watch?v=BHqTi_HnoaA"><img src="https://i.ytimg.com/vi/BHqTi_HnoaA/maxresdefault.jpg" alt="Video von Alles Automatisch: Langzeitdaten ohne InfluxDB und Grafana" width="270"></a>
      <br><strong>Langzeitdaten ohne Grafana</strong>
      <br><sub>Alles Automatisch · 17 min · Dezember 2026</sub>
      <br><sub>Erklärt zuerst, was Home Assistant selbst dauerhaft aufbewahrt und wo Lücken bleiben. Danach folgen Einrichtung, Charts, Vergleichstabellen und Beispiel-Dashboards.</sub>
      <br><br><a href="https://www.youtube.com/watch?v=BHqTi_HnoaA"><img src="https://img.shields.io/badge/Video_ansehen-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="Video auf YouTube ansehen" height="22"></a>
    </td>
  </tr>
</table>

<sub>Die Videos zeigen den Stand ihres Erscheinens; einzelne Ansichten können heute anders aussehen.</sub>

## Was Zeitarchiv ist

Der Home-Assistant-Recorder ist auf kurze Aufbewahrung und den laufenden
Betrieb ausgelegt — für Auswertungen über Monate oder Jahre reicht das nicht.
Zeitarchiv schließt diese Lücke: Es übernimmt ausgewählte Zustandsänderungen
von Home Assistant, verdichtet abgeschlossene Monate spaltenorientiert und
verlustfrei, und stellt daraus schnelle Langzeitauswertungen bereit — als
eigene, in die Home-Assistant-Oberfläche eingebettete Anwendung, nicht als
weitere Lovelace-Karte.

Zeitarchiv besteht aus zwei getrennten, unabhängig versionierten Teilen:

- Die **[Zeitarchiv-Integration](https://github.com/bertel2020/HA-Zeitarchiv)**
  läuft in Home Assistant selbst und entscheidet, welche Entitäten
  archiviert werden.
- Diese **App** läuft als eigenständiges Add-on, empfängt die Werte über
  eine token-gesicherte API, speichert sie dauerhaft und stellt Archiv,
  Auswertung und Datenpflege über den Ingress bereit.

## Auf einen Blick

| | |
| --- | --- |
| **Kompakt** | Abgeschlossene Monate liegen in einem spaltenorientierten, verlustfreien Format (Parquet mit zstd), eine lange Historie braucht dadurch wenig Platz |
| **Änderbar** | Das Archiv ist nicht „einmal geschrieben“: Ausreißer, Lücken, Duplikate und Zählerrückgänge lassen sich nachträglich bereinigen, korrigieren oder ergänzen, direkt in der Oberfläche |
| **Speichert dauerhaft** | Verlaufsdaten bleiben erhalten, unabhängig davon, wie lange Home Assistants eigene Aufbewahrung läuft |
| **Bleibt schnell** | Charts über Wochen, Monate oder Jahre laden zügig, auch bei sehr langer Historie |
| **Eigene Dashboards** | Frei kombinierbare Charts (Linie, Balken, Zeitstrahl) und Vergleichstabellen auf beliebig vielen eigenen Dashboards |
| **Energiedashboard** | Eigene Sankey-Ansicht des Energieflusses mit Autarkie-, Kosten- und CO₂-Auswertung — auf Wunsch mit einem Klick aktiviert; der Reiter Langzeit vergleicht Zeiträume über die Jahre |
| **Wetterdashboard** | Eigene Wetterseite mit Wetterlage, aktuellen Werten, Vorjahresvergleich, Niederschlag, Kenntagen und Schneefalltagen, Sonnenscheindauer, Tageslicht, Heizgradtagen und Heizkurve — ebenfalls mit einem Klick aktiviert |
| **Datenpflege** | Ausreißer, Lücken, Duplikate und Zählerrückgänge erkennen, korrigieren oder bereinigen — mit einer Datenqualität-Übersicht über alle Entitäten |
| **Datenübernahme** | Bestehende Historie aus Symcon, CSV-Dateien oder direkt aus Home Assistant importieren |
| **Sicherung** | Prüfbare, portable ZIP-Backups mit Zeitplan; die Wiederherstellung kann alles, einzelne Entitäten oder nur die Einstellungen zurückholen |
| **Demo-Modus** | Eigene Instanz mit synthetischen Vorführdaten, komplett getrennt von den echten Daten — per Add-on-Option umschaltbar |
| **Abgesichert** | Läuft hinter Home Assistants eigenem Login, Schreibzugriff strikt vom Rest der Oberfläche getrennt |

Du kommst von InfluxDB, VictoriaMetrics oder Grafana? Siehe
[Warum nicht InfluxDB, VictoriaMetrics und Grafana?](#warum-nicht-influxdb-victoriametrics-und-grafana).

## Zusammenspiel

```text
Home-Assistant-Entitäten
          │ state_changed
          ▼
Zeitarchiv-Integration
  Filter · Queue · Batch · Retry
          │ POST /api/write + Bearer-Token
          ▼
Zeitarchiv App
  Hot Buffer ──► Monatsarchiv ──► Rollups
          │
          └────► Ingress-Oberfläche
                 Charts · Tabellen · Pflege · Export
```

Die Verantwortlichkeiten bleiben bewusst getrennt:

- Die **Integration** entscheidet, welche Home-Assistant-Entitäten gesendet
  werden, und hält Übertragungsfehler von Home Assistant fern.
- Die **App** entscheidet über Auflösung, Aufbewahrung, Speicherung,
  Aggregation und Darstellung. Die Entitäts-Auflösung dient der Darstellung;
  eingehende Werte werden nicht mehr über einen zeitlichen Mindestabstand
  verworfen.

## Installation

### 1. App installieren

[![Add-on-Repository zu My Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fbertel2020%2FHA-Apps)
[![Zeitarchiv in My Home Assistant öffnen](https://my.home-assistant.io/badges/supervisor_addon.svg)](https://my.home-assistant.io/redirect/supervisor_addon/?addon=c1c17729_zeitarchiv&repository_url=https%3A%2F%2Fgithub.com%2Fbertel2020%2FHA-Apps)

Der erste Button trägt das Repository im Add-on-Store ein, der zweite öffnet
direkt die Installationsseite von Zeitarchiv. Alternativ von Hand:

**Über den Add-on-Store:** In Home Assistant **Einstellungen → Add-ons →
Add-on-Store → ⋮ → Repositories** öffnen, `https://github.com/bertel2020/HA-Apps`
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

### Aktualisieren

Zeitarchiv lässt sich ohne Datenverlust aktualisieren — die archivierten Daten
liegen im Datenordner der App und bleiben bei einem Update erhalten:

1. Optional vorab ein Backup unter **System → Backup / Restore** erstellen.
2. In Home Assistant unter **Einstellungen → Add-ons → Zeitarchiv** auf
   **Aktualisieren** klicken (erscheint, sobald eine neue Version verfügbar ist).
3. Die [Integration](https://github.com/bertel2020/HA-Zeitarchiv) in HACS
   ebenfalls aktualisieren und Home Assistant neu starten.

**Das Add-on nicht deinstallieren und neu installieren: Beim Deinstallieren
löscht Home Assistant den Datenordner der App.**

### 2. API-Token kopieren

Zeitarchiv öffnen (Seitenleiste oder **Einstellungen → Apps → Zeitarchiv →
Oberfläche öffnen**; die App muss gestartet sein, und **In der Seitenleiste
anzeigen** muss aktiv sein, damit der Eintrag erscheint) und unter
**Einstellungen → Verbindung** den automatisch
erzeugten API-Token kopieren. Der Token kann dort später neu generiert werden.

### 3. Integration verbinden

Die [Zeitarchiv-Integration](https://github.com/bertel2020/HA-Zeitarchiv)
installieren (über HACS oder manuell, siehe deren README) und in Home
Assistant über **Einstellungen → Geräte & Dienste → Integration hinzufügen →
Zeitarchiv** einrichten. Benötigt werden Host, Port `8127` und der API-Token.

### 4. Archivfilter festlegen

Auf der Integrationskachel **Konfigurieren → Archivfilter bearbeiten** öffnen
und Domains, Entitäten, Bereiche oder Geräte auswählen. Ohne passende Filter
wartet die App auf Daten, archiviert aber nichts.

## Kernfunktionen

Details zur Bedienung jeder Seite stehen im
[Benutzerhandbuch](docs/user-guide.md); hier nur ein funktionaler Überblick.

**Dashboards.** Charts und Vergleichstabellen lassen sich als Kacheln auf
beliebig vielen, frei benannten Dashboards anordnen — nicht nur auf einer
einzigen Startseite. Die Übersichten von Dashboards, Charts und Tabellen
bieten Suche, wählbare Sortierung und einen davon unabhängigen Schalter
„Favoriten zuerst“.

**Energiedashboard.** Eigenständige, per Kachel auf der Dashboard-Übersicht
aktivierbare Ansicht des gesamten Energieflusses als Sankey-Diagramm —
Netzbezug, beliebig viele Erzeuger, beliebig viele Speicher und Verbraucher
(optional zu frei benannten Gruppen zusammengefasst), jeweils mit
Stunde-/Tag-/Monat-/Jahr-Navigation:

- **Kennzahlen und Ringe:** Erzeugung, Verbrauch, Netzbezug, Speicher und
  Einspeisung als KPI-Kacheln (bei mehreren Speichern/Erzeugern als Summe mit
  Aufschlüsselung im Tooltip) — ein Klick führt zum Chart der jeweiligen
  Entität mit dem gerade gewählten Zeitraum, bei mehreren möglichen
  Entitäten über ein kurzes Auswahlfenster; Autarkie-, Eigenverbrauchs-,
  Speicher-SOC- und Wirkungsgrad-Ringe (bei mehreren Speichern
  kapazitätsgewichtet zusammengefasst) mit anklickbarem Monatstrend über die
  letzten drei Jahre.
- **Kosten und CO₂:** Bilanz aus Strompreis- bzw. CO₂-Entität oder einem
  eigenen Festpreis, falls keine passende Entität vorhanden ist — steht die
  Bilanz im Plus (mehr erlöst/vermieden als bezahlt/verursacht), wird das
  eigens hervorgehoben statt nur als Zahl gezeigt.
- **PV-Ertragsprognose** und ein **Tageslastprofil** (stündlicher Verbrauch
  der letzten 7 Tage; bei Monat/Jahr stattdessen nach Wochentag gemittelt).
- **Status-Check:** prüft die Energiebilanz auf Plausibilität, meldet
  veraltete Sensorwerte statt sie unbemerkt zu glätten, und markiert
  Verbraucher/Gruppen, die deutlich über ihrem üblichen Schnitt liegen
  (Schwelle einstellbar, auch abschaltbar).

**Entitäten und Verläufe.** Jede archivierte Entität besitzt eine eigene
Verlaufsansicht mit Zeitraum-Navigation von Stunde bis Dekade, Vergleich mit
Vorperiode oder Vorjahr sowie individuell einstellbarer Auflösung,
Aufbewahrung und Rundung. Ein optionaler, rein app-interner Anzeigename
überschreibt bei Bedarf Home Assistants eigenen Namen nur in der
Darstellung.

**Housekeeping.** Eigener Bereich für Dinge, die sonst leicht übersehen
werden: erkannte Duplikate, inaktive Entitäten (bewusst stillgelegte lassen sich als „Historisch“ ausnehmen), widersprüchliche
Konfigurationskombinationen (z. B. eine Lücken-Erkennung, die durch
Auflösung oder Wertänderungsfilter nie zutreffen kann), ungenutzte
Charts/Tabellen, freier Speicherplatz auf dem Host-Dateisystem, sowie
Speicherplatz-, Aufbewahrungs- und Rotations-Verwaltung an einer Stelle.

**Meldungen.** Die Glocke in der Kopfzeile bündelt Systemhinweise —
empfohlene Wartung, fehlgeschlagene Backup-/Aufbewahrungs-/Importläufe,
verfügbare App- und Integrations-Updates, sowie mehrere
Housekeeping-Prüfungen. Einzelne Meldungen lassen sich befristet oder
dauerhaft stummschalten; echte Fehler nie. Ein rotierender Praxis-Tipp
ergänzt die Meldungen, lässt sich einzeln ausblenden oder komplett
abschalten. Dieselben Meldungen stehen der Home-Assistant-Integration über
`GET /api/notices` zur Verfügung — Grundlage für Home-Assistant-Repairs und
automatisierbare `binary_sensor`-Entities am Zeitarchiv-Gerät. Derselbe
Endpunkt meldet auch das letzte erfolgreiche Backup; die Integration macht
daraus eine eigene Sensor-Entity als Automations-Trigger für ein
Offsite-Ziel (siehe unten).

**Laufende Vorgänge.** Aktionen, die spürbar dauern — Importe, Bereinigung,
Backup, Aufbewahrung, Rotation, Index-Optimierung —, zeigen ihren Stand am
Knopf, wo zählbar zusätzlich als Fortschrittsbalken, und übergreifend an der
Glocke: Sie laufen im Hintergrund weiter, auch wenn die Seite gewechselt
wird. Dort stehen auch die Vorgänge, die von selbst anlaufen (Speicherindex-
Prüfung nach dem Start, nachträglicher Aufbau von Auswertungsstufen). Da
mehrere davon für ihre Dauer alle Schreibzugriffe pausieren, ist die Glocke
die Antwort auf die Frage, warum die App gerade wartet.

**Charts und Tabellen.** Eigene Charts können mehrere Entitäten mit
unterschiedlichen Einheiten überlagern. Vergleichstabellen kombinieren
einzelne Entitäten, Summengruppen und Formeln über frei gewählte
Zeitspalten (z. B. Monat für Monat über mehrere Jahre). Bei Schaltern lassen
sich Einschaltdauer, Anzahl der Einschaltungen oder beides zeigen.

**Datenpflege.** Ausreißer, Lücken, doppelte Zeitstempel und gerundet
gleiche Wiederholungen werden erkannt und lassen sich einzeln korrigieren
oder als zunächst rückgängig machbare Soft-Delete-Markierung entfernen.
Physisch entfernt werden markierte Werte erst durch einen separaten,
endgültigen Schritt.

**Statistik.** Zeigt Bestand, Speicherbedarf, Zuwachs und Wachstum über die
Zeit; der SQLite-Index kann bei Bedarf kontrolliert optimiert werden.

**Demo-Modus.** Eine Add-on-Option lässt die App komplett getrennt von den
echten Daten mit synthetischen Vorführ-/Testdaten laufen — ein simulierter
Haushalt mit PV-Anlage, Wallbox, Balkonkraftwerk und Heimspeicher. Erzeugt
sich beim ersten Start automatisch, lässt sich per Zeitplan aktuell halten
oder jederzeit manuell ergänzen bzw. neu erzeugen, und rückstandslos wieder
entfernen — praktisch für einen ersten Eindruck oder eine dauerhafte
Schaufenster-Instanz. Details: [Benutzerhandbuch →
Demo-Modus](docs/user-guide.md#demo-modus).

**Import und Export.** Bestehende Historie lässt sich aus Symcon-Exporten,
frei zuordenbaren CSV-Dateien oder direkt aus der laufenden
Home-Assistant-Instanz übernehmen. Der empfohlene Vollimport verbindet ältere
Stundenstatistik automatisch und ohne zeitliche Überschneidung mit der jüngeren
Rohhistorie; beide Quellen bleiben auch einzeln importierbar.
Jeder Import bleibt als Report nachvollziehbar; bereits vorhandene
Zeitstempel werden dabei nie dupliziert. Der laufende Monat wird automatisch
im Hot Buffer ergänzt; historische Lücken in abgeschlossenen Archiven lassen
sich optional schließen. Der Dry Run stellt zusätzlich eine ausführliche
Debug-Datei zur Diagnose bereit. Unter System → Export führt ein
Assistent zur CSV-Datei (mehrere Entitäten als ZIP): mit Zeitraum und wahlweise
gröberer Auflösung (Minute, Stunde, Tag) statt der kompletten Rohwerte.

## Screenshots

<p align="center">
  <a href="docs/img/startseite-light.png"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/startseite-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/startseite-light.png">
    <img src="docs/img/startseite-light.png" alt="Startseite mit Kennzahlen und Standard-Dashboard" width="270">
  </picture></a>
  <a href="docs/img/energiedashboard-light.png"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/energiedashboard-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/energiedashboard-light.png">
    <img src="docs/img/energiedashboard-light.png" alt="Energiedashboard: Sankey-Energiefluss über einen Monat" width="270">
  </picture></a>
  <a href="docs/img/entitaeten.png"><img src="docs/img/entitaeten.png" alt="Entitätenübersicht mit Suche und Filtern" width="270"></a>
  <br><sub>Startseite &nbsp;·&nbsp; Energiedashboard &nbsp;·&nbsp; Entitätenübersicht</sub>
</p>

<p align="center">
  <a href="docs/img/tabelle.png"><img src="docs/img/tabelle.png" alt="Vergleichstabelle über mehrere Zeiträume" width="270"></a>
  <a href="docs/img/meldungen.png"><img src="docs/img/meldungen.png" alt="Meldungs-Center in der Kopfzeile" width="270"></a>
  <a href="docs/img/energiedashboard-scheme-ha.png"><img src="docs/img/energiedashboard-scheme-ha.png" alt="Farbschema Home Assistant" width="270"></a>
  <br><sub>Vergleichstabelle &nbsp;·&nbsp; Meldungs-Center &nbsp;·&nbsp; Farbschema „Home Assistant"</sub>
</p>

<p align="center">
  <a href="docs/img/datenqualitaet-light.png"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/datenqualitaet-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/datenqualitaet-light.png">
    <img src="docs/img/datenqualitaet-light.png" alt="Datenqualität: Ausreißer, Lücken, Duplikate und Zählerrückgänge je Entität" width="270">
  </picture></a>
  <a href="docs/img/wiederherstellen-assistent-light.png"><img src="docs/img/wiederherstellen-assistent-light.png" alt="Wiederherstellen mit Auswahl: alles, einzelne Entitäten oder nur Einstellungen" width="270"></a>
  <a href="docs/img/langzeit-vergleich-dark.png"><img src="docs/img/langzeit-vergleich-dark.png" alt="Langzeit-Vergleich: ein Jahr je Linie mit Ø-Linie und Tabelle Jahr × Monat" width="270"></a>
  <br><sub>Datenqualität &nbsp;·&nbsp; Wiederherstellen mit Auswahl &nbsp;·&nbsp; Langzeit-Vergleich</sub>
</p>

<p align="center">
  <a href="docs/img/wetterdashboard-light.png"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/wetterdashboard-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/wetterdashboard-light.png">
    <img src="docs/img/wetterdashboard-light.png" alt="Wetterdashboard: aktuelle Werte und Zeiträume im Vergleich zum Vorjahr" width="270">
  </picture></a>
  <a href="docs/img/wetter-langzeit-light.png"><img src="docs/img/wetter-langzeit-light.png" alt="Wetterdashboard, Reiter Langzeit: Kenntage je Jahr" width="270"></a>
  <a href="docs/img/energie-langzeit-light.png"><picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/energie-langzeit-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/energie-langzeit-light.png">
    <img src="docs/img/energie-langzeit-light.png" alt="Energiedashboard, Reiter Langzeit: Zeiträume im Vergleich zum Vorjahr" width="270">
  </picture></a>
  <br><sub>Wetterdashboard &nbsp;·&nbsp; Wetter: Kenntage &nbsp;·&nbsp; Energie: Langzeit</sub>
</p>

<p align="center"><sub>Passt sich automatisch Hell/Dunkel an (siehe Startseite/Energiedashboard oben); neben „Zeitarchiv" (Standard) und „Home Assistant" auch als „Modern" wählbar. Weitere Ansichten: <a href="docs/img">docs/img</a>.</sub></p>

## Speicherung und Aufbewahrung

```text
laufender Monat      abgeschlossene Monate        Langzeitabfragen
Hot Buffer (CSV)  ─► Parquet + zstd            ─► vorberechnete Rollups
```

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
den Add-on-Optionen. Für andere Ziele (S3, Cloud) meldet die App das letzte erfolgreiche Backup an die Home-Assistant-Integration,
die daraus eine Sensor-Entity und ein Automations-Blueprint macht (siehe
Integrations-README); die Übertragung übernimmt dann eine eigene Automation,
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
freigegebener Entitäten (Einstellungen → Verbindung, standardmäßig aus).
Oberfläche, freie Abfragen, CSV-Export der Oberfläche, Backups, Importe und
Verwaltungsrouten antworten dort mit HTTP 404. Importpfade werden normalisiert, Archive auf Zip-Bomb-Muster geprüft
und dynamische Inhalte mit restriktiven Sicherheitsheadern ausgeliefert.

## Einstellungen und Konfiguration

Darstellung, Archivierungs-Standards, Verbindung, Diagnose und mehr werden
vollständig in der App verwaltet und im Zeitarchiv-Index gespeichert — siehe
[Benutzerhandbuch → Einstellungen im
Detail](docs/user-guide.md#einstellungen-im-detail). Speicherplatz,
Aufbewahrung und Rotation liegen im eigenen [Housekeeping-Bereich](docs/user-guide.md#housekeeping).
Die Supervisor-Optionen sind `timezone` (IANA-Zeitzone, Standard
`Europe/Berlin`) und `demo_mode` (schaltet die App auf eine synthetische
Vorführ-/Testinstanz um, siehe [Benutzerhandbuch →
Demo-Modus](docs/user-guide.md#demo-modus)) — beide brauchen nach einer
Änderung einen Add-on-Neustart.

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
- Die Ingress-Seiten sind nicht als eigenständige Lovelace-Karten oder
  öffentliche Chart-URLs gedacht.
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
