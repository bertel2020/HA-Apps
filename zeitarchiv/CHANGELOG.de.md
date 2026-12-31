# Changelog (Deutsch)

> ### 🗂️ Deine Daten bleiben bei dir. Gefällt dir das Archiv?
>
> Zeitarchiv ist ein Hobbyprojekt und bleibt kostenlos. Du kannst auf drei Arten helfen:
>
> - ⭐ **Stern auf GitHub**: so wird das Projekt leichter gefunden
> - 🐞 **Fehler oder Idee melden**: als [Issue](https://github.com/bertel2020/HA-Apps/issues/new)
> - ☕ **Den Archivar einladen**: [Buy Me a Coffee](https://buymeacoffee.com/bertel2020) · [Ko-fi](https://ko-fi.com/bertel2020) · [PayPal](https://paypal.me/RobertoMartins)
>
> 🇬🇧 [English version](https://github.com/bertel2020/HA-Apps/blob/main/zeitarchiv/CHANGELOG.md)

## 1.73.0 - 2026-12-31

### Das Wichtigste

- Tabellen mit Kalenderjahr: Januar bis Dezember bleiben an ihrem Platz, und du kannst durch die Jahre blättern
- Zählerstände: alle ausgewählten Zähler zu einem Stichtag, zum Kopieren oder als gedruckter Bericht
- Zählerstände für Skripte und KI über die Export-API und ein neues KI-Werkzeug
- Mehrere Korrekturen an Tabellen und beim langsamen Speichern sehr großer Entitäten

### Neu

- **Tabellen mit Kalenderjahr:**
  - Unter „Zeitbezug“ gehört eine Tabelle zum laufenden oder zu einem festen Jahr, Januar bis Dezember bleiben an ihrem Platz
  - „12 Monatsspalten anlegen“ erzeugt die Jahresübersicht in einem Schritt
  - Beim Ansehen mit ‹ › durch die Jahre blättern
  - Für Jahreszahl und Blättern in der Lovelace-Karte auch die Integration aktualisieren
- **Zählerstände** (Menü „Dashboards“):
  - Alle ausgewählten Zähler zu einem Stichtag: jetzt, Monats-, Quartals- oder Jahresende, eigene Stichtage oder ein beliebiger Tag
  - Je Zähler der Zuwachs seit dem vorigen Stichtag, mit Vorjahresvergleich, Balken und früheren Stichtagen per Klick
  - Zählernummern, Reihenfolge des Rundgangs, einzelnen Stand oder die ganze Liste kopieren
  - Zähler aus dem Energiedashboard gezielt übernehmen, einzeln oder gruppenweise
  - „Bericht“ druckt ein Ableseprotokoll oder den Verbrauch im Zeitraum, mit Vorjahresvergleich und Monatswerten
  - Ein neuer Tipp weist auf die Seite hin
- **Zählerstände für Skripte und KI** (nur freigegebene Zähler):
  - Export-API: `/api/v1/export/readings`
  - Fertiger Bericht, etwa für eine E-Mail: `/api/v1/export/report`
  - KI-Werkzeug für Zählerstände (braucht die passende Version der Integration; nur für Administratoren)

### Behoben

- **Tabellen**:
  - Nach einem Monatswechsel ist der Vormonat sofort da; er konnte bis zu eine Stunde fehlen
  - Gespeicherte Spaltenbreiten bleiben erhalten
  - Der Durchschnitt über Quartal oder Jahr zählt einen angebrochenen Monat nicht mehr wie einen vollen
  - Vorjahresvergleiche stimmen auch um den 29. Februar
  - Kachel und Karte vergleichen wie der Editor auch mit ausgeblendeten Spalten
  - Liegt der Dashboard-Stichtag im laufenden Zeitraum, endet der Vergleich zum selben Zeitpunkt
  - Editor: Die Summenspalte stimmt nach dem Verschieben oder Duplizieren von Spalten, und eine duplizierte Gruppenzeile ändert das Original nicht mehr mit
- Kurz nach einem Monatswechsel konnte der letzte Wert des Vormonats fehlen
- **Langsames Speichern bei sehr großen Entitäten**:
  - Die Ausreißerprüfung braucht deutlich weniger Arbeitsspeicher
  - Verspätet eintreffende Werte werden schneller gespeichert
  - Das Protokoll zeigt jetzt, worauf ein langsames Speichern gewartet hat

## 1.72.0 - 2026-12-30

### Das Wichtigste

- Charts mit Bereichen: Mehrere Bereiche untereinander teilen sich Zeitachse und Zoom, mit bis zu 50 Entitäten je Chart
- Ein Klick auf einen Balken, eine Linie oder einen Tabellenwert öffnet die Entität im passenden Zeitraum, dazu ein eigener Link je Entität
- Springt ein Zähler nach oben, lässt sich der Sprung aus dem Verbrauch herausnehmen
- Verknüpfte Dashboards: Links neben dem Titel führen direkt zu anderen Dashboards

### Neu

- **Charts mit Bereichen**: Mehrere Bereiche untereinander teilen sich Zeitachse und Zoom
  - Je Bereich eigene Y-Achsen, Titel und Höhe; Linien und Balken lassen sich mischen
  - Zuordnen im Editor per Ziehen oder Auswahlfeld, höchstens acht Bereiche
  - Die Legende ist nach Bereichen gegliedert
  - Gruppierung im Menü „Optionen“ wählbar, von Rohwerten bis 1 Tag
    - Mit „Automatisch“ werden Balken beim Hineinzoomen feiner
  - Vergleichen, Anteile (%) und Werte an Balken gehen auch hier
    - „Kurve einfärben“ färbt auch Balken nach Schwellen
  - Dashboard-Kacheln und Karte zeigen alle Bereiche, ohne Zoom
- **Charts**
  - Bis zu 50 Entitäten in einem Chart
    - Große Charts laden in Teilen; fällt einer aus, bleibt der Rest stehen und die fehlenden Serien lassen sich nachladen
    - Bei zu vielen Rohwerten fehlen nur die dichtesten Serien, nicht das ganze Chart
    - Ab neun Serien zeigt der Tooltip nur den Bereich unter dem Zeiger; ein Klick auf eine freie Stelle nennt alle Werte
    - Linien mit wiederholter Farbe sind gestrichelt
    - Jede Serie lässt sich als Fläche darstellen
  - Charts und Verlauf: Knöpfe zum Hinein- und Herauszoomen und zum Zurücksetzen
- **Weiterklicken zur Entität**
  - Ein Klick auf einen Balken oder eine Linie öffnet die Entität im passenden Zeitraum
    - Im Verlauf einer Entität geht es eine Stufe feiner, zum Beispiel vom Monat zum Tag
    - Auf dem Handy wählt Antippen den Zeitraum, darunter steht je Entität ein Link
  - Tabellen: Ein Klick auf einen Wert öffnet die Entität im Zeitraum der Spalte
  - Dashboards: Beides geht auch im Popup einer Kachel, der Knopf „‹“ führt zurück zum Chart oder zur Tabelle
- **Eigener Link je Entität**: Ein Knopf im Verlauf öffnet eine Adresse deiner Wahl, passend zum angezeigten Zeitraum
  - Beschriftung und Adresse stehen in der Konfiguration der Entität, Platzhalter setzen Zeitraum, Entity-ID und Namen ein
  - Geht für Webseiten wie Grafana und für Seiten in Home Assistant, etwa die Aufnahmen einer Kamera vom selben Tag
  - Kommst du aus Home Assistant zurück, öffnet Zeitarchiv wieder die Seite von vorher
- **Sprung ausgleichen**: Springt ein Zähler nach oben und zählt von dort weiter, lässt sich der Sprung aus dem Verbrauch herausnehmen
  - Unter „Zu prüfen“ oder in „Werte bearbeiten“, auch bei alten Werten
  - Den echten Verbrauch in dieser Zeit kannst du eintragen, eine Vorschau zeigt Tag, Monat und Jahr
  - Die gespeicherten Werte bleiben unverändert, „Rückgängig“ geht jederzeit
- **Verknüpfte Dashboards**: Links neben dem Titel führen direkt zu anderen Dashboards
  - Bis zu sechs Ziele im Dashboard-Editor wählen, auch das Energie- und das Wetterdashboard
  - Der gewählte Tag wandert mit, am Ziel führt ein Link zurück

### Geändert

- **Charts**
  - Leiste über dem Chart (Entitätsseite und Chart-Editor): aufgeräumter bei mittleren Breiten
    - „Zurück zu jetzt“ ist ein Symbol neben den Pfeilen
    - Auf schmalen Bildschirmen stehen die Menüs in einer eigenen Zeile
  - „Werte anzeigen“ beschriftet beim Vergleich auch die Balken von Vorperiode oder Vorjahr
  - „Auflösung“ im Chart-Editor nutzt das Dropdown der App
  - Monatsnamen in den Zeitraum-Leisten sind abgekürzt
    - Nur wenn alle Zahlen nebeneinander passen, sonst wie bisher nur über den aktuellen Balken
- **Lücken-Erkennung**: Das Popup warnt, wenn eine eigene Schwelle feiner ist als empfohlen
  - „Empfehlung übernehmen“ geht von dort direkt für dieselbe Auswahl
- **Energiedashboard**: „Bilanz unsicher“ erscheint nicht mehr bei kleinen Abweichungen durch Rundung oder versetzt meldende Zähler
  - Gewarnt wird erst über 0,05 kWh bzw. 0,5 % der gelieferten Energie, je nachdem, was größer ist

### Behoben

- Beim Zeitstrahl ist die erste Zeitbeschriftung nicht mehr angeschnitten
- **Charts: Bedienung und Darstellung**
  - Mausrad und Wischen mit einem Finger scrollen wieder die Seite, auch wenn der Zeiger über einem zoombaren Chart steht
    - Zoomen geht weiter mit Strg und Mausrad oder mit zwei Fingern; gilt auch im Verlauf einer Entität
  - Auf schmalen Bildschirmen stehen die Datumsangaben unter einem Chart nicht mehr direkt aneinander
    - Ist wenig Platz, erscheinen weniger Angaben; gilt auch für Dashboards, die Karte und den Verlauf einer Entität
  - Zahlen an der Y-Achse werden nicht mehr abgeschnitten, wenn Serien über die Legende ein- oder ausgeblendet werden
  - Charts mit drei oder mehr Einheiten zeigen am Handy nur noch zwei Achsen, damit die Kurven Platz haben
  - Der CSV-Export friert den Browser-Tab bei sehr vielen Werten, etwa Minutenwerten, nicht mehr minutenlang ein
- **Zeiträume und Auflösungen**
  - Alle Auflösungen von „1 Tag“ bis „2 Jahre“ folgen jetzt dem Kalender
    - Bisher konnten Februar und März in einem Balken landen, und der Tooltip nannte oft den Monat oder das Jahr davor
    - Im Monat der Zeitumstellung konnten zwei Tage in einem Balken landen oder nach dem Vortag heißen
    - Einzelne Balken zeigen dadurch andere Werte als bisher; gilt auch für Dashboards
  - Fortlaufendes Quartal, Jahr und Jahrzehnt zählen den angeschnittenen ersten Monat jetzt mit
    - Bisher fehlte er, Summen waren zu niedrig und steigen nach dem Update entsprechend
  - Rollierende Zeiträume (Woche, Monat, Quartal, Jahr): Bei automatischer Gruppierung zählt jetzt auch der angeschnittene erste Tag oder die erste Stunde
    - Summen und Einschaltdauern waren etwas zu niedrig, wenn der Zeitraum in einem früheren Monat begann
- **Tooltip und Vergleich**
  - Im Dunkelmodus dunkel statt weiß: in Charts, im Verlauf einer Entität, im Energiedashboard und in der Statistik
  - Beim gleitenden Durchschnitt steht der Zeitpunkt statt „Invalid Date“, und der Punkt hat die Farbe der Linie
  - Wird am Handy im Popup einer Kennzahl des Energiedashboards nicht mehr abgeschnitten
  - Der Tooltip wird am Handy nicht mehr am linken Rand abgeschnitten, lange Namen brechen um
  - Charts und Verlauf einer Entität: Tooltip, Achse und Überschrift zeigen die Zeit des Servers, auch wenn der Browser in einer anderen Zeitzone läuft
  - Vergleich mit einem früheren Zeitraum: Der Tooltip zeigt den richtigen Zeitraum und alle Werte
    - Bei Balken nennt die Überschrift den gezeigten Zeitraum statt des Vorjahres
    - Nach einem Schaltjahr fehlt der Vorjahreswert ab März nicht mehr; gilt auch im Verlauf einer Entität
    - Tageswerte verlieren ihren Vergleich an den Tagen nach einer Zeitumstellung nicht mehr
- **Schalter, Textzustände und Zähler**
  - Schalter: Bei automatischer Gruppierung zählen jetzt auch Monate zur Einschaltdauer, in denen ein Schalter durchgehend an blieb
    - Die Dauer am Monatsanfang stimmt auch, wenn mehrere Monate auf einmal archiviert oder frühere Monate nachträglich importiert werden
  - Entitäten mit Textzuständen: Wenn sich am Ende eines archivierten Monats Werte ändern, gelöscht oder nachgetragen werden, stimmt jetzt auch der Folgemonat
    - Dauer je Zustand und Zahl der Beginne waren dort bis zum nächsten Wechsel falsch
  - Schalter und Textzustände: Früher falsch archivierte Monate werden jetzt einmalig und automatisch im Hintergrund berichtigt
    - Einschaltdauern und Anzahl am Monatsanfang sowie die doppelte Stunde am Ende der Sommerzeit konnten falsch sein
    - Bestehende Werte können sich ändern; der erste archivierte Monat und Monate ohne Rohwerte bleiben unverändert
    - Während des Laufs zeigt die Kopfleiste „Frühere Monate prüfen“
  - Zähler: Änderst du den letzten Wert eines archivierten Monats, stimmt jetzt auch der Verbrauch des Folgemonats
- **Dashboards**
  - Fortlaufende Zeiträume wie „Letzte 7 Tage“ zeigen auch an einem früheren Datum alle Werte
  - Kacheln für Zustände zeigen in einem früheren Zeitraum den Zustand an dessen Ende statt den heutigen
  - Der „Zurück“-Link eines Charts zeigt nicht mehr auf das Chart eines zuvor angesehenen Kachel-Popups
  - Wetter- und Energiedashboard: Ein Klick auf einen Zeitraum öffnet die Entität auch dann richtig, wenn dort „Rollierend“ eingestellt ist
- **Import, Speichern und Datenpflege**
  - Importierte Werte: Verlauf und Charts zeigen sie jetzt auch für eine Zeit, in der der Sensor als nicht verfügbar gemeldet war
    - Bisher blieb dort eine waagerechte Linie oder eine Lücke, obwohl „Werte bearbeiten“ alle Werte zeigte
    - Früher importierte Werte einmal erneut importieren, dann erscheinen auch sie
  - Große Archive: Die App speichert neue Werte jetzt auch dann zügig, wenn sie im Hintergrund nach Duplikaten, Zählerrückgängen oder Ausreißern sucht
    - Bisher konnte das minutenlang bremsen, bis zur Meldung „Datenbank kurzzeitig ausgelastet“
    - Pakete, die Home Assistant wiederholt, kosten kaum noch Zeit
  - Auswahl & Verlauf: „Rückgängig“ erfasst jetzt alle Entitäten eines Auftrags statt nur der ersten 50
    - Kennt der Verlauf bei einem älteren Eintrag nicht alle Entitäten, wird „Rückgängig“ dort nicht mehr angeboten
  - Datenqualität: Unter „Zu prüfen“ überdecken falsche Werte am Handy nicht mehr die Beschriftung im Verlauf
    - Der letzte Wert rechts neben der Linie wird dort nicht mehr abgeschnitten

## 1.71.0 - 2026-12-26

### Das Wichtigste

- **Datenqualität**: Neuer Reiter „Zu prüfen“, eine Zeile je Ereignis statt vieler Einzelbefunde
  - Der Verlauf zeigt, welche Werte falsch sind und welche nur die Folge davon
  - Falsche Werte mit einem Klick markieren, wieder zurückholen oder als echt bestätigen
  - Alle sicher falschen Werte auf einmal markieren, mit Rückfrage und Rückgängig
  - Zeigt die letzten 30 Tage, auf Wunsch 90 Tage oder 12 Monate
  - Dazu die Auswirkung auf Verbrauch oder Mittelwert
- **Housekeeping**: Übersichtlicher aufgeteilt
  - „Datenqualität“ zeigt in drei Zahlen, was zu prüfen ist; die bisherige Übersicht ist der Reiter „Alle Befunde“
  - Der Abschnitt „Zählerrückgänge“ ist in „Zu prüfen“ aufgegangen, samt Sammelaktion und Zählern mit erlaubten Rückgängen
  - „Ausreißer“ heißt jetzt „Ausreißer-Erkennung“ und steht neben der Lücken-Erkennung
- **Werte bearbeiten → Bereinigen**: Verlauf über der Liste zeigt, wo Ausreißer und Zählerrückgänge liegen
  - Für jeden Zeitraum: Balken je Monat bei „Gesamt“ und „Jahr“, sonst die einzelnen Werte
  - Bei Balken Fall für Fall durchgehen, mit „Älter“ und „Neuer“, und falsche Werte direkt auswählen
  - Klick auf einen Wert zeigt ihn in der Liste, ein aufgezogener Bereich wählt alle auffälligen Werte darin aus
  - Hinweis, wenn sehr viele Ausreißer auf eine unpassende Erkennung deuten

### Neu

- **Energiedashboard**: Mehrere Zähler für Netzbezug und Einspeisung, z. B. Hoch- und Niedertarif
  - Alle Ansichten rechnen mit der Summe, ein Klick auf Kachel oder Knoten zeigt den Anteil je Zähler
  - „Aus Home Assistant übernehmen“ übernimmt alle dort eingetragenen Netzzähler
- **Von Hand abgelesene Zähler**: Neue „Art der Erfassung“ in der Konfiguration eines Zählers
  - Mit „Manuell abgelesen“ zählt eine Ablesung am Monatsanfang zum Vormonat, in Tabellen, Charts und Energiedashboard
  - Die Frist ist einstellbar (1. bis 15. des Monats)
  - Als inaktiv gilt ein solcher Zähler erst nach 40 Tagen
  - Der Stand wird wie bisher in Home Assistant eingetragen; ein Beispiel steht im Handbuch
- **Charts**: Eine einzelne Linie über die Legende anzeigen
  - Doppelklick (oder Strg/⌘-Klick) auf einen Legendeneintrag zeigt nur diese Serie, noch einmal zeigt wieder alle
  - Am Handy per langem Drücken; geht auf der Chart-Seite und in Dashboard-Kacheln
- **Ausreißer-Erkennung**: Für mehrere Entitäten zugleich einstellen, unter Housekeeping → Ausreißer-Erkennung
  - „Eigene Schwelle“ für eine Auswahl oder alle Zeilen des Filters, auch um ausgeschaltete wieder einzuschalten
  - Mit Vorschau und Rückgängig

### Geändert

- **Charts**: Mit „Werte anzeigen“ steht bei Balken mit dem Wert 0 keine Zahl mehr; im Tooltip ist die 0 weiterhin zu sehen
- **Ausreißer-Erkennung**: Steht sie auf „Aus“, heißt es nicht mehr „Empfehlung: Ausgeschaltet“, das klang wie ein Rat

### Behoben

- **Import**: Energiezähler in MWh bleiben auf 1 Wh genau; bisher wurden sie auf 1 kWh gerundet, Stundenwerte waren dadurch unbrauchbar
  - Gilt für Home Assistant, InfluxDB und VictoriaMetrics; für neue Live-Werte die Integration ebenfalls aktualisieren (ab 1.14.0)
  - Auch für Statistiken, die Home Assistant in kWh führt und in MWh anzeigt; die Import-Vorschau nennt jetzt die Einheit, in der die Werte ankommen
  - Schon gespeicherte Werte bleiben gerundet; wie sie sich ersetzen lassen, steht im Handbuch unter „Duplikatschutz“
- **Zählerrückgänge und Ausreißer**: Fehlwerte, Resets und die richtigen Werte danach werden besser unterschieden
  - Ein Aussetzer länger als 30 Minuten gilt als Fehlwert, wenn der Zähler danach auf den alten Stand zurückspringt (bis zu 24 Stunden), auch über Mitternacht
  - Auch kleine Aussetzer werden als Fehlwert erkannt, wenn der Zähler dabei weiterläuft oder danach genau auf dem alten Stand steht
  - Ein normaler Zählschritt vor einem Rückgang heißt nicht mehr „Spitze davor“
  - Ein Zähler, der nach einem Reset schnell wieder hochzählt, gilt nicht mehr als Fehlwert; Sammelaktion und Automatik markieren seine Werte nicht mehr
  - Der richtige Wert nach einem langen Aussetzer wird nicht mehr als Ausreißer markiert
  - Meldet ein Sensor denselben Fehlwert mehrmals hintereinander (z. B. −127 °C), werden alle auf einmal markiert
  - Die Meldung nennt die Zahl der zurückkehrenden Rückgänge richtig; ein langer Aussetzer zählte bisher mehrfach („36 von 12“)
  - Die Bereinigung berücksichtigt bei Stunde bis Monat auch die Werte vor und nach dem Zeitraum
- **Energiedashboard**: Mehrere Zähler für dieselbe Rolle
  - Ein Erzeuger ohne Werte im Zeitraum setzt die Einsparung nicht mehr auf 0
  - In „Langzeit“ zählen auch die Tage nach einem Zählertausch, wenn der alte Zähler als historisch markiert ist
- **Lücken-Erkennung**: Sammelaktion unter Housekeeping
  - Geändert werden genau die Entitäten, die das Popup zeigt, auch wenn im Hintergrund neu gemessen wird
  - Während eines Backups oder Imports wartet sie nicht mehr je Entität
  - „Rückgängig“ behält den gewählten Filter
- **CSV-Import**: Beim Ziehen und Ablegen wird die Datei nur noch einmal hochgeladen; zuvor scheiterte der zweite Upload mit einem Serverfehler
- **Verdichten**: Die Vorschau reagiert jetzt immer sichtbar
  - In Browsern ohne Monatsauswahl lässt sich der Monat auch als 2026-11, 11/2026 oder 11.2026 eintippen; bisher passierte bei manchen Eingaben nichts
  - Während die Vorschau berechnet wird, erscheint ein Hinweis und der Knopf ist gesperrt
  - Vorschau und Lauf sind bei Messwerten deutlich schneller, wenn ein Sensor seltener meldet als die Ziel-Auflösung
- **Entitätsseite**: Beim Vergleich mit Balken zeigt der Tooltip für die Vorperiode denselben helleren Farbton wie Balken und Legende

## 1.70.1 - 2026-12-20

### Behoben

- **Übersicht und Dashboards**: Ein unsinniger Zeitstempel in einer einzelnen Entität lässt die Seiten nicht mehr mit „Internal Server Error“ ausfallen
  - Zeitstempel außerhalb der Jahre 2000 bis 2100 werden ignoriert; wo ein Datum erscheinen würde, steht ein Strich
  - Fällt ein einzelner Teil der Übersicht aus (eine Kachel, der Hinweisstreifen), fehlt nur dieser Teil; der Grund steht im Protokoll
- **Export-API**: Die Entitätenliste stürzt bei einem unsinnigen Zeitstempel nicht mehr ab
  - `first` und `last` sind dann leer, `first_ts` und `last_ts` zeigen weiter die Zahl; so lässt sich die Entität finden
- **CSV-Import**: Zeilen mit einem Zeitstempel außerhalb der Jahre 2000 bis 2100 werden übersprungen
  - Z. B. wenn Millisekunden als Sekunden gelesen werden; bisher entstanden dadurch Werte in ferner Zukunft
- **Speicher**: Ein beschädigter oder unsinniger Zeitstempel in den Daten breitet sich nicht mehr aus
  - Eine beschädigte Zeile im Hot-Buffer wird übersprungen, statt mit der nächsten zu verschmelzen; eine vollständige Zeile dahinter bleibt erhalten
  - Die Speicherprüfung und der Index ignorieren Zeitstempel nach 2100; der Bereich einer Entität wird beim nächsten Start repariert, mit Hinweis im Protokoll
  - Monatszusammenfassungen (Zähler, Schalter, Zustände) überspringen solche Zeilen; bisher konnte das Archivieren eines Monats scheitern oder hängen
  - Von Hand hinzufügen wird für einen Zeitpunkt vor dem Jahr 2000 abgelehnt

## 1.70.0 - 2026-12-18

### Wichtig

- **Nach dem Update**: Mittelwerte und Zähler-Zusammenfassungen werden im Hintergrund neu gerechnet
  - Messwerte werden jetzt nach Dauer gemittelt, ältere Mittelwerte können sich also ändern (siehe Geändert)
  - Rund 40 Minuten bei 80 Messwerten; bis dahin stehen alte und neue Monate nebeneinander
  - Zähler-Zusammenfassungen werden neu gebaut und bis dahin aus den Rohwerten gelesen; die Rohwerte bleiben unverändert
- **Integration**: Die Zeitarchiv-Integration ebenfalls aktualisieren; Ausfälle bleiben nur mit ihrer neuen Version aus den Mittelwerten heraus

### Neu

- **Charts**: In einen Zeitabschnitt hineinzoomen, auf der Chart-Seite, im Kachel-Popup und auf der Entitätsseite
  - Strg + Mausrad, Umschalt + Ziehen oder am Telefon zwei Finger; der Knopf mit dem gezeigten Abschnitt setzt zurück
  - Wird angeboten, wo es etwas zu vergrößern gibt (mehr als 200 gezeichnete Punkte, z. B. Auflösung „Auto“)
  - Das automatische Aktualisieren pausiert, solange ein Ausschnitt gezeigt wird
  - Das Hineinzoomen lädt für den gezeigten Ausschnitt feinere Werte nach, bis zu den gespeicherten Rohwerten (Messwerte als Linie; Zähler und Schalter behalten ihre Zeiträume)
- **Energiedashboard**: Ein Link in Home Assistant kann das Energiedashboard oder den Energiebericht mit einem bestimmten Jahr, Monat oder Tag öffnen (siehe Benutzerhandbuch)
- **API für andere Integrationen**: Andere Integrationen in Home Assistant können Energiewerte abrufen (siehe API-Referenz)
  - Die Monatswerte des Energiedashboards, so können sie ältere Jahre zeigen
  - Die Energie einzelner Zähler je Stunde, Tag, Monat oder Jahr, z. B. einer Wallbox, bis zu 16 Zähler je Abfrage
  - Jeder Zähler nennt seine Zählerregel und ob sie aus der Stunden-Zusammenfassung kam; die Lückenliste lässt sich weglassen
  - Eine zweite Abfrage wartet bis zu 5 Sekunden, statt sofort abgewiesen zu werden
  - **Verbindung**: Einstellungen → Verbindung zeigt, wer seit dem Start der App über die Integration liest
    - Lovelace-Karte, KI-Zugriff, andere Integrationen mit Namen (z. B. Home Energy Center) und die Integration selbst
    - Mit der letzten Abfrage und wie oft die App belegt war oder eine Abfrage scheiterte
- **Export-API**: Skripte und Grafana (Infinity) lesen das Archiv (siehe API-Referenz)
  - **API-Zugriff (nur lesen)**: Ein zweiter Token, der nur lesen darf, unter Einstellungen → Verbindung
    - Gilt für Verbindungstest und Export, nie schreiben, nicht Karte, KI-Zugriff oder die Energiewerte der Integration
    - Eigene Auswahl der freigegebenen Entitäten; Personen und Geräte-Tracker standardmäßig ausgeschlossen
    - Standardmäßig aus; lässt sich wie der API-Token anzeigen und kopieren, neu generieren oder entfernen
  - Entitätenliste mit Art, Einheit und Zeitraum; Werte roh, je Minute (1, 5, 15), Stunde, Tag oder Monat für Messwerte, Zähler, Schalter und Zustände
  - Zeiten mit Versatz, lange Abfragen in Teilen und eine Angabe, bis wann die Werte endgültig sind
  - Eine Zeile je Wert oder eine Spalte je Entität, für Tabellen und Tabellenkalkulationen
  - OpenAPI-Beschreibung für Postman und andere Werkzeuge; „API ausprobieren“ unter API-Zugriff (nur lesen)
  - Beispiele für curl, Python und Grafana mit den Adressen des eigenen Systems

### Geändert

- **Mittelwerte**: Messwerte werden nach Dauer gemittelt, wie in Home Assistant; ältere Mittelwerte können sich dadurch ändern
  - Beispiel: fünf Minuten 422 W, dann aus, ergibt im Stundenmittel rund 35 W statt 211 W
  - Eine Stunde ohne Meldung zeigt den letzten Wert; Ausfälle zählen nicht mit, sobald die Integration sie meldet
  - Min und Max kommen nur aus Werten, die im Zeitraum gemeldet wurden
  - Ältere Monate werden nach dem Update im Hintergrund neu gerechnet, die Rohwerte bleiben unverändert
    - Eine Entität alle 30 Sekunden, z. B. rund 40 Minuten bei 80 Messwerten
    - Bis es fertig ist, stehen alte und neue Monate nebeneinander, derselbe Sensor kann also leicht abweichende Mittelwerte zeigen
  - Gilt auch für Auflösung, Verdichten, CSV-Export und KI-Assistent; Zähler, Schalter und Zustände bleiben wie bisher
- **Zähler**: Zähler mit der Zustandsklasse „total_increasing“ rechnen Rücksetzer und kleine Rückgänge jetzt wie Home Assistant
  - Einzelne Stunden können negativ sein; bestehende Zusammenfassungen werden im Hintergrund neu gebaut
  - Bei Nachkommastellen „Automatisch“ rundet der Wertänderungsfilter Energiezähler nie gröber als 1 Wh, ein Zähler in MWh speichert also jede Änderung ab 1 Wh statt erst ab 1 kWh
- **Energiedashboard**: „Aus Home Assistant übernehmen“ zeigt zuerst einen Vorschlag
  - Je Eintrag bisher → neu mit Häkchen; geändert wird erst nach dem Bestätigen
  - Nutzt Home Assistant für Netzbezug oder Einspeisung einen anderen Zähler, wird das Ersetzen angeboten; unsichere Einträge stehen mit dabei (beides nicht vorab angehakt)
  - Übernommene Einträge sind markiert und lassen sich rückgängig machen
- **Backup**: Schlägt die SQLite-Prüfung fehl, stehen in Fehlermeldung und Log jetzt die Befunde von SQLite
- **Dashboards**: Die Knöpfe neben dem Datum in der Zeitraum-Navigation heißen jetzt „±1 Tag“, „±1 Woche“, „±1 Monat“ und „±1 Jahr“
  - Sie stellen ein, wie weit ‹ und › springen; die Beschriftung sagt das jetzt
- **Einstellungen**: Diagnose, Chart-Optionen, KI-Zugriff und API-Zugriff (nur lesen) sind standardmäßig eingeklappt
  - Die Kopfzeile zeigt den Status, z. B. An/Aus, zuletzt benutzt oder Anzahl der Entitäten
- **Housekeeper**: Die Tabellen für Ausreißer und Lücken starten mit dem Filter „Eingeschaltet“
  - „Alle“ und „Ausgeschaltet“ gibt es weiterhin
  - „Auf alle setzen“ trifft ohne Filter nur noch eingeschaltete Entitäten
- **Tabellen**: Leerzeilen sind besser zu erkennen
  - Der Editor zeigt „Leerzeile“ statt „Trennlinie“
  - In einer getauschten Tabelle wird daraus eine leere Spalte
- **Archivierung**: Der Hinweis beim Verdichtungsziel sagt jetzt, dass es erst später wirkt

### Behoben

- **Tabellen**
  - „Aktueller Wert“ zeigt in jedem Zeitraum den zuletzt gemessenen Wert
    - Vorher war es der Durchschnitt des letzten Abschnitts, derselbe Sensor zeigte bei Heute, Woche und Jahr unterschiedliche Zahlen
    - Betrifft Messwert-Sensoren; Zähler und Schalter bleiben wie bisher
  - „Σ Einschaltungen“ zeigt eine schlichte ganze Zahl
    - Ohne die Einheit „Einschaltungen“ und ohne „11,0“, wenn die Spalte feste Nachkommastellen hat
- **Charts**: Mit „Werte anzeigen“ laufen die Zahlen in schmalen Balkencharts nicht mehr ineinander
  - Ist eine Zahl breiter als ihr Balken, steht jede zweite eine Zeile höher; breite Charts bleiben, wie sie sind
- **Wetterdashboard**: Die Regenkachel zeigt neben „zuletzt Regen am …“ nicht mehr „0,0 mm · 0 min“, wenn heute nichts gefallen ist
  - Minuten stehen im ganzen Wetterdashboard als „Min.“, damit sie nicht mit „mm“ verwechselt werden
- **Schalter**: Ein Schalter, der seit vor dem Anfang eines Zeitraums an ist, zählt ab dem Anfang des Zeitraums
  - Vorher zeigten die Regenminuten von heute nach Mitternacht 0, wenn sich der Sensor seit dem Abend nicht geändert hatte

## 1.64.0 - 2026-12-12

### Neu

- **Energiebericht**: Der Monatsbericht je Verbraucher heißt wahlweise Ladebericht oder Verbrauchsbericht
  - Passt so auch für Heizung oder Warmwasser; der Name des Verbrauchers steht groß als Überschrift
  - Vorschlag beim Einschalten nach dem Namen (Wallbox, Auto → Ladebericht), bestehende Berichte bleiben Ladeberichte
- **Energiedashboard**: Zeitraum „Woche“ zwischen Tag und Monat
  - Kalenderwoche Montag bis Sonntag, Titel mit KW und Datum, Vergleich mit der Vorwoche
  - Tageslastprofil der gewählten Woche, Auffälligkeiten gegen die drei Wochen davor
  - In den Kachel-Popups umschaltbar zwischen 7 Tageswerten und 168 Stundenwerten, beim Speicher mit dem Ladestand je Stunde
  - Auch in der Lovelace-Karte (Anteile, Kennzahlen, Speicher mit Ladestand-Kurve je Stunde, Tageslastprofil der gewählten Woche) und für den KI-Assistenten
- **Energiedashboard**: Karte „Tagesverlauf“ mit dem Tageskalender aus dem Monatsbericht
  - Stromertrag und Verbrauch je Tag, stärkster und schwächster Tag markiert
  - In den Ansichten Monat und Tag; bei „Tag“ ist der gezeigte Tag umrandet
  - Ein Klick auf einen Tag zeigt beide Werte, „Tagesansicht öffnen“ springt zu diesem Tag
  - Im Setup unter „Sichtbare Kacheln“ abschaltbar
- **Dashboards**: Werte-Kacheln auf ein anderes Dashboard kopieren oder verschieben
  - Zwei Symbole oben in den Kachel-Einstellungen (Kopieren, Verschieben); Ziel-Dashboard und Sektion wählbar
  - Die Kachel behält alle ihre Einstellungen und kommt ans Ende der Sektion

### Geändert

- **Energiebericht**: Der Bericht-Knopf im Energiedashboard ist jetzt in jedem Zeitraum da
  - Stunde, Tag und Woche öffnen den Monatsbericht dieses Monats
  - Über dem Bericht eine eigene Zeitraumleiste (Monat | Jahr, ‹ ›), die nicht mitgedruckt wird; „← Energiedashboard“ führt zurück zur Ausgangsansicht
- **Energiedashboard**: Kosten je Verbraucher heißen jetzt „Netzpreis“ und sind abschaltbar
  - Gerechnet als Verbrauch × Netzbezug-Preis, als käme alles aus dem Netz; eine Fußnote sagt das und nennt daneben, was für den Netzbezug tatsächlich bezahlt wurde
  - Ein Schalter im Setup unter „Kosten“ gilt für Dashboard, Energiebericht und KI-Assistent und ersetzt den Bericht-Schalter „Kosten-Spalte“
- **Wetterdashboard**: „Niederschlag seit Jahresbeginn“ in zwei Teilen übereinander
  - Oben die Summe mit Vorjahren und Ø, unten die Tageswerte mit eigener Skala
  - Die Tagesbalken sind dadurch deutlich höher und überdecken keine Linie mehr
  - Beide Teile lassen sich in der Einrichtung unter „Anzeige“ einzeln ausblenden
- **Energiedashboard**: Der aktuelle Akkustand steht jetzt in der Zeile neben der Prognose statt in der Karte „Autarkie &amp; Speicher“
- **Energiebericht**: Ausdruck ohne Kopfzeile, Titel und Seitenzahl stehen in der Fußzeile; Chrome druckt auch auf der ersten Seite keine eigene Kopfzeile mehr
- **Tageskalender**: Im dunklen Modus behalten die Felder ihren Farbton und werden nur heller oder dunkler, statt ins Bräunliche zu kippen
- **Energiebericht**: Monatsdiagramme zeigen Tage statt Wochen
  - Ein schmaler Balken je Tag, der Vergleichsmonat erscheint nur noch als Ø-Linie
  - Neu darunter: Erzeugung und Verbrauch als laufende Summe, mit dem Vergleichsmonat bis zum selben Tag
  - Ist der Vergleichsmonat nur teilweise aufgezeichnet, entfallen Vergleichslinie und laufende Summe
- **Energiebericht**: individueller einstellbar
  - Jeder Abschnitt einzeln ein- und ausschaltbar und per Ziehen oder mit Pfeilen sortierbar; Kosten und CO₂ sind getrennte Abschnitte
  - Die Karte „Energiebericht“ im Setup ist eingeklappt und zeigt, wie viele Abschnitte aktiv sind
  - Vergleich „Kein“ lässt Vergleiche im Monats- und Jahresbericht weg
  - Unteroptionen: laufende Summe, Speicher je Tag, Kosten-Spalte bei den Verbrauchern
  - Der Bericht hängt nicht mehr an den Dashboard-Kacheln; bisherige Einstellungen werden übernommen
- **Polnisch**: „Samowystarczalność“ statt „Autarkia“ für Autarkie, wie im Polnischen üblich

### Behoben

- **InfluxDB-Import**: Daten in einer weiteren Retention Policy werden jetzt gefunden, wenn eine Continuous Query sie verdichtet hat
  - z. B. `mean(value) AS mean_value` oder nur nach `entity_id` gruppiert; bisher zeigte „Verfügbarkeit prüfen“ keine Daten
  - Bei „Alle Retention Policies“ zählen verdichtete Daten nur vor Beginn der Rohdaten, Zähler springen dadurch nicht hin und her

## 1.63.0 - 2026-12-06

### Neu

- **Sprachen**: Französisch, Spanisch, Portugiesisch (Portugal), Polnisch, Niederländisch und Italienisch als Beta
  - Maschinell übersetzt und in der Sprachauswahl mit „(Beta)“ gekennzeichnet; fehlende Texte erscheinen auf Englisch
  - Passende Zahlen- und Datumsformate (1.234,5 · 07/10/2026, Polnisch 07.10.2026, Niederländisch 07-10-2026 und €1.234,56); „Automatisch“ übernimmt Sprache und Format aus dem Browser
  - Mehrzahl nach der Regel der Sprache, etwa französisch „0 entité“, polnisch „2 pliki“ / „5 plików“
  - Auch die App-Optionen in Home Assistant (Zeitzone, Demo-Modus, WebDAV-Passwort) sind übersetzt

- **Energiebericht**: übersichtlicher und mit wählbaren Abschnitten
  - Kennzahlen als Kacheln mit Änderung zum Vergleich, Autarkie und Eigenverbrauch mit Füllbalken; Tabellen mit Anteilsbalken
  - Vergleich mit „Vormonat“, „Vorjahresmonat“ oder „Beide“; ist der Vergleichsmonat nur teilweise aufgezeichnet, steht ein Hinweis statt einer schiefen Prozentzahl
  - Diagramme mit Achsen, Rasterlinien und deutlicher unterscheidbarem Vergleichszeitraum
  - Erzeuger-Tabelle mit spezifischem Ertrag (kWh/kWp) aus der Anlagenleistung
  - Neue Setup-Karte „Energiebericht“: „Kurzfazit“, „Tageskalender“, „Speicher ausführlich“ (Vollzyklen, Ladezustand, Tage voll/leer) und weitere Abschnitte ein- und ausschalten
  - Ausdruck immer im hellen Design, mit Titel und „Seite x von y“ in Kopf- und Fußzeile (Chrome und Edge)
  - Auch auf dem Handy lesbar; der Knopf zum Bericht erscheint dort jetzt ebenfalls im Energiedashboard

- **Energie**: „Ladebericht“ je Wallbox oder Verbraucher
  - Druckblatt für einen Monat mit der geladenen Energie je Tag
  - Auf Wunsch mit Betrag (fester Preis je kWh oder Netzbezugspreis aus der Kostenanalyse); mit „Abgegeben von“/„Geladen von“ kommt eine Unterschriftszeile dazu
  - Einzurichten im Verbraucher-Dialog unter „Ladebericht erstellen“

- **Tabellen**: Anzeige „Dauer (hh:mm)“ für Zeilen in Stunden
  - Stunden laufen über 24 weiter, statt in Tage umgerechnet zu werden, etwa „36:15“ statt „01 12:15“
  - Wählbar neben „Dauer (TT hh:mm)“ in den Zeilen-Optionen unter „Anzeige“

- **Energie**: Polnischer Złoty (zł) als Währung
  - Wählbar in den Einstellungen und automatisch übernommen, wenn Home Assistant auf PLN steht
  - Feste Preise in gr/kWh, Grundpreis in zł/Monat; Preis-Entitäten in gr/kWh werden erkannt

### Behoben

- **Charts**: Legendeneinträge sagen Screenreadern, ob eine Serie zu sehen ist

## 1.62.0 - 2026-12-05

### Neu

- **Zählerrückgänge**: Spitzen aus mehreren zu hohen Werten erkennen und markieren
  - Lagen vor einem Rückgang mehrere Werte zu hoch, heißt die Einordnung jetzt „Spitze davor“ statt „Vermutlich Reset“ und nennt ihre Anzahl
  - Neuer Knopf „Werte davor markieren“ in Housekeeping und in der Bereinigung: Er markiert nur die zu hohen Werte, der Rückgang verschwindet danach von selbst
  - Lag der Stand länger zu hoch, heißt die Einordnung „Stand davor lange zu hoch“, mit dem Link „Zeitraum ansehen“
  - Als Spitze gilt das nur nach einem deutlichen Sprung nach oben; ein gewöhnlicher Reset bleibt „Vermutlich Reset“
- **Tabellen**: Zeitraum-Typ „Quartal“ für Spalten
  - Mit Versatz in Quartalen und Vorjahresvergleich wie bei den anderen Zeiträumen
  - Bisher zeigte der Platzhalter `{quartal}` nur das Quartal des Monats an, gerechnet wurde aber der Monat
- **Tabellen**: „Achsen tauschen“ unter Darstellung → Layout
  - Zeiträume stehen als Zeilen, Größen als Spalten; kleine Tabellen passen so neben einen Chart
  - Gilt in der Tabellen-Seite, in Dashboard-Kacheln, in der Lovelace-Karte und im CSV-Export; Formeln und Summen rechnen wie bisher
- **Statistik**: Abschnitt „Größte Entitäten“
  - Die zehn Entitäten mit dem meisten Speicher, umschaltbar auf die meisten Datensätze
  - Mit Anteil am Archiv als Balken und „Ø je Datensatz“; ein Klick führt zur Entität

### Geändert

- **Auswahl & Verlauf**: neu aufgebaut
  - Der Auswahl-Assistent ist ein Knopf in der Reiterzeile statt eines Banners
  - „Wege ins Archiv“ zeigt die Herkünfte als Karten mit Zahl; ein Klick filtert die Tabelle
  - Der Verlauf ist ein aufklappbarer Streifen mit der letzten Änderung, die Tabelle nutzt die volle Breite
  - Die Suche läuft live, die Kategorie wählt man im Auswahlmenü; die Leiste für mehrere Zeilen erscheint erst mit einer Markierung
- **Auswahl-Assistent**: Themen-Kacheln mit großer Zahl, alle gleich hoch
- **Breite Darstellung**: weitere Seiten nutzen die volle Breite
  - CSV-Export: alle zwölf Monate in einer Reihe, Vorschau neben den Optionen, in der Entitätenliste zusätzlich die Spalte „Datenzeitraum“
  - Backup / Restore: links Backups, rechts Verlauf und Rollbacks
  - Protokoll: beide Einstellungen nebeneinander, das Protokoll wächst mit der Fensterhöhe
  - Wiederherstellen, Dashboard bearbeiten und Auswahl-Assistent
- **Statistik**
  - Mit Breiter Darstellung stehen „Nach Typ“ und „Nach Auflösung“ nebeneinander; Kennzahlen, Wachstum und Speichernutzung nutzen die volle Breite
  - Indexdetails: Mit Breiter Darstellung stehen die Tabellen auf großen Bildschirmen zu zweit nebeneinander
  - Die Speichernutzung lädt schneller und ergibt dieselbe Summe wie die Kachel „Größe“ (Stand bis zu einer Stunde alt); die Kachel nennt jetzt „ohne Backups und Index“
  - „Wachstum über Zeit“ zeigt bei „Jahr“ und „Gesamt“ einen Punkt je Tag
- **Backup**
  - „Anzahl behalten“ und „Max. Alter“ wirken auch ohne neues Backup: Alte Backups werden stündlich aufgeräumt, eine gesenkte Anzahl wirkt innerhalb einer Stunde
  - Das neueste Backup bleibt immer erhalten, auch wenn es älter als „Max. Alter“ ist
  - Der Ausführungsverlauf zeigt bis zu 100 Läufe statt 10, die Dauer steht lesbar da („15 Min.“), und die Seite lädt schneller
- **CSV-Export**: Die Zeilenschätzung im Assistenten ist deutlich schneller
- **Protokoll**: Die automatische Aktualisierung pausiert, solange der Tab verborgen ist; eine markierte Zeile bleibt markiert, solange nichts Neues kommt

### Behoben

- **Statistik**
  - Beim Wechsel auf einen Zeitraum mit zu wenigen Daten blieb der vorige Verlauf stehen; jetzt erscheint ein Hinweis
  - Zeiten im Wachstumschart stehen in der Zeitzone des Servers und im eingestellten Format
  - Die Links der Speichertabelle stehen in der Akzentfarbe, und der Untertitel verspricht keine Aufschlüsselung nach Aufbewahrung mehr
- **Sortierpfeile**: Backup-Liste, Berichte, das Sortiermenü der Kartenansicht und der Energie-Langzeitvergleich zeigen die Richtung jetzt wie alle übrigen Tabellen (↓ aufsteigend, ↑ absteigend)
- **Backup**: Die Auslöser im Ausführungsverlauf sind übersetzt, und „Prüfen“ behält Sortierung und Seite der Backup-Liste
- **Protokoll**: Die Filter behalten nach der Auswahl ihre Beschriftung („Level: Warnungen“), und beim Rückgriff auf den lokalen Puffer steht der Grund dabei
- **CSV-Export**: Die Auswahlspalte war unnötig breit, und der Hinweis an einem gesperrten Download erschien nicht

## 1.61.0 - 2026-12-03

### Neu

- **InfluxDB-Import**: Zähler, die sich täglich, monatlich oder jährlich zurücksetzen
  - Die Vorschau fragt je Zähler den Reset-Zyklus ab und schlägt einen vor
  - Der Import ergänzt die 0 am Anfang jeder Periode, damit der Verbrauch stimmt; aufsummierte Zähler bleiben unverändert

### Behoben

- **Suche** auf Charts, Tabellen und Dashboards: Nicht passende Karten werden jetzt ausgeblendet
- **Ladefehler**
  - Energiedashboard, Wetterdashboard, Dashboard-Kacheln, Entitätenliste und CSV-Export zeigen einen Fehler mit „Erneut versuchen“, statt leer zu bleiben, „keine Werte“ zu melden oder bei „Lädt …“ zu hängen
- **Telefon und Tablet**
  - Entitätstitel, lange Chart- und Tabellennamen und die Auswahl „Importmodus“ passen auf den Bildschirm
  - Die Entitätenlisten im Import scrollen nicht mehr quer
  - Größere Trefferflächen für kleine Bedienelemente
- **Tastatur und Screenreader**
  - Tooltips, „Nur Favoriten“ und die Trend-Ringe im Energiedashboard funktionieren mit der Tastatur
  - Menüs schließen mit Escape und beim Weitertabben; der Fokus bleibt im mobilen Menü sowie beim Sortieren und Blättern erhalten
  - Sprunglink zum Inhalt, Überschrift auf der Übersicht, benannte Häkchen im Import und ansagbare Entitätsauswahl im Chart
- **Darstellung**
  - Nebentext und Warnfarbe sind kontrastreicher (alle Farbschemata)
  - Tooltips verursachen kein Querscrollen mehr und bleiben im Fenster
  - Unbekannte Adressen zeigen eine Seite mit Link zur Übersicht statt Rohdaten
- **Wetterdashboard**: Bei von Hand abgelesenen Heizzählern zählt die Uhrzeit der Ablesung; eine Ablesung am Abend des Monatsletzten gehört zum laufenden Monat
- **InfluxDB-Import**: Lange Entity-IDs brechen in Vorschau und Ergebnis um; „1 Domain“ statt „1 Domains“

## 1.60.0 - 2026-12-01

### Neu

- **Wetterdashboard**: Heizzähler, die von Hand abgelesen werden (etwa einmal im Monat)
  - Neue Auswahl „Erfassung“ im Dialog „Heizzähler“: „Laufend“ oder „Manuell abgelesen“
  - Der Verbrauch zwischen zwei Ablesungen gilt für alle Tage dazwischen; die Gradtagzahl zählt alle Tage, nicht nur die Ablesetage
  - Eine Ablesung am Monatsersten zählt zum Vormonat; die Monatstabelle zeigt die Ablesezeiträume im Tooltip
  - Der Reiter „Heizen“ zeigt einen Punkt je Ablesezeitraum und die Zahl der Ablesungen; abgelesene Zähler stehen für sich, getrennt von den laufenden
  - Liegen mehr als zwei Monate zwischen zwei Ablesungen, nennt ein Hinweis unter der Monatstabelle diese Lücke
- **Housekeeping**: Filter und Empfehlungen bei Ausreißern und Lücken-Erkennung
  - Chips über der Tabelle filtern nach Beurteilung (zu empfindlich, nicht geeignet, könnte feiner sein, passt, ausgeschaltet, noch keine Empfehlung) und zeigen die Anzahl
  - Ausreißer: „Könnte feiner sein“ und „Könnte gröber sein“ ersetzen „Passt“, wenn die Empfehlung von der aktuellen Stufe abweicht
  - Ausreißer: „Übernehmen“ gibt es bei jeder Zeile mit abweichender Empfehlung, nicht nur bei „Zu empfindlich“
  - „Empfehlungen übernehmen“ gilt für die Zeilen des gewählten Filters; Vorschau und „Rückgängig“ bleiben
- **Import**
  - CSV-Import: optionaler Zeitraum (von – bis), damit nur die Werte einer Lücke importiert werden
- **Darstellung**: Mit Breiter Darstellung nutzen auch die Datenqualität und die Seiten einer Entität (Verlauf, Werte bearbeiten, Konfiguration) die volle Breite
- **InfluxDB-Import**: Retention Policy wählbar
  - Neues Feld „Retention Policy“: Standard des Servers, eine einzelne Policy oder alle; die Liste füllt „Verbindung prüfen“
  - Bisher las der Import nur die Standard-Policy; Langzeitdaten in einer weiteren Policy bleiben nicht mehr unsichtbar

- **Zählerrückgänge**: neue Einstellung „Nur Fehlwerte melden“ für Zähler, die sich zu beliebigen Zeiten zurücksetzen
  - Resets gelten als normal und werden nicht mehr gemeldet
  - Fehlwerte, Spitzen und offene Rückgänge werden weiter gemeldet; „Fehlwerte automatisch markieren“ bleibt möglich
  - Housekeeping bietet die Einstellung an Zeilen mit „Vermutlich Reset“ an und führt diese Zähler in einer eigenen Liste

- **Charts**: Schwellen je Serie, etwa für einen Temperaturverlauf mit Ziel- und Grenzwerten
  - Knopf „Schwellen“ bei jeder Entität unter „Ausgewählt“: bis zu sechs Werte mit Farbe, Linienart (gestrichelt, gepunktet, durchgezogen, aus) und Beschriftung
  - „Bereich darunter“ färbt den Bereich bis zur nächsten Schwelle, „Bereich über der höchsten“ den darüber
  - „Kurve einfärben“ zeichnet die Kurve je Wertebereich in der Farbe der Schwelle; der Punkt in der Legende zeigt dann die Farben als Verlauf
  - Einzelne Schwellen lassen sich ausblenden; liegt eine außerhalb des sichtbaren Bereichs, steht ein Hinweis unter dem Chart
  - Dashboard-Kacheln und die Lovelace-Karte zeigen die Schwellen mit, ohne Beschriftung
- **Tipps**: Sieben neue Tipps im Meldungs-Center, unter anderem zur Lovelace-Karte, zum Verlaufs-Popup der Kacheln, zu Linie und Balken je Serie und zu „Archivlücken füllen“

### Geändert

- **Schalter**: Dauer und Anzahl in Charts und Tabellen
  - Charts: „Anzahl, Dauer in der Legende“ zeichnet nur die Anzahl; die Dauer (Ø und Σ) steht in einer eigenen Legendenzeile, ohne zweite Achse
  - Tabellen: Die Einschaltdauer eines Schalters erscheint als Zeit („18m“) statt als bloße Sekundenzahl
  - „1 Einschaltung“ statt „1 Einschaltungen“
- **Wetterdashboard**: Der Hinweis zu „Wetterzustand“ erklärt, dass er den Text der Wetterlage ändert und keine eigene Anzeige hat

- **Wetterdashboard**: Schneefalltage nutzen den Regensensor, wenn einer zugeordnet ist
  - Schnee zählt nur, solange der Sensor „Regen (ein/aus)“ an ist; meldet ein Wetterdienst Schnee ohne Niederschlag, gibt das keinen Schneefalltag mehr
  - Ohne diesen Sensor entscheidet wie bisher allein der Wetterzustand
- **Wetterdashboard**: Stunden mit Regen zählen nicht mehr als Sonne
  - Ist ein Sensor „Regen (ein/aus)“ zugeordnet, ist eine Stunde, in der er länger als 30 Minuten an war, keine Sonnenstunde, auch wenn es hell war
  - Betrifft Sonnenstunden, die Sonnenklasse des Tages (sonnig, wechselhaft, trüb), Kenntage und Rekorde; frühere Werte ändern sich rückwirkend
  - Ohne diesen Sensor ändert sich nichts
- **Charts**: Die Einstellungen der Legende stehen in einem eigenen Menü „Legende“ neben „Vergleichen“
  - „Statistik in Legende“, die Kennzahlen, „Legenden-Stil“ und „Legendengröße“ sind aus „Optionen“ dorthin umgezogen
  - Gilt im Chart-Editor und im Verlauf einer Entität

### Behoben

- **Wertänderungsfilter**: Das Lebenszeichen funktioniert jetzt auch bei Entitäten, die tagelang nichts senden
  - Nach Ablauf wird der letzte Wert erneut gespeichert, Tabellen zeigen den unveränderten Zählerstand statt „–“
  - „Zuletzt empfangen“ und Lücken-Erkennung zeigen weiter den echten Empfang
- **Import**: CSV- und Symcon-Import zeigen die mit „Archivlücken füllen“ ergänzten Zeilen in Vorschau und Ergebnis an, statt „0 Datensätze importiert“
- **Entitäten**: Die Liste behält ihre Sortierung beim Wechsel von Seite, Zeilen pro Seite, Suche und Filtern sowie beim Zurückkehren von einer Entität
- **Bereinigen**: Jahr oder Monat im Kalender zu wählen schließt das Popup nicht mehr
- **Bestätigungsdialoge**: Lange Entity-IDs werden umgebrochen statt abgeschnitten
- **Archiv**: Monate werden in zeitlicher Reihenfolge gespeichert
  - Tages- und Stundenansichten, Schalterdauer und Lücken-Erkennung konnten bei nicht der Reihe nach archivierten Monaten falsch sein; eine Prüfung beim Start repariert bestehende Archive
  - Verdichten behält die echten Zeitstempel von Zählern, sodass der Verbrauch des letzten Fensters nicht mehr in den Folgetag oder die Folgestunde wandert (früher verdichtete Monate bleiben unverändert), und behält den Stand vor jedem Reset
- **Datensicherheit**
  - „Zurücksetzen mit Backup vorab“ löscht erst, wenn das Backup nachweislich vorhanden ist
  - Ein abgebrochener teilweiser Restore wird beim nächsten Start zurückgerollt; übrig gebliebene temporäre Ordner werden entfernt
  - Messwerte mit einem Zeitstempel mehr als 15 Minuten in der Zukunft werden verworfen; ein einziger konnte den ganzen laufenden Monat verdecken
  - Eine beschädigte Entität hält Rotation, Abschluss der Auflösungsfenster und automatisches Verdichten der übrigen nicht mehr auf
  - Eine halb geschriebene letzte Zeile in einer Datendatei verschmilzt nicht mehr mit dem nächsten Wert
- **Energiedashboard**: laufender Monat und Jahr
  - Jahresbericht und Trend-Popups zeigen den ganzen Monat statt nur den letzten Tag
  - „Stärkster und schwächster Tag“ zählt Stunden von heute nicht mehr als Tage; die Detail-Balken mischen den Vormonat nicht mehr ein
  - Preislücken beim selbst genutzten PV-Strom erscheinen nicht mehr als fehlender Netzbezug-Preis; der Ø-Ladezustand ist zeitgewichtet
  - Ungültige Zahlen („nan“, „inf“) in der Einrichtung werden abgelehnt
- **Importe**
  - Formulare mit mehr als 1000 Feldern funktionieren (viele Entitäten oder Symcon-Variablen)
  - Home-Assistant- und VictoriaMetrics-Import holen und schreiben in Stapeln; lange Historien vieler Entitäten füllen den Arbeitsspeicher nicht mehr
  - Ein unerwarteter Fehler bei einer Entität oder Variablen reißt die übrigen nicht mehr mit; ein Abbruch leert die Vorschau nicht mehr; InfluxDB meldet einen Abbruch zwischen zwei Entitäten
  - Der Symcon-Upload zeigt Fehler wie eine volle Platte; Importe halten die Live-Aufnahme nicht mehr für ihre ganze Dauer an
  - Passwörter in einer InfluxDB- oder VictoriaMetrics-Adresse landen nicht mehr im Importbericht
- **Meldungen**
  - Stummgeschaltete Meldungen bleiben in Home Assistant stumm, egal in welcher Sprache angefragt wird
  - „Aufbewahrung konfiguriert, aber nicht aktiv“ erscheint nicht mehr bei eingeschaltetem Zeitplan; „Backup reagiert nicht“ lässt sich stummschalten
  - Bei eingeschränktem KI-Zugriff werden Meldungen mit Entitätsnamen nicht weitergegeben; die Notizen des Besitzers gehen bei ausgeschaltetem Zugriff nicht hinaus
- **Leistung**: Die Meldungsliste wird kurz zwischengespeichert, der Backup-Fortschritt durchsucht den Datenordner nicht mehr zweimal pro Sekunde, und ein pausierter CSV-Download hält die Aufnahme nicht mehr auf
- **Wetterdashboard**: Niederschlag je Monat zählt trockene Abschnitte bei Regensensor als 0; der Reiter Heizen funktioniert mit Sensoren in °F oder K; Zoll-Zähler behalten ihre Einheit; die Datenprüfung beachtet einen eigenen Zeitraum
- **Charts und Tabellen**
  - Die Entitätsseite zeigt bei einer Fehlerantwort des Servers einen Ladefehler mit Wiederholen statt eines leeren Charts
  - Rollierendes Jahr oder Dekade scheitert am 29. Februar nicht mehr; absurd große Zeitraum-Verschiebungen werden mit einer Fehlermeldung beantwortet
  - Tabellenformeln bleiben nach einem Wechsel des Zahlenformats gültig (Komma oder Punkt); ab der 27. Zeile bekommen Zeilen keinen Buchstaben mehr statt wieder bei A zu beginnen
  - Zahlen ab 1000 werden vor dem Komma nicht mehr gerundet (123 456 blieb „123 500“); gilt auch für die Lovelace-Karte
  - Charts ohne Daten verlieren ihre alte Legende; beim Speichern eines neuen Charts, einer Tabelle oder eines Dashboards kann nichts doppelt angelegt werden
- **Demo**: „Ergänzen“ behält Wetter und Gerätezyklen eines vorhandenen Tages, statt sie neu zu würfeln
- **KI-Assistent**
  - Die Datenabdeckung von Zählern über einen kurzen Zeitraum wird richtig berechnet (sie lag nie über 0,2)
  - Das Speichern der Einstellungen gilt ganz oder gar nicht, und unveränderte Werte zählen nicht mehr als neue Konfiguration
- **Barrierefreiheit**: Dropdown-Auswahlen melden ihren Zustand an Screenreader; das mobile Menü schließt mit Escape und erhält beim Öffnen den Fokus
- **CSV-Export**: Bei Stunden- oder Minutenauflösung wird die doppelte Stunde bei der Zeitumstellung im Herbst nicht mehr zu einem Wert zusammengefasst
- **Zeitumstellung im Herbst**: Schalter und Zustände werden in der doppelten Stunde nicht mehr zu lang gezählt; beide Stunden erscheinen als getrennte Balken
- **Entitäts-Migration**: Ein Vormonat, der noch nicht archiviert ist (in den ersten Tagen eines Monats), wird in Migration, Export und Vorschau mitgenommen; beim Löschen der Quelle geht er nicht mehr verloren
- **Entitäts-Migration (Fortsetzung)**: Auch die kleinsten und größten Werte verdichteter Daten werden übernommen
- **Backup**: Gelöschte Punkte, verdichtete Monate und Zustandstexte in einem Backup passen immer zu den Dateien derselben Entität, auch wenn sich Daten während des Backups ändern
- **Backup-Prüfung**: Das Prüfen eines Backups hinterlässt keine kleinen temporären Dateien mehr im Backup-Ordner
- **Aufbewahrung**: Eine Unterbrechung beim Entfernen alter Daten hinterlässt keine verwaisten Rollup-Zeilen mehr; der nächste Lauf macht die Arbeit fertig
- **Reaktionsfähigkeit**: Einstellungen und Zeilenaktionen (Löschen, Rückgängig, Vorschau) halten die Aufzeichnung und die Gesundheitsprüfung nicht mehr auf, solange die Datenbank beschäftigt ist
- **WebDAV-Backupziel**: „Verbindung testen“ sendet das Passwort nur an eine gespeicherte Adresse oder an eine https-Adresse mit Zertifikatsprüfung; andere Adressen müssen zuerst gespeichert werden
- **Vergleiche im Wetterdashboard**
  - „Aktuell trocken“ zählt über den Jahreswechsel weiter, statt am 1. Januar neu zu beginnen
  - Die Vorjahresspalte „bis jetzt“ zählt abends nicht mehr einen Tag mehr
  - Die Tagesspalte vergleicht rund um den 29. Februar genau einen Tag mit einem Tag
  - Die Zusammenfassung im Tagesverlauf lässt beim Vergleich den angefangenen heutigen Tag weg
- **Importe**
  - Ein eigener Zeitraum umfasst ganze Kalendertage der lokalen Zeitzone (die erste Stunde des ersten Tages fehlte bisher)
  - Der Zeitraum „Gesamte Historie“ von VictoriaMetrics- und InfluxDB-Import nennt seine Grenze von 10 Jahren
  - Nach einem Absturz liegengebliebene Upload-Dateien werden beim Start entfernt
  - Während ein Import oder eine Vorschau läuft, wird die Aufzeichnung anderer Entitäten nicht mehr aufgehalten; gesperrt ist jeweils nur die Entität, die gerade geprüft wird
- **Energiedashboard**
  - Die Kosten je Verbraucher folgen dem Gerät, nicht dem Namen: zwei Geräte mit gleichem Namen zeigen nicht mehr dieselben Kosten
  - Das Tageslastprofil ordnet jede Stunde ihrer eigenen Spalte zu; ein Ausfall verschiebt die späteren Stunden nicht mehr
- **Übersetzungen**: Einige noch deutsche Texte bei Importfehlern, den Prüfungen des Energiedashboards, der Logquelle und der Demo sind übersetzt; Beschriftungen mit Apostroph brechen Dropdown-Auswahlen nicht mehr

## 1.58.0 - 2026-11-27

### Neu

- **Darstellung**: Mit Breiter Darstellung nutzen Energie- und Wetterdashboard
  die volle Breite statt bei 1440 px zu enden
- **Wetterdashboard**: Heizkurve auf dem Reiter „Heizen“
  - Neue optionale Zuordnung „Vorlauftemperatur“ in der Einrichtung von Heizen
  - Ein Chip „Vorlauftemperatur“ über dem Streudiagramm schaltet es auf den Tages-Ø der Vorlauftemperatur gegen die Außentemperatur um
- **Wetterdashboard**: neue optionale Zuordnung „Wetterzustand“
  - Eine Wetter-Entität oder ein Sensor mit denselben Werten (rainy, snowy, …) sagt, ob es regnet, schneit oder hagelt
  - Wetterlage und Regen-Kachel nennen dann „Schnee“, „Schneeregen“ oder „Hagel“ statt „Regen“
  - Ohne sie steht bei höchstens 1 °C „Niederschlag“, da ein Ein/Aus-Regensensor Regen und Schnee nicht unterscheiden kann
  - Der Reiter „Langzeit“ zählt Schneefalltage, listet jede Schnee-Saison (erster und letzter Schnee, Tage, längste Folge) und ergänzt Schnee-Rekorde; gezählt wird erst ab der Archivierung des Wetterzustands, frühere Tage nach dem Nachimport seines Verlaufs aus Home Assistant
  - Mit einer Niederschlags-Zuordnung zeigt die Tabelle auch den Niederschlag dieser Tage (Wasseräquivalent, keine Schneehöhe)
- **Wetter- und Energiedashboard**: Spaltenhervorhebung in der Vergleichstabelle
  - Einstellung „Spaltenhervorhebung“ in der Einrichtung des Dashboards: Aus, Paare abwechselnd (Vorgabe), Hauptspalten oder Eigene Auswahl
  - Bei Eigener Auswahl werden Zeiträume im Menü „Spalten“ mit einem Stern markiert; die Auswahl gilt je Browser
- **Tabellen**: Dauerformat pro Zeile
  - Stunden lassen sich als „TT hh:mm“ anzeigen (Einstellung „Automatisch“ oder „Dauer“ je Entitäts-, Gruppen- und Formelzeile)
  - Nur Anzeige: Werte und Summen bleiben in Stunden
- **Schalter**: Anzahl der Einschaltungen
  - „Dauer“, „Anzahl“ oder „Beides“ pro Schalter auf der Entitätsseite und pro Serie im Chart-Editor; „Beides“ zeichnet die Dauer als Balken und die Anzahl als Linie auf einer zweiten Achse
  - Der Anzeigemodus der Entität gilt als Vorgabe für Charts, Kacheln und die Lovelace-Karte
  - Tabellen: neue Zeilenoption „Σ Einschaltungen“
  - Bereits archivierte Monate werden nachgezählt, automatisch nach dem Update oder mit „Aus dem Archiv nachrechnen“ in den Entitäts-Einstellungen; bis dahin meldet ein Zeitraum, dass die Anzahl noch nicht erfasst ist

### Geändert

- **Entitätenliste**: Das Filtermenü zeigt seine Optionen als Chips statt als Haken-Listen
  - Eine Zeile je Gruppe (Typ, Kategorie, Raum, Einheit) statt drei langer Spalten, und das Menü scrollt nicht mehr in sich selbst
  - Die Fußzeile des Menüs zeigt beim Auswählen die Zahl der Treffer
  - Neues „Zurücksetzen“ in der Kopfzeile des Menüs; der Hinweis zu ODER/UND steht hinter dem ⓘ
  - Eine gewählte Einheit lässt sich durch erneutes Anklicken wieder abwählen (die Zeile „Alle Einheiten“ entfällt)
- **CSV-Export**: Schritt 1 nutzt dasselbe Filtermenü wie die Entitätenliste statt drei einzelner Dropdowns (Typ, Kategorie, Einheit), mit Chips, „Zurücksetzen“ und Trefferzahl
- **Importe**: Das Filtermenü der Import-Tabellen (Home Assistant, VictoriaMetrics, InfluxDB) sieht aus wie das der Entitätenliste: Chips, „Zurücksetzen“ und Trefferzahl
- **Tabellen**: Zusätze in Klammern hinter dem Zeilennamen (z. B. „(ab 60 % des klaren Himmels)“) stehen in einer zweiten Zeile; die erste Spalte kann schmaler werden
- **Energiedashboard**: Feste Preise (Netzbezug, Einspeisung, Eigenverbrauch) werden in Cent eingetragen; bei einem Wert unter 1 erscheint ein Hinweis mit Korrektur per Klick (z. B. 0,0764 statt 7,64)
- **Charts**: „Donut“ lässt sich erst ab zwei Entitäten wählen; mit nur einem Wert war er ein voller Ring ohne Aussage (Zustands-Entitäten funktionieren weiter mit einer)
  - Ausnahme ist eine einzelne An/Aus-Entität: Ihr Donut teilt den Zeitraum in „An“ und „Aus“ auf (auch in Kacheln und der Lovelace-Karte)
  - Der Donut zeigt in der Mitte einen Wert: die Summe (bei An/Aus die Einschaltdauer, bei Zustands-Entitäten der größte Zustand), beim Überfahren einer Scheibe deren Wert; in Kacheln und der Lovelace-Karte nur, wenn genug Platz ist
- **Werte bearbeiten**: Die Spalten lassen sich sortieren
  - „Wert“: ein Klick sortiert absteigend (verrutschte Ziffern stehen oben), ein zweiter aufsteigend (Nullen stehen oben), ein dritter wieder nach Zeit
  - „Zeitstempel“: wechselt zwischen neueste und älteste zuerst
  - „Status“: erst Zeilen mit Befund, dann Zeilen ohne Befund zuerst, dann wieder nach Zeit
  - Die Sortierung gilt zusammen mit Filter und Zeitraum und bleibt nach dem Markieren erhalten
  - Bei „Jahr“ und „Gesamt“ sind die ersten 5.000 Werte der Reihenfolge erreichbar; ein Hinweis nennt das
- **Zählerrückgänge**: Nach einer einzelnen Spitze nach oben steht der gute Folgewert nicht mehr als „Vermutlich Reset“ da
  - Die Einordnung heißt „Spitze davor“ und nennt die Spitze und den früheren Stand; die Spitze selbst markierst du als Ausreißer
  - Der Filter „Ausreißer“ weist bei Zählern darauf hin, dass ein fallender Stand (z. B. eine 0) unter „Zählerrückgänge“ steht
- **Ausreißer**: Die Begründung nennt neben dem Vorwert auch den Folgewert
  - So sieht man in der Zeile, ob der Stand danach wieder üblich ist (Fehlwert) oder oben bleibt (echter Sprung)

### Behoben

- **Archiv**: Eine leere Archivdatei (0 Bytes) blockiert Neuaufbau, Abgleich und Energiedashboard nicht mehr; sie wird wie eine fehlende Datei übersprungen
- **CSV-Import**: „Werte sind Summen je Zeitraum … als laufenden Zählerstand speichern“ gilt nur für Zähler
  - Bei einem Sensor, Schalter oder einer Zustands-Entität als Ziel ist die Option ausgegraut und nicht gesetzt; bisher hätte ein Sensor aufaddierte Werte bekommen
  - Die Prüfung gilt auch, wenn das Formular anders abgeschickt wird, je Ziel-Spalte
- **Charts**: „Rohwerte“ wird mit dem Chart gespeichert; der Schalter im Editor springt nach dem erneuten Öffnen nicht mehr zurück
- **Schalter-Entitäten**: Balken und Linien zeigen Dauern (z. B. „2h 7m“) statt nackter Zahlen, gleich welcher Anzeigemodus gewählt ist
  - Gilt für Entitätsseite, Chart-Editor, Dashboard-Kacheln und Lovelace-Karte
  - Der Anzeigemodus gilt nur noch für die 0/1-Rohwerte (Zeitstrahl)
  - Im Zeitstrahl bietet die Legende „Min“, „Max“ und „Ø“ nicht mehr an, sie würden nur 0 und 1 zeigen
- **Charts**: Das Editor-Menü zeigt keine Optionen mehr, die beim gewählten Diagrammtyp nichts bewirken
  - Zeitstrahl: „Punkte“, „Fläche“ und „Linienstil“
  - Donut bei Zustands-Entitäten: „Aggregation“
  - Balken-Charts: „Dynamische Y-Achse“
  - Dauern: „Nachkommastellen“, da Dauern immer Stunden und Minuten zeigen
  - „Ausrichtung“ erst ab zwei Entitäten (bei einer war „Horizontal“ ein einzelner Balken); „Rollierend“ und „Dynamische Y-Achse“ entfallen in der horizontalen Ansicht
  - Legende „Aus“: „Statistik in Legende“ und „Legendengröße“ sind ausgeblendet (Chart-Editor und Entitätsseite)
  - Entitätsseite: „Nachkommastellen“, „Dynamische Y-Achse“ und „Durchschnittslinie“ sind bei den Diagrammtypen ausgeblendet, bei denen sie nichts bewirken; bei Schalter-Entitäten entfallen die „Nachkommastellen“ (auch in den Einstellungen einer Werte-Kachel), da sie „An“/„Aus“ oder eine Dauer zeigen
- **Einstellungen**: Optionen, die ohne ihre Voraussetzung nichts bewirken, sind ausgegraut oder ausgeblendet und behalten ihren gespeicherten Wert
  - Tabellen-Editor: „Einheiten ausrichten“ und „Einheiten kleiner“, solange die Einheiten ausgeblendet sind; „Vergleichsspalten absetzen“ und „Abweichung zum Vergleich“, solange die Tabelle keine Vergleichsspalte hat
  - Einrichtung Energiedashboard: „Nach Gruppe anzeigen“ bei den Verbraucheranteilen, solange die Kachel „Verbraucheranteile“ ausgeblendet ist; die Schwellen der Kenntage, solange ihr Bereich nicht angehakt ist
  - Einrichtung Wetterdashboard: die Schwellen für den Anteil am klaren Himmel ohne „Nach Sonnenstand“ und die Rolle „Sonnenhöhe“, Regentag nach Menge und nach Dauer ohne ihre Sensor-Rolle, die Heizschwellen ohne den Reiter „Heizen“
  - Backup: Die Uhrzeit ist ausgeblendet, solange „Automatisch erstellen“ aus ist
  - Archivierung: „Standard-Lebenszeichen“ ist ausgeblendet, solange der Standard-Wertänderungsfilter aus ist
  - Bereinigung: „Mindestalter der Markierung“ ist ausgeblendet, solange die „Automatische Bereinigung“ aus ist
  - Verdichtung: „Mindestalter“ ist ausgeblendet, solange die „Automatische Verdichtung“ aus ist
  - Auswahl-Assistent: „Auch bereits einsortierte Entitäten umsortieren“ ist ausgegraut, solange „Keine Kategorie“ gewählt ist
  - Entitäts-Einstellungen: „Nachkommastellen“ ist bei Schalter- und Zustands-Entitäten ausgeblendet, sie haben keine

## 1.57.0 - 2026-11-24

### Neu

- **Wetterdashboard**
  - Dauern in der Tabelle (Regenminuten, regenreichster Tag) bekommen eine zweite Zeile in Stunden bzw. Tagen und Stunden
  - Am Handy lässt sich die Legende der Vergleichsdiagramme einklappen (ab fünf Linien)
- **Handy**
  - Import-Reiter und Auswahlleisten mit vielen Einträgen lassen sich mit Pfeilen verschieben; Legenden mit vielen Jahren verdecken das Diagramm nicht mehr
- **Energiedashboard**
  - Zähler in Wh lassen sich den Rollen zuordnen (Netz, Einspeisung, Erzeuger, Speicher, Verbraucher); die Werte erscheinen in kWh
- **Entitäten**
  - Eine geänderte Einheit vermischt das Archiv nicht mehr: meldet eine Entität Wh statt kWh (oder W statt kW), werden die neuen Werte auf die gespeicherte Einheit umgerechnet; andere Einheitenwechsel erscheinen als Hinweis
- **Import**
  - CSV- und Symcon-Import: neue Option „Archivlücken füllen“ ergänzt in bereits vorhandenen Monaten nur fehlende Zeitstempel; vorhandene Werte bleiben unverändert
  - InfluxDB-, VictoriaMetrics-, Symcon- und Home-Assistant-Import (Langzeitstatistik): Die Vorschau weist darauf hin, wenn die Einheit der Quelle (z. B. Wh) von der gespeicherten (z. B. kWh) abweicht, und nennt den Faktor
  - Home-Assistant- und VictoriaMetrics-Import: Ein laufender Import lässt sich abbrechen; beim Abbruch während des Abrufs wird nichts geschrieben, bereits geschriebene Entitäten bleiben erhalten
  - CSV-Import: Die Maske zeigt die gespeicherte Einheit der Ziel-Entität, damit die Datei in der richtigen Einheit vorbereitet werden kann
  - Home-Assistant-Statistik: weniger Verbindungen beim Abruf, auch bei der Verfügbarkeitsprüfung
- **Tabellen**
  - Neue Zeilenoption „In Σ-Spalte“ (Automatisch, Ja, Nein)
    - „Ja“ addiert die Zellwerte der Zeile, auch bei Messwerten und Formeln; „Nein“ lässt die Zeile aus

### Behoben

- **Wetterdashboard**: Auf dem iPhone zeigt die Raumauswahl keine Lücken mehr zwischen Etage und Raum-Chips
- **Archiv**: Robustheit
  - Eine fehlschlagende Entität stoppt die Reparatur der Rollup-Dateien für die anderen nicht mehr; Fehler werden je Entität protokolliert
  - Alte offene Ingest-Claims (älter als 7 Tage) werden verworfen, statt bei jedem Start gemeldet zu werden
- **Tabellen**
  - Fehlende Werte werden nicht mehr als 0 gerechnet: ein Zeitraum ohne Daten zeigt „–“, und Formeln, die ihn verwenden, bleiben leer statt einen Scheinwert zu zeigen
    - Zähler ohne Daten in einem Zeitraum zeigen jetzt „–“ statt 0; echte Nullwerte bleiben 0

## 1.56.0 - 2026-11-20

### Neu

- **Wetterdashboard**
  - Niederschlag: der Reiter ist wie Temperatur & Klima und Wind & Sonne aufgebaut
    - Kacheln „Heute“, Stichtag-Leiste, „Niederschlag im Vergleich“ (7 Tage, 30 Tage, 12 Monate oder eigener Zeitraum, gegen Vorperiode oder Vorjahr)
    - Neue Stundenwerte für einen Tag, als Menge oder als Dauer in Minuten je Stunde
    - Die Tagesbalken im Jahreschart sind voll deckend und breiter; die rechte Achse zeigt ihre Einheit
  - Heizen in m³
    - Ein Gaszähler in m³ wird nicht mehr als kWh gerechnet; gibt es nur Gaszähler, rechnet und beschriftet der Reiter alles in m³
    - Gibt es Zähler in Wh, kWh oder MWh, bleiben Gaszähler mit Hinweis draußen
- **Dashboard**
  - „Legenden angleichen“: Karten, die in derselben Zeile beginnen, bekommen Legenden gleicher Höhe, sodass die Charts gleich weit enden; neu angelegte Dashboards starten mit eingeschaltetem Schalter, bestehende bleiben unverändert
  - Das Bearbeiten-Formular ist eine Karte mit den Gruppen „Layout“ und „Verhalten“; Löschen, Abbrechen und Speichern stehen rechts

### Geändert

- **Charts**: Anteile (%) neben Balken ohne Stapel
  - Die Achse bleibt absolut; die Segmente zeigen ihren Anteil am Stapel, über dem Balken steht die Summe
  - Ein reiner Stapel ohne Nachbarn wird weiter von 0 bis 100 % gezeichnet

### Behoben

- **Wetterdashboard**: Nachbesserungen
  - Raumlinien werden wieder in ihrer Farbe gezeichnet statt schwarz
  - Der Abstand über der Legende wird nicht mehr riesig, wenn das Diagramm vorher verborgen war
  - Am Handy zeigen die Raumkacheln die Etage unter dem Raumnamen, große Werte sind kleiner, die Heizperioden-Auswahl bricht um statt überzulaufen
  - „Anteil je Zähler“ im Reiter Heizen zeigt immer alle Zähler, auch wenn oben einer ausgeblendet ist
  - Der Text „zuletzt Regen“ sagt „am 17.11. um 23:52“ statt „um“, wenn es nicht am selben Tag geregnet hat
- **Energiedashboard**: Die Legende der Jahresbilanz überdeckt am Handy nicht mehr die Einheit „kWh“, auch bei mehreren Erzeugern
- **Reiterzeilen**: Breite Reiterzeilen und das Menü von Einstellungen/Housekeeping zeigen Pfeile, wenn Reiter am Rand verdeckt sind; ein Tipp scrollt weiter, der aktive Reiter wird beim Laden zentriert
- **Import**: Tabelle im Reiter Home Assistant
  - Nach einem Import aktualisiert sich die Tabelle sofort („Letzter Import“, Status), ein Neuladen der Seite ist nicht mehr nötig
  - Ein früheres Dry-Run-Ergebnis bleibt nach dem Import nicht mehr in der Spalte „Status“ stehen
  - Die Spalte „Verfügbar“ überlappt bei langen Zeiträumen nicht mehr die Spalte „Status“
- **Migration**: Zähler
  - Überlappende Werte der Quelle werden nicht mehr mit einem laufenden Zielzähler verzahnt; ab dem ersten Wert des Ziels gilt nur noch das Ziel, die Vorschau warnt davor
  - Damit entfällt der überhöhte Verbrauch am Tag der Umstellung
- **Archiv**: Robustheit nach Absturz oder Stromausfall
  - Archivdateien und Backup-ZIPs werden vor dem Umbenennen auf die Platte geschrieben
  - Leere Rollup-Dateien werden beim Start aus dem Archiv neu aufgebaut
  - Nullbytes im Hot-Buffer machen eine Zeile nicht mehr unlesbar

## 1.55.0 - 2026-11-17

### Neu

- **Entitäten**: Filter
  - Ein Menü „Filter“ ersetzt die vier Auswahlfelder für Typ, Kategorie, Raum und Einheit
  - Die gewählten Werte stehen als Tags unter der Leiste, einzeln entfernbar oder mit „Alle Filter zurücksetzen“
- **Charts**: Darstellung je Serie
  - Durchschnittslinie „Nur gleitend“: zeigt nur die geglättete Linie, die Rohlinie ist ausgeblendet (im Tooltip stehen weiter die echten Werte)
  - Chip „In Legende“ je Serie: ausgeschaltet bleibt die Serie im Diagramm und im Tooltip, steht aber nicht mehr in Legende und Statistik
- **Import**: Tabelle im Reiter Home Assistant
  - Neue Spalten „Kategorie“ und „Raum“ (nur, wenn es Kategorien oder Räume gibt), „Status“, „Letzter Import“ und „Importmodus“; die Spalten lassen sich über „Spalten“ ein- und ausblenden und sortieren, die Auswahl wird pro Browser gemerkt
  - „Letzter Import“ erfasst jede Importart; nie importierte Entitäten findest du mit „nie“ und dem Filter „Nie importiert“
  - Die Vorschau (Dry Run) trägt ihr Ergebnis in die Tabelle ein: importierbar, vollständig, keine Daten oder Fehler; Filter und eine Legende stehen über und unter der Tabelle
  - Die bisherige ausführliche Liste steht eingeklappt als „Details zur Vorschau“ unter der Tabelle
  - „Verfügbarkeit prüfen“ ohne markierte Entität prüft alle angezeigten Entitäten und füllt „Status“ („Daten vorhanden“ oder „Keine Daten“); neuer Knopf „Alle gefilterten markieren“; die Filter lassen sich kombinieren (z. B. „Nie importiert“ und „Daten vorhanden“); Suche, Filter und Sortierung bleiben nach einer Prüfung erhalten
  - Die Vorschau läuft im Hintergrund mit Fortschrittsanzeige
- **Import**: Filter
  - Das Menü „Auswahl“ filtert die Tabellen von Home Assistant, VictoriaMetrics und InfluxDB nach Kategorie, Raum und Typ; die gewählten Werte stehen als Tags, die sich einzeln entfernen lassen
  - Neue Zustandsfilter: „Länger nicht importiert (30 Tage)“, „Nicht unterstützt“ und „Markiert“ (Home Assistant), „Daten vorhanden“, „Keine Daten“ und „Markiert“ (VictoriaMetrics, InfluxDB)
  - Symcon: „Nicht zugeordnet“, „Zugeordnet“, „Einheit weicht ab“, „Ohne Namen“ und „Markiert“ zeigen, was an der Zuordnung noch zu tun ist
- **Import**: Prüfungen abbrechen
  - „Verfügbarkeit prüfen“ (Home Assistant, VictoriaMetrics, InfluxDB) lässt sich während der Prüfung abbrechen
- **Import**: Breite Darstellung
  - Die Importseite folgt der Einstellung „Breite Darstellung“; die Spalten der Import-Tabellen teilen sich die Breite gleichmäßig
- **Import**: Tabellen von Symcon, VictoriaMetrics und InfluxDB
  - Spalten lassen sich per Klick auf die Überschrift sortieren
  - VictoriaMetrics und InfluxDB zeigen auch „Kategorie“ und „Raum“ (nur, wenn es Kategorien oder Räume gibt) sowie „Letzter Import“, mit dem Filter „Nie importiert“ und dem Knopf „Alle gefilterten markieren“
  - „Verfügbarkeit prüfen“ geht auch ohne markierte Entität (VictoriaMetrics, InfluxDB) und prüft dann alle angezeigten
  - „Verbindung prüfen“ lässt sich abbrechen, etwa nach einem Tippfehler in der Adresse

### Geändert

- **Wetterdashboard**: Nachbesserungen
  - Raumauswahl: Der Etagenname bricht nicht mehr um, am Handy entstehen keine großen Lücken mehr
  - Vergleichsdiagramme behalten ihre Zeichenfläche, auch wenn die Legende mehrere Zeilen hat
  - Raumkacheln zeigen am Handy nur das Symbol, die Werte stehen auf einer Höhe
  - Bei mehr als acht Räumen gibt es weitere Farbtöne, damit keine Farbe doppelt vorkommt
  - Die Zeitraum-Auswahl bricht am Handy um
  - Wer aus dem Wetterdashboard kommt, sieht nur den Link dorthin zurück
- **Import**: Reiter
  - Neue Reihenfolge: Home Assistant, Symcon, VictoriaMetrics, InfluxDB, CSV-Datei, Reports; Home Assistant öffnet zuerst
  - InfluxDB ist nicht mehr als experimentell gekennzeichnet

### Behoben

- **Verdichten**: Wert an der Monatsgrenze
  - Das letzte Fenster eines Monats (z. B. 31.12. 23:55–24:00) bekam den Zeitstempel des Folgemonats und war in „Werte bearbeiten“ weder sichtbar noch korrigier- oder löschbar, floss aber in Monats- und Stundenwerte ein
  - Es bleibt jetzt in seinem Monat (23:59:59); bestehende Daten werden beim Start automatisch repariert

## 1.54.0 - 2026-11-16

### Neu

- **Lücken-Erkennung**: Empfehlung für die Schwelle
  - Die Konfigurationsseite zeigt unter dem Schwellenfeld die empfohlene Stufe und eine Beurteilung (zu empfindlich, passt, könnte feiner sein, nicht geeignet); die Empfehlung steht nach 14 Tagen Beobachtung bereit
  - Housekeeping → Lücken-Erkennung listet alle Entitäten mit Methode, Schwelle, gefundenen Lücken und Beurteilung
  - Empfehlungen lassen sich einzeln, per Auswahl oder gesammelt übernehmen; für mehrere Entitäten zugleich geht auch eine eigene Schwelle
  - Ein Popup zeigt vorher die Aufteilung und die betroffenen Entitäten, danach gibt es „Rückgängig“
- **Ausreißer-Erkennung**: Empfehlung für die Schwelle
  - Die Beurteilung zählt Grenzfälle, also Markierungen, die bei der nächstgröberen Einstellung verschwinden; echte Fehler wie verrutschte Ziffern zählen nicht gegen die Schwelle
  - Unter dem Schwellenfeld und in Housekeeping → Ausreißer steht je Entität die Beurteilung (zu empfindlich, passt, nicht geeignet, greift kaum, ausgeschaltet) mit den Grenzfällen je Stufe
  - Housekeeping → Ausreißer ersetzt die Liste der Entitäten über 1 % Quote durch diese Übersicht, mit Filtern, Sammelaktion, Popup und „Rückgängig“
  - Übernommen wird nur bei „zu empfindlich“; „Aus“ wird nie empfohlen
  - Die Meldung „Ausreißer-Erkennung markiert auffällig viel“ zählt zu empfindliche und nicht geeignete Entitäten
  - Nach dem Update misst Zeitarchiv jede Entität einmal neu, bei großen Historien dauert das
- **Wetterdashboard**
  - Karte „Tagesverlauf im Vergleich“ in der Übersicht
    - Temperatur, Niederschlag oder Sonnenstunden je Tag für 7 Tage, 30 Tage, 12 Monate oder einen eigenen Zeitraum (bis zu zehn Jahre)
    - Vergleich mit dem Vorzeitraum oder dem Vorjahreszeitraum als gestrichelte Linie, oder ohne Vergleich; eine Zeile fasst ihn zusammen
    - Ab etwa zwei Monaten zeigt die Karte Wochenwerte
    - In der Kartenauswahl ein- und ausblendbar
  - Zeiträume auf „Wind & Sonne“
    - „PV und Helligkeit“: 7, 14 oder 30 Tage oder ein eigener Zeitraum (bis zu drei Monate)
    - Das Stundendiagramm zeigt wahlweise den gewählten Tag oder das Mittel im Zeitraum; der Tooltip nennt Ertrag und Erwartung in kWh
    - „Die letzten Tage im Vergleich“: 7, 14 oder 30 Tage
- **Wertänderungsfilter**: Das Lebenszeichen ist einstellbar
  - 1, 3, 6, 12 oder 24 Stunden, je Entität (bei aktivem Filter) und als Standard unter Einstellungen → Archivierung; bisher fest 6 Stunden
  - Die Lücken-Erkennung kennt dafür die Stufe „3 Stunden“; „1 Tag“ heißt dort „24 Stunden“
- **Entitäten**: Räume aus Home Assistant in der Entitätsliste
  - Neue Spalte „Raum“ (über „Spalten“) und ein Filter „Raum“ mit „Ohne Raum“; die Etage steht als Tooltip dabei
  - Der Raum steht auch unter dem Titel der Entitätsseiten
  - Räume sind nur lesbar; geändert werden sie in Home Assistant
  - Braucht die Integration (sie reicht die Räume weiter); ohne sie gibt es weder Spalte noch Filter
- **Import**: InfluxDB-Import teilt große Entitäten automatisch in Abschnitte
  - Entitäten mit mehr als 10 Mio Werten werden nicht mehr abgewiesen; ein Aufteilen von Hand entfällt
  - Neuer Knopf „Abbrechen“ in der Fortschrittsanzeige
  - Der Import hält die Oberfläche nur noch kurz je Abschnitt an
- **Datenqualität**
  - Neu messen
    - „Neu messen“ in der Statuszeile, der Auswahlleiste und je Zeile aktualisiert die Zahlen sofort, statt auf die nächste automatische Messung zu warten
    - Die Statuszeile zeigt den Fortschritt, solange die Messung läuft
  - Auswahl, welche Befundarten die Meldung „Neue Befunde in der Datenqualität“ auslösen
    - Einstellungen → Meldungen; Lücken sind standardmäßig aus
    - Die Datenqualität-Seite zeigt weiterhin alles

### Geändert

- **Wetterdashboard**
  - „Tageslicht“ auf „Wind & Sonne“ besteht aus drei Karten
    - „Tageslicht“, „Die letzten Tage im Vergleich“ und „Tageslänge im Jahresverlauf“ haben je eine eigene Überschrift mit Hinweis und lassen sich einzeln ausblenden
  - Das Tagesbild schreibt „2,4 h Sonne von 3 h Tageslicht“ statt „von 3 h Sonne“
- **Lücken-Erkennung**: Mit Wertänderungsfilter oder gröberer Auflösung zählt sie Pausen zwischen empfangenen Werten
  - Lebenszeichen, Filter und Auflösung verfälschen sie nicht mehr; gezählt wird ab dem Update, der Beginn steht auf der Konfigurationsseite
  - Die automatische Anhebung der Schwelle und die Meldung „Lücken-Erkennung kann strukturell nicht zutreffen“ entfallen
  - Der Housekeeping-Abschnitt „Konfiguration“ (Entitäten, bei denen die Lücken-Erkennung nie zutreffen kann) geht in „Lücken-Erkennung“ auf, siehe Neu
- **Inaktive Entitäten**: Die Erkennung richtet sich nach empfangenen statt gespeicherten Werten
  - Ein Lebenszeichen des Wertänderungsfilters verdeckt keine ausgefallene Entität mehr
  - Gilt für Housekeeping, die Statuskachel und den Hinweis bei „Historisch“
- **Entitäten**: Die Entitätsliste merkt sich ihre Filter
  - Suche, Favoriten, Typ, Kategorie und Einheit bleiben erhalten, wenn man eine Entität öffnet und zurückkehrt
- **CSV**
  - Export: Das Limit je CSV-Datei steigt von 5 auf 10 Mio Zeilen
  - Import: Die Vorschau markiert Werte wie „34.049“ nicht mehr als mehrdeutig, wenn die Spalte den Dezimalpunkt eindeutig zeigt
- **Datenqualität**
  - „n. a.“ bei Zählerrückgängen wird erklärt
    - Ein Satz unter der Tabelle nennt den Grund (state_class total), auch auf Touch-Geräten
    - Die aufgeklappte Zeile sagt dasselbe, wenn es keine Einzelbefunde gibt
  - Die Statuszeile heißt jetzt „zuletzt vor spätestens …“ statt „älteste Messung vor …“
  - Deutlicherer Ladehinweis und einheitliche Filter
    - Beim Aufklappen einer Zeile erscheint ein Spinner mit dem Hinweis, dass große Entitäten bis zu einer Minute brauchen können; schlägt das Laden fehl, gibt es „Erneut versuchen“
    - Suche und Filter nutzen dieselben Dropdowns wie der Rest der App

### Behoben

- **Rücklinks**
  - Auf Entitäts- und Bereinigungsseiten erscheint der Link „← zurück zu …“ jetzt auch innerhalb von Home Assistant, wo der Browser die Herkunft nicht weitergibt, und erkennt Einstellungen, Backup und Logs als Herkunft
  - Die Bereinigungsseite, aus der Datenqualität geöffnet, bietet jetzt immer den Weg zurück, auch innerhalb von Home Assistant
- **Datenqualität**: „Dauerhaft ausblenden“ bei der Meldung „Neue Befunde“ hält jetzt, statt bei neuen Zahlen wiederzukommen

## 1.53.0 - 2026-11-15

### Neu

- **Wetterdashboard**: Weitere Sensoren und Räume
  - Bis zu 100 weitere Sensoren (bisher 20)
  - Neue Einstellung „Kachelgröße der weiteren Sensoren“ (automatisch, klein, mittel, groß) für die Kacheln auf dem Reiter „Temperatur & Klima“
  - Räume bekommen im Dialog „Räume“ eine Farbe (acht Farben, automatisch vergeben und änderbar); sie erscheint in der Raumauswahl über den Diagrammen, auf den Kacheln, in den Raumzeilen von „Zeiträume im Vergleich“ und bei den Raum-Bezeichnungen in der Einrichtung
  - Der Dialog „Räume“ ordnet Etagen und Räume (am Griff ziehen oder mit den Pfeilen); die Reihenfolge gilt für die Tabelle, die Raumkacheln und die Raumauswahl über den Diagrammen
  - In der Raumauswahl über den Diagrammen blendet ein Klick auf eine Etage alle ihre Räume aus oder ein

- **Wetterdashboard**: „Zeiträume im Vergleich“
  - „Alles zuklappen“ und „Alles aufklappen“ über der Tabelle; die Etagenköpfe zeigen ihre Raumzahl
  - Neue Einstellung „Etagen in der Tabelle“ legt fest, ob die Tabelle aufgeklappt oder zugeklappt startet

- **Wetterdashboard**: Gezeigte Jahre und Zeiträume wählen
  - „Temperaturen im Vergleich“: ein vierter Knopf „Eigener Zeitraum“ öffnet die Wahl von Start- und Endtag (bis zu zehn Jahre, das Ende höchstens heute; wird gemerkt; bei Zeiträumen über ein Jahr steht die Jahreszahl an der Achse)
  - „Vergleichsjahre“ (3, 5, 10 oder „Alle“) für Diagramm und Tabelle beim Niederschlag (der Mittelwert nutzt weiter alle kompletten Jahre) und für die „Tageslänge im Jahresverlauf“
  - „Heizperioden“ (automatisch, 3, 5, 10 oder „Alle“) für die Streudiagramme, die Kacheln mit der Steigung und die Monatstabelle im Reiter „Heizen“; das Menü „Heizperiode“ steht jetzt rechts

- **Wetter- und Energiedashboard**: Freie Wahl der Jahre im Reiter „Langzeit“
  - Neben „Letzte 5“, „Letzte 10“ und „Alle“ öffnet der Knopf „Zeitraum“ die Wahl von „Von Jahr“ und „Bis Jahr“
  - Sie gilt für alle Karten des Reiters (Rekorde, Kenntage, Matrix und die übrigen Diagramme) und wird gemerkt
  - Wetterdashboard: „Monatswerte je Jahr“ folgt jetzt der Wahl, statt immer die letzten zehn Jahre zu zeigen

### Geändert

- **Einrichtung von Wetter- und Energiedashboard**: Ungespeicherte Änderungen sind besser zu erkennen
  - „Speichern“ wird zum Hauptknopf mit dem Hinweis „Ungespeicherte Änderungen“, sobald es etwas zu speichern gibt
  - Beim Verlassen über einen Link der App (Menü, Reiter) fragt ein eigener Dialog statt des Browserdialogs

- **Wetterdashboard**: Ruhigere Übersicht
  - Große Zahlen auf den Kacheln, in der Überschrift und bei den Rekorden sind eine Stufe kleiner
  - Die obere Reihe der Wetterlage-Kacheln ist so hoch wie die untere: Regen zeigt kein „gestern“ mehr, Wind keine Richtung und keine Böen (beides steht weiter im Tooltip der Kachel)
  - Rekorde: „Sonnigster Monat“ ist jetzt ein großer Wert neben „Sonnigster Tag“

- **Einrichtung von Wetter- und Energiedashboard**: „Speichern“ und „Abbrechen“ bleiben beim Scrollen am unteren Fensterrand sichtbar

- **Ausreißer-Messung im Hintergrund**: Braucht bei großen Entitäten deutlich weniger CPU
  - Sie baut beim bloßen Zählen keine Erklärungstexte mehr und liest jede Entität einmal statt zweimal
  - Die Übersicht der markierten Werte und die Bereinigungsseite zeigen dieselben Zahlen wie zuvor

- **Protokoll**: Langsame Wartungsschritte werden gemeldet
  - Ein Schritt, der länger als 5 Sekunden braucht, erscheint als „Langsamer Wartungsschritt“ mit Name und Dauer
  - Die Ausreißer-Messung nennt zusätzlich die Entität und ihre Wertezahl, wenn eine länger als 3 Sekunden braucht

### Behoben

- **Entitätenliste**: Gespeicherte Spaltenbreiten nutzen den verfügbaren Platz
  - Früher gezogene Breiten halten die Tabelle auf breiten Bildschirmen nicht mehr schmal
  - Die Verhältnisse bleiben erhalten; „Spaltenbreiten zurücksetzen“ stellt die Standardbreiten wieder her

- **Statistik**: „Wachstum über Zeit“ zeigt dieselbe Größe wie die Kachel „Größe“
  - Diagramm und Sparkline der Kachel enthalten jetzt auch Rollups und Hot Buffer
  - Ältere Datenpunkte bleiben, wie sie waren; die Kurve springt deshalb einmal,
    sobald der erste neue Punkt dazukommt
  - Ein Tooltip an der Kachel „Größe“ und ein Hinweis unter dem Diagramm sagen,
    was mitgezählt wird
  - Die Summe unter der Speicher-Aufschlüsselung heißt jetzt „Gesamter belegter
    Speicher“

## 1.52.0 - 2026-11-15

### Neu

- **Wetterdashboard**: Weitere Sensoren übersichtlicher
  - Optional eine Kachel je Raum mit Temperatur und Luftfeuchte statt zwei
    Kacheln; einzustellen unter „Anzeige“ → „Weitere Sensoren in der
    Übersicht“, Standard bleibt „Einzeln“
  - Je Sensor lässt sich die Kachel in der Übersicht ausblenden; Tabelle und
    Diagramme zeigen ihn weiter
  - Der Button „Räume“ bei den weiteren Sensoren räumt von Hand gesetzte Räume
    auf (umbenennen, zusammenführen, löschen); der Raum steht als Chip auf der
    Kachel

- **Einrichtung**: Warnung bei ungespeicherten Änderungen
  - Im Wetter- und im Energiedashboard fragt die Einrichtung nach, bevor
    Änderungen verloren gehen
  - Nicht zugeordnete Kacheln sind gestrichelt und grau und fallen auf
  - Die Dialoge sind breiter, die Trefferliste der Entitätssuche zeigt mehr Zeilen
  - Die Abschnittskarten haben mehr Tiefe

- **Entität**: „zurück zum Wetterdashboard“ nach einem Klick auf eine Kachel

### Geändert

- **Wetterdashboard**: In der Einrichtung steht „Anzeige“ jetzt direkt hinter
  „Weitere Sensoren“
- **Wetterdashboard**: Die Außenlinien in den Vergleichsdiagrammen heißen
  „Temperatur außen“ und „Luftfeuchte außen“

### Behoben

- **Wetterdashboard**: Die Kacheln der weiteren Sensoren zeigen das Feuchte-Symbol
  statt des Thermometers und sind farbig statt grau

## 1.51.0 - 2026-11-14

### Neu

- **Housekeeping**: Duplikate auf Wunsch automatisch entfernen
  - Neuer Schalter „Automatisch entfernen“ im Abschnitt Duplikate, standardmäßig aus
  - Der stündliche Lauf markiert doppelte Zeitstempel der letzten 30 Tage,
    wahlweise nur bei gleichem Wert oder mit „größter Wert bleibt“
  - Jeder Lauf erscheint als Meldung und lässt sich ganz oder je Entität zurücknehmen
  - Einzelne Entitäten lassen sich ausnehmen; bei zu vielen neuen Duplikaten hält
    die Automatik für die Entität an

- **Import**: InfluxDB als weiterer Importreiter (experimentell)
  - Einmaliger Import der Historie aus einer InfluxDB 1.x, in die die
    Home-Assistant-Integration `influxdb` geschrieben hat
  - Adresse, Datenbank und optional Benutzer und Passwort; die
    Zertifikatsprüfung lässt sich bei selbstsigniertem https abschalten
  - Umbenannte Entitäten und Einheitenwechsel werden zu einer Zeitreihe
    zusammengeführt
  - Auch sehr große Historien lassen sich übernehmen: Die Entitäten werden
    nacheinander geholt und geschrieben, mit Fortschritt je Entität

- **Import**: „Verbindung prüfen“ bei VictoriaMetrics und InfluxDB
  - Testet Adresse, Zugangsdaten und Datenbank, bevor etwas markiert wird
  - Meldet, ob die Daten der Home-Assistant-Integration gefunden wurden, und
    weist eine nicht unterstützte InfluxDB-Version ab

- **Wetterdashboard**: „Standardwerte wiederherstellen“ bei Sonne und Tageslicht
  - Setzt die Helligkeits-Felder auf die Standardwerte zurück
  - Gespeichert wird erst mit „Speichern“, der Schritt lässt sich also noch verwerfen

### Geändert

- **Import**: Neben „Verfügbarkeit prüfen“ weist ein Hinweis darauf hin, dass
  zuerst Entitäten markiert werden müssen

### Behoben

- **Performance**: Dauerhaft hohe CPU-Last behoben
  - Die Ausreißer-Messung schlägt die Sprache nicht mehr für jede Zeile
    nach, der Server bleibt zwischen den Schreibvorgängen im Leerlauf

- **Import**: Ein Klick auf das Adressfeld des VictoriaMetrics-Imports oder
  das Datumsmuster-Feld des CSV-Imports öffnet keine Entitätenliste mehr

## 1.50.0 - 2026-11-13

### Neu

- **Dashboards**: Verlaufs-Popup statt Seitenwechsel
  - Ein Klick auf eine Chart-, Tabellen- oder Wertekachel öffnet den Verlauf
    als Popup über dem Dashboard; das Dashboard bleibt, wo es war
  - Zeitraum, Navigation, Vergleiche und Optionen funktionieren wie auf der
    Seite selbst; „Bearbeiten“ und „Als Seite öffnen“ führen zur ganzen Seite
  - Auf dem Smartphone fährt das Popup von unten ein
  - Energiedashboard-Popup: gleicher Rahmen und Schließen-Knopf wie beim
    Kachel-Popup, größer, Achsen im App-Format

- **Charts**: Mehrere Stapel in einem Chart
  - Bei „Gestapelt“ lässt sich jeder Balken-Serie in „Ausgewählt“ ein Stapel
    zuordnen; Balken ohne Stapel stehen einzeln daneben
  - Stapel lassen sich anlegen, benennen und auflösen; Einträge werden per
    Ziehen oder über das Feld „Stapel“ zugeordnet
  - Der Tooltip führt die Einträge eines Stapels beisammen auf, mit der Summe
    darunter; „Anteile (%)“ rechnet je Stapel
  - Die Legende fasst die Einträge eines Stapels zusammen: als Kopfzeile in der
    Tabelle, als gemeinsame Kapsel bei den Chips, jeweils mit der Summe
  - Auch bei Auflösung „Voll“ und horizontal: jeder Stapel steht in einer
    eigenen Kategorie, die übrigen Einträge einzeln daneben
  - Die Reihenfolge im Stapel lässt sich im Stapel-Block ändern, die Farben
    bleiben dabei gleich
  - Auch zusammen mit dem Vorjahres-/Vorperiodenvergleich: jeder Stapel
    bekommt einen blasseren Vergleichsstapel daneben
  - Gilt auch auf Dashboards und in der Karte; ohne Auswahl bleibt alles wie
    bisher in einem Stapel

- **Charts**: Linie oder Balken je Serie
  - In „Ausgewählt“ hat jede Zeile eines Zählers oder Messwerts ein Feld „Darstellung“: Auto, Balken oder Linie;
    „Auto“ bleibt wie bisher (Zähler Balken, Messwert Linie)
  - So lässt sich etwa ein Gesamtverbrauch als Balken neben gestapelten Einzelbalken legen oder ein Tageswert als
    Linie über Balken
  - Bei einer Linie gibt es zusätzlich „Eigene Achse“: Kleine Werte neben großen bleiben ablesbar, die Achse trägt
    die Farbe der Linie
  - Linien nehmen an Stapeln und an „Anteile (%)“ nicht teil
  - Gilt auch auf Dashboards, im Popup und in der Karte

- **Wetterdashboard**: Sonnenschein und Himmelszustand nach Sonnenstand
  (Einstellungen → Sonne und Tageslicht)
  - Die Helligkeit wird auf einen klaren Himmel bei der aktuellen Sonnenhöhe
    bezogen, dieselben Prozentwerte gelten damit das ganze Jahr
  - Gilt automatisch, sobald die Rolle „Sonnenhöhe“ belegt ist; ohne sie oder
    bei ausgeschaltetem Schalter bleibt es bei den festen lx-Werten
  - Einstellbar: Anteil für Sonnenschein (Standard 60 %) und ein Abgleich der
    Klarhimmel-Kurve an den eigenen Sensor

- **Tabellen**: Neu „+ Leerzeile“ fügt eine leere Zeile zwischen Abschnitten
  ein; sie ist eine Trennlinie mit ausgeblendeter Linie (Option „Linie
  ausblenden“)

- **Entitäten**: Der Auswahl-Assistent bietet passende Rollen der Dashboards an
  - Unter „Auswahl & Verlauf“ steht für kürzlich übernommene Entitäten, welche
    leere Rolle im Wetter- oder Energiedashboard sie füllen könnten; „Zuordnen
    und Dashboard öffnen“ öffnet die Einrichtung vorbelegt, gespeichert wird
    erst dort
  - Im Energiedashboard dient die Energie-Konfiguration von Home Assistant als
    Grundlage (Netz, Erzeuger, Speicher, Verbraucher); die Einrichtung hat
    dafür den Knopf „Aus Home Assistant übernehmen“
  - Treffer in der Liste zeigen, welche leere Rolle des Wetterdashboards sie
    füllen könnten
  - Eine neue Ansicht „Dashboards“ listet die noch leeren Rollen je Dashboard,
    die Vorschläge stehen als Standardtabelle

- **Dashboards**
  - Titel und Zeitraum-Leiste bleiben beim Scrollen oben stehen
    - Gilt für Dashboards mit Zeitraum-Navigation und die Übersicht; im
      Wetter- und Energiedashboard bleibt die Reiterzeile mit der
      Zeitraum-Steuerung stehen
    - Im Wetter- und Energiedashboard sitzt die Zeitraum-Steuerung in der
      Reiterzeile, die beim Scrollen stehen bleibt; im Reiter „Langzeit“ steht
      dort die Jahre-Auswahl
    - Auf dem Smartphone scrollt die Leiste mit
  - Fixierung per Klick auf das Schloss aufheben
    - Das Schloss neben dem Titel fragt nach und schaltet das Bearbeiten wieder
      ein, der Umweg über Dashboards → Bearbeiten entfällt
  - Rücklink zum Dashboard auf Chart-, Tabellen- und Entitätsseite
    - Wer eine Kachel öffnet, sieht oben „← zurück zum Dashboard“ (bzw. „zur
      Übersicht“), auch wenn der Browser die Herkunftsseite nicht meldet
    - „Verwendet in“ öffnet das Standard-Dashboard jetzt als Übersicht, wie die
      Navigation

  - Karten im Wetter- und Energiedashboard mit weichem Schatten, überall
    gleicher Abstand unter der Topnav

### Geändert

- **Dashboards**
  - Laden schneller, besonders mit vielen Entitäten und auf langsamen Systemen
    - Kacheln, Wetter- und Energiedashboard aktualisieren lange Zeiträume
      seltener und ohne Flackern
    - Das Kachel-Menü wiederholt die Entitätenliste nicht mehr je Kachel
    - Die Glocke in der Topnav fragt im versteckten Tab nichts mehr ab
    - Vergleichstabellen von Wetter- und Energiedashboard sowie der
      Temperaturverlauf des Wetterdashboards laden schneller
  - Wertekacheln in niedrigen Kacheln ohne Strich durch die Zahl
    - Bei geringer Kachelhöhe (Präziser Modus, Smartphone, große Schrift) läuft die
      Linie über den Min/Max-Werten nicht mehr durch den Hauptwert; die Sparkline
      wird dann gekürzt

- **Wetterdashboard**
  - Hinweistext zur Rolle „Sonnenhöhe“ nennt den Sensor „Solare Elevation“ der
    Integration Sun
  - Tagesbild beginnt mit dem aktuellen Tag und blickt nach rechts zurück
  - Die Wind-Kachel der Übersicht zeigt wieder Tief- und Höchstwert von heute
  - Abgewählte Einträge in der Legende von Heizdiagramm und Monatsvergleich
    bleiben erhalten, auch nach einer Änderung von Raumtemperatur oder
    Heizgrenze und nach dem Neuladen

- **Tabellen**
  - „Spalten gleichmäßig“ kürzt die Beschriftungsspalte nicht mehr
    - Die Breite richtet sich nach dem längsten Beschriftungstext statt nach der
      Breite beim Einschalten; per Ziehgriff gesetzte Breiten gelten weiter
  - Formeln folgen ihren Zeilen auch beim Löschen und Duplizieren
    - Zeilen-Buchstaben bleiben von oben nach unten alphabetisch; Formeln wie
      „A / B“ werden beim Löschen, Duplizieren und beim Wechsel von oder zu
      „Trennlinie“ mitgezogen, nicht mehr nur beim Verschieben
    - Zeigt eine Formel auf eine gelöschte Zeile, steht dort „?“ und die Zelle
      zeigt einen Fehler statt eines falschen Werts

- **Auswahl-Assistent**: Empfiehlt weniger
  - Temperatur & Klima: nur Sensoren mit Bereich; Zielwerte und Abgleiche
    stehen unter „Weitere Treffer“
  - System & Server: nur die Hauptwerte des Hosts, keine Einzelwerte je VM,
    Container, Platte oder App
  - Batterien: „Batterie schwach“ nur, wenn das Gerät keinen Prozentwert hat
  - Türen & Fenster: Öffnungsmelder unter „Weitere Treffer“
  - Doppelte: dasselbe Gerät aus zwei Integrationen steht einmal in der Liste,
    das andere unter „Weitere Treffer“
  - Vorauswahl: nur Kernpunkte sind angehakt, einige Themen starten ohne Haken
  - Die Kachel zeigt „empfohlen“ und wie viele davon „neu“ sind

- **Housekeeping**
  - Ausreißer: Ein dauerhafter Niveauwechsel wird nur noch einmal markiert, nicht mehr bis zu achtmal
    - Nach dem Update messen die Hintergrundläufe die Ausreißer-Quoten neu; bis dahin stehen sie als „nicht
      gemessen“ da, bei Leistungssensoren sinken sie voraussichtlich deutlich
  - Zählerrückgänge: Einordnung als Fehlwert genauer
    - Ein Rückgang gilt als Fehlwert, wenn der Stand innerhalb von 30 Minuten wieder den Vorwert erreicht (der erste
      Folgewert zählt immer); bisher galt das längere von 30 Minuten oder 10 Werten, bei langsamen Sendern stundenlang
    - Ein Rückgang über Mitternacht, der sofort zurückkehrt, ist ein Fehlwert und kein Tagesreset
    - Eine Folge niedriger Werte zählt als ein Fehlwert und wird ganz markiert
    - Zähler-Ausreißer: Nach einem Rückgang gilt der Stand davor weiter als Bezug, der gute Wert danach wird nicht mehr
      als Zuwachs markiert; nach einer Pause wird die Schwelle mit dem Abstand angepasst
  - Die Zeile „Gesamter Zeitraum“ zeigt nach Löschen und Rückgängig zunächst die alten Zahlen und zählt im Hintergrund
    neu, mit Hinweis unter der Tabelle; der Klick wartet nicht mehr bis zu 20 Sekunden
  - Die Duplikat-Zahlen von Matrix und Entfernen werden nebeneinander erklärt
  - Abgesichert nach einem Absturz: Rollups, die bei Rotation, Entfernen markierter Werte, Import oder Neuaufbau
    unterbrochen wurden, werden beim Start nachgezogen
  - Formulare der Oberfläche lassen sich nicht mehr von fremden Websites abschicken
  - Fehlermeldungen von Aufträgen zeigen keine Serverpfade mehr, nur Ursache und Dateiname

### Behoben

- **Wetterdashboard**: Die Regen-Kachel bricht die Seite nicht mehr ab, wenn es
  keine Sensor-Kachel dafür gibt

- **Housekeeping**
  - Verdichten: Als gelöscht markierte Fehlwerte flossen in Mittelwerte und Letztwerte ein und ließen sich nicht mehr
    zurückholen; sie fallen jetzt weg wie beim Entfernen
  - „Rückgängig“ nimmt genau die gezeigte Löschung zurück; ein zweites Absenden findet nichts mehr
  - Duplikate: Beim Entfernen bleibt der höchste Wert, und wer ein Duplikat einzeln ankreuzt, markiert genau diese Zeile
  - Rohwert hinzufügen: „21.5“ wurde als 215 gespeichert; die Eingabe wird streng gelesen, die Meldung nennt den
    gespeicherten Wert
  - Werte hinzufügen und korrigieren aktualisiert Hinweise, Zählerrückgänge, Min/Max und letzten Wert sofort; NaN und
    Unendlich werden abgelehnt
  - Fehlwerte-Regel: Ein Fehler bei einem Zähler hält die übrigen nicht mehr auf
  - Die Bereinigungsansicht zeigt einen Hinweis, wenn eine Aktion scheitert; die letzte Seite großer Zeiträume belegt
    nicht mehr den gesamten Arbeitsspeicher
  - Zeitraum-Sprung: Läuft der Browser in einer anderen Zeitzone als das Add-on, landete ein Sprung zum heutigen
    Datum rund um Mitternacht eine Periode daneben
  - Englische Oberfläche: Markierungsgründe und Datumsangaben der Bereinigung waren teils deutsch

## 1.40.0 - 2026-11-10

### Neu

- **Darstellung**: Breite Darstellung (experimentell) unter Einstellungen →
  Darstellung, standardmäßig aus
  - Übersicht, Dashboards, Charts, Tabellen und Entitäten nutzen auf großen
    Bildschirmen mehr Breite (ab 1200 px bis 1920 px), Energie- und
    Wetterdashboard bis 1440 px
  - Höchstens 5 Karten pro Zeile (Wetterdashboard: 6 Kacheln); die Hinweise
    hinter dem (i) starten zugeklappt
  - Je Dashboard umschaltbar: 4 Kacheln pro Zeile (ab 1500 px), ein Hinweis
    schlägt es vor und lässt sich wegklicken

- **Energiedashboard**: Aufbau wie im Wetterdashboard
  - Neuer Reiter „Vergleich“ mit „Zeiträume im Vergleich“: Bilanz und
    Verbraucher in einer Tabelle, mit Stichtag, Vorjahr-Spalten, Filter und
    Sortierung; „Gemessen“ zeigt, wie viel eigene Zähler erfassen
  - Bei mehreren Erzeugern stehen sie in der Tabelle einzeln, mit spezifischem
    Ertrag je Anlage (abwählbar im Setup); in der Jahresbilanz ist die Erzeugung
    dann je Erzeuger gestapelt
  - „Aufteilung des Verbrauchs“ als gestapelter Balken je Zeitraum (Reiter „Vergleich“) und je Jahr (Reiter „Langzeit“)
  - „Langzeit“ zeigt eine Größe über alle Jahre, Monat für Monat, als Tabelle
    oder Linien, und neu im Überblick
    - Jahresbilanz mit Autarkie und Eigenverbrauch, zwei neue Rekorde, neue
      Kenntage („Tage ohne Netzbezug“, „Hohe Einspeisung“)
    - „Jahre im Vergleich, Tag für Tag“ als Farbfelder
    - „Ertrag und Wetter“: Ertrag je Sonnenstunde und Verbrauch gegen
      Temperatur, sobald das Wetterdashboard die Werte kennt
  - „Was hat sich verändert?“ entfällt, die Verbraucher-Tabelle zeigt die
    Änderung

- **Wetterdashboard**: Weitere Sensoren nach Raum und Etage
  - Bis zu 20 weitere Sensoren (vorher 5), nur Temperatur und Feuchte
  - „Zeiträume im Vergleich“ mit einem einklappbaren Block je Raum, der Raum
    kommt aus der Area in Home Assistant (und lässt sich von Hand setzen);
    mit Etagen stehen die Räume darunter (braucht die neue Version der
    Integration); die Lovelace-Karte zeigt sie ebenfalls
  - „Nur Mittelwerte“ zeigt je Sensor eine Zeile
  - „Temperaturen im Vergleich“ und „Luftfeuchte im Vergleich“: Räume lassen
    sich ein- und ausblenden
  - Reiter „Niederschlag“: neue Tabelle „Niederschlag je Monat“ (4 Jahre, mit
    breiter Darstellung ab 1440 px 5; dazu Ø, Abweichung, Regentage); im
    Diagramm stehen Spanne und Tageswerte in der Legende, die Tageswerte haben
    eine eigene Achse

- **Demo-Modus**: Die Demo bringt jetzt eine fertige Oberfläche mit und
  umfasst 5 Jahre Historie
  - Energie- und Wetterdashboard eingerichtet, drei Dashboards („Übersicht“,
    „Energie“, „Wetter“), fünf Räume für „Temperatur & Klima“
  - „Neu erzeugen“ legt alles neu an; eigene Charts und Tabellen bleiben

- **Charts**: Die Legende lässt sich ausschalten und in zwei Größen zeigen
  (Normal, Klein), je Chart oder als Standard unter Einstellungen →
  Darstellung

- **Tabellen**: Neue Zeilen-Aggregation „Aktueller Wert“, z. B. für den
  Akkustand; ein Hinweis im Editor hilft, wenn Beschriftung und Zeitraum-Typ
  nicht zusammenpassen

- **Aktualisierung**: Geöffnete Tabellen, Charts und der Verlauf einer Entität
  laden ihre Werte jede Minute von selbst nach, solange der Tab sichtbar ist
  - Ein Chip zeigt den Stand, erklärt Pausen und bietet „Jetzt aktualisieren“
  - Abschaltbar unter Einstellungen → Darstellung

### Geändert

- **Wetterdashboard**: „Temperaturen im Vergleich“ zeigt 7 Tage, 30 Tage oder
  12 Monate (vorher 7, 30 oder 90 Tage)

### Behoben

- **Energiedashboard**: Der Reiter „Langzeit“ funktionierte nicht mehr, sobald
  im Setup ein Bereich abgewählt war
- **Charts**: Die Werte in der Legende laufen bei schmaler Breite nicht mehr
  über den Rand, sondern brechen in eine zweite Zeile um
- **Dashboards**
  - Im Präzisen Modus zeigt ein Tablet hochkant (521–820 px) jetzt zwei statt
    drei Kacheln pro Zeile, wie im normalen Modus
  - Der Zustands-Donut passt seine Größe an, wenn sich die Kachel ändert
  - Eine Kopie übernimmt jetzt Präzisen Modus, „Lücken auffüllen“ und
    Zeitraum-Navigation des Originals

## 1.31.1 - 2026-11-08

### Geändert

- **Charts**: Der Vorjahresvergleich zeigt die Vergleichsreihe über den ganzen
  Vorjahreszeitraum (bei einem laufenden Monat also den ganzen Vorjahresmonat)
  - Die Summe „bis zum gleichen Tag“ und die Vergleichstabellen bleiben beim
    gleichen Stichtag

### Behoben

- **Sicherheit**: Die Einheit eines Sensors wird in den Hinweisen der Diagramme
  jetzt maskiert (Monatsvergleich und Niederschlag im Wetterdashboard)
- **Charts**: Ein Chart lässt sich nicht mehr mit mehr als 25 Entitäten
  speichern; so ein Chart war danach nicht mehr darstellbar
  - Der Editor sperrt die 26. Auswahl mit einem Hinweis
  - Ein schon zu großes Chart bleibt bearbeitbar
- **Chart-Editor**: Ein Serverfehler erscheint als Fehler mit „Erneut
  versuchen“ statt als „Keine Daten“; nach dem Leeren der Auswahl zeigt eine
  noch laufende Abfrage nichts mehr an
- **Tabellen**: Ein Ladefehler im Tabelleneditor erscheint als Fehler statt als
  leere Zellen
- **Meldungen**: Eine Meldung, die direkt auf eine Bestätigung folgte,
  verschwand sofort wieder
- **Mobiles Menü**: Das geschlossene Menü ist nicht mehr per Tab erreichbar
- **Jahresvergleich**: Die Legende rechnet das Vorjahr bis zum gleichen Tag
  und nennt das richtige Jahr, auch wenn der Browser in einer anderen
  Zeitzone steht
- **Wetterdashboard**:
  - Eine langsame frühere Auswahl überschreibt keine spätere mehr
  - Enter in einem Textfeld der Einrichtung sendet das Formular nicht mehr ab
  - Der Monatsvergleich bleibt nach einem Ladefehler mit „Erneut versuchen“
    stehen
  - Die Grenzen der Himmelsklassen lassen sich auch bei sehr niedriger oder
    hoher Sonnenschwelle leer lassen
  - Eine unbekannte Einheit des Luftdrucks ergibt keine Tendenz mehr; PV-Leistung
    wird auch mit „KW“ oder „w“ erkannt
  - Ein Wert, der seit dem Vorabend gilt, füllt auch den Tagesanfang, wenn eine
    Auswertung genau an diesem Tag beginnt (1. Januar, Monatsanfang der
    Kenntage)
  - Rekord-Werte laufen bei mittlerer Breite nicht mehr aus ihrer Kachel
  - Die Dialoge haben einen Namen für Screenreader
- **Demo-Modus**: Die Wetter-Historie hatte an einer Stelle einen doppelten
  Messpunkt

## 1.31.0 - 2026-11-07

### Neu

- **Wetterdashboard**: Ein Klick auf eine Kachel im Tagesbild öffnet den Tag im
  Detail.
  - Helligkeitsverlauf mit der Sonnen-Schwelle
  - Temperatur, Niederschlag und Wind des Tages, soweit zugeordnet
  - Vierte Kachel: Luftdruck, sonst Luftfeuchte, sonst Spitzenhelligkeit
  - „Als Stichtag setzen“ übernimmt den Tag für die ganze Seite
- **Wetterdashboard**: Die Einrichtung erklärt, was eine Rolle erwartet.
  - Kurzhilfe mit Beispielen je Rolle im Auswahldialog
  - „Niederschlag (Menge)“ braucht einen Zähler (Tages- oder Gesamtmenge);
    Sensoren, die nur Momentanwerte liefern, stehen ausgegraut unter
    „Nicht wählbar“
- **Wetterdashboard**: Die Kacheln sehen neu aus, mit Icon und größerem Wert.
  - Kachelstil in der Einrichtung wählbar: „Plakette“ oder „Getönte Fläche“
  - Gilt für die Übersicht sowie die Kennzahlen unter Niederschlag und
    Tageslicht
- **Wetterdashboard**: Der Reiter Heizen beginnt mit vier Kacheln.
  - Verbrauch, kWh je Gradtag, Gradtagzahl und Heiztage der gewählten Heizperiode,
    jeweils im Vergleich zur Vorperiode
  - Die laufende Periode wird mit demselben Ausschnitt der Vorperiode verglichen
  - Die Auswahl der Heizperiode steht jetzt oben und gilt für die ganze Seite

### Behoben

- **Wetterdashboard**: Wintermonate fehlten in der Monatsübersicht und in den
  Kenntagen, wenn die Temperatur lange gleich blieb
  - Der letzte Wert gilt jetzt bis zu 12 Stunden weiter; ein längerer Ausfall
    bleibt eine Lücke
  - Tagesmittel werden dadurch genauer
- Die Knöpfe am Ende von Dialogen im Wetter- und Energiedashboard sowie in der
  Migration saßen ohne Abstand nebeneinander

## 1.30.0 - 2026-11-05

### Neu

- **Wetterdashboard**: Mehr aus dem Helligkeitssensor der Wetterstation.
  - **Sonnenscheindauer**: Neue Rolle „Helligkeit“; als Zeile in der Tabelle mit
    Sonnenstunden und sonnigstem Tag. Die Schwelle, ab der eine Stunde als
    sonnig zählt, ist einstellbar
  - **Tageslicht**: Neue Rolle „Helligkeit Dämmerung“. Der Reiter Wind & Sonne
    zeigt die Kurve des Tages mit Nacht, Dämmerung und Tag, Tagesbeginn und
    -ende, Tageslänge und einen Vergleich der letzten Tage; die Schwellen sind
    einstellbar
  - **Wetterlage**: Eine Karte auf der Übersicht fasst Himmel, Wind (Beaufort),
    Regen und Temperatur zusammen, mit Symbol, einem kurzen Satz und Angaben wie
    Böen, Tageshöchst- und -tiefstwert und Sonnenstunden. Bei einem früheren Tag
    zeigt sie die Zusammenfassung dieses Tages
  - **Tagesbild**: Auf der Übersicht zeigt je eine Karte die letzten 14 Tage als
    sonnig, wechselhaft oder trüb, mit den Sonnenstunden an den hellen Stunden.
    Ein Klick wählt den Tag aus
  - **Sonnenstunden**: Im Reiter Wind & Sonne zeigt eine Kurve den Tagesverlauf
    der Süd-Helligkeit; die Stunden über der Sonnen-Schwelle sind hinterlegt, die
    Überschrift nennt Sonnenstunden und Spitze
  - **Sonnenschein-Kachel**: Die Sonnenstunden von heute stehen auch als Kachel
    im Reiter Wind & Sonne, mit dem Vortag darunter
  - **Sonne im Langzeit**: Der Monatsvergleich zeigt auch die Sonnenstunden je
    Monat, die Kenntage ergänzen Sonnentage und trübe Tage je Jahr, die
    Jahresübersicht färbt jeden Tag nach seiner Klasse, und die Rekorde nennen
    den sonnigsten Tag und Monat sowie die längste sonnige und trübe Folge
  - **Heizen**: Die Tabelle der Gradtagzahl zeigt nur Monate mit Werten und die
    Spalte Δ erst mit zwei abgeschlossenen Heizperioden; sie nutzt die volle
    Breite
  - Die Hinweistexte hinter dem (i) sind auf der ganzen Seite zunächst
    eingeklappt
  - **Karten ein- und ausschalten**: In der Einrichtung unter „Anzeige“ lassen
    sich die Karten einzeln ausblenden; angeboten werden nur Karten, für die eine
    Entität zugeordnet ist. Fehlt einem Reiter damit jede Karte, entfällt er
  - **Weitere Sensoren**: Feuchtesensoren (Einheit „%“) lassen sich wie
    Temperatursensoren hinzufügen; der Reiter Temperatur & Klima zeigt sie in
    einem eigenen Diagramm „Luftfeuchte im Vergleich“
  - Die Kartenauswahl ist nach Reiter geordnet; der Reiter Heizen und seine
    Einstellungen stehen als „Experimentell“ in einem eigenen Block
  - Die Wetter-Reihen der Demo-Daten haben fünf Jahre Historie, damit die
    Langzeitkacheln etwas zeigen; der Rest behält seinen Zeitraum
  - Die Demo-Daten enthalten die beiden Helligkeitssensoren, Windrichtung und
    Sonnenhöhe mit Verlauf; die Helligkeit schwankt nun zwischen trüben und
    sonnigen Tagen
  - **Vorschlagen** erkennt auch Windrichtung, Sonnenhöhe und die PV-Leistung
  - **Experimentell**: Im Reiter Heizen lassen sich die Punkte des
    Streudiagramms nach Sonne einfärben, und eine Tabelle vergleicht kWh je
    Gradtag an sonnigen, wechselhaften und trüben Tagen; ein Unterschied wird nur
    genannt, wenn er sich vom Zufall abhebt
  - **Experimentell**: Mit der neuen Rolle „PV-Leistung“ zeigt der Reiter Wind &
    Sonne den Tagesertrag gegen die Erwartung aus der Helligkeit, mit markierten
    Abweichungen und dem Verhältnis nach Uhrzeit
  - **Wetterlage**: Mit der neuen Rolle „Windrichtung“ nennt sie, woher der Wind
    weht; ein Chip zeigt, bis wann es gestern hell war. Die Grenzen von trüb,
    bewölkt, heiter und sonnig lassen sich in der Einrichtung selbst festlegen
  - **Tageslicht**: Eine Linie je Jahr zeigt die Tageslänge im Jahresverlauf.
    Mit der neuen Rolle „Sonnenhöhe“ steht im Vergleich der letzten Tage auch,
    bei welchem Sonnenstand der Sensor Tag meldet (Hinweis auf Verschattung)
  - **Wetterlage**: Die Karte gibt es in drei Darstellungen (Groß, Kompakt,
    Leiste), einstellbar unter „Anzeige“; der Satz bricht nur zwischen den
    Sätzen um
  - **Monatsübersicht**: Die Tabelle „Mitteltemperatur je Monat und Jahr“ lässt
    sich auf Niederschlag und Sonnenstunden umschalten. Die Farbe zeigt die
    Abweichung vom Mittel des Monats in Prozent, die letzte Spalte ist die
    Jahressumme kompletter Jahre; der laufende Monat steht ohne Vergleich da
  - **Tageslicht** (experimentell): Die Tabelle der letzten Tage hat weniger
    Spalten (Dämmerung und Sonnenhöhe jeweils als Paar) und zeigt die Änderung der
    Tageslänge zum Vortag; der heutige Tag steht als „läuft“. Die Kurve der
    Tageslänge im Jahresverlauf wird glatter und beginnt je nach Standort erst
    oberhalb von 0 h
  - **PV und Helligkeit**: Die Erwartung steht als gestrichelter Rahmen hinter
    dem Ertrag, eine Marke nennt die Abweichung. Ein Klick auf einen Tag zeigt
    darunter, wie die Anlage an diesem Tag Stunde für Stunde zur Erwartung
    stand, mit einem Band für „im Rahmen“
  - **Rekorde**: Die Karte steht jetzt ganz oben im Reiter Langzeit und zeigt
    die Rekorde in drei farbigen Gruppen (Temperatur, Wind und Regen, Sonne),
    mit den wichtigsten Werten groß; jede Zeile führt zum Tag. Eine Folge, die
    noch läuft, endet „heute“
  - **Heizen**: Die Gradtag-Tabelle zeigt je Periode kWh je Gradtag groß und
    Gradtage und kWh klein darunter; die Veränderung steht als farbige Pille
    daneben. „Heizen und Sonne“ zeigt drei Kacheln mit einer Anteilsleiste
    und einem Ergebnis-Chip statt einer Tabelle
- **Übersicht**: Oben stehen statt der Statistik-Kacheln jetzt Kacheln, die zu
  den Dashboards und Seiten führen, mit Farbe und einer Infozeile
  - Welche Kacheln (bis zu 10) und in welcher Reihenfolge, lässt sich unter
    Einstellungen → Darstellung einstellen
  - Die Statistik-Kacheln sind optional: „Nur bei Auffälligkeit“ zeigt einen
    schmalen Streifen, wenn in Housekeeping etwas offen ist, „Immer“ zeigt sie
    wie bisher. Bestehende Installationen behalten sie, neue starten mit dem
    Streifen; die Zahlen stehen weiter unter System → Statistik
- **Lovelace-Karte, Dashboard-Bausteine**: Die Karte zeigt neben Charts und
  Tabellen auch fertige Ausschnitte der Dashboards (Quelle „Dashboard-Baustein“)
  - Tabellen: Zeiträume im Vergleich aus Energie und Wetter sowie Jahre × Monate
    aus der Energie, jeweils mit den Zahlen des Dashboards
  - Diagramme: Monatsvergleich aus Energie und Wetter (Jahre als Linien mit
    Mittel und Spanne), die Jahresübersicht des Wetters als Heatmap sowie
    Verbraucher- oder Versorgungsanteile und das Tageslastprofil der Energie
  - Kennzahlen: Kacheln mit Wert, Veränderung zur Vorperiode und Verlauf aus der
    Energie (Erzeugung, Verbrauch, Netzbezug, Einspeisung) und aus dem Wetter
    (Wert mit Höchst- und Tiefstwert oder Tagessumme)
  - Zu den Energie-Kennzahlen lassen sich Autarkie und Eigenverbrauch (die
    Veränderung in Prozentpunkten) und, wenn ein Speicher eingerichtet ist, der
    Speicher mit Saldo, Ladestand, Ladung und Entladung wählen
  - Eine größere Speicher-Karte zeigt den Speicher mit Batterie-Symbol
    (Füllstand), Saldo, Veränderung, Ladung und Entladung; bei einem Tag mit der
    Kurve des Ladestands
  - Langzeit der Energie: Rekorde als Kacheln, Kenntage je Jahr (bis heute oder
    ganze Jahre) und „Was hat sich verändert?“ mit wählbarer Zahl von Verbrauchern
  - Anteile, Tageslastprofil und Energie-Kennzahlen haben einen Zeitraum (Tag,
    Woche, Monat, Jahr) und einen Versatz in Perioden zurück
  - Rollen und Formeln bleiben im Dashboard eingerichtet; nicht eingerichtete
    Bausteine fehlen in der Auswahl
  - Nur für Administratoren; braucht die aktuelle Integration

### Geändert

- **Charts**: Kacheln und Chart-Seite zeigen die Y-Achsen besser.
  - **Kachel**: Die Einheit steht oben an der jeweiligen Achse
  - **Chart-Seite**: Bei zwei Achsen wird die rechte nicht mehr abgeschnitten,
    und nur noch die linke zeichnet gestrichelte Hilfslinien
  - Das Symbol „Als Bild speichern“ oben rechts im Chart entfällt

### Behoben

- **Import**: Wird ein früherer Monat nachträglich importiert, zeigt der erste Tag
  des Folgemonats bei Zählern jetzt den richtigen Zuwachs statt 0.
- **Index-Reparatur**: Nach „Index reparieren“ ist die Karte nicht mehr rot, und
  die Meldung in der Glocke verschwindet.

## 1.20.0 - 2026-11-03

### Neu

- **Wetterdashboard**: Eine neue Seite für Wetterwerte, aufgebaut wie das
  Energiedashboard.
  - Außentemperatur, Niederschlag, Luftfeuchte, Luftdruck, Wind, Böe und
    Strahlung werden je einer Entität zugeordnet
  - Kacheln mit dem aktuellen Wert; Tabelle mit Heute, Gestern, Monat und Jahr
    gegen den Vorjahreszeitraum (Stichtag über die Leiste der Dashboards wählbar)
  - Niederschlag mit Zähler oder mit einem Regensensor ein/aus
  - Monatsvergleich der Jahre als Linien
  - Reiter Niederschlag (Laufsumme, Regentage, Trockenphasen) und Langzeit
    (Kenntage, Rekorde, Jahresmatrix)
  - Mit zugeordneten Heizzählern: Reiter Heizen mit Gradtagzahl und kWh je Gradtag
  - Einschalten über die Dashboard-Übersicht; in Backups und selektivem Restore
    enthalten, als Startseite wählbar, Demo-Daten inklusive

- **Energiedashboard**
  - **Reiter Langzeit**: Ein neuer Reiter vergleicht Zeiträume
    über die Jahre, aufgebaut wie der Langzeit-Teil des Wetterdashboards.
    - Vergleichstabelle für Dieser Monat, Letzter Monat und Dieses Jahr gegen den
      Vorjahreszeitraum, mit Stichtag; dazu Eigenverbrauch, Autarkie, Speicher und
      mit eingetragener Anlagenleistung (kWp je Erzeuger) der Ertrag je kWp und je
      Einstrahlung
    - Monatsvergleich der Jahre als Linien mit Mittel und Spanne, Matrix
      **Jahre × Monate** mit Abweichung vom Mittel
    - „Was hat sich verändert?“ zeigt die Verbraucher mit der größten Änderung
    - Rekorde seit Archivbeginn
    - **Kenntage je Jahr** in drei Paaren (fast autark und Überschusstage, Sonnentage
      und trübe Tage, Speicher stark und kaum genutzt), wahlweise für ganze Jahre
      oder nur bis heute; ein Klick zeigt die Tage im Jahreskalender
    - Die Schwellen der Kenntage stehen im Setup unter „Kenntage“
    - „Letzte 5“, „Letzte 10“ oder „Alle“ begrenzt die Jahre für Monatsvergleich,
      Matrix und Kenntage
    - Im Setup unter „Langzeit“ lassen sich die Blöcke der Tabelle und jede Karte
      ein- und ausschalten
  - **Datumsauswahl**: Ein Klick auf das Datum im Energiefluss öffnet den
    Kalender. Je nach Zeitraum springt er zu einem Tag, Monat oder Jahr.

- **Entitäten**
  - **Kategorien**: Entitäten lassen sich zusätzlich zu den Sternen
    nach Thema ordnen, zum Beispiel Wärmepumpe oder Solar.
    - Neuer Reiter **Kategorien**: anlegen, umbenennen, einfärben, per Ziehen
      sortieren (mit Vorschlägen beim ersten Öffnen)
    - Entitätenliste: Spalte **Kategorie**, Sortierung und Filter; zugeordnet
      wird im Auswahlmodus oder in der Konfiguration einer Entität
    - Der Auswahl-Assistent schlägt eine passende Kategorie vor
    - Filter auch in „Auswahl & Verlauf“ und im Export
    - Der selektive Restore stellt Kategorien wieder her
  - **Kennzahlen im Kopf**: Über den Reitern jeder Entität stehen jetzt
    die Kennzahlen aus der Entitätenliste (Typ, Einheit, erster und letzter Wert,
    Datensätze, Größe, je nach Typ Wertebereich oder Zählerstand). Die Kacheln auf
    dem Reiter Konfiguration entfallen.

- **CSV-Export, Form der Datei**: Der Assistent hat einen letzten Schritt
  „Form und Download“ mit Vorschau der ersten Zeilen. Dort lässt sich bei
  mehreren Entitäten eine **gemeinsame Datei** wählen, **nebeneinander**
  (eine Spalte je Entität, eine Zeile je Zeitpunkt, ab der Auflösung Minute,
  für höchstens 50 Entitäten) oder **untereinander** (eine Zeile je Wert mit
  Entität und Einheit). Datum und Uhrzeit lassen sich in getrennte Spalten
  schreiben, die Unix-Zeit abwählen. Das Zahlen- und Dateiformat gibt es als
  „Standard“ (Komma, Punkt), „Deutsch / Excel“ (Semikolon, Dezimalkomma,
  UTF-8-Kennung für Umlaute in Excel) oder frei mit Trennzeichen und
  Dezimalzeichen. Ohne Änderung kommt dieselbe Datei wie bisher.

- **Tipps**: Sieben neue Tipps im Meldungs-Center, unter anderem zu Wetterdashboard,
  Kategorien, Langzeit-Reiter, Datenqualität und KI-Zugriff. Die Tipps zu Backup und
  CSV-Export nennen das externe Backup-Ziel und die gemeinsame Datei.

### Geändert

- **CSV**
  - **Import, Vorschau**: Hat die Datei keine Uhrzeit, steht unter „Zeitstempel gelesen als“
    ein Hinweis, dass 00:00 Uhr gilt.
  - **Export, Assistent**: Der Assistent ist übersichtlicher.
    - Die Schrittleiste sitzt als Kopf einer Karte und zeigt die bisherige Wahl
    - Die Leiste mit „Weiter“ bleibt am unteren Rand sichtbar
    - Gewählte Zeilen sind eingefärbt, der Download je Zeile heißt „↓ CSV“
    - Zeitraum mit Hinweis auf die vorhandenen Daten; mit zwei Klicks lässt sich
      ein Bereich aus mehreren Monaten oder Jahren wählen
    - Die Auflösungen stehen nebeneinander mit einem Balken für die Dateigröße

- **Energiedashboard**
  - **Auffälligkeiten**: Die Prüfung lässt sich besser anpassen.
    - Neue Schwellen 200 % und 300 %, ein Hinweis in den Einstellungen nennt, wann „Aus“ sinnvoll ist
    - Bei „Aus“ entfallen Zeile, Liste und Vergleichshinweis im Status-Dialog
  - **Vergleich mit der Vorperiode**: Beim Zurückblättern wird
    die Vorperiode nur noch mit den Energiemengen gerechnet, die der Vergleich
    braucht. Die Seite lädt dadurch schneller; die Zahlen bleiben gleich.

- **Entität konfigurieren, neu gegliedert**: Die Konfigurationsseite ist
  übersichtlicher.
  - Abschnitte Allgemein, Erfassung, Aufbewahrung, Darstellung und Prüfung mit
    Sprungzeile
  - Jedes Feld mit Kurzzeile, der ausführliche Text steht hinter dem Info-Knopf
  - Das Abzeichen „angepasst“ zeigt Abweichungen vom Standard und setzt nach
    einer Rückfrage zurück
  - Gesperrte Felder zeigen ihren festen Wert

### Behoben

- **Indexprüfung meldete Fehlalarme**: Bei Entitäten mit eingestellter Auflösung
  (z. B. 15 Min.) zeigte die Prüfung immer wieder „Abweichungen“, obwohl Index
  und Daten dieselbe Zeilenzahl hatten, und die Meldung „Index-Abweichungen
  automatisch behoben“ kam erneut. Das Ende des Zeitfensters zählt jetzt als
  übereinstimmend.

- **Oberfläche**
  - **Entitätenliste merkt sich die Seite**: Wer auf Seite 2 eine Entität
    öffnete und zur Liste zurückkehrte, landete wieder auf Seite 1. Die Liste
    öffnet jetzt auf der zuletzt gezeigten Seite.
  - **Fehler und Wartezeiten**: Schlägt eine Anfrage fehl, zeigen
    Restore-Assistent, Entitäts- und Chart-Seiten, Export, Statistik und
    Entitäten-Migration jetzt eine Meldung (Chart-Seiten mit „Erneut versuchen“)
    statt leerer Flächen oder eines falschen „Fertig“. Speichern in den Editoren
    und Verdichten lassen sich nicht mehr doppelt auslösen; das Verdichten zeigt
    „Wird verdichtet …“. Langsame Antworten überschreiben keine neueren Anzeigen
    mehr, das gilt für Energiedashboard und Kacheln. Fortschrittsabfragen beim
    ZIP-Import überstehen kurze Aussetzer.
  - **Bedienung per Tastatur**: Dropzones im Import öffnen mit Enter oder
    Leertaste, Spaltenköpfe sortierbarer Tabellen sind fokussierbar und melden
    ihre Sortierung, Dashboard-Abschnitte melden ihren Zustand, und Hinweise
    erscheinen auch beim Fokussieren.
  - **Texte**: Fehlende Übersetzungen im Report, im Home-Assistant-Import, in den
    Dashboard-Kacheln und in den Einstellungen ergänzt; die Warnfarbe im
    Energiedashboard folgt dem Theme.

- **Aufnahme und Archiv**
  - **Monatsdateien absturzsicher**: Ein Stromausfall oder Absturz mitten im
    Schreiben konnte die Datei des laufenden Monats oder einen archivierten Monat
    beschädigen; ein beschädigtes Archiv stoppte danach die Aufnahme aller
    Entitäten. Die Dateien werden jetzt atomar ersetzt, und ein nicht
    archivierbarer Vormonat hält die Aufnahme nicht mehr auf.
  - **Export, Importliste und Statistik hielten die Aufnahme an**: Nach einem
    CSV-Export blieben spätere Backups und Wartungen hängen, und die
    Importseite oder die Statistik stoppten während eines langen Imports die
    Aufnahme aus Home Assistant. Das Löschen von Reports und Backups antwortet
    bei laufendem Import nach wenigen Sekunden mit „ausgelastet“ statt zu warten.
  - **Eingestellte Auflösung, lange Monate**: Bei Messwerten mit Auflösung (z. B.
    30 s) las die Aufnahme bei jedem Wert die ganze Monatsdatei; am Monatsende
    dauerte das gut 50 ms je Wert und bremste die Aufnahme. Jetzt wird nur das
    Dateiende gelesen (unter 1 ms). Ein nachträglich eingefügter oder verspäteter
    Wert verschiebt dabei nicht mehr das Mittel des laufenden Zeitfensters,
    sondern bekommt sein eigenes Fenster.
  - **Typwechsel einer Entität**: Ändert Home Assistant die Art einer Entität
    (zum Beispiel Messwert zu Zähler), hielt der Neuaufbau der Auswertungen die
    Aufnahme aller anderen Entitäten an. Er sperrt jetzt nur noch diese Entität.
  - **Seiten bleiben bedienbar**: Einstellungen speichern, Meldungen stumm
    schalten, Kacheln tauschen, Backup-Zeitplan und Backup-Import rechnen nicht
    mehr im Event-Loop. Bei vielen Archivdateien stand dort sonst der ganze Server
    still.

- **Sicherheit und Zugriff**
  - **Diagramm-Tooltips**: Namen und Einheiten von Entitäten werden
    in den Tooltips des Energiedashboards, des Chart-Editors und der
    Entitätsseite als Text angezeigt, nie als Markup.
  - **Ungültiger API-Token**: Ein Token mit Sonderzeichen führte zu Fehler 500
    statt 401. Der Token wird beim Schreiben jetzt vor dem Inhalt geprüft.
  - **Uploads und Zugangsdaten**: Zu große Dateien werden sofort abgelehnt, statt
    erst den Speicherplatz zu füllen. Der VictoriaMetrics-Import folgt keiner
    Weiterleitung mehr und sendet die Zugangsdaten nur an die eingegebene Adresse.
    „Alle Backups löschen“ lässt Backups stehen, die noch nicht auf das externe
    Ziel übertragen sind.
  - **KI-Zugriff, Freigabe und Konten**: Die Freigabe der Entitäten gilt jetzt in
    jedem Werkzeug. Die Energieübersicht zeigt nicht freigegebene Verbraucher und
    Erzeuger nur noch als „Other (not shared)“ (die Summen bleiben vollständig),
    und bei eingeschränkter Auswahl werden Meldungen weggelassen, die Entitäten
    nennen. Benutzerkonten ohne Administratorrechte dürfen über die KI keine
    einzelnen Entitäten mehr abfragen, wie bei der Karte; Energieübersicht und
    Meldungen bleiben für sie erreichbar. Abgelehnte Aufrufe zählt Einstellungen →
    KI-Zugriff.

- **Energiedashboard**
  - **Kosten bei Preisänderung im Zeitraum**: Änderte sich ein
    Preis (zum Beispiel ein Tarif-Helfer) mitten im Monat oder Jahr, galten alle
    Stunden vor der ersten Änderung als „ohne Preis“. Kosten, Ø-Preis, vermiedene
    Kosten und die Kosten je Verbraucher fielen zu niedrig aus. Es gilt jetzt der
    Preis, der am Anfang des Zeitraums schon galt. Zurückliegende Zeiträume
    werden dadurch anders angezeigt als bisher.
  - **Langzeit**: Verbraucher erscheinen mit dem Namen aus Home
    Assistant statt mit der Entitäts-ID.

- **Wetterdashboard, Kenntage und Regentage in anderen Einheiten**: Frost-,
  Eis-, Sommer- und heiße Tage werden auch bei einem Sensor in °F oder K
  richtig gezählt (vorher fast jeder Tag ein Sommertag), Regentage auch bei
  einem Niederschlagszähler in Zoll.

- **Auswertungen**
  - **Tiefst- und Höchstwerte in den Auswertungen**: Bei Messwerten mit
    eingestellter Auflösung ging der echte Tiefst- und Höchstwert verloren, weil
    der Monatsabschluss nur aus den Mittelwerten der Zeitfenster rechnete (ein
    kurzer Frost war im Stundenmittel nicht mehr zu sehen). Monate, die ab jetzt
    abgeschlossen oder neu berechnet werden, behalten die echten Extremwerte;
    bestehende Auswertungen bleiben unverändert.
  - **Vormonat selten sendender Entitäten**: Entitäten, die seit dem
    Monatswechsel nichts mehr gesendet haben, fehlten in allen Auswertungen für
    den Vormonat. Der Vormonat wird jetzt stündlich archiviert.
  - **Zeitzone und Zahlenformat**: Jahres-, Monats- und Tagesgrenzen in Zustands-
    Charts, Wetter- und Langzeit-Seiten, Chart-Editor und Kacheln folgen der
    Zeitzone des Servers statt der des Browsers (bei abweichender Zone begann ein
    Jahr eine Stunde zu früh). Tabellen sortieren Zahlen im eingestellten
    Zahlenformat, auch auf Englisch.
  - **Zahlen an Zeitgrenzen**: Ein Messwert genau auf der Grenze zweier Zeiträume
    zählt nur noch zum späteren. Tageswerte der Home-Assistant-Statistik landen
    an Tagen der Zeitumstellung am richtigen Tag.
  - **Min/Max im laufenden Monat**: Tiefst- und Höchstwerte des laufenden Monats
    (zum Beispiel für Frosttage) stammen jetzt aus den echten Extremwerten statt
    aus den Mittelwerten der Fenster, wie es bei abgeschlossenen Monaten schon
    gilt.
    - Gilt für neue Daten; bestehende Rollups werden nicht neu aufgebaut

- **CSV**
  - **Import, Dateien aus Excel**: Eine CSV im „ANSI“-Format (Windows-1252,
    ä/ö/ü als Einzelzeichen) oder als „Unicode-Text“ (UTF-16) ließ den Upload mit
    Fehler 500 scheitern, und danach war die ganze Importseite nicht mehr
    erreichbar. Solche Dateien werden jetzt beim Hochladen umgewandelt; eine
    Datei, die sich gar nicht lesen lässt, wird mit einem Hinweis entfernt.
  - **Import, Umstellung und Duplikate**: Die doppelte Stunde beim Wechsel auf
    Winterzeit bekommt jetzt eigene Zeitstempel (vorher fiel sie auf dieselbe
    Zeit), und überlappende Dateien schreiben dieselben Punkte nicht mehr doppelt
    ins Archiv (sie zählen als Duplikate). Upload und Löschen der Datei werden
    abgelehnt, solange ein Import oder eine Vorschau läuft.
  - **Export, Formeln**: Texte aus Home Assistant, die mit =, +, - oder @
    beginnen, bekommen ein Hochkomma davor, damit Excel sie nicht als Formel
    ausführt.

- **Selektiver Restore, Abbruch**: Scheitert ein Wiederherstellen von Entitäten
  nach dem Schreiben der Datenbank, bleiben Dateien und Datenbank auf dem alten
  Stand. Die Symcon-Namen werden erst als letzter Schritt ersetzt.

- **Importberichte der VictoriaMetrics-Importe** erscheinen in der Liste und
  lassen sich öffnen und löschen (vorher unsichtbar).

- **Vergleichstabellen**: Beim Speichern gelten dieselben Grenzen wie bei der
  Abfrage (höchstens 25 verschiedene Entitäten, 100 Spalten); vorher ließ sich
  eine Tabelle speichern, die danach nicht mehr geladen werden konnte. Die
  Karte antwortet bei zu großen Tabellen mit einer Begründung statt mit
  Fehler 500.

- **Robustere Eingaben und Beenden**: Eine ungültige Entitäts-ID oder ein
  kaputter Zahlenwert in der Tabellenansicht ergibt jetzt eine Fehlermeldung
  statt eines Serverfehlers. Beim Beenden gilt der Speicher nur dann als sauber
  beendet, wenn alle Hintergrundaufgaben wirklich gestoppt sind; sonst wird beim
  nächsten Start geprüft.

- **Container**: Das Basis-Image ist auf einen festen Stand gepinnt.

## 1.13.0 - 2026-11-01

### Neu

- **Energiedashboard, Diagramm-Popup**: Ein Klick auf eine der fünf Kacheln
  öffnet jetzt ein Diagramm für den eingestellten Zeitraum statt einer
  Auswahlliste oder dem direkten Sprung in die Entität. Erzeugung und Verbrauch
  zeigen gestapelte Balken je Quelle (der Verbrauch samt Grundlast), umschaltbar
  auf Linie und Anteile in Prozent; der Speicher zeigt Ladung und Entladung
  nebeneinander, bei Stunde und Tag mit SOC-Sensor zusätzlich den Ladestand als
  Linie; Netzbezug und Einspeisung zeigen Balken (oder Linie) mit dem
  Vorzeitraum als gestrichelter Linie. Die Zeilen darunter und „Entität öffnen“
  führen wie bisher zur jeweiligen Entität.

### Behoben

- **Verspätete Werte überschreiben kein Archiv mehr**: Trafen nach dem
  Monatswechsel noch Werte für den Vormonat ein (zum Beispiel aus der
  Warteschlange der Integration nach einem Ausfall), ersetzte die nächste
  Rotation das bereits archivierte Monatsarchiv durch diese wenigen Werte, und
  die übrigen gingen verloren. Das Archiv wird jetzt ergänzt, Doppelte werden
  nur einmal gezählt, und die Tages- und Monatswerte des Monats werden neu
  berechnet.
- **Energiedashboard, Speicher-Prüfung im Monat**: Die Meldung „Entladung
  übersteigt Ladung — Ladung/Entladung vertauscht?“ erschien im laufenden
  Monat fälschlich, wenn der Speicher zu Monatsbeginn voll war und der Monat
  wenig PV-Ertrag hatte. Ohne Ladestand-Sensor gilt jetzt die Kapazität des
  Speichers als Spielraum; ist auch keine Kapazität hinterlegt, wird nur noch
  über ein ganzes Jahr geprüft.
- **Bereinigen, Löschen vieler Zeilen**: Bei einer Seitengröße von 1000 tat
  „Löschen“ nichts, wenn alle Zeilen markiert waren. Dieselbe Grenze traf
  Sammelaktionen mit sehr vielen Entitäten (Entitäten löschen, Nutzungsprüfung
  und die Sammelaktionen der Datenqualität). Beides funktioniert wieder.
- **Bereinigen, Seitengröße**: „Löschen“, „Duplikate automatisch entfernen“,
  „Wiederholungen verdichten“, „Fehlwert-Rückgänge markieren“ und „Letzte
  Löschung rückgängig“ setzten die gewählte Seitengröße auf 20 zurück. Sie
  bleibt jetzt erhalten.
- **Charts, Wh und kWh**: Serien in Wh und kWh im selben Chart landeten auf zwei
  getrennten Achsen mit eigener Skala und waren nicht vergleichbar. Sie teilen
  sich jetzt eine Achse in der größten vorkommenden Einheit; reine Wh-Charts
  bleiben in Wh.

## 1.12.0 - 2026-10-31

### Neu

- **Lovelace-Karte (App-Seite)**: Die App liefert jetzt die Daten für die neue
  Zeitarchiv-Karte der Integration: gespeicherte Charts und Tabellen,
  Entitäten direkt und Sparklines. Die Karte braucht die passende Version
  der Integration; mit einer älteren App meldet sie „App zu alt“.

- **Chart-Editor, Serienfarben**: Unter **Ausgewählt** öffnet ein Klick auf den
  Farbpunkt einer Serie die Farbwahl: „Auto“ wie bisher, eine der acht
  Palettenfarben oder eine eigene Farbe. Die Wahl gilt im Chart und in allen
  Dashboard-Kacheln dieses Charts. Palettenfarben passen sich dem Theme an,
  eigene Farben bleiben überall gleich.

- **Tabellen, Summenspalte**: Eine zusätzliche Spalte zeigt je Zeile die Summe
  über die Zeiträume, links oder rechts, mit frei wählbarer Beschriftung. In
  jeder Spalte lässt sich einstellen, ob sie mitzählt, zum Beispiel 7 von 8
  Tagen für eine Wochensumme. Summiert werden Zähler und Schalter; bei
  Durchschnitt, Minimum, Maximum und Zuständen steht „–“. Formelzeilen
  rechnen auf den Summen weiter, die Summenzeile addiert die Summen ihrer
  Zeilen. Die Spalte gibt es auch in Dashboard-Kacheln und im CSV-Export.

- **Entitätenliste, Spalte „Zählerrückgänge“**: Eine optionale Spalte zeigt je
  Zähler, ob Rückgänge gemeldet („Melden“) oder erlaubt („Erlaubt“) sind. Sie
  ist standardmäßig ausgeblendet und lässt sich über „Spalten“ einschalten.

- **Vierte Nachkommastelle**: Bei den Nachkommastellen lässt sich jetzt auch
  „4“ wählen, in der Entitäts-Konfiguration, im Optionen-Menü, im Chart-Editor,
  in Dashboard-Kacheln und im Tabellen-Editor. So bleibt ein Preis wie
  0,0796 €/kWh sichtbar statt als 0,08 zu erscheinen.

### Geändert

- **Chart-Tooltip**: Beim Überfahren eines Diagramms mit mehreren Linien oder
  Balken zeigt der Tooltip jetzt immer alle sichtbaren Entitäten, jeweils mit
  ihrem letzten bekannten Wert zu diesem Zeitpunkt. Bisher fehlten Entitäten,
  die dort keinen eigenen Messwert hatten, zum Beispiel Stundenbalken neben
  einer feineren Linie. Ist der Wert einer Linie merklich älter als die
  übrigen, steht darunter sein Zeitpunkt und das Alter, zum Beispiel
  „10:30 · vor 5m“. Gilt im Chart-Editor und in Dashboard-Kacheln.

- **Energie-Dashboard, Auffälligkeiten im Monat**: Der Monat wird jetzt mit
  demselben Monat der Vorjahre verglichen statt mit den Vormonaten. Ein
  Verbraucher mit Jahreszeiten, etwa eine Wärmepumpe, fällt so im Winter nicht
  mehr als „+1000 %“ auf. Gibt es noch kein Vorjahr, gilt wie bisher der
  Schnitt der letzten drei Monate; der Hinweis im Dialog nennt den Vergleich.

- **Nachkommastellen „Auto“**: Werte unter 0,1 erscheinen jetzt mit vier
  signifikanten Stellen, zum Beispiel 0,0796 statt 0,08.

### Behoben

- **Diagramm-Tooltips**: Namen und Einheiten von Entitäten werden im Tooltip
  jetzt maskiert. Bisher hätte ein Anzeigename mit HTML-Code beim Überfahren
  ausgeführt werden können.

- **Bereinigung, Reiter „Korrigieren“**: Das Speichern einer Zeile verwarf alle
  anderen noch nicht gespeicherten Eingaben. Jetzt wird nur die betroffene Zelle
  aktualisiert. Eine neue Leiste „Alle speichern (n)“ und „Alle verwerfen“
  erledigt mehrere offene Zeilen auf einmal; beim Öffnen einer Zeile ist der
  bisherige Wert markiert und lässt sich direkt überschreiben.

- **Symcon-Import, ZIP-Upload**: Schlägt der Upload ohne Meldung der App fehl,
  zum Beispiel mit 413 oder 502 von einem Proxy, hängt die Fehlermeldung jetzt den
  HTTP-Status an. Bisher stand dort nur „ZIP konnte nicht verarbeitet werden.“

- **Entitätsansicht und Chart-Editor**: Im Diagramm fehlte bei langen
  Beschriftungen der y-Achse links eine Ziffer („4,782 ct/kWh“ statt „24,782
  ct/kWh“). Der Rand richtet sich jetzt nach der tatsächlichen Breite der
  Beschriftung und wächst mit ihr.
- **Energie-Dashboard, Zählerrücksetzung**: Zähler, bei denen Rückgänge erlaubt
  sind, werden nicht mehr als „Zählerrücksetzung erkannt“ gemeldet.
- **Energie-Dashboard, Speicher-Hinweis**: „Entladung übersteigt Ladung“
  erscheint in Monat und Jahr nur noch, wenn der Zeitraum zu mindestens 90 %
  archiviert ist, auch mit SOC-Sensor. Beginnt das Archiv mitten im Monat,
  entfiel sonst der Ladestand zu Beginn und der Hinweis war ein Fehlalarm.
- **Entitätenliste**: Beim Ein- und Ausblenden von Spalten springt die Liste
  nicht mehr auf Seite 1 zurück.
- **Energie-Dashboard**: In der englischen Oberfläche erschienen im Sankey-Diagramm
  und in der Lastprofil-Heatmap noch deutsche Beschriftungen („Grundlast“,
  „(Ladung)“, „(Entladung)“, Wochentage „Mo“/„Di“/…). Sie werden jetzt übersetzt.
- **Rollierende Zeiträume**: Der erste, angeschnittene Tagesbalken ragte links
  über die y-Achse und verdeckte deren Beschriftung. Die Achse beginnt jetzt
  etwas früher, sodass der Balken ganz im Diagramm liegt (Chart-Editor und
  Kacheln).
- **Entität konfigurieren**: Die Auswahlmenüs (Auflösung, Verdichtungsziel,
  Aufbewahrung) öffnen sich jetzt direkt unter ihrem Knopf statt links neben
  der Karte.
- **Live-Auflösung**: Bei Entitäten mit eingestellter Auflösung (z. B. 15 Min.)
  erschien regelmäßig der Hinweis „Index-Abweichungen automatisch behoben“. Der
  Index zählt die zusammengefassten Werte jetzt von vornherein richtig mit. Die
  Messwerte waren nie betroffen.

## 1.11.2 - 2026-10-26

### Neu

- **Chart-Editor**: Die Suche bei „Entität hinzufügen“ trennt Suchbegriffe an
  Leerzeichen, jeder Begriff muss im Namen oder in der Entitäts-ID vorkommen, wie
  in Home Assistant.

### Geändert

- **Energiedashboard, Ø Strompreis**: Die Kachel zeigt den Preis in der
  Untereinheit, zum Beispiel „28,8 Ct“ je kWh, so wie du den festen Preis
  eingibst.

### Behoben

- **Chart-Editor**: Nach dem Hinzufügen einer Entität bleibt der Suchtext stehen,
  sodass sich mehrere Treffer einer Suche nacheinander wählen lassen.
- **Energiedashboard, Preis-Entitäten**: Liefert eine Preis-Entität Cent je kWh
  (Einheit „ct/kWh“), erkennt die App das jetzt an der Einheit und rechnet richtig
  um. Bisher wurden die Kosten hundertfach zu hoch angezeigt. Der Hinweistext im
  Setup sagt jetzt, dass eine Entität Euro oder Cent je kWh liefern darf.
- **Energiedashboard, fehlender Preisverlauf**: Hat die Preis-Entität in einem
  Zeitraum keinen einzigen Wert (zum Beispiel in Monaten vor ihrer Einrichtung),
  zeigt die Kostenanalyse jetzt „Preis fehlt für 100 %“. Bisher fehlten die
  Netzbezug-Kosten still, und nur der Grundpreis stand als Kosten da.

## 1.11.1 - 2026-10-25

### Behoben

- **Tabellen**: Eine Summenzeile direkt unter einer Trennlinie blieb leer. Sie
  summiert jetzt in diesem Fall den Abschnitt darüber.

## 1.11.0 - 2026-10-25

### Neu

- **Auswahl-Assistent**: Unter Entitäten → „Auswahl & Verlauf“ sagst du, was du
  archivieren möchtest, zum Beispiel Energie oder Wetter, und Zeitarchiv schlägt
  passende Entitäten aus deinem Home Assistant vor, jeweils mit Begründung und
  einer Bestätigung vor jeder Änderung.
  - **Themen und Suche**: Energie, Wetter, Temperatur & Klima, Luftqualität,
    Wasser & Gas, Netzwerk, Batterien, System & Server sowie die als sensibel
    gekennzeichneten Themen Türen & Fenster und Anwesenheit. Alternativ findet
    eine Suche passende Entitäten, etwa zu „Strom“ oder einem Gerätenamen.
  - **Muster**: Zu einem Thema schlägt der Assistent Muster wie
    `sensor.shelly_plug_*` vor und zeigt vorab, wie viele Entitäten sie erfassen.
  - **Übernehmen**: Standard ist das Label „Zeitarchiv“ in Home Assistant,
    alternativ Einzel-IDs. Die Integration setzt die Änderung innerhalb etwa
    einer Minute um; bereits archivierte Daten bleiben unverändert.
- **Auswahl & Verlauf**: Ein neuer Reiter auf der Entitäten-Seite zeigt, auf
  welchem Weg jede Entität in die Auswahl kam (Assistent, von Hand in Home
  Assistant, Muster, Bereich, Gerät oder Label), mit Filter und Suche, dazu den
  Verlauf aller Änderungen. Einträge lassen sich entfernen, ausschließen und
  wieder aufnehmen, auch mehrere auf einmal; Aktionen des Assistenten lassen sich
  rückgängig machen.
- Der Assistent braucht die Zeitarchiv-Integration ab 1.2.0. Mit einer
  älteren zeigt die App die Vorschläge nur an.
- **Energiedashboard, Kostenanalyse**: Wenn der Netzbezug-Preis aus einer Entität
  kommt (zum Beispiel ein dynamischer Tarif), zeigt eine neue Kachel den
  durchschnittlichen Strompreis je kWh. Energie ohne Preis zählt nicht mit. Wird
  der Preis nur je Tag, Monat oder Jahr verrechnet, steht ein Hinweis dabei, dass
  die Kosten bei wechselndem Tarif ungenau sein können.
- **Energiedashboard, Kosten bei dynamischem Tarif**: Netzbezug, Einspeise-Erlös,
  Eigenverbrauch, Kosten je Verbraucher und CO₂ werden bei Woche, Monat und Jahr
  jetzt stundengenau gerechnet, wenn der Preis eine Entität ist und die Zähler
  Stundenwerte haben. Bisher galt der Preis vom
  Beginn des Tages bzw. Monats für alles, was darin bezogen wurde. Das konnte die
  Kosten bei einem Tarif mit Tages- oder Stundenpreisen deutlich zu niedrig oder
  zu hoch zeigen. Fehlen die Stundenwerte noch (direkt nach dem Einrichten), gilt
  weiter der bisherige Preis je Tag, mit Hinweis.
- **Demo-Daten**: Neue Entität `sensor.demo_strompreis_dynamisch` mit einem
  dynamischen Strompreis (alle 15 Minuten ein neuer Preis), zum Ausprobieren der
  Kostenrechnung im Energiedashboard. Eine bestehende Demo bekommt den Verlauf mit
  „Jetzt ergänzen“ rückwirkend.

### Behoben

- **Energiedashboard**: Als „historisch“ markierte Entitäten lösen im Status
  „Sensorwerte aktuell“ keine Meldung „Veraltet“ mehr aus, denn sie liefern
  bewusst keine neuen Werte mehr.

## 1.10.0 - 2026-10-24

### Neu

- **Energiedashboard**: Im Dialog „Bilanz, Datenqualität & Auffälligkeiten“ lassen
  sich die betroffenen Entitäten jetzt anklicken: bei erkannten
  Zählerrücksetzungen und bei auffällig hohem Verbrauch führt der Name zur
  Entitätsansicht im gewählten Zeitraum.
- **CSV-Import**: Der Import liest mehr Dateien ohne Handarbeit.
  - **Vorschau „gelesen als“**: Eine zweite Tabelle zeigt, wie Zeitstempel und Wert jeder Zeile gelesen werden. Nicht lesbare Zellen sind rot, mehrdeutige Zahlen wie „1.572“ gelb markiert.
  - **Zeitformat**: Wird beim Hochladen aus den ersten Zeilen erkannt (Unix, ISO 8601, TT.MM.JJJJ, auch mit Uhrzeit) und steht als Auswahl bereit. Ein eigenes Muster ist für Daten wie 15.01.2026 nicht mehr nötig.
  - **Summen je Zeitraum**: Die Option „Werte sind Summen je Zeitraum“ bildet aus Monats- oder Tageswerten die Laufsumme und speichert sie als Zählerstand, ohne die Datei vorher umzurechnen.
  - **Mehrere Spalten**: Eine Datei mit mehreren Wertspalten (z. B. PV-Erzeugung, Netzbezug, Einspeisung) lässt sich in einem Durchgang importieren. Über „+ Weitere Spalte …“ ordnest du jeder Spalte eine eigene Entität zu.

### Geändert

- **Datenqualität**: Bei einem Fund heißt die Zeile jetzt „Zählerrücksetzung
  erkannt“ statt „Keine Zählerrücksetzungen“, und die Überschrift lautet
  „Datenqualität: Hinweise“ statt „Prüfung fehlgeschlagen“.
- **Auffälligkeiten, Vergleich**: Im Zeitraum „Tag“ wird mit dem gleichen
  Wochentag der letzten drei Wochen verglichen, bei „Stunde“ mit derselben
  Stunde der letzten drei Tage (bisher mit den drei Zeiträumen direkt davor).
  Der Dialog nennt die Vergleichsbasis und weist darauf hin, dass die laufende
  Periode noch nicht vollständig ist.
- **Auffälligkeiten**: Ein Verbrauch gilt erst als auffällig, wenn er außer über
  der Prozentschwelle auch mindestens 0,1 kWh über dem Vergleichswert liegt.
  Steigt ein Zwischenzähler wegen eines auffälligen Geräts dahinter, wird nur
  das Gerät gemeldet statt beider.
- **Energiefluss-Farben**: Sankey, Legende, Kennzahlen, Energiebericht und die
  Abschnitte der Einrichtung nutzen jetzt die Farben aus Home Assistant:
  Solar orange, Netzbezug blau, Einspeisung violett, Speicher rosa (Laden) und
  türkis (Entladen). Sie gelten in allen Farbschemata gleich, im Dunkelmodus
  ist nur die Einspeisung etwas heller.
- **CSV-Import, Vorschau**: Der Probelauf ist aussagekräftiger.
  - Übersprungene Zeilen werden mit Zeilennummer und Grund genannt (Zeitstempel passt nicht zum Format, Wert keine Zahl, zu wenige Spalten).
  - Liegen bei einem Zähler Werte unter ihrem Vorgänger, warnt die Vorschau, dass der Verlauf dort 0 zeigt. Dasselbe gilt für den ersten Wert, der keinen Vorgänger hat; sie nennt den Ausweg (eine Zeile mit dem Startwert davor).
  - Der Hinweistext erklärt, dass Zähler laufende Zählerstände erwarten.

### Behoben

- **Zählerrückgänge**: „Fehlwert-Rückgänge markieren“ in der Bereinigung einer
  Entität markiert jetzt alle zurückkehrenden Rückgänge im gewählten Zeitraum
  (z. B. „Gesamt“), nicht mehr nur die der letzten 30 Tage.

- **Rollierende Zeiträume**: Bei einer Auflösung ab einer Stunde (z. B. „1 Tag“
  oder „6 Stunden“ im Zeitraum „Woche“) saßen die Balken neben der
  Achsenbeschriftung, weil sie am Beginn des Fensters (z. B. 14:39 Uhr) statt
  an Mitternacht ausgerichtet wurden. Charts und Kacheln richten sie jetzt an
  der Tagesgrenze aus.
- **Tabellen**: Im Spalten-Editor ist der Platzhalter des Felds
  „Gruppen-Beschriftung“ nicht mehr abgeschnitten; der Hinweis, dass die
  Gruppe mehrere Spalten überspannt, steht jetzt im Tooltip der Feldbezeichnung.
- **CSV-Import**: Zahlen mit Tausenderpunkt („1.572,4“, wie Excel sie exportiert) oder Tausenderkomma („1,572.4“) werden gelesen. Bisher wurden solche Zeilen ohne Hinweis übersprungen.

## 1.9.0 - 2026-10-22

### Neu

- **Zustände**: Entitäten, die Text statt einer Zahl liefern (z. B. ein
  Thermostat mit „Heizen“/„Leerlauf“ oder ein Saugroboter), werden jetzt
  archiviert, wenn sie in der Integration einzeln ausgewählt sind. Die
  Verlaufsansicht zeigt sie als farbigen Zeitstrahl mit Dauer und Anteil je
  Zustand und einem Wechsel-Protokoll; Ausfälle erscheinen als „nicht
  verfügbar“. Auch der Import aus dem Home-Assistant-Verlauf übernimmt sie.
  Die Demo-Daten enthalten drei Beispiele (Saugroboter, Waschprogramm,
  Heizungsbetrieb). Ab dem Zeitraum „Monat“ zeigt die Verlaufsansicht die
  Anteile je Tag, Monat oder Jahr als Balken; umschalten lässt sich auf
  Zeitstrahl, Wechsel, Donut oder eine Heatmap (Wochentag × Stunde). Auch über
  lange Zeiträume bleibt der Zeitstrahl lesbar: Wo mehr Abschnitte liegen, als
  der Chart Bildpunkte breit ist, zeichnet er je Bildpunkt eine Spalte mit den
  Anteilen der Zustände. Im Chart-Editor erscheinen mehrere Zustände als
  Zeilen eines gemeinsamen Zeitstrahls, als Donuts oder als Heatmaps.
  Dashboard-Kacheln zeigen den aktuellen Zustand mit „seit“ und den letzten
  24 Stunden als Streifen, breite Kacheln die Anteile der letzten 7 Tage,
  wahlweise als Donut. Werden Werte verworfen, weil der Typ nicht passt oder
  eine Entität mehr als 50 Zustände liefert, erscheint ein Hinweis, mit der
  passenden Integration auch als Reparatur in Home Assistant.
  CSV-Import und -Export übernehmen den Text der Zustände; der Symcon-Import
  kann Variablen mit Profil in Zustände übertragen.
  Vergleichstabellen unterstützen Zustände noch nicht.
- Lichter, Ventilatoren, Automationen, Skripte, Fernbedienungen, Sirenen,
  Luftbefeuchter, Updates und Kalender werden jetzt wie Schalter archiviert
  (an/aus) – mit Zeitstrahl und Einschaltdauer. Bisher kamen sie gar nicht in
  der App an. Das gilt auch für den Import aus dem Home-Assistant-Verlauf; für
  die Live-Übertragung braucht es zusätzlich die passende Integration.
- **KI-Zugriff**: Claude, ChatGPT oder der Gesprächsagent von Home Assistant
  können Fragen zum Archiv beantworten, etwa „Wie war der Stromverbrauch im
  Juli gegenüber dem Vorjahr?“. Der Zugriff läuft über den MCP Server von Home
  Assistant, ist rein lesend und standardmäßig aus. Unter Einstellungen → KI-Zugriff
  legst du fest, ob alle Entitäten oder nur eine Auswahl sichtbar sind, ob
  Anwesenheit ausgeschlossen wird und welche Werkzeuge die KI nutzen darf; dazu
  kommen eigene Hinweise für das Modell. Die Seite zeigt die Nutzung je Tag,
  abgelehnte Aufrufe und einen Verlauf der Änderungen. Voraussetzung ist die
  passende Version der Integration. Das Protokoll lässt sich nach Bereich filtern.
- **Dashboards**: Mit dem neuen Schalter „Zeitraum-Navigation“ im Dashboard-Editor
  erscheint in der Titelzeile eine Datumsleiste mit Kalender und Schrittweite
  (Tag, Woche, Monat, Jahr). Alle Kacheln zeigen dann die Periode, die den
  gewählten Tag enthält; ein Hinweis erinnert daran, dass es ein Rückblick ist.

### Geändert

- **Chart-Editor**: Entitäten kommen jetzt über ein Suchfeld dazu statt über
  eine lange Liste zum Ankreuzen. Die Treffer lassen sich nach Typ und Einheit
  filtern, Favoriten stehen oben, und Entitäten mit passender Einheit werden
  vor denen angezeigt, die eine weitere Y-Achse bräuchten. Unter „Ausgewählt“
  stehen die gewählten Entitäten mit Einheit und lassen sich dort auch
  entfernen.
- **Verbraucheranteile**: Gruppen und Zwischenzähler sind standardmäßig
  zugeklappt, damit die oberste Ebene im Blick bleibt.
- Die Meldung „Import unvollständig“ nennt jetzt, was fehlt (Fehler und nicht
  importierbare Zeilen) und verweist auf die Reports.

### Behoben

- Chart-Kacheln blieben nach einem Datumswechsel oder der automatischen
  Aktualisierung leer, obwohl die Legende Werte zeigte.
- Auf Kacheln fehlte oben die Zahl des höchsten Balkens.
- Beim Import aus dem Home-Assistant-Verlauf konnten Tageswerte von Zählern
  doppelt erscheinen. Bereits falsch importierte Daten bleiben bestehen:
  Entität leeren und neu importieren.
- Die Warnung „Import unvollständig“ blieb dauerhaft stehen, weil nicht
  verfügbare Zustände wie Fehler gezählt wurden.
- Auswahlmenüs, deren Knopf weit links steht (z. B. „Lücken-Erkennung“ in der
  Konfiguration einer Entität), ragen nicht mehr links aus dem Fenster und sind
  wieder vollständig lesbar.

## 1.8.0 - 2026-10-19

### Neu

- **Langzeit-Vergleich**: Im Chart-Editor bietet „Vergleichen“ beim Zeitraum
  „Jahr“ mit einer Entität den neuen Eintrag „Langzeit“. Jedes Jahr liegt dann
  als eigene Linie über Januar bis Dezember, dazu der Durchschnitt der Vorjahre
  als gestrichelte Linie; wie viele Vorjahre, legt das Feld „Jahre“ fest (2, 5,
  10 oder Alle). Unter dem Chart zeigt eine Tabelle Jahr × Monat die Werte und
  die Abweichung zum Durchschnitt; das laufende Jahr wird mit dem Durchschnitt
  bis zum gleichen Tag verglichen.
- **Vergleich in Dashboard-Kacheln**: Die Kachel eines Charts zeigt jetzt den
  mit ihm gespeicherten Vergleich wie die Chart-Seite – Vorjahr, Laufsumme mit
  Soll und Langzeit. Bei Langzeit nennt die Legende das laufende Jahr und den
  Durchschnitt; eine 1×1-Kachel zeichnet nur diese beiden.
- **Charts mit festem Zeitraum**: Beim Anpassen eines Charts lässt sich wie auf
  der Seite einer einzelnen Entität mit ‹ und › oder über einen Kalender zu
  vergangenen Perioden blättern. Ein bei 2025 gespeichertes Chart zeigt auch
  später 2025, beim Ansehen und auf dem Dashboard; in der laufenden Periode
  gespeichert, bleibt es immer aktuell. „Als Chart speichern“ auf der Seite
  einer Entität übernimmt die dort angezeigte Periode.
- **Zurück zu jetzt**: Die Seite einer Entität hat wie der Chart-Editor einen
  Knopf „Zurück zu jetzt“, sobald eine vergangene Periode angezeigt wird. Im
  Chart-Editor steht die Navigation jetzt wie dort rechts neben der
  Zeitraumauswahl.

### Geändert

- **Auswahllisten per Tastatur**: Die Auswahllisten in Filtern, Einstellungen
  und Housekeeping lassen sich jetzt ohne Maus bedienen: Enter, Leertaste oder
  Pfeil nach unten öffnet die Liste, die Pfeiltasten wählen den Eintrag, Enter
  übernimmt ihn, Escape schließt.
- **Fehlermeldungen beim WebDAV-Ziel**: Scheitert eine Übertragung, nennt die
  Meldung jetzt den Schritt, der fehlschlug (etwa „Hochladen“), und bei
  Nextcloud auch die Begründung des Servers.
- **Importdaten nicht im Home-Assistant-Backup**: Hochgeladene Symcon- und
  CSV-Importdaten landen nicht mehr im Backup von Home Assistant – wie schon
  bisher beim eigenen Zeitarchiv-Backup. Sie lassen sich jederzeit neu
  hochladen.
- **Neues Logo**: Zeitarchiv hat ein neues Logo; die Kopfzeile zeigt dessen
  Schriftzug, passend zum hellen und dunklen Farbschema.

### Behoben

- **Vergleich im Chart wurde nicht gespeichert**: „Vorjahr“, „Langzeit“ und die
  übrigen Vergleiche samt Laufsumme, Soll Entität, Jahren und Ø-Linie standen
  beim nächsten Öffnen eines Charts wieder auf „Aus“. Sie bleiben jetzt am Chart
  erhalten.
- **Tabellen-Kacheln mit Anführungszeichen in Spaltennamen**: Enthielt eine
  Spaltenbeschriftung ein Anführungszeichen, war der Hinweis zur Abweichung in
  der Dashboard-Kachel abgeschnitten oder fehlte. Er wird jetzt vollständig
  angezeigt.
- **Auswahllisten mit Apostroph**: Enthielt eine Einheit, ein Spaltenkopf beim
  CSV-Import oder ein Entitätsname im Aktivitätsfilter einen Apostroph, ließ
  sich der Eintrag nicht auswählen. Das funktioniert jetzt.
- **Externes Backup nach Verbindungsabbruch**: Kam ein hängender
  Netzwerkspeicher zurück, während schon ein neuer Versuch lief, konnten sich
  beide Übertragungen in die Quere kommen und die Kopie am Ziel beschädigen.
  Jeder Versuch schreibt jetzt in eine eigene temporäre Datei.
- **Tippfehler in Tabellenformeln**: Eine Zahl wie „1,2,3“ oder „2..5“ in
  einer berechneten Zeile ergab bisher still einen falschen Wert. Jetzt zeigt
  die Zelle einen Formelfehler.
- **Migrationsassistent bei Fehlern**: Konnte die Vorschau nicht berechnet
  werden (etwa bei unbekannter Ziel-Entität), wechselte der Assistent trotzdem
  zu Schritt 2 und zeigte dort die Fehlerantwort. Jetzt bleibt er in Schritt 1
  und nennt den Grund.
- **Löschen im Chart- und Tabellen-Editor**: Schlug das Löschen fehl, ging
  es trotzdem zur Liste zurück, in der das Chart bzw. die Tabelle weiter stand.
  Jetzt bleibt der Editor offen und meldet „Löschen fehlgeschlagen.“
- **Chart-Optionen einer Entität**: Konnte eine Änderung im Optionen-Menü
  nicht gespeichert werden, sah sie trotzdem gespeichert aus und war beim
  nächsten Besuch weg. Jetzt erscheint eine Meldung; dasselbe gilt für „Auf
  Standard zurücksetzen“.
- **Englische Oberfläche**: Die Auswahl „Kopfzeile“ beim CSV-Import zeigte
  „Ja“/„Nein“ und der Markierungsfilter „Markierung:“ auf Deutsch. Beides ist
  jetzt übersetzt.
- **WebDAV-Backup auf Nextcloud**: Ab Nextcloud 31 scheiterte die Übertragung
  mit „Status 400“, obwohl der Verbindungstest erfolgreich war. Backups landen
  jetzt wieder am Ziel.

## 1.7.0 - 2026-10-19

### Neu

- **Historisch**: Entitäten, die bewusst keine Werte mehr bekommen (etwa ein
  ausgemusterter Zähler), lassen sich als „Historisch“ markieren. Sie zählen
  dann nicht mehr als inaktiv, weder in der Housekeeping-Liste noch in der
  Status-Kachel oder der Meldung. Daten und Charts bleiben unverändert. Gesetzt
  wird es im Reiter „Konfiguration“ der Entität oder direkt in der Liste der
  inaktiven Entitäten; eine Kennzeichnung an der Entität zeigt es an, ein
  eigener Abschnitt im Housekeeping listet alle markierten. Kommen nach der
  Markierung wieder Werte, bleibt sie bestehen, aber der Abschnitt warnt (auch
  zugeklappt) und eine Meldung weist darauf hin. In der Entitäten-Übersicht gibt
  es dazu eine optionale, sortierbare Spalte „Historisch“ (standardmäßig
  ausgeblendet).
- **Zählerrückgänge**: Ein Sammelknopf löscht alle Rückgänge, die als „Vermutlich
  Fehlwert“ eingeordnet sind. Echte Resets und Zählerwechsel bleiben unberührt.

### Geändert

- Meldungen bleiben aktuell: Zum Beispiel verschwindet „Import-Quelldaten liegen
  noch“ nach dem Löschen sofort, und Duplikate und Ausreißer werden nach dem
  Markieren oder Zurückholen neu bewertet.
- Die Links für Duplikate, Ausreißer und Zählerrückgänge in Housekeeping öffnen
  die Bereinigung mit dem passenden Filter.
- Aus der Datenqualität bleibt der Rücklink auch nach Bereinigen und Korrigieren
  erhalten.

### Behoben

- Die Chart-Option „Punkte“ wird gespeichert und wirkt auch auf den Kacheln der
  Übersicht.
- Der Hinweis „Du kannst die Seite verlassen …“ im Fortschritt der
  Entitäts-Bereinigung erscheint nicht mehr mehrfach untereinander.

## 1.6.0 - 2026-10-16

### Neu

- **Datenqualität**: Eine neue Seite zeigt je Entität Ausreißer, Lücken,
  Duplikate und Zählerrückgänge, mit Suche, Befund-Filter, Sortierung und
  Zeitraum (7 Tage bis Gesamt). Eine Statuszeile und die Spalte „Stand“ sagen,
  wie aktuell die Zahlen sind, und eine Meldung weist auf neue Befunde hin. Die
  Farben folgen der Frage „Kann ich etwas tun?“: Gelb heißt aufräumen, Grau ist
  nur Information.
- **Duplikate entfernen** als Sammelaktion über mehrere Entitäten, mit Vorschau
  und Rückgängig.
- **Wiederherstellen mit Auswahl**: Ein Assistent führt in vier Schritten durch
  die Wiederherstellung. Zur Wahl stehen die ganze Sicherung, einzelne
  Entitäten oder nur die Einstellungen. Die beiden letzten laufen ohne Neustart,
  fügen Diagramme und Tabellen standardmäßig als Kopie hinzu und lassen sich
  rückgängig machen.
- **Entitäten mehrfach löschen**: Mit „Auswählen“ in der Entitäten-Übersicht
  markierst du mehrere Entitäten. Der Dialog nennt vorher, wo sie noch benutzt
  werden (Diagramme, Tabellen, Kacheln, Energiedashboard), und bietet ein Backup
  an. Diagramme und Tabellen, die eine gelöschte Entität nennen, zeigen
  „Entität fehlt“.
- **Werte ignorieren** je Entität: Sensoren, die beim Start kurz 0 melden,
  lassen sich so filtern. Du gibst die Werte an, die nicht gespeichert werden
  sollen.
- **Werte bearbeiten**: Zählerrückgänge tragen eine Einordnung („Vermutlich
  Fehlwert“, „Vermutlich Reset“, „Noch offen“) samt Begründung. Die Markierungen
  sind nach Bedeutung gefärbt statt alles in Rot.
- **Einstellungen → Zurücksetzen**: Du kannst nur die Messwerte oder den
  kompletten Datenbestand löschen. Das Löschen verlangt eine Tipp-Bestätigung
  und bietet vorher ein Backup an. API-Token, Backup-Einstellungen und die
  Backup-Dateien bleiben erhalten.
- Die Beschriftung von Tabellenspalten kennt die Platzhalter `{wochentag}` und
  `{wochentag_kurz}`.
- Die Typ-Anzeige nennt die `state_class` einer Entität. Bei der Klasse `total`
  steht in der Datenqualität „n. a.“, weil sie nicht auf Rückgänge geprüft wird.
- Energiedashboard: „Nach Gruppe anzeigen“ bei den Verbraucheranteilen zeigt
  jede Gruppe als Summenzeile mit ihren Geräten, zum Auf- und Zuklappen.

### Geändert

- Die Messung der Datenqualität läuft im Hintergrund mit Zeitbudget und nur
  noch bei Entitäten mit neuen Werten. Stille Entitäten gelten nicht als
  veraltet.
- Die Einordnung der Zählerrückgänge ist verständlicher formuliert. Die Aktion
  heißt jetzt „Rückgänge erlauben“.

### Behoben

- Diagramme, die eine gelöschte Entität nennen, laden wieder, statt auf „Lädt …“
  zu bleiben.
- Tageszähler („… heute“) zeigen den planmäßigen Reset um Mitternacht nicht mehr
  als Zählerrückgang, auch nicht bei großen Entitäten im Zeitraum Gesamt.

## 1.5.0 - 2026-10-11

### Neu

- **Energiedashboard: Geräte hinter einem Zwischenzähler**. Ein Verbraucher
  kann jetzt hinter einem anderen Verbraucher hängen (Dialog „Hängt hinter
  Zwischenzähler“, eine Ebene). Nichts wird doppelt gezählt: Verbrauch,
  Grundlast und Autarkie rechnen mit dem Zwischenzähler, die Geräte
  schlüsseln ihn auf. Was der Zähler mehr misst als seine Geräte, erscheint als
  „… übrige Verbraucher“. Sankey, Verbraucheranteile, Diagramm und
  Energiebericht zeigen die Geräte unter ihrem Zähler; zählen die Geräte mehr
  als der Zähler, meldet der Status das. Entfernst du einen Zwischenzähler,
  bleiben seine Geräte als eigene Verbraucher erhalten.
- **Energiedashboard: Grundpreis** in Euro pro Monat, als Entität oder fester
  Wert. Er wird tageweise anteilig berechnet, fließt ins Saldo ein und hat eine
  eigene Kachel in der Kostenanalyse und im Bericht.
- **Fehlende Preise sind sichtbar**: Fehlt für einen Teil des Zeitraums ein
  Preis (Arbeitspreis, Einspeisevergütung, Grundpreis), zeigt die Kostenkachel
  ein Warnsymbol, die betroffenen Kacheln sind gelb markiert, und ein Hinweis
  nennt den Anteil. Der Bericht enthält eine entsprechende Zeile.
- Beim Einrichten der Preise empfiehlt ein Hinweis eine Entität oder einen
  Helfer: So bleiben frühere Monate bei einem Tarifwechsel richtig, ein fester
  Wert gilt rückwirkend.

### Geändert

- Die Liste der Netzwerkspeicher beim externen Backup-Ziel ist einklappbar;
  nicht eingebundene Ordner stehen getrennt darunter.
- Preis-Entitäten, deren Lückenerkennung auf „Aus“ steht, gelten nicht mehr als
  veraltet, weil sie sich nur bei Änderungen melden.

### Behoben

- Ein selten geänderter Preis-Helfer (z. B. „Zahl“) galt im laufenden Monat nur
  ab heute; der Rest des Monats stand ohne Preis da. Der zuletzt gesetzte Preis
  gilt jetzt auch für den Monatsanfang.

## 1.4.0 - 2026-10-11

### Neu

- **Externes Backup-Ziel**: Jedes erfolgreiche Backup kann zusätzlich auf einen
  Netzwerkspeicher (NFS oder SMB/CIFS, eingebunden in Home Assistant unter
  Einstellungen → System → Speicher) oder einen WebDAV-Server (z. B. Nextcloud)
  kopiert werden. Einrichtung auf der Backup-Seite in der Karte „Externes
  Ziel“, mit „Verbindung testen“. Das lokale Backup bleibt erhalten.
  Die Aufbewahrung am Ziel ist „wie lokal“ oder „Nie löschen“; gelöscht werden
  nur Zeitarchiv-Backups. Backups, die noch nicht übertragen wurden, räumt die
  lokale Aufbewahrung nicht weg. Das WebDAV-Passwort steht nur in den
  Add-on-Optionen, damit es nicht in den Backups landet. Bei „Anzahl
  behalten“ gibt es neu die Stufe 1.
- Die Backup-Tabelle hat eine Spalte „Extern“ mit dem Stand der Übertragung.
  Scheitert sie, erscheint eine Meldung; das lokale Backup bleibt gültig und
  die Übertragung wird beim nächsten Backup nachgeholt.
- **CSV-Export als Assistent**: Zeitraum und Auflösung (roh, Minute, Stunde,
  Tag …) wählbar, mehrere Entitäten auf einmal. Bei mehreren Entitäten
  entsteht automatisch ein ZIP mit einer CSV je Entität. Die Spalten bleiben
  `timestamp`, `unix_ts` und `value`. Der Assistent schätzt die Zeilenzahl
  vorab und warnt, wenn eine Datei zu groß würde.
- **Zählerrückgänge**: Die Tabelle ist übersichtlicher. „Fehlwerte markieren“
  zeigt vor der Bestätigung, welche Werte betroffen sind und was passiert;
  danach nennt eine Meldung die markierten Werte mit Links zum Reiter
  „Markiert“ und lässt sich mit „OK“ schließen. Unter der Tabelle steht, wie
  viele Werte insgesamt markiert sind.

### Geändert

- Die Liste „Zähler mit erlaubten Rückgängen“ ist wie die Tabelle gestaltet.
- Doku: Betriebsanleitung zum externen Backup-Ziel, Hinweis auf den Host
  `127.0.0.1`, falls `localhost` nicht erreichbar ist.

## 1.3.0 - 2026-10-07

### Neu

- Zahlen- und Datumsformat als eigene Einstellung (Darstellung): Deutsch,
  English UK oder English US, Standard „Automatisch“ nach dem Browser.
  Das Format ist von der Sprache getrennt und gilt für Zahlen, Daten und
  Uhrzeiten (en-US mit 12-Stunden-Uhr) in Oberfläche, Charts und Tabellen.
- Währung als eigene Einstellung (Darstellung): Automatisch aus Home
  Assistant, Euro, Pfund, US-Dollar oder Schweizer Franken. Sie bestimmt
  Symbol, Stellung und Untereinheit (Cent, Pence, Rappen) im Energie-
  dashboard. Es wird nichts umgerechnet — bei einem Wechsel trägst du deine
  Preise neu ein.
- Gespeicherte Meldungen (z. B. Hinweise, Bereinigungs- und Backup-Texte)
  erscheinen in der aktuellen Anzeigesprache. Hintergrundaufgaben nutzen die
  eingestellte bzw. zuletzt gesehene Sprache.
- Demo-Daten auf Englisch: Das Skript (`--language en`) und der Demo-Modus
  erzeugen englische Namen und Entity-IDs. Das Standard-Dashboard „Übersicht“
  erscheint bei englischer Oberfläche als „Overview“.
- Add-on-Konfiguration und Port-Beschreibung sind auf Deutsch und Englisch
  übersetzt. Der Home-Assistant-Integration wird die HA-Sprache an die API
  mitgegeben, sodass Fehlertexte in dieser Sprache kommen.
- Laufzeit- und Altersangaben („3 Tage, 4 Std.“) sind übersetzt.

### Geändert

- Die Sprache steht standardmäßig auf „Automatisch (Browser)“, Rückfall
  Deutsch. Auch bestehende Installationen ohne gespeicherte Auswahl folgen
  damit dem Browser.
- Fehlertexte der Einstellungsrouten sind einheitlich und folgen der Sprache.
- Charts, die nur aus Schaltern bestehen, öffnen standardmäßig als Zeitstrahl;
  beim Zeitraumwechsel bleiben die Rohwerte erhalten.

### Behoben

- Zeitzone: „Wert hinzufügen“ und „Verdichten“ rechnen in der Zeitzone des
  Servers.
- Sankey-Legende stürzte bei gleichnamigen Einträgen ab.

## 1.2.0 - 2026-10-06

### Neu

- Englische Oberfläche: Die gesamte App gibt es jetzt auch auf Englisch.
  Die Sprache wählst du in den Einstellungen („Automatisch“, Deutsch oder
  Englisch); Standard bleibt Deutsch. Die Dokumentation liegt ebenfalls auf
  Englisch vor.
- Zählerrückgänge: Fällt ein Zählerstand, meldet die App das und ordnet es
  ein („kehrt zurück“ = wahrscheinlich Fehlwert, „bleibt niedrig“ =
  wahrscheinlich Zählerwechsel). Housekeeping hat dazu einen eigenen
  Abschnitt, und die Bereinigungsseite zeigt die Einordnung am Wert. Fehlwerte
  lassen sich in Housekeeping gesammelt zur Löschung markieren und wieder
  zurücknehmen.
- Zähler, die sich planmäßig zurücksetzen (z. B. täglich), lassen sich in der
  Konfiguration auf „Erlauben“ stellen: Ihre Rückgänge werden dann nicht mehr
  beanstandet. Bei „Melden“ gibt es zusätzlich die Regel „Fehlwerte
  automatisch markieren“ (standardmäßig aus), die zurückkehrende Rückgänge
  stündlich selbst markiert. Wiederholen sich Fehlwerte über mehrere Tage,
  weist die Glocke auf ein Problem an der Quelle hin.
- Reiter „Markiert“: Alle zur Löschung markierten Werte einer Entität lassen
  sich ansehen, einzeln oder als Charge zurücknehmen und endgültig entfernen.
  Jede Charge zeigt ihre Herkunft (manuell, Duplikate, Wiederholungen,
  Sammelaktion, Regel) und, wenn die automatische Bereinigung an ist, wann
  sie entfernt wird. Ausstehende Bereinigungen stehen auch in der Glocke, im
  Banner und in der Entitätenliste.
- Reiter „Verlauf“: Zeigt je Entität, was geändert wurde (markiert,
  zurückgenommen, korrigiert mit altem und neuem Wert, hinzugefügt,
  entfernt, verdichtet), nach Tagen und filterbar.
- Charts: Beim Vergleich mit dem Vorjahr oder der Vorperiode zeigt die
  Legende zusätzlich die Summe „bis zum gleichen Tag“. Der Legenden-Stil
  „Tabelle“ funktioniert jetzt auch beim Jahresvergleich mit Laufsumme, und
  die Tabelle bricht auf dem Smartphone nicht mehr mitten in Zahl und Einheit.
- Kachel „Status“: Neue Kachel in der Zahlenreihe der Übersicht und als
  Dashboard-Kachel (Größe 2×2 oder 1×1). Sie zeigt die inaktiven Entitäten
  sowie offene Zählerrückgänge, doppelte Zeitstempel und markierte Werte, mit
  Link nach Housekeeping. Das „+“-Popup zum Hinzufügen von Kacheln ist
  breiter, hat eine feste Höhe und einen Reiter „Weitere“.
- Import: VictoriaMetrics als vierter Importreiter für einen einmaligen
  Backfill.
- Tipps: Neue Tipps zu Verlauf, automatischer Bereinigung und Legenden-Tabelle;
  der Tipp zu Zählerrückgängen beschreibt jetzt die Meldung.

### Behoben

- Vorjahresvergleich und „Gleicher Zeitpunkt“ zählten angeschnittene
  Zeiträume komplett mit (z. B. enthielt „2025 bis 06.10.“ den ganzen
  Oktober). Die Werte enden jetzt am gewählten Tag.

## 1.1.0 - 2026-10-06

### Neu

- Werte-Kachel: Wann eine Kachel als „veraltet" gelb bzw. rot umrandet wird,
  lässt sich jetzt je Kachel einstellen (Standard, Täglich, Selten oder Aus).
  Tageswerte und selten meldende Zähler stehen dadurch nicht mehr dauerhaft
  auf Rot. Bestehende Kacheln bleiben auf „Standard".

### Behoben

- Zu viele offene Dateien: Bei längerem Betrieb konnte die App nach einigen
  Stunden keine Dateien mehr öffnen („Too many open files"), die Oberfläche
  und die Annahme neuer Werte fielen aus. Die Ursache ist behoben (Dank an
  dnlbbrg).
- Wartungsplaner: Eine Entität mit sehr vielen Rohwerten im Monat ließ die
  Duplikat-Prüfung scheitern, wodurch auch Backup-Zeitplan, Aufbewahrung,
  Kompaktierung und automatische Löschung nicht mehr liefen. Die Prüfung
  kommt jetzt mit beliebig vielen Werten zurecht, und ein fehlschlagender
  Wartungsschritt blockiert die übrigen nicht mehr. Wiederholte Fehler
  werden im Log höchstens stündlich gemeldet. Wer 1.0.0 mit sehr dichten
  Entitäten betrieben hat, sollte prüfen, ob in der Zwischenzeit Backups
  oder Löschläufe ausgeblieben sind.
- Zeiträume und Beschriftungen stimmen jetzt auch, wenn der Browser in einer
  anderen Zeitzone als Home Assistant läuft: Im Energiedashboard und in
  Tabellen mit Jahres- oder Monatsvergleich erschien sonst kurz nach
  Periodenbeginn der Vormonat bzw. das Vorjahr.
- Gestapelte Balken: Beginnen die Datenreihen in verschiedenen Monaten oder
  Jahren, saßen die späteren Balken auf dem falschen Zeitraum.
- Tabellen-Kachel: Zeilenbeschriftungen wurden bei schmaler Kachel Buchstabe
  für Buchstabe umgebrochen. Sie brechen jetzt nur noch an Wortgrenzen, die
  Tabelle scrollt bei Bedarf waagerecht.
- Tabellen-Kachel: Ausgeblendete Zeilen werden wie im Editor mitgerechnet,
  sodass Summen und Anteile übereinstimmen. Eine Division durch 0 in einer
  Formel zeigt „–" statt „Fehler" (Dank an dnlbbrg).
- Zähler: Der Bezugswert eines Monats wird auch über Monate ohne Archivdatei
  korrekt gefunden. Bereits berechnete Monatswerte korrigieren sich erst nach
  einem Neuaufbau der Rollups der betroffenen Zähler (Dank an dnlbbrg).
- Das Favicon fehlte im Container-Image.

### Geändert

- Healthcheck-Zeile im Log widerspricht sich nicht mehr selbst.

## 1.0.0 - 2026-09-22

### Neu

- Werte-Kacheln: dieselbe Entität lässt sich jetzt mehrfach mit
  unterschiedlichen Einstellungen (z. B. Hauptwert oder Zeitraum) anheften.
- Werte-Kachel: Zeitraum-Etikett lässt sich ein-/ausblenden, unabhängig von
  „Letzte Aktualisierung" — beide gleichzeitig anzeigbar.
- Laufende, noch nicht abgeschlossene Zeiträume (Woche/Monat/Jahr) sind
  jetzt überall als solche erkennbar: Energiedashboard-Periodenzeile und
  Energiebericht-Kopf zeigen, bis wann die Daten tatsächlich reichen, statt
  den vollen Kalenderzeitraum zu behaupten. Vergleichstabellen markieren
  betroffene Spaltenköpfe zusätzlich mit einem sichtbaren Hinweis-Symbol
  (Tooltip mit Cutoff-Datum, bei Tages-/Stundenansicht als Uhrzeit).
- Tabellen-Editor: Spalten sind jetzt wie die Zeilen nummeriert, auch in der
  Vorschau-Tabelle sichtbar.
- Backup/Restore: nach einer vorgemerkten Wiederherstellung fragt ein
  Dialog aktiv nach einem Neustart. Der vorherige Stand lässt sich jetzt
  direkt wiederherstellen statt nur gelöscht zu werden, und erscheint im
  Ausführungsverlauf.
- Housekeeping → Speicherplatz: neuer Bereich „Datenintegrität" zeigt, ob
  die gespeicherten Rohdaten selbst noch lesbar sind.
- Housekeeping → Speicherplatz: Liste „Markierte Datensätze" jetzt
  seitenweise blätterbar.

### Geändert

- Housekeeping → Speicherplatz: Knopf „Index prüfen" heißt jetzt „Speicher
  prüfen".
- Ein paar neue Tipps im Meldungs-Center.

### Behoben

- Index-Optimierung konnte in seltenen Fällen (großer Index, gleichzeitiger
  Schreibzugriff während des Laufs) die lokale Datenbank beschädigen und
  einen Neustart mit Datenverlust bis zum letzten Backup erzwingen. Der
  Vorgang läuft jetzt wieder wie ursprünglich vorgesehen unter kurzzeitiger
  Schreibsperre, mit Bestätigungsdialog vorher und sichtbarem
  Fortschritt/Ergebnis während des Laufs statt eines stillen Seitenwechsels.
- Die Kachel „Größe" auf der Übersichts- und der Statistik-Seite zeigte nur
  die Größe des komprimierten Archivs, nicht die tatsächliche Gesamtgröße
  inklusive Rollups und des noch unkomprimierten laufenden Monats (Hot
  Buffer) — der ausgewiesene Speicherverbrauch war dadurch spürbar zu
  niedrig. Beide Kacheln zeigen jetzt dieselbe, vollständige Summe.
- Nach dem Löschen eines Backups oder dem Start eines neuen Backups
  erschien manchmal fälschlich erneut die Erfolgsmeldung einer früheren
  Wiederherstellung („… wurde wiederhergestellt"), obwohl gerade gar kein
  Restore lief — die Meldung war eigentlich nur für die erste Ansicht nach
  einem Neustart mit vorgemerktem Restore gedacht. Erscheint jetzt
  tatsächlich nur noch einmal.
- Eine durch einen Stromausfall oder einen harten Neustart beschädigte
  Zeile im Hot Buffer (laufender Monat, unkomprimiert) konnte Abfragen auf
  die betroffene Entität sowie den Wartungsplaner dauerhaft zum Absturz
  bringen — Letzterer versuchte es alle 30 Sekunden erneut und scheiterte
  jedes Mal an derselben Stelle. Eine solche Zeile wird jetzt übersprungen
  statt die App zu blockieren; der neue Bereich „Datenintegrität" zeigt an,
  falls das passiert ist.

## 0.99.0 - 2026-09-20

### Neu

- **Migrations-Assistent** (Entität → Konfiguration → „Datensätze in andere
  Entität übertragen"): überträgt den kompletten archivierten Verlauf einer
  Entität in eine andere — typischer Anwendungsfall: Home Assistant hat ein
  Gerät ersetzt oder umbenannt. Erkennt Einheiten-Unterschiede automatisch
  und schlägt einen passenden Umrechnungsfaktor vor (z. B. kWh ↔ Wh).
- **Chart-Editor**: der Jahresvergleich („Vorjahr") lässt sich jetzt um eine
  Laufsumme und eine frei wählbare Soll-Entität (Ziellinie fürs aktuelle
  Jahr) erweitern — beide unabhängig voneinander zuschaltbar.

### Geändert

- CSV-Import: Layout gestrafft — Dateiname und „Quelldaten löschen" in einer
  Zeile, Spalten-Einstellungen (Trennzeichen, Kopfzeile, Zeitstempel-/
  Wert-Spalte, Zeitformat) zusammengeführt, Ziel-Entität über den
  Standard-Entitäts-Picker mit Suche wählbar.
- Symcon-Import: Vorschau-/Import-Knöpfe direkt in die Suchzeile verschoben,
  Suchfeld auf Standardbreite.
- HA-Import: Vorschau-/Vollimport-Knöpfe ebenfalls in die Suchzeile
  verschoben, statt unterhalb der (bei vielen Entitäten langen) Tabelle.
- Manuelles Verdichten: „Von"/„Bis" jetzt als Monatsauswahl statt
  Tagesfeldern — Verdichtung arbeitet ohnehin nur auf ganzen
  Kalendermonaten.

### Behoben

- CSV-Import: „Zeitstempel-Spalte"/„Wert-Spalte" zeigten teils rohe
  Python-Werte statt der Spaltennamen.
- Energiedashboard: die Speicher-Wirkungsgrad-Prüfung meldete bei kurzen
  Zeiträumen (Stunde/Tag) fälschlich „Ladung/Entladung vertauscht?", z. B.
  morgens vor der ersten Ladung des Tages.

## 0.98.0 - 2026-09-18

### Neu

- **Verdichten**: archivierte Monate lassen sich jetzt nachträglich auf eine
  gröbere Auflösung reduzieren — manuell mit Vorschau im Bearbeitungsbereich
  einer Entität, oder automatisch über ein neues Mindestalter in
  Housekeeping → Verdichten (standardmäßig aus). Bewusst getrennt von der
  laufenden „Auflösung", damit sich Rohdaten live flexibel halten und
  trotzdem irgendwann Archivvolumen reduzieren lässt. Zugehörige
  Löschmarkierungen bleiben dabei automatisch konsistent, statt als
  „Löschmarkierung ohne passende Rohdatenzeile" liegen zu bleiben.
- **Auflösung** bei „Standard"-Entitäten (Temperatur, Feuchte, Leistung …)
  arbeitet jetzt grundlegend anders: bisher lief hier dieselbe Drossel wie
  bei Zählern und Schaltern (siehe „Behoben" unten) — ein beliebiger
  Rohwert je Zeitfenster blieb erhalten, der Rest wurde ersatzlos
  verworfen. Jetzt werden **alle** Rohwerte eines Fensters zu einer Zeile
  zusammengefasst, mit Durchschnitt **plus Min/Max** — eine kurze
  Temperaturspitze zwischen zwei Speicherpunkten geht dadurch nicht mehr
  komplett verloren, sondern bleibt als Min/Max-Wert der betroffenen Zeile
  sichtbar, auch wenn der Durchschnitt sie glättet.
- Neuer Housekeeping-Tab **Aktivität**: listet Korrekturen, hinzugefügte
  Werte, Bereinigungen und Verdichtungen, filterbar nach Entität,
  Aktionstyp, Status und Zeitraum; ein Klick auf Verdichten-/Bereinigen-
  Zeilen zeigt Details (Zielauflösung, betroffener Zeitraum, Zeilen vorher/
  nachher).
- **Automatische Bereinigung** (Housekeeping → Speicherplatz): entfernt
  markierte (gelöschte) Datensätze automatisch nach einem einstellbaren
  Mindestalter (1 Woche bis 3 Monate), standardmäßig aus — lässt dabei ein
  Sicherheitsfenster, damit „Rückgängig" frisch markierte Datensätze noch
  zurückholen kann.
- **Markierte Datensätze** (Housekeeping → Speicherplatz) zeigt jetzt erst
  die betroffenen Entitäten, dann per Klick deren einzelne Markierungen
  inklusive Wert — bisher eine unübersichtliche, endlos lange Liste aller
  Einzelmarkierungen.

### Geändert

- Ausreißer-Hinweistext im Konfigurationsformular gekürzt (ausführliche
  Erklärung steht im Handbuch).

### Behoben

- Charts-Seite: Balken-Diagramme begannen bei aktiver „Dynamische Y-Achse"
  nicht immer bei 0 — anders als auf Dashboard-Kacheln und der
  Entitätsseite.
- Charts-Seite: ein aktiver Periodenvergleich wurde beim Umschalten auf
  Rohwerte/Gestapelt/Zeitstrahl/Donut/„Auflösung: Voll" stillschweigend
  abgeschaltet, statt Vorrang zu behalten.
- Versorgungsanteile: ein Speicher mit eigenem Ertrag (z. B. eine
  Solarbank) zählte mit seinem vollen Ertrag statt seiner Netto-Nutzung
  (Entladen minus Laden) — ein Teil davon erschien dadurch doppelt als
  „Versorgung", obwohl er noch im Speicher steckte.
- Auflösung: das Zeitfenster, das bei Zählern und Schaltern zu dichte Werte
  filtert, maß den Mindestabstand bisher relativ zum zuletzt gespeicherten
  Wert statt zu einem festen Uhrzeit-Punkt — nach jedem Neustart oder
  Verbindungsaussetzer begann das Fenster dadurch neu und verschob sich auf
  einen zufälligen Phasenwert (z. B. „:02, :07, :12" statt „:00, :05,
  :10"). Zwei Entitäten mit derselben Auflösung landeten dadurch praktisch
  nie auf denselben Zeitstempeln, und nach jeder weiteren Unterbrechung
  driftete die Phase weiter, ohne sich je wieder einzupendeln. Arbeitet
  jetzt für beide Typen auf einem festen, an der Uhrzeit ausgerichteten
  Raster statt relativ zum letzten Wert.
- Auflösung: bei Schalter-Entitäten kam durch dasselbe Zeitfenster ein
  zweites, schwerwiegenderes Problem hinzu — es konnte einen echten
  Zustandswechsel (AN→AUS oder umgekehrt) verwerfen, wenn er innerhalb
  desselben Fensters wie der vorherige Wert eintraf. Anders als bei einem
  Messwert ist bei einem Schalter genau dieser Wechsel der eigentlich
  interessante Datenpunkt — ein Fenster reicht hier also nicht als Fix,
  die Auflösung ist bei Schalter-Entitäten deshalb jetzt fest auf
  „Rohdaten" gesperrt (Auswahlfeld im Formular deaktiviert). Duplikate
  (unveränderter Zustand) filtert weiterhin unabhängig davon der
  Wertänderungsfilter.
- Aufbewahrung: löschte beim endgültigen Entfernen eines abgelaufenen
  Archiv-Monats dessen Löschmarkierungen nicht mit — eine bereits als
  gelöscht markierte Zeile, deren Monat komplett wegfiel, blieb dadurch
  dauerhaft als „Löschmarkierung ohne passende Rohdatenzeile" liegen
  (derselbe Fund wie beim Verdichten oben, hier aber schon länger
  bestehend, weil die betroffene Rohdatenzeile durch die Aufbewahrung
  ebenso unwiederbringlich verschwindet). Ein einmaliger Nachzieh-Lauf beim
  nächsten Start räumt auch den bereits vorhandenen Bestand auf.

## 0.97.0 - 2026-09-16

### Neu

- Neue Kachel **Versorgungsanteile** im Energiedashboard (Donut + Tabelle
  für Erzeuger, Netzbezug und Speicherentladung) — nach demselben Prinzip
  wie die bestehende Verbraucheranteile-Kachel, direkt daneben platziert;
  **Autarkie & Speicher** rückte dafür in eine eigene Zeile darunter.
- Verbraucheranteile: die Tabelle zeigt jetzt höchstens die acht größten
  Verbraucher, mit „weitere anzeigen" für den Rest (der Donut bleibt
  vollständig). Neuer Schalter **„Nach Gruppe anzeigen"** fasst Verbraucher
  mit derselben Gruppe optional zu einer gemeinsamen Zeile zusammen.
- Sechs weitere Demo-Verbraucher (Kühlschrank, Herd, Homeoffice,
  Entertainment, Boiler, zweite Ladeeinheit) für realistischere Demo-Daten.

## 0.96.1 - 2026-09-15

### Behoben

- Der Zähler „Auth-Fehler seit Start" (Einstellungen → Verbindung) stieg
  gleichmäßig alle 30 Sekunden, unabhängig von der tatsächlichen
  Verbindung: Der interne Docker-Healthcheck fragt die App absichtlich
  ohne Token ab, um nur ihre Erreichbarkeit zu prüfen — das wurde
  fälschlich wie ein echter Auth-Fehler gezählt.

## 0.96.0 - 2026-09-15

### Neu

- Neues, optionales Preisfeld **Eigenverbrauchsvergütung** in den
  Kosteneinstellungen des Energiedashboards, für Anlagen mit einer echten
  Vergütung auf selbst verbrauchten Strom (z. B. KWK-Zuschlag) — anders als
  die bestehende „Vermiedene Kosten"-Kachel (rein rechnerischer
  Vergleichswert) fließt dieser Betrag als echter Geldfluss in den Saldo
  ein. Standardmäßig deaktiviert, da nur wenige Anlagen betroffen sind.
- Das Energiedashboard aktualisiert sich jetzt automatisch alle 60 Sekunden,
  wie schon die Dashboard-Kacheln — nur während die aktuelle Periode
  angezeigt wird und kein Detail-Dialog offen ist.

### Behoben

- Nach dem 0.95.0-Update konnten in seltenen Fällen wiederkehrende
  Auth-Fehler trotz gültiger Verbindung auftreten (Zähler „Auth-Fehler seit
  Start" stieg stetig, ohne dass die Verbindung insgesamt ausfiel). Ursache
  war ein neuer, schnellerer Lesepfad für Einstellungswerte, der auch für
  die Token-Prüfung selbst verwendet wurde; dieser Lesepfad wird für die
  Token-Prüfung nicht mehr verwendet.

## 0.95.0 - 2026-09-15

### Neu

- Einstellungen → Diagnose zeigt jetzt eine neue Übersicht „Sperren" mit der
  Häufigkeit kurzzeitiger Datenbank-/Speicherzugriffs-Blockaden der letzten
  24 Stunden, ergänzt um passende Meldungen im Glocken-Icon bei Häufung.
- Die Speicher- und Verbrauch-Kachel im Energiedashboard erklären jetzt per
  Tooltip, was die angezeigte Zahl bedeutet.

### Geändert

- Der Datenbankzugriff läuft jetzt grundlegend nebenläufiger (WAL-Modus) —
  Lesezugriffe wie das Energiedashboard blockieren dadurch seltener wegen
  gleichzeitiger Schreibvorgänge.

### Behoben

- „Datenbank kurzzeitig ausgelastet"-Fehler (503) konnten auftreten, wenn im
  Hintergrund eine Index-Optimierung lief oder ein Schreibbatch viele
  bereits archivierte Duplikate enthielt — in beiden Fällen scheiterten
  dabei kurzzeitig auch andere Seitenaufrufe. Beide Ursachen behoben.
- Die Chart-Editor-Legende zeigte bei aktivem Jahres-/Vorperiodenvergleich
  keine eigene Zeile für die Vergleichsserie.

## 0.94.0 - 2026-09-10

### Neu

- Charts lassen sich jetzt als **Donut** statt als Zeitverlauf darstellen —
  ein Anteil je Entität statt einer Zeitachse, mit wählbarer Aggregation
  (Summe, Durchschnitt oder Letzter Wert).
- **CSV- und Bild-Export für Charts**: ein CSV-Button neben „Anpassen" lädt
  die aktuell angezeigten Daten herunter, ein Symbol im Chart selbst
  speichert einen Bild-Schnappschuss — beide mit demselben Dateinamen aus
  Chart-Titel und Zeitraum.
- Charts bieten jetzt einen **Ranking-Vergleich**: bei Auflösung „Voll"
  fasst sich der komplette Zeitraum zu einem Gesamtwert je Entität
  zusammen, wahlweise vertikal oder horizontal dargestellt — „Horizontal"
  schaltet dabei direkt in diese Ansicht, ohne die Auflösung vorher manuell
  umstellen zu müssen.
- Die Durchschnittslinie im Chart-Editor lässt sich jetzt zwischen einer
  flachen Linie und einer gleitenden Trendkurve umschalten.

### Geändert

- Der Donut im Energiedashboard und in der Statistik wird in der mobilen
  Ansicht jetzt kleiner dargestellt, mit weniger Abstand zur Tabelle
  darunter.
- Die Aktions-Buttons im Chart- und Tabellen-Editor stehen auf
  Mobilgeräten jetzt rechtsbündig statt links hängend.
- Durchschnitt und Summe in den Legenden-Kennzahlen werden jetzt als
  Symbole (Ø/Σ) statt als Text angezeigt.

### Behoben

- Horizontale Balken im Ranking-Vergleich zeigten keine Werte an.
- Der Chart-Editor nannte den Zeitraum-Schalter noch „Kontinuierlich" statt
  „Rollierend" wie an allen anderen Stellen der App.

## 0.93.0 - 2026-09-10

### Neu

- Charts können mehrere Balken-Serien jetzt gestapelt darstellen — wahlweise
  als Absolutwerte oder als Anteile (%) an der Summe.
- Der Demo-Modus zeigt jetzt ein deutliches Banner, solange er aktiv ist.

### Geändert

- Der Demo-Modus erzeugt jetzt 3 Jahre Historie statt 6 Monate.
- Das Benutzerhandbuch wurde überarbeitet: klarere Gliederung mit
  Inhaltsverzeichnis-Gruppen, ein aufgabenorientierter Schnelleinstieg
  weiter vorne, sowie deutlich ausführlichere Charts- und
  Tabellen-Abschnitte mit bisher fehlenden Details.

### Behoben

- Die Energiedashboard-Kachel auf der Dashboard-Übersicht wurde im
  deaktivierten Zustand unnötig größer angezeigt als im aktivierten.

## 0.92.0 - 2026-09-10

### Neu

- **Dashboards lassen sich jetzt in Sektionen gliedern** — frei benennbare
  Trenner zum Strukturieren vieler Kacheln, einzeln ein- und ausklappbar.
  Das Kachel-Limit je Dashboard steigt dafür von 18 auf 30.
- Eigene Charts zeigen jetzt optional eine farbige Flächenfüllung unter
  Linien-Diagrammen, wie schon von den Dashboard-Kacheln gewohnt — über
  eine neue Option „Fläche" im Optionen-Menü an- und abschaltbar (Standard:
  an).

### Geändert

- Die Buttons im Dialog „Dashboard bearbeiten" laufen jetzt in der
  Reihenfolge Löschen/Abbrechen/Speichern statt umgekehrt, auf dem
  Smartphone rechtsbündig.
- Ein technischer Abruf des Docker-Healthchecks erscheint im Protokoll
  nicht mehr als Warnung, sondern klar als solcher gekennzeichnet.

### Behoben

- Wurde der Demo-Modus eingeschaltet, verlangte die Home-Assistant-
  Integration bei einer bestehenden Verbindung bislang unnötig eine
  erneute Anmeldung — sie erkennt den Grund jetzt und zeigt stattdessen
  einen Hinweis, dass die Verbindung pausiert ist.
- Die „+"-Kachel zum Hinzufügen einer neuen Tabellenspalte war im hellen
  Farbschema „Modern" kaum sichtbar.

## 0.91.1 - 2026-09-09

### Behoben

- Die Konfigurationsseite einer Entität (inkl. „Entität entfernen") konnte
  bei sehr datenreichen Entitäten mit einem Fehler abbrechen, statt zu
  laden. Betroffen waren Entitäten mit sehr vielen Werten in den letzten
  60 Tagen.

## 0.91.0 - 2026-09-09

### Neu

- **Neuer "Demo-Modus"** (Add-on-Option): eine eigene, komplett von den
  echten Archivdaten getrennte Instanz mit synthetischen Vorführ-/
  Testdaten — praktisch für den Erstkontakt vor der Home-Assistant-
  Anbindung oder als dauerhafte Schaufenster-Instanz. Unter Einstellungen
  → „Demo-Daten" lassen sich die Werte automatisch erzeugen und nach
  Zeitplan ergänzen, jederzeit manuell ergänzen oder komplett neu
  erzeugen, und rückstandslos wieder entfernen.
- Die Home-Assistant-Integration kann künftig anzeigen, ob eine verbundene
  Instanz gerade produktiv oder im Demo-Modus läuft (siehe deren eigenes
  Changelog).

## 0.90.2 - 2026-09-09

### Behoben

- Im Bearbeitungsbereich → „Bereinigen" fehlte bislang jede Rückmeldung beim
  Wechsel auf „Jahr"/„Gesamt" sowie nach dem Entfernen von Duplikaten oder
  Wiederholungen — jetzt zeigt ein Lade-Ring den laufenden Vorgang, und nach
  dem Löschen erscheint kurz eine Erfolgsmeldung mit der Anzahl der
  entfernten Zeilen.

## 0.90.1 - 2026-09-09

### Behoben

- Kachelrahmen bei veralteten Werten wirken jetzt dezenter (dünner, blasser
  statt kräftigem Rot/Gold), zusätzlich eine Trennlinie über der
  Min/Ø/Max-Zeile zur klareren Abgrenzung.
- „Präziser Modus" auf Dashboards konnte bei wiederholtem Aktivieren die
  Kachelgrößen unbegrenzt verdoppeln und das Raster durcheinanderbringen
  (überlappende Kacheln) — behoben.

## 0.90.0 - 2026-09-09

### Neu

- **`device_tracker`- und `person`-Entitäten sind jetzt archivierbar.** Sie
  gelten wie Schalter: „Zuhause" wird als „an" gewertet, jeder andere
  Zustand (unterwegs oder eine benannte Zone) als „aus" — nutzbar z. B. für
  Anwesenheitsauswertungen im Anzeigemodus „Zeit (Dauer)".

### Behoben

- Im Optionen-Menü der Entität-Verlaufsseite quetschte sich die
  Beschriftung „Diagrammtyp" bei Schalter-Entitäten (drittem Button
  „Zeitstrahl") auf schmalen Bildschirmen unleserlich zusammen.
- Der Demo-Daten-Generator (`scripts/generate_demo_data.py`) simulierte
  Balkonkraftwerk- und Heimspeicher rechnerisch mit über 100 % Wirkungsgrad
  (Entladung teils höher als Ladung) — jetzt mit realistischem
  Round-Trip-Verlust; außerdem eine neue Beispielentität
  `device_tracker.demo_smartphone`.

## 0.89.0 - 2026-09-08

### Neu

- Zeitarchiv meldet der Home-Assistant-Integration jetzt auch das letzte
  erfolgreiche Backup — Grundlage für einen neuen Sensor und ein
  Automations-Blueprint, um Backups automatisch an ein externes Ziel zu
  kopieren (siehe Integrations-Changelog).

### Geändert

- Die Übersichts-Kacheln im Dashboard tragen jetzt denselben Schatten wie
  alle anderen Kartenflächen der App.

### Behoben

- Die Titel der Werte-Kacheln sehen jetzt genauso aus wie auf Chart- und
  Tabellen-Kacheln — vorher wirkten sie durch andere Schriftgröße und Farbe
  wie eine schwächere Sorte.
- Der Bericht-Knopf im Energiedashboard erscheint auf dem Telefon nicht
  mehr, da die Berichtsseite dort ohnehin nicht nutzbar ist (sie lief
  seitlich aus dem Bild). Die Perioden-Navigation steht mobil wieder auf
  eigener Zeile.

## 0.88.1 - 2026-09-08

### Geändert

- **Erklärtexte klappen am Schreibtisch von selbst auf.** Hinter dem
  Info-Knopf verschwinden sie nur noch dort, wo der Platz knapp ist — auf dem
  Telefon. Der Knopf klappt sie weiterhin auf beiden Größen zu und wieder auf.
- **Die Einstellungen sind durchgängig gleich aufgebaut**: jede Einstellung
  nennt ihre Erklärung über denselben Info-Knopf, auch die kurzen Zeilen unter
  „Darstellung".
- Die Zeile mit „Löschen" und „Rückgängig" über der Werteliste liegt jetzt
  sichtbar auf derselben Ebene wie die Tabelle darunter.

### Behoben

- **Die Zeile „Tipps anzeigen" lief auf dem Telefon aus dem Bild** — die Seite
  ließ sich seitwärts schieben, und der Schalter stand zur Hälfte außerhalb.

## 0.88.0 - 2026-09-08

### Neu

- **Der Energiebericht zeigt „Erzeugung & Verbrauch im Detail".** Zwei
  Balkendiagramme schlüsseln auf, wohin der Ertrag geht (Eigenverbrauch oder
  Einspeisung) und woher der Verbrauch kommt (Netzbezug oder eigene
  Versorgung) — je im Vergleich zur vorherigen Periode.
- **Und eine Tabelle „Stärkster & schwächster Tag"** je Kennzahl, mit Datum,
  Wert und dem Abstand zum Durchschnitt.

### Geändert

- **Jede Entität hat jetzt drei gleichrangige Reiter: Verlauf, Werte
  bearbeiten, Konfiguration.** Vorher steckten die letzten beiden als
  Menüeinträge im Optionen-Menü der Verlaufsansicht, und von dort führte nur
  ein Rücklink zurück. Alle drei Seiten tragen denselben Kopf, ein Wechsel
  tauscht nur den Inhalt darunter.
- **Auf „Werte bearbeiten" wählt ein Menü „Markierung" aus, was gezeigt
  wird** — mit der Trefferzahl je Kategorie im gewählten Zeitraum. Kategorien
  ohne Treffer sind nicht mehr wählbar; vorher sahen alle gleich aus und man
  landete auf einer leeren Tabelle. Die Zeile mit „Löschen" und „Rückgängig"
  steht jetzt über der Tabelle statt darunter, und die Werteliste bleibt auf
  dem Telefon eine Tabelle, statt in einzelne Karten zu zerfallen.
- **Erklärtexte auf der Housekeeping-Seite stehen hinter dem Info-Knopf.**
  Warnungen und Zahlen bleiben unverändert sichtbar. Auf der Import-Seite
  lassen sich die drei „So funktioniert …"-Anleitungen zuklappen; auf dem
  Telefon sind sie es von vornherein.
- **Die Seiten haben mehr Tiefe bekommen**: der Hintergrund dunkelt nach unten
  ab, und Karten, Tabellen und Kennzahl-Kacheln liegen sichtbar darauf statt
  flach darin.
- **Im Energiebericht** stehen die Kennzahlen in derselben Reihenfolge wie im
  Energiedashboard, jede mit ihrem Symbol; steigender Verbrauch wird jetzt wie
  steigender Netzbezug rot dargestellt. Die Delta-Zahlen nennen ihren
  Bezugswert, und die Legende führt keine Fläche mehr auf, die im Diagramm gar
  nicht zu sehen ist.
- **Im Energiedashboard** steht Netzbezug direkt hinter Erzeugung.
- Auf dem Telefon steht die Seitennavigation unter Tabellen links, und im
  Housekeeping teilen sich Zeitraum-Auswahl und Sortierung eine Zeile.

### Behoben

- **Das Optionen-Menü der Verlaufsansicht war auf dem Telefon unbedienbar.**
  Es ragte aus dem Bild, und da die Seite nicht seitwärts scrollt, waren die
  Schalter am rechten Rand nicht erreichbar. Dasselbe galt für den Hilfe-Text
  am „i" der Home-Assistant-Importoptionen.
- **Der Bericht-Knopf im Energiefluss** stand auf dem Telefon allein in einer
  eigenen Zeile; er passt jetzt neben die Zeitraum-Navigation.
- Kleinere Ausrichtungsfehler auf schmalen Bildschirmen: die Badges im
  Energiedashboard-Kopf und die Zeitraum-Navigation der Entitätsansicht.

## 0.87.0 - 2026-09-08

### Neu

- **Einzelne Serien eines Charts lassen sich aus- und wieder einblenden.** Das
  Auge in der Liste „Angezeigte Namen & Reihenfolge" nimmt eine Serie aus
  Chart, Legende und Statistik, ohne die Entität abzuwählen; die übrigen
  behalten dabei ihre Farben. Der Zustand wird mit dem Chart gespeichert und
  gilt auch für angeheftete Dashboard-Kacheln.

### Geändert

- **Die Serienliste im Chart-Editor ist aufgebaut wie die Zeilenliste im
  Tabellen-Editor** — je Eintrag eine Karte, mit einem Farbpunkt in der Farbe,
  in der die Serie im Chart gezeichnet wird.
- **Die Entitätsspalte im Housekeeping ist wieder lesbar.** Bei Duplikaten,
  Ausreißern und Konfiguration liefen Name und Entity-ID in einer Zeile
  ineinander; jetzt steht der Name über der ID wie in allen übrigen
  Entitätstabellen. Die Spaltenbreiten passen zum Inhalt und lassen sich wie
  anderswo ziehen. Bei den ungenutzten Elementen öffnet der Name selbst, der
  „Öffnen"-Knopf entfällt.
- **Unter Tabellen steht die Seitengröße links und das Blättern rechts**, die
  Zeile ist eine Spur kleiner gesetzt, und die Seitenzahl lässt sich jetzt
  überall direkt eingeben statt sich durchzuklicken.
- **Dekaden- und Jahresspalten in Vergleichstabellen sowie das Chart einer
  Entität laden deutlich schneller** — beide lasen dieselben Daten mehrfach,
  einmal je Spalte bzw. je Vergleichszeitraum.

## 0.86.0 - 2026-09-07

### Geändert

- **Die Kacheln sind nicht mehr flach weiß.** Übersicht, Dashboards, Tabellen,
  Charts, Statistik, Entitätskonfiguration und die Kennzahlreihen in den
  Einstellungen tragen einen leisen Farbverlauf aus der oberen linken Ecke;
  anklickbare Kacheln reagieren zusätzlich beim Überfahren mit der Maus. Die
  feste Kachel des Energiedashboards verhält sich dabei wie die übrigen.
- **Chart-Kacheln zeigen ihren Typ als farbigen Kopfstreifen** — Linie, Balken
  oder Zeitstrahl auf einen Blick, ohne die Zeile darunter zu lesen. Enthält ein
  Chart beides, geht der Streifen von der einen Farbe in die andere über.

## 0.85.0 - 2026-09-07

### Neu

- **Aktionen, die länger dauern, sagen jetzt, dass sie laufen.** Gemessen
  brauchen mehrere davon deutlich mehr als die fünf bis zehn Sekunden, ab
  denen ein Klick ohne Rückmeldung wie ein Hänger wirkt — ein Symcon-Probelauf
  über 233 Variablen rund 1,7 Minuten, eine Bereinigung über 163 Archivmonate
  rund 20 Sekunden. Drei Anzeigen greifen ineinander: Der **Knopf** wird blass,
  bekommt einen rotierenden Ring, lässt sich nicht ein zweites Mal drücken und
  zählt ab drei Sekunden die verstrichene Zeit mit. Wo es eine ehrliche
  Gesamtzahl gibt, steht darunter ein **Fortschrittsbalken** mit „X von Y" —
  wo nicht, bewusst keiner statt einer geschätzten Prozentzahl. Und die
  **Glocke** in der Kopfzeile führt alle laufenden Vorgänge auf, auf jeder
  Seite: Sie laufen im Hintergrund weiter, auch wenn Sie die Seite wechseln.
- **Auch die Vorgänge, die von selbst anlaufen, stehen an der Glocke** — die
  Speicherindex-Prüfung nach dem Start, der nachträgliche Aufbau von
  Auswertungsstufen, die Neuberechnung nach einem Typwechsel aus Home
  Assistant. Das ist der wichtigere Teil: Wer nichts gedrückt hat, sucht für
  einen zäh reagierenden Server auch keine Erklärung. Mehrere dieser Vorgänge
  pausieren für ihre Dauer alle Schreibzugriffe einschließlich der Aufnahme
  aus Home Assistant — die Glocke ist die Antwort darauf, warum die App
  gerade wartet.
- **Housekeeping hat einen neuen Bereich „Ausreißer".** Er listet die
  Entitäten, bei denen die eingestellte Schwelle auffällig viel markiert, mit
  ihrer jeweiligen Quote — und eine Meldung weist darauf hin. Eine zu enge
  Schwelle markiert normales Verhalten als verdächtig; bisher fiel das nur
  auf, wenn man die Bereinigungsseite der betroffenen Entität von Hand
  öffnete.
- **Die Markierungsquote steht jetzt direkt unter dem Schwellwert** in der
  Entität-Konfiguration, auf Klick über die komplette Historie berechnet. Sie
  gehört immer zu genau der eingestellten Schwelle: Nach einer Änderung
  erscheint sie erst wieder, wenn neu gemessen wurde, statt die alte Zahl
  weiterzuzeigen.
- **Charts lassen sich vergrößern.** Mausrad im Diagramm zoomt den Zeitraum,
  Umschalt-Ziehen zieht einen Bereich auf. Nötig, weil ein Zeitraum mehr
  Messwerte enthalten kann, als der Bildschirm auseinanderhält — beim
  Zeitstrahl entsprach ein Pixel im Monatszeitraum rund 48 Minuten.
- **Zur Löschung markierte Bereiche sind im Chart sichtbar** und lassen sich
  über die Werkzeugleiste ein- und ausblenden.
- **Eine Durchschnittslinie lässt sich einblenden**, im Entitäts-Chart, im
  Chart-Editor und in angehefteten Dashboard-Kacheln.
- **Eine Meldung weist auf liegengebliebene Import-Quelldaten hin** — ab
  100 MB und frühestens einen Tag nach der letzten Änderung. Sie bleiben
  absichtlich liegen, damit sich Zuordnung und Probelauf ohne erneuten Upload
  wiederholen lassen; nur wusste das bisher niemand, der den Speicherplatz
  suchte.

### Geändert

- **Die Ausreißer-Erkennung misst gegen die jüngste Vergangenheit statt gegen
  den Mittelwert des ganzen Zeitraums.** Bei Zählern zählt jetzt der Zuwachs
  und wird mit dem vorherigen verglichen, bei allen anderen Sensoren der Wert
  gegen den Durchschnitt der letzten fünf. Die alte Regel war bei Zählern
  nachweislich wirkungslos: An echten Daten lag der größte reale Sprung bei
  0,0003 % des alten Bezugs, die kleinste wählbare Schwelle bei 5 % — es gab
  keinen einstellbaren Wert, der je ausgelöst hätte. Eine 40-fache
  Verbrauchsspitze wird jetzt erkannt, ein gleichmäßig laufender Zähler löst
  nie aus. Der Preis steht im Hilfetext: Weil der Bezug das aktuelle Niveau
  ist, reagieren Größen, die um null schwanken — Leistung mit Einspeisung,
  Außentemperatur im Winter — empfindlicher als vorher.
- **Der Schwellwert der Ausreißer-Erkennung wird als Vielfaches eingestellt
  statt in Prozent** — 10×, 20×, 50× oder 100×. Ein Prozentsatz vom Wert
  bedeutete auf einem frischen und auf einem alten Zähler etwas völlig
  Verschiedenes: 5 % sind bei Zählerstand 12 gerade 0,6, bei Stand 1.200.000
  aber 60.000 — dieselbe Einstellung war einmal streng und einmal wirkungslos.
  Bestehende Einstellungen werden nach ihrer Empfindlichkeit übernommen, nicht
  nach ihrer Zahl.
- **Für Schalter wird keine Ausreißer-Erkennung mehr angeboten** — dort hätte
  sie jeden Zustandswechsel markiert.
- **Die Schriften kommen aus dem Add-on statt von Google.** In Netzen ohne
  Internetzugang oder mit DNS-Filter wartete vorher jeder Seitenaufbau erst
  auf einen Timeout, bevor die Ersatzschrift griff; nebenbei erfuhr Google bei
  jedem Aufruf die IP-Adresse. Für ein selbst gehostetes Archiv war das
  systemfremd.
- **Die Kennzahlen-Auswahl im Optionen-Menü nutzt dieselben Chips wie der
  Rest der App** statt einer Kästchenliste — die einzige Stelle, die noch aus
  der Reihe fiel.
- **Das Vergleichsmenü zeigt keine Vorjahres-Zeile mehr, wo sie nichts
  vergleichen kann.**
- **Meldungen im Einstellungs-Bereich und in der Entität-Konfiguration sind
  präziser formuliert.** Das Handbuch-Kapitel „Entität konfigurieren" ist neu
  geschrieben — aus einer Tabelle sind acht Abschnitte geworden, je Feld
  einer, und zwei falsche Aussagen sind dabei korrigiert.
- **Einstellungen → Diagnose führt den Ausreißer-Hintergrundlauf mit auf.**

### Behoben

- **Der Fortschrittsbalken des Symcon-Imports blieb leer und stürzte ab
  1.000 Zeilen ab.** Er verwies auf eine Vorlage, die es nicht gab, und
  formatierte seine Zeilenzahl ein zweites Mal. Beides fiel nicht auf, weil
  die Anzeige lautlos ausfiel statt einen Fehler zu zeigen.
- **Ein Teil der Tipps im Meldungs-Panel war als Link dargestellt, führte
  aber auf eine Fehlerseite.** Diese Tipps erklären etwas an Ort und Stelle
  und haben absichtlich kein Ziel — sie sind jetzt kein Link mehr.
- **Nach einem Update konnten Gestaltung und Code aus der vorigen Version im
  Browser hängenbleiben.** Die Kennung, an der der Browser eine geänderte
  Datei erkennt, hing an der Änderungszeit der Datei — die nach einem frischen
  Checkout für alle Dateien gleich ist. Sie folgt jetzt dem Inhalt.
- **Im Farbschema „modern" war eine Warnung im Meldungs-Panel nicht von einer
  unkritischen Meldung zu unterscheiden.** Der Punkt vor der Zeile nahm eine
  Layoutfarbe statt der Warnfarbe — ein Blaugrün, das eher nach „in Ordnung"
  aussah. Er ist jetzt in allen Schemata bernsteinfarben.

## 0.84.0 - 2026-09-07

### Neu

- **Erklärende Hilfetexte stehen hinter einem Info-Knopf.** Ein kleines „i"
  neben der Beschriftung klappt den Text bei Bedarf auf. Warnungen und
  Statuszeilen bleiben unverändert sichtbar. Die Entität-Konfiguration ist
  dadurch auf dem Telefon rund ein Fünftel kürzer.

### Geändert

- **Neu angeheftete Zähler zeigen als Hauptwert den Zuwachs im gewählten
  Zeitraum** statt des Zählerstands. Bereits angeheftete Kacheln bleiben, wie
  sie sind, und „Aktuell" lässt sich weiterhin wählen.
- **Seiten laden Gestaltung und Code jetzt einmal statt bei jedem Aufruf
  erneut.** Rund 477 KB, die vorher in jeder Seite mitreisten, liegen jetzt als
  eigene Dateien im Browser-Zwischenspeicher; das Energiedashboard überträgt
  dadurch nur noch halb so viele Daten.
- **Im Einstellungs-Menü einer Kachel stehen Zeitraum und Hauptwert nicht mehr
  doppelt.** Der Wert stand über einer Knopfreihe, in der er ohnehin
  hervorgehoben ist.
- **Mehrere Hinweise in Einstellungen, Entität-Konfiguration und Housekeeping
  sind präziser formuliert.**

### Behoben

- **Ein Sensor, der einen ungültigen Wert liefert** — etwa ein Template-Sensor
  mit Division durch null — **konnte die Diagramme der betroffenen Entität
  dauerhaft unbrauchbar machen.** Solche Werte werden jetzt beim Empfang
  aussortiert.
- **Ein großer CSV-Import hielt bis zu seinem Ende die gesamte Archivierung
  an**, auch für Entitäten, die gar nicht beteiligt waren. Er sperrt jetzt nur
  noch die Entität, in die er schreibt, und braucht dabei spürbar weniger
  Arbeitsspeicher.
- **Nach einem Import konnte der angezeigte Beginn einer Entität zu spät
  liegen**, wenn dabei ein Monat ergänzt wurde, der älter ist als die neu
  angelegten. Betraf den HA- und den Symcon-Import.

### Intern

- **Der URL-Präfix läuft nur noch über einen einzigen Mechanismus.** Links und
  Skripte hängen nicht mehr davon ab, wie tief eine Seite in der URL liegt —
  nach außen sichtbar nur unter Home-Assistant-Ingress.
- **Die Prüfung hochgeladener ZIP-Archive erkennt zu große Archive jetzt,
  bevor sie gelesen werden**, und die Obergrenze ist erstmals erreichbar
  gesetzt.
- **Die Dokumentation ist auf den Stand nach 0.83.1 gebracht.**

## 0.83.1 - 2026-09-07

### Neu

- **Die Statistik zeigt den Zuwachs der letzten 24 Stunden als eigene Kachel.**
  „Neue Datensätze" steht dort neben Bestand und Größe.

### Geändert

- **Der Abschnitt „Ereignisrate" ist aufgelöst.** Seine beiden Kacheln stehen
  jetzt bei den übrigen Kennzahlen und heißen „Ø/Stunde" und „Ø/Tag". „Neue
  Datensätze" und „Ø/Tag" tragen dieselbe Einheit und lassen sich dadurch
  direkt vergleichen.
- **Das Menü „Ansicht" sieht überall gleich aus.** Bei Dashboards, Charts und
  Tabellen wichen die Einträge von denen der Entitätenliste ab; auch die
  Reihenfolge von Sortierung und „Favoriten zuerst" ist jetzt auf allen Seiten
  dieselbe.
- **Die Seitenauswahl unter Listen ist auf dem Telefon kleiner.** Der
  Zählstand („1–20 von 86") steht links, die Blätter-Knöpfe rechts.

### Behoben

- **Der Aufklapp-Pfeil und der Favoritenstern auf Karten waren kaum zu
  treffen.** Der Name daneben lag über ihnen, ein Griff daneben sprang in den
  Verlauf der Entität. Beide reagieren jetzt auf ihrer ganzen Fläche, der
  Pfeil zusätzlich auf einer größeren.
- **Lange Namen und große Zahlen brachen auf dem Telefon zu früh um** — in der
  Verbrauchertabelle des Energiedashboards, in den Kennzahlen-Kacheln und bei
  den Zeitstempeln der Entität-Konfiguration.

## 0.83.0 - 2026-09-06

### Neu

- **Listen zeigen auf dem Telefon mehr auf einen Blick.** Jeder Eintrag ist
  eingeklappt und zeigt Name und einen Leitwert; der Pfeil rechts öffnet den
  Rest. Auf der Entitätenliste passen damit sieben statt drei Einträge auf
  einen Bildschirm.
- **Ein Menü „Ansicht" für alle Einstellungen einer Liste.** Filter, Spalten
  und Sortierung stehen auf schmalen Bildschirmen zusammen in einem Menü neben
  der Suche statt in vier Reihen darüber — auf der Entitätenliste, beim
  CSV-Export sowie in den Übersichten für Dashboards, Charts und Tabellen.

### Geändert

- **Die Kacheln der Übersichten sind auf dem Telefon knapp halb so hoch.** Der
  freigehaltene Platz für lange Namen ergibt nur nebeneinander Sinn, nicht
  untereinander.
- **Hilfetexte sind kürzer**, vor allem in den Einstellungen und in der
  Entität-Konfiguration. Warnungen behalten ihre Aussage.
- **Das Beschriftungsfeld im Tabellen-Editor steht in jeder Zeile an derselben
  Stelle**, auch bei Summenzeile und Trennlinie.
- **Die Seitenauswahl unter Listen steht rechts**, zusammen mit der Auswahl der
  Zeilen pro Seite.

### Behoben

- **Import und Backup konnten die Oberfläche warten lassen.** Drei Abläufe
  griffen nach der Sperre für Wartungsarbeiten, während sie die Seite bedienten
  — lief gleichzeitig eine Entitätsoperation, stand die App, bis diese fertig
  war.
- **Der Scroll-Hinweis am Rand von Tabellen erschien auch dort, wo es nichts zu
  scrollen gab.** Er zeigt sich jetzt nur noch an Tabellen, die tatsächlich
  breiter sind als der Platz, und ist dabei schmaler und zurückhaltender.
- **Lange Entity-IDs brachen auf Karten für zwei, drei Zeichen in eine zweite
  Zeile um.** Sie enden jetzt mit Auslassungspunkten.
- **In der Entitätenauswahl eines Charts fehlte der Tooltip mit vollem Namen
  und ID.**

## 0.82.0 - 2026-09-06

### Neu

- **Werte-Kacheln zeigen Kennzahlen und einen wählbaren Zeitraum.** Neben dem
  aktuellen Wert lassen sich Minimum, Durchschnitt, Maximum und Summe
  einblenden, und die große Zahl muss nicht mehr der Momentanwert sein — eine
  Kachel kann auch nur den Monatsdurchschnitt zeigen. Der Zeitraum reicht von
  Stunde bis Jahr, wahlweise ab der Kalendergrenze ("laufend") oder als festes
  Fenster bis jetzt ("rollierend"), und gilt zugleich für die Sparkline.
- **Listentabellen werden auf schmalen Bildschirmen zu Zeilenkarten.** Statt
  seitwärts zu scrollen trägt jeder Wert sein Etikett bei sich; sortiert wird
  über ein Menü über der Liste.

### Geändert

- **"Kontinuierlich" heißt jetzt "Rollierend"** — in der Verlaufsansicht, in
  den Einstellungen und auf den Werte-Kacheln. Der Schalter stellt den
  abgefragten Zeitraum um und nicht das Aussehen der Kurve; der Hilfetext
  darunter sagt das jetzt auch, statt eine Darstellungsoption zu beschreiben,
  die es gar nicht gibt.
- **Listen beginnen mit 20 statt 50 Zeilen je Seite.**
- **Dashboards und das Energiedashboard laden weniger Daten nach.**
  Werte-Kacheln mit gleicher Einstellung holen ihre Werte gemeinsam statt
  einzeln, und die Auffälligkeiten-Prüfung des Energiedashboards kommt mit
  einer gröberen Abfrage aus.

### Behoben

- **Kosten und CO₂ konnten null sein, obwohl Verbrauch und Preis vorlagen.** Ob
  ein Preis überhaupt angerechnet wurde, hing davon ab, zu welcher Minute der
  Preissensor sendet — betroffen war, wer statt eines festen Betrags eine
  Preis-Entität nutzt, also dynamische Tarife. Jetzt gilt der zuletzt bekannte
  Preis fort, bis ein neuer kommt; was auch dann ohne Preis bleibt, weist die
  Datenqualitäts-Prüfung mit Menge und Anteil aus, statt es stillschweigend
  wegzulassen.
- **Fast alle Seiten ließen sich auf dem Telefon seitwärts schieben.** Ursache
  war die Menüleiste, die unter 480 Pixel breiter blieb als der Seiteninhalt.
- **Die Glocke saß auf dem Telefon mitten in der Menüleiste** statt neben dem
  Menü-Knopf.
- **Zwei Schriftschnitte wurden verwendet, aber nie geladen.** Eine als fett
  ausgezeichnete Trennzeile in Vergleichstabellen war dadurch wirkungslos.
- **Der Scroll-Hinweis an breiten Tabellen legte sich als grauer Schleier über
  die ersten Zeichen der Zeile.** Er deutet die Kante jetzt nur noch an.

## 0.81.3 - 2026-09-06

### Behoben

- **Die PV-Prognose lief auf Smartphone-Breite aus der Karte heraus.** Die
  Zeile bündelt zwei Aussagen ("noch X kWh heute" und "morgen Y kWh") in
  einem Eintrag, der als Ganzes nicht umbrechen durfte. "morgen" steht jetzt
  in einer eigenen Zeile, exakt unter dem "noch …" darüber statt unter der
  Beschriftung — ohne dass dafür ein Einzug auf die Breite des Wortes
  "Prognose:" geraten werden müsste, der sich mit Schriftgröße und
  Skalierung ohnehin verschoben hätte. Der Trennpunkt zwischen beiden
  Angaben entfällt beim Umbruch, sonst stünde er als führendes Satzzeichen
  am Zeilenanfang. Auf breiten Bildschirmen bleibt alles einzeilig.
- **Die Beschriftung "Prognose" verschwand, wenn nur ein Morgen-Wert
  zugeordnet war.** Sie steckte im Text des Heute-Werts und wurde mit ihm
  ausgeblendet — die Zeile begann dann mit "· morgen". Sie steht jetzt
  unabhängig davor.

### Geändert

- **Die Farblegende unter dem Energiefluss lässt sich ein- und
  ausschalten** (Einrichtung → Allgemein → Energiefluss), standardmäßig
  aus. Der Energiefluss ist auch ohne sie lesbar — der Tooltip nennt Name,
  Wert und Anteil —, deshalb soll die zusätzliche Zeile niemandem ungefragt
  erscheinen. Ist sie abgeschaltet, liefert der Server ihr Markup gar nicht
  erst aus und berechnet die Einträge auch nicht.
- **Die Bereiche der Einrichtungsseite sind jetzt mit einem Verlauf statt
  einer flachen Tönung hinterlegt.** Netz, Erzeuger, Speicher und
  Verbraucher behalten ihre Rollenfarbe; Kosten, PV-Prognose und CO₂
  bekommen einen neutralen Verlauf, "Allgemein" einen kräftigeren neutralen,
  der es als Ort der Grundeinstellungen von den Datenbereichen abhebt. Der
  Verlauf läuft bewusst nicht auf durchsichtig aus, sondern auf einen
  Restton — sonst wäre der größte Teil jeder Karte ungefärbt, genau der
  Zustand, der schon einmal nachgebessert werden musste, weil er "kaum als
  Farbe wahrnehmbar" war.
- **Schriftgrößen-Auswahl auf drei Stufen zurückgeführt.** Die Randstufen
  „Kleiner" (Faktor 0,9) und „Größer" (1,4) sind wieder entfallen: 0,9
  unterschied sich zu wenig von „Klein", und 1,4 verschärfte den
  Seitenüberlauf auf schmalen Bildschirmen. Wer eine der beiden ausgewählt
  hatte, landet automatisch auf der nächstgelegenen verbliebenen Stufe statt
  pauschal auf „Normal" — die gespeicherte Einstellung bleibt gültig, eine
  Migration ist nicht nötig.
- **Monospace-Schrift nur noch dort, wo sie etwas bedeutet.** Sie steht in
  der App für „maschinenlesbar" — Entity-IDs, Zeitstempel, Rohwerte — und
  verlor an Aussagekraft, solange sie auch auf Beschriftungen, Erklärtexten
  und selbst eingegebenen Anzeigenamen lag. Betroffen sind Typ-Pillen (jetzt
  Versalien statt Monospace), Tooltips, die Blätter-Zeile unter Tabellen und
  das Namensfeld in Formularen. Wo Zahlen beim Blättern nicht springen
  sollen, sorgen jetzt tabellarische Ziffern dafür, ohne den
  Terminal-Eindruck. Entity-IDs in Tooltips bleiben Monospace.

- **Der PV/Netz-Mischton liegt jetzt auf jeder Bahn, die direkt vom
  Sammelknoten kommt** — also auch auf einzelnen, nicht gruppierten
  Verbrauchern, nicht mehr nur auf Gruppen und Grundlast. Bisher hing die
  Farbe eines Geräts davon ab, ob es zufällig einer Gruppe zugeordnet war;
  eine reine Darstellungsfrage bestimmte damit, ob man ablesen konnte, wie
  grün dessen Verbrauch war. Der Quelltext hatte diese Absicht schon
  beschrieben, aber nur für Gruppen umgesetzt. Innerhalb einer Gruppe bleibt
  es beim normalen Verlaufs-Farbton, dort trägt bereits die Bahn zur Gruppe
  den Mischton; Einspeisung und Speicherladung behalten ihre eigenen
  Rollenfarben.
- **Das App-Logo in der Kopfleiste ist etwas größer** (30 statt 26 Pixel),
  es wirkte neben der Wortmarke zu zurückhaltend. Die Höhe der Kopfleiste
  bleibt unverändert.

## 0.81.2 - 2026-09-05

### Behoben

- **Das Energiedashboard hat bei jedem Aufruf alles doppelt geladen.** Die
  Alpine-Komponente trug neben ihrer eigenen `init()`-Methode zusätzlich ein
  `x-init="init()"` — Alpine ruft eine vorhandene `init()` aber bereits von
  sich aus auf. Dadurch liefen zwei vollständige Datenabfragen UND zwei
  Tageslastprofil-Abfragen parallel, und der zweite Durchlauf verwarf
  nebenbei das Diagramm, das der erste gerade erst aufgebaut hatte. Auf
  schwächerer Hardware war das schlicht die doppelte Wartezeit.
- **Der Energiefluss war auf dem Smartphone unbrauchbar, sobald mehr als
  drei, vier Verbraucher zugeordnet waren.** In der vertikalen Darstellung
  teilen sich alle Knoten einer Ebene die Bildschirmbreite; der feste
  Knotenabstand fraß sie bei sieben Senken vollständig auf (sechs Lücken à
  36 px gegen 225 px nutzbare Breite). Die Balken fielen dadurch auf 0–4 px
  zusammen — mehrere Knoten waren also weder sichtbar noch antippbar — und
  die Namen lagen übereinander. Der Abstand richtet sich jetzt nach der
  tatsächlich verfügbaren Breite, sodass den Balken immer derselbe Anteil
  bleibt, egal wie viele Geräte zugeordnet sind.
- **Der Anteilswert im Diagramm-Tooltip fehlte je nach Trefferfläche.** Fuhr
  man über eine Flussbahn, stand dort „(19 % von Haus)"; fuhr man über den
  Knoten daneben, nur die kWh-Zahl — dieselbe Frage, zwei verschiedene
  Antworten. Beide nutzen jetzt dieselbe Regel. Ein rechnerisch auf 100 %
  gerundeter Anteil wird dabei nicht mehr ausgegeben: er sagt nichts aus und
  liest sich fälschlich so, als hätte eine Gruppe nur dieses eine Gerät.

### Geändert

- **Die Trend-Verläufe hinter den Ringen werden erst beim Öffnen geladen.**
  Wirkungsgrad, Autarkie, Eigenverbrauch und Speicher-Ladezustand wurden
  bisher bei jedem Seitenaufruf über drei Kalenderjahre mitberechnet,
  obwohl man sie erst nach einem Klick auf einen der Ringe zu sehen bekommt
  — gemessen rund drei Viertel der Rechenzeit einer Datenabfrage. Sie hängen
  außerdem gar nicht am gewählten Zeitraum, wurden bei jedem Umschalten
  zwischen Stunde/Tag/Monat/Jahr also doppelt umsonst neu ermittelt. Der
  Zeitraum-Wechsel ist dadurch je nach Ansicht 27 bis 70 Prozent schneller.
  Nebeneffekt: der Speicher-Trend hängt nicht mehr davon ab, ob im gerade
  angezeigten Zeitraum Ladezustands-Werte vorlagen, sondern nur noch davon,
  ob überhaupt ein Ladezustands-Sensor zugeordnet ist.
- **Gleiche Abfragen laufen innerhalb eines Aufrufs nur noch einmal.**
  Mehrere Bausteine fragten dieselbe Entität für denselben Zeitraum
  unabhängig voneinander ab; von 76 Abfragen je Berechnung waren 23 reine
  Wiederholungen. Der bestehende Lese-Cache half dagegen nicht, weil er nur
  das erneute Einlesen der Dateien spart, nicht die Auswertung darüber.
- **Der Energiefluss kreuzt sich nicht mehr.** Einspeisung, Grundlast,
  Speicherladung und ungruppierte Geräte landeten bisher gemeinsam in der
  letzten Diagramm-Ebene, obwohl sie nur einen Schritt vom Sammelknoten
  entfernt sind — ihre Bänder mussten dafür quer durch die Gruppen-Ebene
  laufen. Jetzt steht jeder Knoten eine Ebene hinter seiner Quelle; die
  Bahnen sind dadurch spürbar kürzer und überschneiden sich nicht mehr.
- **Eine Verbrauchergruppe mit nur einem Gerät bekommt keinen eigenen
  Knoten mehr.** Sie war keine Gruppierung, sondern eine Umbenennung: der
  Wert floss unverändert durch einen Zwischenknoten und kostete eine ganze
  Spalte Breite für ein flaches Band ohne Aussage. Solche Geräte hängen
  jetzt direkt am Sammelknoten; die Gruppe bleibt in der Konfiguration
  bestehen und wirkt wieder, sobald ein zweites Gerät dazukommt.
- **Auf dem Smartphone stehen die Knotennamen jetzt versetzt in zwei
  Reihen.** Was sich danach immer noch überlagern würde, wird weggelassen
  statt übereinandergedruckt — diese Knoten bleiben antippbar und zeigen
  Name, Wert und Anteil im Tooltip, ihre Farbe erklärt die neue Legende.

### Neu

- **Farblegende unter dem Energiefluss.** Erklärt Erzeugung, Netzbezug,
  Speicher-Ladung und -Entladung sowie Einspeisung — und vor allem den
  Mischton der Verbrauchsbahnen, der ohne Erklärung am schwersten zu deuten
  war: er zeigt an, welcher Anteil des Verbrauchs aus eigener Erzeugung kam,
  und die Legende benennt diesen Prozentwert. Aufgeführt wird nur, was im
  aktuellen Diagramm auch vorkommt.

## 0.81.1 - 2026-09-04

### Behoben

- **„← zurück zum Energiedashboard"-Link fehlte auf der Entitätsseite unter
  Home-Assistant-Ingress**, wenn man aus der Energiedashboard-Kachel in der
  HA-Sidebar zum Chart einer Entität gesprungen ist. Der bisherige,
  referrer-basierte Link (`dynamic-back-link.js`) blieb dort unsichtbar —
  `document.referrer` ist unter dem Ingress-Iframe offenbar nicht
  zuverlässig gesetzt. Ein zusätzlicher, serverseitig berechneter Link
  erscheint jetzt unabhängig davon, sobald die Entität einer
  Energiedashboard-Rolle zugeordnet ist, mit demselben Zeitraum wie die
  aktuelle Seite.

### Sonstiges

- **Lizenz auf MIT umgestellt** (vorher Apache License 2.0) — passender für
  ein Ein-Personen-Projekt ohne eigenes Patentportfolio, jetzt konsistent
  mit der Lizenz des übergeordneten `HA-Apps`-Repositorys. Die dafür nicht
  mehr passende `NOTICE`-Datei (Apache-2.0-spezifisches Konzept) wurde
  entfernt, `THIRD_PARTY_LICENSES.md` entsprechend korrigiert. Die
  eigenständig veröffentlichte HA-Zeitarchiv-Integration ist davon nicht
  betroffen und bleibt bei Apache-2.0.

## 0.81.0 - 2026-09-04

### Neu

- **Energiedashboard-KPI-Kacheln verlinken auf den Entitäts-Chart.**
  Erzeugung, Verbrauch, Netzbezug, Speicher und Einspeisung führen jetzt zum
  Chart der jeweils zugrundeliegenden Entität, mit dem im Energiedashboard
  gerade gewählten Zeitraum übernommen. Bei mehreren möglichen
  Ziel-Entitäten (mehrere Erzeuger/Verbraucher, oder ein Speicher mit
  getrennter Lade-/Entlade-Entität) öffnet ein kompaktes Auswahlfenster
  statt eines uneindeutigen Links. Der Rücksprung („← zurück zum
  Energiedashboard“ auf der Entitätsseite, ebenso aus dem Energiebericht)
  zeigt danach wieder genau den vorher gewählten Zeitraum — Energiedashboard
  spiegelt ihn dafür jetzt in seine eigene URL, statt ihn nur clientseitig
  zu halten.
- **CO₂-/Kosten-Bilanz mit Erfolgs-Hervorhebung.** Der CO₂-Dialog zeigt
  jetzt zusätzlich eine „Bilanz"-Kachel (Ausstoß − Vermieden); steht sie
  im Plus (mehr vermieden als verursacht), wird das mit Stern, sanftem
  Grün-Verlauf und kurzem Erfolgstext hervorgehoben statt nur als Zahl
  gezeigt — ebenso der Kosten-Saldo im Kostenanalyse-Dialog. Der
  CO₂-Chip in der Kopfzeile färbt sich bei positiver Bilanz zusätzlich
  grün. Dieselbe Bilanz erscheint jetzt auch im gedruckten Energiebericht.
  Der dezente Eck-Farbverlauf der Energiefluss-Karte gilt jetzt auch für
  die drei übrigen Dashboard-Karten (Autarkie & Speicher, Verbraucheranteile,
  Tageslastprofil), je mit der eigenen Rollenfarbe.
- **Dashboard-Übersicht: Standard-Dashboard und Startseite auf einen
  Blick.** Das Standard-Dashboard trägt jetzt denselben farbigen
  Kopfstreifen wie die Energiedashboard-Kachel (in den App-eigenen statt
  den Energie-Rollenfarben). Steht **Einstellungen → Darstellung →
  Startseite** auf Energiedashboard, zeigt dessen Kachel zusätzlich ein
  kleines Haus-Symbol.

### Behoben

- **Abweichungs-Tooltip in Vergleichstabellen zeigte die vage Phrase „bis
  zur aktuellen Uhrzeit" statt der tatsächlichen Uhrzeit** des
  Vergleichs-Cutoffs (z. B. „Vortag bis 12:16 Uhr: 10,6 kWh"), und lief in
  Dashboard-Kacheln sowie der vollen Tabellenbearbeitung in den
  überlaufenen, abgeschnittenen Bereich der jeweiligen Scroll-Container.
  Ein neues, gemeinsam genutztes Skript (`fixed-tooltip.js`) positioniert
  den Tooltip jetzt über `position:fixed`, außerhalb jeder Beschneidung.
- **„Lücken-Erkennung kann strukturell nicht zutreffen“ und „Endgültige
  Bereinigung möglich“ verlinkten auf Entitäten statt auf den
  zugehörigen Housekeeping-Bereich.**

### Dokumentation

- **Backup-Import nachdokumentiert.** Das Hochladen einer vorhandenen
  Backup-ZIP (Ziehen &amp; Ablegen oder Dateidialog unter System →
  Backup/Restore, z. B. von einer anderen Installation oder nach einem
  Geräteumzug) existierte bereits, fehlte aber in README.md und
  docs/user-guide.md.

## 0.80.4 - 2026-09-04

### Behoben

- **„Vortag"/„Vorwoche"/„Vormonat"/„Vorjahr" in Vergleichstabellen zeigten
  nur einen Teilzeitraum statt des kompletten.** Stand neben einer
  Vergleichsspalte ihre laufende Basis-Spalte (z. B. „Tag" neben „Vortag"),
  wurde die Vergleichsspalte serverseitig auf denselben Abstand vom
  Periodenanfang gekappt wie die noch laufende aktuelle Periode — „Vortag"
  zeigte dann z. B. nur 00:00 bis zur aktuellen Uhrzeit statt des ganzen
  Tages. Betroffen war der tatsächlich angezeigte Zellwert selbst, nicht
  nur ein Vergleichswert. Eine Vergleichsspalte liefert jetzt immer den
  vollständigen Kalenderzeitraum; der faire, auf den bisherigen
  Tagesverlauf gekappte Vergleich für die daneben angezeigte
  Prozentzahl wird separat berechnet (kein zweiter Datenbank-Zugriff
  nötig) und im Tooltip der Prozentzahl entsprechend erklärt.

### Verbessert

- **Keine Kompression, kein Cache-Control auf `/static/*`.** Weder
  statische Assets noch HTML-Antworten wurden komprimiert
  (`echarts.min.js`, ~1 MB, unkomprimiert ausgeliefert), und
  `/static/*`-Antworten trugen kein `Cache-Control` — bei dieser
  Multi-Page-App erzwang das bei jedem Seitenwechsel einen echten
  Roundtrip für `htmx.min.js`/`echarts.min.js`/`alpine.min.js`/`app.css`/
  jede Custom-JS-Datei. `GZipMiddleware` registriert, neue
  `_CachedStaticFiles` setzt einen langen, "immutable" Cache-Control —
  sicher, weil ausnahmslos jede `static/`-Referenz einen mtime-Cache-
  Buster trägt (neu für die drei bisher unversionierten Vendor-Skripte:
  `vendor_v`).

## 0.80.3 - 2026-09-04

### Verbessert

- **`_storage_breakdown()` (ZP-011).** "Archiv" nutzte einen vollen
  Dateisystem-Walk bei jedem Diagnose-Download statt der ohnehin schon
  inkrementell gepflegten Index-Summe. Nutzt jetzt
  `index.get_overview()["total_size_bytes"]`. "Rollup" bleibt bewusst ein
  echter Walk — der Index führt keine Rollup-Dateigrößen, nur
  Archiv-Parquet-Größen.
- **`rotate_month_file()` (ZP-006).** Baute die drei Parquet-Spalten aus
  einer materialisierten Tupel-Liste per dreifacher Listcomprehension.
  Ein Durchlauf über `iter_records()` befüllt die Spalten jetzt direkt.
- **`_read_rollup_rows()` (ZP-007).** Las Zellen einzeln
  (`.as_py()` pro Zugriff) statt vektorisiert. Nutzt jetzt `to_pylist()`
  je Spalte, analog zum bestehenden Muster in `rollup.append_completed_month`.
- **Backup-Validierung (ZP-009).** `validate_backup()` hashte beim
  internen Aufruf aus `create_backup()` jede gerade erst geschriebene
  Datei ein zweites Mal komplett neu. Neuer `verify_checksums`-Parameter
  (Default weiterhin `True` für Upload/Restore/manuellen Prüfen-Button);
  `create_backup()` ruft intern mit `False` auf. `zf.testzip()` prüft
  dabei weiterhin die (viel billigere) ZIP-eigene CRC32-Summe —
  Strukturschutz bleibt erhalten.
- **Hot-Buffer-Mehrfachlesen (ZP-012, teilweise).** Der eigentlich
  heißeste Pfad (`ingestion._event_exists()`/`_timestamp_exists()`) war
  bereits vor dieser Änderung für den Normalfall entschärft. Tatsächlich
  behoben: `cleanup.iter_raw_rows()` wird über `analyze_raw_rows_page()`
  zweimal pro Anfrage aufgerufen (Zwei-Pass-Streaming) — die zwei
  betroffenen Aufrufstellen (Rohwerte-Ansicht, "Gesamt"-Kachel-Zähler)
  teilen jetzt einen `QueryReadCache` über beide Durchläufe.
- **CSV-Importvorschau (ZP-013, teilweise).** `csv_import.preview()` las
  die komplette Datei als Liste, nur um ein 8-Zeilen-Sample anzuzeigen.
  Liest jetzt streamend — `total_lines`/`column_count` brauchen weiterhin
  einen vollständigen Durchlauf, aber nur die Sample-Zeilen bleiben im
  Speicher.
- **Tabellen-Formatierung (ZP-014, teilweise).** `_entities_table_response()`
  formatierte immer alle Felder unabhängig von den tatsächlich sichtbaren
  Spalten. Formatiert jetzt nur noch, was `visible_columns` auch zeigt.

## 0.80.2 - 2026-09-04

### Behoben

- **`StorageCoordinator` ohne Timeout** (ROADMAP.md, "Neu seit 0.76.1",
  Punkt 1). `entity()`/`entities()`/`exclusive()` warteten bei einem
  hängenden Halter unbegrenzt — ein synchroner HTTP-Request über
  `storage_locked()` (jede Entität-speichern-Route) konnte dadurch für immer
  blockieren. Neuer optionaler `timeout`-Parameter (Default weiterhin `None`
  = unbegrenzt, für Hintergrund-Jobs wie Backup/Retention/Rotation/Purge/
  Import unverändert) wirft nach Ablauf `CoordinatorBusy` (503 "Speicherzugriff
  kurzzeitig ausgelastet"), analog zu `IndexBusy`. `storage_locked()` nutzt
  jetzt standardmäßig 30s.
- **Backup-Hintergrund-Thread ohne Lebenszeichen.** Anders als der
  Wartungsplaner-Loop lief der Backup-Worker immer in einem eigenen,
  losgelösten Thread — ein Hang dort (z. B. an einem Entitäts-Lock während
  `create_source_snapshot()`) blieb komplett unbeobachtet, auch vom
  Scheduler-Heartbeat. Neue Meldung `system.backup_worker_stalled`, analog
  zu `system.storage_reconcile_stalled`.
- **Kein Schema-Schutz gegen einen künftigen Downgrade** (ROADMAP.md, "Neu
  seit 0.76.1", Punkt 3). `energiedashboard_config` trägt jetzt ein
  `schema_version`-Feld (`CONFIG_SCHEMA_VERSION` in
  `energiedashboard_routes.py`); fehlt es, gilt implizit Version 0 und die
  bestehende Migration (speicher: Dict → Liste) greift unverändert weiter.
  Liest eine künftige ältere Version eine Config mit höherer
  `schema_version`, gibt `_load_config()` einen sicheren leeren Stand
  zurück statt zu raten oder zu crashen, und speichert dabei nichts
  zurück — die eigentlichen neueren Daten bleiben in der DB erhalten. Neue
  Meldung `energiedashboard.config_from_newer_version` erklärt den Zustand.
  Der bereits ausgelieferte 0.75.0-Fall selbst bleibt unheilbar (die alte
  Version kennt dieses Feld nicht).
- **`_security_headers`/`_request_logging` als `BaseHTTPMiddleware`**
  (ROADMAP.md, "Neu seit 0.76.1", Punkt 2). Starlettes `BaseHTTPMiddleware`
  führt Routen in einem zweiten, über einen Memory-Stream verbundenen
  `anyio`-Task aus — ein Client-Abbruch mitten im Antwort-Versand erzeugte
  dadurch `CancelledError`/`WouldBlock`-Tracebacks. Beide Handler sind
  jetzt reine ASGI-Middleware-Klassen (`RequestLoggingMiddleware`/
  `SecurityHeadersMiddleware`, über `app.add_middleware()`) — kein zweiter
  Task mehr. `request.state.request_id` bleibt für `api_routes.py`
  erhalten. Neue `tests/test_http_middleware.py` charakterisiert das
  Verhalten (Security-Header, `X-Request-ID`, Access-Log-Korrelation) vor
  und nach dem Umbau.

## 0.80.1 - 2026-09-04

### Behoben

- **Falsche "vs. Vorperiode"-Prozentzahl beim Navigieren in vergangene
  Tage/Wochen/Monate/Jahre im Energiedashboard.** Der Vergleichswert kam aus
  einem rollierenden, an "jetzt" verankerten Zeitfenster statt aus der
  tatsächlich angezeigten Kalenderperiode — konnte z. B. ein "+X %" zeigen,
  obwohl der angezeigte kWh-Wert gegenüber dem Vortag gesunken war. Betraf
  alle KPI-Kacheln sowie den Energiebericht. Die rollierende Berechnung wird
  jetzt nur noch für die aktuell noch laufende Periode verwendet (dort
  nötig, damit "heute bis 8 Uhr" nicht unfair gegen "gestern komplett"
  verglichen wird); für abgeschlossene Perioden zählt jetzt derselbe
  kalendarische Zeitraum wie der angezeigte Wert.

## 0.80.0 - 2026-09-03

### Neu

- **Startseite wählbar (Übersicht/Energiedashboard).** Neue Einstellung unter
  **Einstellungen → Darstellung** legt fest, was beim Öffnen von Zeitarchiv
  über die HA-Sidebar erscheint. Die Übersichtsseite selbst ist dafür jetzt
  unter einer eigenen Adresse erreichbar (`/uebersicht`) statt fest unter
  `/` — der „Übersicht"-Eintrag in der Kopfzeile führt dadurch unabhängig
  von der gewählten Startseite immer dorthin.
- **Housekeeping → Konfiguration.** Neuer Abschnitt listet Entitäten, deren
  Lücken-Erkennung strukturell nie zutreffen kann, weil die gewählte
  Auflösung oder der aktive Wertänderungsfilter selbst schon einen
  größeren Mindestabstand zwischen gespeicherten Werten erzwingt — bislang
  nur über die Glocke als Sammelzahl sichtbar, jetzt mit Auflösung, aktueller
  und empfohlener Lücken-Erkennung je betroffener Entität. Derselbe Guard,
  der die Einstellung beim Ändern automatisch anhebt, erkannte bisher nur
  den Wertänderungsfilter als Ursache — die Auflösung selbst (die genauso
  einen Mindestabstand zwischen Werten erzwingt) blieb unentdeckt.
- Selbstheilungs-Heartbeat für den Speicherindex-Hintergrundabgleich
  (analog zum Wartungsplaner seit 0.76.0): bleibt der Abgleich länger als
  5 Minuten ohne Fortschritt hängen, erscheint eine Meldung, statt
  unbemerkt zu blockieren.

### Geändert

- Entitätenliste und -übersicht lesen `deleted_count` jetzt aus einer
  gepflegten Spalte statt sie bei jedem Aufruf neu über die komplette
  Löschmarkierungs-Tabelle zu aggregieren — bei 1,5 Mio. Markierungen
  spart das ~75-78 ms pro Seitenaufruf/Tastendruck im Such-/Filterfeld.
- In Housekeeping steht „Inaktive Entitäten" jetzt vor „Duplikate".

### Behoben

- Drucken-Button im Energiebericht zeigte in manchen Schriftarten eine
  leere Box statt eines Drucker-Symbols (schlecht unterstütztes
  Unicode-Zeichen) — jetzt ein eingebettetes SVG-Icon.

## 0.79.1 - 2026-09-03

### Geändert

- Hinweistext zur Startseiten-Einstellung ergänzt: Zeitarchiv lässt sich
  auch per Klick auf „Zeitarchiv" öffnen, nicht nur über die HA-Sidebar.

### Behoben

- **Kosten-Festpreise (Netzbezug/Einspeisung) und CO2-Faktor:** Ein
  geänderter fester Preis wurde beim Klick auf „Übernehmen" im Popup nicht
  auf der Kachel sichtbar — der Anzeigewert blieb auf dem zuletzt
  geladenen Stand hängen, obwohl der neue Wert korrekt in die verborgenen
  Formularfelder übernommen wurde. Betraf Netzbezug-Preis,
  Einspeisevergütung und die CO2-Intensität gleichermaßen.
- Platzhaltertext „z. B. …" in den festen Preis-/Kapazitätsfeldern entfernt
  — konnte im leeren Zustand wie ein bereits eingetragener Wert wirken.

## 0.79.0 - 2026-09-03

### Neu

- **Energiebericht im Energiedashboard.** Ein neues Symbol neben der
  Zeitraum-Navigation (Monat/Jahr) öffnet einen druckoptimierten Bericht für
  den gewählten Zeitraum: Kennzahlen samt Vorjahres-/Vormonatsvergleich,
  Kosten- und CO₂-Bilanz (inklusive CO₂-Vergleich als Autofahrt-Strecke),
  Verbraucheranteile mit Kosten je Verbraucher, bei Jahresberichten
  zusätzlich Monatsverlauf und alle Auffälligkeiten des Jahres. Der Button
  „Drucken / Als PDF speichern" ruft nur den Druckdialog des Browsers auf —
  kein neues Dateiformat, kein Versand, rein lokal.

## 0.78.0 - 2026-09-03

### Neu

- **Rückkopplung zur Home-Assistant-Integration.** Neuer Endpunkt
  `GET /api/notices` liefert die aktuellen Meldungen für die Integration —
  Grundlage für Home-Assistant-Repairs und automatisierbare
  `binary_sensor`-Entities bei kritischen Zuständen (Backup/Aufbewahrung/
  Import fehlgeschlagen, lange inaktive Entitäten).
- Die Verbindungs-Einstellungen zeigen jetzt die verbundene
  Integrationsversion, wann sie zuletzt gesehen wurde, sowie einen Hinweis
  bei veralteter oder bei neu verfügbarer Integrationsversion (getrennt
  nach Bugfix/Funktionsupdate).
- Neue Meldung für knappen Speicherplatz auf dem Host-Dateisystem (nicht zu
  verwechseln mit Zeitarchivs eigenem internen Speicherverbrauch) —
  zweistufig (Warnung ab 10 % frei, kritisch ab 5 % frei). Housekeeping →
  Speicherplatz zeigt den aktuellen Füllstand jetzt immer als Kachel mit
  Auslastungsbalken an.

### Geändert

- Neue Design-Variable `--warning` für alle drei Farbschemata (hell/dunkel)
  ergänzt — echtes Gelb/Amber statt einer zweckentfremdeten Akzentfarbe für
  Hinweise, die kein echtes Problem sind.

## 0.77.0 - 2026-09-03

### Verbesserung

- **Rollenzuordnung im Energiedashboard als Kacheln mit Konfig-Popups.**
  Statt eines einzigen langen Formulars zeigt „Rollen bearbeiten" jetzt für
  jede Rolle (Netzbezug, Einspeisung, Erzeuger, Speicher, Verbraucher,
  Kosten, Prognose, CO₂) eine eigene Kachel — Klick öffnet ein Popup mit den
  zugehörigen Feldern, farblich passend zur Kachel umrahmt. Änderungen
  gelten dort erst nach **„Übernehmen"**, nicht mehr sofort — ein
  versehentlich geöffnetes Popup lässt sich wieder schließen, ohne etwas zu
  verändern.
- Entitäts-Auswahlfelder zeigen nur noch Entitäten mit passender Einheit
  bzw. Zähler-Typ für die jeweilige Rolle (z. B. nur kWh-Zähler für
  Netzbezug, keine Schalter-Entitäten).
- Speicher-Kacheln zeigen die aufgelöste Kapazität direkt in kWh — auch bei
  Zuordnung über eine Entität statt eines festen Werts (Wh wird automatisch
  umgerechnet), mit dem Entitätsnamen als zweite Zeile.
- Speicher-KPI-Kachel und aktueller Ladezustand zeigen bei mehreren
  Speichern eine Aufschlüsselung je Speicher im Tooltip, analog zur
  bestehenden Erzeugung-Aufschlüsselung.
- Feldhinweise in der Rollenzuordnung vereinheitlicht: jeder Hinweis sitzt
  jetzt direkt unter seinem Feld statt in einer separaten Legende oder über
  dem Feld.
- Bestätigungsdialoge (z. B. beim Entfernen eines Erzeugers) nutzen jetzt
  ein natives `<dialog>` und liegen dadurch zuverlässig über bereits
  offenen Konfig-Popups statt dahinter.

### Behoben

- **Rollen speichern konnte fehlschlagen.** Beim Öffnen und Schließen eines
  Konfig-Popups verschwanden dessen Felder anschließend wieder aus der
  Seite (technisch bedingt durch die Popup-Neuinitialisierung) und wurden
  beim Klick auf „Speichern" nicht mitgesendet — im ungünstigsten Fall
  bereits ohne gültigen Netzbezug, wodurch das Speichern komplett verweigert
  wurde, in anderen Fällen wurden Kosten-/Prognose-/CO₂-Zuordnungen beim
  Speichern still verworfen.
- Konfig-Popups öffneten sich zeitweise nicht mehr mittig im Fenster
  (verursacht durch die Akzentfarben-Umrandung), und die Seite konnte beim
  Öffnen eines Popups ungewollt etwas verschieben.

## 0.76.2 - 2026-09-03

### Verbesserung

- **Installation und Updates über vorgebaute Images.** Bisher baute jeder
  Home-Assistant-Host das Docker-Image beim Installieren oder Aktualisieren
  selbst, minutenlang und ohne Fortschrittsanzeige („Wird installiert
  (0 %)"). Jetzt liefert ein GitHub-Workflow fertige Images für `amd64` und
  `aarch64` auf `ghcr.io`, der Supervisor lädt sie nur noch herunter und
  zeigt dabei den echten Fortschritt an.
- Der Add-on-Store verlinkt jetzt auf die Projektseite (das `url`-Feld in der
  `config.yaml` fehlte bisher). In den READMEs gibt es Buttons für My Home
  Assistant, die das Repository eintragen bzw. Zeitarchiv direkt öffnen.

## 0.76.1 - 2026-09-03

### Behoben

- **Träge Seiten und Hänger beim Filtern der Entitätenliste.** Das
  Meldungs-Center (Glocken-Icon, seit 0.75.0) wurde bei jeder Antwort neu
  berechnet — auch bei jedem Tastendruck im Suchfeld — und aggregierte dabei
  dreimal die komplette Tabelle der Löschmarkierungen (bei 1,5 Millionen
  Einträgen ~75 ms je Durchgang). Zusätzlich nahm es zum Zählen ausstehender
  Rotationen die Sperren *aller* Entitäten; in Produktion mit laufender
  Home-Assistant-Ingestion blockierte das gegen die Schreibvorgänge und
  fühlte sich beim Tippen wie ein Hänger an. Jetzt lesen die Meldungen ohne
  diese Aggregation, und der Rotations-Zähler kommt aus dem 30-Sekunden-
  Wartungsplaner statt aus dem Seitenaufruf. Gemessen mit den Demo-Daten:
  Entitätenliste 0,31 → 0,002 s, Meldungs-Panel 0,60 → 0,003 s, Such-
  Fragment 0,39 → 0,08 s, Startseite 0,53 → 0,23 s.

### Hinweis

- Ein Downgrade von 0.76.x auf 0.75.0 ist nicht möglich: das Energiedashboard
  speichert mehrere Speicher seit 0.76.0 als Liste, die ältere Version
  startet mit dieser Konfiguration nicht mehr.

## 0.76.0 - 2026-09-03

### Neu

- **Verbraucher-Gruppen im Energiedashboard**: beliebig viele Verbraucher
  lassen sich zu frei benannten Gruppen zusammenfassen (z. B. „Mobilität",
  „Haushaltsgeräte") — im Sankey-Fluss hängt ein gruppierter Verbraucher
  zweistufig am Bus (Bus → Gruppe → Gerät), ein ungruppierter weiterhin
  direkt am Bus. Ersetzt den bisherigen einzelnen „Verbraucher"-Sammelknoten
  für alle Geräte, der bei sehr unterschiedlichen Größenordnungen unruhige,
  sich kreuzende Bänder erzeugte. Gruppen lassen sich direkt beim Zuordnen
  eines Verbrauchers anlegen oder über einen eigenen „Gruppen"-Button
  verwalten (umbenennen, löschen).
- **Mehrere Speicher im Energiedashboard**: Speicher-Rollen (Laden/Entladen/
  Ladezustand) lassen sich jetzt beliebig oft statt nur einmal zuordnen.
  Werte über mehrere Speicher hinweg werden addiert, der Ladezustand
  kapazitätsgewichtet gemittelt (ein leerer und ein voller Speicher zeigen
  dadurch nicht fälschlich „50 %"). Bestehende Konfigurationen mit einem
  einzelnen Speicher werden automatisch migriert.
- **Auffälligkeiten-Erkennung im Energiedashboard**: Verbraucher oder
  Gruppen, die deutlich über ihrem Schnitt der letzten drei Vergleichs-
  perioden liegen, werden im Sankey farblich markiert und im „Status"-Popup
  aufgelistet. Schwelle (25 %/50 %/100 % über dem Schnitt, Standard 50 %)
  im Rollen-Formular unter „Allgemein" einstellbar oder ganz abschaltbar.
- **Docker-Healthcheck**: Home Assistant Supervisor kann jetzt erkennen,
  wenn die App nicht mehr antwortet (z. B. bei einem internen Locking-
  Fehler, siehe „Behoben" unten).
- **2 neue System-Meldungen**: „Wartungsplaner reagiert nicht" (wenn seit
  über 5 Minuten kein Durchlauf des Hintergrund-Wartungsplaners
  abgeschlossen wurde) und „Kurzzeitige Datenbank-Überlastung erkannt"
  (wenn ein Datenbankzugriff wegen interner Auslastung abgebrochen und
  automatisch wiederholt werden musste).

### Verbesserung

- Der Tooltip auf einer Sankey-Verbindung zeigt den Prozentanteil jetzt an
  der tatsächlich aufschlüsselnden Seite (Quelle oder Ziel — je nachdem, wo
  mehrere Linien zusammenlaufen), nicht mehr immer am Ziel.

### Behoben

- Ein interner Locking-Fehler beim Ändern des Zähler-/Wertetyps einer
  Entität (z. B. wenn eine Integration den `state_class` einer Entität
  nachträglich ändert) konnte die App vollständig einfrieren, weil ein
  Hintergrund-Thread endlos auf ein bereits von ihm selbst gehaltenes Lock
  wartete. Datenbank-Zugriffe scheitern jetzt nach spätestens 8 Sekunden
  mit einer klaren Meldung statt unbegrenzt zu blockieren; der Fehler
  behebt sich dadurch von selbst.

## 0.75.0 - 2026-09-02

### Neu

- **Housekeeping-Bereich** (neuer Menüpunkt unter System, unterhalb Statistik):
  sammelt an einer Stelle, was sonst leicht übersehen wird — erkannte
  Duplikate (letzte 30 Tage), inaktive Entitäten (Schwellwert von 1 bis 30
  Tagen wählbar) und ungenutzte Charts/Tabellen (in keinem Dashboard
  eingebunden). Außerdem ziehen die bisher unter Einstellungen verstreuten
  Wartungsbereiche hierher um: Speicherplatz (Indexkonsistenz-Prüfung,
  endgültige Bereinigung markierter Datensätze), Aufbewahrung (inkl. der
  bisher auf der Statistik-Seite gezeigten Fällig/Freigebbar-Übersicht) und
  Rotation.
- **Rotierende Praxis-Tipps** im Meldungs-Center: 30 kurze Tipps zu Funktionen
  der App, wechseln täglich. Über Einstellungen → Meldungen komplett
  abschaltbar oder in einem Dialog mit allen Tipps samt Status einsehbar; der
  gerade aktuelle Tipp lässt sich für den Rest des Tages ausblenden, ohne die
  Rotation zu unterbrechen.
- **9 neue System-Meldungen** ergänzen die bestehenden (Update verfügbar,
  Index-Optimierung, Backup-/Aufbewahrung-Fehlschlag): Speicherindex-Prüfung
  unvollständig, Index-Abweichungen gefunden, kein Backup-Zeitplan aktiv,
  Aufbewahrung konfiguriert aber nicht durchgesetzt, Import fehlgeschlagen
  oder unvollständig, endgültige Bereinigung möglich, Duplikate gefunden,
  Rotation ausstehend, inaktive Entitäten (dreistufig nach Alter: 1/3/7 Tage),
  Wertänderungsfilter im Konflikt mit einer zu kurzen Lücken-Erkennung, sowie
  ein Hinweis, solange das Tageslastprofil im Energiedashboard nach einer
  Konfigurationsänderung noch rückwirkend vervollständigt wird.
- **Standardwerte für neu erkannte Entitäten** erweitert (Einstellungen →
  Archivierung → Standards): neben Auflösung/Aufbewahrung jetzt auch
  Nachkommastellen, Wertänderungsfilter sowie Lücken-/Ausreißer-Erkennung
  voreinstellbar. Neu erkannte Entitäten aktivieren den Wertänderungsfilter
  ab sofort standardmäßig.
- Aktiviert man den Wertänderungsfilter (pro Entität oder als Standard für
  neue Entitäten), wird eine zu kurz eingestellte Lücken-Erkennung
  automatisch auf 6 Stunden angehoben — der Filter überspringt unveränderte
  Werte bis zu 6 Stunden lang, eine kürzere Schwelle hätte sonst laufend
  falsche Lücken-Meldungen erzeugt. Lässt sich danach jederzeit wieder
  manuell verkleinern.

### Verbesserung

- Die Kennzahlen-Tabelle „Bestand und Fälligkeit nach Aufbewahrungsfrist"
  folgt jetzt wie die übrigen Tabellen dem App-Standard: Sortierung per Klick
  auf die Spaltenüberschrift, Seitennavigation ab mehr als 10 Zeilen.

### Behoben

- Die Bereinigungs-Vorschau („Endgültige Bereinigung") konnte bis zu einer
  Stunde veraltet bleiben, nachdem irgendwo Datensätze zur Löschung markiert
  wurden — aktualisiert sich jetzt binnen rund 30 Sekunden.
- Stummschalten oder Zurückholen einer Meldung im Glocken-Menü aktualisierte
  die „Meldungen"-Sektion in den Einstellungen nicht automatisch (und
  umgekehrt) — beide Ansichten zeigten bis zum manuellen Neuladen
  unterschiedliche Stände.
- Der Tooltip des Stummschalten-Buttons im Meldungs-Center wurde am rechten
  Rand des Panels abgeschnitten.
- Sprungmarken auf Seiten mit seitlicher Navigation (Einstellungen,
  Housekeeping) — etwa aus dem Meldungen-Panel — landeten mit der
  Abschnittsüberschrift teilweise hinter der Kopfzeile.

## 0.74.0 - 2026-09-02

### Verbesserung

- **Smartphone-Ansicht** (alle Punkte greifen nur auf schmalen Bildschirmen,
  die Desktop-Darstellung bleibt unverändert):
  - Vergleichstabellen mit der Option „Spalten gleichmäßig" zeigen auf dem
    Handy wieder lesbare Werte: statt alle Spalten auf 15 px zu quetschen,
    behalten sie ihre Inhaltsbreite und scrollen horizontal — in der
    Tabellenansicht wie in der Dashboard-Kachel.
  - Das Meldungen-Panel (Glocke) öffnet sich innerhalb des Bildschirms statt
    links herauszuragen.
  - Energiedashboard: Titel bricht nicht mehr Buchstabe für Buchstabe um; der
    Datenqualität-Chip zeigt nur noch das Symbol (Text als Tooltip), die
    CO2-/Kosten-Badges stehen in eigener Zeile. Zeitraum-Auswahl und
    Perioden-Navigation sind zentriert. Der Verbraucheranteile-Donut ist
    zentriert und so groß wie der Speichernutzungs-Donut in der Statistik;
    der Sankey wird vertikal gezeichnet, mit Namen über den Quellen und unter
    den Verbrauchern statt überlappend neben den Knoten.
  - Statistik: Speichernutzungs-Donut mittig über der Tabelle.
  - Protokoll-Seite: die Karte „Protokollierung" ist einklappbar und startet
    zugeklappt, damit das Log direkt sichtbar ist.
- Übersichten Charts und Tabellen: „★ Favoriten zuerst" steht jetzt direkt
  neben der Suche vor der Sortierung, die Beschriftung „Sortierung" entfällt.

### Behoben

- Der Verbraucheranteile-Donut im Energiedashboard blieb winzig, wenn die
  Kachel beim ersten Zeichnen noch ausgeblendet war (jetzt größenüberwacht
  wie Heatmap und Speichernutzungs-Donut).
- Die mobile Sankey-Erkennung nutzte die Breite des sichtbaren Viewports, die
  bei überbreiter Seite mitwächst; jetzt dieselbe Media-Query wie das CSS.

## 0.73.0 - 2026-09-02

### Neu

- **App-eigener Anzeigename** je Entität (bis 40 Zeichen, unabhängig von
  Home Assistants eigenem `friendly_name`) — ein Tag-Symbol markiert ihn
  überall in der Oberfläche, wo er aktiv ist.
- **Meldungen-Center** (Glocke in der Kopfzeile): Systemmeldungen wie eine
  empfohlene Index-Optimierung, fehlgeschlagene Backup-/Aufbewahrungsläufe
  oder ein verfügbares Update lassen sich für 1 Stunde, 1 Tag, 7 Tage,
  30 Tage oder dauerhaft stummschalten. Fehlermeldungen bleiben immer
  sichtbar.
- **Versionsprüfung**: einmal täglich im Hintergrund gegen das öffentliche
  Repository, zeigt unter „Über Zeitarchiv" einen Hinweis, sobald eine
  neuere Version verfügbar ist.
- **Tageslastprofil** (Energiedashboard) zeigt bei Monat/Jahr jetzt den nach
  Wochentag gemittelten Verbrauch (Mo–So) statt weiterhin nur der letzten
  7 Kalendertage — sichtbar wird, an welchen Wochentagen typischerweise mehr
  verbraucht wird. Zähler-Rollen bekommen dafür zusätzlich eine feinere,
  stündliche Verdichtung, die auch rückwirkend für bereits archivierte
  Monate nachgebaut wird.
- Neuer Abschnitt **Hintergrundprozesse** unter Einstellungen → Diagnose:
  letzter Lauf und Status jeder Wartungsplaner-Aufgabe, bisher nur in den
  Server-Logs sichtbar.
- Dashboard-Kacheln aktualisieren sich automatisch alle 60 Sekunden, solange
  die Seite sichtbar ist.

### Verbesserung

- Fehlgeschlagene Backup-/Aufbewahrungs-Jobs zeigen den Fehlergrund jetzt in
  einem Popup statt in einem systemeigenen Tooltip; die Zeile selbst ist
  dafür klickbar.
- Irreführender Hinweistext zur externen Backup-Sicherung korrigiert.
- Mehrfache Abfragen innerhalb eines Energiedashboard-Seitenaufrufs teilen
  sich jetzt einen gemeinsamen Lesecache statt sich überlappende
  Rohdaten-Dateien wiederholt einzeln einzulesen.

### Dokumentation

- Benutzerhandbuch ergänzt um App-eigenen Anzeigenamen, Meldungen-Center,
  Versionsprüfung, Hintergrundprozesse-Übersicht und das erweiterte
  Tageslastprofil; veralteter Verweis auf eine eigene
  „Protokollierung"-Einstellungssektion entfernt (liegt jetzt direkt auf der
  Protokoll-Seite).

## 0.72.0 - 2026-09-01

### Neu

- Die Logansicht kann zwischen dem lokalen Live-Puffer und der umfassenderen
  Supervisor-Historie wechseln. Lokale Meldungen aktualisieren sich ohne
  Supervisor-Aufruf und ohne selbst neue erfolgreiche Polling-Logs zu
  erzeugen.
- HTTP-Anfragen und Ingest-Batches erhalten eine korrelierbare Request-ID;
  wichtige Betriebsereignisse verwenden stabile `event=`-Codes sowie
  Laufzeiten und Ergebniszähler.
- Ingest-Recovery meldet offene beziehungsweise überalterte Claims,
  wiederhergestellte Events, betroffene Entitäten und Ledger-Bereinigungen.

### Verbesserung

- Zentrale Redaction entfernt Bearer-Token und benannte Secrets nun auch aus
  JSON-Ausgaben sowie aus Uvicorn-, FastAPI- und anderen Fremdloggern, bevor
  sie in der Supervisor-Ausgabe landen.
- Langsame HTTP-Anfragen und auffällige Ingest-Batches werden unabhängig vom
  normalen Access-Log sichtbar; wiederkehrende Warnungen sind zeitlich
  gedrosselt und weisen auf unterdrückte Wiederholungen hin.
- Logzeitstempel verwenden ISO 8601 inklusive Millisekunden und lokaler
  Zeitzone. Backup-, Retention-, Speicherabgleich- und Indexwartungslogs
  enthalten konsistente Event-Codes, Job-IDs und Laufzeiten.
- Der einmalige Write-Capture wird spätestens nach 60 Minuten auch ohne
  weiteren Seitenaufruf automatisch gelöscht. Der Download ist ausdrücklich
  nicht cachebar; der Entity-Trace zeigt zusätzlich das finale
  Ingest-Ergebnis und eine gekürzte Event-ID.

### Dokumentation

- Neue Betriebsdokumentation zu Logquellen, Level-Semantik, Redaction,
  Request-Korrelation, Ingest-Observability und sicherem Diagnoseeinsatz.
- Benutzerhandbuch, Ingest-, Sicherheits- und Testdokumentation wurden an das
  neue Verhalten angepasst.

## 0.71.0 - 2026-09-01

### Neu

- **Energiedashboard**: neue, eigenständige Sankey-Energiefluss-Seite
  (aktivierbar über eine Kachel auf der Dashboard-Übersicht) mit
  Stunde-/Tag-/Monat-/Jahr-Navigation. Rollen-Setup für Netzbezug,
  Einspeisung, beliebig viele Erzeuger, einen Speicher und Verbraucher.
  KPI-Kacheln sowie Autarkie-, Eigenverbrauchs-, Speicher-SOC- und
  Wirkungsgrad-Ringe mit anklickbarem Monatstrend über die letzten drei
  Jahre; Kosten- und CO₂-Bilanz (mit optionalem Festpreis-Fallback ohne
  passende Entität), PV-Ertragsprognose, Datenqualitäts-Check
  (Bilanzprüfung, veraltete Werte) und ein Tageslastprofil der letzten
  7 Tage.
- Demo-Daten-Generator: 13 neue Entitäten für ein Balkonkraftwerk mit
  2-kWh-Speicher (PV-Leistung, Lade-/Entladeleistung, SoC, Speicherstand,
  Ertrags-/Lade-/Entlade-Zähler mit Tages-Reset-Variante, Online-Status)
  sowie eine Netz-CO2-Intensität und eine PV-Ertragsprognose für die
  Dachanlage — mindert, wie ein reales Zweitsystem, den simulierten
  Netzbezug unabhängig von der bestehenden Dachanlage. Neue eigenständige
  Aktion `--clear {values,entities}` zum gezielten Löschen aller
  Demo-Entitäten (Werte oder komplett inkl. Konfiguration).

### Verbesserung

- „Zurück"-Links in Chart-, Dashboard-, Tabellen- und
  Report-Detailansichten nennen jetzt das Ziel (z. B. „zurück zu
  Charts") statt eines generischen „Zurück".

### Dokumentation

- Benutzerhandbuch und README beschreiben das neue Energiedashboard.

## 0.70.0 - 2026-08-31

### Neu

- Zeilen-Menü "Optionen" für Vergleichstabellen: % Anteil an der Summe des
  Abschnitts, Zeile bei 0/keinem Wert automatisch ausblenden, sowie ein
  eigener Summenzeilen-Typ (Summe/Durchschnitt seit der letzten Trennlinie,
  aktualisiert sich automatisch).
- Farbskala je Spalte färbt Entität-/Gruppen-Zeilen relativ zu den anderen
  Zeilen desselben Abschnitts ein; Formel- und Summenzeilen bleiben davon
  unberührt.
- Mehrstufige Kopfzeile: Spalten mit gleicher Gruppen-Beschriftung (z. B.
  "2025" über mehreren Monatsspalten) bekommen automatisch eine
  übergreifende Kopfzeile.
- Spalten und Zeilen lassen sich einzeln duplizieren.
- CSV-Export für Vergleichstabellen.
- Entity-Link in der HA-Import-Trefferliste, wie in der Entitätenliste.
- "Gleicher Zeitpunkt"-Vergleich: eine vergangene Vergleichsspalte (Vortag,
  Vormonat, Vorjahr …) wird automatisch auf denselben, bislang verstrichenen
  Zeitanteil gekappt, wenn eine Spalte desselben Zeitraum-Typs mit Versatz 0
  danebensteht — ein noch laufender Tag vergleicht sich so fair gegen
  "Vortag bis zur aktuellen Uhrzeit" statt gegen den ganzen Vortag.
- Erste Spalte und Kopfzeile lassen sich beim Scrollen fixieren
  ("Erste Spalte fixieren", "Header fixieren").
- Spaltenbreiten (inkl. Beschriftungsspalte) lassen sich per Ziehgriff am
  rechten Zellrand anpassen und werden gespeichert; ohne manuelle Breite
  richtet sich eine Spalte weiterhin nach ihrem Inhalt.
- Neue Layout-Optionen: Ausrichtung von Kopfzeile und Werte-Zellen
  (linksbündig/zentriert/rechtsbündig) sowie "Spalten gleichmäßig" für
  gleich breite Werte-Spalten, unabhängig von der Beschriftungsspalte.

### Verbesserung

- Die bisherigen Einzel-Chips einer Zeile (Fett, Überschrift zeigen,
  Hervorheben, % Anteil, Bei 0 ausblenden) sind in ein gemeinsames
  "Optionen"-Menü gewandert; der Menü-Button hebt sich hervor, sobald eine
  der enthaltenen Optionen aktiv ist.
- Alle Tooltips der Vergleichstabellen-Ansicht folgen jetzt einheitlich dem
  App-weiten Tooltip-Standard statt der nativen Browser-Tooltips.
- Spaltenüberschriften sind standardmäßig zentriert bzw. über die neue
  Ausrichtungs-Option konfigurierbar.

### Fehlerbehebung

- Bei fixierter Kopfzeile UND fixierter erster Spalte blieb die Eck-Zelle
  (Kopfzeile × Beschriftungsspalte) in Safari beim Scrollen nicht stehen —
  `position:sticky` auf `<thead>`/`<tr>` wird dort nicht zuverlässig
  unterstützt. Jetzt `position:sticky` auf jeder Kopfzelle einzeln, mit
  gemessenem Versatz für eine zweite (Gruppen-)Kopfzeile.
- "Header hervorheben" zusammen mit "Header fixieren" ergab einen weißen,
  textlosen Header (beide CSS-Regeln hatten dieselbe Spezifität, die
  spätere weiße Sticky-Hintergrundfarbe gewann).
- Dashboard-Kacheln von Vergleichstabellen kürzten Zeilen/Spalten auf eine
  von der Kachelgröße abhängige Obergrenze mit "+N weitere Zeile"-Hinweis,
  obwohl die Kachel ohnehin einen eigenen Scrollbalken hat — zeigt jetzt
  immer alle Zeilen/Spalten.

### Dokumentation

- Benutzerhandbuch und Frontend-Architektur beschreiben die neuen
  Vergleichstabellen-Optionen, den "Gleicher Zeitpunkt"-Vergleich sowie die
  Sticky-Header- und Gleichmäßig-Spalten-Lösung.

## 0.69.0 - 2026-08-31

### Neu

- Geöffnete Charts und Vergleichstabellen zeigen, auf welchen Dashboards sie
  verwendet werden. Ein einzelnes Dashboard ist direkt verlinkt; bei mehreren
  öffnet der Zähler eine kompakte, ebenfalls verlinkte Liste.
- Die Lücken-Erkennung bietet zusätzlich Schwellen von 6 und 12 Stunden.

### Verbesserung

- Größere Vergleichstabellen laden alle benötigten Entitäten und Zeiträume in
  einer gemeinsamen Batch-Abfrage. Quelldateien werden dabei je Anfrage nur
  einmal gelesen und an den Browser gehen nur die benötigten Aggregatwerte;
  Dashboard-Kacheln berechnen außerdem nur ihren sichtbaren Ausschnitt.
- Das Standard-Dashboard bleibt in der Dashboard-Übersicht immer an erster
  Stelle — unabhängig von Sortierung und dem Schalter „Favoriten zuerst“.
- Der Hilfetext zu Nachkommastellen erklärt „Automatisch“ und feste
  Stellenzahlen jetzt mit konkreten Beispielen.
- Im präzisen Dashboard-Modus werden Kacheln auf schmalen Displays zuverlässig
  einspaltig dargestellt.

### Dokumentation

- Benutzerhandbuch, Frontend-Architektur und API-Referenz beschreiben die neue
  Verwendungsanzeige, Tabellen-Batch-Abfrage und Speicheroptimierungen.

## 0.68.0 - 2026-08-31

### Neu

- Die Übersichten von Dashboards, Charts und Tabellen haben ein Suchfeld und
  eine wählbare Sortierung (neueste, älteste, Name auf- oder absteigend).
  „Favoriten zuerst“ ist dabei ein eigener Schalter und lässt sich mit jeder
  Sortierung kombinieren. Beides wird je Ansicht im Browser gemerkt.
- Chart-Kacheln zeigen zusätzlich den Diagrammtyp. Enthält ein Chart Linien-
  und Balkenreihen zugleich, werden beide genannt.
- Die Sparkline einer Werte-Kachel lässt sich zusätzlich auf einen Punkt je
  15 Minuten verdichten.
- Der Demo-Datengenerator kann mit `--append` eine bestehende Demo-Instanz um
  die Werte seit dem letzten Lauf ergänzen, statt die komplette Historie neu
  zu erzeugen. Regelmäßig ausgeführt bleibt eine Demo-Instanz dadurch aktuell,
  ohne bei jedem Lauf Monate neu zu berechnen.

### Verbesserung

- Vergleichstabellen laden ihre Spalten parallel statt nacheinander. Die
  Ladezeit hängt dadurch kaum noch von der Spaltenanzahl ab.
- Dashboards, Charts und Tabellen führen jeweils eindeutige Namen: Groß- und
  Kleinschreibung sowie Randleerzeichen bleiben dabei unberücksichtigt.
  Namen sind auf 50 Zeichen begrenzt. Kopien zählen selbstständig hoch
  („(Kopie)“, „(Kopie 2)“ …).
- Die Kacheln der drei Übersichten sind kompakter: „Ansehen“ und „Öffnen“
  entfallen, weil die gesamte Kachel den Eintrag öffnet, und „Bearbeiten“ ist
  ins Kachelmenü gewandert. Alle Kacheln sind gleich hoch und bieten Platz für
  den längsten erlaubten Namen; die Angaben darunter stehen dadurch über alle
  Kacheln hinweg auf einer Linie.
- Chart-Optionen zeigen nur noch, was für die aktuelle Darstellung Wirkung
  hat: „Punkte“ und „Rohwerte“ bei Linien, „Werte anzeigen“ bei Balken.
  Bisher waren diese Schalter dauerhaft sichtbar und lediglich deaktiviert.
- Meldungen und Rückfragen erscheinen durchgängig im App-Look statt als
  Browserdialog mit vorangestellter Serveradresse. Die Index-Optimierung
  fragt vor dem Start nach und meldet den Fortschritt am Schaltknopf.
- Im Präzisen Modus fügt sich die Kachel „+“ in das feinere Raster ein, statt
  über ihre Zeile hinauszuragen.

### Fehlerbehebung

- Auf den Übersichten ließen sich mehrere Kachelmenüs gleichzeitig öffnen,
  und ein geöffnetes Menü wurde von der Kachel darunter überdeckt.

## 0.67.0 - 2026-08-30

### Neu

- Die Indexdetailseite zeigt vollständig freie, reclaimbare SQLite-Seiten,
  eine konservative Optimierungsempfehlung und die geschätzte Dateigröße
  nach einer Kompaktierung. Eine manuelle Aktion führt ein abgesichertes
  `VACUUM` mit Schreibsperre, Speicherplatzprüfung und anschließender
  Integritätsprüfung aus.
- Empfiehlt Zeitarchiv eine Kompaktierung, wird der Index zusätzlich in der
  Speichernutzung der Statistik entsprechend markiert.

### Verbesserung

- Das Farbschema „Modern“ verwendet jetzt kühle Slate-Flächen, Cobalt für
  Navigation und aktive Bedienelemente sowie Teal als Daten- und
  Diagrammakzent. Hell- und Dunkelmodus, Statusfarben, Schatten und die
  vollständige Chart-Palette wurden auf bessere Trennung und Kontraste
  abgestimmt.

## 0.66.0 - 2026-08-30

### Neu

- Die Speichernutzung des SQLite-Index ist aus der Statistik heraus bis auf
  einzelne Fachtabellen aufgeschlüsselt. Datenseiten, zugehörige Indizes und
  Gesamtgröße werden je Tabelle und fachlichem Bereich getrennt ausgewiesen.

### Verbesserung

- Die Home-Assistant-Verfügbarkeitsprüfung fragt nur noch markierte Entitäten
  ab. Ohne Auswahl bleibt die Aktion deaktiviert; unmarkierte Ergebnisse
  bleiben unverändert.
- Die Verfügbarkeitsanzeige verwendet hinter „Roh“ und „Statistik“ einheitlich
  „Werte“ und erhält durch angepasste Spaltenbreiten mehr Platz.
- Home-Assistant-Import-Reports bilden den Vollimport vollständig ab und
  unterscheiden neu archivierte Werte, den laufenden Monat, gefüllte
  Archivlücken und in den Hot Buffer gerettete Werte.
- Die Index-Größenanalyse nutzt `dbstat` direkt und fällt bei abweichenden
  Python-SQLite-Builds auf eine read-only Abfrage über das mitgelieferte
  SQLite-Werkzeug zurück, ohne Speichergrößen zu schätzen.

## 0.65.0 - 2026-08-30

### Neu

- Die Sparkline-Auflösung von Werte-Kacheln ist pro Kachel als Rohdaten,
  5 Minuten, 30 Minuten oder 1 Stunde konfigurierbar.

### Verbesserung

- Neue Werte-Kacheln öffnen direkt ihre Konfiguration und zeigen die
  Sparkline standardmäßig an. Entität, Sparkline-Auflösung, letzte
  Aktualisierung, Nachkommastellen und Titel lassen sich dort bearbeiten.
- Titel, Wertezeile, Einheit und letzte Aktualisierung nutzen den verfügbaren
  Kachelraum ausgewogener und bleiben auch bei kleinen Kacheln lesbar.
- Chart-Optionen zeigen die Nachkommastellen ohne Umbruch in einer eigenen,
  zentrierten zweiten Zeile.
- Statistik: Das Wachstumsdiagramm verwendet dynamische Y-Achsen; sämtliche
  Tabellen sind nach demselben Muster wie die Entitätenliste sortierbar.
- Der Home-Assistant-Import bietet eine durchsuchbare Entitätenauswahl und
  orientiert Suchfeld, Verfügbarkeitsprüfung und Statusanzeige am App-Standard.
  Die Option heißt nun „Archivlücken füllen“ und erklärt ihre Wirkung in
  einer eigenen kompakten Hilfe.
- Tooltips erscheinen beim Überfahren nach 600 ms statt nach 450 ms. Per
  Tastatur fokussierte Hinweise bleiben ohne Verzögerung zugänglich.

### Fehlerbehebung

- Die Dashboard-Datenbankmigration erhält die Einstellung zur
  Legendendarstellung vorhandener Kacheln.

## 0.64.0 - 2026-08-29

### Neu

- Der Home-Assistant-Dry-Run bietet einen Debug-Download als ZIP. Die Datei
  enthält die abgerufenen, übernommenen und verworfenen Werte samt Gründen,
  Monatszuordnung, Importplan und aktuellem Archiv-/Hot-Buffer-Zustand, aber
  keine Zugangstoken oder Autorisierungsheader.

### Verbesserung

- Suchfeld und Schaltfläche der Verfügbarkeitsprüfung entsprechen wieder den
  kompakten Standardmaßen der App. Der laufende Zustand und der Zeitstempel
  der letzten Prüfung stehen in einem dynamisch breiten Status-Chip direkt
  neben der Schaltfläche.
- Die Option zum Ergänzen bestehender Daten heißt nun präziser
  "Archivierte Monate ergänzen". Sie ist nur für echte Lücken in bereits
  abgeschlossenen Monatsarchiven erforderlich; der laufende Monat wird immer
  automatisch in den Hot Buffer importiert.
- Langzeitstatistik-Abfragen entfernen doppelte Werte an Chunk-Grenzen und
  sämtliche Home-Assistant-Importpfade verwerfen nicht endliche Zahlen
  (`NaN`/`Inf`) nachvollziehbar.

### Fehlerbehebung

- Daten des laufenden Kalendermonats landen wieder zuverlässig im Hot Buffer,
  auch wenn bereits frühere Monatsarchive vorhanden sind.
- Irrtümlich angelegte Archive des laufenden Monats werden beim Import
  verlustfrei in den Hot Buffer zurückgeführt und anschließend entfernt.
- Beim Ergänzen und Reparieren von Archiven bleiben Zusatzspalten wie die
  Event-ID erhalten; vorhandene Zeitstempel und Werte werden nicht ersetzt.

## 0.63.0 - 2026-08-29

### Neu

- Home-Assistant-Import: Bereits archivierte Monate können jetzt optional
  ergänzt werden. Dabei werden ausschließlich noch fehlende Zeitstempel
  übernommen; vorhandene Werte bleiben unverändert.
- Dry Run und Importergebnis weisen ergänzte Bestandsmonate und die Anzahl
  der neu übernommenen Zeilen separat aus.

### Verbesserung

- Nach dem Ergänzen archivierter Monate werden die Rollups der betroffenen
  Entität vollständig neu aufgebaut, damit insbesondere Zählergrenzen und
  nachfolgende Monatswerte konsistent bleiben.

## 0.62.0 - 2026-08-29

### Neu

- Werte-Kachel: pinnt den aktuellen Wert einer Entität direkt aufs
  Dashboard (mit Sparkline, Altersanzeige und eigenem Nachkommastellen-/
  Titel-Override), inklusive eines größeren Einstellungs-Popups dafür.
- Dashboards: Favoriten, Duplizieren, wählbares Standard-Dashboard,
  Präziser Modus (6 statt 3 Spalten) und "Lücken auffüllen".
- Charts und Tabellen lassen sich jetzt duplizieren; "Kachel hinzufügen"
  zeigt Charts/Tabellen/Werte-Kacheln übersichtlich in Registerkarten
  statt einer langen Liste.
- Nachkommastellen-Override jetzt auch im Chart-Editor und in der
  Entität-eigenen Verlaufsansicht einstellbar.
- Vergleichstabellen: Platzhalter-Variablen (Jahr, Monat, Quartal, Woche …)
  für Spaltenbeschriftungen mit Einfüge-Hilfe, sowie ein schaltjahrsicherer
  Vorjahresvergleich für Spalten.

### Fehlerbehebung

- Dashboard-Kacheln eines Charts übernahmen "Werte anzeigen" und die
  Nachkommastellen-Einstellung bislang nicht vom gespeicherten Chart.
- Diverse kleinere Layout- und Bedienungskorrekturen an Dashboard-Kacheln
  und deren Menüs.

## 0.61.0 - 2026-08-29

### Neu

- Zeitstrahl (An/Aus-Verlauf als durchgehende Balken statt einzelner Punkte)
  jetzt auch im Chart-Editor für mehrere Schalter-Entitäten gleichzeitig
  nutzbar, mit korrekt als Dauer (statt Rohsekunden) ausgewiesener
  Einschaltdauer-Summe.
- Neue Auflösung "Tag" für Zeitraum "Tag": fasst den ganzen Tag zu einem
  einzigen Balken je Entität zusammen — praktisch, um z. B. Tages-Einspeisung
  und -Bezug direkt nebeneinander zu vergleichen.
- Farbschema "Modern" überarbeitet: bessere Kontraste, klarere Chart-Farbpalette.

### Verbesserung

- Diagramm-Achsen zeigen durchgängig die korrekte Anzahl an Einteilungen
  (kein zusätzlicher Phantom-Tick mehr bei Woche/Monat); Balken am Rand
  werden nicht mehr abgeschnitten.
- Dashboard-Kacheln übernehmen jetzt zuverlässig den gespeicherten
  Diagrammtyp (z. B. Zeitstrahl statt fälschlich Balken).

### Fehlerbehebung

- Zeitstrahl-Auswahl im Chart-Editor ging beim Speichern verloren.
- Die Auflösungs-Auswahl im Chart-Editor zeigte beim erneuten Öffnen zum
  Bearbeiten teils "Automatisch" statt der tatsächlich gespeicherten
  Auflösung an, obwohl der Chart selbst korrekt gerendert wurde.
- Vereinzelte, sich über die Zeit ansammelnde Tooltip-Reste auf
  Dashboard-Kacheln nach mehrfachem Anheften/Umsortieren.

## 0.60.0 - 2026-08-28

### Verbesserung

- Tooltips zeigen jetzt überall einheitlich mit kurzer Verzögerung statt
  teils sofort.
- Optionen-Menüs (Entität, Chart) kompakter; Vergleichen-Menü schmaler.
- Dashboards-Übersicht: 3 statt 4 Kacheln pro Zeile.
- README und Benutzerhandbuch überarbeitet.

## 0.59.0 - 2026-08-28

### Neu

- Automatische Aufbewahrungs-Durchsetzung kann jetzt auch wöchentlich
  statt nur täglich laufen (mit Wochentag-Auswahl).
- Mehrere Tabellen in den Einstellungen und der Statistik (Bereinigungs-
  Vorschau, Indexkonsistenz, Ausführungsverläufe, Duplikate je Entität,
  Symcon-Zuordnungsbericht) sind jetzt sortierbar und blättern bei vielen
  Zeilen automatisch um.

### Verbesserung

- Allgemeine Überarbeitung der Einstellungen-Seite: klarere optische
  Trennung der Bereiche, einheitlichere Auswahl-Listen und Suchfelder,
  aufgeräumtere Diagnose- und Verbindungs-Ansicht.
- Durchsuchbares Entitäten-Dropdown (aus „Entität verfolgen“) jetzt auch
  im Tabellen-Editor nutzbar; Symcon-Import zeigt bei der HA-Zuordnung
  eine durchsuchbare, scrollbare Liste statt der nativen Browser-Vorschläge.
- Charts- und Tabellen-Übersicht: kompakteres Kachel-Raster, Chart-Kacheln
  zeigen keine rohen Entitäts-IDs mehr.

### Fehlerbehebung

- Einstellungen-Seite ließ sich unter bestimmten Bedingungen nicht mehr
  scrollen.
- Tabellen-Editor zeigte die Formel-Buchstaben-Spalte teils auch außerhalb
  des Bearbeiten-Modus an.

## 0.58.0 - 2026-08-28

### Verbesserung

- Einstellungen → Darstellung, Archivierung, Aufbewahrung, Protokollierung
  und Diagnose (Prozess) nutzen jetzt durchgängig dieselbe kompakte
  Zeilen-Liste wie bisher schon „Chart-Optionen“, mit kurzem Erklärtext zu
  jeder Option statt freistehender Felder; auf schmalen Bildschirmen
  bricht die Auswahl jetzt in eine eigene Zeile um.
- Einstellungen → Schriftgröße: die Dropdown-Optionen (Kleiner … Größer)
  zeigen jetzt eine echte Vorschau in der jeweiligen Schriftgröße statt
  einheitlicher Schrift.
- Diagnose → „Entität verfolgen“: Freitextfeld durch ein durchsuchbares
  Entitäten-Dropdown ersetzt (Feld heißt jetzt „Entität“ statt
  „Entity-ID“), mit Leeren-Button und Tooltip zur Entity-ID — sowohl in
  der Liste als auch am ausgewählten Feld.
- Verbindungsstatus (Einstellungen → Verbindung): Hinweisbox zu „Zähler
  seit App-Neustart“/„Bei Auth-Fehlern“ entfernt.

### Fehlerbehebung

- `/favicon.ico` lieferte bisher 404 und erzeugte dadurch Log-Spam;
  liefert jetzt das Addon-Icon aus.

## 0.57.0 - 2026-08-28

### Neu

- Chart-Optionen (Kontinuierlich, Rohwerte, Diagrammtyp, Punkte, Werte
  anzeigen, Dynamische Y-Achse, Statistik in Legende, Legenden-Kennzahlen,
  Legenden-Stil) werden jetzt pro Entität dauerhaft gespeichert, statt bei
  jedem Seitenaufruf auf die Werkseinstellung zurückzufallen. Unter
  Einstellungen → Darstellung lassen sich die globalen Startwerte dafür
  festlegen; im Optionen-Menü der Entität-Seite gibt es „Optionen auf
  Standard zurücksetzen“.
- Neue Legendenkennzahl „Aktuell“ (letzter Wert) in Chart-Legenden;
  „Letzter“ heißt jetzt „Aktuell“.
- Neuer Legenden-Stil „Tabelle“ als Alternative zu den Chip-Legenden, in
  der Entität-Chart-Seite, im Chart-Editor und auf Dashboard-Kacheln.
  Tabellen- wie Chip-Legenden lassen sich jetzt beide per Klick auf eine
  Zeile/einen Chip ein- und ausblenden.
- Dashboard-Kacheln (ab Größe 2×2) können jetzt optional eine Legende
  anzeigen („Legende anzeigen“ im Kachel-Menü) — Aussehen und Inhalt
  entsprechen dabei exakt der Legende des zugrundeliegenden Charts.
- Option „Werte anzeigen“ (Datenwerte direkt über Balken/Punkten, ohne
  Einheit) für die Entität-Chart-Seite und den Chart-Editor.

### Verbesserung

- Chart-Tooltips (Entität-Seite, Chart-Editor, Dashboard-Kacheln) zeigen
  das Datum jetzt einheitlich oben an; teilen sich mehrere Reihen denselben
  Zeitpunkt, erscheint das Datum nur noch einmal statt pro Zeile.
- Chart-Tooltip-Datumsformat richtet sich jetzt nach der tatsächlich
  angezeigten Bucket-Auflösung (Tag/Woche/Monat/Jahr) statt nach dem Namen
  des gewählten Zeitraums; bei Tages-Buckets erscheint zusätzlich die
  Wochentagsabkürzung; Sekunden entfallen bei untertägigen Zeitstempeln.
- Home-Assistant-Import: Bedienelemente (Rohhistorie/Langzeitstatistik,
  Zeitraum, „Verfügbarkeit erneut prüfen“, Zeitpunkt/Frische-Hinweis) in
  eine eigene Zeile unter dem Hinweistext gruppiert; „Wiederholungen
  verdichten“/„Duplikate automatisch entfernen“ werden nur noch bei
  passendem aktivem Filter eingeblendet statt nur ausgegraut; „Schnitt“
  heißt jetzt „Durchschnitt“.
- „Chart-Optionen (Standardwerte)“ unter Einstellungen → Darstellung
  kompakter und einheitlicher zur restlichen App gestaltet; die globale
  Diagrammtyp-Vorgabe entfällt (bleibt immer „Automatisch“, die
  Übersteuerung je Entität ist davon unberührt); „Ø“ heißt dort jetzt
  ausgeschrieben „Durchschnitt“.
- Markierte-Datensätze-Dialog (Einstellungen) nutzt jetzt dieselbe
  Pagination wie der Rest der App (Erste/Letzte Seite, editierbare
  Seitenzahl, Seitengröße wählbar).

### Fehlerbehebung

- Chart-Editor: Tooltip-Datumsformat berücksichtigte bei aktivem manuellem
  Auflösungs-Preset die unresamplten statt der tatsächlich angezeigten
  Daten und formatierte dadurch falsch (z. B. Uhrzeit statt Wochentag/Datum
  bei Tages-Buckets).
- Entität-Chart-Seite: Farbe des Legenden-Punkts entsprach nicht immer der
  tatsächlichen Balken-/Linienfarbe.
- Dashboard-Kachel-Legende: Stil-Änderung wurde nicht gespeichert; die
  Legende diente außerdem versehentlich als Link zur Chart-Seite statt zum
  Ein-/Ausblenden von Reihen; die Tabellen-Legende füllte nicht die volle
  Kachelbreite; der Tooltip wurde vom `overflow:hidden` der Kachel
  abgeschnitten.
- Dashboard-Detailseiten zeigten bei Bestätigungsabfragen den nativen,
  ungestylten Browser-Dialog statt des app-eigenen Dialogs
  (fehlendes Skript-Include).

## 0.56.0 - 2026-08-27

### Neu

- Home-Assistant-Import: markierte Zeilen werden jetzt wie beim
  Symcon-Import farblich hervorgehoben und an den Tabellenanfang verschoben
  — bleibt eine aktive Spaltensortierung dabei erhalten, gilt sie nur noch
  innerhalb der markierten bzw. unmarkierten Gruppe.

## 0.55.2 - 2026-08-27

### Verbesserung

- Home-Assistant-Import, Spalte „Verfügbar“: Zeitpunkt der letzten Prüfung
  steht jetzt als eigener, farblich hervorgehobener Chip in Klammern direkt
  hinter dem Spaltentitel (vorher brach er wegen `th a{display:block}` auf
  eine eigene Zeile um). Das Prüfergebnis je Zeile steht jetzt auf zwei
  Zeilen (Zeitraum, dann Anzahl) statt einem zusammengesetzten Text; „…
  Punkte“ heißt jetzt „… Werte“.

## 0.55.1 - 2026-08-27

### Fehlerbehebung

- Home-Assistant-Import: „Verfügbarkeit prüfen“ für Langzeitstatistik brach
  mit HTTP 500 ab (`AttributeError: 'list' object has no attribute
  'values'`). Ursache: die reine Debug-Protokollierung in
  `ha_statistics._ws_call()` nahm für jede WebSocket-Antwort dieselbe
  `result`-Form an (dict) — `recorder/list_statistic_ids` liefert sie aber
  als Liste. Live auf einer echten Home-Assistant-Instanz gefunden.

## 0.55.0 - 2026-08-27

### Neu

- Home-Assistant-Import: eine geprüfte Verfügbarkeit übersteht jetzt einen
  Seitenwechsel/Neuladen sowie einen Wechsel zwischen Rohhistorie und
  Langzeitstatistik (je Quelle/Auflösung getrennt gemerkt, bis zum nächsten
  Add-on-Neustart). Der Spaltenkopf „Verfügbar“ zeigt dazu den Zeitpunkt der
  letzten Prüfung; ist dieser älter als 15 Minuten, erscheint der Hinweis
  „⏳ Nicht mehr taufrisch“.

## 0.54.0 - 2026-08-27

### Neu

- Home-Assistant-Import: neue Quelle „Langzeitstatistik" neben der
  bisherigen Rohhistorie. Home Assistant bewahrt Langzeitstatistik
  (Stunden-/Tagesaggregate, Mittelwert bzw. fortlaufende Summe je nach
  Entität) im Gegensatz zur Rohhistorie standardmäßig dauerhaft auf — damit
  lassen sich jetzt auch deutlich ältere Zeiträume importieren, für die HA
  keine Einzelmesswerte mehr vorhält. Umschalter „Rohhistorie“/
  „Langzeitstatistik“ oberhalb der Auswahltabelle, dazu eine Auflösung
  (Stunden-/Tageswerte) und eigene Zeitraum-Voreinstellungen (u. a.
  „Letztes Jahr“). Entitäten ohne Home-Assistant-`state_class` (i. d. R.
  außerhalb von `sensor.*`) führen keine Langzeitstatistik — als „Nicht
  unterstützt“ in der Spalte „Art“ erkennbar. Nutzt dafür erstmals die
  Home-Assistant-WebSocket- statt der REST-API
  (`recorder/statistics_during_period`).

## 0.53.0 - 2026-08-27

### Neu

- Home-Assistant-Import: Spalte „Entität" schmaler, Spalten „Art" und
  „Verfügbar" entsprechend breiter (mehr Platz für deren i. d. R. längeren
  Inhalt).

### Intern

- Deutlich mehr Protokollierung für die Fehlersuche, insbesondere beim
  Home-Assistant-Import:
  - **DEBUG:** jede einzelne HTTP-Anfrage an die Home-Assistant-API
    (Pfad, Anzahl gefilterter Entitäten, Zeitfenster) sowie deren Antwort
    (Anzahl Arrays/Einträge) — vorher auch mit aktiviertem Debug-Loglevel
    nicht sichtbar. Zusammenfassung jedes Home-Assistant-Dry-Runs (geplante
    Entitäten/Zeilen).
  - **WARNING:** ein Abruf, bei dem ein großer Anteil der Punkte als nicht
    importierbar übersprungen wird (Home-Assistant- und CSV-Import); ein
    abgeschlossener Home-Assistant-Import ohne Fehler, der aber 0 Zeilen
    geschrieben hat; eine Symcon-Variable, deren Ziel-Entität beim Import
    nicht gefunden wurde (bisher nur im UI-Report sichtbar, nie im
    Add-on-Log).

## 0.52.0 - 2026-08-27

### Neu

- Home-Assistant-Import: Auswahltabelle überarbeitet — Entität kürzt lange
  Namen/IDs jetzt mit Tooltip statt in die Nachbarspalte zu ragen, Spalte
  „Typ“ (Standard/Zähler/Schalter) schmaler und zentriert wie in der
  Entitätenübersicht, Tabelle sortierbar (Spaltenköpfe anklickbar),
  Spaltenbreiten per Ziehen anpassbar, Seitenweise mit 20 Zeilen pro Seite
  (beides bereits bestehende, app-weite Mechanismen, hier erstmals auf diese
  Tabelle angewendet). Werkzeugleiste in eine Zeile zusammengefasst,
  Suchfeld/„Verfügbarkeit prüfen“-Button kompakter, Button direkt neben dem
  Suchfeld, der reine Zähler-Chip „N bekannte Entitäten“ entfernt.
- Fehlermeldungen bei einer nicht erreichbaren oder fehlschlagenden
  Home-Assistant-API sind jetzt aussagekräftig (z. B. „antwortete mit 401:
  Unauthorized“ statt einer nichtssagenden Pauschalmeldung) — wichtig u. a.
  um eine fehlende `homeassistant_api`-Berechtigung (siehe 0.51.0, wirkt erst
  nach einem Add-on-Update/Rebuild) von einer echten Nichterreichbarkeit zu
  unterscheiden.

### Intern

- Deutlich mehr Protokollierung im Add-on-Log für alle drei Import-Wege
  (Symcon/CSV/Home Assistant): Start und Abschluss mit Kennzahlen
  (Entitäten/Zeilen importiert/zusammengeführt/Fehler) auf INFO-Ebene,
  fehlgeschlagene Einzelabrufe/Verfügbarkeitsprüfungen gegen Home Assistant
  auf WARNING-Ebene (bisher nur in der Oberfläche sichtbar, nie im Log),
  Löschen hochgeladener Quelldaten auf INFO-Ebene.

## 0.51.0 - 2026-08-27

### Neu

- Home-Assistant-Import: Zeitraum-Auswahl als Dropdown („Verfügbare Historie
  (max.)“ / „Letzte 10 Tage“ / „Letzte 30 Tage“ / „Eigener Zeitraum …“) statt
  zweier freier Datumsfelder — bei „Eigener Zeitraum“ erscheinen weiterhin
  Von/Bis-Felder.
- Neuer Button „Verfügbarkeit prüfen“: zeigt für alle gelisteten Entitäten,
  ob und in welchem Zeitraum Home Assistant tatsächlich Rohhistorie liefert
  (Spalten „Art“ und „Verfügbar“, z. B. „12.08.2025 – 29.08.2025 · 1.245
  Punkte“) — bewusst ein expliziter Klick statt automatischer Prüfung beim
  Öffnen des Reiters, dafür aber ein einziger gebündelter Abruf für alle
  Entitäten gleichzeitig (Home Assistants `filter_entity_id` akzeptiert eine
  kommagetrennte Liste), nicht ein Request pro Zeile.
- Die bisherige Spalte „Art“ (Standard/Zähler/Schalter) heißt jetzt „Typ“ —
  die neue Spalte „Art“ beschreibt stattdessen, ob Home Assistant Rohhistorie
  oder keine Daten liefert.
- Vorschau und Ergebnis des Home-Assistant-Imports zeigen jetzt zusätzlich
  den in Home Assistant tatsächlich gefundenen Zeitraum je Entität, in einer
  eigenen, für diesen Import passenderen Darstellung.
- „Bereinigen“/„Korrigieren“/„Hinzufügen“-Reiter auf der Bearbeitungsseite
  einer Entität optisch an die Import-Reiter angeglichen (gleiche Schrift,
  Größe, Gewichtung).

### Intern

- Der komplette Symcon-/CSV-/Home-Assistant-Import-Bereich wurde aus
  `main.py` in ein eigenes Modul (`import_routes.py`) ausgelagert, nach
  demselben Muster wie zuvor schon `api_routes.py`/`report_routes.py` —
  `main.py` schrumpft dadurch von 5.427 auf rund 4.070 Zeilen.

## 0.50.0 - 2026-08-27

### Neu

- Import-Reiter „Home Assistant": bestehende Recorder-Rohhistorie direkt aus
  der laufenden Home-Assistant-Instanz importieren, ohne Symcon oder eine
  hochgeladene Datei — Entitäten und Zeitraum wählen, Vorschau prüfen, Import
  starten. Zur Auswahl stehen ausschließlich Entitäten, die bereits in
  Zeitarchiv bekannt sind (also über die Home-Assistant-Integration
  konfiguriert wurden und mindestens einen Live-Wert übertragen haben) —
  es werden keine neuen Entitäten automatisch angelegt.
  Benötigt die neue Add-on-Berechtigung `homeassistant_api` (Zugriff auf die
  Home-Assistant-Core-API über den Supervisor-Proxy).

  Mindestanforderung: Home Assistant mit Supervisor (Home Assistant OS oder
  Supervised) sowie die REST-History-API mit den Parametern
  `minimal_response`/`no_attributes`. Beides ist seit sehr vielen Jahren
  fester, stabiler Bestandteil von Home Assistant — eine exakte
  Mindestversion war nicht mit Sicherheit zu ermitteln, in der Praxis
  funktioniert aber jede aktuell noch unterstützte/aktualisierte
  Home-Assistant-Installation. Nicht unterstützt: Core-only-Installationen
  ohne Supervisor (z. B. Home Assistant Container) — dort fehlt der
  `http://supervisor/core/api/`-Proxy, über den dieser Import läuft.

## 0.40.0 - 2026-08-27

### Neu

- Dashboards aufklappbar in der Navigation: „Dashboards" im Hauptmenü zeigt
  beim Klick eine Liste aller vorhandenen Dashboards (Desktop-Dropdown und
  mobiles Menü), statt direkt zur Übersichtsliste zu verlinken.
- Dashboard fixieren: ein Schalter im Editor sperrt Umsortieren,
  Größenändern und Entfernen von Kacheln auf der Ansicht — serverseitig
  durchgesetzt, nicht nur optisch versteckt. Umbenennen/Löschen bleiben im
  Editor weiterhin möglich.
- „Gesamter Zeitraum"-Kennzahlen auf der Bereinigungsseite: zusätzlich zur
  gewählten Periode eine dauerhafte Zeile mit Ausreißern/Lücken/Duplikaten/
  Wiederholungen über die komplette Historie (gecacht, 15 Min.).
- Neuer Chart/Neue Tabelle direkt im Anheften-Menü eines Dashboards, auch
  wenn bereits Kacheln vorhanden sind.
- Einheit beim Wert: die Rohwert-Tabelle (Bereinigen/Korrigieren) zeigt die
  Einheit der Entität jetzt direkt neben jedem Wert.
- Vergleichstabellen: Aggregation je Zeile wählbar (Automatisch/Ø/Min/Max/
  Summe) statt der bisher festen Zähler-Summe/Durchschnitt-Regel.
- Vergleichstabellen: Nachkommastellen je Spalte einstellbar (Automatisch
  oder 0–3).
- Einstellungen → Diagnose → Prozess zeigt Startzeitpunkt und Laufzeit der
  App.

### Geändert

- Reichhaltigere Begründungstexte bei Ausreißer/Lücke/Duplikat/Wiederholung
  (Vorwert samt Zeitstempel bzw. alle betroffenen Werte statt nur einer
  Kurzformel); zugehörige Tooltips überlappen nicht mehr die scrollbare
  Tabelle.
- Zeitstempel zeigen durchgängig das Jahr.
- Reihenfolge der Bereinigungs-Tabs: Bereinigen / Korrigieren / Hinzufügen.
- Spaltenbreiten der Rohwert-Tabelle neu austariert, Zeilenhöhe zwischen
  Bereinigen- und Korrigieren-Modus vereinheitlicht.
- Wert-Eingabefeld unter „Hinzufügen" nutzt durchgängig deutsches
  Zahlenformat (Komma).
- Löschen-Button auf der Bereinigungsseite in den App-Standardfarben/
  -Bestätigungsdialog statt nativem Browser-Popup.
- Redundante Breadcrumb auf Bereinigungs- und Konfigurationsseite entfernt.
- Übersichtsseite zeigt statt eines festen „Übersicht"-Titels den
  tatsächlichen Namen des Standard-Dashboards.
- Löschen-Bestätigung für Dashboards klargestellt: nur die Kachel-Anordnung
  geht verloren, zugrunde liegende Charts/Tabellen bleiben erhalten.
- Tabellen-Editor-Vorschau: Buchstaben-Kürzel (A/B/C …) sitzen jetzt sichtbar
  abgesetzt neben statt innerhalb der Tabelle, per Messung pixelgenau
  ausgerichtet.
- „Erste Spalte hervorheben" ohne den bisherigen Farbbalken am Rand.
- Zeilenabstand „Kompakt" in Vergleichstabellen spürbar enger.
- Einstellungen-Menü bleibt auf dem Smartphone beim Scrollen sichtbar
  (sticky, unterhalb der Kopfzeile) und folgt horizontal dem aktuell
  hervorgehobenen Abschnitt.
- Diagnose-Werkzeuge (Schreibvorgang aufzeichnen, Entität verfolgen,
  Diagnosebericht) in einem eigenen Abschnitt „Diagnose" zusammengefasst
  statt auf „Protokollierung"/„Über Zeitarchiv" verteilt.
- „Über Zeitarchiv" mit Logo, Versions-Badge und kompakterer
  Kachel-Darstellung neu gestaltet.
- Zahlreiche Hinweistexte in den Einstellungen gekürzt.

### Behoben

- Duplikate-Zähler in der Bereinigungsleiste zeigte die Anzahl
  Duplikat-Gruppen statt der tatsächlich gelisteten Zeilen.
- „Duplikate automatisch entfernen" schlug bei Entitäten mit mehr als
  500.000 Rohwerten im gewählten Zeitraum mit einem stillen 413-Fehler fehl.
- Einstellungen-Seite lud bei vielen Entitäten bzw. vielen markierten
  Löschungen spürbar langsam — der Rotation-Zähler durchsuchte den Hot
  Buffer je Entität einzeln, die Bereinigungsvorschau las bei jedem Aufruf
  erneut alle betroffenen Archiv-Monate. Beides jetzt einmalig berechnet
  bzw. gecacht.

## 0.30.1 - 2026-08-27

### Behoben

- Die Importseite lieferte bei Symcon-Variablen mit mindestens 1.000
  Datensätzen einen „Internal Server Error“, weil die Datensatzanzahl vor dem
  Rendern doppelt formatiert wurde.

## 0.30.0 - 2026-08-27

### Neu

- Globale Menüleiste ersetzt die bisherige Seitenleiste auf allen Seiten
  (Übersicht/Entitäten/Charts/Tabellen/Dashboards + System-Dropdown, inkl.
  mobilem Menü).
- Mehrere Dashboards: Kacheln lassen sich jetzt auf beliebig viele benannte
  Dashboards verteilen (Liste, Kachel-Ansicht, Editor) statt nur auf die
  eine Startseite.
- Drittes Farbschema „Modern" (Zinc/Indigo).

### Geändert

- Import-/Export-Icons in der Navigation getauscht, damit die Pfeilrichtung
  zur Semantik passt.
- Aufgeräumte Navigation: redundante „Charts →"/„Tabellen →"-Links und
  doppelte Breadcrumbs entfernt, wo bereits eine „← Zurück"-Zeile vorhanden
  ist.
- Tabellen (Entitäten, Symcon-Import, Reports, Formel-Tabellen) nutzen die
  durch den Wegfall der Seitenleiste gewonnene Breite; Entitäten-Tabelle
  berechnet ihre Mindestbreite jetzt serverseitig.
- Tabellen-Editor: Zeilentyp-, Entität-/Gruppen-Auswahl und Formel/Einheit
  kompakter in einer Zeile, Aktionen rechtsbündig.
- Deutsche Zahlenformatierung an mehreren bisher übersehenen Stellen ergänzt
  (Import-Vorschau/-Ergebnis, Bereinigungsvorschau, Aufbewahrungs-Übersicht
  u. a.).
- Diverse Oberflächenpolitur: „+"-Kachel und Bearbeiten-Button auf
  Charts-/Tabellen-Übersicht, „Über Zeitarchiv"/„Protokollierung" klarer
  strukturiert, größeres Logo, Tooltip für die HA-Entität-Zuordnung im
  Import.
- Mehrere interne Performance-Optimierungen in Statistik-Seite,
  Entitätenliste und Bereinigungs-Vorschau (siehe `PERFORMANCE.md`).

### Behoben

- Dropdown-Menüs funktionierten wegen fehlendem Alpine.js auf den meisten
  Seiten nicht, nur auf der Übersicht.
- NUL-Bytes im Chart-Editor-Template entfernt.

## 0.20.1 - 2026-08-26

### Neu

- Unter **Einstellungen → Über Zeitarchiv** zeigt eine neue Zeile den
  aktuellen RAM-Verbrauch der App.
- Seitennavigation (Entitäten, Bereinigung, Export, Import-Reports, Backup):
  Eingabefeld zur direkten Seitenwahl sowie Sprung zur ersten/letzten Seite.

### Geändert

- Speichernutzung (Statistik): „Import-Reports" steht jetzt nach „Backups"
  in Liste und Diagramm.

### Behoben

- Im Bearbeitungsbereich einer Entität blieb der Zeitraum „Jahr" bei sehr
  datenreichen Entitäten (mehr als 500.000 Rohwerte im Jahr) ohne
  Fehlermeldung auf dem vorherigen Zeitraum stehen. „Jahr" nutzt jetzt
  denselben speicherschonenden Abfragepfad wie „Gesamt" und funktioniert
  unabhängig von der Datenmenge.

## 0.20.0 - 2026-08-26

### Geändert

- Allgemeine Performance-, Stabilitäts- und Wartbarkeitsverbesserungen in
  Aufnahme, Speicherung, Rollups, Backup und Startablauf.
- Robustere Datenmigrationen, reproduzierbare Abhängigkeiten und eine
  modularere interne Struktur bei unverändertem Bedienkonzept.
- Die automatisierte Testsuite wurde an den aktuellen Funktionsstand angepasst
  und vollständig erfolgreich ausgeführt.

## 0.12.0 - 2026-08-26

### Neu

- Verlaufsansichten von Schalter-Entitäten (binary_sensor/switch/
  input_boolean) bieten zusätzlich zu Linie und Balken einen Zeitstrahl, der
  die AN-Intervalle als durchgehendes Band zeichnet.
- Statistik-Seite mit Kacheln zur Anzahl gespeicherter Charts, Tabellen und
  Dashboards sowie der Event-Rate pro Stunde/Tag.
- Zwei neue Werkzeuge zur Fehlersuche unter Einstellungen → Protokoll: eine
  einmalige Aufzeichnung des nächsten von Home Assistant gesendeten
  Schreib-Requests sowie eine zeitlich begrenzte Verfolgung einzelner
  Entitäten über 15 Minuten — beides unabhängig vom eingestellten Loglevel
  und ohne dauerhaften Mehraufwand.
- Schalter-Entitäten mit Dauer-Anzeigemodus zeigen Bucket-Werte in Charts als
  Zeitdauer (Stunden/Minuten) statt als Rohsekunden.
- Backup-Seite: Tabelle sortierbar, mit Seitennavigation sowie einer
  bestätigten Aktion zum Löschen aller Backups.

### Geändert

- Sämtliche native Auswahlfelder der Oberfläche (u. a. Einstellungen,
  Tabellen-Editor, Symcon-Import) verwenden jetzt ein einheitliches,
  durchsuchbares Auswahlmenü statt des Browser-Standard-Dropdowns.
- Die Uhrzeit-Auswahl ist ein Popup mit zwei numerischen Feldern samt
  Auf/Ab-Pfeilen statt einer Liste.
- Die Auswahl der Zeilenanzahl pro Seite sitzt jetzt einheitlich unten neben
  der Seitennavigation (Entitäten, Export, Bereinigung, Reports, Symcon-Import,
  Backup); der Export- und der Backup-Seite fehlte diese Navigation bisher
  teilweise.

## 0.11.0 - 2026-08-26

### Neu

- Gespeicherte Charts unterstützen eine zeitraumabhängige Anzeigeauflösung
  (mit Anzeige der tatsächlich aktiven Auflösung bei „Automatisch“) und eine
  optionale dynamische Y-Achse. Ein laufender Zeitraum zeigt dabei immer bis
  zur vollen Kalendergrenze (z. B. bis Sonntag), auch ohne Daten in der
  Zukunft.
- Charts zeigen Minimum, Maximum und Durchschnitt wahlweise direkt in der
  Legende an, zusammen mit der Ein-/Ausblendung einzelner Entitäten. Die
  Vergleichsfunktion sitzt in einem Auswahlmenü, benennt beide Optionen
  passend zum Zeitraum (z. B. „Vortag“, „Vorjahrestag“) und zeigt die aktive
  Wahl direkt im Button. Seltener geänderte Chart-Einstellungen sind in
  einem Optionen-Menü gebündelt.
- Entitäten in gespeicherten Charts sowie Spalten und Zeilen in
  Vergleichstabellen lassen sich per Ziehen oder über Pfeil-Buttons neu
  anordnen; Formel-Referenzen (A/B/C …) werden beim Umsortieren automatisch
  korrigiert.
- „Als Chart speichern“ auf der Entität-eigenen Chart-Seite übernimmt
  Entität, Zeitraum und Vergleichseinstellung in ein neues, mehrere
  Entitäten fähiges Chart.
- Die Dashboard-Kachel-Animation ist jetzt eine globale Einstellung unter
  Darstellung statt einer Einstellung je Chart.
- Import-Reports lassen sich nach jeder Spalte sortieren, filtern automatisch
  nach Quelle/Status und öffnen die Details per Klick auf die Zeile. Sie
  besitzen außerdem Seitennavigation und eine bestätigte Aktion zum Löschen
  aller Reports.
- Ein optionaler Wertänderungsfilter verwirft gerundet gleiche eingehende
  Folgewerte, behält aber spätestens alle sechs Stunden ein Lebenszeichen.
- Der Bearbeitungsbereich erkennt und verdichtet vorhandene gerundet gleiche
  Folgewerte. Für `total_increasing`-Zähler markiert er niedrigere Folgewerte
  als mögliche Zähler-Resets, ohne diese automatisch zu löschen.
- Die Lückenerkennung bietet zusätzlich „1 Tag“ als Schwellwert.

### Geändert

- Liniencharts werden in Entitätsansicht, gespeicherten Charts und Dashboard
  wieder geglättet dargestellt.
- Eingehende Werte werden unabhängig von der konfigurierten zeitlichen
  Mindestauflösung angenommen; Duplikat- und Wertänderungsfilter bleiben aktiv.
- Die Kennzahlen des Bearbeitungsbereichs stehen als kompakte Statusleiste
  zwischen Entitätskopf und Tabs. Sie unterscheiden „insgesamt“ von
  „im Zeitraum“ und heben erkannte Auffälligkeiten hervor.
- Die Lückenschwelle „60 Minuten“ heißt nun „1 Stunde“.
- Das Zahlenformat der Oberfläche ist jetzt durchgängig deutsch (Komma als
  Dezimal-, Punkt als Tausendertrennzeichen) statt vorher an manchen Stellen
  uneinheitlich Punkt/Komma.
- Der CSV-Import-Reiter heißt „CSV-Datei“ statt „Eigene CSV-Datei“.

### Behoben

- Der Symcon-Import startet wieder korrekt, wenn Entitätsdaten als
  `sqlite3.Row` vorliegen; ein Fehler vor dem eigentlichen Lauf hinterlässt
  außerdem keinen fälschlich laufenden Importstatus mehr.
- Werte mit vielen Nachkommastellen erzeugen bei aktiviertem Wertfilter keine
  ungebremsten, gerundet identischen Folgeeinträge mehr.
- Die dynamische Y-Achse in Charts hatte bisher keine sichtbare Wirkung
  (ECharts erzwang weiterhin die Einbindung der Null) und wirkt jetzt
  tatsächlich.
- Formel-Konstanten in Vergleichstabellen akzeptieren jetzt auch ein Komma
  als Dezimaltrennzeichen (z. B. „A * 3,5“).

## 0.10.0 - 2026-08-25

### Neu

- Der Symcon-Import liest Einheiten aus `settings.json`, zeigt sie in der
  Vorschau und vergleicht sie mit der Einheit der gewählten
  Home-Assistant-Entität.
- Bei abweichenden Einheiten kann ein Umrechnungsfaktor angegeben werden;
  bekannte Umrechnungen wie `klx` nach `lx` werden vorgeschlagen.

### Geändert

- Liniencharts stellen Messwerte als Stufen dar: Der letzte Wert bleibt bis
  zum nächsten Messpunkt gültig, auch über den Beginn und das Ende des
  sichtbaren Zeitfensters hinweg.

### Behoben

- Beim Import und bei der laufenden Übernahme werden vorhandene Messpunkte
  derselben Entität und desselben Zeitstempels unabhängig von ihrer Event-ID
  als Duplikat erkannt.
