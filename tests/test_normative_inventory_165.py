
from contextlib import contextmanager

import pytest
from fastapi import HTTPException

import normative_registry_165 as registry


ADMIN = {"role": "admin", "sub": "test-admin"}


def test_inventory_requires_admin():
    with pytest.raises(HTTPException) as exc:
        registry.get_normative_inventory(
            {"role": "user", "sub": "test"}
        )
    assert exc.value.status_code == 403


def test_inventory_invalid_limit():
    with pytest.raises(HTTPException) as exc:
        registry.get_normative_inventory(
            ADMIN, limit=501
        )
    assert exc.value.status_code == 422


def test_inventory_read_only(monkeypatch):
    statements = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query, params=None):
            statements.append((query, params))

        def fetchall(self):
            return [(
                1, "ley", "5038",
                "Condominios", "GENERAL", True,
                2, 1, "a" * 64, 6,
                "https://ri.gob.do/document.pdf",
                False, False, False,
                25, True
            )]

    class Connection:
        def cursor(self):
            return Cursor()

    @contextmanager
    def connect():
        yield Connection()

    monkeypatch.setattr(
        registry, "connect_db", connect
    )

    result = registry.get_normative_inventory(
        ADMIN, "ley", "5038"
    )

    assert result["status"] == "INVENTORY_READY"
    assert result["read_only"] is True
    assert result["count"] == 1
    assert result["records"][0]["instrument_number"] == "5038"

    assert statements[0][0] == "SET TRANSACTION READ ONLY"
    assert statements[1][0].strip().startswith("SELECT")
    assert statements[1][1] == ("ley", "5038", 101)


    assert result["records"][0]["indexed_article_count"] == 25
    assert result["records"][0]["article_index_built"] is True
    assert "elcohe_normative_article_index" in statements[1][0]
    assert "elcohe_normative_index_state" in statements[1][0]


@pytest.mark.parametrize(
    "version_id,count,processed,expected,indexed",
    [
        (None, None, False, "NO_DOCUMENT_VERSION", False),
        (2, 0, False, "NOT_PROCESSED", False),
        (2, 0, True, "PROCESSED_EMPTY", False),
        (2, 25, False, "INDEXED_WITHOUT_STATE", True),
        (2, 25, True, "INDEXED_CANDIDATES", True),
    ],
)
def test_inventory_index_status(
    version_id, count, processed, expected, indexed
):
    original = {
        "version_id": version_id,
        "indexed_article_count": count,
        "article_index_built": processed,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
    }

    result = registry.describe_normative_index(original)

    assert result["index_status"] == expected
    assert result["article_index_built"] is indexed
    assert result["indexed_candidates_available"] is indexed
    assert result["index_processing_recorded"] is processed
    assert result["candidate_coverage_complete"] is None
    assert result["index_constitutes_legal_verification"] is False

    for key in (
        "official_source_verified",
        "instrument_identity_verified",
        "vigency_verified",
    ):
        assert result[key] is False

    assert original["article_index_built"] is processed


def test_inventory_preserves_existing_verification_metadata():
    original = {
        "version_id": 2,
        "indexed_article_count": 25,
        "article_index_built": True,
        "source_url": "Edicion documental aportada",
        "official_source_verified": True,
        "instrument_identity_verified": True,
        "vigency_verified": False,
    }

    result = registry.describe_normative_index(original)

    assert result["source_url"] == original["source_url"]
    assert result["official_source_verified"] is True
    assert result["instrument_identity_verified"] is True
    assert result["vigency_verified"] is False
    assert result["index_constitutes_legal_verification"] is False
    assert result["candidate_coverage_complete"] is None
