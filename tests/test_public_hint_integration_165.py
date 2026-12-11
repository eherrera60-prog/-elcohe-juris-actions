import asyncio
import legal_generation_165 as g
import juris_164 as j


def test_public_hint_independent_of_private_catalog():
    context = {'query': g.PUBLIC_TOPICS[2]}
    items = g.draft_evidence_payload(context)
    assert len(items) == 1
    hint = items[0]
    assert hint['article_candidate'] == '1384'
    assert hint['verified'] is False
    assert hint['reference_kind'] == 'PUBLIC_SEARCH_HINT'
    assert 'text' not in hint
    assert g.validate_output({'text': 'Referencia para cotejo', 'evidence_ids': [hint['id']]}, items, draft=True) is None
    assert g.draft_evidence_payload({'query': 'PRIVATE'}) == []


def test_scj_initial_timeout_is_not_no_results(monkeypatch):
    async def timeout(*args, **kwargs):
        raise asyncio.TimeoutError
    monkeypatch.setattr(j, '_search_scj_single_query', timeout)
    async def archive(*args):
        return {'status': 'NO_RESULTS_CONFIRMED', 'results': [], 'search_executed': True}
    monkeypatch.setattr(j, '_search_scj_official_archive', archive)
    result = asyncio.run(j.search_scj_candidates('responsabilidad civil'))
    assert result['status'] == 'TIMEOUT'
    assert result['search_executed'] is False
