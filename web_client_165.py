
from __future__ import annotations

import json
from html import escape
import base64
import hashlib
import os
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from auth_access import (
    AUTH0_AUDIENCE,
    REQUIRED_PERMISSION,
    _auth0_domain_url,
    require_active_user,
    decode_access_token,
)

router = APIRouter()

BASE = "https://elcohe-juris-165-produccion.onrender.com"
COOKIE = "__Host-elcohe-session"
FLOW_COOKIE = "__Host-elcohe-oauth"

FLOWS = {}
SESSIONS = {}

MAX_FLOWS = 1000
MAX_SESSIONS = 1000
SESSION_TTL = 3600

HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy":
        "default-src 'none'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'none'",
}


def configuration():
    client = os.getenv("AUTH0_CLIENT_ID", "").strip()
    secret = os.getenv("AUTH0_CLIENT_SECRET", "").strip()
    audience = os.getenv("AUTH0_AUDIENCE", AUTH0_AUDIENCE).strip()

    if not client or not secret:
        raise HTTPException(503, "Cliente OAuth no configurado.")

    if audience != AUTH0_AUDIENCE:
        raise HTTPException(503, "Audiencia OAuth incompatible.")

    return client, secret, audience


def cleanup():
    now = time.time()
    for store in (FLOWS, SESSIONS):
        for key, value in list(store.items()):
            if value["expires"] <= now:
                store.pop(key, None)


def cookie(response, name, value, ttl):
    response.set_cookie(
        name, value,
        max_age=ttl,
        secure=True,
        httponly=True,
        samesite="lax",
        path="/",
    )


def clear_cookie(response, name):
    response.delete_cookie(
        name, path="/",
        secure=True, httponly=True, samesite="lax",
    )


def redirect(url):
    return RedirectResponse(url, status_code=303, headers=HEADERS)


@router.get("/", include_in_schema=False)
async def home():
    return redirect("/portal")


def _callback_url():
    base = os.getenv("RENDER_EXTERNAL_URL", BASE).strip()
    try:
        parsed = urlparse(base)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
            or parsed.port not in (None, 443)
        ):
            raise HTTPException(503, "URL pública del servicio no válida.")
    except ValueError as exc:
        raise HTTPException(503, "URL pública del servicio no válida.") from exc
    return base.rstrip("/") + "/auth/callback"


@router.get("/auth/login", include_in_schema=False)
async def login(request: Request):
    client, _, audience = configuration()
    cleanup()

    if len(FLOWS) >= MAX_FLOWS:
        raise HTTPException(503, "Intente nuevamente más tarde.")

    identifier = secrets.token_urlsafe(32)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)

    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()

    FLOWS[identifier] = {
        "state": state,
        "verifier": verifier,
        "expires": time.time() + 300,
    }

    params = {
        "response_type": "code",
        "client_id": client,
        "redirect_uri": _callback_url(),
        "audience": audience,
        "scope": REQUIRED_PERMISSION,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }

    response = redirect(
        _auth0_domain_url() + "/authorize?" + urlencode(params)
    )

    cookie(response, FLOW_COOKIE, identifier, 300)
    return response


@router.get("/auth/callback", include_in_schema=False)
async def callback(request: Request):
    cleanup()

    flow = FLOWS.pop(
        request.cookies.get(FLOW_COOKIE, ""), None
    )

    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")

    if (
        not flow or not code or not state
        or not secrets.compare_digest(flow["state"], state)
        or request.query_params.get("error")
    ):
        raise HTTPException(400, "Respuesta OAuth inválida o expirada.")

    client, secret, _ = configuration()

    try:
        async with httpx.AsyncClient(
            timeout=20, follow_redirects=False
        ) as http:
            result = await http.post(
                _auth0_domain_url() + "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": client,
                    "client_secret": secret,
                    "code": code,
                    "redirect_uri": _callback_url(),
                    "code_verifier": flow["verifier"],
                },
            )
        result.raise_for_status()
        token = result.json()["access_token"]

        if not isinstance(token, str) or not token:
            raise ValueError("Token inválido")

    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "No se pudo completar OAuth.")

    await require_active_user(request, token=token)
    claims = await run_in_threadpool(decode_access_token, token)

    ttl = min(SESSION_TTL, int(claims["exp"] - time.time()))

    if ttl <= 0:
        raise HTTPException(401, "Token expirado.")

    cleanup()

    if len(SESSIONS) >= MAX_SESSIONS:
        raise HTTPException(503, "Capacidad de sesiones alcanzada.")

    SESSIONS.pop(request.cookies.get(COOKIE, ""), None)

    identifier = secrets.token_urlsafe(32)
    SESSIONS[identifier] = {
        "token": token,
        "csrf": secrets.token_urlsafe(32),
        "expires": time.time() + ttl,
    }

    response = redirect("/portal")
    clear_cookie(response, FLOW_COOKIE)
    cookie(response, COOKIE, identifier, ttl)
    return response


async def active_session(request: Request):
    cleanup()
    identifier = request.cookies.get(COOKIE, "")
    session = SESSIONS.get(identifier)

    if not session:
        return None

    try:
        user = await require_active_user(
            request, token=session["token"]
        )
    except HTTPException:
        SESSIONS.pop(identifier, None)
        raise

    session["role"] = user["role"]
    session["sub"] = user.get("sub")
    return session


APP_HEADERS = {**HEADERS, "Content-Security-Policy":
    "default-src 'none'; style-src 'self'; img-src 'self'; "
    "manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"}

APP_MODES = {"PROFESIONAL": "Profesional", "DOCENTE": "Docente",
             "INVESTIGACION": "Investigación", "REVISION": "Revisión",
             "ADVERSARIAL": "Adversarial"}
# Reserved extension point: document protection before any external processing.
DOCUMENT_PROTECTION_ENABLED = False


def app_page(body, status_code=200):
    return HTMLResponse("<!doctype html><html lang='es'><head>"
        "<meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='theme-color' content='#10243e'><title>ELCOHE-JURIS RD</title>"
        "<link rel='manifest' href='/portal/manifest.webmanifest'>"
        "<link rel='stylesheet' href='/portal/app.css'></head><body>"
        "<header><img src='/portal/icon.svg' alt='' width='64' height='64'>"
        "<div><h1>ELCOHE-JURIS RD <small>1.6.5</small></h1>"
        "<p>Inteligencia jurídica con rigor y fundamento</p></div></header>"
        "<main>" + body + "</main><footer>Elvin C. Herrera Martínez · Abogado y profesor universitario"
        "<nav><a href='/about'>Acerca de</a> · <a href='/privacy'>Privacidad</a> · "
        "<a href='/terms'>Términos</a> · <a href='/support'>Soporte</a></nav></footer></body></html>",
        headers=APP_HEADERS, status_code=status_code)


