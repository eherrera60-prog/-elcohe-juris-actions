import asyncio
import legal_generation_165 as g
from web_client_165 import render_context


def test_canonical_topic_only():
    topic = g.PUBLIC_TOPICS[2]
    assert g.canonical_public_topic('  '+topic.upper().rstrip('.')+'  ') == topic
    assert g.canonical_public_topic(topic+' expediente privado') is None
    assert g.canonical_public_topic('private') is None


def test_canonical_topic_quota(monkeypatch):
    monkeypatch.setattr(g, 'configured', lambda: True)
    monkeypatch.setattr(g, 'reserve_attempt', lambda: False)
    result = asyncio.run(g.generate_pilot({'query':g.PUBLIC_TOPICS[2].rstrip('.')}, {'role':'admin'}, True, draft=True))
    assert result['status'] == 'PILOT_LIMIT'


def test_candidate_source_metadata():
    result = {'jurisprudential_evidence':{'external_search':{'candidates':[{'court':'SCJ','decision_number':'16','discovery_title':'Boletín <x>','reported_decision_number':'Núm. 16','source_url':'https://transparencia.poderjudicial.gob.do/test.pdf'}]}}}
    html = render_context(result, {'role':'user'})
    assert 'Boletín &lt;x&gt;' in html and 'Núm. 16' in html
    assert 'Abrir documento localizado' in html
    assert 'pendientes de verificación' in html
