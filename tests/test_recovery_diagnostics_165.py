import asyncio
import pytest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from juris_164 import search_scj_candidates
from normative_engine_165 import locate_article


def test_primary_error_preserves_archive_diagnostics():
    with patch('juris_164._search_scj_single_query', new=AsyncMock(side_effect=HTTPException(502, 'unavailable'))), patch('juris_164._scj_archive_for_query', new=AsyncMock(return_value={'status':'NO_RESULTS_CONFIRMED','search_executed':True,'results':[]})):
        with pytest.raises(HTTPException) as raised:
            asyncio.run(search_scj_candidates('cosas inanimadas'))
    assert raised.value.status_code == 502
    r = raised.value.detail
    assert r['status']=='ACCESS_FAILED' and r['http_status']==502
    assert r['archive_search']['search_executed'] and r['archive_search']['status']=='NO_RESULTS_CONFIRMED'


def test_archive_candidate_not_certified():
    with patch('juris_164._search_scj_single_query', new=AsyncMock(side_effect=HTTPException(502))), patch('juris_164._scj_archive_for_query', new=AsyncMock(return_value={'results':[{'decision_number':'16'}]})):
        r=asyncio.run(search_scj_candidates('cosas inanimadas'))
    assert r['status']=='CANDIDATES_FOUND' and r['primary_search']['http_status']==502
    assert not r['ratio_decidendi_verified'] and not r['legal_relevance_verified']


def test_historical_punctuation_boundary():
    p=[{'page':1,'text':'Art. 1.—Texto.\n| Art, 2.—Otro.\nArt. 3.—Final.'}]
    r=locate_article(p,'2',historical=True)
    assert r['count']==1 and r['candidates'][0]['text']=='| Art, 2.—Otro.'
    assert not r['article_verified']
    assert locate_article(p,'2')['count']==0


@pytest.mark.parametrize("detail", [
    {"status": "ACCESS_FAILED", "http_status": 403},
    {"status": "ACCESS_FAILED", "http_status": 404},
    {"status": "ACCESS_FAILED", "error_type": "ReadTimeout"},
    {"status": "ACCESS_FAILED", "error_type": "ConnectError"},
])
def test_primary_failure_contract_preserved(detail):
    with patch('juris_164._search_scj_single_query', new=AsyncMock(side_effect=HTTPException(502, detail))), patch('juris_164._scj_archive_for_query', new=AsyncMock(return_value={'status':'ACCESS_FAILED','search_executed':False,'results':[]})):
        with pytest.raises(HTTPException) as raised:
            asyncio.run(search_scj_candidates('consulta'))
    assert raised.value.status_code == 502
    assert all(raised.value.detail[k] == v for k,v in detail.items())
    assert raised.value.detail['archive_search']['status'] == 'ACCESS_FAILED'
    assert not raised.value.detail['search_executed']
