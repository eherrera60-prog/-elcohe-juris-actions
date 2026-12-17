import ast
import asyncio
import secrets
import sys

from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs

import pytest
from fastapi import HTTPException
from web_client_165 import render_context

ROOT = Path(__file__).resolve().parents[1]


def portal_handler(monkeypatch, actor=None):
    tree = ast.parse(
        (ROOT / "web_client_165.py").read_text()
    )
    handler = next(
        n for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef)
        and n.name == "portal_context"
    )
    handler.decorator_list = []

    engine = ModuleType("legal_engine_165")
    engine.prepare_context_integrated = AsyncMock(
        return_value={
            "public_document_extracts": [],
            "legal_audit": {
                "evidence_catalog": {
                    "restricted": {
                        "record": {"text": "PRIVATE_SENTINEL"}
                    }
                }
            },
        }
    )
    engine.safe_normative_evidence = lambda q, a: {
        "items": [],
        "received_role": a["role"],
        "restricted": a["knowledge_read_restricted"],
    }

    monkeypatch.setitem(
        sys.modules, "legal_engine_165", engine
    )

    ns = dict(
        Request=object,
        HTTPException=HTTPException,
        active_session=AsyncMock(
            return_value={"csrf": "x", "token": "t"}
        ),
        require_active_user=AsyncMock(
            return_value=actor or {"role": "admin"}
        ),
        parse_qs=parse_qs,
        secrets=secrets,
        APP_MODES={
            m: m for m in (
                "PROFESIONAL", "DOCENTE",
                "INVESTIGACION", "REVISION",
                "ADVERSARIAL",
            )
        },
        app_page=lambda x, **kw: x,
        render_context=lambda result, actor: result,
    )

    exec(
        compile(
            ast.Module(body=[handler], type_ignores=[]),
            "portal_test",
            "exec",
        ),
        ns,
    )

    async def run(mode="PROFESIONAL", extra=""):
        async def stream():
            yield (
                "csrf=x&mode=" + mode +
                "&q=Ley+834" + extra
            ).encode()

        return await ns["portal_context"](
            SimpleNamespace(
                headers={
                    "content-type":
                    "application/x-www-form-urlencoded"
                },
                stream=stream,
            )
        )

    return engine, run


@pytest.mark.parametrize("mode", [
    "PROFESIONAL", "DOCENTE",
    "INVESTIGACION", "REVISION",
    "ADVERSARIAL",
])
def test_shared_default_limit(monkeypatch, mode):
    engine, run = portal_handler(monkeypatch)
    result = asyncio.run(run(mode))
    engine.prepare_context_integrated.assert_awaited_once_with(
        "Ley 834", mode, {"role": "admin"}, limit=6
    )
    assert "generation_pilot" not in result


def test_mcp_default_matches_portal():
    tree = ast.parse(
        (ROOT / "mcp_server.py").read_text()
    )
    handler = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef)
        and n.name == "prepare_legal_context"
    )
    args = handler.args.args
    defaults = handler.args.defaults
    values = dict(zip(
        [a.arg for a in args[-len(defaults):]],
        defaults,
    ))
    assert ast.literal_eval(values["limit"]) == 6


def test_invalid_generation_rejected(monkeypatch):
    engine, run = portal_handler(monkeypatch)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(run(extra="&generate=99"))
    assert exc.value.status_code == 422
    engine.prepare_context_integrated.assert_not_awaited()


def test_pilot_uses_separate_public_context(monkeypatch):
    import legal_generation_165 as generation
    import legal_audit_165 as audit

    monkeypatch.setattr(
        generation, "approved_query",
        lambda *a, **kw: "Ley 834",
    )

    async def generate(context, actor, **kw):
        assert "PRIVATE_SENTINEL" not in repr(context)
        assert context["normative_evidence"]["received_role"] == "user"
        assert context["normative_evidence"]["restricted"] is False
        assert actor["role"] == "admin"
        return {"generation_executed": False}

    monkeypatch.setattr(
        generation, "generate_pilot", generate
    )
    monkeypatch.setattr(
        audit, "prepare_audit",
        lambda context: {"evidence_catalog": {}},
    )

    engine, run = portal_handler(monkeypatch)
    result = asyncio.run(run(extra="&generate=1"))

    assert "PRIVATE_SENTINEL" in repr(result["legal_audit"])
    assert "generation_pilot" in result


def test_ordinary_user_cannot_generate_pilot(monkeypatch):
    import legal_generation_165 as generation

    generate = AsyncMock()
    monkeypatch.setattr(
        generation, "generate_pilot", generate
    )

    engine, run = portal_handler(
        monkeypatch, {"role": "user"}
    )
    result = asyncio.run(run(extra="&generate=1"))
    assert result["generation_pilot"]["status"] == "DISABLED"
    generate.assert_not_awaited()


def test_recovery_summary_and_unresolved_reference():
    result = {
        "mode": "PROFESIONAL",
        "normative_recovery_summary": {
            "status": "NO_DOCUMENTARY_CANDIDATES",
            "unresolved_references": [{
                "instrument_type": "reglamento",
                "instrument_number": "4-23",
                "article": "9999<script>",
            }],
        },
        "public_document_extracts": [],
    }

    html = render_context(result, {"role": "user"})

    assert "Resumen de recuperación normativa" in html
    assert "Referencia no resuelta" in html
    assert "9999" in html
    assert "<script>" not in html
    assert "Vigencia verificada: No" in html


def test_persistent_extraction_method_display():
    result = {
        "mode": "PROFESIONAL",
        "public_document_extracts": [{
            "title": "Reglamento de aplicación",
            "article": "123",
            "start_page": 54,
            "end_page": 54,
            "extraction_method": "DIRECT_TEXT",
            "text": "Texto documental candidato",
        }],
    }

    html = render_context(result, {"role": "user"})

    assert "DIRECT_TEXT" in html
    assert "123" in html
    assert "Texto documental candidato" in html
