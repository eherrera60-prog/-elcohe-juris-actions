import asyncio
import json
import public_legislative_sources_165 as s


def test_cache_integrity_and_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv('ELCOHE_PUBLIC_PDF_CACHE_DIR', str(tmp_path))
    url = s.JCE_REGULATION
    data = b'%PDF-fixture'
    s._store_cached_pdf(url, data)
    assert s._read_cached_pdf(url) == data
    path = s._cache_path(url)
    record = json.loads(path.read_text())
    record['retrieved_at'] -= 8 * 86400
    path.write_text(json.dumps(record))
    assert s._read_cached_pdf(url) is None
    s._store_cached_pdf(url, data)
    record = json.loads(path.read_text())
    record['pdf'] = b'%PDF-altered'.hex()
    path.write_text(json.dumps(record))
    assert s._read_cached_pdf(url) is None
    assert s._cache_path('https://evil.example/a.pdf') is None


def test_law_cache_reuses_document_without_network(tmp_path, monkeypatch):
    monkeypatch.setenv('ELCOHE_PUBLIC_PDF_CACHE_DIR', str(tmp_path))
    calls = []
    async def recover(*args, **kwargs):
        calls.append(1)
        return {'status': 'DOCUMENT_RECOVERED', 'content': b'%PDF-fixture'}
    monkeypatch.setattr(s, 'recover_document', recover)
    monkeypatch.setattr(s, 'extract_pages', lambda _: [{'page': 1, 'text': 'Ley 137-11\nArtículo 1.- Texto.\nArtículo 2.- Siguiente.'}])
    for _ in range(2):
        diagnostics = []
        items = asyncio.run(s.recover_single_law('Ley 137-11', '137-11', ['1'], diagnostics))
        assert len(items) == 1 and not items[0]['verified']
    assert len(calls) == 1 and diagnostics[0]['status'] == 'PUBLIC_CACHE_HIT'


def test_cache_disabled_by_default(monkeypatch):
    monkeypatch.delenv('ELCOHE_PUBLIC_PDF_CACHE_DIR', raising=False)
    assert s._cache_path(s.JCE_REGULATION) is None


def test_cache_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setenv('ELCOHE_PUBLIC_PDF_CACHE_DIR', str(tmp_path))
    diagnostics = []
    assert s._read_cached_pdf(s.JCE_REGULATION, diagnostics) is None
    assert diagnostics == [{'status': 'PUBLIC_CACHE_MISS'}]
    s._cache_path(s.JCE_REGULATION).write_text('invalid')
    assert s._read_cached_pdf(s.JCE_REGULATION, diagnostics) is None
    assert diagnostics[-1]['status'] == 'PUBLIC_CACHE_INVALID'
    monkeypatch.delenv('ELCOHE_PUBLIC_PDF_CACHE_DIR')
    assert s._read_cached_pdf(s.JCE_REGULATION, diagnostics) is None
    assert diagnostics[-1]['status'] == 'PUBLIC_CACHE_DISABLED_OR_INELIGIBLE'
