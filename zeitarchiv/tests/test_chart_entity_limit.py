"""Ein Chart darf höchstens MAX_CHART_ENTITIES (50) Entitäten haben.

Eine einzelne Abfrage an /api/query-multi nimmt weiter nur MAX_MULTI_QUERY_ENTITIES (25): Chart-Seite, Kachel und Karte
laden ein großes Chart in Blöcken (test_series_loader_js.py, test_api_card.py). Tabellen laden in einer Abfrage und
bleiben deshalb bei 25.
"""

from _paths import APP, template_text

from app.limits import MAX_CHART_ENTITIES, MAX_MULTI_QUERY_ENTITIES

EDITOR_JS = (APP / "static/js/pages/chart_editor.js").read_text(encoding="utf-8")


def _body(count: int, name: str = "Grenze") -> dict:
    return {
        "name": name,
        "entity_ids": [f"sensor.grenze_{i}" for i in range(count)],
        "range_key": "day",
    }


def test_saving_more_entities_than_a_chart_may_have_is_refused(client) -> None:
    resp = client.post("/charts", json=_body(MAX_CHART_ENTITIES + 1))
    assert resp.status_code == 400
    assert str(MAX_CHART_ENTITIES) in resp.json()["detail"]


def test_saving_exactly_the_limit_works(client) -> None:
    assert client.post("/charts", json=_body(MAX_CHART_ENTITIES, "Grenze genau")).status_code == 200


def test_updating_to_more_entities_than_allowed_is_refused(client) -> None:
    chart_id = client.post("/charts", json=_body(1, "Grenze Update")).json()["id"]
    resp = client.post(f"/charts/{chart_id}", json=_body(MAX_CHART_ENTITIES + 1, "Grenze Update"))
    assert resp.status_code == 400


def test_a_chart_may_have_more_entities_than_one_query_or_a_table(client) -> None:
    assert (MAX_CHART_ENTITIES, MAX_MULTI_QUERY_ENTITIES) == (50, 25)
    ids = _body(MAX_MULTI_QUERY_ENTITIES + 1)["entity_ids"]
    assert client.get("/api/query-multi", params={"entity_ids": ",".join(ids)}).status_code == 413
    table = {"name": "Grenze Tabelle", "columns": [{"range_key": "day", "offset": 0, "label": "Heute"}],
             "rows": [{"row_type": "entity", "entity_ids": [entity_id], "label": entity_id} for entity_id in ids]}
    response = client.post("/tables", json=table)
    assert response.status_code == 400 and str(MAX_MULTI_QUERY_ENTITIES) in response.json()["detail"], response.text


def test_the_editor_gets_the_same_limit(client) -> None:
    assert f"const MAX_ENTITIES = {MAX_CHART_ENTITIES};" in client.get("/charts/new").text
    assert "const MAX_ENTITIES = " in template_text("chart_editor.html")
    assert "this.selectedEntityIds.length >= MAX_ENTITIES" in EDITOR_JS
    assert "this.selectedEntityIds.length > MAX_ENTITIES" in EDITOR_JS
