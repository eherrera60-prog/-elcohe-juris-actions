import hashlib
from unittest.mock import MagicMock
import pytest
import public_normative_archive_165 as a
import public_legislative_sources_165 as s
from normative_registry_165 import rank_historical_pages


def test_archive_disabled(monkeypatch):
    monkeypatch.delenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE', raising=False)
    monkeypatch.setattr(a, 'connect_db', lambda: pytest.fail('unexpected DB access'))
    assert a.read_archive(s.KNOWN_LAWS['39-25'], []) is None


def test_archive_integrity(monkeypatch):
    monkeypatch.setenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE', '1')
    conn = MagicMock()
    cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    monkeypatch.setattr(a, 'connect_db', lambda: conn)
    data = b'%PDF-fixture'
    cur.fetchone.return_value = (hashlib.sha256(data).hexdigest(), data)
    assert a.read_archive(s.KNOWN_LAWS['39-25'], []) == data
    cur.fetchone.return_value = ('wrong', data)
    assert a.read_archive(s.KNOWN_LAWS['39-25'], []) is None


def test_seed_preview_no_write(monkeypatch):
    monkeypatch.setattr(a, 'connect_db', lambda: pytest.fail('unexpected DB access'))
    monkeypatch.setattr(s, 'extract_law', lambda *args: [{'article':'49'}])
    data = b'%PDF-fixture'
    assert a.seed_archive(s.KNOWN_LAWS['39-25'], data, hashlib.sha256(data).hexdigest(), '39-25', '49')['status'] == 'PREVIEW'
    with pytest.raises(ValueError):
        a.seed_archive(s.KNOWN_LAWS['39-25'], data, 'wrong', '39-25', '49')


def test_first_article_not_late_false_heading():
    pages = [{'page':1,'version_id':19,'text':'Art, |— OCR'}, {'page':2,'version_id':19,'text':'Art. 2.— Texto'}, {'page':24,'version_id':19,'text':'Art. 1.— False OCR'}]
    assert {p['page'] for p in rank_historical_pages(pages,['1'])} == {1,2}
