from unittest.mock import Mock
import normative_registry_165 as r


def test_multiple_historical_candidates_are_retained_without_certification(monkeypatch):
    historical = {'status':'HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW',
                  'items':[{'article':'1','text':'a'}, {'article':'1','text':'b'}]}
    monkeypatch.setattr(r, 'retrieve_normative_evidence', Mock(side_effect=[
        historical, {'status':'ARTICLE_NOT_LOCATED','items':[]}]))
    result = r.retrieve_multiple_normative_evidence('Artículos 1 y 3 de la Ley 845-78', {'role':'admin','sub':'test'})
    assert result['status'] == 'MULTIPLE_REFERENCES_PARTIALLY_RECOVERED'
    assert len(result['items']) == 2
    assert result['unresolved_references'][0]['article'] == '3'
    for item in result['items']:
        assert item['historical_candidate_count'] == 2
        assert item['review_required'] and item['boundary_review_required']
        assert not item['article_verified'] and not item['official_source_verified']
        assert not item['vigency_verified'] and not item['legal_applicability_verified']
    assert 'article_verified' not in historical['items'][0]
