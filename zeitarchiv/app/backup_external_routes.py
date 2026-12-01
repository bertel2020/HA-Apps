"""Karte „Externes Ziel“ auf der Backup-Seite (BACKUP_EXTERN_KONZEPT.md).

Die Auswahl kommt aus den von Home Assistant eingebundenen Netzwerkspeichern
unter /share und /media (storage/backup_external.py) — es gibt bewusst kein
freies Pfadfeld. Kopieren und Aufräumen laufen im Backup-Worker
(background.py: external_transfer()); hier nur Einstellungen, Test und
„Erneut übertragen“."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .background import BackgroundService
from .formatting import format_size, format_time, format_timestamp
from .i18n import tr
from .storage import backup_external, webdav
from .storage.index import Index

TEST_STALL_SECONDS = 15.0
EXTERNAL_KEEP_OPTIONS = ("same", "never")


@dataclass(frozen=True)
class BackupExternalDependencies:
    index: Index
    templates: Jinja2Templates
    background: BackgroundService
    tz: object
    base_dir: Path
    backup_table_context: Callable[[], dict]


def create_backup_external_router(deps: BackupExternalDependencies) -> APIRouter:
    router = APIRouter()
    index = deps.index

    def mount_rows(selected: str) -> list[dict]:
        rows = []
        for entry in backup_external.list_mounts():
            used = None
            if entry.free_bytes is not None and entry.total_bytes:
                used = round(100 * (1 - entry.free_bytes / entry.total_bytes))
            rows.append({
                "path": str(entry.path),
                "kind": tr("Share") if entry.kind == "share" else tr("Medien"),
                "mounted": entry.mounted,
                "source": entry.source or "",
                "free": format_size(entry.free_bytes) if entry.free_bytes is not None else "",
                "total": format_size(entry.total_bytes) if entry.total_bytes is not None else "",
                "used_percent": used,
                "selected": str(entry.path) == selected,
            })
        return rows

    def last_transfer() -> dict | None:
        for row in index.list_backup_jobs(20):
            if row["external_status"] in ("ok", "failed"):
                ts = row["external_finished_at"]
                return {
                    "status": row["external_status"],
                    "when": f"{format_timestamp(ts, deps.tz)} {format_time(ts, deps.tz)}" if ts else "—",
                    "size": format_size(row["size_bytes"]) if row["size_bytes"] else "",
                    "target": row["external_target"] or "",
                    "error": row["external_error"] or "",
                }
        return None

    def card_context(message: str | None = None, error: str | None = None) -> dict:
        config = backup_external.load_config(index)
        mounts = mount_rows(config.mount)
        return {
            "ext": {
                "type": config.type if config.type in ("off", "dir", "webdav") else "off",
                "webdav_url": config.webdav_url,
                "webdav_user": config.webdav_user,
                "webdav_verify_tls": config.webdav_verify_tls,
                "webdav_password_set": bool(backup_external.load_webdav_password(deps.base_dir)),
                "mount": config.mount,
                "subfolder": config.subfolder,
                "keep": config.keep if config.keep in EXTERNAL_KEEP_OPTIONS else "same",
                "mounts": mounts,
                "usable": [m for m in mounts if m["mounted"]],
                "last": last_transfer(),
                "message": message,
                "error": error,
            },
        }

    def card(request: Request, **kwargs) -> HTMLResponse:
        return deps.templates.TemplateResponse(request, "_backup_external.html", card_context(**kwargs))

    @router.get("/backup/external", response_class=HTMLResponse)
    def external_card(request: Request) -> HTMLResponse:
        return card(request)

    def webdav_settings(url: str, user: str, insecure: str) -> backup_external.ExternalConfig:
        try:
            normalized = webdav.validate_url(url)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return backup_external.ExternalConfig(
            type="webdav", webdav_url=normalized, webdav_user=user.strip(), webdav_verify_tls=insecure != "1",
        )

    def refuse_unsafe_password_target(config: backup_external.ExternalConfig) -> None:
        """Der Test sendet das WebDAV-Passwort aus den Add-on-Optionen an die Adresse aus dem Formular. Das passiert
        nur, wenn die Adresse nichts verrät: unverändert gespeichert (so hat der Nutzer sie bewusst eingerichtet,
        etwa ein NAS im Heimnetz über http) oder https mit Zertifikatsprüfung. Alles andere — eine neue http-Adresse
        oder https ohne Prüfung — würde das Passwort im Klartext oder an einen beliebigen Mithörer geben
        (Code-Review B-N5)."""
        saved = backup_external.load_config(index)
        is_saved = (
            saved.webdav_url == config.webdav_url
            and saved.webdav_user == config.webdav_user
            and saved.webdav_verify_tls == config.webdav_verify_tls
        )
        if is_saved or (config.webdav_url.startswith("https://") and config.webdav_verify_tls):
            return
        raise ValueError(tr("Das Passwort wird nur an gespeicherte Adressen oder an https-Adressen mit Zertifikatsprüfung gesendet. Bitte die Adresse zuerst speichern und danach testen."))

    @router.post("/backup/external", response_class=HTMLResponse)
    def external_save(
        request: Request,
        external_type: str = Form("off"),
        external_mount: str = Form(""),
        external_subfolder: str = Form(""),
        external_keep: str = Form("same"),
        external_url: str = Form(""),
        external_user: str = Form(""),
        external_insecure: str = Form(""),
    ) -> HTMLResponse:
        if external_type not in ("off", "dir", "webdav"):
            raise HTTPException(status_code=400, detail=tr("Ungültiges Ziel"))
        if external_keep not in EXTERNAL_KEEP_OPTIONS:
            raise HTTPException(status_code=400, detail=tr("Ungültige Aufbewahrung"))
        if external_type == "dir":
            try:
                subfolder = backup_external.validate_subfolder(external_subfolder)
                backup_external.resolve_target(external_mount, subfolder)
            except (ValueError, backup_external.ExternalTargetError) as exc:
                return card(request, error=str(exc))
            index.set_setting("backup_external_mount", external_mount)
            index.set_setting("backup_external_subfolder", subfolder)
        elif external_type == "webdav":
            try:
                config = webdav_settings(external_url, external_user, external_insecure)
            except ValueError as exc:
                return card(request, error=str(exc))
            index.set_setting("backup_external_webdav_url", config.webdav_url)
            index.set_setting("backup_external_webdav_user", config.webdav_user)
            index.set_setting("backup_external_webdav_verify_tls", "1" if config.webdav_verify_tls else "0")
        index.set_setting("backup_external_type", external_type)
        index.set_setting("backup_external_keep", external_keep)
        return card(request, message=tr("Gespeichert."))

    @router.post("/backup/external/test", response_class=HTMLResponse)
    def external_test(
        external_type: str = Form("dir"),
        external_mount: str = Form(""),
        external_subfolder: str = Form(""),
        external_url: str = Form(""),
        external_user: str = Form(""),
        external_insecure: str = Form(""),
    ) -> HTMLResponse:
        """Schreibt, liest und löscht eine Testdatei auf dem gewählten Ziel."""
        try:
            if external_type == "webdav":
                config = webdav_settings(external_url, external_user, external_insecure)
                refuse_unsafe_password_target(config)

                def work(beat):
                    return backup_external.webdav_client(config, deps.base_dir).check(beat)
            else:
                subfolder = backup_external.validate_subfolder(external_subfolder)

                def work(beat):
                    target = backup_external.resolve_target(external_mount, subfolder)
                    return backup_external.check_target(target, beat)

            result = backup_external.run_with_watchdog(work, stall_seconds=TEST_STALL_SECONDS, poll_seconds=0.1)
        except (ValueError, backup_external.ExternalTargetError, webdav.WebDavError, OSError) as exc:
            return HTMLResponse(
                f'<div class="ext-result bad" role="alert">{_escape(str(exc))}</div>'
            )
        free = result.get("free_bytes")
        text = tr("Testdatei geschrieben, gelesen und gelöscht.")
        if free is not None:
            text += " " + tr("{free} frei.", free=format_size(free))
        return HTMLResponse(f'<div class="ext-result ok" role="status">{_escape(text)}</div>')

    @router.post("/backup/external/retry/{filename}", response_class=HTMLResponse)
    def external_retry(request: Request, filename: str) -> HTMLResponse:
        started = deps.background.retry_external(filename)
        if not started:
            raise HTTPException(status_code=409, detail=tr("Übertragung konnte nicht gestartet werden"))
        return deps.templates.TemplateResponse(request, "_backup_table.html", deps.backup_table_context())

    return router


def _escape(text: str) -> str:
    from markupsafe import escape

    return str(escape(text))
