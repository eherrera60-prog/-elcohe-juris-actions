from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app
import knowledge_registry_165 as k
import portal_knowledge_165 as p

client = TestClient(app, base_url="https://testserver")


def test_chunk_word_boundaries():
    text = (
        "Responsabilidad civil y obligaciones jurídicas. "
        * 150
    ).strip()

    chunks = k.split_chunks(text)

    assert len(chunks) > 1
    assert all(len(c) <= 1800 for c in chunks)
    assert all(c.startswith((
        "Responsabilidad", "civil", "y",
        "obligaciones", "jurídicas", " "
    )) for c in chunks)


def test_reindex_requires_admin():
    with patch.object(k, "connect_db") as db:
        with pytest.raises(HTTPException) as exc:
            k.rebuild_knowledge_index(
                {"role": "user", "sub": "test"}
            )

        assert exc.value.status_code == 403
        db.assert_not_called()


def test_admin_reindex():
    session = {
        "role": "admin",
        "csrf": "test",
        "token": "test"
    }

    with patch.object(
        p, "active_session",
        AsyncMock(return_value=session)
    ), patch.object(
        p, "get_actor",
        AsyncMock(return_value={
            "role": "admin", "sub": "test"
        })
    ), patch.object(
        k, "rebuild_knowledge_index",
        return_value={"versions": 19, "fragments": 40}
    ) as rebuild:

        response = client.post(
            "/portal/knowledge",
            data={
                "csrf": "test",
                "operation": "reindex"
            }
        )

        assert response.status_code == 200
        assert "Reindexación completada" in response.text
        rebuild.assert_called_once()


def test_user_cannot_reindex():
    session = {
        "role": "user",
        "csrf": "test",
        "token": "test"
    }

    with patch.object(
        p, "active_session",
        AsyncMock(return_value=session)
    ), patch.object(
        p, "get_actor",
        AsyncMock(return_value={
            "role": "user", "sub": "test"
        })
    ), patch.object(
        k, "rebuild_knowledge_index"
    ) as rebuild:

        response = client.post(
            "/portal/knowledge",
            data={
                "csrf": "test",
                "operation": "reindex"
            }
        )

        assert response.status_code == 403
        rebuild.assert_not_called()
