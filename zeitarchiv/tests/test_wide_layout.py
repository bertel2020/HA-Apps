"""Breite Darstellung (Roadmap 1.40, Phase 1): Schalter, Attribut, Rahmen-Token.

Mit dem Schalter AUS muss die Oberfläche byte-genau wie vorher aussehen: kein
Attribut am <html>-Tag, Rahmenbreite weiter 1120px. Alle Regeln, die erst die
breite Darstellung bringt, hängen später an `:root[data-page-layout="wide"]`
und stehen in einem `@media (min-width:1200px)`-Block (Quelltext-Test unten).
"""

from __future__ import annotations

import re

from _paths import APP, APP_CSS, PAGE_CSS, STATIC, TEMPLATES

WIDE_ATTR = 'data-page-layout="wide"'


def test_frame_width_exists_only_as_a_token() -> None:
    app_css = APP_CSS.read_text(encoding="utf-8")
    assert ":root{--page-max:1120px;--page-narrow:1120px;}" in app_css
    assert app_css.count("1120px") >= 1
    assert "max-width:1120px" not in app_css
    backup = (PAGE_CSS / "backup_restore.css").read_text(encoding="utf-8")
    assert "max-width:1120px" not in backup
    assert ".rw-bar-in{max-width:var(--page-max);" in backup
    assert ".topnav-bar{max-width:var(--page-max);" in app_css
    assert ".page{max-width:var(--page-max);" in app_css


def test_wide_rules_live_only_inside_min_width_1200_media_blocks() -> None:
    for css in STATIC.glob("css/**/*.css"):
        text = css.read_text(encoding="utf-8")
        for match in re.finditer(r"\[data-page-layout=[\"']wide[\"']\]", text):
            before = text[: match.start()]
            media = before.rfind("@media")
            assert media != -1, f"{css.name}: Wide-Regel ohne @media"
            head = before[media: media + 60]
            assert "min-width:1200px" in head or "min-width:1500px" in head, f"{css.name}: Wide-Regel außerhalb von min-width:1200/1500px"
            assert before.count("{") - before.count("}") >= 1, f"{css.name}: Wide-Regel nicht im @media-Block"


def test_no_container_type_on_dashboard_groups_or_grid() -> None:
    for css in STATIC.glob("css/**/*.css"):
        for rule in re.finditer(r"([^{}]+)\{([^{}]*container-type[^{}]*)\}", css.read_text(encoding="utf-8")):
            assert ".dgroup" not in rule.group(1) and ".dashboard-grid" not in rule.group(1), css.name


def test_base_template_sets_the_attribute_only_when_wide() -> None:
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert "{% if page_layout == 'wide' %} data-page-layout=\"wide\"{% endif %}" in base


def test_setting_is_validated_stored_and_rendered(client) -> None:
    from app.main import index as app_index

    saved = app_index.get_setting("page_layout")
    try:
        assert client.post("/settings/darstellung", data={"page_layout": "nope"}).status_code == 400
        assert client.post("/settings/darstellung", data={"page_layout": "wide"}).status_code == 200
        assert app_index.get_setting("page_layout") == "wide"
        assert WIDE_ATTR in client.get("/uebersicht").text
        form = client.post("/settings/darstellung", data={"page_layout": "standard"})
        assert form.status_code == 200 and 'id="page-layout-input"' in form.text
        assert WIDE_ATTR not in client.get("/uebersicht").text
    finally:
        if saved is not None:
            app_index.set_setting("page_layout", saved)
        else:
            app_index._conn.execute("DELETE FROM settings WHERE key = 'page_layout'")
            app_index._conn.commit()


def test_default_is_standard_without_attribute(client) -> None:
    from app.main import index as app_index

    app_index._conn.execute("DELETE FROM settings WHERE key = 'page_layout'")
    app_index._conn.commit()
    assert WIDE_ATTR not in client.get("/uebersicht").text


def test_setting_is_part_of_the_selective_restore() -> None:
    from app.storage.restore_selective import GENERAL_SETTINGS

    assert "page_layout" in dict(GENERAL_SETTINGS)
    assert (APP / "main.py").read_text(encoding="utf-8").count("page_layout.") >= 3


