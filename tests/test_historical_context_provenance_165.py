from normative_provenance_165 import historical_page_reference
import pytest


def hit():
    url = 'https://memoriahistorica.senadord.gob.do/server/api/core/bitstreams/test/content'
    return dict(source_type='HISTORICAL_SEGMENT_UNVERIFIED', source_url=url, document_sha256='a'*64, page=2,
        historical_provenance=dict(source_url=url, derived_sha256='a'*64, original_sha256='b'*64, segment_sha256='c'*64,
            original_start_page=10, original_end_page=11, page_count=2, page_mapping=[{'page':1,'original_page':10},{'page':2,'original_page':11}],
            gazette_candidate='9478', review_required=True, official_source_verified=False, instrument_identity_verified=False, vigency_verified=False))


def test_mapping():
    result = historical_page_reference(hit())
    assert result['historical_reference']['original_page'] == 11
    assert result['historical_reference']['review_required'] is True
    assert 'text' not in result['historical_reference']


@pytest.mark.parametrize('key,value', [('derived_sha256','d'*64), ('vigency_verified',True), ('page_mapping',[]), ('source_url','https://example.com'), ('page_count',3)])
def test_reject_inconsistent(key,value):
    h=hit(); h['historical_provenance'][key]=value
    assert historical_page_reference(h) == {'historical_provenance_status':'INCONSISTENT_OR_MISSING'}


def test_nonhistorical():
    assert historical_page_reference({'source_type':'ADMINISTRATOR_SUPPLIED'}) == {}
