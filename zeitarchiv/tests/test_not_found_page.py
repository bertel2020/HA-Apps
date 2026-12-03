"""Unbekannte Adressen: Der Browser bekommt eine Seite mit Navigation, Skripte, htmx und Integration weiter JSON."""

from __future__ import annotations

BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}


def test_browser_gets_a_page_for_unknown_addresses(client) -> None:
    for path in ("/charts/999999", "/gibt-es-nicht"):
        resp = client.get(path, headers=BROWSER)
        assert resp.status_code == 404
        assert resp.headers["content-type"].startswith("text/html")
        assert "topnav" in resp.text
        assert "/uebersicht" in resp.text
        assert '"detail"' not in resp.text
        assert "Content-Security-Policy" in resp.headers


def test_scripts_and_htmx_keep_the_json_answer(client) -> None:
    for headers in ({}, {"Accept": "application/json"}, {**BROWSER, "HX-Request": "true"}):
        resp = client.get("/charts/999999", headers=headers)
        assert resp.status_code == 404
        assert resp.json()["detail"]


def test_other_errors_stay_json_even_for_browsers(client) -> None:
    resp = client.post("/gibt-es-nicht", headers=BROWSER)
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
