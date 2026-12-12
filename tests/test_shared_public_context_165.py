import asyncio
from unittest.mock import AsyncMock
import legal_engine_165 as engine
import public_normative_bridge_165 as bridge


def test_shared_public_context(monkeypatch):
    recover = AsyncMock(return_value=[{'article': '44', 'verified': False}])
    monkeypatch.setattr(bridge, 'recover_public_articles', recover)
    context = {'normative_evidence': {'items': [{'text': 'restricted'}]}}
    asyncio.run(engine.attach_public_normative_context(context, 'Ley 834', 'PROFESIONAL'))
    recover.assert_awaited_once_with('Ley 834', [])
    assert context['public_document_extracts'] == [{'article': '44', 'verified': False}]
    assert context['normative_evidence']['items'][0]['text'] == 'restricted'
    asyncio.run(engine.attach_public_normative_context(context, 'private', 'ADVERSARIAL'))
    assert context['public_document_extracts'] == []
    assert recover.await_count == 1
