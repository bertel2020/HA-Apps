"""Code-Review 2026-11-30, B-M9 (Rest): Keine Route arbeitet auf dem Event-Loop, nur weil sie ein Formular liest.

Die Routen waren ``async``, weil ``request.form()`` ein ``await`` braucht. Alles danach — ``_require_entity()``,
Einstellungen schreiben, ``TemplateResponse`` (die Kontextprozessoren lesen den Index) — lief dann auf dem Loop und
hielt bei gesperrtem Index (bis 8 s) auch ``/api/write`` und den Healthcheck an. Jetzt liest eine Abhängigkeit das
Formular, die Route ist ein normales ``def`` und läuft im Threadpool."""

from __future__ import annotations

import ast

import pytest
from _paths import APP

BLOCKING_PREFIXES = (
    "index.", "_background.", "_backup_context", "notices_mod.", "_collect_all_notices", "_require_entity",
    "_settings_notices_context", "templates.TemplateResponse", "storage_coordinator.", "cleanup.", "cleanup_stats.",
    "_rows_form_common", "_notices_context", "_debug_tools_context",
)


def _main_tree() -> ast.Module:
    return ast.parse((APP / "main.py").read_text(encoding="utf-8"))


def _route_name(node: ast.AST) -> bool:
    return any(
        isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in {"get", "post", "put", "delete"}
        and isinstance(d.func.value, ast.Name) and d.func.value.id == "app"
        for d in getattr(node, "decorator_list", [])
    )


def _outside_nested(node: ast.AST) -> set[str]:
    nested = {
        id(inner) for child in ast.walk(node) if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child is not node
        for inner in ast.walk(child)
    }
    return {
        ast.unparse(call.func) for call in ast.walk(node)
        if isinstance(call, ast.Call) and id(call) not in nested
    }


def test_no_async_route_does_blocking_work_on_the_event_loop() -> None:
    offenders = {}
    for node in ast.walk(_main_tree()):
        if isinstance(node, ast.AsyncFunctionDef) and _route_name(node):
            blocking = sorted(call for call in _outside_nested(node) if call.startswith(BLOCKING_PREFIXES))
            if blocking:
                offenders[node.name] = blocking
    assert offenders == {}


@pytest.mark.parametrize("name", [
    "settings_tips_enabled", "settings_tips_hide", "settings_trace_start", "update_entity_config", "delete_rows",
    "undo_rows", "undo_preview", "duplicates_preview", "repetitions_preview", "repetitions_delete",
    "counter_returning_delete",
])
def test_routes_that_only_read_a_form_are_plain_functions_with_a_form_dependency(name: str) -> None:
    function = next(
        node for node in ast.walk(_main_tree())
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )
    assert isinstance(function, ast.FunctionDef), f"{name} ist noch async"
    assert "Depends(_read" in ast.unparse(function.args), name
    assert "await" not in ast.unparse(function)


def test_the_form_dependencies_read_the_form_on_the_loop_and_keep_the_field_limit() -> None:
    source = (APP / "main.py").read_text(encoding="utf-8")
    assert "async def _read_form(request: Request) -> FormData:" in source
    assert "await request.form(max_fields=MAX_FORM_FIELDS)" in source


def test_the_converted_routes_still_answer(client) -> None:
    assert client.post("/settings/tips-enabled", data={"tips_enabled": "1"}).status_code == 200
    assert client.post("/settings/tips-enabled", data={"tips_enabled": "x"}).status_code == 400
    assert client.post("/settings/logging/trace/start", data={"entity_id": ""}).status_code == 400
    assert client.post("/entities/sensor.gibt_es_nicht/config", data={"resolution": "5min"}).status_code == 404
    assert client.post("/entities/sensor.gibt_es_nicht/rows/delete", data={"ts": "1:2"}).status_code == 404
    assert client.post("/entities/sensor.gibt_es_nicht/rows/duplicates/preview", data={}).status_code == 404


def test_the_row_selection_still_accepts_more_than_a_thousand_fields(client) -> None:
    """Ohne das höhere Feldlimit scheiterte der Request schon beim Lesen des Formulars mit 400 (Starlette: 1000 Felder
    je Multipart-Formular)."""
    fields = [("ts", (None, f"{1_700_000_000 + i}:1.0")) for i in range(1200)]
    assert client.post("/entities/sensor.gibt_es_nicht/rows/delete", files=fields).status_code == 404
    assert client.post("/entities/sensor.gibt_es_nicht/rows/undo", files=fields).status_code == 400  # normales Limit
