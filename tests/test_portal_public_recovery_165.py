"""Exercise the actual portal handler with isolated dependencies, no network or DB."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import AsyncMock
from urllib.parse import parse_qs
import secrets
import sys
from html import escape


def test_context_only_recovers_public_evidence_without_generation(monkeypatch):
    source = Path(__file__).resolve().parents[1] / 'web_client_165.py'
    tree = ast.parse(source.read_text())
    handler = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'portal_context')
    handler.decorator_list = []
    engine = ModuleType('legal_engine_165')
    engine.prepare_context_integrated = AsyncMock(side_effect=lambda query, mode, *a, **kw: {'mode': mode, 'public_document_extracts': [] if mode == 'ADVERSARIAL' else [{'article': '44'}]})
    bridge = ModuleType('public_normative_bridge_165')
    bridge.recover_public_articles = AsyncMock(return_value=[{'article': '44'}])
    monkeypatch.setitem(sys.modules, 'legal_engine_165', engine)
    monkeypatch.setitem(sys.modules, 'public_normative_bridge_165', bridge)
    ns = dict(Request=object, active_session=AsyncMock(return_value={'csrf':'x','token':'t'}),
              require_active_user=AsyncMock(return_value={'role':'admin'}), parse_qs=parse_qs,
              secrets=secrets, APP_MODES={'PROFESIONAL':1,'ADVERSARIAL':1},
              app_page=lambda x:x, render_context=lambda result,actor:result)
    exec(compile(ast.Module(body=[handler],type_ignores=[]),str(source),'exec'),ns)
    async def run(mode):
        async def stream():
            yield ('csrf=x&mode='+mode+'&q=Ley+834').encode()
        return await ns['portal_context'](SimpleNamespace(headers={'content-type':'application/x-www-form-urlencoded'},stream=stream))
    result=asyncio.run(run('PROFESIONAL'))
    assert result['public_document_extracts']==[{'article':'44'}]
    assert 'generation_pilot' not in result
    bridge.recover_public_articles.assert_not_awaited()
    result=asyncio.run(run('ADVERSARIAL'))
    assert result['public_document_extracts']==[]
    assert bridge.recover_public_articles.await_count==0
