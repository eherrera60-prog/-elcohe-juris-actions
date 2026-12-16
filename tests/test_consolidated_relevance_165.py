from legal_engine_165 import prioritize_thematic_normative_context, reconcile_public_normative_context
from legal_audit_165 import audit_claims, build_evidence_catalog


def test_specialist_route_defers_unrelated_lexical_hits():
    ctx = {'query':'Restablecimiento de acta de nacimiento anulada por error', 'normative_evidence':{'status':'THEMATIC_CANDIDATES_RECOVERED','items':[{'instrument_number':'2-23','article':'60','text':'candidato'}], 'unresolved_references':[{'instrument_number':'CODIGO_CIVIL','article':'364'}]},'public_document_extracts':[{'id':'p','instrument_type':'ley','instrument_number':'4-23','article':'107','text':'texto'}]}
    prioritize_thematic_normative_context(ctx)
    reconcile_public_normative_context(ctx)
    assert ctx['normative_evidence']['items']==[]
    assert ctx['normative_evidence']['thematic_prioritization']['deferred_candidates'][0]['instrument_number']=='2-23'
    assert ctx['normative_recovery_summary']['unresolved_references']==[]
    assert not ctx['normative_recovery_summary']['vigency_verified']


def test_mixed_or_no_specialist_evidence_preserved():
    for q in ['Restablecimiento de acta de nacimiento anulada y amparo','Restablecimiento de acta de nacimiento anulada','Artículo 60 de la Ley 2-23']:
        item={'instrument_number':'2-23','article':'60','text':'candidato'}
        ctx={'query':q,'normative_evidence':{'status':'THEMATIC_CANDIDATES_RECOVERED','items':[item]}}
        prioritize_thematic_normative_context(ctx)
        assert ctx['normative_evidence']['items']==[item]


def test_audit_requires_matching_instrument_and_article():
    ctx={'public_document_extracts':[{'id':'p','reference_kind':'PUBLIC_DOCUMENT_EXTRACT','sha256':'a'*64,'instrument_type':'reglamento','instrument_number':'4-23','article':'123','text':'Texto candidato'}]}
    eid=next(iter(build_evidence_catalog(ctx)))
    claim={'statement':'Texto candidato','type':'TEXTUAL_QUOTATION','quotation':'Texto candidato','evidence_ids':[eid],'normative_identity':{'instrument_type':'ley','instrument_number':'4-23','article':'123'}}
    assert audit_claims(ctx,[claim])['results'][0]['status']=='NORMATIVE_IDENTITY_MISMATCH'
    claim['normative_identity']['instrument_type']='reglamento'
    result=audit_claims(ctx,[claim])['results'][0]
    assert result['status']=='TEXTUAL_MATCH_NOT_ESTABLISHED' and not result['legal_conclusion_verified']
    claim['type']='DOCUMENTARY_REFERENCE'
    assert audit_claims(ctx,[claim])['results'][0]['status']=='REFERENCE_EXISTS_RELEVANCE_UNVERIFIED'
