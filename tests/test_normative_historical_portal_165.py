import pytest
from fastapi import HTTPException
import normative_historical_portal_165 as h
from tests.test_normative_provenance_165 import sample


def args():
    m,p,u=sample()
    return [b"pdf", {"historical_provenance":m}, "ley", "834", "Ley 834", u, "ADMIN", {"role":"admin","sub":"test"}],p


def test_preview_no_write(monkeypatch):
    a,p=args()
    monkeypatch.setattr(h.registry,"validate_package",lambda *x:p)
    monkeypatch.setattr(h.registry,"store_normative_document",lambda *x,**kw:pytest.fail("write"))
    assert h.process_package(*a,"PREVIEW")["document_stored"] is False


def test_import_passes_provenance(monkeypatch):
    a,p=args()
    monkeypatch.setattr(h.registry,"store_normative_document",lambda *x,**kw:kw)
    assert h.process_package(*a,"IMPORT")["historical_provenance"] == a[1]["historical_provenance"]


@pytest.mark.parametrize("index,value,operation",[(6,"GENERAL","IMPORT"),(7,{"role":"user","sub":"test"},"PREVIEW"),(6,"ADMIN",None)])
def test_reject(monkeypatch,index,value,operation):
    a,p=args(); a[index]=value
    monkeypatch.setattr(h.registry,"store_normative_document",lambda *x,**kw:pytest.fail("write"))
    with pytest.raises(HTTPException): h.process_package(*a,operation)
