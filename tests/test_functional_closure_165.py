import asyncio
import public_legislative_sources_165 as s
from legal_generation_165 import audit_reference_coverage


def test_multiarticle_public_recovery(monkeypatch):
    async def single(query, number, articles, diagnostics):
        assert number == '4-23'
        assert articles == ['108', '191', '192', '193', '194']
        return [{'article': a} for a in articles]
    monkeypatch.setattr(s, 'recover_single_law', single)
    assert len(asyncio.run(s.recover_numbered_law('Artículos 108, 191, 192, 193 y 194 de la Ley 4-23'))) == 5


def test_gazette_variant_and_final_article():
    pages = [{'page': 1, 'text': 'Índice Ley 4-23'}, {'page': 2, 'text': 'Núm. 4 – 23.\nArtículo 194.- Texto final.\nDada en la Sala de Sesiones del Senado, firma.'}]
    items = s.extract_law(b'fixture', s.KNOWN_LAWS['4-23'], '4-23', '194', pages=pages)
    assert len(items) == 1 and 'firma' not in items[0]['text'] and not items[0]['verified']
    pages[1]['text'] = pages[1]['text'].split('\nDada')[0]
    assert not s.extract_law(b'fixture', s.KNOWN_LAWS['4-23'], '4-23', '194', pages=pages)


def test_regulation_identity_and_separation(monkeypatch):
    async def recover(url, **kwargs):
        assert url == s.JCE_REGULATION
        return {'status': 'DOCUMENT_RECOVERED', 'content': b'fixture'}
    monkeypatch.setattr(s, 'recover_document', recover)
    monkeypatch.setattr(s, 'extract_pages', lambda _: [{'page': 1, 'text': 'Reglamento de aplicación de la Ley 4-23\nArtículo 123.- Texto.\nArtículo 124.- Otro.'}])
    items = asyncio.run(s.recover_numbered_law('Artículo 123 del Reglamento de aplicación de la Ley 4-23'))
    assert len(items) == 1 and items[0]['instrument_type'] == 'reglamento' and not items[0]['verified']
    assert not asyncio.run(s.recover_numbered_law('Artículo 123 del Reglamento de aplicación de la Ley 4-23 y Ley 4-23'))


def test_article_audit_rejects_wrong_article_and_regulation():
    output = {'text': 'Artículos 108 y 194 de la Ley 4-23', 'evidence_ids': ['a', 'b']}
    evidence = [{'id': 'a', 'title': 'Ley 4-23', 'article': '108', 'text': 'Texto'}, {'id': 'b', 'title': 'Reglamento de aplicación de la Ley 4-23', 'article': '194', 'text': 'Otro'}]
    assert audit_reference_coverage(output, evidence)['unmatched_references'] == ['4-23:art.194']
