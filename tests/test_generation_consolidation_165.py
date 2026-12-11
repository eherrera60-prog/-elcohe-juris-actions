import asyncio
import legal_generation_165 as g
from web_client_165 import render_context


def test_quota_fail_closed(monkeypatch):
    monkeypatch.setattr(g, 'configured', lambda: True)
    def fail():
        raise RuntimeError('storage unavailable')
    monkeypatch.setattr(g, 'reserve_attempt', fail)
    result = asyncio.run(g.generate_pilot({'query':g.PUBLIC_TOPICS[2], 'mode':'DOCENTE'}, {'role':'admin'}, True))
    assert result['status'] == 'PILOT_QUOTA_UNAVAILABLE'
    assert not result['generation_executed']


def test_quota_limit(monkeypatch):
    monkeypatch.setattr(g, 'configured', lambda: True)
    monkeypatch.setattr(g, 'reserve_attempt', lambda: False)
    assert asyncio.run(g.generate_pilot({'query':g.PUBLIC_TOPICS[2]}, {'role':'admin'}, True))['status'] == 'PILOT_LIMIT'


def test_render_generated():
    result = {'generation_pilot': {'status':'PILOT_GENERATED','generation_executed':True,'text':'<script>','evidence_ids':['id']}, 'legal_audit':{'evidence_catalog':{'id':{'record':{'title':'Ley 845','article':'1'}}}}}
    html = render_context(result, {'role':'admin'})
    assert 'Orientación externa generada' in html
    assert 'Ley 845 · artículo candidato 1' in html
    assert '<script>' not in html
    assert 'Orientación generativa piloto' not in render_context(result, {'role':'user'})
