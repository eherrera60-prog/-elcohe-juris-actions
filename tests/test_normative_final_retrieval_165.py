from unittest.mock import Mock
import normative_registry_165 as r
import legal_audit_165 as audit

ACTOR = {'role': 'admin', 'sub': 'test'}
PAGE = {'instrument_type': 'ley', 'instrument_number': '834',
        'version_id': 1, 'document_sha256': 'a'*64, 'page': 1,
        'text': 'Texto OCR pendiente de cotejo', 'relevance': 0.0}

def test_instrument_only(monkeypatch):
    search = Mock(return_value=[PAGE])
    monkeypatch.setattr(r, 'search_normative_pages', search)
    index = Mock(side_effect=AssertionError('No requiere índice de artículos'))
    monkeypatch.setattr(r, 'search_normative_articles', index)
    result = r.retrieve_normative_context('Ley 834-78', ACTOR)
    assert result['page_retrieval_basis'] == 'INSTRUMENT_LOOKUP'
    assert result['page_candidates'][0]['retrieval_basis'] == 'INSTRUMENT_PAGE_CANDIDATE'
    assert not result['items']
    index.assert_not_called()

def test_unresolved_article(monkeypatch):
    monkeypatch.setattr(r, 'retrieve_normative_evidence', Mock(return_value={
        'status': 'INSTRUMENT_BOUNDARY_UNDETERMINED', 'items': []}))
    search = Mock(return_value=[PAGE])
    monkeypatch.setattr(r, 'search_normative_pages', search)
    result = r.retrieve_normative_context('Artículo 1 de la Ley 834-78', ACTOR)
    search.assert_called_once_with('Ley 834', ACTOR, 6)
    assert result['status'] == 'INSTRUMENT_BOUNDARY_UNDETERMINED'
    assert result['page_retrieval_basis'] == 'INSTRUMENT_LOOKUP_NOT_ARTICLE_MATCH'
    assert 'article' not in result['page_candidates'][0]

def test_page_audit_not_certified():
    context = {'normative_evidence': {'items': [], 'page_candidates': [PAGE]}}
    catalog = audit.build_evidence_catalog(context)
    identifier, entry = next(iter(catalog.items()))
    assert entry['kind'] == 'NORMATIVE_PAGE'
    assert not entry['permissions']['article_verified']
    assert audit.documentary_texts(entry) == []
    claims = [{'statement': 'Prueba', 'type': kind, 'evidence_ids': [identifier],
               'quotation': PAGE['text']} for kind in ('TEXTUAL_QUOTATION', 'NORMATIVE_VALIDITY')]
    result = audit.audit_claims(context, claims)
    assert [x['status'] for x in result['results']] == [
        'TEXTUAL_MATCH_NOT_ESTABLISHED', 'NORMATIVE_SOURCE_MISSING']
