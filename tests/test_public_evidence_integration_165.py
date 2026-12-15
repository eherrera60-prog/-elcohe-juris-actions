from legal_audit_165 import prepare_audit, audit_claims
from legal_engine_165 import reconcile_public_normative_context


def fixture(kind='ley'):
    return {'id':'public-123', 'instrument_type':kind, 'instrument_number':'4-23', 'article':'123', 'text':'Texto candidato', 'sha256':'a'*64, 'reference_kind':'PUBLIC_DOCUMENT_EXTRACT'}


def test_public_catalog_dedup_and_no_certification():
    item=fixture()
    context={'public_document_extracts':[item,item]}
    audit=prepare_audit(context)
    assert audit['evidence_count']==1
    identifier=next(iter(audit['evidence_catalog']))
    result=audit_claims(context,[{'statement':'Vigente','type':'NORMATIVE_VALIDITY','evidence_ids':[identifier]}])
    assert result['results'][0]['status']=='NORMATIVE_EVIDENCE_INSUFFICIENT'


def test_regulation_summary_preserves_registry_status():
    context={'query':'Artículo 123 del Reglamento de aplicación de la Ley 4-23', 'normative_evidence':{'status':'NO_REFERENCES_RECOVERED','references':[{'instrument_type':'ley','instrument_number':'4-23','article':'123'}]}, 'public_document_extracts':[fixture('reglamento')]}
    reconcile_public_normative_context(context)
    summary=context['normative_recovery_summary']
    assert summary['status']=='DOCUMENTARY_CANDIDATES_RECOVERED'
    assert summary['public_resolved_references'][0]['instrument_type']=='reglamento'
    assert context['normative_evidence']['status']=='NO_REFERENCES_RECOVERED'
    assert not summary['vigency_verified']


def test_partial_recovery_does_not_match_wrong_instrument():
    context={'query':'Artículos 123 y 124 de la Ley 4-23','normative_evidence':{'references':[{'instrument_type':'ley','instrument_number':'4-23','article':a} for a in ('123','124')]},'public_document_extracts':[fixture('reglamento')]}
    reconcile_public_normative_context(context)
    assert context['normative_recovery_summary']['status']=='PARTIAL_DOCUMENTARY_RECOVERY'
    assert len(context['normative_recovery_summary']['unresolved_references'])==2