def test_precise_mode_uses_four_columns_on_tablets() -> None:
    """Phase 2: zwischen 521 und 820px nicht sechs schmale Spalten, in beiden Kopien der Rasterregeln."""
    blocks = []
    for name in ("dashboard_detail.css", "entities.css"):
        css = (PAGE_CSS / name).read_text(encoding="utf-8")
        start = css.index("@media (min-width:521px) and (max-width:820px){")
        block = css[start: css.index("\n  }", start)]
        assert ".dashboard-grid.is-precise{grid-template-columns:repeat(4,minmax(0,1fr));}" in block
        spans = [int(n) for n in re.findall(r"grid-column:span (\d+)", block)]
        assert spans and max(spans) <= 4, name
        # Der Block für Telefone (eine Spalte) bleibt unverändert und kommt danach.
        assert css.index("@media (max-width:520px){", start) > start
        blocks.append(block)
    assert blocks[0] == blocks[1]


WIDE_TEMPLATES = {"charts", "tables", "table_editor", "chart_editor", "entities_list", "dashboard_detail", "entities", "dashboards",
                  "energiedashboard", "wetterdashboard", "housekeeping", "import", "data_quality", "incidents", "entity_detail", "entity_config", "cleanup", "statistik", "statistik_index", "export", "backup", "logs",
                  "backup_restore", "entity_categories", "selection_overview", "dashboard_editor",
                  "selection"}


def test_only_the_planned_pages_opt_into_the_wide_frame() -> None:
    """Exakt die Seiten aus dem Plan; Formulare und Einstellungen bleiben schmal."""
    found = {
        path.stem for path in TEMPLATES.glob("*.html")
        if re.search(r'class="page page-wide[ "]', path.read_text(encoding="utf-8"))
    }
    assert found == WIDE_TEMPLATES
    for name in ("settings", "selection_confirm", "selection_job"):
        assert "page-wide" not in (TEMPLATES / f"{name}.html").read_text(encoding="utf-8")


def test_wide_frame_rules_apply_only_at_1200px_and_center_narrow_pages() -> None:
    css = APP_CSS.read_text(encoding="utf-8")
    block = css[css.index("@media (min-width:1200px){\n  :root[data-page-layout=\"wide\"]{--page-max:1920px;}"):]
    block = block[: block.index("\n}")]
    assert '.page:not(.page-wide)' in block and ".rw-bar-in" in block
    assert "max-width:var(--page-narrow)" in block and "margin-left" not in block
    # Der Chart-Editor bekommt die höhere Fläche nur im Schalter-Block.
    editor = (PAGE_CSS / "chart_editor.css").read_text(encoding="utf-8")
    assert editor.count("#chart{height:max(420px,min(33vw,640px));}") == 1
    assert "#chart{width:100%;height:420px;max-width:100%;}" in editor


def test_dashboard_width_and_row_height_rules_live_in_the_switch_block() -> None:
    css = (PAGE_CSS / "dashboard_detail.css").read_text(encoding="utf-8")
    assert "cqw" not in css  # container-type auf .dgroup/.dashboard-grid prüft der Test oben
    assert css.count("--dash-max:1440px") == 1 and css.count("--dash-row-factor:.58") == 1
    start = css.index("@media (min-width:1200px){\n  :root[data-page-layout=\"wide\"]{--dash-max")
    block = css[start:]
    assert block.count("grid-auto-rows") == 2
    # Außerhalb des Schalter-Blocks bleibt die Zeilenhöhe wie bisher an der Schriftgröße.
    assert "grid-auto-rows:var(--dashboard-row-height)" in css[:start]
    assert "max(var(--dashboard-row-height)" in block


def test_energy_and_weather_pages_use_the_full_width_inside_the_switch_block() -> None:
    for name, root in (("energiedashboard", "#energiedashboard-root"), ("wetterdashboard", "#wetter-root")):
        css = (PAGE_CSS / f"{name}.css").read_text(encoding="utf-8")
        rule = f':root[data-page-layout="wide"] {root}{{max-width:none;}}'
        assert css.count(rule) == 1, name
        assert css[: css.index(rule)].rstrip().endswith("@media (min-width:1200px){"), name
    energy = (PAGE_CSS / "energiedashboard.css").read_text(encoding="utf-8")
    assert energy.count(':root[data-page-layout="wide"] .edash-kpi-row .edash-kpi-button:nth-last-child(-n+2)[data-tooltip]::after{left:auto;right:0;}') == 1
    js = (STATIC / "js" / "energiedashboard.js").read_text(encoding="utf-8")
    assert "sankeyWideMinHeight" in js and "isWideLayout() && wrap ? wrap.clientWidth / 3 : 0" in js


