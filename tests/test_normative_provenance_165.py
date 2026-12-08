import pytest
from fastapi import HTTPException
from normative_provenance_165 import validate_historical_provenance


def sample():
    url = "https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/example/content"
    p = dict(sha256="a"*64,instrument_number="834",instrument_type="ley",page_count=1,pages=[dict(extraction_method="OCR_SPA")])
    m = dict(original_sha256="b"*64,segment_sha256="c"*64,derived_sha256="a"*64,instrument_number="834",source_url=url,gazette_candidate="9478",original_start_page=2271,original_end_page=2271,page_count=1,pages=[dict(page=1,original_page=2271)],review_required=True,official_source_verified=False,instrument_identity_verified=False,vigency_verified=False,document_stored=False)
    return m,p,url


def test_valid_mapping():
    m,p,u=sample()
    r=validate_historical_provenance(m,p,u)
    assert r["page_mapping"] == [{"page":1,"original_page":2271}]
    assert r["review_required"] and not r["official_source_verified"]


@pytest.mark.parametrize("key,value",[("derived_sha256","d"*64),("instrument_number","845"),("original_end_page",2272),("pages",[]),("official_source_verified",True),("source_url","https://example.com"),("review_required",False)])
def test_reject_inconsistent_manifest(key,value):
    m,p,u=sample(); m[key]=value
    with pytest.raises(HTTPException) as exc:
        validate_historical_provenance(m,p,u)
    assert exc.value.status_code == 422
