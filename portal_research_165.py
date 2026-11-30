from __future__ import annotations

import asyncio
import json
import secrets
from html import escape
from urllib.parse import parse_qs

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
from decision_number import canonical_tc_identifier
from urllib.parse import urlsplit
from web_client_165 import router, active_session, HEADERS

PAGE_HEADERS = {
    **HEADERS,
    "Content-Security-Policy":
        HEADERS["Content-Security-Policy"] + "; style-src 'unsafe-inline'",
}

OPERATIONS = {
    "tc": (
        "Buscar jurisprudencia del TC", "GET",
        "/v1/tc/search",
        ("q", "year", "limit")
    ),
    "scj": (
        "Buscar jurisprudencia de la SCJ", "GET",
        "/v1/scj/search",
        ("q", "chamber", "matter", "year_from", "year_to", "limit")
    ),
    "recover": (
        "Recuperar documento oficial", "POST",
        "/v1/resolve-official-pdf",
        ("url", "expected_court", "expected_number")
    ),
    "verify": (
        "Verificar documento oficial", "POST",
        "/v1/verify-official-pdf",
        ("url", "expected_court", "expected_number")
    ),
    "analyze": (
        "Analizar decisión judicial", "POST",
        "/v1/analyze-decision",
        ("url", "expected_court", "expected_number",
         "legal_issue", "max_passages")
    ),
    "foundations": (
        "Extraer fundamentos judiciales", "POST",
        "/v1/extract-foundations",
        ("url", "expected_court", "expected_number",
         "legal_issue", "limit")
    ),
    "excerpt": (
        "Consultar página de una sentencia", "POST",
        "/v1/decision-excerpt",
        ("url", "expected_court", "expected_number", "page", "query")
    ),
    "registry": (
        "Consultar registro jurisprudencial", "GET",
        "/v1/registry/decisions",
        ("court", "decision_number", "limit")
    ),
    "integrated": (
        "Investigación jurídica integrada", "POST",
        "/v1/research-integrated",
        ("legal_issue", "court", "official_pdf_url",
         "expected_number", "year")
    ),
}

LABELS = {
    "q": "Tema o número de sentencia",
    "year": "Año",
    "year_from": "Desde el año",
    "year_to": "Hasta el año",
    "chamber": "Sala",
    "matter": "Materia",
    "limit": "Cantidad máxima de resultados",
    "url": "URL oficial del documento",
    "official_pdf_url": "URL oficial del PDF (opcional)",
    "expected_court": "Tribunal",
    "court": "Tribunal",
    "expected_number": "Número de sentencia",
    "decision_number": "Número de sentencia",
    "legal_issue": "Cuestión jurídica",
    "max_passages": "Cantidad máxima de pasajes",
    "page": "Página física del PDF",
    "query": "Texto que desea localizar",
}

NUMERIC = {
    "year", "year_from", "year_to",
    "limit", "max_passages", "page"
}

REQUIRED = {
    "tc": {"q"},
    "scj": {"q"},
    "recover": {"url", "expected_court", "expected_number"},
    "verify": {"url", "expected_court", "expected_number"},
    "analyze": {"url", "expected_court", "expected_number"},
    "foundations": {"url", "expected_court", "expected_number"},
    "excerpt": {"url", "expected_court", "expected_number", "page"},
    "registry": set(),
    "integrated": {"legal_issue", "court"},
}

STYLE = """
body{font-family:system-ui,sans-serif;background:#f4f6f9;
color:#10243e;margin:0;line-height:1.5}
header{background:#10243e;color:white;padding:24px}
header h1{margin:0;color:#e2c183}
main{max-width:1150px;margin:auto;padding:24px}
.grid{display:grid;grid-template-columns:
repeat(auto-fit,minmax(min(100%,300px),1fr));gap:18px}
section{background:white;border:1px solid #dce2e9;
border-radius:8px;padding:20px}
label{display:block;margin-top:12px;font-size:14px}
input,select,textarea{box-sizing:border-box;width:100%;
padding:9px;border:1px solid #aab5c2;border-radius:4px}
button{background:#10243e;color:white;border:0;
padding:12px 18px;border-radius:4px;margin-top:16px;
cursor:pointer}
a{color:#245c91}
pre{white-space:pre-wrap;overflow-wrap:anywhere;
background:white;padding:18px;border:1px solid #dce2e9}
.notice{background:#fff8e8;padding:15px;
border-left:4px solid #c5a059;margin-bottom:20px}
"""

def page(title, content, status=200):
    return HTMLResponse(
        "<!doctype html><html lang='es'><head>"
        "<meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title)} | ELCOHE-JURIS RD</title>"
        f"<style>{STYLE}</style></head><body>"
        "<header><h1>ELCOHE-JURIS RD</h1>"
        "<p>Inteligencia jurídica con rigor y fundamento</p>"
        "</header><main>"
        f"<h2>{escape(title)}</h2>{content}"
        "<p><a href='/portal'>Volver al portal principal</a></p>"
        "</main></body></html>",
        status_code=status,
        headers=PAGE_HEADERS,
    )

