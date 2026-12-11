import asyncio
import hashlib
import public_normative_bridge_165 as b
import legal_generation_165 as g

QUERY = 'Analiza la responsabilidad civil del guardián de una cosa inanimada.'


def test_independent_public_extract(monkeypatch):
    data = b'%PDF-test fixture'
    title, url, _ = b.PUBLIC_EDITIONS['CODIGO_CIVIL']
    monkeypatch.setitem(b.PUBLIC_EDITIONS, 'CODIGO_CIVIL', (title, url, hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(b, 'extract_pages', lambda _: [{'page': 1, 'text': 'Código Civil\nArt. 1384.- Texto de prueba.\nArt. 1385.- Siguiente.'}])
    monkeypatch.setattr(b, 'identify_named_document', lambda *_: {'candidates': [{'page': 1, 'offset': 0}], 'instrument_number': 'CODIGO_CIVIL'})
    async def recover(request_url):
        assert request_url == url
        return {'status': 'DOCUMENT_RECOVERED', 'content': data}
    monkeypatch.setattr(b, 'recover_document', recover)
    extracts = asyncio.run(b.recover_public_articles(QUERY))
    assert len(extracts) == 1
    assert extracts[0]['public_bytes_matched'] and not extracts[0]['verified']
    assert not extracts[0]['vigency_verified']
    assert 'Texto de prueba' in extracts[0]['text']
    assert b.extract_public_articles(b'changed', 'CODIGO_CIVIL', ['1384']) == []
    payload = g.draft_evidence_payload({'query': QUERY, 'public_document_extracts': extracts,
        'legal_audit': {'evidence_catalog': {'private': {'kind': 'KNOWLEDGE', 'record': {'text': 'PRIVATE_SENTINEL'}}}}})
    assert len(payload) == 1 and 'PRIVATE_SENTINEL' not in str(payload)


def test_public_fetch_failure(monkeypatch):
    async def recover(_):
        return {'status': 'SOURCE_ACCESS_FAILED'}
    monkeypatch.setattr(b, 'recover_document', recover)
    assert asyncio.run(b.recover_public_articles(QUERY)) == []
    import public_legislative_sources_165 as legislative
    async def empty_catalog(*args):
        return []
    monkeypatch.setattr(legislative, 'discover', empty_catalog)
    assert asyncio.run(b.recover_public_articles('Artículo 1 de la Ley 834-78.')) == []
