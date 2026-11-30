from __future__ import annotations

import asyncio
import json
import secrets
from html import escape
from urllib.parse import parse_qs

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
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
    return (
        f"<label>{label}<input name='{name}' "
        f"type='{kind}'{req}></label>"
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

        if status >= 500:
            output = "El servicio no pudo completar la consulta."
        else:
            try:
                output = json.dumps(
                    result.json(), ensure_ascii=False, indent=2
                )
            except ValueError:
                output = "Respuesta no JSON."

    except (httpx.HTTPError, TimeoutError):
        status = 504
        output = "No pudo completarse la consulta."

    if len(output) > 120000:
        output = output[:120000] + "\n[Visualización parcial]"

    return page(
        title,
        f"<p>Estado del servicio: HTTP {status}</p>"
        f"<pre>{escape(output)}</pre>"
        "<p><a href='/portal/research'>Nueva consulta</a></p>",
        status=status if 400 <= status <= 599 else 200,
    )
