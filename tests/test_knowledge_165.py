import hashlib
from unittest.mock import patch

import pytest
from fastapi import HTTPException

import knowledge_registry_165 as k


def test_integrity():
    data = "Conocimiento jurídico".encode()
    expected = hashlib.sha256(data).hexdigest()
    assert k.verify_integrity(data,expected)
    assert not k.verify_integrity(data+b"x",expected)


def test_chunking():
    text = "a"*5000
    chunks = k.split_chunks(text)
    assert len(chunks)>1
    assert all(len(c)<=1800 for c in chunks)
    rebuilt = chunks[0]+"".join(c[200:] for c in chunks[1:])
    assert rebuilt == text


def test_master_modules():
    text = (
        "# Original\n"
        "## FUENTE INTERNA: civil.md\nCivil\n"
        "## FUENTE INTERNA: penal.md\nPenal\n"
    )
    modules = k.split_master(text)
    assert len(modules)==2
    assert modules[0]["name"]=="civil.md"
    assert modules[1]["content"]=="Penal"


@pytest.mark.parametrize("actor",[
    {},
    {"role":"user","sub":"test"},
    {"role":"admin"},
])
def test_admin_required(actor):
    with pytest.raises(HTTPException) as error:
        k.create_area("Penal",actor)
    assert error.value.status_code==403


def test_anonymous_search():
    with pytest.raises(HTTPException) as error:
        k.search_knowledge("responsabilidad",{})
    assert error.value.status_code==403


def test_invalid_document():
    with pytest.raises(HTTPException) as error:
        k.store_document(
            1,"Test","INVALID","","GENERAL",b"text",
            {"role":"admin","sub":"test"}
        )
    assert error.value.status_code==422


def test_invalid_encoding():
    with pytest.raises(HTTPException) as error:
        k.store_document(
            1,"Test","REFERENCE","","GENERAL",b"\xff",
            {"role":"admin","sub":"test"}
        )
    assert error.value.status_code==422


def test_no_database_access_for_unauthorized_write():
    with patch.object(k,"connect_db") as db:
        with pytest.raises(HTTPException):
            k.set_document_active(
                1,False,{"role":"user","sub":"test"}
            )
        db.assert_not_called()


def test_invalid_chunk_configuration():
    with pytest.raises(ValueError):
        k.split_chunks("text",100,100)
