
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
