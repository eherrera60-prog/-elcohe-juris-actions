from public_juris_bridge_165 import public_judicial_extracts
from legal_generation_165 import draft_evidence_payload


def test_public_passages_only():
    f = dict(status='VERIFIED_PASSAGE', reasoning_origin='POSSIBLE_DECIDING_COURT_REASONING', passage_truncated=False, passage='Considerando que la motivación requiere examen.', page=4)
    p = dict(official_document_verified=True, expected_court_match=True, expected_number_match=True, text_extraction_ok=True, sha256_pdf='a'*64, source_url='https://transparencia.poderjudicial.gob.do/a.pdf', page_count=4, foundations=[f, dict(f, reasoning_origin='LOWER_COURT_QUOTATION', passage='EXCLUDED')], metadata={'date':'2008-11-05'})
    d = dict(court='SCJ', decision_number='NÚM. 16', official_document_verified=True, foundation_evidence=p, private_text='PRIVATE')
    items = public_judicial_extracts([d])
    assert len(items) == 1 and items[0]['verified'] is False
    assert items[0]['text'] == f['passage']
    assert 'PRIVATE' not in str(items) and 'EXCLUDED' not in str(items)
    assert items[0] in draft_evidence_payload({'query':'consulta', 'public_judicial_extracts':items})
    assert not public_judicial_extracts([dict(d, official_document_verified=False)])
    assert not public_judicial_extracts([dict(d, foundation_evidence=dict(p, source_url='https://example.com/a.pdf'))])
