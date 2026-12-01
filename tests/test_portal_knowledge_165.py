from unittest.mock import AsyncMock,patch

from fastapi.testclient import TestClient

from app import app
import portal_knowledge_165 as p

client=TestClient(app,base_url="https://testserver")

USER={"role":"user","csrf":"test-csrf","token":"test-token"}
ADMIN={"role":"admin","csrf":"test-csrf","token":"test-token"}


def test_route_registered():
    with patch.object(
        p, "active_session", AsyncMock(return_value=None)
    ):
        response = client.get(
            "/portal/knowledge", follow_redirects=False
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/portal"
    assert "/portal/knowledge" not in app.openapi()["paths"]


def test_anonymous_get():
    with patch.object(p,"active_session",AsyncMock(return_value=None)):
        response=client.get("/portal/knowledge",follow_redirects=False)
        assert response.status_code==303
        assert response.headers["location"]=="/portal"


def test_anonymous_post():
    with patch.object(p,"active_session",AsyncMock(return_value=None)):
        assert client.post("/portal/knowledge",data={}).status_code==401


def test_user_page():
    with patch.object(p,"active_session",AsyncMock(return_value=USER)):
        response=client.get("/portal/knowledge")
        assert response.status_code==200
        assert "Buscar conocimiento" in response.text
        assert "Crear área jurídica" not in response.text


def test_admin_page():
    with patch.object(p,"active_session",AsyncMock(return_value=ADMIN)), \
         patch.object(p,"get_actor",AsyncMock(return_value={"role":"admin","sub":"test"})), \
         patch.object(p,"list_areas",return_value=[(1,"Civil",None)]), \
         patch.object(p,"list_documents",return_value=[]):
        response=client.get("/portal/knowledge")
        assert response.status_code==200
        assert "Crear área jurídica" in response.text
        assert "Incorporar documento" in response.text


def test_csrf():
    with patch.object(p,"active_session",AsyncMock(return_value=ADMIN)):
        response=client.post("/portal/knowledge",data={
            "csrf":"invalid","operation":"area","name":"Penal"
        })
        assert response.status_code==403


def test_user_cannot_create_area():
    with patch.object(p,"active_session",AsyncMock(return_value=USER)), \
         patch.object(p,"get_actor",AsyncMock(return_value={"role":"user","sub":"test"})), \
         patch.object(p.knowledge,"create_area") as create:
        response=client.post("/portal/knowledge",data={
            "csrf":"test-csrf","operation":"area","name":"Penal"
        })
        assert response.status_code==403
        create.assert_not_called()


def test_admin_create_area():
    with patch.object(p,"active_session",AsyncMock(return_value=ADMIN)), \
         patch.object(p,"get_actor",AsyncMock(return_value={"role":"admin","sub":"test"})), \
         patch.object(p.knowledge,"create_area",return_value=1) as create:
        response=client.post("/portal/knowledge",data={
            "csrf":"test-csrf","operation":"area","name":"Penal"
        },follow_redirects=False)
        assert response.status_code==303
        create.assert_called_once()


def test_search_escapes_content():
    item={
        "title":"<script>test</script>",
        "name":"Civil","version":1,"position":0,
        "source":"Referencia","verification_status":"PENDING_VERIFICATION",
        "content":"<script>unsafe</script>","sha256":"a"*64
    }
    with patch.object(p,"active_session",AsyncMock(return_value=USER)), \
         patch.object(p,"get_actor",AsyncMock(return_value={"role":"user","sub":"test"})), \
         patch.object(p.knowledge,"search_knowledge",return_value=[item]):
        response=client.post("/portal/knowledge",data={
            "csrf":"test-csrf","operation":"search","query":"Civil"
        })
        assert response.status_code==200
        assert "<script>" not in response.text
        assert "&lt;script&gt;" in response.text
