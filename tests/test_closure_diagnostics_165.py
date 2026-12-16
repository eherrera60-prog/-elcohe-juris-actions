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
        return {'status': 'DOCUMENT_RECOVERED', 'content': b'%PDF-test'} if url == m.ALTERNATE_LAWS['39-25'][-1] else {'status': 'SOURCE_ACCESS_FAILED'}
    monkeypatch.setattr(m, 'recover_document', recover)
    monkeypatch.setattr(m, '_read_cached_pdf', lambda *a: None)
    monkeypatch.setattr(m, '_store_cached_pdf', lambda *a: None)
    monkeypatch.setattr(m, 'extract_thematic_law', lambda *a: [{'article': '49', 'verified': False}])
    diagnostics = []
    result = asyncio.run(m.recover_single_law('Ley 39-25 artículo 49', '39-25', ['49'], diagnostics))
    assert calls == [m.KNOWN_LAWS['39-25'], *m.ALTERNATE_LAWS['39-25']]
    assert result == [{'article': '49', 'verified': False}]
    assert diagnostics[0]['status'] == 'SOURCE_ACCESS_FAILED'


def test_explicit_multi_law_public_recovery(monkeypatch):
    import asyncio
    import public_legislative_sources_165 as m
    calls = []
    async def recover(query, number, articles, diagnostics):
        calls.append((number, articles))
        return [{'instrument_number': number, 'article': a} for a in articles]
    monkeypatch.setattr(m, 'recover_single_law', recover)
    result = asyncio.run(m.recover_numbered_law('Artículo 49 de la Ley 39-25 y artículos 1 y 44 de la Ley 834-78'))
    assert calls == [('39-25', ['49']), ('834-78', ['1', '44'])]
    assert len(result) == 3


def test_ambiguous_multi_law_public_recovery():
    import asyncio
    from public_legislative_sources_165 import recover_numbered_law
    diagnostics = []
    assert asyncio.run(recover_numbered_law('Artículos 1 y 44 de la Ley 834-78 y Ley 39-25', diagnostics)) == []
    assert diagnostics == [{'status': 'AMBIGUOUS_OR_UNSUPPORTED_ARTICLE_ASSOCIATION'}]


def test_electoral_title_before_number():
    pages = [{'page': 1, 'text': 'Ley Orgánica del Tribunal Superior Electoral\nNúm. 39-25\nArtículo 49.- Texto propio.\nArtículo 50.- Vigencia.'}]
    scoped = gazette_scope(pages, KNOWN_LAWS['39-25'], '39-25')
    assert 'Artículo 49' in scoped[0]['text']


def test_unresolved_historical_reference_keeps_authorized_pages(monkeypatch):
    import normative_registry_165 as r
    ref = {'instrument_type': 'ley', 'instrument_number': '834', 'article': '44'}
    monkeypatch.setattr(r, '_retrieve_normative_context_base', lambda *a: {'items': [], 'unresolved_references': [ref], 'status': 'ARTICLE_NOT_LOCATED'})
    actor = {'role': 'admin', 'sub': 'test'}
    def recover(query, received_actor, limit):
        assert received_actor is actor
        assert query == 'Ley 834'
        return [{'instrument_type': 'ley', 'instrument_number': '834', 'version_id': 19, 'page': 11, 'text': 'OCR pendiente', 'article_verified': False}, {'instrument_type': 'ley', 'instrument_number': '845', 'version_id': 18, 'page': 1}]
    monkeypatch.setattr(r, 'recover_normative_page_candidates', recover)
    result = r.retrieve_normative_context('Artículo 44 de la Ley 834-78', actor)
    assert result['status'] == 'DOCUMENTARY_PAGE_CANDIDATES_RECOVERED'
    assert result['unresolved_references'] == [ref]
    assert len(result['page_candidates']) == 1
    assert not result['page_candidates'][0]['article_verified']