@router.get("/portal/app.css", include_in_schema=False)
async def app_css():
    return Response("""*{box-sizing:border-box}body{margin:0;background:#f3f5f8;color:#10243e;font:16px/1.6 system-ui,sans-serif}header,footer{background:#10243e;color:white;padding:24px max(5vw,16px)}header{display:flex;align-items:center;gap:18px;border-bottom:4px solid #c8a45d}h1,p{margin:0 0 12px}h1{font-size:clamp(1.3rem,4vw,2rem)}small{font-size:.65em;color:#e7c982}main{max-width:1100px;margin:auto;padding:28px 5vw}section{background:white;border:1px solid #d5dce4;border-radius:12px;padding:22px;margin-bottom:20px}a{color:#245b91}footer a{color:#e7c982}button,.button{display:inline-block;background:#10243e;color:white;border:0;border-radius:6px;padding:12px 18px;font:inherit;text-decoration:none;cursor:pointer;margin:4px 8px 4px 0}label{display:block;margin-top:12px}textarea,select{width:100%;padding:12px;font:inherit;border:1px solid #8493a5;border-radius:6px;margin-bottom:14px}.generated{white-space:pre-wrap;overflow-wrap:anywhere;margin-bottom:16px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.85rem}article{overflow-wrap:anywhere;min-width:0;border-top:1px solid #d5dce4;padding:16px 0}.notice{background:#fff5df;padding:12px;border-left:4px solid #c8a45d}summary{cursor:pointer;font-weight:600}details{margin:12px 0}nav a{display:inline-block;margin-right:12px}a:focus-visible,button:focus-visible{outline:3px solid #c8a45d;outline-offset:3px}""", media_type="text/css", headers=HEADERS)


@router.get("/portal/icon.svg", include_in_schema=False)
async def app_icon():
    return Response("""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512"><rect width="512" height="512" rx="80" fill="#10243e"/><path d="M80 100H432V412H80Z" fill="none" stroke="#c8a45d" stroke-width="12"/><text x="256" y="300" text-anchor="middle" font-family="sans-serif" font-size="150" font-weight="bold" fill="#e7c982">EJ</text></svg>""", media_type="image/svg+xml", headers=HEADERS)


@router.get("/portal/manifest.webmanifest", include_in_schema=False)
async def app_manifest():
    return Response(json.dumps({"id":"/portal", "name":"ELCOHE-JURIS RD",
        "short_name":"ELCOHE-JURIS", "start_url":"/portal", "scope":"/portal",
        "display":"standalone", "lang":"es", "theme_color":"#10243e",
        "background_color":"#f3f5f8", "icons":[{"src":"/portal/icon.svg",
        "sizes":"any", "type":"image/svg+xml", "purpose":"any"}]}),
        media_type="application/manifest+json", headers=HEADERS)


@router.get("/portal", include_in_schema=False)
async def portal(request: Request):
    session = await active_session(request)
    if not session:
        return app_page("<section><h2>Espacio jurídico dominicano</h2>"
            "<p>Acceso individual autorizado a investigación y contexto jurídico.</p>"
            "<a class='button' href='/auth/login'>Iniciar sesión</a></section>")
    csrf = escape(session["csrf"], quote=True)
    options = "".join(f"<option value='{key}'>{label}</option>" for key,label in APP_MODES.items())
    admin_action = ""
    if session.get("role") == "admin":
        admin_action = ("<form method='post' action='/portal/admin/activate-m2m'>"
            f"<input type='hidden' name='csrf' value='{csrf}'>"
            "<button>Activar cliente M2M</button></form>")
    from legal_generation_165 import configured, PUBLIC_TOPICS, can_generate_draft
    pilot = ("<button name='generate' value='1'>Generar orientación metodológica (envío externo autorizado)</button>"
             if session.get("role") == "admin" and configured() else "")
    draft = ("<button name='generate' value='2'>Generar borrador jurídico conceptual (envío externo autorizado)</button>" if can_generate_draft(session) else "")
    topics = ("<details><summary>Consultas habilitadas para orientación externa</summary><ul>" + "".join("<li>" + escape(q) + "</li>" for q in PUBLIC_TOPICS) + "</ul></details>" if pilot or draft else "")
    return app_page("<section><h2>Preparar contexto jurídico</h2>"
        "<p>Introduzca una consulta abstracta sin datos personales ni confidenciales. Al elegir generación externa autoriza el envío de la consulta pública y extractos de documentos legislativos y judiciales públicos al proveedor; no introduzca expedientes reales. "
        "La recuperación documental no constituye una respuesta jurídica generada.</p>"
        "<form method='post' action='/portal/context'>"
        f"<input type='hidden' name='csrf' value='{csrf}'>"
        f"<label for='mode'>Modo jurídico</label><select id='mode' name='mode'>{options}</select>"
        "<label for='q'>Consulta</label><textarea id='q' name='q' required minlength='2' maxlength='500' rows='5'></textarea>"
        "<button>Recuperar contexto</button>" + pilot + draft + "</form>" + topics + "</section>"
        "<section><h2>Herramientas</h2><nav>"
        "<a href='/portal/research'>Centro de investigación jurisprudencial</a>"
        "<a href='/portal/normative'>Biblioteca normativa</a>"
        "<a href='/portal/knowledge'>Gestión del conocimiento jurídico</a>"
        "<a href='/portal/validation'>Validación funcional</a></nav></section>"
        f"{admin_action}<form method='post' action='/auth/logout'>"
        f"<input type='hidden' name='csrf' value='{csrf}'><button>Cerrar sesión</button></form>")


