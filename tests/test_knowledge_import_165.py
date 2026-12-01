from unittest.mock import AsyncMock,patch
import hashlib

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app
import knowledge_import_165 as k
import portal_knowledge_165 as p

client = TestClient(app,base_url="https://testserver")

ADMIN = {
    "role":"admin",
    "csrf":"test-csrf",
    "token":"test-token"
}

DATA = (
    "# Knowledge Master\r\n"
    "## FUENTE INTERNA: civil.md\r\n"
    "Responsabilidad civil\r\n"
    "## FUENTE INTERNA: procesal.md\r\n"
    "Procedimiento civil\r\n"
).encode("utf-8")


def test_modules():
    modules = k.parse_master(DATA)
    assert len(modules) == 2
    assert modules[0][0] == "civil.md"
    assert b"Responsabilidad civil\r\n" in modules[0][1]


def test_invalid_master():
    with pytest.raises(HTTPException):
        k.parse_master(b"Documento sin estructura")


def test_duplicate_module_names():
    with pytest.raises(HTTPException):
        k.parse_master(
            b"## FUENTE INTERNA: a.md\nA\n"
            b"## FUENTE INTERNA: a.md\nB\n"
        )


def test_invalid_encoding():
    with pytest.raises(HTTPException):
        k.parse_master(b"\xff\xfe")


def test_non_admin_import():
    with patch.object(k.k,"connect_db") as db:
        with pytest.raises(HTTPException) as exc:
            k.import_master(
                DATA,{"role":"user","sub":"test"}
            )
        assert exc.value.status_code == 403
        db.assert_not_called()


def test_upload_preserves_original_bytes():
    result = {
        "sha256":hashlib.sha256(DATA).hexdigest(),
        "bytes":len(DATA),
        "modules":2,
        "imported":2,
        "duplicates":0,
        "original_status":"STORED"
    }

    with patch.object(
        p,"active_session",AsyncMock(return_value=ADMIN)
    ), patch.object(
        p,"get_actor",AsyncMock(
            return_value={"role":"admin","sub":"test"}
        )
    ), patch.object(
        k,"import_master",return_value=result
    ) as save:

        response = client.post(
            "/portal/knowledge/import",
            data={"csrf":"test-csrf"},
            files={"master":("original.md",DATA,"text/markdown")}
        )

        assert response.status_code == 200
        assert save.call_args.args[0] == DATA
        assert result["sha256"] in response.text


def test_upload_rejects_invalid_csrf():
    with patch.object(
        p,"active_session",AsyncMock(return_value=ADMIN)
    ), patch.object(
        p,"get_actor",AsyncMock(
            return_value={"role":"admin","sub":"test"}
        )
    ), patch.object(k,"import_master") as save:

        response = client.post(
            "/portal/knowledge/import",
            data={"csrf":"incorrecto"},
            files={"master":("original.md",DATA,"text/markdown")}
        )

        assert response.status_code == 403
        save.assert_not_called()


def test_anonymous_import():
    with patch.object(
        p,"active_session",AsyncMock(return_value=None)
    ):
        response = client.post(
            "/portal/knowledge/import",
            files={"master":("original.md",DATA,"text/markdown")}
        )
        assert response.status_code == 401


def test_admin_import_button():
    with patch.object(
        p,"active_session",AsyncMock(return_value=ADMIN)
    ), patch.object(
        p,"get_actor",AsyncMock(
            return_value={"role":"admin","sub":"test"}
        )
    ), patch.object(
        p,"list_areas",return_value=[]
    ), patch.object(
        p,"list_documents",return_value=[]
    ):
        response = client.get("/portal/knowledge")
        assert response.status_code == 200
        assert "Importar Knowledge Master" in response.text
        assert "multipart/form-data" in response.text
