
import asyncio
import hashlib
from unittest.mock import patch, AsyncMock
import pytest
from fastapi import HTTPException
import normative_registry_165 as registry
import normative_engine_165 as engine

ADMIN = {"role": "admin", "sub": "test-admin"}
PDF = b"%PDF-1.4 TEST"
SHA = hashlib.sha256(PDF).hexdigest()

ITEM = {
    "document_sha256": SHA,
    "source_url": "https://poderjudicial.gob.do/test.pdf"
}


@pytest.mark.parametrize("content,status", [
    (PDF, "OFFICIAL_DOCUMENT_HASH_MATCH"),
    (b"%PDF-1.4 OTHER", "OFFICIAL_DOCUMENT_HASH_MISMATCH")
])
def test_document_comparison(content, status):
    with patch.object(
        registry, "retrieve_normative_evidence",
        return_value={"items": [ITEM]}
    ), patch.object(
        engine, "recover_document",
        new=AsyncMock(return_value={
            "document_recovered": True,
            "content": content,
            "sha256": hashlib.sha256(content).hexdigest()
        })
    ):
        result = asyncio.run(
            registry.compare_official_document(
                "Articulo 14 Ley 2-23", SHA, ADMIN
            )
        )

    assert result["status"] == status
    assert not result["official_source_verified"]
    assert not result["vigency_verified"]


def test_source_unavailable():
    with patch.object(
        registry, "retrieve_normative_evidence",
        return_value={"items": [ITEM]}
    ), patch.object(
        engine, "recover_document",
        new=AsyncMock(return_value={
            "document_recovered": False,
            "status": "SOURCE_ACCESS_DENIED"
        })
    ):
        result = asyncio.run(
            registry.compare_official_document(
                "Articulo 14 Ley 2-23", SHA, ADMIN
            )
        )

    assert result["status"] == "OFFICIAL_SOURCE_UNAVAILABLE"
    assert not result["vigency_verified"]


def test_non_admin_comparison():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            registry.compare_official_document(
                "Articulo 14 Ley 2-23", SHA,
                {"role": "user", "sub": "test-user"}
            )
        )

    assert exc.value.status_code == 403
