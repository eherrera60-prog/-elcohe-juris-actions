import asyncio
import public_normative_bridge_165 as bridge
import public_legislative_sources_165 as laws
from legal_engine_165 import prioritize_thematic_normative_context
from legal_audit_165 import audit_claims


def test_public_specialist_law_route(monkeypatch):
    async def recover(query, diagnostics):
        assert '834-78' in query
        return [{'article':'44'}]
    monkeypatch.setattr(laws,'recover_numbered_law',recover)
    assert asyncio.run(bridge.recover_public_articles('Excepciones de procedimiento y medios de inadmisión')) == [{'article':'44'}]


def test_public_multiple_named_articles(monkeypatch):
    async def recover(url):
        return {'status':'DOCUMENT_RECOVERED','content':b'fixture'}
    monkeypatch.setattr(bridge,'recover_document',recover)
    monkeypatch.setattr(bridge,'extract_public_articles',lambda data, identity, articles: [{'article':a} for a in articles])
    result=asyncio.run(bridge.recover_public_articles('Acción oblicua y acción pauliana'))
    assert {i['article'] for i in result} == {'1166','1167'}


def test_labor_specialist_identity():
    ctx={'query':'Despido injustificado y prestaciones laborales','normative_evidence':{'status':'THEMATIC_CANDIDATES_RECOVERED','items':[{'instrument_number':'CODIGO_TRABAJO','article':'95'},{'instrument_number':'2-23','article':'3'}]}}
    prioritize_thematic_normative_context(ctx)
    assert [i['instrument_number'] for i in ctx['normative_evidence']['items']]==['CODIGO_TRABAJO']


def test_temporal_claim_never_certified_by_candidate():
    catalog={'p':{'kind':'PUBLIC_NORMATIVE','evidence_id':'p','record':{},'permissions':{'article_verified':True,'official_source_verified':True,'vigency_verified':False}}}
    result=audit_claims({},[{'statement':'Vigente','type':'NORMATIVE_VALIDITY','evidence_ids':['p']}],catalog=catalog)
    assert result['results'][0]['status']=='NORMATIVE_EVIDENCE_INSUFFICIENT'
