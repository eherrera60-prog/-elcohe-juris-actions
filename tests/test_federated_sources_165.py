import asyncio
import hashlib
import sys
from types import SimpleNamespace
import public_normative_bridge_165 as bridge
from legal_engine_165 import external_search_required
import juris_164


def test_thematic_external_even_with_local_evidence():
    assert external_search_required('tutela judicial efectiva', [], [{}, {}])


def test_unpinned_institutional_document(monkeypatch):
    data = b'%PDF-fixture'
    monkeypatch.setattr(bridge, 'extract_pages', lambda _: [{'page': 1, 'text': 'Código de Trabajo\nArt. 80.- Texto de prueba.\nArt. 81.- Siguiente.'}])
    monkeypatch.setattr(bridge, 'identify_named_document', lambda *_: {'candidates': [{'page': 1, 'offset': 0}], 'instrument_number': 'CODIGO_TRABAJO'})
    async def recover(url):
        assert url == bridge.PUBLIC_EDITIONS['CODIGO_TRABAJO'][1]
        return {'status': 'DOCUMENT_RECOVERED', 'content': data}
    monkeypatch.setattr(bridge, 'recover_document', recover)
    items = asyncio.run(bridge.recover_public_articles('Artículo 80 del Código de Trabajo'))
    assert len(items) == 1
    assert items[0]['sha256'] == hashlib.sha256(data).hexdigest()
    assert not items[0]['public_bytes_matched'] and not items[0]['verified']


def test_archive_after_timeout(monkeypatch):
    monkeypatch.setitem(sys.modules, 'app', SimpleNamespace(allowed_host=lambda _: True, validate_official_url=lambda _: None, canonical_scj_identifier=lambda _: None))
    async def primary(*args):
        raise asyncio.TimeoutError
    async def archive(*args):
        return {'status': 'CANDIDATES_FOUND', 'search_executed': True, 'results': [{'decision_number': 'NÚM. 1'}]}
    monkeypatch.setattr(juris_164, '_search_scj_single_query', primary)
    monkeypatch.setattr(juris_164, '_search_scj_official_archive', archive)
    result = asyncio.run(juris_164.search_scj_candidates('cosas inanimadas'))
    assert result['status'] == 'CANDIDATES_FOUND'
    assert result['primary_search']['status'] == 'TIMEOUT'