def field(name, required):
    label = escape(LABELS[name])
    req = " required" if required else ""
    if name in {"court", "expected_court"}:
        return (
            f"<label>{label}<select name='{name}'{req}>"
            "<option value=''>Seleccione</option>"
            "<option value='TC'>Tribunal Constitucional</option>"
            "<option value='SCJ'>Suprema Corte de Justicia</option>"
            "</select></label>"
        )
    kind = "number" if name in NUMERIC else (
        "url" if name in {"url", "official_pdf_url"} else "text"
    )
    attrs = ""
    if name == "q":
        attrs = " placeholder='Ej.: TC/0019/24 o tema jurídico'"
    elif name == "year":
        attrs = " min='2012' max='2100' placeholder='2024'"
    elif name in {"year_from", "year_to"}:
        attrs = " min='1908' max='2100'"
    elif name in NUMERIC:
        attrs = " min='1'"

    return (
        f"<label>{label}<input name='{name}' "
        f"type='{kind}'{req}{attrs}></label>"
    )

@router.get("/portal/research", include_in_schema=False)
async def research_page(request: Request):
    session = await active_session(request)
    if not session:
        raise HTTPException(401, "Sesión requerida.")

    csrf = escape(session["csrf"], quote=True)
    cards = []
    for key, (title, _, _, fields) in OPERATIONS.items():
        controls = "".join(
            field(name, name in REQUIRED[key]) for name in fields
        )
        cards.append(
            f"<section><h3>{escape(title)}</h3>"
            "<form method='post' action='/portal/research'>"
            f"<input type='hidden' name='csrf' value='{csrf}'>"
            f"<input type='hidden' name='operation' value='{key}'>"
            f"{controls}<button>Ejecutar consulta</button>"
            "</form></section>"
        )
    return page(
        "Centro de investigación jurisprudencial",
        "<div class='notice'>La localización de una sentencia "
        "no equivale a su verificación. Los fundamentos extraídos "
        "y las propuestas de ratio decidendi requieren revisión jurídica."
        "</div><div class='grid'>" + "".join(cards) + "</div>"
    )

@router.post("/portal/research", include_in_schema=False)
async def execute_research(request: Request):
    session = await active_session(request)
    if not session:
        raise HTTPException(401, "Sesión requerida.")

    if request.headers.get("content-type", "").split(";")[0].strip().lower() \
            != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Formato de solicitud no admitido.")

    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 16384:
            raise HTTPException(400, "Solicitud demasiado extensa.")

    try:
        form = parse_qs(
            raw.decode("utf-8"),
            keep_blank_values=True,
            max_num_fields=20
        )
    except (UnicodeError, ValueError):
        raise HTTPException(400, "Solicitud inválida.")

    if any(len(values) != 1 for values in form.values()):
        raise HTTPException(400, "Campos duplicados.")

    csrf = form.get("csrf", [""])[0]
    if not secrets.compare_digest(
        session["csrf"].encode(), csrf.encode()
    ):
        raise HTTPException(403, "Solicitud no autorizada.")

    operation = form.get("operation", [""])[0]
    if operation not in OPERATIONS:
        raise HTTPException(400, "Operación no permitida.")

    title, method, path, fields = OPERATIONS[operation]

    if set(form) - set(fields) - {"csrf", "operation"}:
        raise HTTPException(400, "Campos no permitidos.")

    payload = {}
    for name in fields:
        value = form.get(name, [""])[0].strip()
        if not value:
            if name in REQUIRED[operation]:
                raise HTTPException(400, "Faltan campos obligatorios.")
            continue

        maximum = 2048 if name in {"url", "official_pdf_url"} else 300
        if len(value) > maximum:
            raise HTTPException(400, "Campo demasiado extenso.")

        if name in NUMERIC:
            try:
                value = int(value)
            except ValueError:
                raise HTTPException(400, "Valor numérico inválido.")

        if name in {"court", "expected_court"} and value not in {"TC", "SCJ"}:
            raise HTTPException(400, "Tribunal inválido.")

        payload[name] = value

    for key in ("year", "year_from", "year_to"):
        if key in payload:
            minimum = 2012 if key == "year" else 1908
            if not minimum <= payload[key] <= 2100:
                return page(
                    "Datos incorrectos",
                    "<p>Introduzca un año válido de cuatro dígitos.</p>"
                    "<a href='/portal/research'>Corregir consulta</a>",
                    status=400,
                )

    if "limit" in payload:
        maximum = {"registry": 100, "foundations": 30}.get(
            operation, 20
        )
        if not 1 <= payload["limit"] <= maximum:
            raise HTTPException(400, "Cantidad de resultados inválida.")

    if operation == "tc":
        exact = canonical_tc_identifier(payload["q"])
        if exact:
            payload["q"] = exact
            if (
                "year" in payload
                and payload["year"] % 100 != int(exact[-2:])
            ):
                return page(
                    "Datos incorrectos",
                    "<p>El año no coincide con el número de sentencia.</p>"
                    "<a href='/portal/research'>Corregir consulta</a>",
                    status=400,
                )

    kwargs = {"params": payload} if method == "GET" else {"json": payload}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=request.app, raise_app_exceptions=False
            ),
            base_url="https://internal.local",
            timeout=90,
            follow_redirects=False
        ) as client:
            result = await asyncio.wait_for(
                client.request(
                    method, path,
                    headers={
                        "Authorization": "Bearer " + session["token"]
                    },
                    **kwargs
                ),
                timeout=90
            )
        status = result.status_code
        structured = None

        if status >= 500:
            output = "El servicio no pudo completar la consulta."
        else:
            try:
                structured = result.json()
                output = json.dumps(
                    structured, ensure_ascii=False, indent=2
                )
            except ValueError:
                output = "Respuesta no JSON."

    except (httpx.HTTPError, TimeoutError):
        structured = None
        status = 504
        output = "No pudo completarse la consulta."

    if len(output) > 120000:
        output = output[:120000] + "\n[Visualización parcial]"

    return page(
        title,
        f"<p>Estado del servicio: HTTP {status}</p>"
        + render_result(structured, output, status) +
        "<p><a href='/portal/research'>Nueva consulta</a></p>",
        status=status if 400 <= status <= 599 else 200,
    )