@router.post("/portal/context", include_in_schema=False)
async def portal_context(request: Request):
    session = await active_session(request)
    if not session:
        raise HTTPException(401, "Sesión requerida.")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Formato no admitido.")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 8192:
            raise HTTPException(400, "Solicitud demasiado extensa.")
    try:
        form = parse_qs(raw.decode(), keep_blank_values=True, max_num_fields=4)
    except (UnicodeError, ValueError):
        raise HTTPException(400, "Solicitud inválida.")
    if set(form) not in ({"csrf", "mode", "q"}, {"csrf", "mode", "q", "generate"}) or any(len(v)!=1 for v in form.values()):
        raise HTTPException(400, "Solicitud inválida.")
    if not secrets.compare_digest(session["csrf"].encode(), form["csrf"][0].encode()):
        raise HTTPException(403, "Solicitud no autorizada.")
    mode, query = form["mode"][0], form["q"][0].strip()
    if mode not in APP_MODES or not 2 <= len(query) <= 500:
        raise HTTPException(422, "Consulta o modo inválido.")
    actor = await require_active_user(request, token=session["token"])
    from legal_engine_165 import prepare_context_integrated
    if form.get("generate", ["0"]) not in (
        ["0"], ["1"], ["2"]
    ):
        raise HTTPException(422, "Operación no reconocida.")
    draft = form.get("generate") == ["2"]
    if draft:
        from legal_generation_165 import can_generate_draft, approved_query, PUBLIC_TOPICS
        if not can_generate_draft(actor):
            raise HTTPException(403, "Generación no autorizada.")
        canonical = approved_query(query, actor, draft=True)
        if canonical is None:
            return app_page("<section><h2>Tema público no habilitado</h2>"
                "<p>No se realizó envío externo. Puede recuperar contexto de cualquier consulta válida "
                "o elegir uno de los temas autorizados para generación:</p><ul>" +
                "".join("<li>" + escape(topic) + "</li>" for topic in PUBLIC_TOPICS) +
                "</ul><a class='button' href='/portal'>Nueva consulta</a></section>", status_code=422)
        query = canonical
    # For external drafts, retrieve only GENERAL evidence, even for administrators.
    retrieval_actor = {**actor, "role": "user", "knowledge_read_restricted": False} if draft else actor
    result = await prepare_context_integrated(query, mode, actor, limit=6)
    if draft:
        from legal_generation_165 import generate_pilot
        # Preserve authorized local evidence, but build a separate public-only outbound catalog.
        import asyncio
        from legal_engine_165 import safe_normative_evidence
        from legal_audit_165 import prepare_audit
        public_context = {"query": query, "mode": mode,
                          "normative_evidence": await asyncio.to_thread(safe_normative_evidence, query, retrieval_actor),
                          "public_jurisprudence_candidates": ((result.get("jurisprudential_evidence") or {}).get("external_search") or {}).get("candidates", [])}
        from public_juris_bridge_165 import public_judicial_extracts
        public_context["public_judicial_extracts"] = public_judicial_extracts((result.get("jurisprudential_evidence") or {}).get("verified_external_documents", []))
        public_context["public_document_extracts"] = result["public_document_extracts"]
        public_context["legal_audit"] = prepare_audit(public_context)
        result["generation_pilot"] = await generate_pilot(public_context, actor, consent=True, draft=True)
        # Resolve outbound IDs against the exact catalog used for the request.
        from legal_generation_165 import draft_evidence_payload
        result["generation_pilot"]["reference_metadata"] = [
            {k: v for k, v in item.items() if k in {"id", "title", "article", "article_candidate", "verified", "reference_kind", "source_url", "start_page", "end_page", "public_bytes_matched"}}
            for item in draft_evidence_payload(public_context)
            if item["id"] in result["generation_pilot"].get("evidence_ids", [])
        ]
    if form.get("generate") == ["1"]:
        from legal_generation_165 import generate_pilot, approved_query
        if actor.get("role") == "admin" and approved_query(query, actor) is not None:
            import asyncio
            from legal_engine_165 import safe_normative_evidence
            from legal_audit_165 import prepare_audit

            public_actor = {
                **actor,
                "role": "user",
                "knowledge_read_restricted": False,
            }
            public_context = {
                "query": query,
                "mode": mode,
                "normative_evidence": await asyncio.to_thread(
                    safe_normative_evidence, query, public_actor
                ),
            }
            public_context["legal_audit"] = prepare_audit(public_context)
            result["generation_pilot"] = await generate_pilot(
                public_context, actor, consent=True
            )
        else:
            result["generation_pilot"] = {
                "status": "DISABLED" if actor.get("role") != "admin"
                          else "PILOT_QUERY_NOT_ALLOWED",
                "generation_executed": False,
            }
    return app_page(render_context(result, actor))




def render_mode_protocol(result):
    from html import escape
    from legal_mode_protocols_165 import prepare_mode_protocol

    protocol = result.get("mode_protocol")

    if not isinstance(protocol, dict):
        return ""

    mode = protocol.get("mode")

    if mode not in APP_MODES:
        return ""

    protocol = prepare_mode_protocol(mode)

    def label(value):
        words = {
            "analisis": "análisis",
            "juridico": "jurídico",
            "juridicos": "jurídicos",
            "juridica": "jurídica",
            "juridicas": "jurídicas",
            "evaluacion": "evaluación",
            "fundamentacion": "fundamentación",
            "delimitacion": "delimitación",
            "busqueda": "búsqueda",
            "recuperacion": "recuperación",
            "verificacion": "verificación",
            "revision": "revisión",
            "interpretacion": "interpretación",
            "rubrica": "rúbrica",
            "instruccion": "instrucción",
            "correccion": "corrección",
            "contradiccion": "contradicción",
            "auditoria": "auditoría",
            "coherencia": "coherencia"
        }
        return escape(" ".join(
            words.get(word, word)
            for word in value.lower().split("_")
        ).capitalize())

    dimensions = "".join(
        "<li>" + label(item) + "</li>"
        for item in protocol["dimensions"]
    )

    deliverables = "".join(
        "<li>" + label(item) + "</li>"
        for item in protocol["deliverables"]
    )

    extra = ""

    if mode == "DOCENTE":
        extra = (
            "<p>Evaluación predeterminada: 100 puntos. "
            "Las soluciones se reservan cuando corresponda "
            "a una actividad evaluativa.</p>"
        )

    if mode == "ADVERSARIAL":
        extra = (
            "<p>Generación externa bloqueada para este modo.</p>"
        )

    return (
        '<section class="card">'
        "<h2>Protocolo metodológico</h2>"
        "<p>Modo: " + escape(APP_MODES[mode]) + "</p>"
        "<details><summary>Dimensiones del análisis</summary>"
        "<ul>" + dimensions + "</ul></details>"
        "<details><summary>Productos esperados</summary>"
        "<ul>" + deliverables + "</ul></details>"
        + extra +
        "<p>Protocolo preparado; no implica análisis "
        "jurídico ejecutado ni certificación automática.</p>"
        "</section>"
    )

