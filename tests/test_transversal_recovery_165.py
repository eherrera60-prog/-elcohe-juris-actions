from unittest.mock import Mock
import normative_registry_165 as r
from legal_engine_165 import reconcile_public_normative_context
from scj_query_strategy_165 import legal_routes

ACTOR = {'sub':'test','role':'user'}


def test_multiple_institutions_recovered(monkeypatch):
    def recover(q, actor):
        article = '1166' if '1166' in q else '1167'
        return {'items':[{'instrument_number':'CODIGO_CIVIL','article':article}],
                'references':[{'instrument_identity':'CODIGO_CIVIL','article':article}]}
    monkeypatch.setattr(r, '_retrieve_normative_context_base', recover)
    result = r.retrieve_normative_context('Acción oblicua y acción pauliana', ACTOR)
    assert {i['article'] for i in result['items']} == {'1166','1167'}
    assert not result['vigency_verified']
    assert not legal_routes('Comparar acción oblicua y acción pauliana')


def test_named_reference_reconciliation():
    ctx = {'normative_evidence':{'references':[{'instrument_identity':'CODIGO_CIVIL','article':'1384'}],
           'items':[{'instrument_type':'instrumento','instrument_number':'CODIGO_CIVIL','article':'1384','text':'candidato'}]}}
    reconcile_public_normative_context(ctx)
    assert ctx['normative_recovery_summary']['unresolved_references'] == []
    assert not ctx['normative_recovery_summary']['vigency_verified']


def test_named_thematic_lookup_uses_recognized_alias(monkeypatch):
    monkeypatch.setattr(r,'search_normative_articles',Mock(return_value=[{'instrument_type':'instrumento','instrument_number':'CODIGO_TRABAJO','article':'95','document_sha256':'a'*64,'page':1,'text':'Artículo 95. Despido.','relevance':1}]))
    retrieve = Mock(return_value={'status':'ARTICLE_CANDIDATE','items':[{'article':'95','document_sha256':'a'*64,'text':'candidato'}]})
    monkeypatch.setattr(r,'retrieve_normative_evidence',retrieve)
    result = r.search_thematic_normative_evidence('Despido',ACTOR)
    assert result['items']
    assert r.parse_normative_reference(retrieve.call_args.args[0])['instrument_number']=='CODIGO_TRABAJO'
