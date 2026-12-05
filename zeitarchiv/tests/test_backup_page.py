"""Backup-Seite: Verlauf, Warnungen nur im Zeitplan-Formular, Größen aus dem Cache, Prüfen behält die Liste."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from _paths import TEMPLATES


def test_history_translates_the_trigger_and_formats_the_duration() -> None:
    from app import backup_page
    from app.i18n import translate

    class FakeIndex:
        def list_backup_jobs(self, limit):
            assert limit == backup_page.HISTORY_LIMIT == 100
            return [
                {"trigger": "scheduled", "status": "success", "created_at": 2000.0, "started_at": 1000.0,
                 "finished_at": 1902.0, "size_bytes": 10, "error": None},
                {"trigger": "manual", "status": "failed", "created_at": 1000.0, "started_at": None,
                 "finished_at": None, "size_bytes": None, "error": "x"},
            ]

    from zoneinfo import ZoneInfo

    rows = backup_page.history(FakeIndex(), Path(tempfile.mkdtemp()), ZoneInfo("Europe/Berlin"))
    assert [translate(str(r["trigger"]), "en") for r in rows] == ["Schedule", "Manual"]
    assert rows[0]["duration_s"] == 902 and "15" in rows[0]["duration"] and rows[1]["duration"] == "—"
    assert translate("Wiederherstellung", "en") == "Restore"


def test_warnings_are_computed_only_for_the_schedule_form_and_the_size_is_cached(monkeypatch) -> None:
    import app.main as main
    from app import backup_page
    from app.storage import backup

    calls = []
    monkeypatch.setattr(backup, "estimate_size_bytes", lambda data_dir: calls.append(data_dir) or 1)
    monkeypatch.setattr(backup_page, "_source_size", {})
    main._backup_context()
    assert calls == []
    main._backup_context(with_warnings=True)
    main._backup_context(with_warnings=True)
    assert len(calls) == 1
    assert backup_page.source_size(main.DATA_DIR, now=10**9) == 1 and len(calls) == 2  # nach Ablauf neu gezählt


def test_rollback_size_is_counted_once_until_the_directory_changes(monkeypatch) -> None:
    from app.storage import backup

    data = Path(tempfile.mkdtemp())
    rollback = data / ".zeitarchiv-restore-rollback-20261201T120000Z"
    (rollback / "archive").mkdir(parents=True)
    (rollback / "index.sqlite").write_bytes(b"x" * 5)
    calls = []
    real = backup.estimate_size_bytes
    monkeypatch.setattr(backup, "estimate_size_bytes", lambda path: calls.append(path) or real(path))
    try:
        assert [r["size_bytes"] for r in backup.list_restore_rollback_details(data)] == [5]
        backup.list_restore_rollback_details(data)
        assert len(calls) == 1
        (rollback / "neu.txt").write_bytes(b"y")
        os.utime(rollback, ns=(1, 1))
        backup.list_restore_rollback_details(data)
        assert len(calls) == 2
    finally:
        shutil.rmtree(data)


def test_verify_keeps_sort_and_page_of_the_list(client, monkeypatch) -> None:
    import app.main as main

    seen = {}
    real = main._backup_list_context
    monkeypatch.setattr(main.backup, "resolve_backup_path", lambda directory, name: main.DATA_DIR / "index.sqlite")
    monkeypatch.setattr(main.backup, "validate_backup", lambda path: {"format_version": 1})
    monkeypatch.setattr(main, "_backup_list_context", lambda *a, **k: seen.update(args=a) or real(*a, **k))
    assert client.post("/backup/verify/x.zip?sort=size_bytes&dir=asc&page=2&page_size=20").status_code == 200
    assert seen["args"] == ("size_bytes", "asc", 2, 20)
    table = (TEMPLATES / "_backup_table.html").read_text(encoding="utf-8")
    assert "backup/verify/{{ b.filename }}?sort={{ backup_sort }}&dir={{ backup_dir }}&page={{ backup_pagination.page }}" in table


def test_backup_templates_keep_only_dynamic_inline_styles() -> None:
    for name in ("_settings_backup_schedule_form.html", "_settings_backup_ready.html"):
        assert 'style="' not in (TEMPLATES / name).read_text(encoding="utf-8"), name
    table = (TEMPLATES / "_backup_table.html").read_text(encoding="utf-8")
    assert table.count('style="') == 2  # Pager wie in den übrigen Tabellen-Templates
