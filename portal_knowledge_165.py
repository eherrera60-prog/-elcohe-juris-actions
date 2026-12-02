"""Authenticated legal knowledge management portal."""
from html import escape
from urllib.parse import parse_qs
import secrets

from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from web_client_165 import router, active_session, HEADERS, redirect
from auth_access import connect_db, decode_access_token
import knowledge_registry_165 as knowledge
import knowledge_import_165 as importer

MAX_BODY = 2 * 1024 * 1024

STYLE = """
body{font-family:Arial,sans-serif;background:#f4f6f9;
color:#10243e;max-width:1100px;margin:35px auto;padding:20px}
section{background:white;border:1px solid #d8dfe8;
border-radius:8px;padding:22px;margin:18px 0}
h1,h2{color:#10243e}
input,select,textarea{box-sizing:border-box;width:100%;
padding:10px;margin:7px 0 14px;border:1px solid #aab5c4}
button{background:#10243e;color:white;padding:12px 20px;
border:0;border-radius:5px;cursor:pointer}
a{color:#245e95}
pre{white-space:pre-wrap;overflow-wrap:anywhere}
small{color:#52647a}
.notice{border-left:5px solid #c5a059;padding:15px;background:white}
"""

PAGE_HEADERS = dict(HEADERS)
PAGE_HEADERS["Content-Security-Policy"] = (
    HEADERS["Content-Security-Policy"] + "; style-src 'unsafe-inline'"
)


def render(body, status=200):
    return HTMLResponse(
        "<!doctype html><html lang='es'><head>"
        "<meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>ELCOHE-JURIS RD | Conocimiento jurídico</title>"
        f"<style>{STYLE}</style></head><body>"
        "<a href='/portal'>Volver al portal</a>"
        "<h1>Gestión del conocimiento jurídico</h1>"
        f"{body}</body></html>",
        status_code=status,
        headers=PAGE_HEADERS
    )


def list_areas():
    with connect_db() as conn:
        knowledge.init_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id,name,parent_id "
                "FROM elcohe_knowledge_areas ORDER BY name LIMIT 1000"
            )
            return cur.fetchall()


def list_documents(actor):
    knowledge.require_manager(actor)
    with connect_db() as conn:
        knowledge.init_schema(conn)
        with conn.cursor() as cur:
            cur.execute("""
                SELECT d.id,d.title,a.name,d.active,d.visibility,
                       COALESCE(MAX(v.version),0)
                FROM elcohe_knowledge_documents d
                JOIN elcohe_knowledge_areas a ON a.id=d.area_id
                LEFT JOIN elcohe_knowledge_versions v
                    ON v.document_id=d.id
                GROUP BY d.id,d.title,a.name,d.active,d.visibility
                ORDER BY d.id DESC LIMIT 100
            """)
            return cur.fetchall()


