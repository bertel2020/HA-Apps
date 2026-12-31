# Benutzerhandbuch

*[English version](en/user-guide.md)*

Dieses Dokument ist die ausführliche Anleitung für Nutzer der App — Schritt
für Schritt, aufgabenorientiert, jede Seite im Detail. Für einen kurzen
Überblick (was die App ist, Kernfunktionen auf einen Blick) siehe die
[App-README](../README.de.md); technische Interna für Entwickler stehen in den
übrigen Dokumenten dieses Ordners (siehe [README.md](README.md)).

## Inhalt

**Einrichtung**
- [Erste Schritte](#erste-schritte)

**Schnelleinstieg**
- [Typische Aufgaben](#typische-aufgaben) — "ich will X tun" → direkt zur Lösung

**Die Seiten im Überblick**
- [Die Übersichtsseite](#die-übersichtsseite)
- [Übersichten durchsuchen und sortieren](#übersichten-durchsuchen-und-sortieren)
- [Erklärungen zu einem Feld](#erklärungen-zu-einem-feld)
- [Auf dem Telefon](#auf-dem-telefon)
- [Dashboards](#dashboards)
- [Energiedashboard](#energiedashboard)
  - [Einrichtung](#einrichtung)
  - [Benötigte und sinnvolle Entitäten](#benötigte-und-sinnvolle-entitäten)
  - [Kosten, Grundpreis und fehlende Preise](#kosten-grundpreis-und-fehlende-preise)
  - [Aufbewahrung richtig einstellen](#aufbewahrung-richtig-einstellen)
  - [Energiefluss und Verbraucher-Gruppen](#energiefluss-und-verbraucher-gruppen)
  - [Geräte hinter einem Zwischenzähler](#geräte-hinter-einem-zwischenzähler)
  - [Kennzahlen, Ringe und Badges](#kennzahlen-ringe-und-badges)
  - [Status, Datenqualität und Auffälligkeiten](#status-datenqualität-und-auffälligkeiten)
  - [Tageslastprofil](#tageslastprofil)
  - [Energiebericht](#energiebericht)
  - [Link auf einen Zeitraum](#link-auf-einen-zeitraum)
- [Zählerstände](#zählerstände)
- [Wetterdashboard](#wetterdashboard)
  - [Rollen](#rollen)
  - [Kacheln und Vergleichstabelle](#kacheln-und-vergleichstabelle)
  - [Sonne, Licht und Wetterlage](#sonne-licht-und-wetterlage)
  - [Reiter Niederschlag](#reiter-niederschlag)
  - [Monatsvergleich](#monatsvergleich)
  - [Reiter Langzeit (Wetter)](#reiter-langzeit-wetter)
  - [Reiter Heizen](#reiter-heizen)
- [Entitäten und Verläufe](#entitäten-und-verläufe)
  - [Mehrere Entitäten löschen](#mehrere-entitäten-löschen)
  - [Kategorien](#kategorien)
  - [Zeitraum-Navigation](#zeitraum-navigation)
  - [Darstellung](#darstellung)
  - [Wie Mittelwerte entstehen](#wie-mittelwerte-entstehen)
  - [In einen Ausschnitt hineinzoomen](#in-einen-ausschnitt-hineinzoomen)
  - [Markierte Werte sehen](#markierte-werte-sehen)
  - [Vergleich](#vergleich)
  - [Kennzahlen und Legende](#kennzahlen-und-legende)
  - [Ansicht sichern](#ansicht-sichern)
  - [Gespeicherte Optionen](#gespeicherte-optionen)
- [Charts](#charts)
  - [Entitäten und Darstellung](#entitäten-und-darstellung)
  - [Donut statt Zeitverlauf](#donut-statt-zeitverlauf)
  - [Zeitraum und Vergleich](#zeitraum-und-vergleich)
  - [Unterschiede zur Verlaufsansicht einer einzelnen Entität](#unterschiede-zur-verlaufsansicht-einer-einzelnen-entität)
  - [Mehrere Bereiche](#mehrere-bereiche)
  - [Reihenfolge, Namen und Sichtbarkeit](#reihenfolge-namen-und-sichtbarkeit)
  - [CSV- und Bild-Export](#csv--und-bild-export)
  - [Was wird gespeichert — und was nicht](#was-wird-gespeichert--und-was-nicht)
- [Tabellen](#tabellen)
  - [Zeilen](#zeilen)
  - [Spalten](#spalten)
  - [Aggregation und Formatierung](#aggregation-und-formatierung)
  - [Formeln](#formeln)
  - [Darstellung](#darstellung-1)
- [Statistik](#statistik)

**Entitäten konfigurieren &amp; pflegen**
- [Entität konfigurieren](#entität-konfigurieren)
  - [Womit fange ich an?](#womit-fange-ich-an)
  - [App-Anzeigename](#app-anzeigename)
  - [Auflösung](#auflösung)
  - [Aufbewahrung](#aufbewahrung)
  - [Nachkommastellen](#nachkommastellen)
  - [Wertänderungsfilter](#wertänderungsfilter)
  - [Lücken-Erkennung](#lücken-erkennung)
  - [Ausreißer-Erkennung](#ausreißer-erkennung)
  - [Anzeigemodus](#anzeigemodus)
  - [Eigener Link](#eigener-link)
  - [Was rückwirkend wirkt — und was nicht](#was-rückwirkend-wirkt--und-was-nicht)
  - [Datenverwaltung](#datenverwaltung)
- [Bereinigung](#bereinigung)
- [Datenhandling](#datenhandling)
  - [Der Weg eines Werts](#der-weg-eines-werts)
  - [Aufbewahrung (Retention)](#aufbewahrung-retention)
  - [Werte löschen: drei Stufen](#werte-löschen-drei-stufen)
  - [Werte ändern und hinzufügen](#werte-ändern-und-hinzufügen)
  - [Lücken, Duplikate, Wiederholungen und Zählerrückgänge im Detail](#lücken-duplikate-wiederholungen-und-zählerrückgänge-im-detail)
- [Datenqualität](#datenqualität)
  - [Zu prüfen](#zu-prüfen)
  - [Alle Befunde](#alle-befunde)
- [Housekeeping](#housekeeping)

**Import, Export &amp; Sicherung**
- [Import und Export](#import-und-export)
  - [Symcon](#symcon)
  - [CSV](#csv)
  - [Home Assistant](#home-assistant)
  - [VictoriaMetrics](#victoriametrics)
  - [InfluxDB](#influxdb)
  - [Reports](#reports)
  - [Duplikatschutz](#duplikatschutz)
  - [CSV-Export](#csv-export)
  - [Monatsbericht per E-Mail](#monatsbericht-per-e-mail)
  - [Zählerbericht per E-Mail](#zählerbericht-per-e-mail)
- [Backup / Restore](#backup--restore)
- [Demo-Modus](#demo-modus)

**Referenz**
- [Protokoll](#protokoll)
- [Einstellungen im Detail](#einstellungen-im-detail)

**Hilfe**
- [Häufige Fragen](#häufige-fragen)

## Erste Schritte

1. **App installieren** — über den Add-on-Store (Repository
   `https://github.com/bertel2020/HA-Apps` hinzufügen) oder manuell. Details:
   [App-README → Installation](../README.de.md#installation).
2. **API-Token kopieren** — Zeitarchiv über die Home-Assistant-Seitenleiste
   öffnen, **Einstellungen → Verbindung**, Token kopieren. Der Token wird
   beim ersten Start automatisch erzeugt und ist nur für diese Zeitarchiv-
   Installation gültig.
3. **Integration installieren** — [github.com/bertel2020/HA-Zeitarchiv](https://github.com/bertel2020/HA-Zeitarchiv),
   über HACS oder manuell. In Home Assistant unter **Einstellungen → Geräte
   & Dienste → Integration hinzufügen → Zeitarchiv** Host (`localhost`),
   Port (`8127`) und Token eintragen.
4. **Label vorbereiten** — Zeitarchiv wählt Entitäten bevorzugt über
   Home-Assistant-Labels aus. Gibt es dafür schon ein passendes Label (z. B.
   ein thematisches wie „Energie" oder ein eigens für Zeitarchiv
   angelegtes), diesen Schritt überspringen und das Label direkt in
   Schritt 5 auswählen. Sonst zuerst eines anlegen: in Home Assistant unter
   **Einstellungen → Bereiche, Labels & Zonen → Labels → Label
   hinzufügen** — ein Name genügt, Farbe und Icon sind optional. Danach das
   neue Label den gewünschten Entitäten, Geräten oder Bereichen zuweisen:
   entweder einzeln über deren Einstellungsseite (Zahnrad-Symbol → Feld
   „Labels"), oder gesammelt über **Einstellungen → Geräte & Dienste →
   Entitäten** — dort mehrere Entitäten per Checkbox markieren und über die
   Werkzeugleiste am unteren Rand „Label hinzufügen" wählen. Diese
   Reihenfolge — erst Label anlegen, dann Entitäten labeln, erst danach in
   Zeitarchiv konfigurieren — erspart den Umweg über eine leere Auswahl in
   Schritt 5.
5. **Archivfilter festlegen** — auf der Integrationskachel **Konfigurieren →
   Archivfilter bearbeiten**: das vorbereitete Label auswählen — alle damit
   verknüpften Entitäten landen automatisch im Filter, auch neu
   hinzukommende, ohne dass hier je nachträglich etwas ergänzt werden muss.
   Unter „Weitere Auswahlmöglichkeiten" lassen sich zusätzlich oder
   stattdessen einzelne Entitäten, Bereiche, Geräte oder Entitätsmuster
   erfassen — sinnvoll für Einzelfälle, die kein eigenes Label rechtfertigen.
   Ohne Filter kommen keine Daten an; die App wartet dann untätig, ohne
   Fehler anzuzeigen.
6. Nach dem ersten empfangenen Wert erscheint die Entität automatisch in
   **Entitäten** — mit den globalen Standardwerten aus **Einstellungen →
   Archivierung**. Diese Standards lassen sich pro Entität jederzeit
   individuell überschreiben (siehe [Entität konfigurieren](#entität-konfigurieren)).
7. Filter, Token oder Standards lassen sich jederzeit nachträglich ändern —
   bereits archivierte Werte bleiben davon unberührt, nur künftige Werte
   folgen den neuen Einstellungen. Neue Entitäten mit demselben Label
   erscheinen automatisch, ohne dass der Filter erneut bearbeitet werden
   muss.

**Woran erkenne ich, dass Daten ankommen?** Unter **Einstellungen →
Verbindung** zeigt "Letzter empfangener Wert" den Zeitpunkt des zuletzt
verarbeiteten Schreibvorgangs. Bleibt dieser Wert dauerhaft leer oder alt,
liegt es entweder an fehlenden oder falsch zugewiesenen Archivfiltern
(Schritt 4/5) oder an einem falschen Token/Host in der Integration
(Schritt 3).

## Typische Aufgaben

**"Ein Sensor sendet unplausible Ausreißer."**
→ Entität öffnen → Zahnrad-Symbol → Ausreißer-Erkennung auf ein passendes
Vielfaches einstellen und an der Quote darunter ablesen, was das bewirkt
(bei Schaltern gibt es die Einstellung nicht, siehe
[Ausreißer-Erkennung](#ausreißer-erkennung)) → zurück zur
Verlaufsansicht →
**Bereinigen** → erkannte Ausreißer prüfen und löschen (Soft-Delete,
rückgängig machbar) → **Housekeeping → Speicherplatz**, wenn der Platz
tatsächlich freigegeben werden soll.

**"Ich will Innen- und Außentemperatur über die letzten 12 Monate
vergleichen."**
→ **Tabellen** → neue Tabelle → 12 Spalten (Zeitraum-Typ "Monat", Versatz 0
bis −11) → zwei Zeilen (je eine Entität) → optional eine Formel-Zeile für
die Differenz.

**"Ein Dashboard auf einem Wandtablet soll sich nicht versehentlich
verändern."**
→ Dashboard öffnen → Editor → "Fixiert" aktivieren.

**"Ich möchte alte Symcon-Daten übernehmen, ohne HA-Live-Daten zu
verdoppeln."**
→ **Import → Symcon** → ZIP hochladen → Zuordnung prüfen → Import starten.
Bereits vorhandene Zeitstempel werden automatisch übersprungen, unabhängig
von der Quelle.

**"Ich nutze kein Symcon und möchte trotzdem die bisherige HA-Historie
übernehmen."**
→ **Import → Home Assistant** → Entitäten auswählen, optional
"Verfügbarkeit prüfen" → Vorschau (Dry Run) → Import starten.

**"Eine Entität sendet nicht mehr, ich will sie aber behalten."**
→ Entität einfach unverändert lassen — bereits archivierte Werte bleiben
erhalten, Charts und Tabellen zeigen weiterhin die vorhandene Historie.
Erst bei Bedarf über das Zahnrad-Symbol **Alle Werte löschen** oder
**Entität entfernen** verwenden.

**"Ich will vor einem größeren Eingriff (Import, Bereinigung, Update) auf
Nummer sicher gehen."**
→ **System → Backup / Restore** → Backup erstellen → herunterladen oder im
konfigurierten Zeitplan belassen.

**"Ich möchte die App vorführen oder ausprobieren, ohne echte Daten zu
riskieren."**
→ Add-on-Konfiguration → Option `demo_mode` aktivieren → Add-on neu starten
→ siehe [Demo-Modus](#demo-modus). Die echten Daten bleiben dabei
unangetastet in einem komplett eigenen Verzeichnis.

## Die Übersichtsseite

Die Übersicht (im Menü über das Haus-Symbol erreichbar, `/uebersicht`)
zeigt oben eine Kennzahlenübersicht (Anzahl Entitäten, Datensätze,
Speicherbedarf) und darunter das **Standard-Dashboard** — dieselbe
Kachel-Ansicht wie unter **Dashboards**, nur fest der Übersicht zugeordnet
und nicht umbenennbar oder löschbar. Es lässt sich wie jedes andere
Dashboard mit Kacheln bestücken, umsortieren und fixieren (siehe unten).

Zwei Dinge gelten nur für die Übersicht und stehen im Editor des
Standard-Dashboards (**Dashboards → Bearbeiten**) unter **Übersichtsseite**,
nicht mehr in den Einstellungen: Die **Kacheln der Übersicht** sind die
Sprungziele oben auf der Seite (Energie- und Wetterdashboard, eigene
Dashboards, Charts, Tabellen, Entitäten, Statistik, Housekeeping, Import,
Export). Bis zu 10 sind gleichzeitig aktiv; mit den Pfeilen lässt sich die
Reihenfolge ändern. **Statistik-Kacheln in der Übersicht** (Nur bei
Auffälligkeit, Immer oder Aus) steuert, ob die Kennzahlen zusätzlich als
Kacheln erscheinen oder nur ein schmaler Streifen, wenn in Housekeeping etwas
offen ist. Beide Optionen speichern sofort, nicht erst mit „Speichern“.

Was beim Öffnen von Zeitarchiv über die HA-Sidebar erscheint (Übersicht,
Energiedashboard oder Wetterdashboard), legt **Einstellungen → Darstellung →
Startseite** fest. Der „Übersicht"-Eintrag in der Kopfzeile führt davon
unabhängig immer zur Übersicht selbst.

Die Glocke in der Kopfzeile (auf jeder Seite sichtbar) zeigt an, was gerade
im Hintergrund arbeitet (siehe [Was gerade läuft](#was-gerade-läuft)), und
aktuelle Systemmeldungen — z. B. eine empfohlene Index-Optimierung, einen
fehlgeschlagenen Backup- oder Aufbewahrungslauf, oder ein verfügbares
Update. Nicht-kritische Meldungen (Info/Warnung) lassen sich einzeln für
1 Stunde, 1 Tag, 7 Tage, 30 Tage oder dauerhaft stummschalten; Fehler nie.
Bereits stummgeschaltete Meldungen bleiben unter **Einstellungen →
Meldungen** einsehbar und lassen sich dort vorzeitig wieder aktivieren.

## Übersichten durchsuchen und sortieren

Die drei Übersichten **Dashboards**, **Charts** und **Tabellen** funktionieren
gleich: eine Kachel je Eintrag, darüber eine Zeile zum Suchen und Sortieren.

- **Suche** filtert nach dem Namen, ohne auf Groß- und Kleinschreibung zu
  achten. Umlaute lassen sich auch umschrieben eingeben: „ubersicht“ oder
  „uebersicht“ findet ebenso „Übersicht“.
- **Sortierung**: neueste zuerst (Vorgabe), älteste zuerst, Name A–Z oder
  Name Z–A.
- **Favoriten zuerst** ist ein eigener Schalter neben der Sortierung, kein
  eigener Sortiermodus. Eingeschaltet stehen favorisierte Einträge oben,
  innerhalb der Favoriten und darunter gilt die gewählte Sortierung
  unverändert weiter — beides ist also frei kombinierbar. Der Schalter ist
  standardmäßig aktiv.
- Suchbegriffe wirken nur für den Moment; die gewählte Sortierung und der
  Favoriten-Schalter werden je Übersicht im Browser gemerkt und gelten beim
  nächsten Aufruf wieder.

Ein Klick auf eine Kachel öffnet den Eintrag. Alles Weitere — Bearbeiten,
Duplizieren, Löschen — steht im Kachelmenü (⋮) oben rechts, der Stern daneben
schaltet den Favoriten um.

**Namen** von Dashboards, Charts und Tabellen sind jeweils innerhalb ihrer
Gattung eindeutig und höchstens 50 Zeichen lang. Beim Vergleich spielen Groß-
und Kleinschreibung sowie Leerzeichen am Rand keine Rolle: neben einem Chart
„Wind“ lässt sich kein zweites „wind“ anlegen. Ein bereits vergebener Name
wird beim Speichern mit einem Hinweis abgelehnt. Duplikate zählen selbst
hoch — „Wind (Kopie)“, danach „Wind (Kopie 2)“ und so weiter.

## Erklärungen zu einem Feld

Wo ein Feld oder ein Abschnitt eine Erklärung hat, steht ein kleines „i" neben
seiner Beschriftung. Ein Klick darauf klappt den Text auf, ein weiterer wieder
zu — so steht die Erklärung beim Einrichten zur Verfügung, ohne danach
dauerhaft Platz zu belegen. Das gilt auf allen Bildschirmbreiten gleich.

Nicht alles klappt weg: **Warnungen** („entfernt markierte Datensätze
endgültig") und **Statuszeilen** („Liste wird beim Öffnen geladen …", „12
doppelte Zeitstempel in den letzten 30 Tagen") stehen ungefragt da. Wo eine
Warnung einen nicht umkehrbaren Verlust ankündigt, trägt sie zusätzlich eine
farbige Kante am linken Rand.

## Auf dem Telefon

Zeitarchiv ist dieselbe Anwendung, ob im Browser am Schreibtisch oder auf dem
Telefon — nur zeigen Listen dort weniger auf einmal. Zwei Dinge sehen deshalb
auf schmalen Bildschirmen anders aus.

**Listen werden zu Karten.** Statt einer Tabelle, die seitwärts geschoben
werden muss, bekommt jede Zeile eine eigene Karte, in der jeder Wert seine
Spaltenüberschrift bei sich trägt. Die Karte ist zunächst **eingeklappt** und
zeigt den Namen und einen Leitwert — in der Entitätenliste den letzten Wert,
auf der Housekeeping-Seite ebenso. Der Pfeil rechts oben klappt den Rest auf
und wieder zu; der Stern daneben schaltet den Favoriten um. Zugeklappt passen
so rund sieben Einträge auf einen Bildschirm statt drei.

**Alle Einstellungen einer Liste stehen im Menü „Ansicht".** Filter,
Spaltenauswahl und Sortierung ziehen dort zusammen, neben dem Suchfeld. Die
Suche bleibt sichtbar, weil sie die häufigste Handlung ist. Ist mindestens ein
Filter gesetzt, steht die Zahl im Knopf: „Ansicht (2)". Das gilt für die
Entitätenliste, den CSV-Export und die Übersichten für Dashboards, Charts und
Tabellen.

**Am Schreibtisch ändert sich nichts.** Beide Punkte gelten unterhalb von
640 Pixeln Fensterbreite. Wer ein Browserfenster schmal zieht, sieht dieselbe
Ansicht wie auf dem Telefon; beim Aufziehen kommt die gewohnte Tabelle mit
ihrer Werkzeugleiste zurück.

Zwei Kleinigkeiten am Rande: Lange Entitäts-IDs enden auf Karten mit
Auslassungspunkten statt in einer zweiten Zeile umzubrechen — der vollständige
Name steht darüber, die ganze ID auf der Detailseite der Entität. Und ein
schmaler Verlauf am Rand einer Tabelle zeigt an, dass dort seitwärts noch
etwas kommt; er erscheint nur, wenn es tatsächlich etwas zu scrollen gibt.

## Dashboards

- **Dashboards**-Menüpunkt (Hauptnavigation) klappt eine Liste aller
  vorhandenen Dashboards auf. Von dort: neues Dashboard anlegen, ein
  bestehendes öffnen, umbenennen, favorisieren, duplizieren, als
  **Standard-Dashboard** festlegen (dieses erscheint dann auf der
  Übersichtsseite und steht in der Dashboard-Übersicht immer an erster Stelle,
  unabhängig von Sortierung oder „Favoriten zuerst“) oder löschen.
  Es gibt keine Obergrenze für die Anzahl der Dashboards. Das
  Standard-Dashboard trägt einen farbigen Kopfstreifen zur leichteren
  Wiedererkennung (dieselbe Idee wie bei der Energiedashboard-Kachel oben in
  der Liste); steht **Einstellungen → Darstellung → Startseite** auf
  Energiedashboard oder Wetterdashboard, zeigt dessen Kachel zusätzlich ein kleines
  Haus-Symbol.
- Ein Klick auf die Kachel öffnet das Dashboard; „Bearbeiten“, „Duplizieren“,
  „Als Standard festlegen“ und „Löschen“ stehen im Kachelmenü (⋮).
  Suchfeld, Sortierung und der Schalter „Favoriten zuerst“ über den Kacheln
  funktionieren wie bei Charts und Tabellen (siehe
  [Übersichten durchsuchen und sortieren](#übersichten-durchsuchen-und-sortieren)).
- Jedes Dashboard zeigt bis zu 30 Kacheln — Charts, Tabellen und
  **Werte-Kacheln** gemischt — in frei wählbarer Größe (1×1 bis 3×3, im
  Präzisen Modus bis 6×6). Per Drag-and-drop anordnen; über das Kachelmenü
  (⋮) Größe ändern, duplizieren (Charts/Tabellen) oder entfernen. Das
  Entfernen einer Kachel löscht nur die Platzierung, nicht das zugrunde
  liegende Chart oder die Tabelle.
- **4 Kacheln pro Zeile:** Ist unter **Einstellungen → Darstellung** die
  **Breite Darstellung (experimentell)** eingeschaltet, bietet der
  Dashboard-Editor den Schalter „4 Kacheln pro Zeile“. Er gilt je Dashboard und
  wirkt ab 1500 px Fensterbreite (im Präzisen Modus sind es dann acht Spalten);
  darunter bleiben es drei. Gespeicherte Größen gehen beim Umschalten nicht
  verloren: Eine 4 breite Kachel erscheint bei drei Spalten über die ganze
  Zeile, das Größenmenü weist darauf hin.
- **Sektionen** gliedern viele Kacheln in benannte Abschnitte: über die
  "+"-Kachel, Reiter "Sektion", einen Namen vergeben. Ein Sektionskopf lässt
  sich per Chevron ein-/ausklappen (nur lokal im Browser gemerkt) und über
  sein eigenes Menü (⋮) wieder entfernen — die enthaltenen Kacheln bleiben
  dabei erhalten und rutschen in die vorherige Sektion (oder werden "ohne
  Sektion", falls es die erste war). Sektionen zählen nicht gegen das
  30-Kacheln-Limit.
- **Werte-Kachel:** pinnt den aktuellen Wert einer einzelnen Entität direkt
  aufs Dashboard, ohne dafür ein Chart anzulegen. Dieselbe Entität lässt
  sich auch mehrfach anheften, jede Kachel mit eigenen, unabhängigen
  Einstellungen — z. B. eine mit Hauptwert „Aktuell", eine zweite mit
  „Ø" über einen anderen Zeitraum. Nach dem Anheften öffnet
  sich sofort die Konfiguration. Bei einer Entität vom Typ **Zähler** ist der
  große Wert nicht der Zählerstand, sondern der **Zuwachs** im gewählten
  Zeitraum (Kürzel „+") — der Stand seit Inbetriebnahme lässt sich über
  „Aktuell" weiterhin einstellen. Das gilt für neu angeheftete Kacheln;
  bestehende bleiben, wie sie eingestellt sind. Zeitraum (Std./Tag/Woche/
  Monat/Jahr) und ob dieser **Laufend** (angefangene Kalenderperiode, „Tag"
  ab Mitternacht) oder **Rollierend** (festes Fenster relativ zu jetzt,
  „Tag" = letzte 24 Stunden) gilt, bestimmen zusammen, worüber sich
  Kennzahlen und Sparkline berechnen. Als **Hauptwert** (die große Zahl)
  lässt sich neben „Aktuell" auch Min/Durchschnitt/Max/Summe wählen;
  zusätzlich zeigt eine optionale **Kennzahlen-Zeile** bis zu drei der
  übrigen Kennzahlen kleiner darunter an. Nicht sinnvolle Kombinationen
  (z. B. Summe bei einer nicht-summierbaren Entität, oder eine bereits als
  Hauptwert gewählte Kennzahl) sind ausgegraut. Die Sparkline ist standardmäßig aktiv und
  zeigt die im Zeitarchiv gespeicherten Rohpunkte der letzten 24 Stunden;
  alternativ lässt sie sich auf einen Punkt je 5, 15 oder 30 Minuten oder je
  Stunde verdichten. Entität, Anzeige der letzten Aktualisierung,
  Nachkommastellen und Titel sind direkt in der Kachel bearbeitbar. Das
  Zeitraum-Etikett (z. B. „Monat" unter dem Hauptwert) lässt sich separat
  ein-/ausblenden — unabhängig von der Anzeige der letzten Aktualisierung,
  beide lassen sich gleichzeitig zeigen. Ist der
  letzte Wert zu alt, hebt sich der Kartenrahmen gelb bzw. rot hervor.
  Ab wann, stellst du je Kachel unter **Als veraltet markieren** ein:
  **Standard** (gelb nach 15 Minuten, rot nach 1 Stunde), **Täglich**
  (26 bzw. 48 Stunden, für Tageswerte), **Selten** (3 bzw. 7 Tage, für
  Zähler, die nur bei Aktivität melden) oder **Aus**. Alle Einstellungen einer Werte-Kachel liegen in einem eigenen,
  größeren Einstellungs-Popup (⋮), da hier deutlich mehr Optionen als bei
  Chart-/Tabellen-Kacheln zusammenkommen. Bei einem Schalter entfallen dort die
  Nachkommastellen, weil er „An“/„Aus“ oder eine Dauer zeigt.
- **Kachel hinzufügen:** die "+"-Kachel öffnet ein Popup mit Registerkarten
  für Charts, Tabellen, Werte-Kacheln und Sektionen, jeweils mit Suchfeld
  (Sektionen stattdessen mit Namensfeld). Charts und
  Tabellen lassen sich direkt aus der Liste anheften oder über "+ Neuer
  Chart"/"+ Neue Tabelle" neu anlegen (landet nach dem Speichern
  automatisch auf diesem Dashboard); Werte-Kacheln werden über die
  Entitäten-Suche ausgewählt. Ein Chart oder eine Tabelle kann gleichzeitig
  auf mehreren Dashboards angeheftet sein.
- **Kachel anklicken:** Eine Werte-, Chart- oder Tabellen-Kachel öffnet ein
  Popup zum Ansehen, ohne das Dashboard zu verlassen. Ein Klick auf einen Balken,
  eine Linie oder einen Tabellenwert darin öffnet die Entität im passenden
  Zeitraum (siehe [Zeitraum und Vergleich](#zeitraum-und-vergleich) und
  [Tabellen](#tabellen)). Der Knopf **‹** im Kopf führt zurück zum Chart bzw. zur
  Tabelle.
- In der geöffneten Ansicht eines gespeicherten Charts oder einer Tabelle
  zeigt **Verwendet in**, auf welchen Dashboards der Eintrag liegt. Ein
  Dashboard ist direkt verlinkt; bei mehreren öffnet der Zähler eine kompakte
  Liste mit Links. Die Zuordnung wird weiterhin im jeweiligen Dashboard
  geändert.
- Chart-Kacheln ab Größe 2×2 (im Präzisen Modus ab 3×3) können über das
  Kachelmenü (⋮) eine Legende einblenden ("Legende anzeigen") — Aussehen
  und Inhalt entsprechen dabei exakt der Legende des zugrundeliegenden
  Charts, inklusive dessen "Werte anzeigen"- und Nachkommastellen-
  Einstellung; ein Klick auf die Legende blendet die jeweilige Reihe
  ein/aus, ohne zum Chart zu navigieren, ein Doppelklick zeigt nur diese
  Reihe (siehe [Kennzahlen und Legende](#kennzahlen-und-legende)).
- **Präziser Modus** (Dashboard-Editor): verdoppelt das Kachelraster von 3
  auf 6 Spalten bei halber Zeilenhöhe — bestehende Kacheln behalten dabei
  ihre optische Größe, weil ihre Größenangabe automatisch mitverdoppelt
  wird. **Lücken auffüllen** lässt spätere, kleinere Kacheln freie Lücken
  im Raster füllen statt strikt der Anheft-Reihenfolge zu folgen. Beide
  Schalter sind unabhängig voneinander kombinierbar.
- **Zeitraum-Navigation** (Dashboard-Editor, Standard aus): blendet rechts in
  der Titelzeile eine Stichtag-Leiste ein (‹ Datum ›, Kalender, Schrittweite
  Tag/Woche/Monat/Jahr, "Heute"). Das ganze Dashboard springt damit auf einen
  anderen Tag: Jede Kachel zeigt die Periode ihres Zeitraums, die diesen Tag
  enthält — die Monatskachel den ganzen Monat, die Jahreskachel das Jahr,
  rollierende Fenster ("letzte 24 Std.") enden am Ende des Tages, Werte-Kacheln
  zeigen den Stand am Ende des Zeitraums. Charts mit festem Zeitraum bleiben
  unverändert. Im Rückblick pausiert die automatische Aktualisierung. Der Tag
  steht in der Adresse (`?date=JJJJ-MM-TT`) und wird nicht gespeichert.
  Auf schmalen Displays bleibt die Darstellung auch im Präzisen Modus bewusst
  einspaltig, damit Kacheln lesbar und bedienbar bleiben.
- **Verknüpfte Dashboards** (Dashboard-Editor): zeigt neben dem Titel Links zu
  bis zu sechs anderen Dashboards, auch zum Energie- und Wetterdashboard.
  Auswahl und Reihenfolge legst du im Editor fest. Der gewählte Tag wandert
  mit, sofern das Ziel eine Zeitraum-Navigation hat. Am Ziel steht zuerst
  "‹ Name" und führt eine Stufe zurück. Kommst du vom Energiedashboard, zählt
  der letzte Tag des dort gezeigten Zeitraums. Eine ausgeschaltete Seite wird
  ausgeblendet, ein gelöschtes Dashboard verschwindet aus den Links.
- **Dashboard fixieren** (Editor, Schalter "Fixiert"): sperrt Umsortieren,
  Größenändern und Entfernen von Kacheln auf der Ansicht selbst — schützt
  vor versehentlichem Verschieben auf einem z. B. dauerhaft angezeigten
  Wandtablet. Umbenennen und Löschen des Dashboards bleiben im Editor
  weiterhin möglich; nur die Kachel-Ansicht selbst ist gesperrt.
- **Dashboard löschen** entfernt nur die Kachel-Anordnung dieses
  Dashboards — die zugrunde liegenden Charts/Tabellen bleiben erhalten und
  lassen sich über "+ Kachel hinzufügen" anderswo neu anheften.
- Die Ein-/Ausblend-Animation der Kachel-Charts (kurzes Auf- statt
  Sofort-Erscheinen) gilt zentral für alle Kacheln auf allen Dashboards und
  lässt sich unter **Einstellungen → Darstellung** abschalten.

## Energiedashboard

Eigenständige Ansicht (kein Eintrag im normalen Dashboard-System), die den
Energiefluss eines Haushalts als Sankey-Diagramm zeigt: von Netzbezug und
Erzeugern über einen zentralen Knoten zu Verbrauchern, Speichern und
Einspeisung. Sie wird über eine feste Kachel oben auf der
Dashboard-Übersicht ein- und ausgeschaltet und ist danach auch im Menü
**Dashboards** erreichbar.

### Einrichtung

Beim ersten Aktivieren (und später jederzeit über den Stift neben dem Titel,
**„Rollen bearbeiten"**) zeigt die Rollenzuordnung jede mögliche Rolle als
eigene Kachel: Netzbezug, Einspeisung, beliebig viele Erzeuger, beliebig
viele Speicher, beliebig viele Verbraucher, Kosten, PV-Ertragsprognose und
CO₂. Ein Klick auf eine Kachel öffnet ein Popup mit den zugehörigen Feldern;
bei Erzeuger/Speicher/Verbraucher legt die **„+"**-Kachel eine neue Zeile an,
der Ziehgriff (⠿) sortiert bestehende Zeilen um. Eingaben in einem Popup
gelten erst nach Klick auf **„Übernehmen"** — ein versehentlich geöffnetes
Popup lässt sich also gefahrlos wieder schließen, ohne etwas zu verändern.
Endgültig gespeichert wird die gesamte Zuordnung erst mit **„Speichern"** am
Seitenende.

**„Aus Home Assistant übernehmen“** zeigt zuerst, was aus den Rollen des
Energie-Dashboards von Home Assistant ins Formular käme: je Vorschlag
**bisher → neu** mit Häkchen, gruppiert nach Netz, Erzeuger, Speicher und
Verbraucher. Vorab angehakt sind nur eindeutige neue Einträge; das Ersetzen
eines bereits gewählten Zählers, weitere Zähler zu einem belegten Netzfeld und
unsichere Vorschläge muss man selbst anhaken. Nennt Home Assistant mehrere
Zähler für Netzbezug oder Einspeisung, lassen sie sich zusammen übernehmen. Übernommene Einträge sind an den Kacheln markiert und lassen sich
mit **„Rückgängig“** zurücknehmen, gespeichert wird auch hier erst mit
**„Speichern“**.

Der Bereich **„Allgemein"** legt zusätzlich den Namen des zentralen Knotens
fest (Standard „Haus"), die Schwelle für die Auffälligkeiten-Markierung
(siehe [unten](#status-datenqualität-und-auffälligkeiten)) sowie **„Sichtbare
Kacheln"** — welche der optionalen Karten (Autarkie & Speicher,
Verbraucheranteile, Versorgungsanteile, Kostenanalyse, CO₂-Bilanz,
Tageslastprofil, Bilanz & Datenqualität) überhaupt angezeigt werden. Der
Energiefluss selbst lässt sich nicht abschalten.

### Benötigte und sinnvolle Entitäten

Die Rollenzuordnung wählt ausschließlich aus bereits archivierten Entitäten
aus — für das Energiedashboard muss also vorher nichts zusätzlich
eingerichtet werden, was nicht ohnehin schon in Zeitarchiv ankommt.

| Rolle | Pflicht? | Erwarteter Wert |
| --- | --- | --- |
| Netzbezug (ein oder mehrere Zähler) | **ja** | Zählerstand Strombezug aus dem Netz (kWh, aufsteigend) |
| Einspeisung (ein oder mehrere Zähler) | nein | Zählerstand Netzeinspeisung (kWh, aufsteigend) |
| Erzeuger (beliebig viele) | nein | je ein Ertragszähler (kWh, aufsteigend) mit eigenem Namen — z. B. Dachanlage und Balkonkraftwerk getrennt geführt |
| Speicher: Laden / Entladen (beliebig viele Speicher) | nein | je zwei Zählerstände (kWh, aufsteigend) — Werte über mehrere Speicher hinweg werden addiert |
| Speicher: Ladezustand (SOC) | nein | Momentanwert in Prozent, kein Zähler — bei mehreren Speichern kapazitätsgewichtet gemittelt |
| Speicher: Kapazität | nein | Gesamtkapazität in kWh (Entität oder fester Wert; Wh-Entitäten werden automatisch umgerechnet) — nur nötig, damit der Ladezustand zusätzlich in kWh angezeigt und bei mehreren Speichern richtig gewichtet wird |
| Verbraucher (beliebig viele) | nein | je ein Verbrauchszähler (kWh, aufsteigend) mit eigenem Namen und optional einer frei benannten Gruppe — alles nicht einzeln zugeordnete bleibt automatisch als „Grundlast“ sichtbar |
| Strompreis (Bezug/Einspeisung) | nein | Währung/kWh-Entität (Währung siehe Einstellungen → Darstellung); ohne passende Entität ersatzweise ein fester Betrag in der Untereinheit (Cent, Pence, Rappen) |
| Grundpreis | nein | Betrag pro Monat in der Währung (Entität oder fester Betrag); wird tageweise auf den Zeitraum umgerechnet und getrennt vom Arbeitspreis ausgewiesen |
| CO₂-Intensität | nein | g/kWh-Entität; ohne passende Entität ersatzweise ein fester Wert |
| PV-Ertragsprognose | nein | kWh für „Rest heute“ und „morgen“, z. B. aus einer Forecast.Solar-Integration |

Einzig Netzbezug ist Pflicht — alle anderen Rollen schalten lediglich
zusätzliche Kacheln, Ringe oder Badges frei; ohne Speicher-Rolle bleiben
z. B. einfach die Speicher-Kacheln und der Wirkungsgrad-Ring ausgeblendet.
Die Auswahlfelder zeigen dabei von vornherein nur Entitäten mit passender
Einheit bzw. Zähler-Typ für die jeweilige Rolle.

**Mehrere Zähler für Netzbezug oder Einspeisung.** Hat der Anschluss getrennte
Zählwerke für Hoch- und Niedertarif oder einen zweiten Zähler, kommen sie im
Popup der Kachel über **„Zähler hinzufügen“** dazu. Alle Ansichten rechnen dann
mit der Summe; im Energiefluss bleibt es ein Knoten.

- Nur Zähler wählen, die **nebeneinander** messen. Ein Gesamtzähler enthält
  seine Tarifzähler schon, beides zusammen würde doppelt gezählt.
- Es gilt ein gemeinsamer Strompreis. Bei Hoch- und Niedertarif eignet sich eine
  Preis-Entität, die mit dem Tarif wechselt: Die Kosten werden Stunde für Stunde
  gerechnet.
- Wie viel auf jeden Zähler entfällt, zeigt ein Klick auf die Kachel oder den
  Knoten im Energiefluss.

**Nach einem Zählertausch.** Liefert der neue Zähler seine Werte unter einer
neuen Entität, bleiben die früheren Jahre so erhalten:

1. Den neuen Zähler im Popup der Kachel über **„Zähler hinzufügen“** ergänzen.
   Den alten nicht ersetzen oder entfernen, sonst fehlen seine Werte in allen
   früheren Zeiträumen.
2. Kommen vom alten Zähler keine Werte mehr, ihn auf seiner Entitätsseite im
   Reiter „Konfiguration“ **als historisch markieren** (siehe
   [Historisch](#historisch)).

Ohne die Markierung wartet die Ansicht „Langzeit“ weiter auf Werte des alten
Zählers und lässt die Tage nach dem Tausch aus. Bei Erzeugern und Speichern
gilt dasselbe: den neuen als weiteren Eintrag anlegen, den alten markieren.

Für Netzbezug, Einspeisung, Erzeuger, Speicher (Laden/Entladen) und
Verbraucher wird ein **kWh-Gesamtzähler** erwartet (Home-Assistant-Gerätetyp
`total_increasing`), keine Momentanleistung in Watt — viele Geräte-
Integrationen bieten beides parallel an, hier zählt jeweils die
kWh-Zähler-Entität, nicht die Watt-Entität. Speicher-SOC, Speicher-Kapazität,
Strompreis, CO₂-Intensität und PV-Prognose sind dagegen bewusst
Momentan-/Messwerte (`measurement`), keine Zähler.

### Kosten, Grundpreis und fehlende Preise

Die Kosten setzen sich aus bis zu vier Teilen zusammen, die in der
Kostenanalyse (💰) getrennt stehen: **Netzbezug** (Arbeitspreis × bezogene
kWh), **Grundpreis**, **Einspeisung Erlös** und, falls aktiviert,
**Eigenverbrauchsvergütung**. Der **Saldo** ist Netzbezug plus Grundpreis
minus Erlöse.

**Arbeitspreis und Grundpreis eingeben.** Beide gibt es als *Entität* oder als
*fester Wert*; ist eine Entität gewählt, hat sie Vorrang. Am besten ist eine
**Entität oder ein Helfer** (z. B. ein Helfer vom Typ „Zahl“): Jeder Wert gilt
ab seinem Zeitpunkt, und nach einem Tarifwechsel bleiben frühere Monate
richtig. Ein **fester Wert gilt rückwirkend für alle Zeiträume** — ändert sich
der Tarif, rechnet das Dashboard auch die Vergangenheit mit dem neuen Wert.
Der Arbeitspreis wird in Cent (bzw. Pence, Rappen) je kWh eingegeben, der
Grundpreis in der Währung selbst **pro Monat**. Das gilt für alle festen Preise
(Netzbezug, Einspeisung, Eigenverbrauch). Steht dort ein Wert unter 1, ist meist
der Betrag in der Währung gemeint (0,0764 statt 7,64) und die Kosten fielen um den
Faktor 100 zu klein aus: Ein Hinweis nennt den vermuteten Wert und korrigiert ihn
per Klick auf „übernehmen“. Gespeichert wird auch ohne Korrektur.

**Dynamischer Tarif und Ø-Preis.** Ist der Arbeitspreis eine Entität, zeigt die
Kostenanalyse zusätzlich den **durchschnittlichen Strompreis** je kWh (Kosten ÷
Netzbezug, Energie ohne Preis zählt nicht mit). Bei Woche, Monat und Jahr
rechnet das Dashboard die Kosten **stundengenau** (Netzbezug, Einspeisung,
Eigenverbrauch, Kosten je Verbraucher, CO₂), sobald die Stundenwerte der
beteiligten Zähler vorliegen. Direkt nach dem Einrichten wird das
nachgetragen; bis dahin gilt ein Preis je Tag bzw. Monat, und die Kachel sagt
das dazu. Bei rollierenden Fenstern und im Vergleich zum Vorzeitraum gilt weiter
der Preis je Zeitraumabschnitt.

**Grundpreis.** Das Dashboard rechnet den Monatsbetrag tageweise auf den
gewählten Zeitraum um (Monatswert × 12 ÷ 365 je Tag; ein laufender Zeitraum
zählt nur die bisher vergangene Zeit). Bei einem Helfer gilt sein letzter Wert
bis zur nächsten Änderung, auch wenn er sich lange nicht gemeldet hat.

**Helfer, die sich nur selten ändern.** Meldet eine Preis-Entität sich nur bei
Änderungen (typisch bei einem Helfer mit dem Tarif), in den Einstellungen der
Entität die **Lückenerkennung auf „Aus“** stellen. Sonst gilt der letzte
Arbeitspreis nur kurz nach seiner Meldung, danach fehlt der Preis, und die
Entität erscheint im Status als veraltet.

**Wenn ein Preis fehlt.** Gibt es für einen Teil der Energie (beim Grundpreis:
der Tage) keinen gültigen Preis, rechnet das Dashboard diesen Teil nicht mit —
der Betrag ist dann zu niedrig. Das steht nicht still im Status, sondern
direkt bei den Kosten:

- hinter dem Kosten-Betrag im Kopfbereich und in der Kennzahlen-Leiste
  erscheint ein **Warndreieck** (der Hinweistext steht im Tooltip),
- die Kostenanalyse umrandet die betroffenen Kacheln gelb, nennt den Anteil
  (z. B. „Preis fehlt für 4 % der Energie“) und erklärt darunter die Ursache,
- der Energiebericht führt dieselbe Zeile unter den Kosten.

Eine Lücke wird erst ab einem Prozent der Energie gemeldet, damit ein einzelner
Zeitabschnitt am Periodenanfang, vor dem ersten bekannten Preis, nicht warnt.

### Aufbewahrung richtig einstellen

Die je Entität eingestellte [Aufbewahrungsfrist](#aufbewahrung-retention)
wirkt sich unterschiedlich stark auf das Energiedashboard aus — nicht jede
Rolle braucht dieselbe Frist:

- **Netzbezug, Einspeisung, Erzeuger, Speicher (Laden/Entladen/SOC) und
  Verbraucher** sollten großzügig aufbewahrt werden — mindestens
  **2 Jahre**, im Zweifel **Unbegrenzt**. Die Autarkie-, Eigenverbrauchs-,
  SOC- und Wirkungsgrad-Trends im Ring-Popup werten jeweils die letzten drei
  Kalenderjahre aus (ebenso der Monatsverlauf im Energiebericht); eine
  kürzere Frist lässt diese Trends mit der Zeit lückenhaft werden.
- **Strompreis- und CO₂-Entitäten** (falls über eine Entität statt eines
  festen Werts eingebunden) werden je angezeigtem Zeitraum-Bucket
  eingerechnet. Fehlen dafür Werte, weil die Aufbewahrungsfrist sie
  inzwischen entfernt hat, fällt die Kosten-/CO₂-Bilanz für diesen
  vergangenen Zeitraum kleiner aus — die Kosten zeigen das dann mit einem
  Warnsymbol an (siehe [Kosten, Grundpreis und fehlende
  Preise](#kosten-grundpreis-und-fehlende-preise)). Wer hauptsächlich aktuelle bis wenige Monate
  alte Auswertungen braucht, kommt hier mit **90 Tage** oder **365 Tage**
  aus und spart Speicherplatz: dynamische Tarife und CO₂-Signale
  aktualisieren sich oft im Minutentakt und wachsen entsprechend schnell.
- **Speicher-Kapazitäts- und PV-Ertragsprognose-Entitäten** werden
  ausschließlich als aktueller Wert gelesen — unabhängig vom gerade
  angezeigten Zeitraum wird nie ein archivierter, alter Wert benötigt. Hier
  genügt die kürzeste verfügbare Frist (**30 Tage**); mehr Aufbewahrung
  bringt für diese Rollen keinen Vorteil, kostet bei häufig aktualisierenden
  Quellen aber unnötig Speicherplatz.

### Energiefluss und Verbraucher-Gruppen

Der Sankey zeigt Quellen (Netzbezug, Erzeuger, Speicherentladung) links,
Senken (Verbraucher, Speicherladung, Einspeisung) rechts, dazwischen den
zentralen Knoten. Der Rest — Netzbezug plus Erzeugung minus Verbraucher
minus Einspeisung minus Speicherladung — erscheint automatisch als
**„Grundlast“**, ohne eigenen Sensor. Navigation läuft wie bei Charts über
Stunde/Tag/Monat/Jahr mit Vor-/Zurück.

Ein Verbraucher mit zugewiesener Gruppe hängt im Sankey zweistufig am
zentralen Knoten (Knoten → Gruppe → Gerät), ein ungruppierter direkt daran
wie ein Erzeuger — hält den Fluss bei vielen einzelnen Verbrauchern
übersichtlich. Gruppen entstehen direkt beim Zuordnen eines Verbrauchers
(bestehende auswählen oder per Freitext eine neue anlegen) oder lassen sich
über den eigenen **„Gruppen"**-Button neben der Verbraucher-Überschrift
zentral verwalten (umbenennen, löschen — betroffene Verbraucher werden dabei
nur wieder gruppenlos, ihre Werte bleiben unverändert).

Die Verbraucheranteile-Tabelle (siehe unten) zeigt höchstens die acht
größten Einträge; bei mehr Verbrauchern blendet **„weitere anzeigen"** den
Rest ein — der Donut daneben zeigt unabhängig davon immer alle. Wer Gruppen
angelegt hat, kann zusätzlich in der Rollenzuordnung unter
**„Verbraucheranteile" → „Nach Gruppe anzeigen"** umschalten, ob die Tabelle
jeden Verbraucher einzeln oder gruppiert zeigt. Gruppiert steht je Gruppe eine
Summenzeile (mit Pfeil zum Zuklappen), darunter eingerückt ihre Geräte;
ungruppierte Geräte bleiben einzeln. Hängt ein Zwischenzähler in einer Gruppe,
gehören auch seine Geräte dazu und stehen eine Ebene tiefer. Der Donut zeigt
unabhängig davon immer nur die einzelnen Geräte.

### Geräte hinter einem Zwischenzähler

Hängen mehrere Geräte hinter einem **Zwischenzähler** (z. B. einer Unterverteilung
für die Werkstatt), legst du den Zwischenzähler wie jeden anderen Verbraucher an
und ordnest die Geräte ihm im jeweiligen Verbraucher unter **„Hängt hinter
Zwischenzähler“** zu. Der Zwischenzähler zählt seine Geräte schon mit — deshalb
zählt in der Bilanz (Grundlast, Verbrauch, Autarkie, Tageslastprofil) nur er
selbst, nie zusätzlich seine Geräte.

- **Energiefluss:** Zentraler Knoten → Zwischenzähler → seine Geräte und der
  **Rest** („Werkstatt, übrige Verbraucher“ = Zähler minus Geräte, nie negativ).
- **Verbraucheranteile:** Der Zwischenzähler steht als Zeile mit seinen Geräten
  und dem Rest eingerückt darunter; Anteile beziehen sich auf den gesamten
  Verbrauch, Summe und Kosten zählen nur die oberste Ebene. Der Donut zeigt die
  einzelnen Geräte, nicht den Zwischenzähler zusätzlich.
- **Nur eine Ebene:** Ein Verbraucher, der selbst Geräte hat, kann nirgends
  dahinterhängen. Ein Gerät hat entweder eine Gruppe oder einen Zwischenzähler;
  der Zwischenzähler selbst darf in einer Gruppe sein.
- **Entfernen:** Entfernst du einen Zwischenzähler, bleiben seine Geräte als
  eigene Verbraucher erhalten.
- **Prüfung:** Zählen die Geräte zusammen mehr als der Zwischenzähler
  (Messfehler oder falsche Zuordnung), meldet der Status **„Zwischenzähler
  plausibel“** mit den Werten; der Knoten zeigt dann die Summe der Geräte.

### Kennzahlen, Ringe und Badges

Direkt unter dem Sankey stehen fünf KPI-Kacheln (Erzeugung, Verbrauch,
Netzbezug, Speicher, Einspeisung) für den gewählten Zeitraum; bei mehreren
Speichern oder Erzeugern zeigt ihr Tooltip zusätzlich die Aufschlüsselung je
Gerät. Ein Klick auf eine Kachel öffnet ein Diagramm-Popup für den gerade
eingestellten Zeitraum: bei Erzeugung und Verbrauch gestapelte Balken je Quelle
(beim Verbrauch samt Grundlast; umschaltbar auf Linie und Anteile in Prozent),
beim Speicher Ladung und Entladung nebeneinander, bei Stunde und Tag mit
SOC-Sensor zusätzlich der Ladestand als Linie, bei Netzbezug und Einspeisung
Balken (umschaltbar auf Linie) mit dem Vorzeitraum (Vortag, Vormonat …) als
gestrichelte Linie (mit mehreren Zählern gestapelt je Zähler, der Vorzeitraum
ist dann ihre Summe und steht nur bei den Balken); der Vorzeitraum ist dabei der Kalenderzeitraum, die
Prozentzahl in der Kachel vergleicht dagegen rollierend, beide können sich
bei laufendem Zeitraum leicht unterscheiden. Die Zeilen darunter, bei
Netzbezug und Einspeisung mit einem Zähler „Entität öffnen“, führen zur Entität mit demselben
Zeitraum; das Popup lädt beim Öffnen und aktualisiert sich nicht von selbst.
Erzeugung, Netzbezug und Einspeisung ohne konfigurierte Quelle sind
deaktiviert, der Speicher erscheint nur, wenn einer konfiguriert ist.
Der Link „← zurück zum
Energiedashboard“ auf der Entitätsseite (ebenso der aus dem Energiebericht,
siehe unten) führt wieder genau zu diesem Zeitraum zurück, nicht zur
Standardansicht.

Darunter stehen nebeneinander zwei Donut-plus-Tabelle-Karten:
**„Versorgungsanteile"** (Erzeuger, Netzbezug und Speicher — die
Angebotsseite) links und **„Verbraucheranteile"** (die einzelnen
Verbraucher plus Grundlast — die Verbrauchsseite, siehe
[Energiefluss und Verbraucher-Gruppen](#energiefluss-und-verbraucher-gruppen)
oben) rechts. Eine Tabellenzeile mit der Maus zu berühren hebt das
zugehörige Donut-Segment hervor, Entitäten mit eigener Zuordnung sind
zusätzlich verlinkt.

Ein Speicher zählt in „Versorgungsanteile" mit seiner **Netto-Nutzung**
(Entladen minus Geladen) statt der reinen Entladeleistung — sonst würde ein
Erzeuger mit eigenem Speicher (z. B. eine Solarbank) teilweise doppelt
gezählt: einmal mit seinem vollen Ertrag, einmal über den Speicher, obwohl
ein Teil davon noch gar nicht beim Verbrauch angekommen ist. Die
Netto-Nutzung kann negativ sein (Periode überwiegend geladen); der Donut
zeigt dann nur die positiven Anteile, die Tabelle die Zeile trotzdem
inklusive Minuszeichen.

Die Karte **„Autarkie & Speicher"** darunter zeigt vier
Ringe — Autarkie, Eigenverbrauch, Speicher-Ladezustand und
Speicher-Wirkungsgrad (bei mehreren Speichern jeweils kapazitätsgewichtet
zusammengefasst, damit ein leerer und ein voller Speicher nicht fälschlich
als „50 %“ erscheinen). Ein Klick auf einen Ring öffnet dessen Monatstrend
der letzten drei Kalenderjahre.

Optionale Badges im Kopfbereich fassen die CO₂-Bilanz (🌱) und den
Kosten-Saldo (💰) zusammen — je ein Klick öffnet die Details, darin jeweils
zusätzlich eine dritte Kachel „Bilanz“ (CO₂-Ausstoß minus vermieden) bzw.
der bereits bekannte Saldo, beide farblich hervorgehoben: steht die Bilanz
im Plus (mehr vermieden bzw. erlöst als verursacht bzw. bezahlt), wird das
eigens mit Stern und kurzem Hinweistext gefeiert statt nur als Zahl gezeigt.
Eine Kennzahlen-Leiste über dem Sankey bündelt zusätzlich Autarkie,
vermiedenes CO₂, Kosten-Saldo und die PV-Ertragsprognose für „heute“ und
„morgen“ auf einen Blick.

### Status, Datenqualität und Auffälligkeiten

Der **„Status"**-Chip (✓ bzw. ! bei Problemen) öffnet ein Popup mit der
Bilanzprüfung sowie den übrigen Datenqualitäts-Checks: veraltete
Sensorwerte, Zählerrücksetzungen, falsche Einheit, falscher Zähler-Typ und
doppelt zugeordnete Entitäten. Dasselbe Popup listet Auffälligkeiten —
Verbraucher oder Gruppen, die deutlich über ihrem Schnitt der letzten
Perioden liegen. Die Schwelle dafür (Standard +50 %) lässt sich in der
Rollenzuordnung unter **„Allgemein"** anpassen oder ganz abschalten.

**„Bilanz unsicher“** erscheint, wenn Verbraucher, Einspeisung und
Speicherladung zusammen mehr ergeben, als Erzeugung, Netzbezug und
Speicherentladung geliefert haben. Kleine Abweichungen durch Rundung oder
versetzt meldende Zähler zählen nicht: Gewarnt wird erst über 0,05 kWh bzw.
0,5 % der gelieferten Energie, je nachdem, was größer ist.

### Tageslastprofil

Zeigt bei Tag/Stunde den stündlichen Verbrauch der letzten 7 Kalendertage;
bei Monat/Jahr stattdessen den nach Wochentag gemittelten Verbrauch (Mo–So)
über den gewählten Zeitraum, sodass erkennbar wird, an welchen Wochentagen
typischerweise mehr verbraucht wird.

### Reiter „Langzeit“

Unter Titel und Untertitel stehen zwei Reiter: **Übersicht** (der Energiefluss
mit allen Karten, unverändert) und **Langzeit**. Der Reiter Langzeit
vergleicht Zeiträume mit dem Vorjahr, im Aufbau wie die Vergleichstabelle des
Wetterdashboards: Spaltengruppen **Letzter Monat**, **Dieser Monat** und
**Dieses Jahr**, daneben jeweils das Vorjahr, darunter die Differenz zum Wert
des Vorjahres. Die Zeilen sind Erzeugung, Einspeisung, Netzbezug und Verbrauch.
Grün heißt günstig (mehr Erzeugung und Einspeisung, weniger Netzbezug und
Verbrauch), rot ungünstig.

- **Stichtag:** die Leiste „‹ Datum ›“ mit Kalender und „Heute“ oben in der
  Karte zeigt die Zeiträume zu einem früheren Tag. Der Stichtag steht in der
  Adresse (`?date=`) und gilt nur für diesen Reiter; die Übersicht hat ihre
  eigene Zeitraum-Auswahl.
- **Vorjahr:** „Bis jetzt“ vergleicht einen laufenden Zeitraum mit demselben
  Stück des Vorjahres, „Komplett“ mit dem ganzen Vorjahreszeitraum; der letzte
  Monat ist in beiden Fällen gleich. „Differenz anzeigen“ blendet die
  Differenzzeile ein oder aus. Die Auswahl (Spalten, Vorjahr, Differenz) merkt
  sich der Browser.
- **Spaltenhervorhebung:** Die Einstellung steht im Setup unter „Vergleich und
  Langzeit“ und hebt Spalten der Tabelle „Zeiträume im Vergleich“ farblich ab:
  **Aus**, **Paare abwechselnd** (Vorgabe), **Hauptspalten** (nur die Zeiträume,
  nicht das Vorjahr; wirkt nur mit Vorjahr-Spalten) oder **Eigene Auswahl**. Bei der eigenen Auswahl markiert ein
  Stern im Menü „Spalten“ die Zeiträume (mit ihrem Vorjahr); sie gilt je Browser.
- **Quoten und Speicher:** Unter dem Verbrauch stehen Eigenverbrauch und Autarkie
  (wie in der Übersicht gerechnet); ihre Differenz zum Vorjahr steht in
  Prozentpunkten (PP). Mit zugeordneten Speichern kommen die Zeilen Ladung und
  Entladung dazu, ohne Wertung in Grün oder Rot.
- **PV-Anlage, wetterbereinigt:** Trägt ein Erzeuger in der Einrichtung eine
  **Anlagenleistung** (kWp), erscheint der **spezifische Ertrag** (kWh je kWp).
  Ist im Wetterdashboard zusätzlich die **Strahlung** (W/m²) zugeordnet, zeigt
  **Ertrag je Einstrahlung**, wie viel der eingestrahlten Energie die Anlage
  erzeugt hat; damit lässt sich ein schwächeres Jahr von einem schlechteren
  Sommer unterscheiden. Es zählen nur Erzeuger mit Leistung. Hat der Sensor in
  einem Zeitraum weniger als 80 % der Stundenwerte, steht dort „–“. Der Sensor
  misst waagerecht, die Dachflächen sind unterschiedlich geneigt; der Wert ist
  deshalb ein Vergleichswert über die Jahre, kein Wirkungsgrad.
- **Verbrauch** ist hier die Bilanz Erzeugung + Netzbezug + Speicherentladung −
  Einspeisung − Speicherladung, dieselbe Rechnung wie in den Trends und im
  Monatsverlauf des Berichts. „Dieses Jahr“ vergleicht kalendarisch (1.1. bis
  zum Stichtag); die Kacheln der Übersicht vergleichen dagegen rollierend über
  365 Tage, ihre Prozentwerte weichen deshalb ab.
- **Fehlende Daten** sind kein 0: Liegt in einem Zeitraum kein Wert, steht dort
  „–“, mit dem Beginn des Archivs als Hinweis, wenn er im Zeitraum liegt.
- **Was hat sich verändert?** Eine Karte mit den Verbrauchern, die sich gegenüber
  dem Vorjahr am stärksten geändert haben (Zeitraum Dieses Jahr, Stichtag und
  Vorjahr-Modus wie die Tabelle). Balken nach rechts (rot) heißen mehr Verbrauch,
  nach links (grün) weniger. Geräte hinter einem Zwischenzähler stehen im
  Zwischenzähler; „Übrige (Grundlast)“ ist der Rest bis zum Verbrauch laut
  Bilanz. Ein Verbraucher, der nur in einem der beiden Zeiträume Werte hat, steht
  nicht in der Liste.
- **Rekorde:** Stärkster Erzeugungstag, höchste Einspeisung, höchster Verbrauch und
  höchster Netzbezug als Tageswerte seit Beginn des Archivs, mit Datum und einem
  Link auf den Tag (bei Rollen mit genau einer Entität). Rekorde erscheinen erst
  ab einem Jahr Archiv. Tage direkt nach einem fehlenden Tag zählen nicht mit,
  weil der nächste Messwert dort die Differenz mehrerer Tage trägt und einen
  Schein-Rekord ergäbe; bei Gleichstand gilt der frühere Tag.
- **Jahre:** Über dem Monatsvergleich stellt „Letzte 5“, „Letzte 10“ oder „Alle“
  ein, wie viele Jahre Monatsvergleich, „Jahre × Monate“ und Kenntage zeigen.
  Ø und Spanne bilden sich nur aus diesen Jahren. Die Rekorde zählen immer seit
  Archivbeginn. Die Auswahl merkt sich der Browser.
- **Kenntage je Jahr:** Sechs Kenntage in drei Paaren, je Jahr ein Balken mit
  der Zahl der Tage und ihrem Anteil an den ausgewerteten Tagen: **Fast autark**
  (Autarkie ab 90 %, also Netzbezug höchstens 10 % des Verbrauchs bei mindestens
  0,5 kWh Verbrauch) und **Überschusstage** (mehr Einspeisung als Verbrauch),
  **Sonnentage** (ab 4 kWh je kWp, braucht bei jedem Erzeuger die Anlagenleistung)
  und **Trübe Tage** (unter 10 % des Tagesmittels des Jahres), **Speicher stark
  genutzt** (ab 80 % der Speicherkapazität als Entladung) und **Speicher kaum
  genutzt** (unter 10 %). Ein Feld erscheint nur, wenn die Rollen dafür
  eingerichtet sind; das Speicherpaar braucht außerdem die Kapazität des
  Speichers (bei mehreren Speichern die Summe).
  „Ganzes Jahr“ zählt die Kalenderjahre, „Bis heute“ in jedem Jahr nur bis zum
  heutigen Kalendertag, damit das laufende Jahr vergleichbar ist. Ein Klick auf
  eine Zeile öffnet den Jahreskalender: 12 Monate mit 31 Tagen, die Kenntage sind
  gefüllt, ein Klick auf einen Tag öffnet ihn im Energiedashboard. Es zählen nur
  Tage mit allen Werten, ohne den Tag nach einem fehlenden Tag. Die Schwellen
  stellt ihr im Setup unter „Kenntage“ ein, ein leeres Feld nimmt die Vorgabe.
- **Bereiche ausblenden:** Im Setup unter „Langzeit“ lässt sich jeder Block der
  Tabelle „Zeiträume im Vergleich“ (Quoten, Speicher, PV-Anlage wetterbereinigt)
  und jede Karte des Reiters (Monatsvergleich, Jahre × Monate, Was hat sich
  verändert?, Rekorde, Kenntage je Jahr) ein- und ausschalten. Der Block Energie
  bleibt immer sichtbar. Abgewählte Karten laden ihre Daten gar nicht erst.
- Summen ab 10.000 kWh erscheinen in MWh. Die Zähler müssen in kWh liefern,
  wie in der Übersicht.
- **Monatsvergleich:** Darunter zeigt ein Liniendiagramm die Monatswerte je Jahr
  (Erzeugung, Einspeisung, Netzbezug oder Verbrauch in kWh), eine Linie je Jahr.
  Die gestrichelte Linie ist das Mittel der abgeschlossenen Jahre, die Fläche
  ihre Spanne („Spanne der Vorjahre“ schaltet sie ab). Der laufende Monat ist
  noch nicht abgeschlossen und steht nur im Tooltip.
- **Jahre × Monate:** Die Tabelle legt alle Jahre des Archivs untereinander
  (neuestes oben), ein Feld je Monat: oben der Monatswert, darunter die
  Abweichung vom Mittel dieses Monats über die abgeschlossenen Jahre, farbig
  nach Günstigkeit. Rechts steht die Jahressumme, unten das Mittel. Ein Klick auf
  ein Feld öffnet den Monat der Entität (bei Rollen mit genau einer Entität). Ein
  Dreieck oben rechts im Feld markiert Messlücken oder Zählerrückgänge in diesem
  Monat; der Tooltip nennt die Anzahl. Messlücken markieren nur Monate, die
  deutlich über dem Üblichen der Rolle liegen (mindestens 10 und das Dreifache
  des Medians), weil Zähler, die selten melden, in jedem Monat viele Lücken
  haben; Zählerrückgänge markieren immer. Der Monat, in dem das Archiv mitten
  im Monat beginnt, ist nur zum Teil erfasst und geht in kein Mittel ein. Die
  Befunde stammen aus den Tageszählern der Datenqualität; Entitäten, die dort noch nicht gemessen wurden, sind nicht
  geprüft und erscheinen nicht als „ohne Befund“. Monate vor dem Archivbeginn
  stehen als „–“, nie als 0.

### Energiebericht

Ein Symbol neben der Zeitraum-Navigation (nur bei Monat/Jahr aktiv) öffnet
einen druckoptimierten Bericht für den gerade gewählten Zeitraum —
Kennzahlen samt Vorjahres-/Vormonatsvergleich, Kosten- und CO₂-Bilanz (inkl.
CO₂-Vergleich als Autofahrt-Strecke), Verbraucheranteile inklusive
Kosten je Verbraucher, bei Jahresberichten zusätzlich ein Monatsverlauf und
alle Auffälligkeiten des Jahres. Ein Link oben führt jederzeit zurück zur
normalen Ansicht. Die Seite selbst erzeugt
kein neues Dateiformat und keine Bibliothek läuft im Hintergrund — der
Button **„Drucken / Als PDF speichern"** ruft lediglich den Druckdialog des
Browsers auf, dort lässt sich wie gewohnt „Als PDF speichern“ statt eines
echten Druckers wählen. Es gibt keinen automatischen Versand per E-Mail —
der Bericht bleibt, wie alles in Zeitarchiv, ausschließlich lokal.
Eine Übersicht der Monatswerte kann Home Assistant verschicken, siehe
[Monatsbericht per E-Mail](#monatsbericht-per-e-mail).

### Link auf einen Zeitraum

Ein Link in Home Assistant, etwa auf einem Dashboard, kann das Energiedashboard
oder den Energiebericht gleich mit einem bestimmten Zeitraum öffnen. Vorn steht
die Adresse, die Home Assistant beim Öffnen von Zeitarchiv in der Seitenleiste
zeigt, zum Beispiel `/c1c17729_zeitarchiv`:

| Link | öffnet |
|---|---|
| `…_zeitarchiv/energiedashboard` | das Energiedashboard |
| `…_zeitarchiv/energiedashboard/2025` | das Jahr 2025 |
| `…_zeitarchiv/energiedashboard/2025-11` | November 2025 |
| `…_zeitarchiv/energiedashboard/2025-11-03` | den 3. November 2025 |
| `…_zeitarchiv/energiedashboard/report/2025` | den Energiebericht 2025, ebenso mit Monat |

## Zählerstände

**Dashboards → Zählerstände** zeigt die Stände aller ausgewählten Zähler zu
einem Stichtag, zum Beispiel für die Ablesung. Der Menüpunkt erscheint, sobald
mindestens ein Zähler im Archiv ist.

- **Erster Start:** Sind im Energiedashboard Netzzähler zugeordnet, zeigt die
  Seite sie mit ihrem Stand und du übernimmst sie mit einem Klick. **Andere
  Zähler wählen …** öffnet die Auswahl nach Gruppen (Netz, Erzeuger, Speicher,
  Verbraucher); weitere Zähler wie Wasser oder Gas fügst du dort einzeln hinzu.
- **Zähler und Stichtage:** Der Dialog hat zwei Reiter.
  - **Zähler:** in die Reihenfolge deines Rundgangs bringen, je Zähler die
    Zählernummer eintragen, weitere hinzufügen oder entfernen.
  - **Eigene Stichtage:** benannte Tage, die **jährlich** (Tag und Monat) oder
    **einmalig** (volles Datum) gelten.
- **Stichtag:** **Jetzt**, **Monatsende**, **Quartalsende**, **Jahresende**,
  eigene benannte Stichtage (jedes Jahr oder einmalig) oder ein Tag aus dem
  Kalender. Gemeint ist der letzte Tag des Zeitraums, gesucht wird bis zum
  Tagesende; auf Wunsch bis zu einer Uhrzeit.
- **Anzeige:** der letzte gespeicherte Wert vor dem Stichtag mit seinem
  Messzeitpunkt, nichts wird geschätzt. Ist er älter als eine Stunde, steht
  dabei, wann der nächste Wert kam. Nachkommastellen werden abgeschnitten,
  nicht gerundet.
- **Änderung und Verlauf:**
  - **Seit …** zeigt den Zuwachs seit dem vorigen Stichtag, gerundet; der
    Zählerstand selbst behält alle Stellen. Rücksetzer zählen wie in den Charts.
  - Der Vergleich mit dem Vorjahr ist grün oder rot, je nachdem, ob die Änderung
    nach der Rolle im Energiedashboard günstig ist; sonst bleibt er neutral.
  - Ein noch laufender oder angebrochener Zeitraum (**läuft noch**,
    **Teilzeitraum**) wird mit demselben Stück des Vorjahres verglichen.
  - Fehlen an einer Zeitraumgrenze seit mehr als zwei Tagen Werte, steht
    **Datenlücke** statt eines Vergleichs.
  - Die Balken zeigen die letzten 12 Monate, 8 Quartale oder 5 Jahre, je nach
    gewählter Schnellwahl.
  - Ein Klick auf die Zeile klappt die früheren Stichtage auf.
- **Bericht:** Der Knopf **Bericht** öffnet eine Druckseite (Drucken oder als PDF
  speichern, über den Browser):
  - **Ableseprotokoll:** alle Zählerstände zu einem Stichtag mit Messzeit, die
    Zählernummer unter dem Namen, wahlweise mit Feld für Bemerkungen und
    Unterschriftszeilen; im Druck stehen beide unten auf dem Blatt.
  - **Verbrauch im Zeitraum:** Anfangs- und Endstand, Zuwachs, Vorjahr und
    Monatswerte, für Monat, Quartal, Jahr, einen eigenen jährlichen Stichtag oder
    frei von/bis. Vorgabe ist das letzte abgeschlossene Jahr.
  - **Datenlücken:** Fehlen an einer Monatsgrenze Werte, steht bei den
    betroffenen Monaten **Lücke** statt einer Zahl; bei einer Lücke im Vorjahr
    bleibt der Vorjahreswert leer. Als Lücke gelten mehr als zwei Tage ohne
    Wert, bei [von Hand abgelesenen Zählern](#art-der-erfassung) erst mehr
    als 40 Tage.
- **Für Skripte und KI:** Die Stände liefern auch die
  [Export-API](api-reference.md) (`/api/v1/export/readings`, mit dem Lese-Token)
  und das KI-Werkzeug „Zeitarchiv: Zählerstände“ (braucht eine Integration, die
  es kennt). Beide zeigen nur freigegebene Zähler.
- **Kopieren:** Der Knopf je Zähler kopiert nur die Zahl, **Alle kopieren** die
  ganze Liste mit Name, Nummer, Stand, Einheit und Messzeitpunkt.
- **Aufbewahrung:** Für Jahresablesungen sollten die Zähler mindestens zwei
  Jahre aufbewahrt werden; die Liste warnt bei kürzeren Fristen.

## Wetterdashboard

Eigenständige Ansicht für Wetterwerte, aufgebaut wie das Energiedashboard:
Ihr ordnet Rollen (Außentemperatur, Niederschlag, Luftfeuchte, …) jeweils einer
Entität zu, die Seite entsteht daraus. Sie wird über eine feste Kachel auf der
Dashboard-Übersicht ein- und ausgeschaltet und ist danach im Menü
**Dashboards** direkt unter dem Energiedashboard erreichbar.

### Rollen

Die Rolle legt fest, wie gerechnet wird; die Einrichtung zeigt je Rolle nur
Entitäten des passenden Typs und lehnt falsche Zuordnungen ab.

| Rolle | Typ | Kennzahlen |
|---|---|---|
| Außentemperatur (Pflicht) | Messwert | Max und Min mit Zeitpunkt, Ø |
| Niederschlag (Menge) | Zähler | Summe, Regentage, nassester Tag |
| Regen (ein/aus) | Schalter | Regenminuten, Regentage, regenreichster Tag |
| Wetterzustand (optional) | Zustand | Art des Niederschlags (Regen, Schnee, Schneeregen, Hagel), Schneefalltage |
| Luftfeuchte, Luftdruck, Wind, Böe, Strahlung | Messwert | Max und Min mit Zeitpunkt, Ø |
| Helligkeit (am besten der Süd-Sensor) | Messwert | Sonnenscheindauer, Sonnenstunden, Tagesklasse |
| Helligkeit Dämmerung | Messwert | Tagesbeginn und -ende, Tageslänge |
| Windrichtung, Sonnenhöhe | Messwert | nur für Wetterlage bzw. Tageslicht |
| PV-Leistung | Messwert (W, kW, MW) | Tagesertrag gegen Erwartung aus der Helligkeit |
| Vorlauftemperatur (optional) | Messwert (°C) | Heizkurve auf dem Reiter Heizen |

Ein Regensensor, der nur ein und aus meldet, reicht: Dann zeigt die Seite
Regenminuten und Regentage statt Millimeter. Habt ihr beides, stehen beide
Zeilen nebeneinander. Viele Ein/Aus-Sensoren melden auch bei Nebel, Tau oder
nassem Sensor „Regen“, die Trocknungszeit zählt dann mit. Ab wann ein Tag als
Regentag zählt, stellt ihr in der Einrichtung ein (Standard 1 mm bzw. 10 min).

Die Zuordnung **Wetterzustand** ist optional. Gewählt wird eine Wetter-Entität (`weather.*`)
oder ein Sensor mit denselben Werten (`rainy`, `snowy` …), der im Archiv einzeln ausgewählt sein
muss; Sensoren mit übersetztem Text oder Zahlencode passen nicht.

- Mit ihr sagen die Wetterlage und die Regen-Kachel, ob es regnet, schneit oder hagelt: Sie nennen
  „Schnee“, „Schneeregen“ oder „Hagel“ statt „Regen“.
- Ohne sie steht bei einer Außentemperatur von höchstens 1 °C „Niederschlag“, weil ein
  Ein/Aus-Regensensor Regen und Schnee nicht unterscheiden kann.
- Der Reiter **Langzeit** zählt mit ihr die Schneefalltage (siehe [Reiter Langzeit (Wetter)](#reiter-langzeit-wetter) weiter unten).
Im Bereich **Anzeige** lassen sich Blöcke der Vergleichstabelle ausblenden (Kenntage, Niederschlag, Regen, Luftfeuchte, Luftdruck, Wind, Böe, Strahlung); die Außentemperatur und weitere Sensoren bleiben immer sichtbar, die Kacheln oben ändern sich nicht. Der Zeitraum einer Spalte steht im Tooltip der Überschrift („ⓘ“), nicht als eigene Zeile. Bei Max und Min steht in Monat, Vormonat und Jahr der Tag als kleine Zeile unter dem Wert; die Differenz zum Vorjahr lässt sich im Menü „Vorjahr“ mit „Differenz anzeigen“ aus- und einschalten (merkt sich der Browser).

Unter **Anzeige → Karten** lässt sich jeder Block der Reiter einzeln ausblenden, nach Reitern gegliedert: Übersicht (Wetterlage, Zeiträume im Vergleich, Tagesbild, Monatsvergleich), Niederschlag (Niederschlag, Niederschlag je Monat), Temperatur & Klima (Temperatur & Klima, Temperaturen im Vergleich, Luftfeuchte im Vergleich), Wind & Sonne (Wind & Sonne, Sonnenstunden, Tageslicht, Die letzten Tage im Vergleich, Tageslänge im Jahresverlauf, PV und Helligkeit) und Langzeit (Rekorde, Kenntage je Jahr, Monatswerte je Jahr, Jahre im Vergleich, Tag für Tag). Zur Wahl stehen nur Blöcke, für die eine Rolle zugeordnet ist. Ein Reiter fehlt, wenn alle seine Blöcke ausgeblendet sind. Nur der Reiter Heizen steht getrennt im Block „Experimentell“.

Der Knopf **Vorschlagen** im Bereich Messwerte füllt die noch leeren Rollen: aus Geräteklasse, Einheit, Namen („außen“, „Regen“, „Böe“) und der Wetter-Integration; gleiche Geräte wie die Außentemperatur werden bevorzugt. Bereits belegte Rollen bleiben unverändert, gespeichert wird erst mit „Speichern“. Bei knappen Entscheidungen steht „prüfen“ und es werden weitere Kandidaten genannt. Auch Windrichtung, Sonnenhöhe (Name mit „Sonnenhöhe“ oder „elevation“, nicht Azimut) und die PV-Leistung der Anlage (Name mit PV, Einheit W/kW, keine Prognose; ein Balkonkraftwerk erst danach) werden vorgeschlagen, ebenso Heizzähler (Name mit Heizung, Wärmepumpe, Heizstab …), ebenso weitere Temperatur- und Feuchtesensoren (auch Innenräume) für „Weitere Sensoren“, solange dort noch keiner steht. Passende Entitäten, die noch nicht archiviert sind, werden genannt; ein Link führt direkt in den Auswahl-Assistenten (Thema Wetter).

**Weitere Sensoren** (Temperatur oder Feuchte, zum Beispiel Keller oder Dachboden) werden eigene Zeilen und nie mit der Außentemperatur
gemittelt; sie stehen auf dem eigenen Reiter **Temperatur & Klima**. Backups sichern die Zuordnung mit; der selektive Restore stellt sie
als Ganzes („Wetterdashboard-Konfiguration“) wieder her.

### Kacheln und Vergleichstabelle

Kacheln und Vergleichstabelle stehen in einer Karte, deren Titel den Tag nennt (Heute, Gestern, sonst Rückblick; ein Klick darauf springt zurück auf heute). Die Kacheln zeigen je Rolle den aktuellen Wert und den Verlauf des Tages. Die **Übersicht** enthält Temperatur, Niederschlag, Regen, Luftfeuchte und Luftdruck; Wind, Böe und Strahlung stehen auf dem eigenen Reiter **Wind & Sonne**, weitere Sensoren auf **Temperatur & Klima** (beide erscheinen nur, wenn dafür etwas zugeordnet ist), jeweils mit denselben Kacheln und derselben Vergleichstabelle. Auf **Temperatur & Klima** zeigt außerdem das Diagramm **Temperaturen im Vergleich** die Tagesmittel der Außentemperatur und aller weiteren Sensoren für 7, 30 oder 90 Tage.
Die Tabelle darunter hat die Spalten **Heute, Gestern, Dieser Monat, Letzter
Monat** und **Dieses Jahr**, jeweils auf Wunsch mit einer **Vorjahr**-Spalte
daneben; im Kopf steht der konkrete Zeitraum („November“, „2026“). Die
Differenz zum Vorjahr steht neben dem aktuellen Wert und ist bewusst neutral
gefärbt, weil wärmer nicht automatisch besser ist. Bei Max und Min zeigt ein Tooltip, wann der Wert auftrat (bei Heute und Gestern die Stunde, sonst der
Tag); der Zeitraum des Vorjahres steht im Tooltip der Spaltenüberschrift „Vorjahr“.

Das **Vorjahr** wählt ihr über den Knopf „Vorjahr ▾“ (Aus, Bis jetzt, Komplett); er zeigt den Zustand auch zugeklappt.
Über die **Stichtag-Leiste** (wie bei den Dashboards: ‹ Datum ›, Kalender; ohne Schrittweiten-Knöpfe, ‹ › geht immer einen Tag, „Heute“ erscheint, sobald ein früherer Tag gewählt ist) zeigt die Tabelle die Zeiträume zu einem früheren Tag: Heute, Gestern,
Monat, Letzter Monat und Jahr beziehen sich dann auf ihn, der Vorjahres-Ausschnitt endet am
selben Kalendertag. Das Datum steht in der Adresse (`?date=2026-01-15`), die Ansicht lässt sich
also verlinken; „Heute“ stellt zurück. Die Leiste gilt auch für die Kacheln: Für einen früheren Tag zeigen sie den Wert am Tagesende, Tiefst- und Höchstwert dieses Tages und bei Niederschlag und Regen den Vortag. Die
Spalten wählt ihr über **Spalten ▾**; ein Klick auf eine Kachel öffnet die Entität.

**Bis jetzt** vergleicht den laufenden Zeitraum mit demselben Stück des
Vorjahres (1.–2.11.2026 gegen 1.–2.11.2025), **Komplett** mit dem ganzen
Vorjahreszeitraum. Abgeschlossene Zeiträume (Gestern, Letzter Monat) sind in
beiden Fällen gleich. Fehlen für einen Zeitraum Daten, steht „–“, nie 0; ein
Tooltip nennt, ab wann das Archiv beginnt. Die Auswahl der Spalten merkt sich
der Browser.

Zusätze in Klammern hinter einem Zeilennamen, etwa „(ab 60 % des klaren Himmels)“,
stehen klein in einer zweiten Zeile; die erste Spalte kann dadurch schmaler werden.

**Spaltenhervorhebung:** Die Einstellung steht in der Einrichtung unter **Anzeige** und
hebt in der Tabelle „Zeiträume im Vergleich“ Spalten farblich ab.

- **Aus:** keine Hervorhebung.
- **Paare abwechselnd** (Vorgabe): Mit Vorjahr-Spalten wird jeder zweite Zeitraum samt
  Vorjahr hinterlegt, sonst jede zweite Spalte.
- **Hauptspalten:** die Spalten der Zeiträume, nicht die des Vorjahres; wirkt nur mit
  Vorjahr-Spalten.
- **Eigene Auswahl:** Im Menü **Spalten ▾** markiert ein Stern die Zeiträume, die hervorgehoben
  werden (mit ihrer Vorjahr-Spalte). Die Auswahl gilt je Browser.

### Sonne, Licht und Wetterlage

Mit einer **Helligkeit** (lx) lässt sich aus der Wetterstation mehr herausholen. Die
Auswertung ist keine offizielle Messgröße: Die Station trennt direktes und diffuses Licht
nicht, und der Süd-Sensor sättigt bei etwa 98.800 lx. Die Schwellen stehen in der
Einrichtung unter **Sonne und Tageslicht**.

- **Wetterlage** (Übersicht): Symbol und ein Wort für den Himmel (trüb, bewölkt, heiter,
  sonnig, Dämmerung, Nacht), ein kurzer Satz aus Temperatur, Wind (nach Beaufort, mit
  Richtung, wenn **Windrichtung** zugeordnet ist) und Regen, dazu Angaben wie Böen,
  Tageshöchst- und -tiefstwert, Sonnenstunden und „gestern hell bis …“. Die Klassengrenzen
  folgen der Sonnen-Schwelle, lassen sich aber in der Einrichtung selbst festlegen. Bei einem
  früheren Tag steht die Zusammenfassung dieses Tages. Unter **Anzeige** wählt ihr die
  Darstellung: **Groß** (zentrierter Kopf über vier Kacheln), **Kompakt** (Kopf in einer
  Zeile, niedrigere Kacheln) oder **Leiste** (Kopf in einer Zeile, die Kacheln als eine
  Zeile ohne Kästen; Standard). Die Angaben sind überall dieselben.
- **Sonnenscheindauer**: Eine Stunde zählt als sonnig, wenn ihr Mittel die Sonnen-Schwelle
  erreicht (Standard 25.000 lx). Sie steht als Zeile in der Vergleichstabelle, als Kachel und
  als Kurve **Sonnenstunden** im Reiter Wind & Sonne.
- **Tagesbild** (Übersicht): Eine Karte je Tag für die letzten 14 Tage, sonnig, wechselhaft
  oder trüb nach dem Anteil der hellen Stunden mit Sonne. Ein Klick wählt den Tag.
- **Tageslicht** (Wind & Sonne): Mit der Rolle **Helligkeit Dämmerung** zeigt die Kurve
  Nacht, Dämmerung und Tag, dazu Tagesbeginn und -ende, Tageslänge und einen Vergleich der
  letzten Tage (mit der Änderung der Tageslänge zum Vortag) sowie die **Tageslänge im
  Jahresverlauf** (eine Linie je Jahr, aus Stundenwerten mit interpoliertem Übergang).
  Die Zeiten zeigen, was der Sensor sieht, nicht den Sonnenstand. Mit der Rolle
  **Sonnenhöhe** (ein Sensor mit der Höhe der Sonne in Grad, etwa ein Template-Sensor aus
  `sun.sun`) steht zusätzlich der Sonnenstand bei Tagesbeginn und -ende in der Tabelle; ein
  hoher Wert deutet auf Verschattung.
- **Langzeit**: Monatsvergleich, Kenntage, Jahresübersicht und Rekorde kennen auch Sonne
  (Sonnenstunden, sonnige und trübe Tage). Ein echter Vorjahresvergleich ist möglich, sobald
  die Helligkeit ein Jahr archiviert ist.
- **PV und Helligkeit** (Wind & Sonne): Mit den Rollen **Helligkeit** und **PV-Leistung**
  vergleicht die Karte den Tagesertrag der Anlage mit der Erwartung. Die Erwartung wird aus
  den 28 Tagen davor gelernt (Median der Stundenleistung je Helligkeitsstufe). Abweichungen
  über 15 % werden markiert, aber nur an Tagen mit nennenswerter Erwartung. Die Erwartung
  steht als gestrichelter Rahmen hinter dem Balken. Ein Klick auf einen Tag wählt ihn: Die
  Marke oben nennt seine Abweichung, das Diagramm darunter zeigt je Stunde, ob die Anlage
  morgens oder abends abweicht (grünes Band: im Rahmen). Es ist eine Messung, keine
  Prognose: Temperatur, Abregelung und ein voller Akku senken die Leistung ohne Defekt.

### Reiter Niederschlag

Sobald ein Niederschlag zugeordnet ist, zeigt der Reiter **Niederschlag** die
Laufsumme seit Jahresbeginn als Linie, dazu das Vorjahr und den Durchschnitt
der abgeschlossenen Vorjahre (gestrichelt, mit der Spanne von der trockensten bis
zur nassesten Kurve). Ein Kopfsatz fasst es zusammen, zum Beispiel „412 mm bis
02.11., 21 % unter dem Ø (520 mm, aus 3 Jahren)“; den Vergleich mit dem Ø gibt es
erst ab zwei abgeschlossenen Vorjahren. Die Balken am unteren Rand sind die
Tageswerte. Kacheln nennen Regentage, nassesten bzw. regenreichsten Tag, die
längste Trockenphase und eine laufende Trockenphase. Mit Regensensor (ein/aus)
zählt die Seite Regenzeit in Stunden und Regenminuten; sind beide Arten
zugeordnet, schaltet **Menge/Dauer** um. Der 29. Februar zählt zum 28. Februar,
eine Lücke hält die Laufsumme, nach dem letzten echten Wert endet die Linie.

### Monatsvergleich

Auf der Übersicht steht unter der Tabelle der Monatsvergleich: ein Linienzug je
Jahr, das letzte Vorjahr kräftiger, das laufende Jahr am stärksten, dazu der
Durchschnitt (gestrichelt) und auf Wunsch die Spanne der Vorjahre. Der Durchschnitt
enthält nur abgeschlossene Vorjahre und nennt, aus wie vielen Jahren er stammt; der
laufende Monat zeigt nur seinen bisherigen Stand. Über der Grafik steht für die
Temperatur ein Satz wie „November bisher Ø 3,6 °C, 1,2 K kälter als der Ø 2023–2025
(1.–2., aus 3 Jahren)“: der laufende Monat bis gestern gegen dasselbe Stück der
Vorjahre. Er erscheint ab zwei Vorjahren mit genug Werten.

### Reiter Langzeit (Wetter)

**Kenntage je Jahr** zählt nach den festen Schwellen des Deutschen
Wetterdienstes: Frosttag (Tiefstwert unter 0 °C), Eistag (Höchstwert unter 0 °C),
Sommertag (Höchstwert ab 25 °C), heißer Tag (ab 30 °C). Je Art gibt es ein kleines Diagramm mit eigener Achse und einem Balken je Jahr (jeder Eistag ist auch ein
Frosttag, jeder heiße Tag auch ein Sommertag), damit seltene Arten neben den
Frosttagen lesbar bleiben; die gestrichelte Linie ist der Durchschnitt der
abgeschlossenen Jahre. Über „Alle Jahre“ oder „Letzte 5“ begrenzt ihr die Auswahl. Das
laufende Jahr ist mit * markiert. Zeigt man auf einen Balken, steht im Tooltip die Verteilung
auf die Monate. Gezählt werden nur abgeschlossene Tage mit mindestens 18 Stunden Werten. Dieselben Zahlen stehen
als Zeilen **Kenntage** unter der Außentemperatur in der Vergleichstabelle (bei
Monats- und Jahresspalten).

Mit der Zuordnung **Wetterzustand** kommt Schnee dazu:

- **Schneefalltage** erscheinen als weiteres kleines Diagramm bei den Kenntagen. Ein Schneefalltag
  ist ein Tag mit Schnee oder Schneeregen laut Wetterzustand, mindestens so lange, wie bei den
  Regentagen eingestellt (Hagel zählt nicht).
- **Schnee-Saisons** (Karte unter den Kenntagen) listet je Saison, vom 1. Juli bis zum
  30. Juni, den ersten und den letzten Schnee, die Tage mit Schnee (von der Zahl der Tage der
  Saison) und die längste Folge. Die laufende Saison ist markiert.
  - Mit einer Zuordnung für den Niederschlag zeigt die Tabelle auch den Niederschlag dieser
    Tage, in mm, mit einem Regensensor in Stunden. Es ist das Wasseräquivalent der ganzen Tage,
    keine Schneehöhe; Regen am selben Tag zählt mit. Fehlt an einem Schneefalltag der Wert,
    steht „≥“ vor der Summe.
- **Rekorde** nennen in der Gruppe Wind und Regen zusätzlich die längste Schneefolge, den
  frühesten ersten Schnee und den spätesten letzten Schnee einer Saison.
- Gezählt wird erst ab der Archivierung des Wetterzustands; frühere Winter fehlen. Ein Satz unter
  der Tabelle nennt, seit wann das Archiv beginnt.

**Mitteltemperatur je Monat und Jahr** zeigt eine Zeile je Jahr und eine Spalte je Monat
sowie das Jahresmittel rechts. Die Farbe zeigt, wie weit ein Monat vom Mittel dieses
Monats über alle abgeschlossenen Jahre im Archiv abweicht (blau kälter, rot wärmer);
Jede Zelle zeigt oben die Temperatur und darunter die Differenz in Kelvin. Ein Vergleich entsteht erst, wenn es für den Monat mindestens zwei
abgeschlossene Jahre gibt; bis dahin stehen die Werte ungefärbt da. Das Jahresmittel
erscheint ab sechs Monaten mit Werten, das laufende Jahr ist mit * markiert und
zählt nicht zum Mittel. Gezeigt werden höchstens die letzten zehn Jahre.

Über die Auswahl über der Tabelle (Temperatur, Niederschlag, Sonne; je nachdem, welche
Rollen zugeordnet sind) zeigt dieselbe Tabelle auch **Niederschlag** und **Sonnenstunden**
je Monat und Jahr. Dort sind die Zellen Summen, und die Abweichung steht in Prozent des
Mittels dieses Monats. Gibt es nur einen Regensensor (Ein/Aus), zählt die Tabelle
Regenstunden. Die Jahresspalte ist die Summe und erscheint nur für komplette,
abgeschlossene Jahre, denn bei fehlenden Monaten wäre sie zu niedrig. Der laufende Monat
zeigt nur den bisherigen Stand und wird nicht verglichen. Monate mit zu wenig Werten
bleiben leer. Die Farbskala unter der Tabelle zeigt, welche Seite trockener oder nasser
(bei der Sonne: weniger oder mehr Sonne) heißt.

**Jahre im Vergleich, Tag für Tag** legt alle Jahre als Matrix untereinander: eine
Zeile je Jahr (das neueste oben), eine Spalte je Kalendertag, gefärbt nach dem
Tageswert. Wählbar sind Ø, Max, Min der Außentemperatur und der Niederschlag
(weiß bis blau). So fallen Saisonverschiebungen auf: Eine Hitzewelle oder ein früher
Frost liegt in allen Zeilen senkrecht übereinander. Graue Felder sind Tage ohne
ausreichende Werte, leer ist es vor dem Archivbeginn und ab heute; ein Tag ohne Wert
wird nie als 0 gezeichnet. Ein Klick öffnet den Tag in der Entität. Der 29. Februar hat
eine eigene Spalte.

**Rekorde** (wärmster und kältester Tag, höchster und tiefster Wert, stärkste Böe,
nassester Tag) erscheinen, sobald das Archiv mindestens ein Jahr Tageswerte
enthält, und gelten seit Archivbeginn. Sie stehen ganz oben im Reiter Langzeit, in drei
farbigen Gruppen (Temperatur, Wind und Regen, Sonne) mit großen Kennzahlen; jede Zeile ist ein Link auf den Tag, bei einer
Folge auf ihren ersten Tag, und eine noch laufende Folge endet „heute“. Ein einzelner Messfehler kann einen
Rekord setzen: über **Tag öffnen** springt ihr direkt in die Entität an diesem
Tag. Fehlerhafte Werte lassen sich dort markieren; erst nach dem endgültigen
Löschen rechnen die Rekorde ohne sie.

### Reiter Heizen

Sobald unter **Rollen bearbeiten → Heizenergie** ein oder mehrere Energiezähler der
Heizung zugeordnet sind (Wärmepumpe, Heizstab, Konvektoren, elektrische Fußbodenheizung),
erscheint der Reiter **Heizen**. Die Zähler werden zu einer Summe addiert; Zähler in Wh
oder MWh rechnet die Seite in kWh um.

Das **Streudiagramm** zeigt jeden Heiztag als Punkt: Tages-Ø der Außentemperatur gegen
kWh, je Heizperiode in einer Farbe. Durch die Punkte läuft je Periode eine geglättete Linie
über die Tage unter der **Heizgrenze** (Standard 15 °C, als senkrechte Linie); sie folgt dem
Knick, wo der Verbrauch im Frost abflacht. Erst ab 20 Heiztagen einer Periode wird geglättet,
vorher (etwa in der laufenden Periode) zeichnet die Seite stattdessen eine gerade
Ausgleichslinie. Die Steigung „kWh je Kelvin“ steht darunter; sie ist die Steigung einer
Ausgleichsgeraden über die Tage von 0 °C bis zur Heizgrenze (bei einer Heizgrenze von 5 °C
oder darunter über alle Tage darunter), weil der Verbrauch im Frost oft flacher verläuft. Raumtemperatur (Standard 20 °C) und Heizgrenze lassen sich oben ändern, ebenso die
Auswahl der Zähler, ohne neu zu laden; der Browser merkt sich die Werte.

Die **Gradtagzahl** (G20/15 nach VDI 3807) zählt je Tag Raumtemperatur minus Tagesmittel,
aber nur an Tagen unter der Heizgrenze. **kWh je Gradtag** ist der witterungsbereinigte
Verbrauch: Er lässt kalte und milde Winter vergleichen, was die reine Summe nicht kann.
Die Tabelle zeigt je Monat und für die ganze Heizperiode (fest 1.10. bis 30.4.) kWh je
Gradtag der letzten drei Perioden, darunter klein Gradtage und kWh, dazu die Veränderung
gegenüber der Vorperiode als Pille (grün weniger, rot mehr, unter 1,5 % neutral). Eine Zeile
„Gleicher Zeitraum“ (1.10.–gestern) vergleicht die laufende Periode mit demselben Stück der
Vorperioden, damit ein Winteranfang nicht wie ein Einbruch wirkt. Nur abgeschlossene Tage mit ausreichend Temperaturwerten zählen.

Bei mehreren Zählern zeigt **Anteil je Zähler** gestapelte Balken je Monat für eine wählbare
Heizperiode, mit dem Anteil jedes Zählers in Prozent.

**Heizkurve:** Ist in der Einrichtung von Heizen die optionale Zuordnung **Vorlauftemperatur**
gesetzt, steht über dem Streudiagramm ein Chip „Vorlauftemperatur“. Er schaltet das Diagramm
um: Jeder Punkt ist dann der Tages-Ø der Vorlauftemperatur gegen den Tages-Ø der
Außentemperatur, also die Heizkurve der Anlage, statt kWh je Tag. Der Tages-Ø ist verwässert,
wenn die Heizung zeitweise steht oder Warmwasser bereitet; die Kurve wird dann flacher und
verrauschter als die eingestellte. Mit dem Chip entfällt „Punkte nach Sonne einfärben“; ein
Klick auf einen Zähler schaltet zurück auf den Verbrauch.

**Heizen und Sonne** (experimentell, mit zugeordneter Helligkeit): Mit „Punkte nach Sonne
einfärben“ trägt das Streudiagramm Farbe und Form je Tagesklasse (sonnig, wechselhaft,
trüb). Drei Kacheln vergleichen kWh je Gradtag nach Klasse, eine Leiste zeigt, wie sich die
Heiztage verteilen, und ein Chip nennt das Ergebnis. Ein Unterschied wird nur genannt, wenn er
sich vom Zufall abhebt (mindestens 8 Tage je Klasse), sonst steht dort „Kein klarer
Unterschied“; Klassen mit unter 30 Tagen tragen einen Hinweis. Das Ergebnis gilt nur für dieses Haus: Der Sensor misst an einem Punkt,
PV-gesteuertes Heizen kann den Effekt umdrehen, und der Wärmespeicher lässt den Vortag
mitwirken.

## Entitäten und Verläufe

**Entitäten** listet alle bekannten Entitäten, durchsuchbar über den Namen
oder die Entity-ID. Über **Spalten ▾** lassen sich zwölf zusätzliche Spalten
ein-/ausblenden (Typ, Erster/Letzter Wert, Auflösung, Aufbewahrung, Einheit,
Datensätze, Größe, Wertfilter, Lücken-/Ausreißer-Schwelle, Historisch; letztere
ist standardmäßig aus) — die Auswahl
gilt global fürs ganze Add-on, nicht nur im aktuellen Browser. Der Knopf
**Filter ▾** öffnet ein Menü, dessen Optionen als Chips stehen, je Gruppe in
einer Zeile:

- **Typ** (Standard/Zähler/Schalter/Zustand), **Kategorie** (mit „Ohne
  Kategorie“) und **Raum** (mit „Ohne Raum“) sind mehrfach wählbar; bei der
  **Einheit** gilt eine der tatsächlich vorkommenden Einheiten, ein erneuter Klick
  wählt sie wieder ab.
- Eine Gruppe steht nur im Menü, wenn ihre Spalte eingeblendet ist; Kategorie
  und Raum außerdem nur, wenn es welche gibt.
- Innerhalb einer Gruppe gilt ODER, zwischen den Gruppen UND (der Hinweis steht hinter
  dem ⓘ in der Kopfzeile des Menüs). Die Fußzeile nennt beim Auswählen die Zahl der
  Treffer, **Zurücksetzen** in der Kopfzeile löscht alle Filter.

Ein Klick auf eine Zeile öffnet die **Verlaufsansicht** dieser einen Entität.

Jede Entität hat drei gleichrangige Ansichten, erreichbar über die Reiterzeile
unter dem Namen: **Verlauf** (das Diagramm), **Werte bearbeiten** (siehe
[Bereinigung](#bereinigung)) und **Konfiguration** (siehe
[Entität konfigurieren](#entität-konfigurieren)). Alle drei tragen denselben
Kopf — Anzeigename, Favoriten-Stern, darunter Entity-ID, Typ und der Weg
zurück zur Liste —, sodass ein Wechsel nur den Inhalt darunter austauscht. Das
Optionen-Menü der Verlaufsansicht enthält deshalb nur noch Aktionen und
Darstellungs-Schalter, keine Navigation mehr.

### Mehrere Entitäten löschen

**Auswählen** (rechts neben „Nur Favoriten“) blendet vor jeder Zeile ein
Kontrollkästchen und oben eine Auswahlleiste ein; ohne diesen Schalter bleibt
die Liste platzsparend. Die Auswahl bleibt beim Suchen, Filtern und Blättern
erhalten. Das Kästchen im Tabellenkopf wirkt nur auf die gerade sichtbaren
Zeilen. **Auswahl anzeigen** listet alle markierten Entitäten, jede lässt sich
dort mit × wieder herausnehmen, **Auswahl aufheben** leert die Auswahl. Mit
**Auswahl beenden** verschwindet die Spalte, und die Markierungen werden
verworfen.

**Löschen …** öffnet einen Dialog „N Entitäten endgültig löschen?“. Er zeigt
eine einzige Liste: Entitäten, die noch in Charts, Tabellen, Kacheln oder im
Energiedashboard vorkommen, stehen oben, gelb hinterlegt, mit der Art der
Verwendung. Das verhindert das Löschen nicht, es macht nur vorher sichtbar,
was danach ins Leere zeigt. Darunter bietet der Dialog an, **vorher ein
Backup zu erstellen**; der Haken ist gesetzt, wenn es noch kein Backup gibt
oder das letzte älter als sieben Tage ist. Das Backup sichert das ganze
Archiv, einzelne Entitäten holst du daraus über den Restore-Assistenten
zurück (siehe [Backup / Restore](#backup--restore)). Schlägt das Backup fehl
oder brichst du ab, wird nichts gelöscht.

Gelöscht wird endgültig, es gibt kein Soft-Delete. Charts und Tabellen, die
eine gelöschte Entität nennen, bleiben bestehen und zeigen **„Entität
fehlt“** — als Abzeichen in der Chart- und Tabellenliste, als Hinweis über
„Verwendet in“ und als Warnsymbol am Titel der Kachel. Die Verweise werden
bewusst nicht entfernt: Sendet Home Assistant weiter Werte, legt die
Integration die Entität neu an. Wer sie nicht mehr braucht, nimmt sie im
Editor des Charts bzw. der Tabelle heraus.

### Kategorien

Kategorien ordnen die Entitäten nach Thema, zum Beispiel Wärmepumpe, Solar oder
Wetter. Sie sind unabhängig vom Favoriten-Stern: Der Stern sagt „wichtig“, die
Kategorie „gehört zu“. Jede Entität hat höchstens eine Kategorie, neue
Entitäten kommen ohne an.

Angelegt und geordnet werden sie im Reiter **Kategorien** neben „Liste“ und
„Auswahl & Verlauf“. Beim ersten Öffnen bietet er Vorschläge zum Übernehmen an
(Solar, Wärmepumpe, Batterie, E-Auto, Wetter, Verbraucher, Netz); abgewählt
wird, was nicht passt. Danach sind es ganz normale, eigene Kategorien. Jede
Zeile lässt sich umbenennen, einfärben (die Farbe stammt aus der
Diagrammpalette) und löschen; beim Löschen verlieren die zugeordneten Entitäten
ihre Kategorie, die Entitäten selbst bleiben unberührt. Die **Reihenfolge**
der Zeilen legt die Sortierung in der Liste fest: Sie lässt sich am Griff
ziehen oder mit den Pfeilen ändern. Höchstens 30 Kategorien, Namen bis 40
Zeichen und je Name nur einmal; Farben dürfen sich wiederholen.

In der Liste erscheint die Spalte **Kategorie**, sobald es mindestens eine gibt;
über **Spalten ▾** lässt sie sich ausblenden. Ein Klick auf die Überschrift
sortiert nach der Reihenfolge der Kategorien (nicht alphabetisch), Entitäten
ohne Kategorie stehen am Ende. Zugeordnet wird im Auswahlmodus: Entitäten
markieren, **Kategorie setzen ▾** wählen und die Kategorie anklicken (oder
„Keine Kategorie“ zum Lösen). Einzeln geht es in der Konfiguration einer
Entität im Feld **Kategorie**.

Im Filtermenü gibt es die Gruppe **Kategorie**: mehrere Kategorien
lassen sich zugleich wählen, **Ohne Kategorie** zeigt, was noch
einzuordnen ist. Blendest du die Spalte aus, wird der Filter zurückgesetzt.

Im **Auswahl-Assistenten** hat der Bestätigungsschritt ein Feld **Kategorie
setzen**. Es ist mit der gleichnamigen Kategorie zum Thema vorbelegt, fehlt
sie, wird sie als „neu“ angeboten und beim Übernehmen angelegt (steht im
Schritt dabei). Solange du noch keine Kategorien nutzt, bleibt das Feld auf
„Keine Kategorie“. Die Kategorie gilt für die Entitäten, die jetzt neu in die
Auswahl kommen, auch bevor ihr erster Wert da ist; schon einsortierte behalten
ihre Kategorie, außer du setzt den Haken **Auch bereits einsortierte
Entitäten umsortieren** (er ist nur wählbar, solange eine Kategorie gewählt ist, nicht bei
„Keine Kategorie“). Thema und Kategorie bleiben getrennt.

Der Reiter **Auswahl & Verlauf** zeigt, wie jede Entität ins Archiv kommt.
Oben stehen als Karten die **Wege ins Archiv** (Zeitarchiv, Manuell in HA,
Muster, Label, Ausgeschlossen …) mit ihrer Anzahl; ein Klick auf eine
Karte filtert die Tabelle. Darunter liegt der **Verlauf** als aufklappbarer
Streifen mit der letzten Änderung; aufgeklappt listet er alle Änderungen,
wo möglich mit **Rückgängig …**. Der **Auswahl-Assistent** startet über den
Knopf in der Reiterzeile. Die Suche filtert schon beim Tippen, über
**Kategorie: … ▾** lässt sich nach Kategorie filtern (nur Anzeige, wie in der
Liste samt „Ohne“); die Kategorie steht auch unter dem Namen jeder Entität.
Die Leiste zum Ändern mehrerer Zeilen erscheint, sobald Zeilen markiert sind.

Auch der **Export** hat die Filtergruppe **Kategorie**, damit sich zum Beispiel alle
Entitäten der Wärmepumpe mit „Alle Entitäten wählen“ in einem Zug exportieren
lassen. Backups sichern die Zuordnung mit. Der selektive Restore stellt sie
über den Namen der Kategorie wieder her (eine fehlende Kategorie wird dabei
angelegt): bei einer Entität, die es lokal nicht mehr gibt, zusammen mit ihr,
bei vorhandenen Entitäten als eigene Feldgruppe **Kategorie** unter
„Einstellungen“.

### Zeitraum-Navigation

- Auswahl von Stunde, Tag, Woche, Monat, Jahr oder Dekade als Basiseinheit;
  Vor-/Zurück-Pfeile blättern jeweils um eine Einheit.
- **Ein erneuter Klick auf die bereits gewählte Einheit springt zurück in die
  laufende Periode** — „Tag" auf heute, „Monat" auf den aktuellen Monat.
  Dieselbe Geste wie im Energiedashboard. Außerhalb der laufenden Periode
  führt auch der Knopf **Zurück zu jetzt** neben den Pfeilen dorthin.
- **Laufend** ("bis heute") zeigt den aktuellen, noch nicht abgeschlossenen
  Zeitraum, z. B. "diese Woche bis jetzt" — auch bevor für die restliche
  Periode überhaupt Daten vorliegen, reicht die Achse bis zur vollen
  Kalendergrenze (z. B. bis Sonntag bei "Woche").
- **Rollierend** (Schalter im Optionen-Menü) zeigt stattdessen ein festes
  Zeitfenster relativ zu jetzt, z. B. "letzte 24 Stunden" oder "letzte
  30 Tage", unabhängig von Kalendergrenzen. Bei "Monat" sind das genau
  30 Tage, kein Kalendermonat — "ein Monat vor dem 31. Januar" wäre
  nicht eindeutig.
- **Klick ins Diagramm:** Ein Klick auf einen Balken oder die Linie öffnet diesen
  Zeitraum eine Stufe feiner: aus dem Jahr den Monat, aus dem Monat oder der Woche
  den Tag, aus dem Tag die Stunde. „Rollierend“ ist danach auf der offenen Seite
  aus, die gespeicherte Einstellung bleibt. Auf dem Handy wählt Antippen den
  Zeitraum, der Link darunter öffnet ihn.

### Darstellung

- **Diagrammtyp:** Linie oder Balken; bei Schalter-Entitäten (`switch`,
  `binary_sensor` u. Ä.) zusätzlich ein Zeitstrahl, der die AN-Intervalle
  als durchgehende Balken zeigt statt einzelner Punkte.
- Linien lassen sich glätten (Optionen-Menü), was kurzfristiges Rauschen
  visuell unterdrückt, ohne die zugrunde liegenden Werte zu verändern.
- **Anzeige** (Optionen-Menü, nur bei Schaltern mit Balken oder Linie): **Dauer**,
  **Anzahl** der Einschaltungen oder **Anzahl, Dauer in der Legende** (Anzahl als Balken, die
  Dauer als Ø und Σ in einer Zeile der Legende). Vorgabe ist der [Anzeigemodus](#anzeigemodus) der Entität; der
  Zeitstrahl und die Rohwerte zeigen 0/1. Fehlt die Anzahl für den Zeitraum noch, steht
  ein Hinweis unter dem Chart.
- **Rohwerte** zeigt statt aggregierter Punkte jeden einzelnen
  gespeicherten Messwert im Zeitraum — sinnvoll bei genauerer Prüfung
  kurzer Zeiträume, bei sehr langen Zeiträumen begrenzt durch das
  Abfragelimit.
- Das Optionen-Menü zeigt nur, was für die aktuelle Darstellung überhaupt
  wirkt: **Punkte** und **Rohwerte** gehören zu Liniencharts, **Werte
  anzeigen** zu Balken. Beim Umschalten des Diagrammtyps wechseln die
  angebotenen Optionen entsprechend mit; **Nachkommastellen**, **Dynamische
  Y-Achse** und **Durchschnittslinie** fehlen bei den Diagrammtypen, bei denen
  sie nichts bewirken, und bei Schaltern entfallen die Nachkommastellen, da
  sie „An“/„Aus“ oder eine Dauer zeigen. Steht die Legende auf „Aus“, fehlen
  auch „Statistik in Legende“ und „Legendengröße“.
- **Dynamische Y-Achse** skaliert die Achse auf die tatsächliche
  Wertespanne des angezeigten Zeitraums statt bei 0 zu beginnen — macht
  kleine Schwankungen sichtbarer, kann die visuelle Größe von Änderungen
  aber auch überzeichnen. Bei Balken-Diagrammen bleibt die Achse davon
  unberührt und beginnt immer bei 0, weil ein Balken sonst eine falsche
  Größenordnung suggerieren würde.
- **Werte anzeigen** blendet die Zahlenwerte direkt neben den Datenpunkten
  ein. Balken mit dem Wert 0 bleiben ohne Zahl, im Tooltip steht die 0
  weiterhin.
- **Durchschnittslinie** legt eine gestrichelte waagerechte Linie beim
  Durchschnitt der angezeigten Werte über den Chart, mit dem Wert rechts
  daneben. Sie ist unabhängig von der Legende: die Legende nennt die Zahl,
  die Linie zeigt, wo sie im Bild liegt. Der Zoom ändert sie nicht — sie
  gehört zum geladenen Zeitraum, nicht zum gerade sichtbaren Ausschnitt.
- **Nachkommastellen** übersteuert für diese Ansicht die globale Anzeige-
  Einstellung der Entität (Automatisch oder fest 0–3).

### Zustände

Liefert eine Entität Text statt einer Zahl — etwa ein Thermostat mit
„Heizen“/„Leerlauf“, ein Saugroboter mit „Laden“/„Saugen“ oder das Programm
einer Waschmaschine —, archiviert Zeitarchiv sie als **Zustand**. Dafür muss
die Entität in der Integration **einzeln ausgewählt** sein; über ein Muster
wie `sensor.*` oder eine Auswahl nach Bereich, Gerät oder Label kommen
Text-Sensoren bewusst nicht mit (sonst landeten Versionsnummern, Geräte-IDs
und Ähnliches im Archiv). Der erste Wert legt fest, ob eine Entität Zahlen
oder Zustände liefert; wechselt sie später, werden die abweichenden Werte
verworfen.

- Die Verlaufsansicht zeigt einen **Zeitstrahl** mit einer Farbe je Zustand.
  Fällt die Entität aus (`unavailable`/`unknown`), erscheint der Abschnitt
  grau schraffiert als „nicht verfügbar“, statt den letzten Zustand
  fortzuschreiben.
- Angezeigt wird die Übersetzung aus Home Assistant, wo es eine gibt
  („Heizen“ für `heat`); der Rohwert steht im Tooltip.
- Unter dem Zeitstrahl stehen die Zahl der Wechsel, der längste Abschnitt
  und die Ausfallzeit, darunter die Legende mit **Dauer und Anteil** je
  Zustand — als Chips oder als Tabelle (Optionen → Legenden-Stil). Ein Klick
  auf einen Zustand blendet ihn aus.
- Das **Wechsel-Protokoll** darunter listet die Abschnitte, neueste zuerst
  (Optionen → Wechsel-Protokoll). Fährt man über eine Zeile, wird das Band im
  Zeitstrahl eingerahmt; ein Klick auf ein Band springt zur Zeile. Wer
  hineinzoomt, sieht in Kennzahlen, Legende und Protokoll nur noch den
  Ausschnitt.
- Unter **Werte bearbeiten** heißt Korrigieren, einen der bekannten Zustände
  auszuwählen; Hinzufügen und Verdichten gibt es für Zustände nicht.
- Je Entität werden höchstens 50 verschiedene Zustände angenommen, neue
  darüber hinaus verworfen — ein Schutz gegen Sensoren mit freiem Text.
- **Import und Export:** Der Home-Assistant-Verlauf und der **CSV-Import**
  können in eine bestehende Zustands-Entität schreiben; bei CSV ist die
  Wertspalte der Zustand als Text (`charging`, `heat` …). Die Vorschau nennt
  neue Zustände und Zeilen über der Grenze von 50, ohne etwas anzulegen.
  Aufeinanderfolgende gleiche Zustände werden nur einmal gespeichert.
  Der **Symcon-Import** kann Integer-Variablen mit Profil in eine Zustands-
  Entität übernehmen (zum Beispiel eine Betriebsart mit „Aus“, „Komfort“ …):
  Dafür muss die optionale `settings.json` hochgeladen sein, aus der die App
  die Namen des Profils liest. Jede Zahl wird zum Namen und der Name zu einem
  Zustand der Entität; passt er zu Text oder Übersetzung eines vorhandenen
  Zustands, wird dieser genommen, sonst entsteht ein neuer. Zahlen ohne Namen
  im Profil werden übersprungen, die Vorschau nennt sie. Variablen ohne Profil
  mit Namen und VictoriaMetrics lehnen Zustands-Entitäten als Ziel ab. Der
  **CSV-Export** schreibt den Zustand als Text in die Spalte
  `state` (nur roh, ohne Auflösung), sodass sich die Datei wieder einlesen
  lässt.

- **Darstellung je Zeitraum:** Die Verlaufsansicht bietet **Zeitstrahl**,
  **Anteile** (gestapelte Balken je Tag, Monat oder Jahr, in Prozent der Zeit),
  **Wechsel** (wie oft ein Zustand begonnen hat), **Heatmap** und **Donut**.
  Solange du nichts wählst, zeigt sie bis zur Woche den Zeitstrahl und ab dem
  Monat die Anteile. Deine Wahl bleibt beim Wechsel des Zeitraums erhalten, nur
  die Heatmap gibt es erst ab dem Monat und fällt davor auf diese Voreinstellung
  zurück. Ein Klick auf einen Balken springt in den Zeitraum darunter. Die Wahl
  wird nicht gespeichert, sie gilt nur für die offene Seite.
- **Heatmap:** Ein Raster aus Wochentag und Stunde. Jede Zelle zeigt, welchen
  Anteil der Zeit die Entität in einem Zustand war — je dunkler, desto öfter.
  Die Legende wählt hier genau einen Zustand statt Zustände auszublenden
  („nicht verfügbar“ lässt sich nicht wählen). Ohne Wahl wird der Zustand
  gezeichnet, dessen Anteil im Lauf der Woche am meisten schwankt, nicht der
  häufigste. Blasse Zellen beruhen auf weniger als drei Beobachtungen.
- **Donut:** Die Anteile des gewählten Zeitraums (bei gezoomtem Ausschnitt nur
  dessen) als Ring, in jedem Zeitraum. Ausgeblendete Zustände fehlen, die
  Anteile verteilen sich auf die übrigen.
- **Markierte Werte:** Die Option **Markierte Werte** (Optionen-Menü) legt zur
  Löschung markierte Abschnitte als Bänder mit Warnrand hinter den Zeitstrahl,
  siehe [Markierte Werte sehen](#markierte-werte-sehen). Bei Anteilen und
  Wechsel gibt es sie nicht. Sie steht nur auf der Entitätsseite, nicht im
  Chart-Editor oder auf Kacheln.

Ab dem Zeitraum „Monat“ kommen die Anteile aus vorberechneten Auswertungen,
bis zur Woche aus den gespeicherten Wechseln.

Der **Zeitstrahl** lässt sich auch über lange Zeiträume wählen. Liegen im
sichtbaren Ausschnitt mehr Abschnitte, als der Chart Bildpunkte breit ist,
wären die meisten schmaler als ein Bildpunkt. Dann zeichnet er statt einzelner
Bänder eine **Spalte je Bildpunkt**, nach den Anteilen der Zustände geschichtet;
ein Zustand ab 1 % bleibt sichtbar. Über einer Spalte nennt der Tooltip
Zeitspanne, Anteile und Zahl der Beginne. Beim Hineinzoomen werden die Spalten
feiner, bis wieder die einzelnen Abschnitte zu sehen sind; der Hinweis unter
dem Chart sagt, was gerade gilt. Bei sehr vielen Wechseln greift in Jahr und
Dekade die allgemeine Obergrenze für Rohwerte. Dann rechnet der Server die
Spalten aus den Stunden-Auswertungen vor: feiner als eine Stunde sind sie nicht,
und Zoomen macht sie nur breiter.

#### Zustände in Charts und auf Dashboards

- **Chart-Editor:** Zustands-Entitäten lassen sich wie andere Entitäten
  hinzufügen, aber **nur mit anderen Zustands-Entitäten** im selben Chart —
  auch nicht mit Schaltern. Fügt man sie neben Zahlen- oder Schalter-Entitäten
  hinzu, werden die Zustände mit einem Hinweis wieder entfernt. Der
  **Diagrammtyp** bietet dann Zeitstrahl, Anteile, Wechsel, Heatmap und Donut:
  - **Zeitstrahl:** eine Zeile je Entität in einem gemeinsamen Zeitstrahl. Hat
    eine Zeile mehr Abschnitte, als der Chart Bildpunkte breit ist, zeichnen
    alle Zeilen je Bildpunkt eine Spalte mit den Anteilen der Zustände (siehe
    oben); der Tooltip nennt dann Zeitspanne, Anteile und Beginne.
  - **Anteile** und **Wechsel:** je Zustands-Entität ein eigenes Diagramm.
  - **Heatmap:** je Zustands-Entität ein Raster aus Wochentag und Stunde, ab
    dem Zeitraum „Monat“. Bei mehreren Entitäten steht „Name · Zustand“ über
    jedem Raster und die Farbskala entfällt. Ein Klick auf einen Zustand in der
    Legende wählt ihn für diese Entität; er wird mit dem Chart gespeichert. In
    kürzeren Zeiträumen gilt die Voreinstellung, der Wunsch bleibt erhalten.
  - **Donut:** je Zustands-Entität ein Donut mit den Anteilen der Zustände;
    der Name steht nur bei mehreren Entitäten darüber.
  - Ohne ausdrückliche Wahl gilt dieselbe Voreinstellung wie in der
    Verlaufsansicht (bis Woche Zeitstrahl, ab Monat Anteile).
  - Der Legenden-Stil (Chips oder Tabelle) ist immer wählbar; die Tabelle
    nennt Entität, Zustand, Dauer, Anteil und Wechsel. Der **CSV-Export** des
    Editors enthält die angezeigten Zustandsnamen.
- **Chart-Kacheln** im Dashboard verhalten sich wie der Editor; auch dort
  fallen Zustände heraus, wenn sie mit anderen Serien gemischt sind. Ein
  Zeitstrahl verdichtet sich auch auf der Kachel zu Spalten, wenn er für ihre
  Breite zu viele Abschnitte hat. Eine Heatmap-Kachel zeigt das Raster kompakt und fällt in Zeiträumen unter dem
  Monat auf die Voreinstellung zurück.
- **Werte-Kachel einer Zustands-Entität:** zeigt den aktuellen Zustand mit
  Farbfeld und „seit …“. Eine 1×1-Kachel zeigt dazu die letzten 24 Stunden
  als Streifen, ab zwei Spalten die Anteile der letzten 7 Tage — wahlweise
  als **Donut** über den Zeitraum der Kachel. Kennzahlen (Durchschnitt, Min/
  Max …), Sparkline, Nachkommastellen und die Veraltet-Markierung gibt es bei
  Zuständen nicht; ein seit Tagen unveränderter Zustand gilt nicht als veraltet.
- **Tabellen** und Vergleichstabellen unterstützen Zustände noch nicht.

#### Hinweise bei verworfenen Werten

Werden Werte verworfen, weil der Typ nicht passt (Zahl statt Text oder
umgekehrt) oder eine Entität mehr als 50 Zustände liefert, erscheint im
**Meldungs-Center** (Glocke in der Kopfzeile) eine Meldung; sie verschwindet sieben Tage nach dem letzten
Vorkommen. Mit der passenden Integration erscheint sie zusätzlich als
Reparatur in Home Assistant.

### Wie Mittelwerte entstehen

Bei Messwerten (Temperatur, Leistung, Feuchte …) zählt jeder Wert so lange, wie er
galt, nicht wie oft er gemeldet wurde. So rechnet auch Home Assistant.

**Beispiel:** Eine Wärmepumpe meldet um 15:00 Uhr 422 W und um 15:05 Uhr 0 W.
Das Stundenmittel ist rund 35 W, denn sie lief nur fünf Minuten. Nach Anzahl der
Meldungen wären es 211 W.

- **Stille:** Meldet der Sensor nichts, gilt der letzte Wert weiter. Auch eine
  Stunde ohne Meldung hat deshalb einen Wert.
- **Ausfall:** Ist die Entität in Home Assistant nicht verfügbar, zählt diese
  Zeit nicht mit. Dafür muss die Integration Ausfälle melden. Solange sie das
  nicht tut, und für alle Werte von davor, gilt ein Wert höchstens 12 Stunden
  weiter, der Wert 0 höchstens 24 Stunden.
- **Min und Max** kommen nur aus Werten, die im Zeitraum gemeldet wurden. Der
  Wert von gestern Abend ist also nicht der Höchstwert von heute. Das Mittel
  kann deshalb auch einmal über dem Maximum liegen. Nur wenn im ganzen Zeitraum
  nichts gemeldet wurde, steht dort der weiter geltende Wert.

Zähler, Schalter und Zustände sind davon nicht betroffen.

**Nach dem Update** rechnet Zeitarchiv ältere Monate im Hintergrund neu, einen
Sensor alle 30 Sekunden. Solange steht „Mittelwerte nachrechnen“ in der
Kopfleiste, und ältere Mittelwerte können sich ändern, vor allem bei Geräten,
die oft ein- und ausschalten. Die gespeicherten Rohwerte bleiben unverändert.
Monate, deren Rohwerte es nicht mehr gibt, behalten ihre bisherigen Werte.
Werte, die vor dem Update schon durch Auflösung oder Verdichten zusammengefasst
wurden, behalten ihr Mittel innerhalb des Zeitfensters.

### In einen Ausschnitt hineinzoomen

Wenn ein Zeitraum viele Messwerte enthält — Rohwerte eines häufig meldenden
Sensors etwa —, liegen die Punkte dichter, als der Bildschirm sie
auseinanderhalten kann. Dann lässt sich ein Ausschnitt vergrößern:

- **Am Rechner:** **Strg** gedrückt halten und das Mausrad drehen. Das Rad
  allein scrollt weiter die Seite, es passiert also nichts versehentlich. Mit
  gedrückter Strg-Taste ziehen verschiebt den Ausschnitt.
- **Einen Ausschnitt direkt aufziehen:** **Umschalt** gedrückt halten und mit der
  Maus über den gewünschten Zeitraum ziehen. Beim Loslassen zeigt das Diagramm
  genau diesen Ausschnitt.
- **Mit den Knöpfen** am oberen Rand des Diagramms: **+** halbiert den Ausschnitt,
  **−** verdoppelt ihn, der dritte Knopf zeigt wieder alles.
- **Am Trackpad und auf dem Telefon:** mit zwei Fingern auseinander- bzw.
  zusammenziehen. Ein Wisch mit einem Finger scrollt wie überall sonst die
  Seite.

Ist ein Ausschnitt aktiv, zeigt der Knopf **Ausschnitt** neben den Zoom-Knöpfen
dessen Zeitspanne (z. B. "14:20 – 16:05"); ein Klick darauf zeigt wieder den
ganzen Zeitraum. Der Ausschnitt ist bewusst flüchtig: er wird nicht
gespeichert, und ein Wechsel des Zeitraums oder eine Änderung im
Optionen-Menü stellt die volle Ansicht wieder her.

Unter dem Diagramm steht immer eine Zeile, die sagt, woran man ist: wie viele
Datenpunkte gerade gezeichnet sind und ob sich davon ein Ausschnitt vergrößern
lässt.

Angeboten wird das nur, wo es etwas aufzudecken gibt — bei wenigen Punkten
(etwa zwölf Monatsbalken im Jahr) bleibt der Knopf grau. Beim **Zeitstrahl**
gibt es ihn dagegen immer: Schaltvorgänge von wenigen Minuten sind in einer
Monatsansicht schmaler als ein Bildpunkt und werden erst beim Hineinzoomen
sichtbar.

### Markierte Werte sehen

Wer auf der Bereinigungsseite Werte „löscht", markiert sie zunächst nur — weg
sind sie erst nach dem endgültigen Bereinigen unter **Housekeeping →
Speicherplatz → Endgültige Bereinigung**. Bis dahin verschwinden sie zwar aus
dem Verlauf, sind aber noch da.

**Markierte Werte** (Optionen-Menü) zeigt, wo: die betroffenen Zeitabschnitte
werden im Diagramm hinterlegt. Aufeinanderfolgende Markierungen bilden dabei
ein zusammenhängendes Feld, weit auseinanderliegende bleiben getrennt. So
lässt sich vor dem endgültigen Löschen noch einmal ansehen, ob wirklich nur
die gemeinten Stellen erwischt wurden. Die Einstellung gilt pro Entität und
ist standardmäßig aus.

Gibt es im gezeigten Zeitraum Markierungen, erscheint ein Knopf mit ihrer
Anzahl in der Werkzeugleiste. Er führt wahlweise zur Bereinigungsseite (dort
lassen sich einzelne Markierungen zurücknehmen) oder direkt zur Vorschau
„Rückgängig", die zeigt, was die zuletzt markierte Löschung wiederherstellen
würde.

Beides sind Verweise, keine Aktionen — mit Absicht: die zuletzt markierte
Löschung kann sehr viel mehr Werte umfassen, als der Knopf anzeigt (er zählt
nur den gerade gezeigten Zeitraum), und sie kann vollständig außerhalb davon
liegen. Die Vorschau zeigt die betroffenen Zeilen mit Anzahl, bevor irgendetwas
passiert.

In der Tabelle unter **Housekeeping → Speicherplatz → Endgültige
Bereinigung** führt jeder Entitätsname direkt hierher, mit bereits
eingeschalteter Anzeige.

### Vergleich

Über das Optionen-Menü lässt sich die aktuelle Ansicht mit der Vorperiode
oder dem Vorjahr überlagern. Die Beschriftung passt sich automatisch an den
gewählten Zeitraum an (z. B. "Vortag" bei Tagesansicht, "Vorjahrestag" beim
Jahresvergleich einer Tagesansicht) und erscheint direkt im Button, sodass
die aktive Vergleichsoption ohne Menüaufruf erkennbar bleibt.

Bei den Zeiträumen **Jahr** und **Dekade** gibt es nur die Vorperiode: bei
"Jahr" ist sie das Vorjahr, ein zweiter Eintrag hieße dort genauso; bei
"Dekade" würde ein Vorjahresvergleich das Jahrzehnt nur um ein Jahr
verschieben und sich damit fast vollständig mit dem gezeigten überschneiden.

### Kennzahlen und Legende

Aktuell/Min/Max/Ø/Σ (Durchschnitt/Summe) des angezeigten Zeitraums lassen
sich wahlweise direkt einblenden — als kompakte Chips oder als kleine Tabelle
(einstellbar über den Legenden-Stil). Beide Darstellungen sind anklickbar,
um einzelne Reihen ein- oder auszublenden, ohne den Zeitraum zu verlassen.

Bei vielen Reihen in einem Chart zeigt ein **Doppelklick** (oder Strg/⌘-Klick)
auf einen Legendeneintrag nur diese Reihe, auf dem Handy ein langes Drücken.
Dasselbe noch einmal zeigt wieder alle. Reihen, die nicht in der Legende
stehen („In Legende“ aus), bleiben dabei sichtbar.

### Ansicht sichern

**Als Chart speichern** (Optionen-Menü) legt die aktuelle Ansicht —
inklusive aller gewählten Optionen und ggf. bereits hinzugefügter weiterer
Entitäten — als eigenständiges Chart ab, das sich danach wie jedes andere
Chart bearbeiten und auf ein Dashboard anheften lässt. Zeigt die Seite gerade
eine vergangene Periode (etwa das Jahr 2025), zeigt auch das Chart diese
Periode. Die Seite der Entität selbst öffnet weiterhin mit der laufenden
Periode.

### Gespeicherte Optionen

Alle Optionen im Optionen-Menü (Rollierend, Rohwerte, Markierte Werte,
Diagrammtyp, Punkte anzeigen, Werte anzeigen, Dynamische Y-Achse,
Durchschnittslinie, Legenden-Statistik und -Kennzahlen, Legenden-Stil)
werden **pro Entität**
dauerhaft gespeichert und beim nächsten Aufruf automatisch wieder
angewendet. Die Startwerte für neu geöffnete Entitäten lassen sich unter
**Einstellungen → Darstellung** ändern; "Optionen auf Standard
zurücksetzen" (im Optionen-Menü der Entität) wirft nur diese eine Entität
wieder auf diese Startwerte zurück. Nicht dazu gehört der gezoomte
Ausschnitt: er beschreibt keine Eigenschaft der Entität, sondern nur den
gerade betrachteten Bildausschnitt, und gilt deshalb nur bis zur nächsten
Änderung.

## Charts

Die Chart-Übersicht listet alle gespeicherten Charts als Kacheln mit Suche,
Sortierung und Favoriten-Schalter (siehe
[Übersichten durchsuchen und sortieren](#übersichten-durchsuchen-und-sortieren)).
Jede Kachel nennt den Diagrammtyp, die Anzahl der Entitäten und den Zeitraum.
Enthält ein Chart Linien- und Balkenreihen zugleich — etwa eine Temperatur
neben einem Zähler —, werden beide Typen genannt.

Eigener Editor, erreichbar über **Charts** → neues Chart oder Bearbeiten
eines bestehenden (Kachelmenü ⋮).

### Entitäten und Darstellung

- Entitäten kommen über das Suchfeld dazu: die Trefferliste zeigt Favoriten
  zuerst und lässt sich mit Chips nach **Typ** und **Einheit** eingrenzen.
  Ist schon etwas gewählt, stehen Treffer mit passender Einheit oben
  („Passt zu vorhandener Achse"). Unter **Ausgewählt** lassen sich die
  gewählten Entitäten umbenennen, umsortieren, ausblenden und mit ✕
  entfernen. Ein Klick auf den
  Farbpunkt öffnet die Farbwahl: „Auto“ (Palette nach Reihenfolge), eine der
  acht Palettenfarben oder eine eigene Farbe. Die Farbe gilt im Chart und in
  den Dashboard-Kacheln dazu; Palettenfarben passen sich dem Theme an,
  eigene Farben bleiben gleich.
- Ein Chart nimmt bis zu 50 Entitäten auf. Große Charts laden in Teilen; fällt
  einer aus, bleibt der Rest stehen und die fehlenden Serien lassen sich
  nachladen. Bei zu vielen Rohwerten fehlen nur die dichtesten Serien. Ab neun
  Serien zeigt der Tooltip nur den Bereich unter dem Zeiger (ein Klick auf eine
  freie Stelle nennt alle Werte), Linien mit wiederholter Farbe sind gestrichelt.
- Entitäten überlagern; unterschiedliche Einheiten erhalten
  automatisch getrennte Y-Achsen, sodass z. B. Temperatur und Luftfeuchte
  in einem Chart sinnvoll lesbar bleiben.
- **Darstellung je Serie:** Jede Zähler- oder Messwert-Zeile unter
  **Ausgewählt** hat ein Feld „Darstellung“ mit **Auto**, **Balken**,
  **Linie** und **Fläche** (eine kräftiger gefüllte Linie, auch wenn die Option
  „Fläche“ des Charts aus ist). „Auto“ richtet sich nach dem Entitätstyp (Zähler als Balken,
  Messwerte als Linie) und nennt in Klammern, was daraus wird. So lassen sich
  Balken und Linien in einem Chart mischen, etwa ein Messwert als Balken oder
  ein Zähler als Linie. Schalter bleiben Balken, Zustands-Entitäten haben ihren
  Zeitstrahl; der **Zeitstrahl** (siehe unten) ist eine bewusste Wahl. Bei einer
  Linie, die sich ihre Achse mit einer anderen Serie gleicher Einheit teilen
  würde, bietet die Zeile außerdem **Eigene Achse**: Die Skala richtet sich dann
  nur nach dieser Linie.
- Punkte an/aus, Rohwerte, dynamische Y-Achse, Werte anzeigen,
  Durchschnittslinie, Nachkommastellen, Legenden-Statistik — dieselben
  Optionen wie in der Verlaufsansicht einer einzelnen Entität, hier aber je
  Chart konfiguriert statt je Entität; Nachkommastellen gilt dabei
  einheitlich für alle Entitäten des Charts.
- **Fläche** (nur hier, nicht in der Verlaufsansicht einer einzelnen
  Entität) füllt die Fläche unter Linien-Serien dezent ein — Standard an,
  entspricht damit dem bisherigen Aussehen der Dashboard-Kachel.
- **Durchschnittslinie: Flach/Gleitend** (nur hier, in der Verlaufsansicht
  gibt es nur die flache Linie) — direkt unter "Durchschnittslinie"
  verschachtelt. „Flach" ist die bisherige waagerechte Linie beim
  Gesamtdurchschnitt, „Gleitend" zeichnet stattdessen eine Trendkurve über
  Linien-Serien, die kurzfristiges Rauschen glättet (z. B. Wetterdaten über
  ein Jahr) — die rohe Kurve bleibt dabei sichtbar, nur dezenter. Nur für
  Linien-Serien; bei Balken-Serien (Zähler/Schalter) bleibt die Wahl ohne
  sichtbare Wirkung.
- **Gestapelt** (nur hier, ab zwei Balken-Serien im Chart): zeigt Balken-
  Serien derselben Einheit übereinandergestapelt statt nebeneinander —
  Zusammensetzung und Gesamtsumme in einem Blick, etwa der Tagesverbrauch
  mehrerer Verbraucher. Direkt darunter lässt sich zusätzlich auf **Anteile
  (%)** statt Absolutwerte umschalten; der Tooltip zeigt dabei weiterhin
  auch den ursprünglichen Wert in Klammern. Bei aktiver Stapelung stehen
  Vergleichen und Durchschnittslinie nicht zur Verfügung — eine gestapelte
  Serie beginnt nicht mehr bei 0, beides ließe sich dann nicht mehr sinnvoll
  einzeichnen.
- Bei ausschließlich Schalter-Entitäten (`switch`, `binary_sensor` u. Ä.)
  steht wie in der Verlaufsansicht ein **Zeitstrahl** zur Verfügung — hier
  als mehrzeilige Darstellung mit einer Zeile je Entität, sodass sich
  AN-Intervalle mehrerer Schalter direkt untereinander vergleichen lassen.
- **Anzeige je Schalter:** Jede Schalter-Zeile unter **Ausgewählt** hat ein Feld
  „Anzeige“ mit **Dauer**, **Anzahl** (der Einschaltungen) und **Anzahl, Dauer in der Legende**
  (Anzahl als Balken, Dauer als Ø und Σ in der Legende, ohne zweite Achse). Ohne eigene Wahl gilt der
  [Anzeigemodus](#anzeigemodus) der Entität; eine Wahl, die ihm entspricht, wird nicht
  gespeichert, das Chart folgt ihm weiter. Das Feld fehlt bei Donut, Zeitstrahl und Rohwerten.
  Balken und Linien eines Schalters zeigen sonst immer die Dauer (z. B. „2h 7m“).
- Für **Zustands-Entitäten** (Text statt Zahl) gibt es Zeitstrahl, Anteile,
  Wechsel und Donut; sie lassen sich nur mit anderen Zustands-Entitäten
  kombinieren, siehe [Zustände](#zustände).
- Das Optionen-Menü zeigt nur, was beim gewählten Diagrammtyp etwas bewirkt. Es fehlen
  im Zeitstrahl „Punkte“, „Fläche“ und „Linienstil“, im Donut von Zustands-Entitäten
  „Aggregation“, bei Balken „Dynamische Y-Achse“ und bei Dauern „Nachkommastellen“ (sie
  zeigen immer Stunden und Minuten). „Ausrichtung“ gibt es erst ab zwei Entitäten;
  „Rollierend“ und „Dynamische Y-Achse“ entfallen in der horizontalen Ansicht. Steht die
  Legende auf „Aus“, sind „Statistik in Legende“ und „Legendengröße“ ausgeblendet.

### Donut statt Zeitverlauf

Über **Diagrammtyp** lässt sich ein Chart statt als Zeitverlauf als
Donut zeigen — ein Anteil je Entität statt einer Zeitachse, etwa um den
Verbrauchsanteil mehrerer Geräte an einem Gesamtwert zu vergleichen.
Der Donut steht erst ab zwei Entitäten zur Wahl; mit nur einem Wert wäre er ein
voller Ring ohne Aussage. Zwei Ausnahmen:

- **Zustands-Entitäten** funktionieren weiter mit einer Entität.
- Bei einer einzelnen **An/Aus-Entität** teilt der Donut den Zeitraum in „An“ und
  „Aus“ auf, auch in Kacheln und in der Lovelace-Karte. „Aggregation“ entfällt dort.

In der Mitte des Rings steht ein Wert: in Ruhe die Summe (bei An/Aus die
Einschaltdauer, bei Zustands-Entitäten der größte Zustand), beim Überfahren einer Scheibe
deren Wert. Die Summe steht nur, wenn sie etwas bedeutet, also bei der Aggregation
„Summe“ und gleicher Einheit aller Entitäten. In Kacheln und in der Lovelace-Karte
erscheint der Wert nur, wenn genug Platz ist.
**Aggregation** bestimmt dabei, welcher Wert je Entität die Größe ihres
Anteils bildet: Summe, Durchschnitt oder Letzter Wert. Im Donut-Modus
entfallen Auflösung, Rohwerte, Zeitstrahl, Punkte, Fläche, Gestapelt,
Ausrichtung, Dynamische Y-Achse und Durchschnittslinie — allesamt
Zeitachsen-/Balken-Konzepte ohne Entsprechung, sobald es keine Zeitachse
mehr gibt. **Rollierend** bleibt verfügbar: es bestimmt weiterhin, welches
Zeitfenster überhaupt abgefragt wird, nicht dessen Feinheit. Legenden-
Statistik, -Kennzahlen und -Stil sowie Nachkommastellen gelten unverändert
weiter.

### Zeitraum und Vergleich

Dieselbe Zeitraum-Leiste wie in der Verlaufsansicht (Stunde bis Dekade), mit
einem **Rollierend**-Schalter für ein rollierendes statt kalendarisches
Fenster (z. B. „letzte 24 Stunden" statt „heute").

**Ranking-Vergleich:** Bei Tag, Woche, Monat oder Jahr steht zusätzlich eine
Auflösung zur Verfügung, die den kompletten Zeitraum zu einem einzigen
Gesamtwert je Entität zusammenfasst — praktisch, um z. B. den
Tages-/Wochen-/Monats-/Jahresverbrauch mehrerer Verbraucher direkt
miteinander zu vergleichen. Jede Entität bekommt dabei eine eigene Kategorie
auf der Achse, mit **Ausrichtung** wahlweise vertikal oder horizontal
(horizontal liest sich bei vielen oder langen Entitätsnamen besser, da die
Namen dann ausgeschrieben statt gedreht/abgeschnitten stehen). Die
Ausrichtung-Wahl steht unabhängig von der gewählten Auflösung immer zur
Verfügung — **Horizontal** schaltet bei Bedarf selbst in diesen
Ranking-Vergleich (Auflösung „Voll"), **Vertikal** zurück auf
„Automatisch"; ein manueller Umweg über die Auflösung ist dafür nicht
nötig. **Vergleichen**,
**Rollierend**, **Dynamische Y-Achse** und **Gestapelt** sind bei dieser
Auflösung deaktiviert bzw. nicht anwählbar, da sie für einen Ranking-
Vergleich einzelner Gesamtwerte keine sinnvolle zusätzliche Aussage liefern
bzw. dem widersprechen würden (Gestapelt will alle Entitäten in EINER
Kategorie zusammenfassen, der Ranking-Vergleich gibt jeder ihre eigene).

**Vergleichen** stellt der aktuellen Periode die Vorperiode oder denselben
Zeitraum des Vorjahres gegenüber — wie in der Verlaufsansicht einer
einzelnen Entität. Nicht verfügbar bei aktiven Rohwerten, beim
Ranking-Vergleich oder bei aktiver Stapelung (siehe oben). Umgekehrt gilt
dasselbe: Rohwerte, Zeitstrahl, Donut, Gestapelt, Ausrichtung und
Auflösung „Voll" sind deaktiviert, solange Vergleichen aktiv ist —
Vergleichen hat Vorrang, statt beim Umschalten still im Hintergrund
abgeschaltet zu werden.

**Langzeit:** Beim Zeitraum **Jahr** mit genau einer Entität bietet
Vergleichen zusätzlich **Langzeit**. Dann liegt jedes Jahr als eigene Linie
über Januar bis Dezember: das laufende Jahr kräftig, ältere Jahre blasser,
dazu gestrichelt der Durchschnitt der Vorjahre (**Ø-Linie**, abschaltbar).
Das Feld **Jahre** (2, 5, 10 oder Alle) legt fest, wie viele Vorjahre
zusätzlich zum laufenden Jahr gezeigt werden; Jahre ohne Daten werden
ausgelassen. Unter dem Chart steht eine Tabelle Jahr × Monat mit Jahreswert
und Abweichung zum Durchschnitt, wahlweise als Werte oder als Abweichung je
Monat. Das laufende Jahr wird dabei mit dem Durchschnitt bis zum gleichen
Tag verglichen. Bei „Rollierend" gibt es Langzeit nicht.

**Klick öffnet den Zeitraum:** Ein Klick auf einen Balken öffnet die Entität in
genau diesem Zeitraum, vom Monatsdiagramm aus also den Tag. Bei einer Linie öffnet
er den Zeitraum eine Stufe feiner als der gezeigte, ein Wert der Vorperiode oder
des Vorjahres öffnet seinen eigenen.

- Mit Strg oder ⌘ öffnet der Klick einen neuen Tab.
- **Auf dem Handy** wählt Antippen den Zeitraum. Darunter steht je Entität eine
  Zeile mit ihrem Wert, sie ist der Link.
- Balken, für die es keinen passenden Zeitraum gibt (etwa 15 Minuten), öffnen den
  nächstgrößeren.
- Donut, Zeitstrahl, Heatmap und Diagramme mit Zuständen haben keinen solchen
  Klick, ebenso der gleitende Durchschnitt. Beim **Anpassen** ist er aus.

**Vergleich auf dem Dashboard:** Die Kachel eines Charts zeigt den mit ihm
gespeicherten Vergleich wie die Chart-Seite, ohne eigene Einstellung. Bei
Langzeit fehlt die Tabelle Jahr × Monat, und die Legende nennt nur das
laufende Jahr und den Durchschnitt, die übrigen Jahre als „+N Jahre“. Eine
1×1-Kachel zeichnet nur das laufende Jahr und den Durchschnitt.

### Unterschiede zur Verlaufsansicht einer einzelnen Entität

Ein Chart zeigt beim Ansehen immer die **aktuelle Periode**. Beim
**Anpassen** blättert man mit ‹ und › neben der Zeitraumanzeige wie auf der
Seite einer einzelnen Entität zu vergangenen Perioden; ein Klick auf die
Anzeige öffnet einen Kalender für einen gezielten Sprung. **Zurück zu jetzt**
oder ein erneuter Klick auf den gewählten Zeitraum führt zur laufenden
Periode zurück. Gespeichert wird die angezeigte Periode: ein Chart, das bei
2025 gespeichert wird, zeigt auch später 2025, beim Ansehen und auf dem
Dashboard. Ein Chart, das in der laufenden Periode gespeichert wird, zeigt
immer die jeweils aktuelle. Wer einen Vergleich wählt (etwa „Vorjahr“ oder
„Langzeit“), landet wieder in der laufenden Periode. Vergleiche beziehen sich auf die angezeigte
Periode. [Hineinzoomen](#in-einen-ausschnitt-hineinzoomen) geht beim
**Anpassen** und im Popup einer Dashboard-Kachel.

### Mehrere Bereiche

Ein Chart lässt sich in bis zu acht **Bereiche** teilen: eigene Zeichenflächen
untereinander mit gemeinsamer Zeitachse und gemeinsamem Zoom, etwa Temperatur
oben und Verbrauch darunter.

- **Anlegen:** beim Anpassen unter **Ausgewählt** mit **+ Bereich**. Jeder
  Bereich hat einen Titel, eine Höhe (Klein, Mittel, Groß) und eigene Y-Achsen.
- **Zuordnen:** den Griff einer Zeile auf einen Bereich ziehen oder das Feld
  **Bereich im Chart** nutzen. Leere Bereiche entfallen beim Speichern,
  **auflösen** legt die Serien in den Nachbarbereich.
- **Legende:** je Bereich eine Kopfzeile, zum Einklappen.
- **Zoom:** Mit der Maus lässt sich ein Ausschnitt hier auch ohne Strg
  verschieben.
- **Vergleichen:** Die frühere Periode steht blass neben den Balken, bei Linien
  gestrichelt. Die Gruppierung ist dabei „Automatisch“.
- **Anteile (%):** Jeder Bereich mit gestapelten Balken rechnet für sich auf
  100 %. In der Legende ausgeblendete Serien zählen nicht mit.
- **Werte anzeigen:** Zahlen stehen an den Balken, wenn in einem Bereich alle
  Platz haben, sonst an keinem. Hineinzoomen schafft Platz; Balken werden dabei
  nicht feiner.
- **Schwellen:** „Kurve einfärben“ färbt den ganzen Balken nach seinem Wert,
  gestapelte Balken behalten ihre Farbe.
- **Nicht zusammen mit Bereichen:** Langzeitvergleich, Vorjahr mit Laufsumme
  oder Soll, Horizontal, Auflösung „Voll“, Donut, Zeitstrahl und
  Zustandsansichten.
- Dashboard-Kacheln und die Lovelace-Karte zeigen alle Bereiche, aber ohne
  Zoom. Auf der Kachel öffnet ein Klick den Verlauf mit Zoom. Ist die Kachel
  zu niedrig, entfallen Bereiche von unten, und „+N Bereiche“ weist darauf hin.

### Reihenfolge, Namen und Sichtbarkeit

Mehrere Entitäten lassen sich per Ziehen oder über Pfeil-Buttons neu
anordnen — das bestimmt die Reihenfolge in Legende, Statistik-Anzeige und
Farbzuordnung. Dort lässt sich außerdem je Entität ein abweichender
Anzeigename nur für dieses Chart vergeben (wirkt in Legende, Statistik und
Tooltip) und die Reihe per Augen-Symbol dauerhaft ausblenden — anders als
das Ein-/Ausblenden per Klick auf die Legende (siehe
[Kennzahlen und Legende](#kennzahlen-und-legende)) wird das mit dem Chart
gespeichert, nicht nur für die aktuelle Ansicht gemerkt.

### CSV- und Bild-Export

**CSV** (neben „Anpassen") lädt die aktuell angezeigten Chart-Daten
herunter — im Zeitverlauf ein Zeitstempel-Raster mit einer Spalte je
Entität, im Donut eine Zeile je Entität mit dem tatsächlich gezeigten
Wert. Das kleine Symbol oben rechts im Chart selbst speichert stattdessen
einen PNG-Schnappschuss der aktuellen Ansicht. Beide Dateien tragen
denselben Namen aus Chart-Titel und Zeitraum, z. B.
„Haushaltsgeräte_September_2026_bis_10.09.2026" — ein laufender Zeitraum
(„heute"/„bis heute") wird dabei auf das tatsächliche Datum aufgelöst.
Nur hier verfügbar, nicht auf der Dashboard-Kachel oder in der
Verlaufsansicht einer einzelnen Entität.

### Was wird gespeichert — und was nicht

Entitäten samt Namen/Reihenfolge/Sichtbarkeit, Diagrammtyp (samt
Aggregation bei Donut), Zeitraum samt
Rollierend-Schalter, Auflösung (samt Ausrichtung beim Ranking-Vergleich),
dynamische Y-Achse, Werte anzeigen, Durchschnittslinie (samt Flach/Gleitend),
Nachkommastellen, Legenden-Statistik, Fläche, Gestapelt/Anteile (%) sowie
Zeitstrahl werden alle mit dem Chart gespeichert und
gelten dann auch für dessen Vorschau auf Dashboards. Ebenfalls gespeichert
werden eine angezeigte vergangene Periode und **Vergleichen** (samt Laufsumme
und Soll Entität bzw. Jahren und Ø-Linie bei Langzeit); die Dashboard-Kachel zeigt
den Vergleich mit (siehe unten). Auch **Punkte an/aus** und **Rohwerte**
werden gespeichert, ebenso eine ausdrücklich gewählte Anzeige je Schalter (Anzahl oder Beides).

Ein gespeichertes Chart zeigt beim Ansehen immer die aktuell verfügbaren
Daten, kein eingefrorener Schnappschuss zum Speicherzeitpunkt. Die geöffnete
Ansicht zeigt unter **Verwendet in** die Dashboards, auf denen das
gespeicherte Chart als Kachel liegt, und verlinkt direkt dorthin. Nirgends
mehr angepinnte Charts listet
[Housekeeping → Ungenutzte Elemente](#housekeeping).

## Tabellen

Die Tabellen-Übersicht listet alle gespeicherten Tabellen als Kacheln mit
Suche, Sortierung und Favoriten-Schalter (siehe
[Übersichten durchsuchen und sortieren](#übersichten-durchsuchen-und-sortieren));
jede Kachel nennt die Anzahl ihrer Zeilen und Spalten.

Eigener Editor, erreichbar über **Tabellen** → neue Tabelle oder Bearbeiten
einer bestehenden (Kachelmenü ⋮).

### Zeilen

Eine Zeile ist eine Größe: eine einzelne Entität, eine Gruppe mehrerer
Entitäten (wird zu einem Summenwert zusammengefasst), eine Formel (siehe
[Formeln](#formeln)), oder eine rein optische Trennlinie ohne eigene Daten.
Eine Trennlinie kann optional einen Abschnittsnamen als eigene Überschrift
zeigen — unabhängig je Trennlinie einstellbar, nicht global für alle. Mit
**+ Leerzeile** entsteht statt der Linie eine leere Zeile; der Editor nennt sie
„Leerzeile“. In einer getauschten Tabelle (Achsen tauschen) wird daraus eine
leere Spalte.

Jede Zeile lässt sich über ihr Menü **ausblenden**: sie verschwindet aus
Vorschau und Kachel, wird aber weiter mitberechnet — praktisch für eine
Hilfszeile, auf die nur eine Formel zugreifen soll, ohne selbst in der
Tabelle zu erscheinen. Ebenfalls im Zeilenmenü: **Fett** hebt einzelne
Zeilen hervor, unabhängig von der globalen Einstellung „Beschriftung fett"
unter [Darstellung](#darstellung-1) (die betrifft die gesamte
Beschriftungsspalte). Zeilenbeschriftungen sind auf 30 Zeichen begrenzt.

Zeilen lassen sich per Ziehen oder über Pfeil-Buttons neu anordnen sowie
über ihr Kärtchen duplizieren (⧉), inklusive aller Optionen; Formel-Zeilen
dabei mit automatisch mitkorrigierten Buchstaben-Referenzen.

### Spalten

Eine Spalte ist ein Zeitraum: frei benannt (z. B. „Heute", „Aug Vorjahr",
„2026"), mit einem Zeitraum-Typ (Stunde, Tag, Woche, Monat, Jahr oder
Dekade) und einem Versatz relativ zu heute (0 = aktuell, −1 = vorheriger,
usw.). So lässt sich z. B. derselbe Monat über zwölf aufeinanderfolgende
Jahre in zwölf Spalten nebeneinanderstellen. Die Beschriftung kann
Platzhalter wie `{jahr}`, `{monat}`, `{quartal}` oder `{woche}` enthalten
(auch englisch: `{year}`, `{month}`, `{quarter}`, `{week}` — beide Schreibweisen
funktionieren in jeder Sprache, die Einfüge-Hilfe nutzt die der Oberfläche).
`{wochentag}` (Montag) und `{wochentag_kurz}` (Mo), englisch `{weekday}` und
`{weekday_short}`, nennen den Wochentag des Spaltenbeginns — z. B.
`{wochentag_kurz} {tag}.{monat_nr}.` für „Mo 12.10.“. Alle Platzhalter lösen sich automatisch auf den jeweiligen Zeitraum der Spalte
auf (Einfüge-Hilfe direkt im Beschriftungsfeld, mit Live-Vorschau des
aufgelösten Werts). Maßgeblich ist die Zeitzone der App (Option `timezone`),
nicht die des Browsers — auch auf Reisen zeigt `{jahr}` also das Jahr des
Zeitraums, den die Tabelle tatsächlich abfragt.

**Vorjahresvergleich** setzt den Versatz einer Spalte automatisch auf
denselben Zeitraum ein Jahr zuvor (schaltjahrsicher) — verschiebt dabei
immer exakt ein Jahr, bei Zeitraum-Typ „Dekade" also nicht sinnvoll
einsetzbar. Steht neben einer vergangenen Spalte (Vortag, Vormonat, Vorjahr
…) eine Spalte mit Versatz 0 desselben Zeitraum-Typs, vergleicht die
vergangene Spalte automatisch nur den bislang vergangenen Teil ihres
Zeitraums („Gleicher Zeitpunkt"-Vergleich) — ein noch laufender Tag wird so
fair gegen „Vortag bis zur aktuellen Uhrzeit" statt gegen den kompletten
Vortag verglichen.

Wie Zeilen tragen auch Spalten ein Kürzel zur eindeutigen Bezeichnung beim
Reden über die Tabelle ("Spalte 3") — bei Zeilen ein Buchstabe (zugleich die
Formel-Referenz, siehe [Formeln](#formeln)), bei Spalten eine Zahl (rein
zur Anzeige, ohne Funktion in Formeln).

Wie Zeilen lässt sich auch eine Spalte über ihr Menü **ausblenden** — sie
bleibt weiterhin berechnet, etwa damit eine ausgeblendete Vorjahres-Spalte
ihre prozentuale Abweichung trotzdem an einer sichtbaren Spalte anzeigen
kann (siehe „Vergleich" unter [Darstellung](#darstellung-1)).
**Mehrstufige Kopfzeile:** Spalten mit derselben, nicht leeren
Gruppen-Beschriftung (z. B. „2025" über mehreren Monatsspalten) bekommen
automatisch eine gemeinsame, übergreifende Kopfzeile darüber. Spalten
lassen sich wie Zeilen duplizieren (⧉).

### Zeitbezug

Über den Spalten legt **Zeitbezug** fest, wovon die Tabelle zählt:

- **Relativ zu heute** (Vorgabe): Die Versätze zählen von heute zurück.
- **Kalenderjahr:** Die Tabelle gehört zu einem Jahr. Vorgabe ist das laufende
  Jahr, es rückt am 1. Januar weiter; mit ‹ › lässt sich ein bestimmtes Jahr
  festlegen.
  - Spalten vom Typ Monat mit Versatz −11 … 0 sind Januar bis Dezember
    (Versatz 0 = Dezember), bei Quartalen −3 … 0 entsprechend Q1 bis Q4. Was
    noch nicht begonnen hat, bleibt leer.
  - Diese Spalten gelten nicht als Vergleichsspalten. Ein Vorjahresvergleich
    gehört zur Spalte mit demselben Versatz (März zum März des Vorjahres).
  - Stunden-, Tages- und Wochenspalten zählen beim laufenden Jahr wie gewohnt
    von heute, bei einem vergangenen Jahr vom 31.12. zurück.

**12 Monatsspalten anlegen** fügt Januar bis Dezember in einem Schritt hinzu und
stellt eine relative Tabelle dabei auf das laufende Jahr um. Die Ecke oben links
nennt das angezeigte Jahr. Beim Ansehen lässt sich mit ‹ › durch die Jahre
blättern, gespeichert wird das nicht.

Auf einem Dashboard und in der Lovelace-Karte folgt „Laufendes Jahr“ einer
Datumswahl in ein früheres Jahr, ein fest gewähltes Jahr bleibt stehen.

### Aggregation und Formatierung

- **Aggregation je Zeile:** Automatisch (bei Zählern die Summe, sonst der
  Durchschnitt), Ø Durchschnitt, Min, Max oder Σ Summe. Min/Max nutzen dabei
  die echten Extremwerte der zugrunde liegenden Rohdaten, nicht den
  Durchschnitt der kleinsten verfügbaren Zeitscheibe. Bei Messwerten
  (`state_class: measurement`) addiert „Σ Summe“ in Wochen- und Monatsspalten
  die Stundenwerte, nicht die Tageswerte; ein Wert, der als 24 Stundenwerte
  pro Tag gespeichert ist, zählt dann 24-mal. Für Tageswerte gilt: nur einen
  Punkt pro Tag speichern oder „Aktueller Wert“ nehmen.
  - **Σ Einschaltungen** steht nur bei Zeilen mit einem Schalter zur Wahl: Sie zählt, wie oft
    er im Zeitraum eingeschaltet wurde (Einheit „Einschaltungen“, ganze Zahlen). Ist die Anzahl
    für einen Zeitraum noch nicht erfasst (siehe [Anzeigemodus](#anzeigemodus)), bleibt die Zelle
    leer.
- **Anzeige je Zeile** (Zeilen-Menü „Optionen“, für Entitäts-, Gruppen- und Formelzeilen mit der
  Einheit h): „Automatisch“ oder **Dauer (TT hh:mm)**. Letzteres zeigt Stunden als Tage, Stunden
  und Minuten, z. B. „01 02:30“. Es ändert nur die Anzeige; Werte und Summen bleiben in Stunden.
- **Nachkommastellen je Spalte:** Automatisch oder fest 0–3.
- **% Anteil** (Zeilen-Menü „Optionen"): zeigt statt des absoluten Werts den
  prozentualen Anteil an der Summe aller Entität-/Gruppen-Zeilen derselben
  Spalte seit der letzten Trennlinie.
- **Bei 0 ausblenden** (Zeilen-Menü „Optionen"): blendet eine Entität-/
  Gruppen-Zeile automatisch aus, sobald sie in allen sichtbaren Spalten
  entweder keinen Wert oder 0 hat — etwa ein stillgelegtes Gerät, ohne sie
  manuell aus- und wieder einblenden zu müssen.
- **Summenzeile** (eigener Zeilentyp): Summe oder Durchschnitt aller
  Entität-/Gruppen-Zeilen seit der letzten Trennlinie, aktualisiert sich
  automatisch, wenn darüber Zeilen hinzukommen oder wegfallen.
- **Farbskala** (Spalten-Option): färbt die Zellen einer Spalte nach ihrem
  Wert relativ zu den anderen Entität-/Gruppen-Zeilen im selben Abschnitt
  derselben Spalte ein — heller bei niedrigen, kräftiger bei hohen Werten.
  Formel-, Summen- und Trennzeilen werden dabei weder eingefärbt noch für
  die Skala berücksichtigt.

### Formeln

Formel-Zeilen referenzieren andere Zeilen über ihr Buchstaben-Kürzel (A, B,
C …), z. B. `A / B * 100`. Referenzierbar sind dabei nur Zeilen *oberhalb*
der Formel-Zeile. Beim Umsortieren von Zeilen (Ziehen oder Pfeil-Buttons)
werden die Buchstaben-Referenzen in bestehenden Formeln automatisch
mitkorrigiert, sodass eine Formel weiterhin dieselbe fachliche Zeile
referenziert wie vor dem Verschieben — nicht einfach dieselbe Position.

Unterstützt werden `+ − * /`, Klammern, Zeilen-Buchstaben und Zahlen-
Literale (Komma oder Punkt als Dezimaltrennzeichen, z. B. `A * 3,5`) — keine
Funktionen wie Runden oder Beträge. Eine Formel-Zeile übernimmt, sofern
nicht eigens im dafür vorgesehenen Feld angegeben, automatisch die Einheit
der ersten referenzierten Zeile. Über ihr Zeilenmenü lässt sich eine
Formel-Zeile zusätzlich optisch **hervorheben** — unabhängig vom generellen
„Fett" (siehe [Zeilen](#zeilen)).

### Darstellung

Rein optische Einstellungen, wirken sich nie auf die berechneten Werte aus:

- **Hervorhebung:** Zebra-Streifen, erste Spalte hervorheben, Header
  hervorheben, Beschriftung fett.
- **Vergleich:** Vergleichsspalten (Vortag, Vormonat, Vorjahr …) optisch
  absetzen, prozentuale Abweichung zur zugehörigen Vergleichsspalte
  anzeigen. Beides ist nur wählbar, solange die Tabelle eine Spalte mit
  Versatz oder Vorjahresvergleich hat.
- **Summenspalte:** Eine zusätzliche Spalte (links oder rechts der
  Zeiträume, Beschriftung frei wählbar) zeigt je Zeile die Summe über die
  Zeiträume. In jeder Spaltenkarte steht „In Summe einrechnen“, so lässt
  sich z. B. bei 8 Tagen der älteste herausnehmen. Ausgeblendete Spalten
  zählen nie mit. Summiert werden Zähler und Schalter sowie Zeilen mit
  Aggregation „Σ Summe“; Durchschnitt, Minimum, Maximum und Zustände zeigen
  „–“. Formelzeilen rechnen ihre Formel noch einmal auf den Summen, ein
  Quotient wie „A / B“ ergibt also ΣA ÷ ΣB. Überschneiden sich einbezogene
  Spalten zeitlich (z. B. Woche und Tag), warnt die Kopfzelle, weil dann
  doppelt gezählt wird. Die Spalte erscheint auch in Dashboard-Kacheln und
  im CSV-Export.
- **Zahlen / Einheiten:** Einheiten ein-/ausblenden, in einer festen Spalte
  ausrichten oder kleiner darstellen (nur bei eingeblendeten Einheiten), Dezimaltrennzeichen spaltenweise
  ausrichten, fehlende Werte als „Keine Daten“ statt als Gedankenstrich
  ausschreiben.
- **Layout:** Rahmen (horizontal/Gitter/ohne), Dichte (komfortabel/
  kompakt), Header-/Werte-Ausrichtung (linksbündig/zentriert/rechtsbündig,
  Vorgabe jeweils rechtsbündig), alle Werte-Spalten gleich breit
  ("Spalten gleichmäßig", die Beschriftungsspalte bleibt davon unberührt).
  **Erste Spalte fixieren** und **Header fixieren** halten Beschriftungsspalte
  bzw. Kopfzeile beim Scrollen sichtbar — Header fixieren begrenzt die
  Vorschau/Kachel dafür auf eine feste Höhe mit eigenem Scrollbalken.
  Spaltenbreiten lassen sich per Ziehgriff am rechten Rand jeder Kopfzelle
  anpassen (Doppelklick setzt eine Spalte auf automatische Breite zurück);
  ohne manuelle Breite richtet sich jede Spalte nach ihrem Inhalt.

Der Button **CSV** exportiert die aktuell sichtbaren Zeilen/Spalten (inkl.
% Anteil-/Einheiten-Einstellungen) als Semikolon-getrennte Datei.

**Klick auf einen Wert** öffnet die Entität im Zeitraum der Spalte, auch in der
getauschten Tabelle. Eine Quartalsspalte öffnet das Jahr. Keinen Link haben
Gruppen, Anteile (%), Formeln und Summen, und beim **Anpassen** ist er aus. Auf
Dashboard-Kacheln und in der Lovelace-Karte sind die Werte ebenfalls keine Links;
im Popup einer Tabellen-Kachel schon.

Gespeicherte Tabellen zeigen beim Ansehen immer aktuelle Werte — wie
Charts, kein eingefrorener Schnappschuss zum Speicherzeitpunkt.
Unter **Verwendet in** sind die Dashboards, auf denen die Tabelle als Kachel
liegt, direkt erreichbar. Nirgends mehr angepinnte Tabellen listet
[Housekeeping → Ungenutzte Elemente](#housekeeping).

## Statistik

Zeigt Entitätenzahl, Datensätze, Speicherbedarf und Wachstum über die Zeit,
sowie Aufschlüsselungen nach Typ, Auflösung und Aufbewahrung. Ein interner
Planer erfasst unabhängig von Seitenaufrufen höchstens stündlich einen
realen Bestandsschnappschuss, sodass die Wachstumsansicht auch ohne
regelmäßigen Besuch der Seite aussagekräftig bleibt.

Die Kachelreihe oben nennt neben dem Bestand auch den **Zuwachs**: „Neue
Datensätze" zählt die letzten 24 Stunden, „Ø/Stunde" und „Ø/Tag" geben
dieselbe Messung als Durchschnitt über 24 Stunden bzw. sieben Tage. „Neue
Datensätze" und „Ø/Tag" tragen dieselbe Einheit — liegt der eine deutlich
unter dem anderen, war der letzte Tag ruhiger als die Woche davor (oder
umgekehrt). Alle drei stammen aus denselben Bestandsschnappschüssen, es gibt
also kein eigenes Ereignisprotokoll dafür; solange weniger als 24 Stunden
Verlauf vorliegen, steht dort ein Strich.

Alle Tabellen lassen sich durch Anklicken ihrer Spaltenüberschriften wie die
Entitätenliste sortieren. Das Wachstumsdiagramm passt seine beiden Y-Achsen
dynamisch an den jeweils sichtbaren Wertebereich an.

In der Speichernutzung führt **Index** zu einer Detailseite. Sie schlüsselt
auf, welche SQLite-Tabellen Entitätsmetadaten, Schreibsicherheit und
Bereinigung, Charts/Tabellen/Dashboards, Statistikverläufe sowie Einstellungen
und Wartungshistorien enthalten. Pro Tabelle und Bereich werden Eintragszahl,
belegte Datenseiten, zugehörige SQLite-Indizes und deren Gesamtgröße angezeigt.
Interne Strukturen und freie SQLite-Seiten bleiben separat ausgewiesen. Die
eigentlichen Messreihen liegen weiterhin in Hot Buffer (laufender Monat,
unkomprimiert), Archiv und Rollups, nicht im Index.

Die Indexdetailseite zeigt außerdem den vollständig freien, durch eine
Kompaktierung reclaimbaren Speicher. SQLite verwendet diese Seiten im
laufenden Betrieb automatisch wieder. Eine manuelle **Index optimieren**-
Aktion schreibt die Datenbankdatei kompakt neu; währenddessen pausieren
Schreibzugriffe kurzzeitig. Eine Empfehlung erscheint erst bei einer
Indexgröße ab 50 MB, mindestens 10 MB reclaimbarem Speicher und mindestens
25 % freien Seiten. In diesem Fall wird auch der Index in der
Speichernutzung mit **Optimierung empfohlen** markiert. Vor der Ausführung
prüft Zeitarchiv den freien Plattenplatz und danach die SQLite-Integrität;
eine automatische Optimierung findet nicht statt.

Während der Optimierung wartet Zeitarchiv zunächst, bis bereits laufende
Schreibvorgänge abgeschlossen sind. Neue Übertragungen der Home-Assistant-
Integration pausieren an der Wartungssperre. Dauert die Optimierung länger als
der HTTP-Timeout, behält die Integration den betroffenen Batch und versucht ihn
ohne festes Retry-Limit erneut. Stabile Ereignis-IDs sorgen dafür, dass ein
erneut gesendeter oder teilweise bereits verarbeiteter Batch keine doppelten
Messwerte erzeugt. Im normalen Betrieb gehen durch die Optimierung daher keine
Werte verloren.

Die Integrationswarteschlange liegt allerdings nur im Arbeitsspeicher und ist
auf 5.000 neue Ereignisse begrenzt. Wird sie während eines außergewöhnlich
langen Rückstaus voll, werden weitere neue Ereignisse verworfen; ein Neustart
von Home Assistant oder der Integration verwirft ebenfalls noch nicht
übertragene Werte. Queue-Größe und verworfene Ereignisse sind auf der
Geräteseite der Integration unter **Diagnose** sichtbar.

Die Speicherplatz-Aufschlüsselung verlinkt direkt zu Import-Reports und
Backups, da auch diese Speicherplatz belegen, aber in der reinen
Entitäten-Statistik nicht enthalten sind.

## Entität konfigurieren

Über das Zahnrad-Symbol in der Entitätenliste oder über den Reiter
**Konfiguration** einer geöffneten Entität. Jede Einstellung gilt **nur für
diese eine Entität** und
überschreibt den globalen Standard aus **Einstellungen → Archivierung**. Neue
globale Standards wirken nie rückwirkend auf bereits angelegte Entitäten.

Die Seite ist in sechs Abschnitte gegliedert: **Allgemein**, **Erfassung**,
**Aufbewahrung**, **Darstellung**, **Prüfung** und **Eigener Link**, mit einer
Sprungzeile oben.
Jedes Feld ist eine Zeile mit einer Kurzzeile; der ausführliche Text steht
hinter dem Info-Knopf (i). Das Abzeichen **angepasst** zeigt, dass ein Wert vom
aktuellen globalen Standard abweicht (der Standard steht im Tooltip), ein Klick darauf setzt das Feld nach einer Rückfrage auf den
Standard zurück, und die Sprungzeile und der Abschnittskopf zählen solche Felder. Felder, die für den
Typ der Entität nicht einstellbar sind, zeigen ihren festen Wert mit dem
Abzeichen **fest**; der Grund steht hinter dem Info-Knopf.

### Womit fange ich an?

Die Felder greifen an sehr unterschiedlichen Stellen an. Diese Einteilung
ist beim Einstellen wichtiger als die Reihenfolge im Formular:

| Wirkt auf … | Felder | Rückgängig? |
| --- | --- | --- |
| **Was überhaupt gespeichert wird** | Art der Erfassung, Auflösung, Wertänderungsfilter | Nein — was nicht gespeichert wurde, ist weg |
| **Wie lange es bleibt** | Aufbewahrung | Bis zur nächsten Löschung ja |
| **Was gezeigt wird** | Anzeigename, Nachkommastellen, Anzeigemodus, Eigener Link | Jederzeit |
| **Was die Bereinigung markiert** | Lücken-Erkennung, Ausreißer-Erkennung, Historisch | Jederzeit |

Die Felder der ersten Zeile verwerfen Messwerte beim Eintreffen. Alles darunter
lässt sich beliebig oft ändern, ohne etwas zu verlieren.

Eine Ausnahme von dieser sauberen Trennung: **Nachkommastellen** ist nicht rein
optisch — der Wertänderungsfilter benutzt dieselbe Rundung, um zu entscheiden,
ob zwei Werte „gleich" sind (siehe unten).

### App-Anzeigename

Optional, bis 40 Zeichen. Überschreibt die Darstellung **nur in Zeitarchiv**
(Listen, Auswahlfelder, Diagramme, Tabellen) — Home Assistants eigener
`friendly_name` und die Entitäts-ID bleiben unangetastet. Ein Tag-Symbol
markiert überall, wo ein eigener Name aktiv ist. Leer lassen stellt den
HA-Namen wieder her.

### Kategorie

Ordnet die Entität einem Thema zu, zum Beispiel Wärmepumpe oder Solar (siehe
[Kategorien](#kategorien)). Die Auswahl gilt sofort. Ohne angelegte Kategorien
führt das Feld zur Verwaltung.

### Historisch

Für Entitäten, die bewusst keine neuen Werte mehr bekommen, etwa archivierte
Zähler. Mit **Als historisch markieren** zählt die Entität nicht mehr als
inaktiv: Sie fehlt in der Liste „Inaktive Entitäten“, in der Zahl der
Status-Kachel und in der Meldung darüber. Daten, Charts und Rotation bleiben
unverändert, die Markierung lässt sich jederzeit aufheben. Alle markierten
Entitäten stehen in Housekeeping im Abschnitt „Historische Entitäten“, wo sich
die Markierung auch zurücknehmen lässt. Kommen nach der Markierung noch Werte
an, steht dort „liefert noch Werte“ mit der Zahl der neuen Werte; die Markierung
bleibt trotzdem bestehen, damit ein versehentlich markierter, laufender Sensor
auffällt.

### Art der Erfassung

Nur bei Zählern. **Laufend erfasst** (Voreinstellung) ist für Zähler gedacht, die
Home Assistant selbst ausliest. **Manuell abgelesen** ist für Zähler, deren Stand
du von Hand einträgst, etwa Wasser, Strom oder die Ladestation einmal im Monat.

Die Ablesung vom 1. Dezember meint den Verbrauch im November. Als normaler Wert
stünde er im Dezember. Bei „Manuell abgelesen“ speichert das Zeitarchiv den Stand
deshalb mit dem Zeitpunkt **Monatsletzter 23:59**; Tabellen, Charts und
Energiedashboard zeigen den Verbrauch dann im richtigen Monat.

- **Unveränderte Stände** werden nicht gespeichert, auch kein Lebenszeichen. Ein
  Monat ganz ohne Verbrauch zeigt deshalb „–“ statt 0.
- **Auflösung und Wertänderungsfilter** sind so lange fest. Deine Einstellungen
  gelten wieder, sobald du auf „Laufend erfasst“ zurückstellst.
- **Vertippt?** Trag den richtigen Stand gleich noch einmal ein, er zählt ebenfalls
  zum Vormonat. War der falsche Stand zu hoch, lösche ihn danach unter **Werte
  bearbeiten**.
- **Inaktiv** gilt der Zähler erst nach 40 Tagen ohne neuen Stand. So fällt eine
  vergessene Ablesung auf, ohne dass er jeden Monat gemeldet wird.
- **Tagesansicht:** Der ganze Monatsverbrauch steht am letzten Tag des Monats.
- **Beim Umstellen:** Es gilt nur für neue Werte. Liegt im laufenden Monat schon ein
  Wert, behält die nächste Ablesung in diesem Monat ihren Zeitpunkt.

**Eingetragen wird der Stand in Home Assistant**, das Zeitarchiv übernimmt ihn von
dort. Dafür brauchst du einmalig zwei Dinge:

1. Einen Helfer vom Typ „Nummer“ für den Zählerstand (Einstellungen → Geräte &
   Dienste → Helfer), hier `input_number.kaltwasser`.
2. Einen Template-Sensor, der daraus einen Zähler macht. Der Helfer allein genügt
   nicht, ihm fehlt die Zustandsklasse:

```yaml
template:
  - sensor:
      - name: "Kaltwasser Zählerstand"
        unique_id: kaltwasser_abgelesen
        state: "{{ states('input_number.kaltwasser') }}"
        availability: "{{ has_value('input_number.kaltwasser') }}"
        unit_of_measurement: "m³"
        device_class: water
        state_class: total_increasing
```

Danach den Sensor im Zeitarchiv archivieren und auf „Manuell abgelesen“ stellen.
Jeden Monat trägst du nur noch den neuen Stand im Helfer ein.

### Ablesung für den Vormonat

Nur bei „Manuell abgelesen“: bis zu welchem Tag eine Ablesung zum Vormonat zählt
(1., 3., 5., 7., 10. oder 15., voreingestellt der 5.). Spätere Ablesungen behalten
ihren Zeitpunkt und zählen zum laufenden Monat. Darunter steht, bis wann die
nächste Ablesung eingetragen sein muss und mit welchem Zeitpunkt sie gespeichert
wird.

### Auflösung

**Mindestabstand zwischen zwei gespeicherten Werten.** Wählbar: Rohdaten,
30 Sekunden, 1, 5, 15 Minuten, 1 Stunde. „Rohdaten" speichert jede
eintreffende Zustandsänderung und ist die Voreinstellung für neu erkannte
Entitäten. Die Einstellung gilt nur für neu eintreffende Werte; bereits
archivierte bleiben unverändert.

Was aus zu dicht eintreffenden Werten wird, hängt vom Entitätstyp ab:

- **Zähler** (Verbrauch, Erzeugung, alles mit stetig steigendem Stand): der
  letzte Wert je Zeitfenster wird behalten, der Rest verworfen — Zählerstände
  lassen sich daraus weiterhin exakt weiterrechnen. Das Zeitfenster liegt auf
  einem festen Uhrzeit-Raster (bei „5 Min." also immer zur vollen
  Fünf-Minuten-Marke), nicht relativ zum zuletzt gespeicherten Wert — nach
  einer Pause (Neustart, Verbindungsaussetzer) verschiebt sich das Raster
  dadurch nicht.
- **Standard-Entitäten** (Temperatur, Feuchte, Leistung …): alle Rohwerte
  eines Zeitfensters werden zu einer Zeile zusammengefasst — Durchschnitt
  (nach Dauer, siehe [Wie Mittelwerte entstehen](#wie-mittelwerte-entstehen))
  plus Min/Max, damit ein kurzer Ausreißer (z. B. eine Temperaturspitze)
  nicht ersatzlos verloren geht. Zeitstempel der Zeile ist das Ende des
  Zeitfensters. Gilt danach ein anderer Wert als der Durchschnitt weiter, etwa
  0 W nach dem Ausschalten, steht er als eigene Zeile direkt dahinter.
- **Schalter-Entitäten**: Auflösung ist fest auf „Rohdaten" gesperrt, damit
  ein echter Zustandswechsel nie durch ein Zeitfenster verworfen werden
  kann. Duplikate (unveränderter Zustand) fängt stattdessen weiterhin der
  unabhängige [Wertänderungsfilter](#wertänderungsfilter) ab.

Wer verdichtete Werte über einen längeren, frei wählbaren Zeitraum sehen
will, nutzt in Charts und Tabellen die dortige Aggregation — oder, für
bereits archivierte Monate, das [Verdichtungsziel](#verdichtungsziel) unten.

### Verdichtungsziel

**Ziel-Zeitraster für die rückwirkende Verdichtung bereits archivierter
Monate** — unabhängig von der Auflösung oben, die nur für neu eintreffende
Werte gilt. Wählbar: Aus, 30 Sekunden, 1, 5, 15 Minuten, 1 Stunde.

Zwei Wege, wie ein Monat tatsächlich verdichtet wird:

- **Manuell** im Bearbeitungsbereich der Entität, Reiter **Verdichten** —
  Zeitraum und Ziel-Auflösung wählen, Vorschau ansehen, bestätigen. Nicht
  umkehrbar.
- **Automatisch**, wenn unter **Housekeeping → Verdichten** aktiviert: läuft
  im Hintergrund, sobald ein archivierter Monat das dort eingestellte
  Mindestalter erreicht hat. Standardmäßig **aus**.

Bei Zählern bleibt je Bucket der letzte Wert erhalten (Zählerstände lassen
sich so exakt weiterrechnen), bei Standard-Entitäten Durchschnitt sowie
Min/Max je Bucket. Ein bereits verdichteter Monat wird bei Standard-Entitäten
nie erneut verdichtet; bei Zählern nur auf ein noch gröberes Ziel. Voreingestellt
für neue Entitäten ist der globale Standard unter **Einstellungen →
Archivierung**.

Für **Schalter-Entitäten nicht verfügbar** — eine rückwirkende Verdichtung
könnte einen echten Zustandswechsel (AN/AUS) wegkomprimieren.

### Aufbewahrung

Wie lange Werte behalten werden: Unbegrenzt, 30 Tage, 90 Tage, 365 Tage,
2 Jahre, 5 Jahre. Voreinstellung für neue Entitäten ist **Unbegrenzt**.

**Das Feld allein löscht nichts.** Es legt nur fest, was als „zu alt" gilt.
Ob und wann tatsächlich gelöscht wird, steuert **Einstellungen →
Aufbewahrung**: Ist die automatische Durchsetzung dort aus, sammeln sich die
Daten weiter an, egal was hier steht. Ein Blick auf **Housekeeping →
Aufbewahrung** zeigt, wie viel bei der nächsten Durchsetzung wegfiele.

### Nachkommastellen

Bei Schaltern und Zustands-Entitäten gibt es das Feld nicht: Sie zeigen „An“/„Aus“,
eine Dauer oder einen Zustand statt einer Zahl.

„Automatisch" zeigt bis zu drei Stellen und lässt Nullen am Ende weg (4 statt
4,000). Eine feste Auswahl (0–3) rundet auf genau diese Stellen und füllt auf
(4,00 bei zwei Stellen).

**Die Einstellung wirkt über die Anzeige hinaus:** Der Wertänderungsfilter
entscheidet anhand derselben Rundung, ob ein neuer Wert dem vorherigen gleicht.
Wer die Nachkommastellen von 3 auf 1 stellt und den Filter aktiv hat, wirft
damit auch mehr Werte weg — aus 21,04 °C und 21,03 °C wird zweimal 21,0 °C,
also ein gefilterter Wert. „Automatisch" verhält sich dabei wie 3.

### Wertänderungsfilter

Überspringt Werte, die nach der Nachkommastellen-Regel dem zuletzt
gespeicherten gleichen — spart bei trägen Sensoren erheblich Platz.

Bei Nachkommastellen „Automatisch“ vergleicht der Filter auf drei Stellen. Bei
Energiezählern (Typ Zähler in Wh, kWh oder MWh) ist die Rundung nie gröber als
1 Wh: Ein Zähler in MWh wird auf sechs Stellen verglichen, sonst gingen alle
Änderungen unter 1 kWh verloren und Stundenwerte wären unbrauchbar. Eine selbst
gewählte Zahl an Nachkommastellen gilt unverändert. Das wirkt auf künftige
Werte; schon gespeicherte bleiben, wie sie sind.

**Spätestens nach dem eingestellten Lebenszeichen wird trotzdem ein Wert
gespeichert** (1, 3, 6, 12 oder 24 Stunden, voreingestellt 6 Stunden), auch
wenn sich nichts geändert hat. Dieses Lebenszeichen ist der Unterschied zwischen
„der Sensor meldet unverändert 21,0 °C" und „der Sensor meldet gar nichts
mehr" — ohne es wäre beides in den Daten nicht zu unterscheiden. Die
Erkennung inaktiver Entitäten hängt nicht davon ab: Sie zählt jeden
empfangenen Wert, auch einen vom Filter verworfenen.

Bei neu erkannten Entitäten standardmäßig aktiv.

### Lebenszeichen

Der längste Abstand, den der [Wertänderungsfilter](#wertänderungsfilter)
zwischen zwei gespeicherten Werten zulässt: 1, 3, 6, 12 oder 24 Stunden,
voreingestellt 6 Stunden. Das Feld erscheint nur bei aktivem Filter; der
Standard für neue Entitäten steht unter Einstellungen → Archivierung.

Ein kürzeres Lebenszeichen speichert bei ruhigen Sensoren öfter einen Wert,
ein längeres spart Platz. Auf die [Lücken-Erkennung](#lücken-erkennung) hat es
keinen Einfluss: Sie zählt Pausen zwischen **empfangenen** Werten, nicht
zwischen gespeicherten.

### Werte ignorieren

Verwirft Messwerte, die **genau** einem der eingetragenen Werte entsprechen,
schon beim Erfassen — sie landen gar nicht erst im Archiv. Gedacht für Sensoren,
die beim Start von Home Assistant kurz **0** melden, bis die Integration den
ersten echten Wert von der Hardware hat.

Der Schalter steht standardmäßig auf **Aus**; dann gilt das bisherige Verhalten.
Bei **Ein** erscheint ein Textfeld: mehrere Werte mit **Semikolon** trennen
(`0; -1`), ein Dezimalkomma ist erlaubt, höchstens zehn Werte. Beim ersten
Einschalten steht `0` darin. Ausschalten behält die Liste, sie gilt dann nur
nicht mehr.

- **Echte Werte gehen mit verloren.** Meldet die Entität auch im Betrieb
  rechtmäßig 0 (PV-Leistung nachts, ein leerer Akku), fehlen diese Werte im
  Archiv. Nur Werte eintragen, die nie echt vorkommen.
- **Nur neue Werte.** Bereits gespeicherte bleiben, Importe (CSV, Home
  Assistant, Symcon, VictoriaMetrics) ignorieren die Liste.
- **Nicht für Schalter.** Dort ist 0 ein echter Zustand („aus"); das Feld ist
  gesperrt.
- Bei Zählern fängt die Regel *Fehlwerte automatisch markieren* (siehe
  *Zählerrückgänge*) Nullwerte beim Start bereits nachträglich ab. *Werte
  ignorieren* verhindert sie von vornherein.

### Lücken-Erkennung

Ab welcher Pause zwischen zwei Werten die Bereinigungs-Seite eine **Lücke**
markiert: 1, 5, 15, 30 Minuten, 1, 3, 6, 12, 24 Stunden — oder Aus. Die
Markierung ist reine Analyse; an den Daten ändert sie nichts.

**Wie gezählt wird, hängt von der Entität ab.**
- **Ohne Wertänderungsfilter und mit Rohdaten** ist gespeichert gleich empfangen.
  Gezählt werden die Abstände zwischen den gespeicherten Werten, wie es immer
  war. Importierte Werte (CSV, Home Assistant, Symcon) zählen nur bei solchen
  Entitäten mit: Bei Entitäten mit Filter oder Auflösung (der Standard für neue
  Entitäten) gibt es für den Zeitraum vor der Aufzeichnung keine Bewertung, auch
  nicht für importierte Werte.
- **Mit Wertänderungsfilter oder Auflösung** speichert Zeitarchiv bewusst nicht
  jeden Wert. Dort würde der Speicher lange Ruhephasen als Lücke zeigen, obwohl
  der Sensor sendet, und das Lebenszeichen würde das Ergebnis beeinflussen.
  Deshalb hält Zeitarchiv beim Eintreffen jedes Werts fest, wie lange die Pause
  davor war, auch wenn der Wert nicht gespeichert wird. Gezählt werden diese
  **Pausen zwischen empfangenen Werten**. Filter, Auflösung und Lebenszeichen
  ändern daran nichts. Die Konfigurationsseite der Entität sagt, ab wann das
  gilt.

**Grenzen**
- Pausen unter 5 Minuten werden nicht festgehalten; „1 Minute“ gilt bei dieser
  Methode wie „5 Minuten“.
- Die Aufzeichnung beginnt mit dem ersten Wert nach dem Einbau. Davor gibt es
  bei Entitäten mit Filter oder Auflösung keine Bewertung; die Bereinigungs-Seite
  sagt, ab wann gezählt wird, und Datenqualität und Housekeeping zeigen bis dahin
  „–“ statt einer Null.
- Sendet ein Sensor nur bei Änderung (Home Assistant meldet unveränderte Zustände
  nicht), ist eine lange Pause normal. Dort „Aus“ oder eine große Schwelle
  wählen.
- Die Pausen werden nach der Aufbewahrung der Entität, spätestens nach zwei
  Jahren, gelöscht; je Entität höchstens 50.000. Bei unbegrenzter Aufbewahrung
  sinkt die Zahl unter „Gesamt“ deshalb mit der Zeit, ohne dass sich Daten
  ändern.
- Ob eine Entität ausgefallen ist, zeigt **Inaktive Entitäten**, das den
  zuletzt empfangenen Wert nutzt.

**Empfehlung für die Schwelle.** Zeitarchiv schlägt je Entität eine Schwelle vor:
die kleinste Stufe, bei der sie in den letzten 60 Tagen höchstens etwa einmal
pro Woche (4 Meldungen je 30 Tage) angeschlagen hätte. Eine Meldung soll etwas
Seltenes sein, sonst wird sie ignoriert; die Messlatte liefert die Entität
selbst. Die Empfehlung steht nach mindestens 14 Tagen Beobachtung bereit (bei
gespeicherten Werten zusätzlich nach 30 Abständen); eine seit über sieben Tagen
stumme Entität bekommt keine, denn ohne Wert gibt es keine Pause.
- **Zu empfindlich:** Die aktuelle Schwelle schlägt mehr als dreimal so oft an
  wie das Ziel.
- **Nicht geeignet:** Selbst 24 Stunden schlagen zu oft an, typisch bei
  Sensoren, die nur bei Änderung senden. Empfohlen wird „Aus“.
- **Könnte feiner sein:** Die aktuelle Schwelle liegt mindestens zwei Stufen
  über der empfohlenen; kürzere Ausfälle blieben unbemerkt. Nur ein Hinweis.
- **Passt**, **Ausgeschaltet** und **Noch keine Empfehlung** (mit Begründung im
  Tooltip) vervollständigen die Beurteilung.

Wird die Entität im **Energiedashboard** verwendet und lautet die Empfehlung „Aus“, wird sie nicht von „Empfehlungen übernehmen“ (alle) erfasst, sondern nur, wenn man sie selbst auswählt, dann mit einem Hinweis in der Bestätigung: Dort wird bei „Aus“ der letzte Wert unbegrenzt fortgeschrieben und eine veraltete Reihe nicht gemeldet. Für einen Tarif-Helfer, der nur bei Änderung sendet, ist das richtig, für einen sonst regelmäßigen Preis-Sensor nicht.

Die Empfehlung ändert nie von selbst etwas. Sie steht in **Housekeeping →
Lücken-Erkennung** und auf der Konfigurationsseite der Entität und wird mit
einem Klick übernommen. Setzt man dort für mehrere Entitäten eine **Eigene
Schwelle**, die feiner ist als empfohlen, sagt das Popup, bei wie vielen das so
ist, und bietet für dieselbe Auswahl **Empfehlung übernehmen** an. Die eigene
Schwelle lässt sich trotzdem setzen.

### Ausreißer-Erkennung

Markiert **unplausible Einzelwerte** auf der Bereinigungs-Seite: verrutschte
Ziffern, Übertragungsfehler, Sensoraussetzer. Nicht gemeint sind hohe Werte —
ein heißer Tag oder eine Waschmaschine, die gerade läuft, sind keine Ausreißer.
Wie die Lücken-Erkennung reine Analyse, ohne Eingriff in die Daten.

Einstellbar ist ein **Vielfaches**: 10, 20, 50, 100 — oder Aus. Voreingestellt
ist 50×. Kleinere Zahl heißt empfindlicher.

**Vielfaches wovon? Von dem, was für diese Entität üblich ist.** Das ist der
Kern der Sache, und es hängt vom Typ ab:

**Zähler** (Verbrauch, Erzeugung, alles mit stetig steigendem Stand) — Bezug
ist der **übliche Zuwachs**: der Median der letzten 50 Zuwächse. Markiert wird
ein Zuwachs, der ein Vielfaches davon beträgt. Der Zählerstand selbst spielt
keine Rolle.

> Ein Stromzähler wächst üblicherweise um 0,0016 kWh je Messwert. Der größte
> *echte* Zuwachs über einen Monat lag beim 10-fachen davon. Rutscht dagegen
> eine Ziffer — 10.123 wird zu 101.230 —, ist dieser eine Zuwachs das
> 56.941.875-fache. Zwischen normalem Betrieb und echtem Fehler liegen sechs
> Größenordnungen; jede Schwelle dazwischen trifft nur den Fehler.

Ein gleichmäßig laufender Zähler löst nie aus. Rückgänge werden hier **nicht**
markiert — dafür gibt es die eigene Markierung **Zählerrückgang**.

**Alle anderen Sensoren** (Temperatur, Leistung, Luftfeuchte …) — Bezug ist die
**übliche Schwankung der letzten fünfzehn Werte**: wie weit ein Wert typischer­
weise von der Mitte dieses Fensters entfernt liegt. Markiert wird, wer ein
Vielfaches weiter entfernt liegt als das.

> Eine Raumtemperatur pendelt um 21 °C, üblicherweise ±0,3 °C. Bei 20× wird
> markiert, was mehr als 6 °C daneben liegt — ein einzelner Messwert von 60 °C
> also, das normale Auf und Ab nicht.

Fünfzehn Werte als Fenster bedeutet: ein langsam driftendes Signal fällt
**nicht** auf, weil der Bezug mitwandert. Auffällig ist nur, wer aus seiner
unmittelbaren Nachbarschaft ausbricht.

Meldet ein Sensor denselben Fehlwert bis zu siebenmal hintereinander (etwa
−127 °C) und danach wieder einen üblichen Wert, wird jeder davon markiert.
Bleibt der Sensor auf dem neuen Niveau, wird nur der Sprung markiert.

Ein **dauerhafter Niveauwechsel** (eine Wolke über der Anlage, ein Gerät schaltet
ein) zählt als **ein** Sprung: der erste Wert wird markiert, die folgenden auf dem
neuen Niveau nicht, solange sie nahe an ihm liegen. Erst ein Wert im üblichen
Bereich beendet den Sprung.

**Warum ein Vielfaches und kein Prozentsatz?** Weil ein Prozentsatz auf zwei
Sensoren derselben Art Verschiedenes bedeutet. 5 % sind bei einem frisch
angeschlossenen Zähler (Stand 12) ganze 0,6 und bei einem alten (Stand
1.200.000) volle 60.000 — dieselbe Einstellung wäre beim einen streng und beim
anderen wirkungslos, obwohl beide denselben Verbrauch messen. Dasselbe gilt für
die Skala: ein Sprung von 20 auf 60 sind in Grad Celsius 200 %, in Kelvin (293
auf 333) nur 13,6 %. Ein Vielfaches des Üblichen kennt diese Abhängigkeit
nicht: dieselbe Einstellung bedeutet auf jedem Sensor dasselbe.

**Zwei Grenzen, die man kennen sollte:**

- **Die ersten Werte eines Zeitraums werden nicht geprüft.** Erst wenn genug
  Vorgeschichte da ist (fünf Werte bzw. fünf Zuwächse), gibt es einen Bezug.
- **Ein völlig konstantes Signal wird übersprungen.** Sind alle Werte im
  Fenster gleich, gibt es keine „übliche Schwankung", an der sich ein
  Vielfaches messen ließe — dann wird nichts markiert, statt zu raten. In der
  Praxis selten, weil der Wertänderungsfilter konstante Reihen ohnehin
  ausdünnt.

**Für Schalter ist die Einstellung nicht verfügbar.** Bei Werten, die nur 0
oder 1 sein können, ist die übliche Schwankung rechnerisch immer null — die
Erkennung würde nie etwas markieren. Ein Regler, der nachweislich nichts tut,
wäre eine Falschauskunft; das Feld ist deshalb ausgegraut und nennt den Grund.

**Was die Schwelle tatsächlich bewirkt, steht unter dem Feld:** der Anteil der
Werte, den sie über die komplette Historie markiert, mit Balken und absoluter
Zahl. Ist die Quote noch nicht berechnet oder gehört sie zu einer anderen
Schwelle, erscheint stattdessen **Jetzt prüfen**; steht sie schon da, lässt sie
sich mit **Neu berechnen** auffrischen. Die Berechnung liest den gesamten
Bestand der Entität und läuft deshalb nur auf Klick.

**Empfehlung für die Schwelle.** Unter dem Feld steht eine Beurteilung. Sie zählt
nicht, wie viel markiert wird, denn echte Fehler (eine verrutschte Ziffer liegt
beim 10.000- bis 10.000.000-Fachen) werden auf **jeder** Stufe gefunden und
sagen nichts über die Schwelle. Gezählt werden **Grenzfälle**: Markierungen, die
bei der nächstgröberen Einstellung (bis 100×) verschwinden, also normales
Verhalten, das fälschlich markiert wird. Das geschieht je 30 Tage über die
letzten 60 Tage und ist deshalb auch für einen Sensor mit Messwert alle zehn
Sekunden vergleichbar mit einem Stundenwert.

- **Empfohlen** ist die kleinste Stufe, ab der **alle gröberen** höchstens
  4 Grenzfälle je 30 Tage haben (etwa einer pro Woche). Alle gröberen, weil eine
  gröbere Stufe wegen der Sprung-Regel gelegentlich sogar mehr markiert als eine
  feinere.
- **Zu empfindlich:** Die aktuelle Stufe liefert mehr als 12 Grenzfälle je
  30 Tage.
- **Könnte feiner sein:** Die aktuelle Stufe ist ruhig genug, aber eine feinere
  läge ebenfalls im Ziel; sie würde mehr Auffälligkeiten finden, ohne öfter
  fälschlich zu melden.
- **Könnte gröber sein:** Die aktuelle Stufe liegt über dem Ziel (mehr als 4,
  aber höchstens 12 Grenzfälle je 30 Tage); eine gröbere wäre ruhiger.
- **Passt:** Die aktuelle Stufe ist die empfohlene.
- **Nicht geeignet:** Schon bei 100× gibt es mehr als 4 Treffer je 30 Tage. Das
  können echte Fehler sein (dann hilft die Bereinigung) oder die Erkennung passt
  nicht zu dieser Entität. Die App ändert hier nichts.
- **Greift kaum:** Bei mindestens der Hälfte der Werte gibt es keine übliche
  Schwankung (z. B. Windstärke in ganzen Stufen). Eine Stufe zu empfehlen wäre
  eine falsche Entwarnung. Ab 20 % übersprungener Werte steht ein Hinweis dabei.
- **Ausgeschaltet:** Entitäten mit „Aus“ werden nicht mitgemessen und bekommen
  deshalb keine Empfehlung. Üblich ist 50×. Mehrere zugleich einschalten geht in
  **Housekeeping → Ausreißer-Erkennung** mit **Eigene Schwelle**.
- **Noch keine Empfehlung:** weniger als 14 Tage beobachtet, weniger als 500
  beurteilte Werte, seit mehr als 7 Tagen kein Wert, oder noch nicht gemessen.

„Aus“ wird nie empfohlen, es versteckte genau die Fehler, um die es geht. Eine
Empfehlung ändert nie von selbst etwas.

> **Nach dem Update von einer älteren Version:** Die Schwelle war früher ein
> Prozentsatz (5, 10, 25, 50, 100 %). Gespeicherte Einstellungen werden einmalig
> auf die neue Leiter übernommen, und zwar nach ihrem Platz darauf — die
> empfindlichste alte Stufe wird die empfindlichste neue (5 % und 10 % → 10×,
> 25 % → 20×, 50 % → 50×, 100 % → 100×). „Aus" bleibt aus. Weil die Zahlen jetzt
> etwas anderes bedeuten, lohnt ein Blick auf die Quote unter dem Feld.

### Anzeigemodus

Nur bei Schaltern (siehe unten, welche Domains dazugehören):

- **AN/AUS (Rohwert)** zeigt den Zustand als 0/1.
- **Zeit (Dauer)** zeigt stattdessen die kumulierte Einschaltdauer je Zeitraum,
  lesbar formatiert (z. B. `1h 29m`) — sinnvoll bei Anwesenheits-, Tür- und
  Bewegungssensoren.
- **Anzahl (Einschaltvorgänge)** zeigt, wie oft der Schalter im Zeitraum
  eingeschaltet wurde.
- **Zeit und Anzahl** zeigt beides: in Charts die Anzahl als Balken und die Dauer (Ø, Σ) in der
  Legende, auf der Entitätsseite die Dauer als Balken und die Anzahl als Linie auf einer zweiten Achse.

Der Anzeigemodus der Entität ist die Vorgabe für Verlaufsansicht, Charts,
Dashboard-Kacheln und die Lovelace-Karte; dort lässt er sich je Serie ändern (siehe
[Darstellung](#darstellung) und [Entitäten und Darstellung](#entitäten-und-darstellung)).
Balken und Linien eines Schalters zeigen sonst immer die Dauer, gleich welcher der beiden
ersten Modi gewählt ist; „AN/AUS“ und „Zeit“ unterscheiden sich nur bei den 0/1-Rohwerten.
Gezählt wird jeder Wechsel auf „an“; ein doppelt gemeldetes „an“ zählt nicht.

**Einschaltungen zählen.** Die Konfiguration nennt unter dem Anzeigemodus, für wie viele
archivierte Monate die Anzahl erfasst ist. Neue Monate bekommen sie beim Archivieren.
Monate aus der Zeit davor rechnet die App nach dem Update von selbst nach (im Hintergrund,
eine Entität je Wartungstakt) oder auf Klick auf **Aus dem Archiv nachrechnen**. Monate,
deren Rohdaten es nicht mehr gibt, bleiben unberührt. Bis dahin meldet ein Zeitraum, dass die
Anzahl noch nicht erfasst ist, und die Tabellenzeile „Σ Einschaltungen“ bleibt leer.

Als Schalter gelten die Domains `binary_sensor`, `switch`, `input_boolean`,
`light`, `fan`, `automation`, `script`, `remote`, `siren`, `humidifier`,
`update` und `calendar` (Zustand `on`/`off`) sowie `device_tracker` und
`person` — bei den letzten beiden gilt `home` als „an", jeder andere Zustand
(`not_home` oder eine benannte Zone) als „aus". Bei `automation` bedeutet
„an" aktiviert, nicht „läuft gerade"; bei `update` steht „an" für ein
verfügbares Update.

### Eigener Link

Ein Knopf im **Verlauf** der Entität, auch im Popup einer Werte-Kachel. Er öffnet
eine Adresse deiner Wahl passend zum angezeigten Zeitraum, etwa die Aufnahmen einer
Kamera vom selben Tag.

- **Beschriftung:** So heißt der Knopf, bis 40 Zeichen. Leer heißt er „Link öffnen“.
- **Adresse:** Eine Seite in Home Assistant (beginnt mit genau einem `/`) oder eine
  Adresse mit `http://` oder `https://`, bis 1000 Zeichen. Ohne Adresse gibt es
  keinen Knopf.
- **Vorschau** zeigt die fertige Adresse für den heutigen Tag. Wird eine Adresse
  abgelehnt, steht dort der Grund.

Ein Klick auf einen Platzhalter fügt ihn in die Adresse ein. Die Beispiele gelten
für die Tagesansicht des 5. September 2026:

| Platzhalter | Bedeutung | Beispiel |
| --- | --- | --- |
| `{start:YYYY-MM-DD}` | Erster Tag des Zeitraums | `2026-09-05` |
| `{end:YYYY-MM-DD}` | Tag nach dem Ende des Zeitraums | `2026-09-06` |
| `{start:YYYY}` | Jahr des Beginns | `2026` |
| `{start:M}` | Monat des Beginns, ohne führende Null | `9` |
| `{start:D}` | Tag des Beginns, ohne führende Null | `5` |
| `{start:unix}` | Beginn in Sekunden (Unix-Zeit) | `1788559200` |
| `{end:unix}` | Ende in Sekunden | `1788645600` |
| `{start:ms}` | Beginn in Millisekunden | `1788559200000` |
| `{end:ms}` | Ende in Millisekunden | `1788645600000` |
| `{entity_id}` | Entity-ID | `sensor.strom` |
| `{name}` | Name der Entität in Zeitarchiv | `Strom` |

- **Das Ende ist ausschließlich gemeint:** Es ist der Beginn des nächsten Zeitraums,
  auch wenn der angezeigte noch läuft. Bei „Rollierend“ ist es das Ende des gezeigten
  Fensters. Endet der Zeitraum mitten am Tag (Stunde, „Rollierend“), nennt
  `{end:YYYY-MM-DD}` den folgenden Tag.
- Es gilt die Zeitzone der App (Option `timezone`). Eingesetzte Werte werden für
  Adressen kodiert, der Rest bleibt, wie du ihn eingetragen hast.
- Im Servernamen sind keine Platzhalter erlaubt.

**Wann der Knopf erscheint**, hängt von den Platzhaltern in der Adresse ab:

| Adresse enthält | Knopf erscheint bei |
| --- | --- |
| einen Platzhalter mit `end` | jedem Zeitraum, auch „Rollierend“ |
| nur Platzhalter mit `start` | Stunde und Tag, nicht bei „Rollierend“ |
| keinen Zeitraum | jedem Zeitraum, auch „Rollierend“ |

**Seiten in Home Assistant** gibt es nur, wenn Zeitarchiv dort geöffnet ist, im
Direktzugriff fehlt der Knopf. Kommst du innerhalb von 30 Minuten zu Zeitarchiv
zurück, öffnet es wieder die Seite, von der du kamst, nach einem Sprung aus dem
Popup das Dashboard. Das geht ab Home Assistant 2026.2. Andere Adressen öffnen in
einem neuen Tab.

**Beispiel Grafana:** Grafana erwartet den Zeitraum in Millisekunden. Wegen
`{end:ms}` erscheint der Knopf bei jedem Zeitraum.

```
https://grafana.example.org/d/abc123/strom?from={start:ms}&to={end:ms}
```

**Beispiel Kamera-Aufnahmen (Reolink):** Öffne im Medienbrowser von Home Assistant
die Aufnahmen der Kamera für einen beliebigen Tag und kopiere die Adresse ab
`/media-browser/`. Am Ende stehen Jahr, Monat und Tag ohne führende Nullen. Ersetze
nur diese drei Zahlen durch Platzhalter und lass den Rest unverändert, er enthält
die Kennung deiner Kamera:

```
/media-browser/browser/app%2Cmedia-source%3A%2F%2Freolink/playlist%2Cmedia-source%3A%2F%2Freolink%2FDAY|BEISPIEL-ID|0|main|{start:YYYY}|{start:M}|{start:D}
```

Der Knopf erscheint hier bei Stunde und Tag, weil der Medienbrowser immer genau
einen Tag zeigt.

### Was rückwirkend wirkt — und was nicht

Auflösung, Aufbewahrung und Nachkommastellen wirken **nur auf künftig
eintreffende bzw. künftig berechnete Werte**, nie rückwirkend auf bereits
archivierte Daten. Eine gröbere Auflösung verdünnt also keinen Altbestand, und
eine feinere holt nichts zurück, was nie gespeichert wurde.

Lücken- und Ausreißer-Erkennung wirken dagegen **immer sofort auf den ganzen
Bestand**: Sie werden bei jedem Aufruf der Bereinigungs-Seite aus den Rohwerten
des angezeigten Zeitraums neu gerechnet, nichts davon wird gespeichert, und die
Daten selbst bleiben unberührt. Eine geänderte Schwelle gilt deshalb sofort und
rückwirkend — es gibt keinen Bestand alter Markierungen, der nachgezogen werden
müsste. (Einzige Ausnahme sind die Quote und die Empfehlung unter dem Schwellenfeld: die
gehören zu einem Vollscan über die ganze Historie und werden im Hintergrund
bzw. auf Klick aufgefrischt.)

### Datenverwaltung

Am Seitenende stehen zwei endgültige Aktionen:

- **Alle Werte löschen** entfernt sämtliche Daten dieser Entität (laufender
  Monat, Archiv, Rollups), behält aber die individuelle Konfiguration
  (Auflösung, Aufbewahrung usw.) bei. Sinnvoll, um bei einer fehlerhaft
  konfigurierten Quelle noch einmal bei null anzufangen, ohne die
  Einstellungen neu setzen zu müssen.
- **Entität entfernen** löscht zusätzlich auch die Konfiguration. Sendet
  Home Assistant die Entität weiter, wird sie beim nächsten empfangenen
  Wert automatisch wieder mit den aktuellen globalen Standards neu
  angelegt.

Beide Aktionen verlangen vor der Ausführung eine eindeutige Bestätigung
(Eingabe des Entitätsnamens) und sind danach nicht rückgängig zu machen.
Charts oder Tabellen, die diese Entität verwenden, zeigen ab diesem
Zeitpunkt schlicht keine Daten mehr für sie.

## Bereinigung

Über den Reiter **Werte bearbeiten** einer geöffneten Entität erreichbar,
darin drei Bereiche:

### 1. Bereinigen

Erkannte Ausreißer, Lücken, Duplikate und gerundet gleiche Wiederholungen
werden als Liste angezeigt, je mit einer kurzen Begründung — sichtbar, wenn
der Mauszeiger auf der Markierung steht. Sie nennt die Regel, an der
die Markierung hängt, und den unmittelbar vorhergehenden Wert mit Zeitpunkt; bei
Ausreißern kommt der Folgewert dazu („…, Folgewert … um …“). So zeigt die Zeile, ob der Stand
danach wieder üblich ist (Fehlwert) oder oben bleibt (echter Sprung):

> `3 Std. 50 Min. seit vorherigem Wert 21,2 °C um 08:10`
> `21,56 liegt 23× weiter vom Median der letzten 15 Werte (24,27) entfernt`
> `als üblich (±0,12) — Vorwert 22,06 um 11.08.2026 00:01:41` Einzelne Einträge oder alle
zusammen auswählen und löschen — das ist zunächst ein **Soft-Delete**: Die
Werte verschwinden sofort aus jeder Anzeige (Charts, Tabellen, Rohwerte),
sind aber über "Rückgängig (letzte Löschung)" wiederherstellbar, solange
noch keine endgültige Bereinigung stattgefunden hat (siehe unten).

**Verlauf über der Liste.** Bei den Markierungen **Alle**, **Ausreißer** und
**Zählerrückgänge** zeigt ein Verlauf, wo die auffälligen Werte liegen. Er folgt dem
gewählten Zeitraum, auch beim Zurückblättern:

- **Gesamt und Jahr:** Balken zeigen die Treffer je Monat, daneben steht ein einzelner Fall
  mit den Werten davor und danach. **Älter** und **Neuer** gehen Fall für Fall weiter, ein
  Klick auf einen Balken springt zum neuesten Fall dieses Monats. Ausreißer eines Tages
  zählen zusammen als ein Fall.
  - **Fehlwerte**, **Resets** und **Ausreißer** oben rechts zeigen nur diese Art.
  - **Diese … Werte auswählen** hakt die falschen Werte des Falls an. Die Auswahl bleibt
    beim Weitergehen erhalten; nach dem Löschen steht der nächstältere Fall da.
  - **Monat öffnen** und **Tag öffnen** wechseln in den genaueren Zeitraum.
- **Monat bis Stunde:** Der Verlauf zeigt die einzelnen Werte. Hat ein Monat sehr viele
  Werte, stehen dort Balken je Tag mit denselben Knöpfen.
- **Klick auf einen markierten Wert** zeigt ihn in der Liste, zusammen mit den Werten
  desselben Aussetzers oder derselben Spitze („Gehört dazu“). **Diese … Werte auswählen**
  hakt sie an, **Tag öffnen** zeigt den Tag genauer.
- **Bereich aufziehen** wählt alle auffälligen Werte darin aus, auch über mehrere Seiten
  der Liste. Andere Werte und Resets bleiben unberührt. Am Telefon zuerst **Bereich
  auswählen** antippen.
- **Mit der Tastatur:** Pfeiltasten springen von Treffer zu Treffer, Eingabe öffnet ihn.

Sind mehr als 5 % der Werte Ausreißer, steht darüber „Das sieht nicht nach Messfehlern
aus.“ Dann passt meist die Erkennung nicht zum Sensor, etwa bei einem Kühlschrank, der
ständig an- und ausgeht. **Erkennung anpassen** führt zur Einstellung. Statt einzelner Fälle
steht dort ein Beispiel, und ein Klick auf einen Balken öffnet den Zeitraum.

**Sortieren.** Die Spalten der Liste lassen sich per Klick auf die Überschrift sortieren.
Die Sortierung gilt zusammen mit Filter und Zeitraum und bleibt nach dem Markieren erhalten.

- **Wert:** ein Klick sortiert absteigend (verrutschte Ziffern stehen oben), ein zweiter
  aufsteigend (Nullen stehen oben), ein dritter wieder nach Zeit.
- **Zeitstempel:** wechselt zwischen neueste und älteste zuerst.
- **Status:** erst Zeilen mit Befund, dann Zeilen ohne Befund zuerst, dann wieder nach Zeit.
- Bei den Zeiträumen „Jahr“ und „Gesamt“ sind die ersten 5.000 Werte der Reihenfolge
  erreichbar; ein Hinweis nennt das. Ein engerer Zeitraum oder ein Filter macht alle sichtbar.

Bei steigenden Zählern (Home-Assistant-`state_class` `total_increasing`,
z. B. Energiezähler) werden niedrigere Folgewerte gesondert als mögliche
Zähler-Resets protokolliert und unter "Zählerrückgänge" markiert; sie
bleiben standardmäßig gespeichert, da ein Reset (z. B. Zählertausch) ein
gültiges Ereignis sein kann und nicht automatisch als Fehler gilt.

**Farben: Kann ich etwas tun?** Die Farbe einer Markierung sagt, ob sich
aufräumen lässt — nicht, wie schlimm der Fund ist. **Gelb** heißt: hier kannst
du etwas tun (Ausreißer, Duplikat, Wiederholung, Zählerrückgang mit „Vermutlich
Fehlwert“ oder „Spitze davor“); eine Zeile mit einer solchen Markierung hat einen zarten gelben
Hintergrund, und die stärkste Markierung der Zeile entscheidet. **Grau** ist
nur Information (Lücke, „Noch offen“). **Grün-türkis** heißt erwartet und in
Ordnung („Vermutlich Reset“). Rot bleibt Fehlern und dem Löschen-Knopf
vorbehalten. Dieselbe Farbsprache gilt in der Kennzahlen-Tabelle über der
Liste, im Filtermenü **Markierung** und auf der Seite
[Datenqualität](#datenqualität).

**Jeder Zählerrückgang wird eingeordnet.** Das Etikett nennt, was nach dem
Rückgang geschah, und eine Begründung steht im Tooltip (auf dem Telefon als
graue Zeile darunter):

- **Vermutlich Fehlwert** — der Stand sprang danach auf das alte Niveau
  zurück („Stand danach wieder bei … (nach … Min.)“), auch nach einem Aussetzer
  von bis zu 24 Stunden. Das ist ein Kandidat zum Löschen.
- **Vermutlich Reset** — der Stand blieb danach niedrig oder zählte langsam
  wieder hoch („Stand sprang danach nicht zurück“), etwa bei einem Zählertausch
  oder einem Reset. Setzt sich der
  Zähler planmäßig zurück, lässt sich das in der Konfiguration der Entität
  mit **Rückgänge erlauben** festhalten. Ein Rückgang, der nur so groß ist wie ein
  üblicher Zählschritt, lässt sich nicht sicher zuordnen und heißt oft ebenfalls so.
- **Spitze davor** — der Wert davor war eine einzelne Spitze nach oben, deutlich größer als
  ein üblicher Zählschritt, und dieser Wert liegt wieder beim früheren Stand. Das
  Etikett nennt die Spitze und den früheren Stand; als Ausreißer markierst du die Spitze, nicht diesen Wert.
- **Noch offen** — es gibt noch zu wenige Folgewerte für eine Einschätzung.

Fällt ein Zählerstand, zum Beispiel auf 0, ist das kein Ausreißer, sondern ein
Zählerrückgang; der Filter **Ausreißer** weist bei Zählern darauf hin, dass er unter
**Zählerrückgänge** steht.

**Sprung ausgleichen.** Springt ein Zähler nach oben und zählt von dort weiter, etwa nach
einem Gerätetausch, gibt es keinen falschen Wert zum Löschen: Alle Werte danach stimmen, nur
der Sprung zählt als Verbrauch. **Sprung ausgleichen** nimmt ihn aus dem Verbrauch heraus.

- **Drei Wege dorthin:**
  - der Knopf am markierten Ausreißer in der Liste,
  - **Sprung ausgleichen …** über der Liste, wenn genau ein Wert ausgewählt ist: der erste nach
    dem Sprung. Das geht auch bei ausgeschalteter Ausreißer-Erkennung und bei alten Werten,
  - ein Ereignis unter [Zu prüfen](#zu-prüfen).
- **Echter Verbrauch in dieser Zeit:** was zwischen den beiden Werten wirklich verbraucht wurde.
  Ist das nicht bekannt, bleibt es bei 0. Darunter steht, was sich für Tag, Monat und Jahr ändert.
- **Was sich ändert:** Verbrauch in Charts, Tabellen und Energiedashboard, auch in archivierten
  Monaten. Die gespeicherten Werte bleiben unverändert, und der Zählerstand zeigt den Sprung weiterhin.
- **Sprung über mehrere Messwerte:** **Zu prüfen** gleicht ihn als Ganzes aus, in der Liste hier
  geht es Wert für Wert. **Rückgängig** nimmt immer alles zurück, was zusammen ausgeglichen wurde.
- **Rückgängig** steht in der Zeile, solange der Ausgleich besteht. Ändern sich später die Werte
  an dieser Stelle, weist ein Hinweis über der Liste darauf hin; **Ausgleich entfernen** nimmt ihn zurück.

Eine einzelne Spitze, nach der der Stand wieder beim alten Wert liegt, ist kein solcher Sprung:
Lösche dort den falschen Wert.

Der planmäßige Reset eines Tageszählers („… heute“) um Mitternacht zählt nicht
als Zählerrückgang und wird weder markiert noch gezählt.

Wiederholungen (gerundet gleiche Folgewerte) lassen sich mit derselben
Sechs-Stunden-Lebenszeichenregel wie der laufende Wertänderungsfilter auch
nachträglich verdichten — nützlich, wenn der Filter erst später aktiviert
wurde und ältere Daten noch unverdichtet vorliegen.

### 2. Korrigieren

Einzelne Werte direkt bearbeiten (Klick auf die Wert-Zelle in der
Rohwert-Tabelle) statt zu löschen — etwa um einen erkennbaren
Sensor-Ausreißer auf einen plausiblen Wert zu setzen, statt an dieser
Stelle eine Lücke offenzulassen. Die Rohwert-Tabelle zeigt dabei die
Einheit direkt neben jedem Wert.

### 3. Hinzufügen

Einen fehlenden Messpunkt manuell mit Zeitstempel und Wert ergänzen —
Zahlen im deutschen Format mit Komma als Dezimaltrennzeichen (z. B. `21,5`).

### Kopfzeile und endgültiges Entfernen

Die Kopfzeile des Bereinigungsbereichs zeigt sowohl die Datensatzanzahl im
aktuell gewählten Zeitraum als auch den sichtbaren Gesamtbestand samt
Ausreißern/Lücken/Duplikaten/Wiederholungen über die **komplette** Historie
der Entität — unabhängig vom gerade angezeigten Ausschnitt.

Soft-gelöschte Werte belegen weiterhin Speicherplatz, bis sie unter
**Housekeeping → Speicherplatz** physisch bereinigt werden. Dort zeigt
eine Vorschau vorab, wie viele Zeilen tatsächlich entfernbar sind
(inklusive Aufschlüsselung nach laufendem Monat und Archiv), bevor der
Schritt tatsächlich ausgeführt wird. Dieser Schritt ist endgültig — danach
ist "Rückgängig" nicht mehr möglich.

Alternativ läuft das automatisch: derselbe Bereich hat einen Schalter für
die automatische Bereinigung (standardmäßig aus) mit einstellbarem
Mindestalter der Löschmarkierung (1 Woche bis 3 Monate). Erst wenn eine
Markierung mindestens so lange her ist, entfernt die Automatik sie physisch
— frischere Markierungen bleiben unangetastet, damit "Rückgängig" auch bei
aktivierter Automatik ein echtes Zeitfenster hat.

## Datenhandling

Dieser Abschnitt erklärt genauer, was hinter den Kulissen passiert, wenn
Werte gelöscht, geändert, hinzugefügt oder automatisch aufgeräumt werden —
und wie sich das jeweils auf Charts, Tabellen, Speicherplatz und
Wiederherstellbarkeit auswirkt.

### Der Weg eines Werts

Jeder eingehende Wert durchläuft dieselben Stationen, unabhängig davon, ob
er von der Integration kommt oder manuell hinzugefügt wurde:

```text
Eingehender Wert
      │
      ▼
Hot Buffer (laufender Monat, unkomprimiert)
      │
      │  Rotation: automatisch beim ersten Wert eines neuen Kalendermonats,
      │  oder manuell nachgeholt (z. B. bei einer länger stillen Entität)
      ▼
Archiv (abgeschlossene Monate, komprimiert)  ──►  Rollups (Stunde/Tag · Monat · Jahr)
      │                                                     │
      │              Aufbewahrung (Retention)                │
      │     entfernt ganze überfällige Monate aus Archiv     │
      │              UND den zugehörigen Rollups             │
      ▼                                                     ▼
              endgültig entfernt — kein "Rückgängig"
```

Charts und Tabellen greifen für kurze, aktuelle Zeiträume auf den Hot
Buffer zu und für längere/vergangene Zeiträume auf Archiv und Rollups —
diese Umschaltung geschieht automatisch und ist beim Ansehen nicht
sichtbar. Die Rotation selbst verändert an den Werten nichts, sie
verschiebt nur den laufenden Monat vom Hot Buffer ins Archiv, sobald er
abgeschlossen ist.

### Aufbewahrung (Retention)

Die je Entität konfigurierte Aufbewahrungsfrist (Zahnrad-Symbol → **Aufbewahrung**,
siehe [Entität konfigurieren](#entität-konfigurieren)) wird nicht laufend
angewendet, sondern nur, wenn die Aufbewahrungs-Durchsetzung tatsächlich
läuft:

- **Manuell** über **Housekeeping → Aufbewahrung** — mit einer Vorschau,
  die zeigt, was ein Lauf entfernen würde, bevor er tatsächlich ausgeführt
  wird.
- **Automatisch**, wenn unter **Housekeeping → Aufbewahrung** ein Zeitplan
  (täglich oder wöchentlich, mit Uhrzeit) hinterlegt ist. Ein einzelner
  Wartungsplaner prüft im Hintergrund regelmäßig, ob der nächste geplante
  Lauf fällig ist; war die App zum geplanten Zeitpunkt nicht aktiv, wird
  **höchstens ein** verpasster Lauf nachgeholt, nie mehrere auf einmal.
- Ein Lauf betrifft immer **nur ganze, abgeschlossene Kalendermonate** — ein
  Monat wird komplett entfernt, sobald sein Ende älter als die
  Aufbewahrungsfrist ist, niemals teilweise. Entfernt werden dabei
  gleichzeitig der Archiv-Monat und die dazugehörigen Rollup-Zeilen
  (Stunde/Tag, Monat, Jahr), damit beide nie auseinanderlaufen; im laufenden
  Monat (Hot Buffer) werden überfällige Zeilen direkt entfernt.
- Als **Unbegrenzt** markierte Entitäten werden dabei komplett übersprungen.
- Aufbewahrung, Backup, Import und Rotation greifen nie gleichzeitig auf den
  Datenbestand zu — läuft bereits einer dieser Vorgänge, wartet ein
  zeitgleich fälliger automatischer Aufbewahrungslauf nicht, sondern wird
  für diesen Termin übersprungen (der nächste reguläre Termin läuft normal
  weiter).

**Wichtig:** Anders als eine geänderte Auflösung (wirkt nur auf künftig
eintreffende Werte, siehe [Häufige Fragen](#häufige-fragen)) wirkt eine
verkürzte Aufbewahrungsfrist beim nächsten Durchlauf **rückwirkend** auf
bereits gespeicherte, abgeschlossene Monate. Eine Frist heraufzusetzen oder
auf Unbegrenzt zu stellen ist dagegen jederzeit gefahrlos — dadurch wird nie
etwas gelöscht, das bereits entfernt wurde, ist es endgültig weg.

Diese Löschung ist **nicht** das Soft-Delete aus dem Bereinigen-Tab, sondern
sofort endgültig — es gibt keine Vorstufe und kein "Rückgängig". Ein Backup
vor einer erstmalig aktivierten oder deutlich verkürzten Aufbewahrungsfrist
ist deshalb empfehlenswert.

### Werte löschen: drei Stufen

Werte, die über **Bereinigen** entfernt werden (einzeln oder als Auswahl),
durchlaufen drei klar getrennte Stufen — nur die letzte davon ist
endgültig:

```text
Wert vorhanden
      │
      │  Bereinigen → "Löschen"
      ▼
Als gelöscht markiert (Soft-Delete)
  · verschwindet sofort aus Charts, Tabellen, Rohwert-Listen, Export, Statistik
  · die Datei auf der Festplatte bleibt dabei unverändert
  · zählt weiterhin zum belegten Speicherplatz
      │                                    │
      │  Bereinigen →                      │  Housekeeping → Speicherplatz →
      │  "Rückgängig (letzte Löschung)"    │  "Bereinigen" (mit Vorschau)
      ▼                                    ▼
Wert wieder sichtbar                Physisch entfernt
                                       · Archiv- bzw. Hot-Buffer-Datei neu geschrieben
                                       · betroffene Rollups neu berechnet
                                       · endgültig, kein "Rückgängig" mehr möglich
```

Zur Markierung ("Löschen"):

- Es wird nichts aus einer Datei entfernt — lediglich vermerkt, dass dieses
  Vorkommen (Entität + Zeitstempel) ab sofort überall ausgeblendet werden
  soll. Bei zwei Werten mit exakt demselben Zeitstempel (Duplikat) lässt
  sich so gezielt nur einer der beiden löschen, ohne den anderen
  mitzunehmen.
- Jeder Löschvorgang (ein Klick auf "Löschen", egal ob ein Wert oder eine
  ganze Auswahl) bildet einen eigenen **Stapel**.

Zu "Rückgängig (letzte Löschung)":

- Macht **immer nur den zuletzt ausgeführten Stapel** rückgängig — es gibt
  keinen längeren Verlauf und kein Zurückspringen über mehrere
  Löschvorgänge hinweg. Ein zweiter Klick auf "Rückgängig" ohne
  zwischenzeitliches erneutes Löschen bewirkt nichts mehr.
- Funktioniert nur, solange der Stapel noch nicht physisch bereinigt wurde
  (siehe unten) — danach existiert die Markierung nicht mehr, es gibt
  nichts mehr rückgängig zu machen.

Zu "Bereinigen" unter **Housekeeping → Speicherplatz**:

- Das ist der einzige Schritt in diesem Kapitel, der Dateien auf der
  Festplatte tatsächlich verändert: Die betroffene Archiv- bzw.
  Hot-Buffer-Datei wird ohne die markierten Zeilen neu geschrieben, die
  davon abhängigen Rollup-Werte werden neu berechnet. Sind in einem
  gesamten Archiv-Monat alle Werte als gelöscht markiert, wird die
  Monatsdatei (samt Rollup-Zeilen) komplett entfernt statt leer neu
  geschrieben.
- Eine Vorschau zeigt vorab, wie viele Zeilen tatsächlich entfernbar sind
  (aufgeschlüsselt nach laufendem Monat und Archiv), bevor der Schritt
  bestätigt wird.
- Danach sind die betroffenen Werte unwiederbringlich weg — auch mit einem
  neuen Backup lässt sich das nicht mehr innerhalb der App rückgängig
  machen (nur eine Wiederherstellung aus einem **älteren** Backup, das vor
  diesem Schritt erstellt wurde, brächte die Werte zurück).

### Werte ändern und hinzufügen

**Korrigieren** (einen bestehenden Wert bearbeiten) und **Hinzufügen**
(einen fehlenden Messpunkt manuell ergänzen) laufen technisch **anders**
als Löschen: Es handelt sich um direkte Schreibvorgänge, nicht um das oben
beschriebene Markieren-Modell.

> ⚠️ **Für Korrigieren und Hinzufügen gibt es kein "Rückgängig".** Anders
> als beim Löschen wird keine Markierung gesetzt, sondern der Wert sofort
> direkt in der Hot-Buffer- bzw. Archiv-Datei überschrieben bzw. ergänzt.
> Ein versehentlich falsch korrigierter oder falsch eingetragener Wert lässt
> sich nur durch eine erneute manuelle Korrektur beheben — oder, falls
> schon zu spät bemerkt, durch die Wiederherstellung eines vorherigen
> Backups. Vor umfangreicheren manuellen Korrekturen lohnt sich deshalb ein
> kurzer Blick auf **System → Backup / Restore**.

Bei "Korrigieren" wird bei mehreren Werten mit demselben Zeitstempel
(Duplikat) gezielt nur der erste zu diesem Zeitstempel gefundene Wert
angepasst, die übrigen bleiben unverändert. Ändert sich der Wert zwischen
Laden der Seite und Bestätigen des Korrigieren-Dialogs (z. B. weil er
zwischenzeitlich schon gelöscht wurde), passiert schlicht nichts — ohne
Fehlermeldung.

### Lücken, Duplikate, Wiederholungen und Zählerrückgänge im Detail

Die vier zusätzlichen Markierungen im Bereinigen-Tab (neben Ausreißern)
folgen jeweils einer eigenen, festen Regel:

| Kategorie | Regel | Was "Bereinigen" konkret tut |
| --- | --- | --- |
| **Lücke** | Der zeitliche Abstand zweier aufeinanderfolgender Werte überschreitet die je Entität eingestellte Schwelle (**Lücken-Erkennung**, in Minuten; "Aus" deaktiviert die Erkennung komplett; bei Entitäten mit Filter oder Auflösung zählen die Pausen zwischen empfangenen Werten, siehe [Lücken-Erkennung](#lücken-erkennung)) | Nur eine Markierung, keine automatische Aktion — Lücken werden angezeigt, nicht gelöscht |
| **Duplikat** | Zwei oder mehr Werte teilen sich exakt denselben Zeitstempel (nicht nur einen ähnlichen) | Der chronologisch zuerst gespeicherte Wert bleibt erhalten, alle weiteren zum selben Zeitstempel werden zum Löschen vorgeschlagen |
| **Wiederholung** | Ein Wert ist (nach Rundung auf die eingestellten Nachkommastellen) identisch zum zuletzt *behaltenen* Wert — dieselbe Regel, die auch beim Eintreffen neuer Werte laufend zur Verdichtung verwendet wird (siehe [Wertänderungsfilter](#entität-konfigurieren)) | Der erste Wert einer Serie gleicher Werte bleibt erhalten, alle folgenden werden vorgeschlagen — **außer** seit dem letzten behaltenen Wert sind bereits 6 Stunden vergangen (Lebenszeichenregel), dann bleibt auch ein unveränderter Wert erhalten |
| **Zählerrückgang** | Nur bei Zähler-Entitäten: ein Wert liegt niedriger als der unmittelbar vorherige behaltene Wert | Eine Markierung mit Einordnung (Vermutlich Fehlwert, Spitze davor, Vermutlich Reset, Noch offen), **niemals** ungefragt gelöscht — ein Rückgang kann ein echtes Ereignis sein (z. B. Zählertausch, Reset nach Neustart). Die planmäßige Nullung eines Tageszählers um Mitternacht zählt nicht |

Wichtig: Diese Markierungen schließen sich **nicht gegenseitig aus**. Ein
und derselbe Wert kann z. B. gleichzeitig als Ausreißer **und** als Teil
eines Duplikats markiert sein — die Auswahl **Markierung** über der Liste
wählt jeweils nur aus, welche Werte eine bestimmte Markierung tragen, sie
teilt die Liste nicht in getrennte, überschneidungsfreie Gruppen auf. Jeder
Eintrag der Auswahl nennt seine Trefferzahl im gewählten Zeitraum; Kategorien
ohne Treffer sind nicht wählbar.

## Datenqualität

Eine Seite für alle Entitäten statt jeder einzeln, unter **System → Housekeeping**
(Abschnitt „Datenqualität“, Knopf **Ansicht öffnen**), mit zwei Reitern:

- **Zu prüfen**: was in den letzten 30 Tagen falsch aussieht, zum Durchgehen.
- **Alle Befunde**: die Zählung über die gesamte Historie, zum Nachschlagen.

### Zu prüfen

Ausreißer und Zählerrückgänge melden einzelne Werte. Dieser Reiter fasst die der
letzten 30 Tage zu **Ereignissen** zusammen: eine Spitze am Zähler ist dort eine
Zeile, nicht ein Ausreißer und dazu ein Rückgang. Geprüft wird im Hintergrund,
neue Werte höchstens stündlich. Er öffnet mit **Offen** (falsche Werte und
„Bitte ansehen“); die Zahl am Reiter nennt, wie viele das sind.

**Zeitraum.** Rechts neben den Gruppen lässt er sich auf **Letzte 90 Tage** oder
**Letzte 12 Monate** stellen, z. B. um Altlasten aller Entitäten in einem Zug zu
markieren. Die älteren Werte werden erst dann gemessen, mit Fortschrittsanzeige;
bei vielen Entitäten dauert das etwas. Beim nächsten Öffnen gelten wieder 30
Tage, und auch die Zahl am Reiter meint immer die letzten 30 Tage.

**Gruppen**

- **Falsche Werte**: Spitze oder Aussetzer eines Zählers, oder ein Sensor, der
  einen bekannten Fehlercode meldet (z. B. −127 °C).
- **Bitte ansehen**: nicht sicher zu entscheiden, z. B. ein kurzer Sprung, ein
  Zähler, der auf einen älteren Stand zurückfällt, oder zu wenige Werte danach.
- **Kein Fehler**: Neustart eines Zählers, neues oder zeitweise anderes Niveau.
- **Erledigt**: was du markiert, ausgeglichen oder bestätigt hast.

Kommt dasselbe bei einer Entität mehrmals vor, steht es in einer Zeile
(„3-mal, zuletzt …“). Aufgeklappt zeigt sie das jüngste Ereignis.

**Ein Ereignis öffnen**

- Der **Verlauf** zeigt falsche Werte als rote Rauten, dicht liegende als roten
  Balken. Was außerhalb der Skala liegt, steht mit Pfeil und Wert am Rand. Der
  Wert mit Ring ist nur die **Folge**: Er ist richtig und wird nicht markiert.
- Daneben steht, was die Werte ausmachen: Verbrauch (Zähler) oder Mittelwert im
  gezeigten Zeitraum, mit und ohne sie.
- **Falsche Werte markieren** markiert genau diese Werte. Gelöscht wird nichts,
  **Rückgängig** holt sie zurück. In einem archivierten Monat ändern sich Tages-
  und Monatswerte erst nach der endgültigen Bereinigung.
- **Sprung ausgleichen** gibt es, wenn ein Zähler nach oben gesprungen ist und von
  dort weiterzählt. Verteilt er sich auf mehrere Messwerte, wird er als Ganzes
  ausgeglichen. Der Sprung zählt dann nicht mehr als Verbrauch, siehe
  [Bereinigen](#1-bereinigen).
- **Werte sind echt** oder **Zur Kenntnis genommen** ändert keine Daten, der
  Eintrag gilt als erledigt. Auf der Bereinigungsseite und unter „Alle Befunde“
  werden die Werte weiter als Ausreißer oder Rückgang angezeigt.
- **Neustarts nicht mehr melden** stellt den Zähler auf „Nur Fehlwerte melden“,
  **Rückgänge erlauben** auf „Erlauben“: Dann werden auch Aussetzer nicht mehr
  gemeldet.

**Alle falschen Werte auf einmal.** Gibt es mehrere Ereignisse mit sicher
falschen Werten, markiert **Alle … Werte markieren** sie zusammen. Ein Popup
nennt vorher die Ereignisse, **Rückgängig** nimmt alle zusammen zurück. „Bitte
ansehen“ ist nie dabei.

**Zähler mit eigener Regel** stehen eingeklappt unter der Liste: solche mit
erlaubten Rückgängen und solche, bei denen nur Fehlwerte gemeldet werden, je mit
**Wieder melden**, dazu Zähler, deren Fehlwerte automatisch markiert werden.

Bei vielen kurzen Sprüngen gibt es keinen Knopf zum Markieren: Die Werte sind
dann meist echt und die Schwelle ist zu streng. **Schwelle anpassen** führt zur
Konfiguration der Entität.

### Alle Befunde

**Duplikate, Zählerrückgänge, Ausreißer und Lücken** aller Entitäten auf einen
Blick, auch über die Meldung „Neue Befunde in der Datenqualität“ erreichbar. Die
Seite rechnet nichts selbst nach: Sie liest dieselben Gesamt-Zählungen, die auch
die Trefferzahlen auf der Seite **Werte bearbeiten** liefern — beide zeigen also
dieselben Zahlen, über die **gesamte Historie** der Entität.

**Aufbau**

- **Kennzahlen** oben: wie viele Entitäten betroffen sind (von allen) und die
  Summe je Befundtyp. Sie ändern sich weder mit der Suche noch mit dem Filter.
- **Statuszeile** darunter: „Alle n Entitäten gemessen · zuletzt vor spätestens …“.
  Läuft die Erstmessung noch, steht dort „n von m Entitäten gemessen“ mit einer
  Fortschrittsleiste; sind Messungen älter als sechs Stunden, nennt die Zeile
  deren Zahl.
  - **Neu messen** rechts in der Zeile misst alle Entitäten neu, die seit ihrer
    letzten Messung neue Werte bekommen haben; stille Entitäten bleiben
    unberührt. Die Messung läuft im Hintergrund, die Seite zeigt den Fortschritt
    und lädt danach neu.
- **Suche, Befund und Zeitraum**: nach Name oder ID suchen, auf einen
  Befundtyp einschränken und den Zeitraum wählen (7 Tage, 30 Tage, 1 Jahr,
  **Gesamt** — Standard). Sortiert wird per Klick auf eine Spaltenüberschrift;
  auf dem Telefon, wo die Überschriften fehlen, gibt es dafür eine eigene
  Auswahl **Sortierung**. Suche, Sortierung und Seite bleiben beim Blättern und
  beim Wechsel des Zeitraums erhalten.
- **Tabelle**: eine Zeile je Entität mit Befund, je Befundtyp eine Spalte, dazu
  **Stand** (wann die Zahlen zuletzt gemessen wurden). Ein Klick auf eine Zahl
  öffnet **Werte bearbeiten** der Entität mit dem passenden Filter; ein Klick
  auf die Zeile klappt die jüngsten Einzelbefunde auf (bis zu fünf je Typ, mit
  Begründung). Der Kreispfeil in der Spalte **Stand** (beim Darüberfahren, auf
  dem Telefon immer sichtbar) misst nur diese Entität neu. Jede Zeile hat ein
  Kontrollkästchen (das im Tabellenkopf wählt alle auf der Seite); die
  Auswahlleiste bietet **Neu messen** für die gewählten Entitäten.

**Farben** folgen derselben Regel wie in Werte bearbeiten (siehe
[Bereinigung](#bereinigung)): **Gelb** heißt, dass sich aufräumen lässt
(Duplikate, Zählerrückgänge, Ausreißer), **Grau** ist nur Information (Lücken).
Die Zählerrückgang-Zelle ist gelb, sobald die Zahl über null liegt — auch wenn
darunter nur planmäßige Resets stehen: Die Übersicht kennt nur die Zahl, die
Einordnung (Vermutlich Fehlwert, Spitze davor, Vermutlich Reset, Noch offen) sieht man erst
in Werte bearbeiten. Zähler mit **Rückgänge erlauben** zeigen kursiv „erlaubt“,
Zähler der Klasse `total` ein „n. a.“, weil Home Assistant sie sinken lassen
darf und sie deshalb nie auf Rückgänge geprüft werden.

**Duplikate entfernen (Sammelaktion).** Bei Zeitraum **Gesamt** erscheint
in der Auswahlleiste **Duplikate entfernen …**, sobald unter den gewählten
Entitäten welche mit Duplikaten sind (die übrigen bleiben unberührt). Es zeigt eine Vorschau je Entität; nach
dem Bestätigen steht das Ergebnis mit **Rückgängig** da. Wie beim Löschen in
Werte bearbeiten ist das zunächst ein Soft-Delete; der chronologisch zuerst
gespeicherte Wert bleibt erhalten. Rückgängig gilt je Entität nur für die
zuletzt gelöschte Charge, also den Lauf von eben. Für Ausreißer und Lücken gibt
es keine Sammelaktion: Ausreißer müssen einzeln angesehen werden, und Lücken
haben keine Zeilen zum Löschen. Sicher falsche Werte der letzten 30 Tage lassen
sich unter [Zu prüfen](#zu-prüfen) zusammen markieren.

**Wie gemessen wird.** Der Wartungsplaner rechnet im Hintergrund eine Entität
nach der anderen durch, innerhalb eines Zeitbudgets je Durchlauf. Eine
vorhandene Messung wird nur erneuert, wenn die Entität seitdem **neue Werte**
bekommen hat und die Messung mindestens sechs Stunden alt ist; stille
Entitäten gelten als aktuell und erscheinen deshalb nicht als „veraltet“. Neue
Entitäten erscheinen, sobald die Messung sie erreicht hat. Nach einem Update,
das die Zählung ändert, kann die erste Runde über alle Entitäten dauern.

**Meldung.** Eine Info-Meldung sagt, wie viele Befunde in wie vielen Entitäten
seit dem letzten Besuch der Seite dazugekommen sind. Sie lässt sich wie die
übrigen Hinweise stummschalten; beim ersten Besuch nach einem Update gibt es
keine.

## Housekeeping

Eigener Menüpunkt unter **System**, unterhalb Statistik — sammelt an einer
Stelle, was sonst leicht übersehen wird, mit derselben seitlichen Navigation
wie die Einstellungen:

| Bereich | Zeigt |
| --- | --- |
| **Datenqualität** | Ausreißer und Zählerrückgänge der letzten 30 Tage in drei Zahlen (Falsche Werte, Bitte ansehen, Kein Fehler); ein Klick öffnet [Zu prüfen](#zu-prüfen) mit dem passenden Filter. Darunter die Summen über die gesamte Historie mit dem Link zu [Alle Befunde](#alle-befunde) |
| **Ausreißer-Erkennung** | Alle Entitäten mit Ausreißer-Erkennung und die Beurteilung ihrer Schwelle (zu empfindlich, nicht geeignet, greift kaum, könnte feiner/gröber sein, passt, ausgeschaltet), mit den **Grenzfällen je 30 Tage** je Stufe, den **echten Fehlern** (Treffer, die auch bei 100× bleiben) und der empfohlenen Stufe (siehe [Ausreißer-Erkennung](#ausreißer-erkennung)). Filter über der Tabelle zeigen jeweils eine Beurteilung; sie startet mit **Eingeschaltet** (Schwelle nicht „Aus“), „Ausgeschaltet“ und „Alle“ bleiben wählbar. Übernommen wird, wo es eine abweichende Empfehlung gibt („zu empfindlich“, „könnte feiner sein“, „könnte gröber sein“): einzeln, mit Kontrollkästchen oder gesammelt mit **Empfehlungen übernehmen** (für die Zeilen des gewählten Filters, die eine abweichende Empfehlung haben). Mit dem Feld **Eigene Schwelle** und **Auf Auswahl setzen** oder **Auf alle setzen** (die Zeilen des gewählten Filters) setzt man eine frei gewählte Schwelle für mehrere Entitäten zugleich, z. B. um unter „Ausgeschaltet“ alle wieder einzuschalten. Weil dabei auch die alten Werte geprüft werden, kann danach einmal eine größere Zahl neuer Befunde gemeldet werden. Ein Popup zeigt vorher die Aufteilung und die betroffenen Entitäten, danach bietet ein Hinweis **Rückgängig** an, und die Zahlen werden neu gemessen. Bei „nicht geeignet“ führt ein Knopf zur Bereinigung. Das ändert nur die Einstellung, keine Daten. |
| **Lücken-Erkennung** | Alle Entitäten mit Methode (gespeicherte oder empfangene Werte), eingestellter Schwelle, Zahl der gefundenen Lücken (aus der Datenqualität, sortierbar, „–“ wenn noch nicht zur aktuellen Schwelle gemessen) und Beginn der Aufzeichnung (siehe [Lücken-Erkennung](#lücken-erkennung)). Dazu kommen die empfohlene Schwelle und die Beurteilung der aktuellen (siehe [Lücken-Erkennung](#lücken-erkennung)). Mit Kontrollkästchen und **Empfehlung übernehmen** oder **Empfehlungen übernehmen** (alle zu empfindlichen und nicht geeigneten) übernimmt man die Empfehlung; mit dem Feld **Eigene Schwelle** und **Auf Auswahl setzen** oder **Auf alle setzen** setzt man eine frei gewählte Schwelle für mehrere Entitäten zugleich (oder schaltet die Erkennung aus); ein Popup zeigt vorher die Aufteilung und die betroffenen Entitäten, danach bietet ein Hinweis **Rückgängig** an, und die Lücken werden neu gemessen. Das ändert nur die Einstellung, keine Daten. |
| **Inaktive Entitäten** | Entitäten ohne neuen Wert seit einem wählbaren Schwellwert (1 bis 30 Tage; manuell abgelesene Zähler erst nach 40 Tagen). Nie empfangene Entitäten erscheinen unabhängig vom Schwellwert immer. Meist harmlos (Standby, seltener Sensor), aber ein früher Hinweis auf eine tote Integration oder eine umbenannte/entfernte HA-Entität. |
| **Duplikate** | Archivweit erkannte doppelte Zeitstempel der letzten 30 Tage, je Entität — derselbe stündliche Hintergrund-Schnappschuss, der auch die Meldung „Duplikate gefunden" auslöst. Entfernbar über „Duplikate automatisch entfernen" auf der jeweiligen Bereinigungs-Seite oder mit dem Schalter **Automatisch entfernen** im Kopf des Abschnitts (siehe unten). |
| **Speicherplatz** | Freier Speicherplatz auf dem Host-Dateisystem (Kachel mit Auslastungsbalken — andere Frage als die Zahlen unten, nicht Zeitarchivs eigener Speicherverbrauch). Knopf „Speicher prüfen" löst zwei getrennt ausgewiesene Prüfungen auf einmal aus: **Indexkonsistenz** (stimmt der abgeleitete Index-Cache mit Archiv/Hot Buffer überein — Abweichungen sind über „Index reparieren" behebbar) und **Datenintegrität** (sind die Rohdaten im Hot Buffer selbst noch lesbar — beschädigte Zeilen entstehen fast immer durch einen unsauberen Neustart, Stromausfall oder harten Kill, und sind nicht reparierbar; betroffene Entität und Monat werden aufgelistet, der Wert bleibt unwiederbringlich verloren). Eine leere Archivdatei (0 Bytes, etwa nach einem harten Abbruch beim Schreiben) blockiert dabei weder Neuaufbau noch Abgleich noch das Energiedashboard: Sie wird wie eine fehlende Datei übersprungen. Darunter: markierte Datensätze endgültig aus Hot Buffer und Archiv entfernen. Der Knopf „Markierte Datensätze anzeigen" listet sie vorher durchsuchbar auf — erst je betroffene Entität mit Anzahl und letztem Markierungszeitpunkt (Suchfeld, Paginierung), ein Klick auf eine Zeile zeigt darunter im selben Dialog die einzelnen markierten Zeitpunkte samt Wert. Rein lesend: das eigentliche Rückgängigmachen einer einzelnen Markierung läuft weiterhin über die Entität selbst (siehe [Bereinigung](#bereinigung)). Darunter der Schalter für die automatische Bereinigung (standardmäßig aus) und das Mindestalter der Löschmarkierung dafür — entfernt nur Markierungen, die mindestens so lange her sind, damit „Rückgängig" für eine gerade erst gelöschte Zeile nicht ins Leere läuft. Meldet die Vorschau „Löschmarkierungen ohne passende Rohdatenzeile", war die zugehörige Rohdatenzeile bereits durch eine Verdichtung oder eine abgelaufene Aufbewahrung entfernt worden — beide räumen die betroffenen Markierungen seitdem selbst mit auf, diese Zahl geht mit der Zeit gegen 0. |
| **Aufbewahrung** | Übersicht aktuell fälliger und bereits gelöschter Datensätze; Vorschau fälliger Löschungen; Zeitplan für automatische Durchsetzung (täglich oder wöchentlich mit Wochentag); Lauf-Historie. |
| **Verdichten** | Schalter für die automatische, rückwirkende Verdichtung archivierter Monate (standardmäßig aus) und das Mindestalter dafür — betrifft nur Entitäten mit gesetztem Verdichtungsziel (siehe [Entität konfigurieren](#entität-konfigurieren)). Die manuelle Verdichten-Aktion liegt dagegen bei der jeweiligen Entität selbst, im Bearbeitungsbereich. |
| **Aktivität** | Die letzten Korrektur-, Hinzufügen-, Bereinigen-, Verdichten- und Aufbewahrung-Vorgänge in einer Liste, mit Entität, Auslöser (manuell/automatisch), Zeilenzahl und Status — filterbar nach Entität, Aktionstyp, Status und Zeitraum. Ein Klick auf eine Verdichten- oder Bereinigen-Zeile zeigt ihr Detail (Zielauflösung, betroffener Zeitraum, Zeilen vorher/nachher). Backup steht dort nicht mit drin — es betrifft die ganze Installation, nicht einzelne Datensätze. |
| **Rotation** | Entitäten mit noch nicht archiviertem Vormonat (passiert normalerweise automatisch beim nächsten empfangenen Wert) — bei Bedarf manuell nachziehbar, z. B. wenn eine Entität längere Zeit keine Werte mehr gesendet hat. |
| **Ungenutzte Elemente** | Charts und Tabellen, die in keinem Dashboard angepinnt sind — direkt öffnen oder löschen. Verschwindet automatisch aus der Liste, sobald irgendwo angepinnt. |

Jeder Bereich verlinkt aus der passenden Systemmeldung (siehe unten), falls
gerade etwas ansteht — Housekeeping selbst muss dafür nicht regelmäßig
aufgesucht werden.

**Woher die Ausreißer-Beurteilung kommt:** Sie zu ermitteln heißt, die komplette
Historie einer Entität zu lesen — für alle Entitäten auf einmal wäre das bei
jedem Seitenaufruf zu teuer. Zeitarchiv rechnet deshalb im Hintergrund eine
Entität nach der anderen durch und frischt jede etwa alle sechs Stunden auf.
Wer nicht warten will, findet auf der Konfigurationsseite der Entität den Knopf
**Jetzt prüfen**. „Noch keine Empfehlung“ mit dem Grund „noch nicht gemessen“
heißt also: Die Messung kommt noch. Nach einem Update wird einmal jede Entität
neu gemessen, bei großen Historien dauert das.

### Was gerade läuft

Manche Aktionen dauern spürbar: ein Symcon-Probelauf über ein paar hundert
Variablen braucht Minuten, eine Bereinigung über viele Jahre Historie
Sekunden bis Minuten. Damit dabei nie unklar ist, ob noch etwas passiert,
zeigen sie ihren Stand — je nachdem, wo sie ausgelöst werden — an bis zu drei
Stellen:

- **Am Knopf.** Er wird für die Dauer der Anfrage blass, bekommt einen kleinen
  rotierenden Ring und lässt sich nicht ein zweites Mal drücken. Dauert es
  länger als drei Sekunden, zählt im Knopf zusätzlich eine Uhr mit.
- **Unter dem Knopf.** Wo es eine ehrliche Zahl gibt (importierte Zeilen,
  geprüfte Variablen, bereinigte Monate), erscheint ein Fortschrittsbalken mit
  „X von Y". Gibt es keine verlässliche Gesamtzahl, zeigt die Anzeige bewusst
  nur die bisher erreichte Zahl, statt eine Prozentangabe zu schätzen — und wo
  es überhaupt nichts zu zählen gibt (Indexprüfung, Rotation), bleibt es beim
  Knopf.
- **An der Glocke.** Ein zweites, farbiges Abzeichen **links** an der Glocke
  (das rote rechts bleibt den Problemen vorbehalten), und im Panel darüber
  der Abschnitt **Läuft gerade** mit Vorgang, aktuellem Schritt und, wo
  vorhanden, Balken. Es blitzt kurz auf, wenn ein Vorgang beginnt oder fertig
  wird — nicht dauerhaft. Laufen mehrere gleichzeitig, steht ihre Anzahl im
  Abzeichen.

Die Glocke ist dabei die verlässlichste Stelle: Nur sie kennt alle zwölf
Vorgänge, und die laufen im Hintergrund weiter, auch wenn die Seite
gewechselt oder der Tab geschlossen wird. Und einige
von ihnen — Backup, Bereinigung, Aufbewahrung, Rotation, Index-Optimierung —
pausieren für ihre Dauer alle anderen Schreibzugriffe, einschließlich der
Aufnahme aus Home Assistant. Reagiert Zeitarchiv scheinbar grundlos träge,
steht die Erklärung dort.

Drei dieser Vorgänge starten von selbst, ohne dass jemand etwas gedrückt hat:
die Speicherindex-Prüfung kurz nach dem Start der App, der nachträgliche
Aufbau der Stunden-Auswertung nach einer Änderung im Energiedashboard, und
die Neuberechnung der Aggregate, wenn Home Assistant für eine Entität
plötzlich einen anderen Messwerttyp liefert. Auch sie stehen in der Liste.

### Systemmeldungen

Das Meldungs-Center (Glocke in der Kopfzeile) sammelt Hinweise, die
automatisch verschwinden, sobald ihre Ursache behoben ist — kein eigener
Erledigt-Status nötig. Neben Update-Verfügbarkeit, empfohlener
Index-Optimierung und fehlgeschlagenen Backup-/Aufbewahrung-Läufen prüft
Zeitarchiv unter anderem:

- Speicherindex-Prüfung unvollständig oder mit gefundenen (meist bereits
  automatisch reparierten) Abweichungen
- Beschädigte Rohdaten im Hot Buffer gefunden (unwiederbringlich verlorene
  Zeilen, meist nach einem unsauberen Neustart)
- Wartungsplaner oder Speicherindex-Hintergrundabgleich reagiert länger
  als 5 Minuten nicht mehr (Selbstheilungs-Schutz)
- Kein automatischer Backup-Zeitplan aktiv
- Aufbewahrung für Entitäten konfiguriert, aber die automatische Durchsetzung
  ausgeschaltet
- Letzter Import fehlgeschlagen oder nur teilweise abgeschlossen
- Endgültige Bereinigung möglich, Duplikate gefunden, Rotation ausstehend
- Inaktive Entitäten, dreistufig nach Alter (1/3/7 Tage, mit steigendem
  Schweregrad; manuell abgelesene Zähler erst nach 40 Tagen)
- Als „Historisch“ markierte Entitäten, die seit der Markierung wieder Werte
  geliefert haben
- Die Schwelle der Ausreißer-Erkennung passt bei mindestens einer Entität nicht
  (zu empfindlich, oder auch bei 100× viele Treffer). Eine einzige Meldung für
  die ganze Installation, auch bei hundert betroffenen Entitäten: sie nennt die
  Anzahl je Art und führt zur Liste (siehe [Housekeeping → Ausreißer-Erkennung](#housekeeping)).
  Reine Auskunft, deshalb stummschaltbar
- Tageslastprofil im Energiedashboard wird nach einer Konfigurationsänderung
  noch rückwirkend vervollständigt
- Freier Speicherplatz auf dem Host-Dateisystem wird knapp (zweistufig:
  Warnung/kritisch) — andere Frage als Zeitarchivs eigener Speicherverbrauch
- Entpackte Import-Quelldaten liegen noch im Datenverzeichnis (ab 100 MB und
  frühestens einen Tag nach der letzten Änderung). Sie bleiben absichtlich
  liegen, damit sich Zuordnung und Probelauf ohne erneuten Upload wiederholen
  lassen — nach einem abgeschlossenen Import lassen sie sich unter **Import**
  mit „Daten löschen" entfernen. Reine Auskunft, deshalb stummschaltbar
- Verbundene Home-Assistant-Integration ist veraltet oder eine neuere Version
  ist verfügbar (getrennt nach Bugfix/Funktionsupdate)

Alle Meldungen außer echten Fehlern lassen sich über das 🔕-Icon
stummschalten (1 Stunde bis dauerhaft) — einsehbar und vorzeitig
zurückholbar unter **Einstellungen → Meldungen**.

### Tipps

Im Meldungs-Center rotiert außerdem ein kurzer Praxis-Tipp zu Funktionen der
App — 30 Tipps insgesamt, täglich wechselnd. Unter **Einstellungen →
Meldungen** lässt sich die Tipp-Anzeige komplett abschalten oder ein Dialog
mit allen Tipps und ihrem aktuellen Status öffnen; darin lässt sich der
gerade aktuelle Tipp für den Rest des Tages ausblenden, ohne die Rotation zu
unterbrechen.

## Import und Export

Erreichbar über **Import** mit den Reitern Home Assistant (zuerst geöffnet), Symcon,
VictoriaMetrics, InfluxDB, CSV-Datei und Reports:

### Symcon

ZIP des `db`-Ordners hochladen, optional eine `settings.json` für Namen und
Einheiten ergänzen. Danach: Variablen prüfen und den gewünschten
Home-Assistant-Entitäten zuordnen. Weichen Quell- und Zieleinheit
voneinander ab (z. B. `klx` in Symcon vs. `lx` in Home Assistant), erscheint
ein Hinweis und ein Umrechnungsfaktor kann angegeben werden (hier `1000`).
Vor dem eigentlichen Import lässt sich die Zuordnung noch einmal prüfen.

Bereits abgeschlossene Monate mit vorhandener Archivdatei werden ohne
**Archivlücken füllen** komplett übersprungen, auch wenn sie tatsächlich
Lücken enthalten — siehe „Duplikatschutz" weiter unten.

### CSV

Trennzeichen sowie Zeit-, Wert- und Zielspalte frei zuordnen, das Ergebnis
vor dem eigentlichen Import prüfen (Vorschau der ersten Zeilen mit erkannten
Werten).

Ist das Ziel ein Zähler, erwartet der Import laufende Zählerstände. Enthält die
Datei stattdessen Summen je Zeitraum (z. B. Monatserträge), speichert **Werte
sind Summen je Zeitraum … als laufenden Zählerstand speichern** sie als
Zählerstand. Die Option gibt es nur für Zähler: Bei einem Sensor, Schalter oder
einer Zustands-Entität als Ziel ist sie ausgegraut und nicht gesetzt, weil die
Werte sonst aufaddiert würden. Auch der Server prüft das für jede Zielspalte.

### Home Assistant

Bestehende Recorder-Daten direkt aus der laufenden Home-Assistant-Instanz
übernehmen, ohne Symcon oder eine hochgeladene Datei. Zur Auswahl stehen nur
Entitäten, die bereits in Zeitarchiv bekannt sind — also von der
Home-Assistant-Integration konfiguriert wurden und mindestens einen
Live-Wert übertragen haben.

Der empfohlene **Vollimport** verbindet beide Quellen automatisch. Die
Einzelmodi bleiben für gezielte Importe verfügbar:

- **Vollimport:** ermittelt zuerst die tatsächlich verfügbare Rohhistorie und
  ergänzt davor die ältere Stundenstatistik. Die Schnittstelle wird
  für jede Entität einzeln auf die nächste volle Stunde ab dem ersten
  abgerufenen Rohwert gelegt — aber nur, wenn die Statistik dort lückenlos
  bis zu dieser Stunde reicht. Der letzte bekannte Rohzustand wird an dieser
  Grenze fortgeführt; Statistik-Buckets enden exakt davor. Besteht zwischen
  den beiden HA-Quellen selbst eine Lücke, wird nicht gerundet: die Grenze
  liegt dann exakt beim ersten verfügbaren Rohwert, damit Zeitarchiv diese
  Lücke nicht künstlich vergrößert. So erzeugt Zeitarchiv nie eine
  Überschneidung und vergrößert nie eine bestehende Lücke zwischen den
  Quellen.

- **Rohhistorie:** Einzelmesswerte über die Home-Assistant-REST-API. Home
  Assistant hält diese standardmäßig aber nur einige Tage vor, deckt also
  nur die jüngste Vergangenheit ab.
- **Langzeitstatistik:** von Home Assistant per Voreinstellung dauerhaft
  aufbewahrte Stunden-/Tagesaggregate (Mittelwert bzw. fortlaufende Summe,
  je nachdem was die Entität in Home Assistant führt) über die
  Home-Assistant-WebSocket-API — deckt damit auch deutlich ältere
  Zeiträume ab, allerdings nur als Aggregat statt als Einzelmesswert. Steht
  nur für Entitäten mit Home-Assistant-`state_class` zur Verfügung (i. d. R.
  `sensor.*`-Entitäten), erkennbar an der Markierung "Nicht unterstützt" in
  der Spalte "Art" bei allen anderen.

Ablauf: Importmodus und Zeitraum wählen (die verfügbaren Voreinstellungen unterscheiden
sich je nach Quelle — bei Langzeitstatistik steht z. B. zusätzlich "Letztes
Jahr" zur Verfügung), optional "Verfügbarkeit prüfen" für eine Vorschau,
welche Entitäten in Home Assistant tatsächlich Daten der gewählten Quelle
haben und für welchen Zeitraum. Geprüft werden die markierten Entitäten; ist nichts markiert, alle
angezeigten, also bei aktivem Filter nur die Treffer. Die Auswahl bleibt dabei
unverändert, die Prüfung markiert nichts. Das
Prüfergebnis bleibt je Quelle/Auflösung erhalten — auch nach einem
Seitenwechsel oder einem Wechsel zwischen
Vollimport, Rohhistorie und Langzeitstatistik, bis zum nächsten Neustart des Add-ons.
Ein Status-Chip rechts neben "Verfügbarkeit prüfen" zeigt den laufenden
Prüfstatus und anschließend den Zeitpunkt der letzten Prüfung; ab 15 Minuten
erscheint ein Hinweis, dass der Stand veraltet sein könnte.

Die Tabelle zeigt je Entität Typ, Einheit, Kategorie und Raum (beide nur,
wenn es Kategorien bzw. Räume gibt), „Art“ und „Verfügbar“ aus der
Verfügbarkeitsprüfung, den **Status**, den **letzten Import** und optional den
**Importmodus**. Über „Spalten“ lassen sich Spalten ein- und ausblenden (die
Auswahl wird pro Browser gemerkt, der Importmodus ist zunächst ausgeblendet);
ein Klick auf eine Überschrift sortiert.

- **Status:** „Nicht geprüft“, nach „Verfügbarkeit prüfen“ „Daten vorhanden“ oder
  „Keine Daten“, nach einer Vorschau „Importierbar“ (mit der Zahl neuer Zeilen),
  „Vollständig“ (nichts mehr zu importieren), „Keine Daten“ oder „Fehler“. Das
  Ergebnis der Vorschau hat Vorrang vor dem der Prüfung.
- **Letzter Import:** Zeitpunkt des letzten abgeschlossenen Imports der
  Entität, egal ob aus Home Assistant, CSV, Symcon, VictoriaMetrics oder
  InfluxDB; „nie“, wenn es keinen gibt. Er bleibt auch erhalten, wenn der
  zugehörige Report gelöscht wird. Aufsteigend sortiert stehen die nie
  importierten Entitäten oben. Der **Importmodus** nennt die Art dieses Imports.
- **Filter:** Chips über der Tabelle mit Zähler: „Nie importiert“, „Daten
  vorhanden“ (nach Prüfung oder Vorschau) sowie „Importierbar“, „Vollständig“
  und „Fehler / keine Daten“ (nach einer Vorschau). Die Chips lassen sich
  kombinieren: „Nie importiert“ und „Daten vorhanden“ ergeben genau die
  Entitäten, die noch fehlen. Das Menü **Auswahl ▾** daneben filtert nach
  Kategorie, Raum und Typ und sieht aus wie das Filtermenü der Entitätenliste:
  Chips je Gruppe, **Zurücksetzen** und die Zahl der Treffer. Es gilt für die
  Tabellen von Home Assistant, VictoriaMetrics und InfluxDB. Suche, Filter,
  Sortierung und Seite bleiben erhalten, wenn die Tabelle nach Prüfung oder
  Vorschau neu gezeichnet wird.
- **Markieren:** Die Kopf-Checkbox markiert die Zeilen der aktuellen Seite,
  „Alle gefilterten markieren“ alle Treffer von Suche und Filtern, auch auf
  anderen Seiten (und hebt die Markierung wieder auf).

Die Vorschau (Dry Run) holt wie der Import die Daten je Entität aus Home
Assistant und läuft deshalb im Hintergrund mit Fortschrittsanzeige (Entität für
Entität); sie schreibt nichts. Ihr Ergebnis steht als Status in der Tabelle, die
ausführliche Liste je Entität darunter eingeklappt unter „Details zur Vorschau“.

Beim Vollimport werden Roh- und Statistikzeitraum getrennt gewählt. Der Dry
Run weist je Entität beide verwendeten Bereiche, die berechnete Schnittstelle,
bewusst verworfene Übergangswerte und den fortgeführten Rohwert-Anker aus.
Entitäten ohne Langzeitstatistik werden weiterhin vollständig mit ihrer
verfügbaren Rohhistorie importiert; ein Ausfall einer Quelle verhindert nicht,
dass erfolgreich abgerufene Werte der anderen Quelle verarbeitet werden.

Der laufende Kalendermonat wird unabhängig vom bereits vorhandenen
Datenbestand immer automatisch in den Hot Buffer importiert. Ohne die Option
"Archivlücken füllen" wird ein bereits abgeschlossener Monat mit
vorhandener Archivdatei komplett übersprungen — wie bei Symcon und CSV
(siehe „Duplikatschutz" weiter unten). Erst mit aktivierter Option werden
solche Monate zeilenweise um fehlende Zeitstempel ergänzt; vorhandene
Zeitstempel und Werte bleiben dabei unverändert.

Nach einem Dry Run kann eine Debug-Datei als ZIP heruntergeladen werden. Sie
enthält alle für die Diagnose relevanten abgerufenen, übernommenen und
verworfenen Werte samt Gründen, Quellenbereichen und Schnittstelle,
Monatszuordnung, Importplan und aktuellem
Archiv-/Hot-Buffer-Zustand. Zugangstoken und Autorisierungsheader werden nicht
aufgenommen. Da der Export dennoch Messwerte und Entitätsmetadaten enthält,
sollte er nur gezielt weitergegeben werden.

Dieser Import benötigt die Add-on-Berechtigung `homeassistant_api` sowie
eine Home-Assistant-Installation mit Supervisor (steht bei Home Assistant
Container nicht zur Verfügung).

### VictoriaMetrics

Einmaliger Import der Historie aus **VictoriaMetrics**, in die die
Home-Assistant-Integration `influxdb` geschrieben hat.

**Voraussetzung:** Die Messreihen müssen nach der Entität benannt sein, z. B.
`sensor.wohnzimmer_temperatur_value`. Das ist der Fall, wenn die Daten mit
dieser Einstellung in der `influxdb`-Konfiguration von Home Assistant
geschrieben wurden:

```yaml
influxdb:
  measurement_attr: entity_id
```

Ohne sie heißen die Messreihen anders, meist nach der Einheit, und der Import
findet keine Daten. Nachträglich gesetzt wirkt sie nur auf neue Werte.

Ablauf: Adresse prüfen, Zeitraum wählen, Entitäten markieren, optional
„Verfügbarkeit prüfen“, Vorschau (Dry Run), Import starten.

- **Adresse:** Als Vorgabe steht der interne Add-on-Hostname. Er enthält einen
  installationsabhängigen Teil und lässt sich anpassen. Eine Anmeldung mit
  Benutzer und Passwort ist nicht vorgesehen.
- **Verbindung prüfen:** Meldet auch, wenn die Adresse stimmt, aber keine
  Messreihen mit der Endung `_value` vorhanden sind. Ob sie nach der Entität
  benannt sind, zeigt erst „Verfügbarkeit prüfen“.
- **Zuordnung:** Zur Auswahl stehen Entitäten, die bereits mindestens einen
  Live-Wert an Zeitarchiv übertragen haben. Gesucht wird über die Entitäts-ID,
  nicht über den Anzeigenamen. Werte unter einer früheren Entitäts-ID werden
  nicht gefunden.
- **Werte:** Gelesen werden die gespeicherten Zahlenwerte, keine verdichteten
  Werte; Ein/Aus liegt als 1/0 vor. Zustands-Entitäten mit Text lassen sich
  nicht importieren.
- **Große Mengen:** „Gesamte Historie“ reicht höchstens 10 Jahre zurück; Älteres
  über „Eigener Zeitraum“ holen. Je Entität sind höchstens 10 Mio Werte pro
  Import möglich, darüber den Zeitraum aufteilen.
- **Abbrechen:** Der Import läuft im Hintergrund, die Seite darf verlassen
  werden. Beim Abbrechen bleiben bereits geschriebene Entitäten erhalten.
- **Einmalig:** Es wird nicht fortlaufend synchronisiert. Vorhandene
  Zeitstempel und Werte werden nie ersetzt; abgeschlossene Monate mit
  vorhandenem Archiv ergänzt nur die Option „Archivlücken füllen“ (siehe
  [Duplikatschutz](#duplikatschutz)).

### InfluxDB

Einmaliger Import der Historie aus einer eigenständigen **InfluxDB 1.x**, in
die die Home-Assistant-Integration `influxdb` geschrieben hat (InfluxDB 2.x
und 3.x werden nicht unterstützt).

Ablauf: Adresse und Datenbank prüfen, bei Bedarf Benutzer und Passwort
eintragen, Zeitraum wählen, Entitäten markieren, optional „Verfügbarkeit
prüfen“, Vorschau (Dry Run), Import starten.

- **Adresse:** Als Vorgabe steht der interne Add-on-Hostname. Er enthält einen
  installationsabhängigen Teil und lässt sich anpassen. Bei einer https-Adresse
  mit selbstsigniertem Zertifikat die Option „Zertifikat prüfen“ abschalten.
- **Retention Policy:** Ohne Auswahl liest InfluxDB nur die Standard-Policy
  der Datenbank (meist `autogen`). Liegen Langzeitdaten in einer weiteren
  Policy, zeigt „Verbindung prüfen“ alle Policies der Datenbank zur Auswahl:
  eine einzelne Policy oder „Alle Retention Policies“. Bei „Alle“ werden gleiche
  Zeitstempel aus mehreren Policies beim Import zu einem Punkt zusammengeführt;
  die Punktzahl der Vorschau kann bei Überschneidungen höher ausfallen.
- **Rücksetzende Zähler:** Ein Zähler, der sich je Tag, Monat oder Jahr auf 0
  zurücksetzt (z. B. ein Verbrauchszähler-Helfer) und verdichtet vorliegt,
  braucht die 0 am Anfang jeder Periode, sonst geht Verbrauch verloren. Die
  Vorschau fragt dafür je Zähler den **Reset-Zyklus** ab (aufsummiert, täglich,
  monatlich, jährlich) und schlägt einen aus dem Muster der Rücksprünge vor.
  Bei nur einem Wert je Monat oder Jahr ist kein sicherer Vorschlag möglich.
  Ein aufsummierter Zähler darf keine Startwerte bekommen, sonst zählte sein
  ganzer Stand in jeder Periode als Verbrauch. Ergänzt wird nur mit der Auswahl
  aus der Vorschau: Ein Import ohne Vorschau ergänzt nichts. Nach einer Änderung
  der Auswahl die Vorschau erneut ausführen. Damit die Rücksprünge nicht
  gemeldet werden, in der Konfiguration des Zählers die Rückgänge erlauben.
- **Zugangsdaten:** Benutzer und Passwort sind optional. Das Passwort wird
  nicht gespeichert, steht in keinem Importbericht und wird nur für die Dauer
  der Abfrage im Speicher gehalten. Nach dem Neuladen der Seite muss es neu
  eingegeben werden.
- **Zuordnung:** Zur Auswahl stehen Entitäten, die bereits mindestens einen
  Live-Wert an Zeitarchiv übertragen haben. Gesucht wird über Domain und
  Entitäts-ID, nicht über den Anzeigenamen. Eine umbenannte Entität oder eine
  mit gewechselter Einheit liegt in InfluxDB in mehreren Messreihen; sie
  werden zu einer Zeitreihe zusammengeführt.
- **Werte:** Gelesen werden die gespeicherten Rohwerte, keine verdichteten
  Werte. Zustands-Entitäten werden über ihren Text abgebildet.
- **Große Mengen:** Die Entitäten werden nacheinander abgerufen und
  geschrieben. Der Import läuft im Hintergrund mit Fortschritt je Entität und
  darf die Seite verlassen. Bricht er ab, bleiben die bis dahin geschriebenen
  Entitäten erhalten; ein erneuter Import ergänzt nur Fehlendes.
  - **Abschnitte:** Hat eine Entität sehr viele Werte (Richtwert: mehr als
    2 Mio), wird sie automatisch in Abschnitte aus ganzen Monaten geteilt und
    abschnittsweise abgerufen und geschrieben. Die Anzeige nennt den Abschnitt
    und seinen Zeitraum, der Bericht die Zahl der Abschnitte. Ein früher nötiges
    Aufteilen von Hand (z. B. quartalsweise) entfällt. Ein einzelner Monat
    mit mehr als 10 Mio Werten wird weiterhin abgewiesen.
  - **Abbrechen:** Der Knopf „Abbrechen“ in der Fortschrittsanzeige beendet den
    Import vor dem nächsten Abschnitt. Der laufende Schreibvorgang wird noch
    fertiggestellt; bereits geschriebene Monate bleiben, ein erneuter Import
    überspringt sie.
- **Einmalig:** Es wird nicht fortlaufend synchronisiert. Vorhandene
  Zeitstempel und Werte werden nie ersetzt.

### Reports

Jeder tatsächlich ausgeführte Import (Symcon, CSV oder Home Assistant)
bleibt hier mit Quelle, Zuordnung, Laufzeit, importierten und
übersprungenen Datensätzen sowie eventuellen Fehlern nachvollziehbar. Reine
Vorschauen (z. B. "Verfügbarkeit prüfen") erzeugen keinen Report. Die Liste
lässt sich nach Quelle und Status filtern (wirkt sofort bei Auswahl) und
nach jeder Spalte sortieren; ein Klick auf eine Zeile öffnet die
Detailansicht mit JSON-Download. Reports sind seitenweise darstellbar und
lassen sich gesammelt löschen, wenn sie nicht mehr benötigt werden.
Home-Assistant-Reports unterscheiden beim Vollimport Rohhistorie und
Langzeitstatistik und weisen neu archivierte Werte, Ergänzungen des laufenden
Monats, gefüllte Archivlücken sowie aus einem unzulässigen aktuellen Archiv in
den Hot Buffer gerettete Werte getrennt aus.

#### Duplikate automatisch entfernen

Der Schalter **Automatisch entfernen** im Abschnitt „Duplikate“ (Housekeeping) lässt den stündlichen Lauf doppelte Zeitstempel der letzten 30 Tage selbst zur Löschung markieren. Er ist standardmäßig **aus**.

- **Einschalten:** Ein Klick auf den Schalter zeigt zuerst eine Bestätigung mit Vorschau: wie viele Duplikate der erste Lauf entfernen würde, bei welchen Entitäten, und welche die Automatik nicht anfasst. Der erste Lauf räumt die letzten 30 Tage auf, danach nur noch, was neu dazukommt.
- **Modus:** „Nur bei gleichem Wert“ (Standard) entfernt Zeilen mit gleichem Zeitstempel *und* gleichem Wert, dabei geht nichts verloren. „Auch bei abweichenden Werten“ lässt je Zeitstempel den größten Wert stehen, wie der Knopf auf der Bereinigungs-Seite. Zähler mit „Rückgänge erlauben“ behandelt die Automatik immer nur bei gleichem Wert, Zustands-Entitäten nie.
- **Nichts wird endgültig gelöscht:** Die Werte werden wie bei der manuellen Bereinigung markiert (Reiter „Markiert“ der Entität, Herkunft „Duplikate · Automatik“). Unter **Letzte automatische Läufe** nimmst du einen Lauf als Ganzes oder je Entität zurück; zurückgenommene Zeitstempel werden nicht erneut entfernt. Das geht, bis die automatische Bereinigung markierte Werte endgültig entfernt.
- **Meldung:** Jeder Lauf mit Fund erscheint als Meldung in der Glocke; sie verschwindet nach dem Besuch von Housekeeping.
- **Ausnahme je Entität:** Mit **Ausnehmen** in der Tabelle oder in der Konfiguration der Entität („Duplikate automatisch entfernen“) bleibt eine Entität davon ausgenommen; ihre Duplikate lassen sich weiter von Hand entfernen.
- **Sicherung:** Findet ein Lauf (nach dem ersten) bei einer Entität mehr als 500 Duplikate, hält die Automatik für sie an, markiert nichts und meldet das: so viele neue Duplikate deuten meist auf ein Problem an der Quelle. **Fortsetzen …** räumt die Entität dann auf Wunsch sofort auf. Ein Lauf markiert höchstens 20.000 Werte; der Rest kommt im nächsten Lauf.

Neue Duplikate entstehen im laufenden Betrieb kaum: der Ingest verwirft einen zweiten Wert zu einem vorhandenen Zeitstempel (siehe „Duplikatschutz“). Die Automatik betrifft vor allem Altbestände und Sonderfälle wie Wiederherstellung oder Rückführung aus dem Archiv.

### Duplikatschutz

Der laufende Kalendermonat landet immer im Hot Buffer und wird dabei
zeilenweise dedupliziert: nur Zeitstempel, die dort noch nicht vorhanden
sind, werden ergänzt.

Für bereits abgeschlossene Archivmonate gilt bei allen Quellen dasselbe:
Existiert für einen Monat bereits eine Archivdatei, wird der gesamte Monat
übersprungen — auch wenn er tatsächlich Lücken enthält. Mit der Option
**Archivlücken füllen** lässt sich das gezielt aufheben: dann werden auch
abgeschlossene Monate um fehlende Zeitstempel ergänzt.

In allen Fällen gilt: vorhandene Messpunkte derselben Entität und desselben
Zeitstempels werden übersprungen — auch bei abweichender Event-ID — und
niemals ersetzt. Ein erneuter Symcon- oder CSV-Upload derselben Quelle
dupliziert also nichts, ebenso wenig ein wiederholter Home-Assistant-Import
über denselben Zeitraum.

Sollen Werte durch einen neuen Import **ersetzt** werden (zum Beispiel Zähler
in MWh, die früher auf 1 kWh gerundet importiert wurden), müssen die alten erst
weg:

1. Bei Zählern in MWh zuerst die Integration aktualisieren, sonst kommen weiter
   gerundete Werte dazu.
2. Backup anlegen.
3. Unter [Datenverwaltung](#datenverwaltung) der Entität **Alle Werte löschen**.
4. Neu importieren.

Zurück kommt nur, was die Quelle noch hat. Home Assistant behält
Rohwerte in der Voreinstellung etwa 10 Tage, davor gibt es nur Stundenwerte aus
der Langzeitstatistik.

Ohne das Löschen ergänzt ein Import feine Werte zwischen den gerundeten. Liegt
einer davon nur wegen der Rundung hinter seinem Nachbarn, übernimmt er dessen
Stand, damit kein zusätzlicher Verbrauch entsteht.

### CSV-Export

Unter **System → Export** führt ein Assistent in vier Schritten zur Datei:

1. **Entitäten:** ankreuzen, was exportiert werden soll — gefiltert über das
   Menü **Filter ▾** (Typ, Kategorie, Einheit; dieselben Chips wie in der
   Entitätenliste, mit **Zurücksetzen** und der Zahl der Treffer) oder über
   einen Suchbegriff, auch alle auf einmal.
2. **Zeitraum:** Alles, ein Jahr, ein Monat oder frei von/bis. Für ein
   Jahres-Backup ein Jahr wählen, für eine Auswertung einen einzelnen Monat.
3. **Auflösung:** Rohwerte, Minute, Stunde oder Tag. Gröbere Auflösung macht
   die Dateien deutlich kleiner; im Zeitstempel steht dann der Beginn des
   Intervalls. Normale Sensoren werden nach Dauer gemittelt (siehe
   [Wie Mittelwerte entstehen](#wie-mittelwerte-entstehen)), Intervalle ohne
   Meldung fehlen in der Datei. Bei Zählern und Schaltern gilt der letzte Wert
   des Intervalls (in lokaler Zeit).
4. **Prüfen und herunterladen:** zeigt die Zeilenzahl der größten Datei im
   gewählten Zeitraum und sperrt den Download, wenn sie über dem Limit liegt.

Eine Entität ergibt eine CSV, mehrere ergeben automatisch ein ZIP mit je einer
CSV. Mehrere Entitäten in einer gemeinsamen Datei gibt es bewusst nicht: Rohwerte
haben je Entität eigene Zeitstempel, die Datei bestünde größtenteils aus leeren
Zellen. Die Spalten sind `timestamp` (lokale Zeit), `unix_ts` und `value`.

Das Exportlimit von 10 Millionen Zeilen gilt je Datei. Bei Sekundenwerten
(rund 2 Millionen Zeilen pro Jahr) ist ein Jahr also noch möglich, mehrere Jahre
roh nicht mehr — dafür Zeitraum oder Auflösung anpassen. Die Zeilenzahl vorab
ist eine Schätzung: zur Löschung markierte Werte sind nicht abgezogen, ein
angeschnittener Monat wird anteilig nach Zeit gerechnet.

Der Button **CSV herunterladen** in einer Zeile der Liste lädt weiterhin sofort
die komplette Historie dieser Entität als Rohwerte.

### Monatsbericht per E-Mail

Zeitarchiv verschickt selbst keine E-Mails. Home Assistant kann die Werte aber
über die [Export-API](api-reference.md#export-api-für-skripte-und-grafana-port-8127)
abholen und mit seinem eigenen Maildienst verschicken. Den fertigen
Energiebericht als PDF, Kosten und Autarkie liefert die API nicht, nur die Werte
der freigegebenen Entitäten.

1. In Zeitarchiv unter **Einstellungen → Verbindung → API-Zugriff (nur lesen)**
   den Lesezugriff erlauben, einen Lese-Token erzeugen und die gewünschten
   Entitäten freigeben.
2. In Home Assistant die Integration **SMTP** einrichten und dort einen
   Empfänger hinzufügen.
3. Den Token in `secrets.yaml` eintragen: `zeitarchiv_auth: "Bearer zr_…"`
4. Die Abfrage in `configuration.yaml` anlegen und Home Assistant neu starten:

```yaml
rest_command:
  zeitarchiv_monat:
    url: "http://c1c17729-zeitarchiv:8127/api/v1/export/query?entity_ids={{ ids }}&start={{ start }}&end={{ end }}&resolution=1M&format=wide"
    headers:
      Authorization: !secret zeitarchiv_auth
    timeout: 60
```

5. Eine Automation anlegen, die am Monatsersten den Vormonat verschickt:

```yaml
alias: Monatsbericht per E-Mail
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - variables:
      ende: "{{ today_at('00:00').replace(day=1) | as_timestamp | int }}"
      start: "{{ (today_at('00:00').replace(day=1) - timedelta(days=1)).replace(day=1) | as_timestamp | int }}"
  - action: rest_command.zeitarchiv_monat
    data:
      ids: sensor.netzbezug,sensor.pv_ertrag
      start: "{{ start }}"
      end: "{{ ende }}"
    response_variable: antwort
  - condition: template
    value_template: "{{ antwort.status == 200 and antwort.content.data | count > 0 }}"
  - action: notify.send_message
    target:
      entity_id: notify.meine_email
    data:
      title: "Monatsbericht {{ start | timestamp_custom('%m/%Y') }}"
      message: |
        {%- set zeile = antwort.content.data[0] %}
        {%- for s in antwort.content.columns %}
        {%- set w = zeile[s.key] %}
        {{ s.name }}{{ ' (' ~ s.agg ~ ')' if s.agg in ['min', 'max'] }}: {{ w | round(1) if w is not none else '–' }} {{ s.unit }}
        {%- endfor %}
```

Anzupassen sind die Entitäten hinter `ids` (höchstens 16, durch Komma getrennt,
ohne Leerzeichen) und die Entität des Empfängers (`notify.meine_email`). Läuft
Zeitarchiv nicht als App in diesem Home Assistant, gehört in die Adresse der
Hostname oder die IP-Adresse des Geräts.

Zähler ergeben den Verbrauch im Monat, Messwerte den Mittelwert mit Minimum und
Maximum, Schalter die Einschaltdauer in Sekunden. „–“ heißt: für diesen Monat
gibt es keinen Wert. Antwortet Zeitarchiv nicht oder mit einem Fehler, kommt
keine E-Mail; den Grund zeigt der Ablauf (Trace) der Automation.

### Zählerbericht per E-Mail

Für die Zähler der Seite **Zählerstände** liefert die API den Bericht
„Verbrauch im Zeitraum“ schon als fertigen Text (Anfangs- und Endstand, Zuwachs,
Vorjahr). Token, Freigabe der Zähler und SMTP wie oben. In
`configuration.yaml` (danach Home Assistant neu starten; gibt es `rest_command:`
schon, nur den Eintrag darunter ergänzen):

```yaml
rest_command:
  zeitarchiv_zaehlerbericht:
    url: "http://c1c17729-zeitarchiv:8127/api/v1/export/report?period={{ period }}"
    headers:
      Authorization: !secret zeitarchiv_auth
    timeout: 60
```

Die Automation, die am Monatsersten den Vormonat verschickt:

```yaml
alias: Zählerbericht per E-Mail
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - action: rest_command.zeitarchiv_zaehlerbericht
    data:
      period: month
    response_variable: antwort
  - condition: template
    value_template: "{{ antwort.status == 200 and antwort.content.meters | count > 0 }}"
  - action: notify.send_message
    target:
      entity_id: notify.meine_email
    data:
      title: "Zählerbericht {{ antwort.content['from'] }} bis {{ antwort.content.to }}"
      message: "{{ antwort.content.text }}"
```

`period: quarter` oder `year` verschickt das letzte abgeschlossene Quartal oder
Jahr (dann die Bedingung für den Tag anpassen). Eine PDF verschickt die API
nicht; die entsteht nur beim Drucken im Browser.

## Backup / Restore

Eigener Menüpunkt **System → Backup / Restore** (nicht unter Einstellungen):

- **Backup erstellen:** kompletter Datenbestand (Index, Hot Buffer,
  Monatsarchive, Rollups) als ZIP, direkt herunterladbar. Zusätzlich zu,
  nicht statt der automatischen Home-Assistant-Snapshots — ein
  Home-Assistant-Snapshot sichert den Add-on-Zustand als Ganzes, ein
  Zeitarchiv-Backup ist unabhängig davon portabel und lässt sich auch
  außerhalb von Home Assistant aufbewahren.
- **Vorhandenes Backup importieren:** eine Backup-ZIP-Datei per Ziehen &amp;
  Ablegen oder über den Dateidialog hochladen — z. B. eines, das von einer
  anderen Zeitarchiv-Installation stammt oder extern aufbewahrt wurde (Home-
  Assistant-Neuinstallation, Geräteumzug). Die Datei wird vollständig
  geprüft (Prüfsummen, ZIP-Struktur, Index-Integrität), bevor sie als
  wiederherstellbares Backup in der Liste erscheint — bei einer zu großen
  oder beschädigten Datei bleibt der bisherige Datenbestand unangetastet.
  Obergrenzen: 2 GiB Upload, 5 GiB entpackt.
- **Externes Ziel:** kopiert jedes erfolgreiche Backup zusätzlich auf einen
  Netzwerkspeicher (NFS oder SMB/CIFS). Der Speicher wird in Home Assistant
  eingerichtet (Einstellungen → System → Speicher → Netzwerkspeicher, Verwendung
  „Medien“ oder „Share“, nicht „Backup“) und erscheint dann in der Karte
  **Externes Ziel** zur Auswahl — mit freiem Platz; ein Ordner, der keine
  eingebundene Freigabe ist, ist gesperrt, damit Backups nicht unbemerkt auf dem
  lokalen Datenträger landen. Optional ein Unterordner. **Verbindung testen**
  schreibt, liest und löscht eine Testdatei. Die Spalte **Extern** der Liste
  zeigt je Backup „übertragen“, „fehlgeschlagen“ oder „nicht übertragen“, bei
  einem Fehler gibt es **Erneut übertragen** und eine Meldung. Lokale Backups
  bleiben, bis sie übertragen sind; danach greift die Aufbewahrung.
  Bei „Anzahl behalten“ = 1 bleibt lokal nur das neueste Backup. Am Ziel werden
  nur Dateien nach dem Muster `zeitarchiv-backup-*.zip` gelöscht. Typische
  Fehler: bei NFS verweigert der Export des NAS den Zugriff (`root_squash`
  oder fehlende Freigabe für die Home-Assistant-Adresse), bei CIFS stimmen
  Benutzer oder Freigabe-Rechte nicht.
- **WebDAV als externes Ziel:** statt eines Netzwerkspeichers lädt die App die
  Backups per WebDAV hoch (z. B. Nextcloud, ownCloud, ein NAS). In der Karte
  **Externes Ziel** die Adresse des Zielordners eintragen (bei Nextcloud
  `https://…/remote.php/dav/files/<Benutzer>/<Ordner>/`) und den Benutzer. Das
  **Passwort** steht nur in den Add-on-Optionen (Einstellungen → Add-ons →
  Zeitarchiv → Konfiguration → WebDAV-Passwort), damit es nicht in den Backups
  selbst landet; nach einer Änderung das Add-on neu starten. Ein selbst
  signiertes Zertifikat lässt sich mit „Zertifikat nicht prüfen“ zulassen;
  bei einer Adresse mit `http://` werden Zugangsdaten unverschlüsselt gesendet.
  Die Datei wird zunächst unter einem `.part`-Namen hochgeladen, geprüft und
  erst dann umbenannt. Lehnt der Server große Dateien ab (Fehler 413), die
  Upload-Grenze am Server anheben. Am Ziel werden nur Dateien nach dem Muster
  `zeitarchiv-backup-*.zip` gelöscht, die Reihenfolge ergibt sich aus dem
  Zeitpunkt im Dateinamen.
- **Zeitplan:** automatisch nach Zeitplan (Intervall, Uhrzeit, ggf.
  Wochentag), mit automatischer Aufräumung älterer Backups nach Anzahl
  und/oder Alter, damit der Speicherplatz nicht unbegrenzt wächst. Die
  Aufräumung läuft auch ohne neues Backup stündlich, eine gesenkte „Anzahl
  behalten“ wirkt also spätestens nach einer Stunde. Das neueste Backup bleibt
  immer erhalten, auch wenn es älter als „Max. Alter“ ist.
- **Prüfen:** Prüfsummen-Check eines vorhandenen Backups, ohne es
  anzuwenden — sinnvoll, um die Integrität eines Backups vor einem
  tatsächlichen Wiederherstellungsbedarf zu bestätigen. Gilt gleichermaßen
  für selbst erstellte wie für importierte Backups.
- **Wiederherstellen:** öffnet den Restore-Assistenten, eine eigene Seite mit
  vier Schritten (Art → Auswahl → Prüfen → Fertig). Zuerst wählst du, **was**
  zurückgespielt werden soll:
  - **Alles:** ersetzt den kompletten Datenbestand. Der Austausch wird nur
    vorgemerkt und erst beim **nächsten Neustart des Zeitarchiv-Add-ons**
    angewendet, bevor die Datenbank wieder geöffnet wird. Nach dem Klick
    bietet die Seite „Jetzt neu starten“ an; „Später“ verschiebt den
    Neustart (der Restore bleibt vorgemerkt). Der bisherige Stand wird beim
    Neustart in ein Restore-Rollback verschoben, nicht gelöscht (siehe
    unten).
  - **Einzelne Entitäten:** holt nur die gewählten Entitäten (Archiv,
    Rollup und Hot-Buffer) aus dem Backup zurück, **ohne Neustart**. Die
    Liste vergleicht jede Entität mit dem aktuellen Stand (fehlt aktuell,
    weicht ab, identisch; Zeilenzahl und Zeitspanne) und lässt sich
    durchsuchen und filtern. Deine Einstellungen je Entität (Name,
    Aufbewahrung, Filter …) bleiben erhalten; gibt es die Entität nicht mehr,
    wird sie samt Einstellungen aus dem Backup neu angelegt. Gelöschte
    Messpunkte der Entität gelten danach wie im Backup. Während des
    Austauschs pausieren die Schreibzugriffe kurz.
  - **Einstellungen:** holt Dashboards, Charts, Vergleichstabellen,
    Feldgruppen der Entitäts-Einstellungen (Name, Aufbewahrung, Filter,
    Zähler, Anzeige, Kategorie) und allgemeine Einstellungen einzeln zurück, ebenfalls
    ohne Neustart. Der Abgleich läuft über den Namen. Standardmäßig kommt ein
    Objekt, das es aktuell nicht oder anders gibt, als **Kopie** dazu und
    nichts Bestehendes wird verändert; optional lässt sich ein abweichendes
    Objekt **überschreiben**. Wählst du ein Dashboard, werden die Charts und
    Tabellen, die es braucht, automatisch mitgeholt, und seine Kacheln
    zeigen danach auf die richtigen Objekte. Kacheln auf Entitäten, die es
    nicht mehr gibt, werden übersprungen. Zugangsdaten (API-Token,
    WebDAV-Anmeldung) und Betriebszustand (letzte und nächste Läufe) werden
    nie übernommen. **Vorsicht bei der Aufbewahrung:** ist sie im Backup
    kürzer als jetzt, löscht der nächste Retention-Lauf ältere Daten
    endgültig. Die Aufbewahrung ist deshalb nie vorausgewählt, und die
    Prüfung warnt davor.

  Vor jedem Ausführen zeigt der Schritt **Prüfen**, was hinzugefügt, geändert
  und beibehalten wird; erst nach dem Ankreuzen der Bestätigung wird der
  Button aktiv. Nach einer Wiederherstellung empfiehlt sich ein kurzer Blick
  auf **Statistik**, um zu prüfen, ob die erwarteten Entitäten und
  Datensatzmengen wieder vorhanden sind.
- **Selektive Wiederherstellungen:** jede Wiederherstellung einzelner
  Entitäten oder Einstellungen legt ein kleines Teil-Rollback an (Dateien der
  Auswahl bzw. die überschriebenen Einstellungszeilen). Die Liste unter der
  Backup-Tabelle zeigt die letzten drei mit Zeitpunkt, Quelle und Größe;
  „Rückgängig machen“ stellt den Stand davor wieder her, „Rollback löschen“
  entfernt ihn. Beim Rückgängig-Machen von Entitäten gehen Messwerte verloren,
  die seit der Wiederherstellung für diese Entitäten eingegangen sind.
- **Ausführungsverlauf:** listet die letzten 100 Backup-Läufe und tatsächlich
  angewendeten Wiederherstellungen (eigener Auslöser „Wiederherstellung") mit
  Zeitpunkt, Status, Dauer (z. B. „15 Min.“, sonst „—") und Größe. Ein fehlgeschlagener oder
  unterbrochener Lauf ist rot markiert; ein Klick auf die Zeile zeigt den
  Fehlergrund.
- **Restore-Rollback:** der beim Wiederherstellen automatisch angelegte
  Zwischenstand unmittelbar vor der letzten Wiederherstellung, mit
  Zeitpunkt und Größe gelistet. Zwei Aktionen: „Diesen Stand
  wiederherstellen" macht die letzte Wiederherstellung rückgängig (läuft
  über denselben Neustart-Mechanismus wie oben — der aktuelle Stand wird
  dabei selbst wieder als neuer Rollback aufgehoben), oder „Rollback
  löschen" entfernt ihn sofort. Es wird immer nur der jeweils letzte
  aufgehoben — ein Rollback macht ausschließlich den unmittelbar
  vorangegangenen Restore rückgängig, nicht eine längere Historie; alles,
  was weiter zurückliegt, holt man sich über ein reguläres Backup zurück.
  Ein neuer Restore ersetzt ihn automatisch, er zählt nicht zu den
  regulären Backups und braucht dafür auch keinen eigenen Zeitplan.

## Demo-Modus

Lässt die App komplett getrennt von den echten Archivdaten mit
synthetischen Vorführ-/Testdaten laufen — ein Haushalt mit Dach-PV-Anlage,
Wallbox, Balkonkraftwerk, Heimspeicher und rund 50 weiteren Sensoren, alle
mit Präfix `demo_`. Praktisch für einen ersten Eindruck vor der
Home-Assistant-Anbindung oder als dauerhafte Schaufenster-Instanz, z. B. für
Screenshots oder zum Ausprobieren, ohne die eigene Anlage zu verändern.

### Einschalten

Demo-Modus ist eine Add-on-Option, kein Klick in der App selbst:

1. In Home Assistant zu **Einstellungen → Add-ons → Zeitarchiv →
   Konfiguration** wechseln.
2. Die Option `demo_mode` aktivieren und speichern.
3. Das Add-on neu starten (der Supervisor bietet das nach dem Speichern von
   selbst an).

Nach dem Neustart arbeitet die App ausschließlich mit den Demo-Daten — die
echten archivierten Werte liegen unverändert in einem komplett eigenen
Verzeichnis (`<Datenverzeichnis>/demo` statt des echten
Datenverzeichnisses) und werden zu keinem Zeitpunkt gelesen, verändert oder
überschrieben. Ist beim ersten Start in diesem Modus noch keine Demo-Historie
vorhanden, erzeugt die App sie automatisch (5 Jahre, dauert im Hintergrund einige
Minuten — die App ist währenddessen normal erreichbar, zeigt aber erst danach
vollständige Werte).

Dazu legt die App eine fertige Oberfläche an: das Energie- und das
Wetterdashboard sind eingerichtet (inklusive Speicher, dynamischem Strompreis,
CO₂ und Heizzählern), drei Dashboards („Übersicht“, „Energie“, „Wetter“) zeigen
gespeicherte Charts und Vergleichstabellen. Beim Erststart und bei „Neu
erzeugen“ entsteht das alles komplett neu; bei „Jetzt ergänzen“ nur, wenn es
noch nie angelegt wurde — eigene Änderungen bleiben dort erhalten.

Eine Änderung der Option braucht **immer** einen Neustart, wie jede
Add-on-Konfigurationsänderung — es gibt keinen Umschalter, der ohne
Neustart zwischen echten und Demo-Daten wechselt.

### Der Abschnitt „Demo-Daten"

Solange relevant, erscheint unter **Einstellungen** zwischen **Diagnose**
und **Über Zeitarchiv** ein zusätzlicher Abschnitt „Demo-Daten" mit einem
von drei Zuständen:

**Demo-Modus aktiv.** Zeigt Umfang (Entitäten/Werte) und belegten Platz der
Demo-Instanz, wann zuletzt automatisch ergänzt wurde und wann die nächste
Ergänzung ansteht. Drei Bedienelemente:

- **Automatisch ergänzen** (Auswahl: Aus, alle 5/15/30 Minuten, stündlich) —
  hält die Demo-Instanz von selbst auf dem aktuellen Datum, ohne dass
  jemand aktiv werden muss. Voreingestellt ist **Aus**.
- **Jetzt ergänzen** — ergänzt sofort die Werte seit dem letzten Lauf, ohne
  die vorhandene Historie anzutasten. Dasselbe passiert automatisch, wenn
  „Automatisch ergänzen" fällig wird.
- **Neu erzeugen** — verwirft die komplette Demo-Historie und würfelt sie
  neu (mit Sicherheitsabfrage). Nützlich, um wieder bei „frischen" 5 Jahren
  anzufangen. Die vordefinierten Dashboards, Charts, Tabellen und die Einrichtung
  von Energie- und Wetterdashboard werden dabei ebenfalls neu angelegt (eigene
  Charts und Tabellen bleiben).

Ein „Entfernen" gibt es hier bewusst nicht: Solange die Instanz selbst im
Demo-Modus läuft, würde ein Löschen die eigene laufende Datenbank unter sich
wegziehen. Dafür zuerst den Demo-Modus wie oben beschrieben ausschalten und
neu starten.

**Demo-Daten werden erzeugt.** Erscheint kurz nach dem Einschalten (Erststart)
sowie während „Jetzt ergänzen"/„Neu erzeugen" laufen — ein Fortschrittsbalken
zeigt den Stand je Entität. Andere Seiten der App bleiben währenddessen
normal nutzbar, zeigen aber erst nach Abschluss die neuen bzw. vollständigen
Werte.

**Demo-Modus ist aus, aber Demo-Daten liegen noch vor.** Erscheint, wenn die
Option wieder deaktiviert wurde, ohne die Demo-Daten vorher zu entfernen —
sie bleiben auf der Platte liegen, bis sie manuell entfernt werden. Zeigt
belegten Platz, ungefähre Entitätenzahl und den Zeitpunkt der letzten
Änderung, dazu den Knopf **Demo-Daten entfernen** (mit Sicherheitsabfrage,
**endgültig**: Werte, Konfiguration und Index der Demo-Instanz werden
vollständig gelöscht). Ein Hinweis in der Glocke erinnert zusätzlich daran,
solange die Daten liegen bleiben.

### Sicherheit und Grenzen

- Demo- und echte Daten teilen sich nie ein Verzeichnis — auch beim
  Umschalten nicht. Ein Ausschalten des Demo-Modus macht die echten Daten
  wieder sichtbar, unverändert seit dem letzten Mal.
- Der Demo-Modus ist für eine einzelne App-Instanz gedacht, nicht für den
  Parallelbetrieb mit einer zweiten, die dasselbe Verzeichnis gleichzeitig
  beschreibt.
- Die verbundene Home-Assistant-Integration kann den Betriebsmodus (Produktiv/
  Demo-Modus) einer Instanz über eine eigene Sensor-Entität anzeigen — siehe
  deren [Dokumentation](https://github.com/bertel2020/HA-Zeitarchiv).

## Protokoll

Eigener Menüpunkt unter **System**, direkt neben den Einstellungen — zeigt
die aktuellen App-Meldungen in der Oberfläche, ohne Umweg über die
Home-Assistant-Seitenleiste.

| Element | Wirkung |
| --- | --- |
| **Quelle**: Live / Supervisor-Historie | „Live" liest den begrenzten Puffer des laufenden Prozesses — reagiert am schnellsten. „Supervisor-Historie" reicht weiter zurück, lädt aber beim Öffnen etwas länger. |
| **Level** | Filtert die Anzeige auf einen Mindest-Schweregrad (Alle, Fehler, Warnungen, Informationen, Debug). Wirkt nur auf die Darstellung — nicht auf das Anwendungs-Loglevel selbst (siehe unten), das bestimmt, was überhaupt geschrieben wird. |
| **Bereich** | Zeigt nur die Meldungen eines Themas: KI-Zugriff, Aufnahme und API, Wartung und Sicherung, Import und Export, Daten bearbeiten, HTTP-Zugriffe oder Sonstiges. Wirkt wie das Level nur auf die Anzeige, auch auf den Download, und lässt sich mit Level und Suche kombinieren. Die Zuordnung steht in [logging.md](logging.md#logseite-level-bereich-und-aufbewahrung). |
| **Protokoll durchsuchen** | Freitextsuche innerhalb der aktuell geladenen Zeilen. |
| **Jetzt aktualisieren** / **Automatisch (15 s)** | Manuelles oder automatisches Nachladen. Das automatische pausiert, solange der Browser-Tab verborgen ist, und holt beim Zurückkehren sofort nach. |
| **Herunterladen** | Lädt die aktuelle Ansicht als Textdatei herunter. |

Darüber liegt die eigentliche Einstellung, **Protokollierung**:

| Einstellung | Optionen |
| --- | --- |
| **Anwendungs-Loglevel** | Fehler, Warnungen (Standard), Informationen, Debug. |
| **HTTP-Anfragen protokollieren** | Aus, Nur fehlgeschlagene Anfragen (empfohlen), Alle Anfragen. |

Für den Normalbetrieb sind `Warnungen` und **Nur fehlgeschlagene Anfragen** die
empfohlenen Einstellungen — beide wirken sofort, ohne Neustart. `Debug` und
der Entity-Trace (siehe [Einstellungen im Detail → Diagnose](#einstellungen-im-detail))
sind zeitlich begrenzt zur Fehlersuche gedacht und erzeugen spürbar mehr
Daten. Zugangsdaten werden vor der Ausgabe immer maskiert; Write-Captures und
Entity-Traces können trotzdem Entity-IDs und Messwerte enthalten und sollten
nur so lange wie nötig aktiv beziehungsweise gespeichert bleiben.

Das Protokoll wird nicht dauerhaft gespeichert: Die Live-Ansicht hält die letzten
2.000 Einträge im Arbeitsspeicher und ist nach einem Neustart der App leer; die
Supervisor-Historie zeigt nur den aktuellen Containerstart. Einträge unterhalb des
eingestellten Levels werden gar nicht erst aufgenommen. Wer etwas später nachsehen
will, lädt es vorher herunter.

## Einstellungen im Detail

| Bereich | Enthält |
| --- | --- |
| **Darstellung** | Sprache (Automatisch/Deutsch/English — Standard Deutsch; „Automatisch“ folgt der Browsersprache; nicht übersetzte Stellen erscheinen auf Deutsch), Zahlen- und Datumsformat (Automatisch/Deutsch/English UK/English US — „Automatisch“ folgt dem Browser: `en-GB` → `1,234.5` und `07/10/2026`, `en-US` → `10/07/2026` mit 12-Stunden-Uhr, `de-*` → `1.234,5` und `07.10.2026`; unabhängig von der Sprache; CSV-Exporte und Dateinamen bleiben unverändert), Währung (Automatisch/EUR/GBP/USD/CHF — „Automatisch“ übernimmt sie aus Home Assistant, sonst Euro; Beträge werden nicht umgerechnet, nach einem Wechsel die Preise neu eintragen), Startseite (Übersicht/Energiedashboard/Wetterdashboard), Farbschema (Zeitarchiv/Home Assistant/Modern), Hell/Dunkel/Automatisch, Schriftgröße, Dashboard-Kachel-Ein-/Ausblendanimation, Breite Darstellung (experimentell; Aus/An, Standard Aus — ab 1200 px Fensterbreite nutzen Übersicht, Dashboards, Charts, Tabellen, Entitäten, Housekeeping, Import, Export, Statistik, Backup / Restore und Protokoll bis 1920 px, darüber zentriert; gilt für die ganze Installation; Energie- und Wetterdashboard füllen den Rahmen in allen Reitern ganz aus, andere Seiten wie Einstellungen bleiben bei 1120 px), Startwerte für die Chart-Optionen der Entität-Verlaufsansicht |
| **Archivierung** | Standardwerte für neu erkannte Entitäten (wirken nie rückwirkend auf bestehende Entitäten): Auflösung, Aufbewahrung, Nachkommastellen, Wertänderungsfilter, Lücken-/Ausreißer-Erkennung |
| **Meldungen** | Tipp-Anzeige an-/ausschalten und Dialog mit allen Tipps (siehe [Housekeeping](#housekeeping)); Übersicht stummgeschalteter Systemmeldungen mit verbleibender Dauer, einzeln vorzeitig wieder aktivierbar |
| **Verbindung** | API-Token anzeigen/neu erzeugen, letzter empfangener Wert, Anzahl Schreibzugriffe und Auth-Fehler seit Start, verbundene Integrationsversion mit Zeitpunkt "zuletzt gesehen" (Hinweis bei veralteter oder neu verfügbarer Version); **API-Zugriff (nur lesen)** mit einem zweiten Token, der nur lesen darf (Standard Aus, eigene Auswahl der freigegebenen Entitäten, „API ausprobieren“, Beispiele mit den Adressen des eigenen Systems, siehe [API-Referenz](api-reference.md)); **Abfragen über die Integration**: wer seit dem Start der App über die Integration liest (Karte, KI-Zugriff, andere Integrationen mit Namen), mit letzter Abfrage und Zahl der belegten oder gescheiterten Abfragen |
| **KI-Zugriff** | Schalter für lesenden Zugriff von KI-Diensten (Standard Aus), Umfang der freigegebenen Entitäten (Alle, Alle außer den gewählten, Nur die gewählten) mit Anwesenheit ausschließen, einzeln abschaltbare Werkzeuge, Hinweise für das Modell, Einrichtungsanleitung. Alles speichert sofort. Unter **Nutzung**: letzte Nutzung, Aufrufe heute und in 7 Tagen, abgelehnte Aufrufe (Zugriff aus oder Werkzeug abgeschaltet), Aufschlüsselung nach Werkzeug und Kontoart sowie **Letzte Änderungen** an der Freigabe. Die Zähler gelten je Tag und bleiben 90 Tage erhalten, die letzten 50 Änderungen bleiben gespeichert; Inhalte der Fragen, Notiztext und Entitätsnamen stehen nicht darin, und wer eine Änderung vorgenommen hat, erfasst die App nicht |
| **Diagnose** | Nächsten Schreibvorgang einmalig vollständig aufzeichnen (sensible Rohdaten, automatische Löschung spätestens nach 60 Minuten); eine einzelne Entität 15 Minuten lang einschließlich Ingest-Ergebnis verfolgen; Diagnosebericht herunterladen; Prozess-Start und -Laufzeit; **Hintergrundprozesse**-Übersicht (letzter Lauf/Status jeder Wartungsplaner-Aufgabe) |
| **Zurücksetzen** | Löscht Daten endgültig — in zwei Stufen: **Nur Messwerte löschen** (Entitäten, Konfiguration, Dashboards und Einstellungen bleiben) oder **Komplett zurücksetzen** (zusätzlich Entitäten, Dashboards, gespeicherte Charts und Tabellen, Aktivitätsprotokoll und Einstellungen, wie bei einer frischen Installation). Der API-Token, die Backup-Einstellungen und alle Backup-Dateien bleiben erhalten; die Home-Assistant-Integration legt Entitäten mit dem nächsten Wert neu an. Kennzahlen (Entitäten, Datensätze, Größe) nennen vorab, was gelöscht würde. Standardmäßig wird **vorher ein Backup erstellt** — schlägt es fehl, wird nichts gelöscht. Zum Bestätigen tippst du das Wort „LÖSCHEN“ ein. Im Demo-Modus nicht verfügbar |
| **Demo-Daten** | Nur sichtbar mit aktivem Demo-Modus oder einer liegengebliebenen Demo-Instanz — siehe eigener Abschnitt [Demo-Modus](#demo-modus) |
| **Über Zeitarchiv** | Version (mit Hinweis, sobald ein Update verfügbar ist), Zeitzone, Datenverzeichnis, Links zu Dokumentation/Changelog/Fehlermeldung |

Diagnose, Chart-Optionen, KI-Zugriff und API-Zugriff (nur lesen) sind standardmäßig eingeklappt; die Kopfzeile zeigt den Status (z. B. An/Aus, zuletzt benutzt, Anzahl der Entitäten).

**Abhängige Optionen.** Eine Option, die ohne ihre Voraussetzung nichts bewirkt, ist ausgegraut
oder ausgeblendet. Ihr gespeicherter Wert bleibt erhalten und gilt wieder, sobald die
Voraussetzung erfüllt ist.

- **Backup:** Die Uhrzeit fehlt, solange „Automatisch erstellen“ aus ist.
- **Archivierung:** „Standard-Lebenszeichen“ fehlt, solange der Standard-Wertänderungsfilter
  aus ist.
- **Bereinigung und Verdichtung:** Das „Mindestalter der Markierung“ fehlt, solange die
  „Automatische Bereinigung“ aus ist, das „Mindestalter“ der Verdichtung, solange die
  „Automatische Verdichtung“ aus ist.
- **Energiedashboard (Einrichtung):** „Nach Gruppe anzeigen“ bei den Verbraucheranteilen gilt
  nur bei eingeblendeter Kachel „Verbraucheranteile“, die Schwellen der Kenntage nur für
  angehakte Bereiche.
- **Wetterdashboard (Einrichtung):** Die Schwellen für den Anteil am klaren Himmel gelten nur
  mit „Nach Sonnenstand“ und der Rolle „Sonnenhöhe“, der Regentag nach Menge und nach Dauer
  nur mit der jeweiligen Sensor-Rolle, die Heizschwellen nur mit dem Reiter „Heizen“.
- **Tabellen-Editor:** siehe [Darstellung](#darstellung-1).
- **Entität konfigurieren:** „Nachkommastellen“ gibt es bei Schaltern und Zustands-Entitäten
  nicht, da sie „An“/„Aus“, eine Dauer oder einen Zustand zeigen.

Ein neu erzeugter API-Token unter **Verbindung** ersetzt den bisherigen
sofort — die Zeitarchiv-Integration muss danach mit dem neuen Token
aktualisiert werden, sonst schlagen weitere Schreibversuche fehl.

Anwendungs-Loglevel, HTTP-Zugriffsprotokollierung und die Logansicht selbst
sind keine Einstellungen-Sektion, sondern liegen auf der eigenen Seite
[Protokoll](#protokoll).

## Häufige Fragen

**Wirkt sich eine geänderte Auflösung auf bereits gespeicherte Werte aus?**
Nein. Eine geänderte Auflösung wirkt ausschließlich auf künftig
eintreffende Werte, nie rückwirkend auf bereits archivierte Daten.

**Wirkt sich eine geänderte Aufbewahrungsfrist auf bereits gespeicherte
Werte aus?**
Ja, sobald die Aufbewahrungs-Durchsetzung als Nächstes läuft — anders als
bei der Auflösung ist das hier bewusst rückwirkend gewollt: eine verkürzte
Frist entfernt dann auch längst archivierte, überfällige Monate. Details
und wie man das sicher handhabt (Vorschau, Unbegrenzt, Backup vorher)
stehen unter [Datenhandling → Aufbewahrung](#aufbewahrung-retention).

**Ist eine gelöschte Entität wirklich weg?**
Nach "Alle Werte löschen" oder "Entität entfernen" ja, endgültig. Vorher
lohnt sich ein Backup (siehe oben), falls die Löschung ein Versehen war.

**Warum sieht ein Chart trotz aktiver Integration keine neuen Werte?**
Meist fehlt ein passender Archivfilter in der Integration (siehe
[Erste Schritte](#erste-schritte), Schritt 4/5), oder Token/Host in der
Integrationskonfiguration stimmen nicht mit **Einstellungen → Verbindung**
überein.

**Kann ich ein Chart oder eine Tabelle für mehrere Dashboards
verwenden?**
Ja — ein und dasselbe Chart oder dieselbe Tabelle lässt sich auf beliebig
vielen Dashboards anheften; es gibt jeweils nur eine gemeinsame
Definition, Änderungen wirken sich überall gleichzeitig aus.

**Was passiert mit einer Kachel, wenn das zugrunde liegende Chart oder
die Tabelle gelöscht wird?**
Die Kachel verschwindet von allen Dashboards, auf denen sie angeheftet
war.
