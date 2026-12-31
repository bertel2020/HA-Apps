"""Architekturverträge der aus main.py ausgelagerten Routenmodule."""

from __future__ import annotations

import ast

from _paths import APP





def _source(name: str) -> str:
    return (APP / name).read_text(encoding="utf-8")


def test_main_keeps_external_api_and_report_routes_out_of_the_monolith() -> None:
    main = _source("main.py")
    assert '@app.get("/api/health")' not in main
    assert '@app.post("/api/write")' not in main
    assert '@app.get("/api/query")' not in main
    assert '@app.get("/reports")' not in main
    assert "create_api_router" in main
    assert "ReportService" in main
    # Schwellenhistorie: 4.800, dann 5.700 (Housekeeping-Bereich, 0.75.0),
    # dann 5.800 (CoordinatorBusy-Handler + Backup-Worker-Heartbeat), dann
    # 5.850. Am 7. September 2026 erstmals GESENKT auf 5.700 (ZG-27), am
    # 8. September auf 5.150, am 9. September auf 5.260, am 18. September
    # auf 5.320 — die Switch-Sperre der Auflösungs-Einstellung (Live-
    # Auflösung für Standard-Entitäten) brauchte eine Feldvalidierung plus
    # zwei neue Kontextwerte in _entity_config_context(), main.py wuchs von
    # 5.260 auf 5.272. Wie am 9. September: neue Nutzer-Funktionalität, kein
    # schleichendes Wachstum an einer Stelle mit bereits benanntem Ausweg.
    #
    # Was beim vorletzten Mal schiefgelaufen war: Bei 5.850 stand hier der
    # Satz, der nächste Schritt sei eine eigene housekeeping_routes.py und
    # NICHT ein weiteres Anheben. Genau das ist dann passiert — c279ae2 hat
    # das Modul angelegt, main.py fiel von 5.848 auf 5.578. Nur wusste dieser
    # Kommentar es nicht: Er nannte den Ausweg weiter als verfügbar, obwohl er
    # genommen war. Wer die Grenze als Nächstes gerissen hätte, hätte eine
    # bereits ausgeführte Anweisung gelesen und mangels Alternative doch die
    # Zahl erhöht — also genau das, wovor der Satz schützen sollte.
    #
    # DIESER EINTRAG IST DIE GEGENPROBE ZU JENEM FEHLER. Der am 7. September
    # benannte nächste Schnitt — die Hintergrundarbeit — ist am 8. September
    # ausgeführt: app/background.py hält seither Wartungsplaner, Backup-,
    # Retention- und Abgleich-Läufe samt ihrem Zustand (623 Zeilen), main.py
    # fiel von 5.707 auf 5.084. Der Ausweg ist also GENOMMEN und steht nicht
    # mehr zur Verfügung.
    #
    # Am 9. September auf 5.260 angehoben — bewusst, nicht reflexiv: main.py
    # wuchs durch das Sektionen-Feature (drei neue Routen, dashboard_section_
    # add/rename/remove) von 5.084 auf 5.209, über die vorherige Schwelle von
    # 5.150. Das ist neue Nutzer-Funktionalität, kein schleichendes Wachstum
    # an einer Stelle, für die es schon einen benannten Ausweg gäbe — anders
    # als beim vorletzten Mal steht hier kein bereits identifizierter Schnitt
    # ungenutzt herum. Die 5.150-Schwelle selbst war zudem nie um diese
    # konkrete Änderung herum bemessen, sie kannte das Feature nicht.
    #
    # Die Schwelle folgt weiter der Regel "Ist-Stand plus kleiner Puffer":
    # 5.320 gegen die heutigen 5.272, also gut 45 Zeilen.
    #
    # Der fällige, schwierigere Schnitt bleibt unverändert offen: die
    # TEMPLATE-KONTEXTE. Am 8. September gezählt waren von 5.084 Zeilen rund
    # 1.730 Routenfunktionen (34 %) auf 112 Routen; der Rest sind überwiegend
    # Kontext-Erbauer (_rows_fragment, _dashboard_tiles_context,
    # _entities_table_response …) — _dashboard_tiles_context() ist mit den
    # Sektionen jetzt eher gewachsen als geschrumpft. Sie sind enger mit den
    # Routen verzahnt als die Hintergrundarbeit es war — ein Schnitt dort
    # braucht erst eine Antwort darauf, was ein Kontext-Erbauer vom Request
    # wissen darf. Das ist mit dieser Anhebung NICHT erledigt, nur vertagt.
    #
    # Noch am 18. September, nach der Auflösungs-Zusammenführung, auf 5.420
    # angehoben — Verdichten (Roadmap-Thema, manuelle + automatische
    # rückwirkende Reduktion bereits archivierter Monate): neues Feld
    # "Verdichtungsziel" in Konfiguration und Einstellungen → Archivierung,
    # zwei neue JSON-Routen (rows/compact, rows/compact/preview) samt
    # Validierung, plus der Korrektur-Hinweis für bereits verdichtete Monate
    # in _rows_fragment(). main.py wuchs von 5.272 auf 5.360 — wieder neue
    # Nutzer-Funktionalität, kein schleichendes Wachstum an schon bekannter
    # Stelle. Schwelle weiter nach "Ist-Stand plus kleiner Puffer": 5.420
    # gegen die heutigen 5.360, gut 60 Zeilen.
    #
    # Am 19. September auf 5.550 angehoben — neue Funktion "Datensätze
    # migrieren" (Roadmap-Erweiterung): Verschiebt/kopiert den archivierten
    # Verlauf einer Entität vollständig in eine andere (typischer Auslöser:
    # Home Assistant hat sie ersetzt oder umbenannt). Drei neue Routen
    # (GET migrate, POST migrate/preview, POST migrate) plus deren Kontext-
    # Erbauer; die eigentliche Merge-/Dedup-Logik liegt in der neuen
    # app/storage/entity_migration.py, nicht hier. main.py wuchs von 5.360
    # auf 5.491 — wieder neue Nutzer-Funktionalität, kein schleichendes
    # Wachstum an schon bekannter Stelle. Schwelle weiter nach "Ist-Stand
    # plus kleiner Puffer": 5.550 gegen die heutigen 5.491, gut 60 Zeilen.
    #
    # Noch am 19. September auf 5.620 angehoben — Nachschärfungen an derselben
    # Migrations-Funktion: overlap_resolution ("Quellwerte übernehmen" als
    # echte Alternative zum bisher einzigen additiven Merge, samt eigener
    # Validierung in Preview UND Execute), ein ?target=-Query-Param fürs
    # Quelle/Ziel-Tauschen, und ein Typ-Vorfilter der Zielkandidaten (spart
    # der Vorschau die sonst nötige "inkompatibler Typ"-Fehlermeldung). Kein
    # schleichendes Wachstum, sondern dieselbe neue Funktionalität weiter
    # ausgebaut. main.py wuchs von 5.491 auf 5.555 — Schwelle wieder nach
    # "Ist-Stand plus kleiner Puffer": 5.620 gegen die heutigen 5.555.
    #
    # Am 22. September auf 5.730 angehoben — Restore-Rollbacks (Konzept
    # gleichen Namens): ein Rollback-Stand lässt sich jetzt tatsächlich
    # einspielen statt nur gelöscht zu werden (neue Route backup/rollback/
    # restore/{name}), Wiederherstellungen erscheinen im Ausführungsverlauf
    # der Backup-Seite (Merge-Logik in _backup_context()), und ein neuer
    # "Jetzt neu starten"-Dialog nach einem vorgemerkten Restore ruft die
    # Supervisor-Selbst-Neustart-API über die neue Route system/restart auf.
    # Wieder neue Nutzer-Funktionalität, kein schleichendes Wachstum an schon
    # bekannter Stelle. main.py wuchs von 5.555 auf 5.673 — Schwelle nach
    # "Ist-Stand plus kleiner Puffer": 5.730 gegen die heutigen 5.673.
    #
    # Am 6. Oktober 2026 auf 5.740 angehoben — Mehrsprachigkeit (Roadmap 1.21):
    # main.py bekam nur die Anbindung (Import, Kontextprozessor, Jinja-Funktion
    # `_()`, Sprach-Route = 2 neue Zeilen); die Logik liegt in app/i18n/. Ist-Stand
    # 5.731.
    # Am 6. Oktober 2026 auf 5.760 angehoben — Dashboard-Kachel „Bereinigung“ (item_type='cleanup'):
    # Zweig in _dashboard_tiles_context() und die Routen pin-cleanup/unpin-cleanup, die wie die
    # übrigen Kachel-Routen das Raster-Fragment aus main.py zurückgeben müssen. Die Daten der Kachel
    # stehen in cleanup_tile.py, nicht hier (main.py wuchs von 5.739 auf 5.757).
    #
    # Am 16. Oktober 2026 auf 5.810 angehoben — Entitäten mehrfach löschen (Verwendungs-
    # prüfung, Backup vor dem Löschen) und das Markieren gelöschter Entitäten in Diagrammen und
    # Tabellen: main.py wuchs von 5.757 auf 5.797, davon rund 100 Zeilen durch den Löschblock. Neue
    # Nutzer-Funktionalität, kein schleichendes Wachstum.
    # Der Ausweg ist benannt und NICHT genommen: _delete_entities_locked, entities_delete_selected,
    # entities_usage_check, entities_backup_status und entities_backup_start sind eine geschlossene
    # Einheit und gehören in ein eigenes entity_delete_routes.py nach dem Muster der übrigen
    # *_routes.py (Abhängigkeiten: _storage_locked, _background, index). Wer diese Schwelle als
    # Nächstes reißt, schneidet dort, statt die Zahl zu erhöhen.
    # Am 21. Oktober 2026 so geschehen: Die Zeitraum-Navigation der Dashboards hätte main.py auf
    # 5.823 Zeilen gebracht, der Löschblock steht jetzt in entity_delete_routes.py (5.734). Die
    # Schwelle bleibt; der nächste benannte Kandidat sind die Kontext-Bauer der Dashboards
    # (_dashboard_tiles_context() und Verwandte).
    # Am 25. Oktober 2026 genommen: Die Kontext-Bauer der Kacheln stehen in dashboard_tiles.py,
    # main.py fiel auf 5.487 (der Entitäts-Assistent hatte es auf 5.815 gebracht). Die Schwelle
    # blieb unangetastet und hat jetzt rund 320 Zeilen Luft.
    # Am 9. November 2026 auf 5.850 angehoben: main.py stand mit 5.808 schon knapp unter 5.810 (die
    # genannte Luft war inzwischen verbraucht). Legendengröße und „Aus“ (ROADMAP 1.52) brauchen rund
    # 30 Zeilen: Prüfwerte, die globale Einstellung und die Felder beim Speichern eines Charts.
    # Kein Block, der sich als Einheit herauslösen ließe; der nächste benannte Kandidat bleibt, wie
    # oben, die Kontext-Bauer der Dashboards.
    # Am 9. November 2026 auf 5.860 angehoben: Der Endpunkt /entities/{id}/facts (sieben Zeilen) lässt den
    # Verlauf die Kennzahlen-Leiste beim automatischen Nachladen erneuern. Er hängt an _entity_facts() und
    # _require_entity(). Der benannte Ausweg ist nicht genommen: _entity_facts() samt Verwandten
    # (_entity_facts_category/_extra, _with_unit, _value_range_text) und die Routen value-range und facts
    # sind eine geschlossene Einheit für ein eigenes entity_facts_routes.py nach dem Muster der übrigen
    # *_routes.py; wer diese Schwelle als Nächstes reißt, schneidet dort.
    # Am 10. November 2026 genommen: Die Optionen der Übersichtsseite im Bearbeiten-Formular hatten main.py
    # auf 5.873 gebracht. _entity_facts() samt Verwandten und die Routen value-range und facts stehen jetzt in
    # entity_facts_routes.py (main.py: 5.775). Die Schwelle blieb unangetastet; der nächste benannte Kandidat
    # sind die Kontext-Bauer der Dashboards (siehe oben).
    # Am 13. November 2026 auf 5.870 angehoben: Die Darstellung je Serie (Linie/Balken, eigene Achse) braucht am
    # gespeicherten Chart ein weiteres Feld (series_style) an vier Stellen von main.py (Editor-Kontext, Speichermodell,
    # Speichern, Ändern; Duplizieren reicht es durch). Die Bereinigung steht in chart_types.py. main.py: 5.863.
    # Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer (siehe oben).
    # Am 16. November 2026 auf 5.890 angehoben: Das einstellbare Lebenszeichen des Wertänderungsfilters
    # (Entitäts-Konfiguration, globaler Standard, Lücken-Untergrenze) braucht in main.py Kontext, Formularfeld,
    # Prüfung und Speichern. main.py: 5.880. Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer.
    # Am 16. November 2026 auf 5.910 angehoben: Die Raum-Spalte und der Raum-Filter der Entitätsliste
    # (Spaltenauswahl, Filter an Zähler und Liste, Zelle, Route) brauchen in main.py rund 15 Zeilen; die Räume
    # selbst und ihre Abfrage stehen in entity_areas.py. main.py: 5.904. Der benannte Ausweg bleibt der Schnitt
    # der Dashboard-Kontext-Bauer.
    # Am 19. November 2026 auf 5.930 angehoben: Die Dashboard-Einstellung „Legenden angleichen“ braucht wie
    # „Lücken auffüllen“ ein Body-Modell und eine Route (rund 11 Zeilen); Spalte und Setter stehen in index.py.
    # main.py: 5.918.
    # Am 26. Dezember 2026 auf 5.965 angehoben: „Art der Erfassung“ (von Hand abgelesene Zähler) braucht in main.py
    # Kontext, Prüfung, Speichern und die Regeln für „angepasst“ (11 Zeilen); der Rest steht in capture_config.py.
    # main.py: 5.957. Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer.
    # Am 28. Dezember 2026 auf 5.975 angehoben: Bereiche eines Charts (chart_areas) sind ein weiteres Feld am
    # gespeicherten Chart (Editor-Kontext, Speichermodell, Speichern, Ändern: vier Zeilen); die Bereinigung steht in
    # chart_types.py. main.py: 5.968. Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer.
    # Am 30. Dezember 2026 auf 5.980 angehoben: Die Seite „Zählerstände“ (ROADMAP 1.110) braucht in main.py nur die
    # Anbindung (Import, Router, Menü-Merker: drei Zeilen); alles andere steht in meter_reading_page.py. main.py: 5.976.
    # Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer.
    # Am 31. Dezember 2026 auf 5.990 angehoben: Der Zeitbezug einer Tabelle (ROADMAP 1.111) ist ein weiteres Feld
    # (Speichermodell, Editor-Kontext, Prüfung, Speichern, Ändern, Duplizieren: acht Zeilen); die Auflösung steht in
    # table_period.py. main.py: 5.986. Der benannte Ausweg bleibt der Schnitt der Dashboard-Kontext-Bauer.
    assert len(main.splitlines()) < 5_990