async def get_session(request):
    try:
        return await active_session(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return None
        raise


async def get_actor(session):
    claims = await run_in_threadpool(
        decode_access_token, session["token"]
    )
    return {"sub":claims["sub"],"role":session["role"]}


def hidden(csrf, operation):
    return (
        f"<input type='hidden' name='csrf' value='{escape(csrf)}'>"
        f"<input type='hidden' name='operation' value='{operation}'>"
    )


async def read_form(request, session):
    if request.headers.get("content-type","").split(";")[0] != (
        "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415,"Formato de solicitud no admitido.")

    raw = bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw) > MAX_BODY:
            raise HTTPException(413,"Solicitud demasiado extensa.")

    try:
        values = parse_qs(
            raw.decode("utf-8"),
            keep_blank_values=True,
            max_num_fields=15
        )
    except (UnicodeError, ValueError):
        raise HTTPException(400,"Formulario inválido.")

    if any(len(v)!=1 for v in values.values()):
        raise HTTPException(400,"Campos duplicados.")

    data = {key:value[0] for key,value in values.items()}

    if not secrets.compare_digest(
        data.get("csrf","").encode(),
        session["csrf"].encode()
    ):
        raise HTTPException(403,"Solicitud no autorizada.")

    return data


def positive_id(value):
    try:
        result = int(value)
        if not 1 <= result <= 9223372036854775807:
            raise ValueError
        return result
    except (ValueError,TypeError):
        raise HTTPException(422,"Identificador inválido.")


@router.get("/portal/knowledge",include_in_schema=False)
async def knowledge_home(request: Request):
    session = await get_session(request)
    if not session:
        return redirect("/portal")

    csrf = session["csrf"]

    body = (
        "<p class='notice'>La incorporación de documentos no acredita "
        "automáticamente su vigencia, autenticidad ni autoridad jurídica.</p>"
        "<section><h2>Consultar conocimiento jurídico</h2>"
        "<form method='post'>"
        + hidden(csrf,"search") +
        "<label>Consulta</label>"
        "<input name='query' required minlength='2' maxlength='500'>"
        "<button>Buscar conocimiento</button></form></section>"
    )

    if session["role"] == "admin":
        actor = await get_actor(session)

        body += (
            "<section><h2>Importar Knowledge Master</h2>"
            "<p>Importación íntegra del archivo original y sus módulos. "
            "Acceso restringido al administrador.</p>"
            "<form method='post' action='/portal/knowledge/import' "
            "enctype='multipart/form-data'>"
            f"<input type='hidden' name='csrf' value='{escape(csrf)}'>"
            "<label>Archivo original Markdown (.md)</label>"
            "<input type='file' name='master' accept='.md' required>"
            "<button>Importar Knowledge Master</button>"
            "</form></section>"
        )

        body += (
            "<section><h2>Actualizar índice de conocimiento</h2>"
            "<p>Reconstruye los fragmentos de búsqueda sin modificar "
            "los documentos originales ni sus versiones.</p>"
            "<form method='post'>"
            + hidden(csrf,"reindex") +
            "<button>Reconstruir índice de búsqueda</button>"
            "</form></section>"
        )

        areas = await run_in_threadpool(list_areas)
        documents = await run_in_threadpool(list_documents,actor)

        options = "".join(
            f"<option value='{row[0]}'>{escape(row[1])}</option>"
            for row in areas
        )

        kinds = "".join(
            f"<option value='{key}'>{label}</option>"
            for key,label in [
                ("NORMATIVE","Normativa"),
                ("JURISPRUDENCE","Jurisprudencia"),
                ("DOCTRINE","Doctrina"),
                ("TEACHING","Docencia"),
                ("PROTOCOL","Protocolo"),
                ("MODEL","Modelo jurídico"),
                ("REFERENCE","Referencia")
            ]
        )

        body += (
            "<section><h2>Crear área jurídica</h2><form method='post'>"
            + hidden(csrf,"area") +
            "<label>Nombre del área</label>"
            "<input name='name' required maxlength='200'>"
            "<label>Área superior (opcional)</label>"
            "<select name='parent_id'><option value=''>Ninguna</option>"
            + options +
            "</select><button>Crear área</button></form></section>"
            "<section><h2>Incorporar documento o nueva versión</h2>"
            "<form method='post'>"
            + hidden(csrf,"store") +
            "<label>Área jurídica</label>"
            f"<select name='area_id' required>{options}</select>"
            "<label>Título</label>"
            "<input name='title' required maxlength='300'>"
            f"<label>Naturaleza</label><select name='kind'>{kinds}</select>"
            "<label>Fuente o referencia bibliográfica</label>"
            "<input name='source' maxlength='2000'>"
            "<label>Acceso</label><select name='visibility'>"
            "<option value='ADMIN'>Restringido al administrador</option>"
            "<option value='GENERAL'>Usuarios autorizados</option>"
            "</select><label>Contenido en texto o Markdown</label>"
            "<textarea name='content' rows='14' required></textarea>"
            "<button>Guardar documento</button></form></section>"
            "<section><h2>Documentos registrados</h2>"
        )

        for doc_id,title,area,active,visibility,version in documents:
            state = "Activo" if active else "Desactivado"
            body += (
                f"<p><strong>{escape(title)}</strong><br>"
                f"{escape(area)} | Versión {version} | {state} | "
                f"{escape(visibility)}</p><form method='post'>"
                + hidden(csrf,"status") +
                f"<input type='hidden' name='document_id' value='{doc_id}'>"
                f"<input type='hidden' name='active' value='{0 if active else 1}'>"
                f"<button>{'Desactivar' if active else 'Activar'}</button>"
                "</form><hr>"
            )

        body += "</section>"

    body += "<section><a href='/portal/normative'>Consultar y gestionar normativa</a></section>"
    return render(body)


@router.post("/portal/knowledge",include_in_schema=False)
async def knowledge_action(request: Request):
    session = await get_session(request)
    if not session:
        raise HTTPException(401,"Sesión requerida.")

    data = await read_form(request,session)
    actor = await get_actor(session)
    operation = data.get("operation")

    if operation == "search":
        results = await run_in_threadpool(
            knowledge.search_knowledge,data.get("query",""),actor
        )
        body = f"<h2>Resultados: {len(results)}</h2>"

        if not results:
            body += (
                "<p>No se encontraron coincidencias textuales "
                "en el conocimiento disponible.</p>"
            )

        for item in results:
            status = {
                "PENDING_VERIFICATION":
                    "Pendiente de verificación jurídica"
            }.get(
                item["verification_status"],
                item["verification_status"]
            )

            body += (
                "<section>"
                f"<h2>{escape(str(item['title']))}</h2>"
                f"<p>Área: {escape(str(item['name']))}</p>"
                f"<p>Versión: {item['version']} | "
                f"Fragmento: {item['position']}</p>"
                f"<p>Fuente: {escape(str(item['source']))}</p>"
                f"<small>Estado: {escape(str(status))}</small>"
                f"<pre>{escape(str(item['content']))}</pre>"
                f"<small>SHA-256: {escape(str(item['sha256']))}</small>"
                "</section>"
            )

        return render(body+"<a href='/portal/knowledge'>Nueva consulta</a>")

    knowledge.require_manager(actor)

    if operation == "area":
        parent = data.get("parent_id","")
        await run_in_threadpool(
            knowledge.create_area,
            data.get("name",""),actor,
            positive_id(parent) if parent else None
        )

    elif operation == "store":
        source = data.get("source","")
        if len(source)>2000:
            raise HTTPException(422,"Referencia demasiado extensa.")

        await run_in_threadpool(
            knowledge.store_document,
            positive_id(data.get("area_id")),
            data.get("title",""),
            data.get("kind",""),
            source,
            data.get("visibility","ADMIN"),
            data.get("content","").encode("utf-8"),
            actor
        )

    elif operation == "reindex":
        result = await run_in_threadpool(
            knowledge.rebuild_knowledge_index, actor
        )

        return render(
            "<section><h2>Reindexación completada</h2>"
            f"<p>Versiones procesadas: {result['versions']}</p>"
            f"<p>Fragmentos reconstruidos: {result['fragments']}</p>"
            "<p>Contenido original y huellas SHA-256 conservados.</p>"
            "<a href='/portal/knowledge'>Volver al conocimiento</a>"
            "</section>"
        )

    elif operation == "status":
        if data.get("active") not in {"0","1"}:
            raise HTTPException(422,"Estado inválido.")

        await run_in_threadpool(
            knowledge.set_document_active,
            positive_id(data.get("document_id")),
            data["active"]=="1",
            actor
        )

    else:
        raise HTTPException(400,"Operación no admitida.")

    return redirect("/portal/knowledge")


@router.post("/portal/knowledge/import",include_in_schema=False)
async def import_knowledge_master(request: Request):
    session = await get_session(request)

    if not session:
        raise HTTPException(401,"Sesión requerida.")

    actor = await get_actor(session)
    knowledge.require_manager(actor)

    raw = bytearray()

    async for part in request.stream():
        if len(raw) + len(part) > importer.MAX_REQUEST:
            raise HTTPException(413,"Archivo demasiado extenso.")
        raw.extend(part)

    data = importer.parse_upload(
        request.headers.get("content-type",""),
        bytes(raw),
        session["csrf"]
    )

    result = await run_in_threadpool(
        importer.import_master,data,actor
    )

    return render(
        "<section><h2>Importación completada</h2>"
        f"<p>Bytes originales: {result['bytes']}</p>"
        f"<p>Módulos identificados: {result['modules']}</p>"
        f"<p>Módulos incorporados: {result['imported']}</p>"
        f"<p>Módulos existentes: {result['duplicates']}</p>"
        f"<p>SHA-256: {escape(result['sha256'])}</p>"
        "<p>Acceso restringido al administrador.</p>"
        "<p>Documentos pendientes de verificación jurídica.</p>"
        "<a href='/portal/knowledge'>Volver al conocimiento</a>"
        "</section>"
    )