def test_chart_heights_grow_only_inside_the_1500px_switch_block() -> None:
    for name, root in (("energiedashboard", "#energiedashboard-root"), ("wetterdashboard", "#wetter-root")):
        css = (PAGE_CSS / f"{name}.css").read_text(encoding="utf-8")
        start = css.index("@media (min-width:1500px){\n  :root[data-page-layout=\"wide\"] " + root + " .wt-chart{height:340px;}")
        block = css[start: css.index("\n}", start)]
        assert block.count("height:") >= 3 and all(f"{root} " in line for line in block.splitlines()[1:])
    assert ':root[data-page-layout="wide"] #wetter-root .wt-table{min-width:100%;}' in (PAGE_CSS / "wetterdashboard.css").read_text(encoding="utf-8")
    assert ':root[data-page-layout="wide"] #wetter-root .wt-days{grid-template-columns:repeat(7,minmax(0,1fr));}' in (PAGE_CSS / "wetterdashboard.css").read_text(encoding="utf-8")


def test_overview_tiles_and_dashboard_list_show_at_most_five_per_row_only_in_the_switch_block() -> None:
    for name, sel, minimum in (("entities.css", ".ov-tiles", 230), ("dashboards.css", ".dash-grid", 240),
                              ("charts.css", ".chart-grid", 240), ("tables.css", ".chart-grid", 240)):
        css = (PAGE_CSS / name).read_text(encoding="utf-8")
        rule = (f':root[data-page-layout="wide"] {sel}{{grid-template-columns:repeat(auto-fill,'
                f'minmax(max({minimum}px, calc((100% - 4 * 14px) / 5)),1fr));}}')
        assert css.count(rule) == 1, name
        assert css[: css.index(rule)].rstrip().endswith("@media (min-width:1500px){"), name


def test_consumer_share_card_stays_stacked_like_the_supply_card_in_the_switch_block() -> None:
    css = (PAGE_CSS / "energiedashboard.css").read_text(encoding="utf-8")
    rule = ':root[data-page-layout="wide"] .edash-verbraucher-card .edash-share-wrap{flex-direction:column;align-items:stretch;gap:14px;}'
    assert css.count(rule) == 1
    assert css[: css.index(rule)].count('#energiedashboard-root{max-width:none;}') == 1


def test_heating_month_table_shows_more_seasons_only_in_the_wide_layout() -> None:
    source = (APP / "static" / "js" / "wetter.js").read_text(encoding="utf-8")
    assert "dataset.pageLayout !== 'wide' || !WIDE_TABLE.matches) return 3;" in source
    assert "return WIDER_TABLE.matches ? 5 : 4;" in source
    assert "info.periods.slice(0, this.heatShownCount(heatSeasonCount()))" in source
    assert "(min-width:1200px)" in source and "(min-width:1440px)" in source


def test_heating_chart_and_tiles_show_a_fifth_season_only_in_the_wide_layout() -> None:
    source = (APP / "static" / "js" / "wetter.js").read_text(encoding="utf-8")
    assert "dataset.pageLayout === 'wide' && WIDER_TABLE.matches ? 5 : 4" in source
    assert source.count("this.heatPeriods().slice(0, this.heatChartSeasons())") == 2


def test_heating_month_table_gets_even_columns_only_in_the_switch_block() -> None:
    css = (PAGE_CSS / "wetterdashboard.css").read_text(encoding="utf-8")
    rule = ':root[data-page-layout="wide"] #wetter-root .wt-heat-table{table-layout:fixed;width:100%;}'
    assert css.count(rule) == 1
    assert css[: css.index(rule)].rfind("@media (min-width:1200px){") > css[: css.index(rule)].rfind("@media (min-width:1500px){")
    assert ".wt-heat-table thead th.wt-dh{width:150px;}" in css


def test_import_page_opens_home_assistant_tab_by_default(client) -> None:
    """Ohne ?tab= ist Home Assistant der Startreiter; ein ausdrücklicher Reiter bleibt erhalten."""
    html = client.get("/import").text
    assert 'import-tab-btn active" id="tab-btn-ha"' in html
    assert 'import-tab-btn active" id="tab-btn-symcon"' in client.get("/import?tab=symcon").text


