import asyncio
import json
import httpx
import legal_generation_165 as g
import normative_registry_165 as n


def test_draft_provider_contract(monkeypatch):
    monkeypatch.setenv('ELCOHE_GENERATION_ENABLED', '1')
    monkeypatch.setenv('ELCOHE_GENERATION_PROVIDER', 'openai')
    monkeypatch.setenv('ELCOHE_GENERATION_MODEL', 'test-model')
    monkeypatch.setenv('OPENAI_API_KEY', 'test-only')
    monkeypatch.setattr(g, 'reserve_attempt', lambda: True)
    original = httpx.AsyncClient
    state = {'finish': 'stop'}
    def handler(request):
        payload = json.loads(request.content)
        assert payload['max_completion_tokens'] == 2400
        assert payload['response_format'] == {'type': 'json_object'}
        assert payload['store'] is False
        assert 'PRIVATE' not in request.content.decode()
        return httpx.Response(200, json={'choices': [{'finish_reason': state['finish'], 'message': {'content': json.dumps({'text': 'Conceptos generales', 'evidence_ids': [], 'anchor_ids': []})}}]})
    monkeypatch.setattr(g.httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    context = {'query': g.PUBLIC_TOPICS[2], 'mode': 'DOCENTE', 'knowledge': {'items': ['PRIVATE']}}
    assert asyncio.run(g.generate_pilot(context, {'role': 'admin'}, True, draft=True))['generation_executed']
    state['finish'] = 'length'
    result = asyncio.run(g.generate_pilot(context, {'role': 'admin'}, True, draft=True))
    assert result['failure_reason'] == 'OUTPUT_LIMIT'
    assert not result['generation_executed']


def test_doctrinal_routing_preserves_permissions(monkeypatch):
    actor = {'role': 'user', 'sub': 'test', 'knowledge_read_restricted': False}
    calls = []
    def retrieve(query, received_actor):
        calls.append((query, received_actor))
        return {'status': 'NORMATIVE_DOCUMENT_NOT_FOUND', 'items': []}
    monkeypatch.setattr(n, '_retrieve_normative_context_base', retrieve)
    result = n.retrieve_normative_context(g.PUBLIC_TOPICS[2], actor)
    assert calls == [('Artículo 1384 del Código Civil', actor)]
    assert result['items'] == []
    assert result['legal_applicability_verified'] is False
    assert result['review_required'] is True
