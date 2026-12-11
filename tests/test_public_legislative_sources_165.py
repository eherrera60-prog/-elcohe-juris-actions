import asyncio
import public_legislative_sources_165 as s


def test_catalog_rejects_projects_and_untrusted_hosts():
    html = '<a href="/a.pdf">Ley 108-05</a><a href="/b.pdf">Proyecto de Ley 108-05</a><a href="https://evil.example/c.pdf">Ley 108-05</a><a href="/d.pdf">Ley 108-050</a>'
    assert s.candidate_links(html, s.CATALOGS[0], '108-05') == ['https://www.bibliotecadelcongreso.gob.do/a.pdf']


def test_numbered_law_reuses_extraction(monkeypatch):
    async def recover(url):
        assert url == s.KNOWN_LAWS['137-11']
        return {'status':'DOCUMENT_RECOVERED','content':b'fixture'}
    monkeypatch.setattr(s,'recover_document',recover)
    monkeypatch.setattr(s,'extract_pages',lambda _: [{'page':1,'text':'Ley 137-11\nArtículo 1.- Texto de prueba.\nArtículo 2.- Siguiente.'}])
    items = asyncio.run(s.recover_numbered_law('Artículo 1 de la Ley 137-11'))
    assert len(items)==1 and not items[0]['verified'] and not items[0]['vigency_verified']
    assert asyncio.run(s.recover_numbered_law('Proyecto de Ley 137-11 artículo 1')) == []
    assert asyncio.run(s.recover_numbered_law('Ley 137-11 artículo 1 y Ley 108-05')) == []


def test_literal_audit_does_not_certify_semantics():
    from legal_generation_165 import audit_documentary_links
    evidence = [{'id':'a','text':'Texto literal de prueba.'}]
    output = {'evidence_ids':['a'],'documentary_links':[{'id':'a','quote':'Texto literal de prueba.'}]}
    result = audit_documentary_links(output,evidence)
    assert result['status']=='LITERAL_LINKS_MATCHED' and not result['semantic_verified']
    output['documentary_links'][0]['quote']='Texto inventado de prueba.'
    assert not audit_documentary_links(output,evidence)['checks'][0]['literal_match']