def generation_failure_explanation(reason):
    explanations = {
        "DOCUMENTARY_LINK_MISMATCH":
            "El borrador fue rechazado porque un fragmento citado no coincide con el texto documental suministrado.",
        "DOCUMENTARY_LINK_MISSING":
            "El borrador fue rechazado porque faltan vínculos literales para algunas evidencias textuales.",
        "INVALID_DOCUMENTARY_LINKS":
            "La estructura de los vínculos documentales no cumple los controles establecidos.",
        "UNSUPPORTED_LEGAL_REFERENCE":
            "El borrador contiene referencias jurídicas sin respaldo documental suficiente.",
        "OUTPUT_ID_UNAUTHORIZED":
            "La respuesta contiene identificadores ajenos al catálogo autorizado.",
        "PROVIDER_TIMEOUT":
            "El proveedor externo no respondió dentro del tiempo establecido.",
        "PROVIDER_REFUSAL":
            "El proveedor externo no produjo una respuesta admisible.",
        "OUTPUT_LIMIT":
            "La respuesta alcanzó el límite de extensión autorizado.",
        "INVALID_JSON":
            "El proveedor devolvió una respuesta con formato no válido.",
        "INVALID_OUTPUT":
            "La respuesta externa no superó los controles de estructura.",
        "EMPTY_OUTPUT":
            "El proveedor externo no devolvió contenido utilizable.",
        "TRANSPORT_ERROR":
            "No fue posible completar la comunicación con el proveedor externo.",
    }

    if not reason:
        return ""

    if reason.startswith("DOCUMENTARY_ANCHOR_"):
        return (
            "El borrador no superó el control de anclajes "
            "documentales autorizados. Los fragmentos "
            "no admitidos quedan excluidos de la respuesta."
        )

    if reason == "UNEXPECTED_PROVIDER_QUOTATIONS":
        return (
            "El proveedor devolvió citas literales fuera "
            "del protocolo de reconstrucción documental."
        )

    if reason == "INVALID_EVIDENCE_CATALOG":
        return (
            "El catálogo documental no superó los controles "
            "de integridad previos al envío."
        )

    if reason == "OUTPUT_IDS_INVALID":
        return (
            "La selección de identificadores documentales "
            "no cumple el contrato establecido."
        )

    if reason.startswith("HTTP_"):
        return "El proveedor externo devolvió un error de servicio."

    return explanations.get(
        reason,
        "La respuesta externa no superó los controles establecidos."
    )


def documentary_audit_explanation(audit):
    status = (audit or {}).get("status")

    if status == "LITERAL_LINKS_MATCHED":
        return (
            "Los fragmentos vinculados coinciden literalmente "
            "con los textos suministrados. No acredita vigencia, "
            "pertinencia ni corrección jurídica."
        )

    if status == "NO_TEXTUAL_ANCHORS":
        return (
            "Desarrollo conceptual sin fragmentos documentales "
            "vinculados. No constituye fundamentación documental."
        )

    if status == "INVALID_LINKS":
        return "Los vínculos documentales presentan una estructura inválida."

    return (
        "Cotejo documental pendiente o insuficiente. "
        "No se presume respaldo jurídico de las afirmaciones."
    )



def generation_draft_details(pilot):
    """Display documentary support without legal certification."""
    from html import escape

    if not isinstance(pilot, dict):
        return ""

    if pilot.get("generation_executed") is not True:
        return ""

    if pilot.get("draft") is not True:
        return ""

    def e(value):
        return escape(
            str(value if value is not None else "—"),
            quote=True
        )

    def records(value):
        if not isinstance(value, list):
            return []

        return [
            item for item in value
            if isinstance(item, dict)
        ]

    classifications = {
        "CONCEPTUAL_ONLY":
            "Desarrollo doctrinal general no verificado.",
        "CONCEPTUAL_WITH_REFERENCE_HINTS":
            "Desarrollo conceptual con referencias pendientes de cotejo.",
        "DOCUMENTARY_ANCHORED":
            "Borrador con fragmentos documentales vinculados. "
            "Su pertinencia, vigencia y aplicabilidad jurídica "
            "permanecen sujetas a revisión.",
    }

    classification = pilot.get("draft_classification")

    if classification not in classifications:
        return ""

    parts = [
        "<p class='notice'>"
        + e(classifications[classification])
        + "</p>"
    ]

    selected_ids = {
        item for item in (pilot.get("evidence_ids") or [])
        if isinstance(item, str)
    }

    metadata = {
        item["id"]: item
        for item in records(pilot.get("reference_metadata"))
        if isinstance(item.get("id"), str)
        and item["id"] in selected_ids
    }

    links = [
        item
        for item in records(pilot.get("documentary_links"))
        if isinstance(item.get("id"), str)
        and item["id"] in selected_ids
        and isinstance(item.get("quote"), str)
        and item["quote"].strip()
    ]

    if classification == "DOCUMENTARY_ANCHORED" and links:
        parts.append(
            "<details><summary>Fragmentos documentales "
            "reconstruidos</summary>"
            "<p>El cotejo literal no certifica la interpretación "
            "jurídica ni la pertinencia del fragmento.</p>"
        )

        for link in links:
            record = metadata.get(link["id"], {})

            title = (
                record.get("title")
                or "Evidencia documental vinculada"
            )

            article = (
                record.get("article")
                or record.get("article_candidate")
            )

            parts.append(
                "<article><p>"
                + e(title)
                + (" · artículo " + e(article) if article else "")
                + "</p>"
            )

            if record.get("start_page") is not None:
                parts.append(
                    "<p>Página inicial de la evidencia: "
                    + e(record["start_page"])
                    + "</p>"
                )

            if record.get("source_url"):
                parts.append(
                    "<p>Fuente registrada: "
                    + e(record["source_url"])
                    + "</p>"
                )

            parts.append(
                "<blockquote>"
                + e(link["quote"])
                + "</blockquote></article>"
            )

        parts.append("</details>")

    hints = [
        item
        for item in records(pilot.get("reference_hints"))
        if isinstance(item.get("id"), str)
        and item["id"] not in selected_ids
    ]

    if hints:
        parts.append(
            "<h3>Referencias pendientes de cotejo</h3>"
            "<p>No constituyen fundamentos documentales "
            "del borrador ni acreditan el contenido, "
            "la vigencia o la aplicabilidad de las normas "
            "y decisiones mencionadas.</p><ul>"
        )

        for hint in hints:
            title = (
                hint.get("title")
                or "Referencia pendiente de identificación"
            )

            article = (
                hint.get("article")
                or hint.get("article_candidate")
            )

            parts.append(
                "<li>"
                + e(title)
                + (
                    " · artículo candidato " + e(article)
                    if article else ""
                )
                + "</li>"
            )

        parts.append("</ul>")

    parts.append(
        "<p>No existe certificación jurídica automática. "
        "La revisión profesional permanece obligatoria.</p>"
    )

    return "".join(parts)


