import asyncio
import hashlib
from unittest.mock import MagicMock

import pytest

import public_normative_archive_165 as a
import public_legislative_sources_165 as s

from normative_registry_165 import (
    parse_normative_reference,
    parse_multiple_normative_references,
)


@pytest.mark.parametrize("query", [
    "Artículo 123 del Reglamento de aplicación de la Ley 4-23",
    "Artículo 123 del Reglamento de aplicación de la Ley Orgánica de los Actos del Estado Civil",
])
def test_regulation_identity(query):
    assert s.is_jce_regulation_reference(query)
    ref = parse_normative_reference(query)
    assert ref == {
        "instrument_type": "reglamento",
        "instrument_number": "4-23",
        "article": "123",
    }


@pytest.mark.parametrize("query", [
    "Anteproyecto de Reglamento de aplicación de la Ley 4-23",
    "Reglamento de aplicación de la Ley 4-23 y Ley 39-25",
    "Reglamento de aplicación de la Ley 4-23 y Código Civil",
])
def test_ambiguous_regulation(query):
    assert not s.is_jce_regulation_reference(query)


def test_multiple_regulation_articles():
    result = parse_multiple_normative_references(
        "Artículos 123 y 124 del Reglamento de aplicación de la Ley 4-23"
    )
    assert [r["article"] for r in result["references"]] == ["123", "124"]
    assert all(
        r["instrument_type"] == "reglamento"
        for r in result["references"]
    )


def test_binary_archive_read(monkeypatch):
    monkeypatch.setenv("ELCOHE_PUBLIC_NORMATIVE_ARCHIVE", "1")
    conn = MagicMock()
    cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    data = b"%PDF-fixture"
    cur.fetchone.return_value = (
        hashlib.sha256(data).hexdigest(), data
    )

    monkeypatch.setattr(a, "connect_db", lambda: conn)

    assert a.read_archive(s.JCE_REGULATION, []) == data

    conn.__enter__.return_value.cursor.assert_called_once_with(
        binary=True
    )

    cur.fetchone.return_value = ("incorrect", data)
    assert a.read_archive(s.JCE_REGULATION, []) is None


def test_thematic_regulation():
    pages = [{
        "page": 1,
        "text": (
            "Reglamento de aplicación de la Ley 4-23\n"
            "Artículo 122. Disposición general.\n"
            "Artículo 123. Nulidad administrativa por error de habilitación.\n"
            "Artículo 124. Disposición diferente.\n"
            "Artículo 125. Disposición final."
        ),
    }]

    items = s.extract_regulation_articles(
        b"%PDF-fixture", [], pages=pages,
        query="Nulidad administrativa por error de habilitación"
    )

    assert any(i["article"] == "123" for i in items)
    assert all(not i["verified"] for i in items)


def test_no_redundant_download(monkeypatch):
    monkeypatch.setattr(
        a, "read_archive", lambda url, diag: (
            diag.append({"status": "PUBLIC_ARCHIVE_HIT"})
            or b"%PDF-fixture"
        )
    )

    monkeypatch.setattr(a, "read_ocr", lambda *args: None)
    monkeypatch.setattr(
        s, "extract_regulation_articles", lambda *args, **kwargs: []
    )

    async def no_network(*args, **kwargs):
        pytest.fail("Redundant institutional download")

    monkeypatch.setattr(s, "recover_document", no_network)

    diagnostics = []

    assert asyncio.run(s.recover_jce_regulation(
        "Reglamento de aplicación de la Ley 4-23",
        ["9999"], diagnostics
    )) == []

    assert any(
        d["status"] == "ARCHIVED_NO_DELIMITED_ARTICLES"
        for d in diagnostics
    )


def test_named_regulation_routes_correctly(monkeypatch):
    async def recover(query, articles, diagnostics):
        assert articles == ["123"]
        return [{"article": "123"}]

    monkeypatch.setattr(s, "recover_jce_regulation", recover)

    result = asyncio.run(s.recover_numbered_law(
        "Artículo 123 del Reglamento de aplicación de la Ley Orgánica de los Actos del Estado Civil"
    ))

    assert result == [{"article": "123"}]
