import legal_generation_165 as g

def test_open_query_opt_in(monkeypatch):
    q = 'La acción oblicua en derecho civil'
    monkeypatch.delenv('ELCOHE_GENERATION_OPEN_PUBLIC', raising=False)
    assert g.approved_query(q, {'role':'admin'}, draft=True) is None
    monkeypatch.setenv('ELCOHE_GENERATION_OPEN_PUBLIC','1')
    assert g.approved_query(q, {'role':'admin'}, draft=True) == q
    assert g.approved_query(q, {'role':'user'}, draft=True) is None
    assert g.approved_query(q, {'role':'admin'}) is None

def test_quota_bounds(monkeypatch):
    import pytest
    monkeypatch.setenv('ELCOHE_GENERATION_DAILY_LIMIT','20')
    assert g.daily_limit() == 20
    monkeypatch.setenv('ELCOHE_GENERATION_DAILY_LIMIT','101')
    with pytest.raises(ValueError): g.daily_limit()

def test_public_candidate_metadata_only():
    items = g.draft_evidence_payload({'public_jurisprudence_candidates':[{'court':'SCJ','decision_number':'NÚM. 16','date':'2008-11-05','text':'PRIVATE','party':'PRIVATE'}]})
    assert len(items)==1 and items[0]['verified'] is False
    assert 'PRIVATE' not in str(items)