def administrative_context_view(result):
    """Preserve administrative diagnostics without raw generation IDs."""
    view = dict(result)

    pilot = result.get("generation_pilot")

    if not isinstance(pilot, dict):
        return view

    allowed_fields = (
        "status",
        "generation_executed",
        "provider_request_attempted",
        "draft",
        "draft_classification",
        "failure_reason",
        "review_required",
        "semantic_verification_executed",
        "automatic_legal_certification",
        "legal_applicability_verified",
    )

    summary = {
        key: pilot[key]
        for key in allowed_fields
        if key in pilot
        and isinstance(pilot[key], (str, bool, int, float, type(None)))
    }

    for source, target in (
        ("evidence_ids", "selected_evidence_count"),
        ("reference_hints", "reference_hint_count"),
        ("documentary_links", "documentary_link_count"),
        ("reference_metadata", "reference_metadata_count"),
    ):
        value = pilot.get(source)

        summary[target] = (
            len(value) if isinstance(value, list) else 0
        )

    for name in ("documentary_audit", "reference_audit"):
        audit = pilot.get(name)

        if isinstance(audit, dict):
            summary[name] = {
                key: audit[key]
                for key in (
                    "status",
                    "semantic_verified",
                    "review_required",
                    "verification_executed",
                )
                if key in audit
                and isinstance(
                    audit[key],
                    (str, bool, int, float, type(None))
                )
            }

            for field in (
                "checks",
                "missing_textual_links",
                "missing_references",
                "unsupported_references",
            ):
                value = audit.get(field)

                if isinstance(value, list):
                    summary[name][field + "_count"] = len(value)

    view["generation_pilot"] = summary

    return view


def render_complementary_normative_sources(norm, actor):
    """Only authenticated holders of the existing restricted-reading permission."""
    if not (isinstance(actor,dict) and isinstance(actor.get('sub'),str) and actor['sub'].strip()
            and (actor.get('role')=='admin' or (actor.get('role')=='user'
            and actor.get('knowledge_read_restricted') is True))):
        return ''
    def e(value):
        return escape(str(value),quote=True)
    result=[]
    for c in norm.get('complementary_documentary_sources',[]):
        if (c.get('visibility')!='ADMIN' or c.get('review_required') is not True
            or c.get('source_role')!='STRUCTURAL_COMPLEMENTARY_REVIEW_ONLY'
            or any(c.get(k) is not False for k in ('article_verified','official_source_verified',
                'instrument_identity_verified','vigency_verified','legal_applicability_verified',
                'literal_fidelity_verified','boundary_verified','article_recovery_complete',
                'external_transfer_authorized','automatic_text_selection','automatic_legal_certification'))
            or hashlib.sha256(c['text'].encode('utf-8')).hexdigest()!=c.get('candidate_sha256')):
            raise ValueError('INVALID_COMPLEMENTARY_DOCUMENTARY_RENDER')
        result.append("<article data-complementary-source='"+e(c['source_sha256'])+
            "' data-complementary-article='"+e(c['article'])+"' data-complementary-passage='"+
            e(c['candidate_sha256'])+"'><h3>Fuente documental complementaria — Ley "+
            e(c['instrument_number'])+" · artículo candidato "+e(c['article'])+"</h3>"+
            "<p>Transcripción digital no certificada. Páginas "+e(c['start_page'])+"–"+e(c['end_page'])+
            ". No sustituye la fuente histórica registrada.</p>"+
            "<p class='notice'>Delimitación estructural candidata; autenticidad, fidelidad literal, vigencia y aplicabilidad pendientes de revisión profesional. "+
            ("Pasaje técnicamente truncado; no se reproduce íntegramente el artículo. " if c['truncated'] else "")+
            e(c['source_discrepancy'])+"</p><details><summary>Texto complementario para cotejo</summary><pre>"+
            e(c['text'])+"</pre></details><p>SHA-256 de la fuente complementaria: "+e(c['source_sha256'])+
            "</p><p>SHA-256 del vínculo histórico: "+e(c['historical_sha256'])+"</p></article>")
    return ''.join(result)