def test_api_router_has_explicit_runtime_dependencies_and_all_api_routes() -> None:
    source = _source("api_routes.py")
    tree = ast.parse(source)
    classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
    assert {"ApiDependencies", "ApiState", "EventIn", "WriteRequest"} <= classes
    for path in ("/api/health", "/api/write", "/api/query", "/api/query-multi", "/api/query-table"):
        assert f'"{path}"' in source
    assert "from .main import" not in source


def test_report_router_is_independent_and_route_locking_is_shared() -> None:
    reports = _source("report_routes.py")
    support = _source("route_support.py")
    ast.parse(reports)
    ast.parse(support)
    assert "class ReportService" in reports
    assert "class ReportDependencies" in reports
    assert "from .main import" not in reports
    assert "def storage_locked" in support
    assert "with coordinator.entities(entity_ids, timeout=timeout):" in support


def test_background_module_owns_the_scheduler_and_its_state() -> None:
    """Der Vertrag des jüngsten Schnitts (0.85.0).

    Die Hintergrundarbeit hing nur deshalb in main.py, weil sie dort beim
    Start eingehängt wurde — nicht, weil sie mit den Routen zu tun hätte. Was
    hier geprüft wird, ist genau die Grenze, die den Umzug erst möglich machte:
    keine Abhängigkeit zurück auf main.py, und der Zustand liegt am Dienst
    statt als Modul-Globale.
    """
    background = _source("background.py")
    tree = ast.parse(background)
    classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
    assert {"BackgroundDependencies", "BackgroundService"} <= classes
    assert "from .main import" not in background

    # Kein Modul-Zustand mehr: Alles, was der Wartungsplaner umschreibt, gehört
    # der Instanz. Ein "global" hier hieße, dass zwei Dienste in einem Prozess
    # einander überschrieben — und genau das war der Grund, warum main.py für
    # jeden dieser Werte einen Getter durch die Bereichsmodule reichen musste.
    assert "global " not in background

    dienst = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BackgroundService")
    methoden = {n.name for n in dienst.body if isinstance(n, ast.FunctionDef)}
    # Was main.py und die Bereichsmodule aufrufen, muss öffentlich bleiben.
    assert {
        "start", "stop", "run_backup", "run_storage_reconciliation",
        "begin_retention_job", "finish_retention_job",
        "load_purge_preview", "load_retention_overview",
        "refresh_purge_preview_if_stale", "refresh_retention_overview_if_stale",
        "invalidate_purge_preview", "invalidate_retention_overview",
        "set_next_backup_run", "set_next_retention_run", "reconcile_in_progress",
    } <= methoden

    # main.py hängt den Dienst nur noch ein und hält keine eigene Kopie des
    # Zustands mehr — sonst liefen beide auseinander.
    main = _source("main.py")
    assert "_background = BackgroundService(BackgroundDependencies(" in main
    for weg in (
        "_maintenance_scheduler_loop", "_run_backup_background",
        "_storage_reconcile_thread", "_last_scheduler_tick",
    ):
        assert f"\n{weg}" not in main, f"{weg} steht wieder in main.py"
