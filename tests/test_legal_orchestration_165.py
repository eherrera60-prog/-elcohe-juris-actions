import pytest
from scj_query_strategy_165 import legal_route
import legal_generation_165 as g
import normative_registry_165 as n

@pytest.mark.parametrize('query,reference', [
 ('Analiza la responsabilidad civil del guardián de una cosa inanimada y la carga de la prueba', 'Artículo 1384 del Código Civil'),
 ('Explica la acción oblicua', 'Artículo 1166 del Código Civil'),
 ('Requisitos de la acción pauliana', 'Artículo 1167 del Código Civil'),
 ('Medios de inadmisión', 'Ley 834-78'),
 ('Litis sobre derechos registrados', 'Ley 108-05'),
 ('Tutela judicial efectiva', 'Artículo 69 de la Constitución'),
 ('Despido y prestaciones laborales', 'Código de Trabajo'),
 ('Debido procedimiento administrativo', 'Ley 107-13'),
 ('Medidas de coerción', 'Ley 97-25'),
])
def test_routes(query, reference):
    assert legal_route(query)['reference'] == reference
    hints = g.draft_evidence_payload({'query': query})
    assert len(hints) == 1 and hints[0]['verified'] is False
    assert 'text' not in hints[0]

@pytest.mark.parametrize('query', ['acción oblicua y acción pauliana', 'Artículo 1382 del Código Civil y cosa inanimada', 'Contrato de transporte', 'Medidas de coerción en la ley 76-02'])
def test_no_override(query):
    assert legal_route(query) is None

def test_normative_route_preserves_actor(monkeypatch):
    actor = {'role':'user','sub':'test','knowledge_read_restricted':False}
    def base(query, actual_actor):
        assert actual_actor is actor
        assert query == 'Artículo 1384 del Código Civil'
        return {'items':[]}
    monkeypatch.setattr(n, '_retrieve_normative_context_base', base)
    result = n.retrieve_normative_context('Analiza una cosa inanimada', actor)
    assert result['legal_applicability_verified'] is False

def test_unrelated_public_candidates_not_prioritized():
    query = 'Analiza la responsabilidad del guardián de una cosa inanimada'
    context = {'query': query, 'legal_audit': {'evidence_catalog': {
        'unrelated': {'kind':'NORMATIVE','record':{'title':'Ley sobre Condominios','article':'43'}},
        'relevant': {'kind':'NORMATIVE','record':{'title':'Código Civil','article':'1384'}},
    }}}
    ids = {item['id'] for item in g.draft_evidence_payload(context)}
    assert 'unrelated' not in ids and 'relevant' in ids

def test_historical_query_preserved():
    assert legal_route('Medidas de coerción en 2020') is None
