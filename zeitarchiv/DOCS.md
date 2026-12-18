# Zeitarchiv

*[English version](DOCS.en.md)*

Zeitarchiv archiviert ausgewählte Home-Assistant-Zustände langfristig und
platzsparend als Parquet-Dateien. Die separat zu installierende
Zeitarchiv-Integration sendet die Zustandsänderungen an die App; Ingress
stellt Archiv, Charts, Tabellen, Import/Export, Bereinigung, Aufbewahrung und
Backup / Restore in der Home-Assistant-Oberfläche bereit.

**[Benutzerhandbuch](docs/user-guide.md)** — Einrichtung, jede Seite im
Detail, Einstellungen-Referenz, typische Aufgaben.

<p align="center">
  <a href="https://buymeacoffee.com/bertel2020"><img src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00?logo=buy-me-a-coffee&logoColor=black" alt="Buy Me a Coffee"></a>
  <a href="https://ko-fi.com/bertel2020"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi"></a>
  <a href="https://paypal.me/RobertoMartins"><img src="https://img.shields.io/badge/PayPal-donate-00457C?logo=paypal&logoColor=white" alt="PayPal"></a>
</p>

## Einrichtung

1. App installieren und starten.
2. Zeitarchiv über die Home-Assistant-Seitenleiste öffnen. Fehlt der Eintrag,
   unter **Einstellungen → Apps → Zeitarchiv** prüfen, dass die App gestartet
   ist, und **In der Seitenleiste anzeigen** aktivieren; alternativ dort
   **Oberfläche öffnen** klicken.
3. Unter **Einstellungen → Verbindung** den beim ersten Start automatisch
   erzeugten API-Token kopieren.
4. Die Zeitarchiv-Integration installieren (über HACS oder manuell von
   [github.com/bertel2020/HA-Zeitarchiv](https://github.com/bertel2020/HA-Zeitarchiv))
   und mit Host `localhost`, Port `8127` und diesem Token einrichten.
   Meldet die Einrichtung „Verbindung fehlgeschlagen“, obwohl die App läuft,
   stattdessen Host `127.0.0.1` eintragen: Auf manchen Systemen löst `localhost`
   zuerst zu IPv6 (`::1`) auf, und darüber ist die App nicht erreichbar.
5. Auf der Integrationskachel unter **Konfigurieren → Archivfilter
   bearbeiten** die zu archivierenden Domains, Entitäten, Bereiche oder
   Geräte auswählen. Ohne Filter kommen keine Daten an — ohne Fehlermeldung.

Woran erkenne ich, dass Daten ankommen? Unter **Einstellungen → Verbindung**
zeigt „Letzter empfangener Wert" den Zeitpunkt des zuletzt verarbeiteten
Schreibvorgangs; bleibt er leer oder alt, liegt es an Schritt 5 (Filter)
oder Schritt 3/4 (Token/Host).

Die vollständige Oberfläche ist nur über den authentifizierten
Home-Assistant-Ingress erreichbar. Der veröffentlichte Port `8127` dient der
Integration: Sie schreibt darüber die Werte und liest für die Lovelace-Karte,
den KI-Zugriff und andere Integrationen auch Daten aus dem Archiv. Jeder
Aufruf braucht einen Token. Der API-Token berechtigt zum Lesen und zum
Schreiben, deshalb gehört er nur in die Integration. Für eigene Skripte gibt
es unter **Einstellungen → Verbindung → API-Zugriff (nur lesen)** einen
Lese-Token: Er gilt für den Verbindungstest und den Export der freigegebenen
Entitäten, nie zum Schreiben, und ist standardmäßig aus.

## Konfiguration

Die App-Option `timezone` legt die IANA-Zeitzone für Navigation, Zeitpläne und
Darstellung fest; Standard ist `Europe/Berlin`. Auflösung, Aufbewahrung und
weitere Archivierungs-Standards werden global unter **Einstellungen →
Archivierung** festgelegt und lassen sich pro Entität überschreiben. Weitere
Einstellungen werden direkt in der App verwaltet und im App-Datenverzeichnis
dauerhaft gespeichert.

Die App-Option `demo_mode` schaltet die App auf eine eigene, komplett von
den echten Daten getrennte Instanz mit synthetischen Vorführ-/Testdaten um
— siehe [Benutzerhandbuch → Demo-Modus](docs/user-guide.md#demo-modus).
Die App-Option `webdav_password` ist das Passwort für ein WebDAV-Ziel der
Backups (Karte **Externes Ziel** unter System → Backup / Restore); sie steht
bewusst nicht in der App-Datenbank, damit sie nicht in den Backups landet.
Alle Optionen brauchen nach einer Änderung einen Add-on-Neustart.

Das optionale Energiedashboard (Energiefluss als Sankey-Diagramm, dazu
Autarkie-, Kosten- und CO₂-Auswertung) lässt sich über eine Kachel auf der
Dashboard-Übersicht aktivieren, sobald die relevanten Zähler-Entitäten
archiviert werden.

Vor Updates oder umfangreichen Importen empfiehlt sich ein Backup unter
**System → Backup / Restore**.

Ausgeführte Symcon- und CSV-Importe werden unter **Import → Reports** dauerhaft
protokolliert. Dort lassen sich Ergebnisse filtern, im Detail prüfen und als
JSON herunterladen. Importvorschauen erzeugen keinen Report.

Ausführliche Funktions- und Grenzwerthinweise stehen in der mitgelieferten
[README.de.md](README.de.md).