def official_link(value):
    from app import allowed_host
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme == "https"
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
            and allowed_host(parsed.hostname or "")
        ):
            return value
    except ValueError:
        pass
    return None


def render_result(data, output, status):
    if status >= 400:
        return (
            "<div class='notice'>No pudo completarse la consulta. "
            "Revise los parámetros introducidos.</div>"
            f"<pre>{escape(output)}</pre>"
        )

    if not isinstance(data, dict):
        return f"<pre>{escape(output)}</pre>"

    cards = []
    for group in ("verified_documents", "results", "items"):
        rows = data.get(group)
        if not isinstance(rows, list):
            continue

        for item in rows[:100]:
            if not isinstance(item, dict):
                continue

            metadata = item.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}

            verified = item.get("official_document_verified") is True
            number = escape(str(
                item.get("decision_number") or "Número no identificado"
            ))
            court = escape(str(item.get("court") or "No identificado"))
            date = escape(str(
                item.get("decision_date") or item.get("date")
                or metadata.get("date") or "No disponible"
            ))
            chamber = escape(str(
                item.get("chamber") or metadata.get("chamber")
                or "No disponible"
            ))
            case = escape(str(
                item.get("case_number") or metadata.get("case_number")
                or "No disponible"
            ))
            state = (
                "Documento oficialmente verificado"
                if verified else
                "Referencia registrada; verificación no acreditada aquí"
                if group == "items" else
                "Candidato pendiente de verificación"
            )

            card = (
                f"<section><h3>{number}</h3>"
                f"<p><strong>{state}</strong></p>"
                f"<p>Tribunal: {court}<br>Fecha: {date}<br>"
                f"Sala: {chamber}<br>Expediente: {case}</p>"
                "<p>La verificación documental no certifica "
                "automáticamente la ratio decidendi.</p>"
            )

            url = official_link(item.get("source_url"))
            if url:
                card += (
                    f"<p><a href='{escape(url, quote=True)}' "
                    "target='_blank' rel='noopener noreferrer'>"
                    "Consultar fuente oficial</a></p>"
                )

            identifier = item.get("id")
            if (
                verified
                and item.get("document_bytes_persisted") is True
                and type(identifier) is int
                and identifier > 0
            ):
                card += (
                    f"<p><a href='/portal/research/document/{identifier}'>"
                    "Descargar PDF verificado</a></p>"
                )

            cards.append(card + "</section>")

    message = escape(str(data.get("message") or ""))
    state = escape(str(data.get("status") or ""))
    return (
        f"<div class='notice'>{state}<br>{message}</div>"
        "<div class='grid'>" + "".join(cards) + "</div>"
        "<details><summary>Información técnica completa</summary>"
        f"<pre>{escape(output)}</pre></details>"
    )


@router.get(
    "/portal/research/document/{decision_id}",
    include_in_schema=False,
)
async def download_verified_pdf(
    request: Request, decision_id: int
):
    session = await active_session(request)
    if not session:
        raise HTTPException(401, "Sesión requerida.")

    from registry import get_verified_document

    result = await run_in_threadpool(
        get_verified_document, decision_id
    )
    if result.get("official_document_verified") is not True:
        raise HTTPException(422, "Documento no verificado.")

    return Response(
        content=result["document_bytes"],
        media_type="application/pdf",
        headers={
            **HEADERS,
            "Content-Disposition":
                f'attachment; filename="sentencia-{decision_id}.pdf"',
        },
    )
