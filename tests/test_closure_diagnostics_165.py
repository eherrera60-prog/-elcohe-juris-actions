from legal_engine_165 import reconcile_public_normative_context
from public_legislative_sources_165 import gazette_scope, KNOWN_LAWS


def test_historical_pages_not_reported_as_absent():
    context = {'normative_evidence': {'status': 'DOCUMENTARY_PAGE_CANDIDATES_RECOVERED', 'page_candidates': [{'text': 'Texto histórico'}]}}
    reconcile_public_normative_context(context)
    summary = context['normative_recovery_summary']
    assert summary['status'] == 'DOCUMENTARY_PAGE_CANDIDATES_RECOVERED'
    assert summary['registry_page_candidate_count'] == 1
    assert not summary['official_source_verified']
    assert not summary['vigency_verified']


def test_electoral_gazette_without_heading_fails_closed():
    pages = [{'page': 1, 'text': 'Referencia a la Ley 39-25\nArtículo 49.- Texto de otra norma.'}]
    assert gazette_scope(pages, KNOWN_LAWS['39-25'], '39-25') == []


def test_electoral_gazette_stops_at_next_instrument():
    pages = [{'page': 1, 'text': 'Ley Orgánica núm. 39-25\nArtículo 48.- Texto propio.'},
             {'page': 2, 'text': 'Ley núm. 40-25\nArtículo 49.- Texto ajeno.'}]
    scoped = gazette_scope(pages, KNOWN_LAWS['39-25'], '39-25')
    assert 'Texto propio' in scoped[0]['text']
    assert not any('Texto ajeno' in p['text'] for p in scoped)


def test_alternate_institutional_edition_is_attempted(monkeypatch):
    import asyncio
    import public_legislative_sources_165 as m
    calls = []
    async def recover(url, **kwargs):
        calls.append(url)
        return {'status': 'DOCUMENT_RECOVERED', 'content': b'%PDF-test'} if url in m.ALTERNATE_LAWS['39-25'] else {'status': 'SOURCE_ACCESS_FAILED'}
    monkeypatch.setattr(m, 'recover_document', recover)
    monkeypatch.setattr(m, '_read_cached_pdf', lambda *a: None)
    monkeypatch.setattr(m, '_store_cached_pdf', lambda *a: None)
    monkeypatch.setattr(m, 'extract_thematic_law', lambda *a: [{'article': '49', 'verified': False}])
    diagnostics = []
    result = asyncio.run(m.recover_single_law('Ley 39-25 artículo 49', '39-25', ['49'], diagnostics))
    assert calls == [m.KNOWN_LAWS['39-25'], *m.ALTERNATE_LAWS['39-25']]
    assert result == [{'article': '49', 'verified': False}]
    assert diagnostics[0]['status'] == 'SOURCE_ACCESS_FAILED'
