"""Code-Review 2026-11-30, B-N5: „Verbindung testen“ schickt das WebDAV-Passwort nur an Adressen, denen es zusteht.

Der Test las die Adresse aus dem Formular, das Passwort aber aus den Add-on-Optionen und sendete es an jede
eingegebene Adresse — auch über ``http://`` oder an ein https-Ziel ohne Zertifikatsprüfung. Jetzt geht das Passwort nur
an die gespeicherte Adresse (der Nutzer hat sie bewusst so eingerichtet) oder an eine unverschlüsselte, geprüfte
https-Adresse."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import backup_external_routes
from app.storage import backup_external
from app.storage.index import Index


class _Recorder:
    def __init__(self) -> None:
        self.clients: list[backup_external.ExternalConfig] = []

    def __call__(self, config, base_dir):
        self.clients.append(config)
        return SimpleNamespace(check=lambda beat: {"free_bytes": None})


@pytest.fixture()
def setup(tmp_path: Path, monkeypatch):
    index = Index(tmp_path / "index.sqlite")
    recorder = _Recorder()
    monkeypatch.setattr(backup_external, "webdav_client", recorder)
    deps = backup_external_routes.BackupExternalDependencies(
        index=index, templates=None, background=None, tz=None, base_dir=tmp_path, backup_table_context=dict,
    )
    app = FastAPI()
    app.include_router(backup_external_routes.create_backup_external_router(deps))
    with TestClient(app) as client:
        yield client, index, recorder
    index.close()


def _test(client, url: str, user: str = "roberto", insecure: str = "") -> str:
    return client.post("/backup/external/test", data={
        "external_type": "webdav", "external_url": url, "external_user": user, "external_insecure": insecure,
    }).text


def _save(index: Index, url: str, user: str = "roberto", verify_tls: bool = True) -> None:
    index.set_setting("backup_external_webdav_url", url)
    index.set_setting("backup_external_webdav_user", user)
    index.set_setting("backup_external_webdav_verify_tls", "1" if verify_tls else "0")


def test_an_unsaved_http_address_never_gets_the_password(setup) -> None:
    client, _index, recorder = setup
    html = _test(client, "http://angreifer.example/dav/")
    assert recorder.clients == []
    assert "zuerst speichern" in html


def test_an_https_address_without_certificate_check_is_treated_like_http(setup) -> None:
    client, _index, recorder = setup
    _test(client, "https://angreifer.example/dav/", insecure="1")
    assert recorder.clients == []


def test_the_saved_http_address_can_still_be_tested(setup) -> None:
    """Ein NAS im Heimnetz über http ist üblich: Wer die Adresse gespeichert hat, kann sie weiter testen."""
    client, index, recorder = setup
    _save(index, "http://nas.local/dav/")
    html = _test(client, "http://nas.local/dav/")
    assert [config.webdav_url for config in recorder.clients] == ["http://nas.local/dav/"]
    assert "ext-result ok" in html


def test_a_changed_user_or_address_counts_as_unsaved(setup) -> None:
    client, index, recorder = setup
    _save(index, "http://nas.local/dav/", user="roberto")
    _test(client, "http://nas.local/dav/", user="jemand-anders")
    _test(client, "http://nas.local/andere/")
    assert recorder.clients == []


def test_an_unsaved_verified_https_address_can_be_tested(setup) -> None:
    client, _index, recorder = setup
    html = _test(client, "https://cloud.example/dav/")
    assert [config.webdav_url for config in recorder.clients] == ["https://cloud.example/dav/"]
    assert "ext-result ok" in html


def test_a_saved_address_without_certificate_check_can_be_tested(setup) -> None:
    client, index, recorder = setup
    _save(index, "https://nas.local/dav/", verify_tls=False)
    _test(client, "https://nas.local/dav/", insecure="1")
    assert len(recorder.clients) == 1