def render_context(result, actor):
    """Display evidence without treating candidate OCR as certified law."""
    def e(value):
        return escape(str(value if value is not None else "—"), quote=True)

    def status(value):
        return e({"THEMATIC_CANDIDATES_RECOVERED": "Referencias temáticas candidatas recuperadas",
                  "REGISTERED_JURISPRUDENCE_NOT_FOUND": "Sin coincidencias en el registro jurisprudencial",
                  "NO_RESULTS_CONFIRMED": "Sin resultados en la consulta ejecutada",
                  "NAMED_REFERENCES_RECOVERED": "Referencias documentales recuperadas",
                  "CANDIDATES_FOUND": "Decisiones candidatas localizadas",
                  "TIMEOUT": "Tiempo de espera agotado",
                  "EXTRACTION_FAILED": "Extracción no completada",
                  "DOCUMENTARY_CANDIDATES_RECOVERED": "Referencias documentales recuperadas",
                  "DOCUMENTARY_PAGE_CANDIDATES_RECOVERED": "Páginas documentales candidatas recuperadas",
                  "PARTIAL_DOCUMENTARY_RECOVERY": "Recuperación documental parcial",
                  "NO_DOCUMENTARY_CANDIDATES": "Sin candidatos documentales recuperados",
                  "PUBLIC_REGULATION_RECOVERY_REQUIRED": "Recuperación pública del reglamento requerida",
                  "NORMATIVE_DOCUMENT_NOT_FOUND": "Documento no localizado en el registro interno",
                  "NO_THEMATIC_CANDIDATES": "Sin candidatos temáticos en el registro",
                  "PUBLIC_ARCHIVE_MISS": "Documento no disponible en el archivo público interno",
                  "PUBLIC_ARCHIVE_HIT": "Documento localizado en el archivo público interno",
                  "PUBLIC_ARCHIVE_OCR_HIT": "Páginas persistentes localizadas",
                  "PUBLIC_ARCHIVE_OCR_MISS_OR_INVALID": "Páginas persistentes no disponibles o inválidas",
                  "PERSISTENT_PAGES_REUSED": "Páginas persistentes reutilizadas",
                  "ARCHIVED_ARTICLE_CANDIDATES": "Artículos candidatos recuperados del archivo",
                  "ARCHIVED_NO_DELIMITED_ARTICLES": "Sin artículos delimitados en el archivo",
                  "SOURCE_ACCESS_FAILED": "No fue posible acceder a la fuente pública",
                  "PUBLIC_RECOVERY_TIMEOUT": "Tiempo de recuperación pública agotado",
                  "DIRECT_TEXT": "Texto directo del PDF",
                  "OCR_OPERATOR_SUPPLIED": "OCR aportado por operador",
                  "PERSISTENT_PAGES": "Páginas persistentes"
                  }.get(value, value))

    def candidate_card(candidate):
        fields = [("Tribunal / sala informada", candidate.get("tribunal") or candidate.get("chamber")),
                  ("Fecha de decisión informada", candidate.get("date") or candidate.get("decision_date")),
                  ("Expediente", candidate.get("case_number")),
                  ("Boletín judicial", candidate.get("bulletin_number") or candidate.get("bulletin")),
                  ("Página", candidate.get("page")),
                  ("Título de la fuente", candidate.get("discovery_title")),
                  ("Número original informado", candidate.get("reported_decision_number"))]
        number = candidate.get("decision_number") or candidate.get("number")
        out = "<article><p>Decisión candidata: " + e(candidate.get("court")) + " · " + e(number) + "</p>"
        missing = []
        for label, value in fields:
            if value is None or str(value).strip() in {
                "", "N/D", "No informado por la fuente"
            }:
                missing.append(label)
                continue
            if label == "Fecha de decisión informada":
                from datetime import date
                try:
                    value = date.fromisoformat(
                        str(value)[:10]
                    ).strftime("%d/%m/%Y")
                except ValueError:
                    pass
            out += "<p>" + label + ": " + e(value) + "</p>"
        if missing:
            out += (
                "<details><summary>Datos bibliográficos pendientes</summary>"
                "<p>No informados por la fuente: "
                + e("; ".join(missing)) + "</p></details>"
            )
        for key, label in (("source_url", "Abrir documento localizado"), ("discovery_url", "Abrir página de localización")):
            url = candidate.get(key)
            if isinstance(url, str):
                try:
                    parsed = urlparse(url)
                    host = parsed.hostname or ""
                    safe = parsed.scheme == "https" and not parsed.username and not parsed.password and (host == "poderjudicial.gob.do" or host.endswith(".poderjudicial.gob.do") or host == "tribunalconstitucional.gob.do" or host.endswith(".tribunalconstitucional.gob.do"))
                except ValueError:
                    safe = False
                if safe:
                    out += "<p><a href='" + e(url) + "' target='_blank' rel='noopener noreferrer'>" + label + "</a></p>"
        out += "<p>Identidad, pertinencia y ratio decidendi pendientes de verificación.</p></article>"
        return out

    norm = result.get("normative_evidence") or {}
    juris = result.get("jurisprudential_evidence") or {}
    knowledge = result.get("knowledge") or {}
    audit = result.get("legal_audit") or {}
    admin = actor.get("role") == "admin"
    pilot = result.get("generation_pilot") if admin or (result.get("generation_pilot") or {}).get("draft") is True else None
    generated = bool(pilot and pilot.get("generation_executed") is True)
    if generated:
        notice = (
            "Respuesta externa generada; "
            "el motor documental no certifica conclusiones."
        )
    elif pilot and pilot.get("provider_request_attempted") is True:
        notice = (
            "Se intentó la generación externa, pero no se "
            "obtuvo una respuesta admisible."
        )
    elif pilot and pilot.get("provider_request_attempted") is False:
        notice = (
            "No se inició el envío al proveedor externo."
        )
    else:
        notice = (
            "No se ha ejecutado generación de respuestas "
            "en el motor documental."
        )
    parts = ["<section><h2>Contexto recuperado</h2><p>" + e(result.get("query")) +
             "</p><p>Modo: " + e(result.get("mode")) + "</p>"
             "<p class='notice'>Material sujeto a revisión profesional. " + notice + "</p>"
             "<a class='button' href='/portal'>Nueva consulta</a></section>",
             "<section><h2>Fundamentos normativos</h2><p>Estado: " + status(norm.get("status")) + "</p>"]
    if pilot:
        labels = {"PILOT_GENERATED": "Orientación generada", "PILOT_LIMIT": "Límite diario alcanzado",
                  "PILOT_QUOTA_UNAVAILABLE": "Control de consumo no disponible; no se realizó envío",
                  "PILOT_QUERY_NOT_ALLOWED": "Consulta no habilitada para envío externo",
                  "ADVERSARIAL_EXTERNAL_GENERATION_BLOCKED": "Generación externa bloqueada en modo Adversarial",
                  "DISABLED": "Generación deshabilitada", "PILOT_FAILED": "No se obtuvo una respuesta válida"}
        catalog = audit.get("evidence_catalog") or {}
        refs = []
        for identifier in pilot.get("evidence_ids") or []:
            record = (catalog.get(identifier) or {}).get("record") or {}
            refs.append(e(record.get("title") or "Referencia documental") +
                        (" · artículo candidato " + e(record["article"]) if record.get("article") else ""))
        if pilot.get("draft"):
            refs = [e(r.get("title") or "Referencia documental") + (" · artículo " +
                    e(r.get("article") or r.get("article_candidate")) if r.get("article") or r.get("article_candidate") else "") +
                    (" · pista pública para cotejo (no evidencia documental)" if r.get("reference_kind") == "PUBLIC_SEARCH_HINT" else (" · PDF institucional cotejado por huella" if r.get("public_bytes_matched") else " · PDF institucional recuperado; edición sin cotejo") + "; vigencia pendiente · página " + e(r.get("start_page")) + " · " + e(r.get("source_url")) if r.get("reference_kind") == "PUBLIC_DOCUMENT_EXTRACT" else " · pasaje de PDF judicial oficial; autoría y ratio pendientes · página " + e(r.get("start_page")) + " · " + e(r.get("source_url")) if r.get("reference_kind") == "PUBLIC_JUDICIAL_EXTRACT" else " · texto verificado documentalmente" if r.get("verified") else " · candidato para cotejo")
                    for r in pilot.get("reference_metadata", [])]
        local_refs = ""
        if pilot.get("draft") and generated:
            local_refs = "<h3>Referencias locales para cotejo (no atribuidas al borrador)</h3>"
            for item in norm.get("items", []):
                local_refs += "<p>" + e(item.get("title")) + " · artículo " + e(item.get("article")) + " · evidencia documental; revisar verificación abajo.</p>"
            local_refs += "<p>Conocimiento interno: " + e(knowledge.get("count", 0)) + " referencias. Consulte las decisiones candidatas en Jurisprudencia. No se presume que el proveedor haya utilizado estas referencias.</p>"
        draft_details = generation_draft_details(pilot)

        failure_notice = ""
        if not generated and pilot.get("failure_reason"):
            failure_notice = (
                "<p class='notice'>" +
                e(generation_failure_explanation(pilot["failure_reason"])) +
                " El contexto recuperado permanece disponible para revisión.</p>"
            )
        answer = pilot.get("text") or ""
        # Replace only known outbound identifiers with their human-readable labels.
        for ref in pilot.get("reference_metadata", []):
            label = str(ref.get("title") or "Referencia documental")
            article = ref.get("article") or ref.get("article_candidate")
            if article:
                label += " · artículo " + str(article)
            if ref.get("id"):
                answer = answer.replace(ref["id"], label)
        parts.insert(1, "<section><h2>" + ("Estado de generación" if not generated else ("Borrador con respaldo documental sujeto a revisión" if pilot.get("draft_classification") == "DOCUMENTARY_ANCHORED" else "Borrador conceptual sujeto a verificación") if pilot.get("draft") else "Orientación generativa piloto") + "</h2><p>" +
                     e(labels.get(pilot.get("status"), "Estado no reconocido")) + (" · Código: " + e(pilot["failure_reason"]) if admin and pilot.get("failure_reason") else "") +
                     "</p>" + failure_notice + "<div class='generated'>" + e(answer) + "</div><p>Referencias: " +
                     ("; ".join(refs) or "Sin referencias vinculadas") +
                     "</p>" + ("<p>Cotejo literal de referencias: " + e(documentary_audit_explanation(pilot.get("documentary_audit"))) + ". No equivale a auditoría semántica.</p>" if generated else "") + draft_details + local_refs + "<p>No certificada; revisión profesional obligatoria.</p></section>")
    recovery = result.get("normative_recovery_summary") or {}
    if recovery:
        parts.append(
            "<h3>Resumen de recuperación normativa</h3>"
            "<p>Estado: " + status(recovery.get("status")) +
            "</p><p>Candidatos públicos: " +
            e(recovery.get("public_candidate_count", 0)) +
            " · Artículos candidatos del registro: " +
            e(recovery.get("registry_article_candidate_count",
                len(norm.get("items") or []))) +
            " · Páginas candidatas del registro: " +
            e(recovery.get("registry_page_candidate_count", 0)) +
            "</p>"
        )
        for reference in recovery.get("unresolved_references") or []:
            parts.append(
                "<p>Referencia no resuelta: " +
                e(reference.get("instrument_type")) + " " +
                e(reference.get("instrument_number")) +
                " · Artículo " + e(reference.get("article")) +
                ". Requiere cotejo documental.</p>"
            )
        parts.append(
            "<p>Fuente oficial verificada: " +
            ("Sí" if recovery.get("official_source_verified") is True else "No") +
            " · Vigencia verificada: " +
            ("Sí" if recovery.get("vigency_verified") is True else "No") +
            "</p>"
        )
    if norm.get("thematic_reference_hint"):
        parts.append("<p>Referencia prioritaria para cotejo: " + e(norm["thematic_reference_hint"]) + "</p>")
    if "public_document_extracts" in result and result.get("mode") != "ADVERSARIAL":
        extracts = result["public_document_extracts"]
        parts.append("<h3>Recuperación legislativa pública</h3>")
        diagnostics = result.get("public_recovery_diagnostics") or []
        if diagnostics:
            parts.append("<details><summary>Diagnósticos de recuperación pública</summary>")
            for diagnostic in diagnostics:
                law = diagnostic.get("law")
                code = diagnostic.get("status")
                parts.append(
                    "<p>" + (e(law) + " · " if law else "") +
                    status(code) + " <small>(" + e(code) +
                    ")</small></p>"
                )
            parts.append("</details>")
        if not extracts:
            parts.append("<p>No se recuperaron artículos públicos delimitados; no implica ausencia de legislación.</p>")
        for item in extracts:
            parts.append("<article><p>" + e(item.get("title")) + " · Artículo candidato " + e(item.get("article")) +
                         " · Página " + e(item.get("start_page")) +
                         ("–" + e(item.get("end_page"))
                          if item.get("end_page") is not None
                          and item.get("end_page") != item.get("start_page")
                          else "") +
                         " · Método: " + status(item.get("extraction_method") or "No especificado") +
                         (" <small>(" + e(item["extraction_method"]) + ")</small>"
                          if item.get("extraction_method") else "") + "</p>" +
                         "<p class='notice'>" + e(item.get("notice") or "Extracción documental; vigencia y fidelidad pendientes.") + "</p>" +
                         "<details><summary>Texto público recuperado</summary><pre>" + e(item.get("text")) +
                         "</pre><p>Fuente: " + e(item.get("source_url")) + "</p></details></article>")
    article_groups = {}
    for item in norm.get("items") or []:
        key = (item.get("instrument_type"), item.get("instrument_number"), item.get("version"), item.get("document_sha256"), item.get("title"))
        article_groups.setdefault(key, []).append(item)
    for key, items in article_groups.items():
        parts.append("<article><h3>" + e(key[4] or key[1]) + "</h3>")
        for item in items:
            start = item.get("start_page", item.get("page_number"))
            end = item.get("end_page", item.get("page_number"))
            parts.append("<p>Artículo candidato: " + e(item.get("article")) +
                         " · Páginas: " + e(start) + ("–" + e(end) if end is not None and end != start else "") + "</p>")
            parts.append("<p class='notice'>Referencia documental: comprobar delimitación, fidelidad y vigencia antes de citar.</p>"
                         "<p>Artículo verificado: " + ("Sí" if item.get("article_verified") is True else "No") +
                         " · Fuente oficial verificada: " + ("Sí" if item.get("official_source_verified") is True else "No") +
                         " · Vigencia verificada: " + ("Sí" if item.get("vigency_verified") is True else "No") + "</p>")
            parts.append("<details><summary>Texto documental recuperado (puede contener OCR y otros artículos)</summary><pre>" +
                         e(item.get("text") or item.get("content")) + "</pre><p>Fuente: " + e(item.get("source_url")) + "</p></details>")
        parts.append("</article>")
    parts.append(render_complementary_normative_sources(norm, actor))
    groups = {}
    for page in norm.get("page_candidates") or []:
        key = (page.get("instrument_type"), page.get("instrument_number"), page.get("version_id"))
        groups.setdefault(key, []).append(page)
    for (kind, number, version), pages in groups.items():
        parts.append("<article><h3>" + e(str(kind or "Instrumento").capitalize()) + " " + e(number) +
                     "</h3><p>Versión documental: " + e(version) + " · Páginas candidatas; artículo no delimitado.</p>"
                     "<p class='notice'>Artículo, fuente oficial y vigencia no verificados.</p>")
        for page in pages:
            historical = page.get("historical_reference") or {}
            if historical:
                parts.append("<p>Gaceta candidata: " + e(historical.get("gazette_candidate")) +
                             " · Página del original: " + e(historical.get("original_page")) +
                             " · Procedencia estructural pendiente de cotejo. Fuente: " +
                             e(historical.get("source_url")) + "</p>")
            elif page.get("historical_provenance_status"):
                parts.append("<p>Procedencia histórica incompleta o inconsistente.</p>")
            parts.append("<details><summary>Página " + e(page.get("page")) + " · texto pendiente de cotejo</summary><pre>" +
                         e(page.get("text")) + "</pre></details>")
        parts.append("</article>")
    parts.append("</section><section><h2>Jurisprudencia</h2><p>" + status(juris.get("status")) + "</p>")
    for search in (juris.get("external_search") or {}).get("searches", []):
        parts.append("<p>" + e(search.get("court")) + ": " + status(search.get("status")) + (" — No fue posible extraer resultados; no implica ausencia de jurisprudencia." if search.get("status") == "EXTRACTION_FAILED" else " — Tiempo de espera agotado; búsqueda no concluida." if search.get("status") == "TIMEOUT" else "") + "</p>")
    for candidate in (juris.get("external_search") or {}).get("candidates", [])[:10]:
        parts.append(candidate_card(candidate))
    for item in juris.get("items") or []:
        parts.append("<details><summary>Decisión candidata: " + e(item.get("decision_number") or item.get("number")) +
                     "</summary><pre>" + e(json.dumps(item, ensure_ascii=False, indent=2, default=str)) + "</pre></details>")
    parts.append("<p>No se presume búsqueda exhaustiva ni ratio decidendi verificada.</p></section>")
    parts.append("<section><h2>Conocimiento interno y auditoría</h2><p>Referencias recuperadas: " +
                 e(knowledge.get("count", 0)) + " · Evidencias: " + e(audit.get("evidence_count", 0)) +
                 "</p><p>La recuperación no equivale a certificación jurídica.</p>")
    if admin:
        administrative_view = administrative_context_view(result)
        parts.append("<details><summary>Información técnica administrativa</summary><pre>" +
                     e(json.dumps(administrative_view, ensure_ascii=False, indent=2, default=str)) + "</pre></details>")
    parts.append("</section>")
    rendered_context = ("".join(parts))
    return render_mode_protocol(result) + rendered_context


