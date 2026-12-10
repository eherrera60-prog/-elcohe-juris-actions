import asyncio
import legal_generation_165 as g


def test_disabled_and_role(monkeypatch):
    monkeypatch.delenv('ELCOHE_GENERATION_ENABLED', raising=False)
    assert asyncio.run(g.generate_pilot({}, {'role':'admin'}, True))['status'] == 'DISABLED'
    monkeypatch.setattr(g, 'configured', lambda: True)
    assert asyncio.run(g.generate_pilot({}, {'role':'user'}, True))['status'] == 'DISABLED'
    assert asyncio.run(g.generate_pilot({'query':'private'}, {'role':'admin'}, True))['status'] == 'PILOT_QUERY_NOT_ALLOWED'


def test_minimization():
    context = {'legal_audit':{'evidence_catalog':{'private':{'kind':'KNOWLEDGE','record':{'content':'SECRET'}}, 'n':{'kind':'NORMATIVE','record':{'title':'Ley','text':'OCR SECRET'}}}}}
    assert g.evidence_payload(context) == [{'id':'n','title':'Ley','article_candidate':'','verified':False,'notice':'Referencia documental no certificada; texto no transmitido.'}]