def test_backup_page_splits_into_two_columns_only_from_1500px_in_the_wide_layout() -> None:
    """Links Import, Erstellen und Backups, rechts Verlauf und Rollbacks; nur wenn rechts eine Überschrift steht."""
    ready = (TEMPLATES / "_settings_backup_ready.html").read_text(encoding="utf-8")
    assert ready.index('class="backup-col backup-col-main"') < ready.index('{% include "_backup_table.html" %}') < ready.index('class="backup-col backup-col-log"')
    assert 'style="margin:24px 0 10px;"' not in ready
    css = (PAGE_CSS / "backup.css").read_text(encoding="utf-8")
    assert ".settings-panel .backup-h3{margin:24px 0 10px;}" in css  # .settings-panel h3 schlägt sonst die Klasse
    block = css[css.index("@media (min-width:1500px){"):]
    assert ':root[data-page-layout="wide"] #backup-status:has(.backup-col-log h3){display:grid;' in block


def test_logs_page_puts_both_settings_side_by_side_and_grows_the_log_only_in_the_wide_layout() -> None:
    css = (PAGE_CSS / "logs.css").read_text(encoding="utf-8")
    block = css[css.index("@media (min-width:1200px){"):]
    assert ':root[data-page-layout="wide"] .log-settings-section .settings-compact-list{display:grid;' in block
    assert ':root[data-page-layout="wide"] #log-output{height:max(560px, calc(100vh - 420px));}' in block
    assert "#log-output{box-sizing:border-box;width:100%;height:560px;" in css[: css.index("@media (min-width:1200px){")]


def test_restore_wizard_grows_its_action_bar_and_uses_single_line_rows_only_in_the_wide_layout() -> None:
    """Die Aktionsleiste stand mittig unter der breiten Tabelle; die Entitätsauswahl zeigt ab 1.500 px einzeilige Zeilen."""
    css = (PAGE_CSS / "backup_restore.css").read_text(encoding="utf-8")
    wide = css[css.index("@media (min-width:1200px){"):]
    assert ':root[data-page-layout="wide"] .page-wide .rw-bar-in{max-width:var(--page-max);}' in wide
    assert '@media (min-width:1500px){\n  :root[data-page-layout="wide"] [data-kind="entities"] .rw-table :is(.rw-id,.rw-span){display:inline;' in wide
    assert ".rw-id{display:block;" in css[: css.index("@media (min-width:1200px){")]


def test_dashboard_editor_splits_into_columns_only_in_the_wide_layout() -> None:
    """Breit: Karte bis 1.360 px mit zwei Spalten; das neue Dashboard (nur Namensfeld) bleibt 840 px schmal."""
    page = (TEMPLATES / "dashboard_editor.html").read_text(encoding="utf-8")
    cols = page.index('<div class="dash-editor-cols">')
    assert cols < page.index('{{ _("Layout") }}') and page.index('{% include "_dashboard_overview_options.html" %}') < page.index('<div class="save-row">')
    css = (PAGE_CSS / "dashboard_editor.css").read_text(encoding="utf-8")
    wide = css[css.index("@media (min-width:1200px){"):]
    assert ':root[data-page-layout="wide"] .dash-editor-card:has(.dash-editor-cols > *){max-width:1360px;}' in wide
    assert ".dash-editor-cols:has(.overview-options){grid-template-rows:auto 1fr;}" in wide
    assert ".dash-editor-card{max-width:840px;}" in css[: css.index("@media (min-width:1200px){")]


def test_selection_topic_tiles_have_three_fixed_rows_so_all_share_one_height() -> None:
    """Hinter dem Namen brach „sensibel“ in eine eigene Zeile um; jetzt drei feste Zeilen mit großer Zahl in der Mitte."""
    page = (TEMPLATES / "selection.html").read_text(encoding="utf-8")
    top, found, foot = (page.index(f'<span class="sel-tile-{part}') for part in ("top", "found", "foot"))
    assert top < found < foot
    assert '<span class="sel-tile-name" title="{{ tile.label }}">{{ tile.label }}</span>' in page
    assert '{{ _("gefunden") }}{% if tile.sensitive %}<span class="sel-badge sel-badge-warn">' in page
    css = (PAGE_CSS / "selection.css").read_text(encoding="utf-8")
    assert "white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" in css[css.index(".sel-tile-name{"):]
    assert ".sel-tile-found .sel-badge{align-self:center;margin-left:auto;" in css