async def validate_csrf(request: Request, expected: str) -> None:
    raw = await request.body()
    if len(raw) > 2048:
        raise HTTPException(400, "Solicitud inválida.")

    try:
        csrf = parse_qs(raw.decode()).get("csrf", [""])[0]
    except UnicodeError:
        raise HTTPException(400, "Solicitud inválida.")

    if not secrets.compare_digest(expected, csrf):
        raise HTTPException(403, "Solicitud no autorizada.")


@router.post("/auth/logout", include_in_schema=False)
async def logout(request: Request):
    cleanup()

    identifier = request.cookies.get(COOKIE, "")
    session = SESSIONS.get(identifier)

    if not session:
        response = redirect("/portal")
        clear_cookie(response, COOKIE)
        return response

    await validate_csrf(request, session["csrf"])

    SESSIONS.pop(identifier, None)

    response = redirect("/portal")
    clear_cookie(response, COOKIE)
    return response


@router.post("/portal/admin/activate-m2m", include_in_schema=False)
async def activate_m2m(request: Request):
    session = await active_session(request)
    if not session:
        raise HTTPException(401, "Se requiere una sesión autenticada.")
    if session.get("role") != "admin":
        raise HTTPException(403, "Se requiere permiso administrativo.")

    await validate_csrf(request, session["csrf"])

    client_id = os.getenv("AUTH0_CLIENT_ID", "").strip()
    if not client_id or len(client_id) > 247 or any(
        character.isspace() for character in client_id
    ):
        raise HTTPException(503, "Cliente M2M no configurado.")

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=request.app, raise_app_exceptions=False
            ),
            base_url="https://internal.local",
            timeout=20,
            follow_redirects=False,
        ) as http:
            result = await http.put(
                "/v1/admin/users/status",
                json={
                    "subject": f"{client_id}@clients",
                    "status": "ACTIVE",
                },
                headers={"Authorization": f"Bearer {session['token']}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(502, "No se pudo completar la autorización M2M.") from exc

    return HTMLResponse(
        f"HTTP {result.status_code}",
        status_code=result.status_code,
        headers=HEADERS,
    )
