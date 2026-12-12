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


def test_thematic_law_and_long_year(monkeypatch):
    url = 'https://poderjudicial.gob.do/ley834.pdf'
    async def recover(value):
        assert value == url
        return {'status': 'DOCUMENT_RECOVERED', 'content': b'fixture'}
    monkeypatch.setitem(s.KNOWN_LAWS, '834-78', url)
    monkeypatch.setattr(s, 'recover_document', recover)
    monkeypatch.setattr(s, 'extract_pages', lambda _: [{'page': 1, 'text': 'Ley 834-78\nArtículo 1.- Excepciones de procedimiento.\nArtículo 2.- Inadmisión y prescripción.\nArtículo 3.- Disposición final.'}])
    items = asyncio.run(s.recover_numbered_law('Explica las excepciones de procedimiento y los medios de inadmisión conforme a la Ley 834 de 1978'))
    assert {i['article'] for i in items} == {'1', '2'}
    assert all(not i['verified'] and not i['vigency_verified'] for i in items)
    assert s.law_numbers('Ley núm. 834 de 1978 y Ley 108-2005') == {'834-78', '108-05'}
    assert s.candidate_links('<a href="/a.pdf">Ley 834 de 1978</a>', s.CATALOGS[0], '834-78')


def test_thematic_rejects_wrong_identity_and_untrusted_url(monkeypatch):
    monkeypatch.setattr(s, 'extract_pages', lambda _: [{'page': 1, 'text': 'Ley 845-78\nArtículo 1.- Excepciones.\nArtículo 2.- Final.'}])
    assert s.extract_thematic_law(b'x', 'https://poderjudicial.gob.do/a.pdf', '834-78', 'excepciones', []) == []
    assert s.extract_law(b'x', 'https://evil.example/a.pdf', '845-78', '1') == []
