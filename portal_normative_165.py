
"""Portal autenticado de administración normativa."""

import json
import secrets

from email import policy
from email.parser import BytesParser
from html import escape

from fastapi import Request, HTTPException
from starlette.concurrency import run_in_threadpool

from web_client_165 import router, redirect, render_complementary_normative_sources
from portal_knowledge_165 import (
    get_session,
    get_actor,
    render,
    hidden,
    read_form,
)
from knowledge_registry_165 import require_manager

import normative_registry_165 as registry
from normative_engine_165 import MAX_BYTES

MAX_JSON = 8 * 1024 * 1024
MAX_REQUEST = MAX_BYTES + MAX_JSON + 65536


def parse_package(content_type, raw, csrf):
    if len(raw) > MAX_REQUEST:
        raise HTTPException(413, "Solicitud demasiado extensa.")

    if (
        not content_type.lower().startswith(
            "multipart/form-data;"
        )
        or "\r" in content_type
        or "\n" in content_type
        or len(content_type) > 500
    ):
        raise HTTPException(415, "Formato no admitido.")

    try:
        message = BytesParser(
            policy=policy.default
        ).parsebytes(
            b"Content-Type: "
            + content_type.encode("ascii")
            + b"\r\nMIME-Version: 1.0\r\n\r\n"
            + raw
        )
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Formulario inválido.")

    if not message.is_multipart() or message.defects:
        raise HTTPException(400, "Formulario inválido.")

    allowed = {
        "csrf", "pdf", "evidence", "kind",
        "number", "title", "source_url", "visibility"
    }

    fields = {}

    for part in message.iter_parts():
        name = part.get_param(
            "name", header="content-disposition"
        )

        if (
            name not in allowed | {"operation"}
            or name in fields
            or part.is_multipart()
            or part.defects
            or part.get_content_disposition() != "form-data"
        ):
            raise HTTPException(400, "Campo inválido.")

        fields[name] = part.get_payload(decode=True)

    if not allowed <= set(fields) or set(fields) - allowed - {"operation"}:
        raise HTTPException(422, "Campos incompletos.")

    if not secrets.compare_digest(
        fields["csrf"], csrf.encode()
    ):
        raise HTTPException(403, "Solicitud no autorizada.")

    if (
        len(fields["pdf"]) > MAX_BYTES
        or len(fields["evidence"]) > MAX_JSON
    ):
        raise HTTPException(413, "Archivo demasiado extenso.")

    try:
        evidence = json.loads(fields["evidence"])

        metadata = {
            key: fields[key].decode("utf-8")
            for key in (
                "kind", "number", "title",
                "source_url", "visibility"
            )
        }

    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(422, "Paquete documental inválido.")

    if (
        not isinstance(evidence, dict)
        or not isinstance(evidence.get("pages"), list)
        or any(
            not isinstance(page, dict)
            for page in evidence["pages"]
        )
    ):
        raise HTTPException(422, "Evidencia inválida.")

    if "operation" in fields:
        if fields["operation"] not in {b"PREVIEW", b"IMPORT"}:
            raise HTTPException(422, "Operación inválida.")
        metadata["operation"] = fields["operation"].decode("ascii")
    return fields["pdf"], evidence, metadata


@router.get("/portal/normative", include_in_schema=False)
async def normative_home(request: Request):
    session = await get_session(request)

    if not session:
        return redirect("/portal")

    csrf = escape(session["csrf"])

    body = (
        "<h2>Motor normativo dominicano</h2>"
        "<p class='notice'>La recuperación documental no acredita "
        "automáticamente la autenticidad, fidelidad literal "
        "ni vigencia de una disposición.</p>"
        "<section><h2>Consultar disposición normativa</h2>"
        "<form method='post'>"
        + hidden(session["csrf"], "search") +
        "<label>Referencia legislativa</label>"
        "<input name='query' required maxlength='500' "
        "placeholder='Artículo 1384 del Código Civil'>"
        "<button>Consultar artículo</button></form></section>"
    )

    if session["role"] == "admin":
        body += (
            "<section><h2>Incorporar documento normativo</h2>"
            "<form method='post' "
            "action='/portal/normative/import' "
            "enctype='multipart/form-data'>"
            f"<input type='hidden' name='csrf' value='{csrf}'>"
            "<label>Tipo de instrumento</label>"
            "<select name='kind'>"
            "<option value='ley'>Ley</option>"
            "<option value='decreto'>Decreto</option>"
            "<option value='resolucion'>Resolución</option>"
            "<option value='instrumento'>Código o Constitución</option>"
            "</select>"
            "<label>Número o identificador normativo</label>"
            "<input name='number' required maxlength='50' "
            "list='named-instruments'>"
            "<datalist id='named-instruments'>"
            "<option value='CONSTITUCION'>Constitución</option>"
            "<option value='CODIGO_CIVIL'>Código Civil</option>"
            "<option value='CODIGO_PROCEDIMIENTO_CIVIL'>Procedimiento Civil</option>"
            "<option value='CODIGO_TRABAJO'>Código de Trabajo</option>"
            "<option value='CODIGO_PROCESAL_PENAL'>Procesal Penal</option>"
            "<option value='CODIGO_PENAL'>Código Penal</option>"
            "<option value='CODIGO_COMERCIO'>Código de Comercio</option>"
            "</datalist>"
            "<p>Para códigos y Constitución seleccione su identificador. "
            "Para leyes, decretos y resoluciones introduzca su número.</p>"
            "<label>Título</label>"
            "<input name='title' required maxlength='300'>"
            "<label>Fuente declarada</label>"
            "<input name='source_url' maxlength='2000'>"
            "<label>Acceso</label>"
            "<select name='visibility'>"
            "<option value='ADMIN'>Restringido</option>"
            "<option value='GENERAL'>Usuarios autorizados</option>"
            "</select>"
            "<label>PDF original</label>"
            "<input type='file' name='pdf' "
            "accept='.pdf' required>"
            "<label>Evidencia documental JSON</label>"
            "<input type='file' name='evidence' "
            "accept='.json' required>"
            "<p>Para documentos históricos, adjunte evidencia con historical_provenance. "
            "Revise el PDF y el texto antes de incorporar.</p>"
            "<button name='operation' value='PREVIEW'>Validar sin guardar</button>"
            "<button name='operation' value='IMPORT'>Incorporar documento</button>"
            "</form></section>"
        )

    return render(body)


@router.post("/portal/normative", include_in_schema=False)
async def normative_search(request: Request):
    session = await get_session(request)

    if not session:
        raise HTTPException(401, "Sesión requerida.")

    data = await read_form(request, session)
    actor = await get_actor(session)

    query = data.get("query", "").strip()

    from auth_access import knowledge_reader_subjects

    actor["knowledge_read_restricted"] = (
        actor["role"] == "admin"
        or actor["sub"] in knowledge_reader_subjects()
    )



    if data.get("operation") == "decision_record":
        require_manager(actor)

        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Confirmación requerida.")

        try:
            raw_ids = data.get("evidence_ids", "")
            if len(raw_ids) > 2000:
                raise ValueError()
            evidence_ids = [
                int(value.strip())
                for value in raw_ids.split(",")
            ]
        except ValueError:
            raise HTTPException(422, "Identificadores inválidos.")

        result = await run_in_threadpool(
            registry.record_legal_decision,
            query,
            data.get("document_sha256", ""),
            data.get("dimension", ""),
            data.get("conclusion", ""),
            data.get("reference_date", ""),
            evidence_ids,
            data.get("motivation", ""),
            data.get("research_scope", ""),
            actor
        )

        return render(
            "<h2>Decisión jurídica registrada</h2>"
            f"<p>Identificador: {result['decision_id']}</p>"
            "<p>Pendiente de revisión independiente.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") in {
        "decision_verify", "decision_revoke"
    }:
        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Confirmación requerida.")

        try:
            decision_id = int(data.get("decision_id", ""))
        except ValueError:
            raise HTTPException(422, "Decisión inválida.")

        result = await run_in_threadpool(
            registry.control_legal_decision,
            decision_id,
            "verify" if data["operation"] == "decision_verify"
            else "revoke",
            data.get("motivation", ""),
            actor
        )

        return render(
            "<h2>Control de decisión jurídica</h2>"
            f"<p>{escape(result['status'])}</p>"
            "<p>Actuación registrada en el historial.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") == "decision_history":
        rows = await run_in_threadpool(
            registry.legal_decision_history,
            query, actor
        )

        body = "<h2>Historial de decisiones jurídicas</h2>"

        if not rows:
            body += "<p>No existen decisiones registradas.</p>"

        labels = {
            "decision_id": "Identificador",
            "dimension": "Determinación jurídica",
            "conclusion": "Conclusión",
            "reference_date": "Fecha de referencia",
            "motivation": "Motivación jurídica",
            "research_scope": "Alcance de la investigación",
            "created_at": "Fecha de registro",
            "reviewed_at": "Fecha de revisión",
            "review_motivation": "Motivación del revisor",
            "revoked_at": "Fecha de revocación",
            "revocation_motivation": "Motivo de revocación",
            "supporting_evidence_ids": "Evidencias determinantes",
            "version": "Versión documental",
            "document_sha256": "Huella documental",
            "status": "Estado"
        }

        for row in rows:
            body += "<section>"

            for key, label in labels.items():
                value = row.get(key)
                if value is not None:
                    body += (
                        f"<p>{escape(label)}</p>"
                        f"<pre>{escape(str(value))}</pre>"
                    )

            actions = []

            if (
                registry.can_verify_normative(actor)
                and not row["own_decision"]
                and row["status"] ==
                    "LEGAL_DECISION_PENDING_REVIEW"
            ):
                actions.append((
                    "decision_verify",
                    "Registrar revisión independiente"
                ))

            if (
                actor["role"] == "admin"
                and not row["revoked_at"]
            ):
                actions.append((
                    "decision_revoke", "Revocar decisión"
                ))

            for operation, label in actions:
                body += (
                    "<form method='post'>"
                    + hidden(session["csrf"], operation)
                    + f"<input type='hidden' name='decision_id' "
                    f"value='{row['decision_id']}'>"
                    "<label>Motivación jurídica</label>"
                    "<textarea name='motivation' required "
                    "minlength='30' maxlength='12000'></textarea>"
                    "<label><input type='checkbox' "
                    "name='confirmed' value='yes' required>"
                    " Confirmo esta actuación.</label>"
                    f"<button>{label}</button></form>"
                )

            body += "</section>"

        return render(
            body + "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") in {
        "validation_verify", "validation_revoke"
    }:
        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Confirmacion requerida.")

        try:
            evidence_id = int(data.get("evidence_id", ""))
        except ValueError:
            raise HTTPException(422, "Evidencia invalida.")

        result = await run_in_threadpool(
            registry.control_normative_validation_evidence,
            evidence_id,
            "verify" if data["operation"] == "validation_verify"
            else "revoke",
            data.get("justification", ""),
            actor
        )

        return render(
            "<h2>Control de evidencia normativa</h2>"
            f"<p>Estado: {escape(result['status'])}</p>"
            "<p>La revision no certifica automaticamente "
            "autenticidad oficial ni vigencia.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") == "official_compare":
        require_manager(actor)

        result = await registry.compare_official_document(
            query,
            data.get("document_sha256", ""),
            actor
        )

        body = "<h2>Comparacion con fuente oficial</h2>"

        for key, value in result.items():
            body += (
                f"<p>{escape(key)}: "
                f"{escape(str(value))}</p>"
            )

        return render(
            body + "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") == "validation_record":
        require_manager(actor)

        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Confirmacion requerida.")

        try:
            page = int(data.get("source_page", ""))
        except ValueError:
            raise HTTPException(422, "Pagina invalida.")

        payload = {
            "evidence_type": data.get("evidence_type", ""),
            "source_url": data.get("source_url", ""),
            "source_sha256": data.get("source_sha256", ""),
            "source_page": page,
            "evidence_text": data.get("evidence_text", ""),
            "event_date": data.get("event_date", ""),
            "justification": data.get("justification", "")
        }

        result = await run_in_threadpool(
            registry.record_normative_validation_evidence,
            query,
            data.get("document_sha256", ""),
            payload,
            actor
        )

        return render(
            "<h2>Evidencia normativa registrada</h2>"
            f"<p>Estado: {escape(result['status'])}</p>"
            f"<p>Evidencia: {result['evidence_id']}</p>"
            "<p>Pendiente de verificacion juridica.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") == "validation_history":
        if actor["role"] != "admin" and not (
            registry.can_verify_normative(actor)
        ):
            raise HTTPException(403, "Acceso no autorizado.")

        rows = await run_in_threadpool(
            registry.list_normative_validation_evidence,
            query, actor
        )

        body = "<h2>Evidencias de autenticidad y vigencia</h2>"

        if not rows:
            body += (
                "<p>No existen evidencias normativas "
                "registradas para esta disposicion.</p>"
            )

        labels = {
            "id": "Identificador",
            "evidence_type": "Tipo de evidencia",
            "article": "Articulo",
            "source_url": "Fuente declarada",
            "source_sha256": "Huella documental",
            "source_page": "Pagina",
            "evidence_text": "Texto documental",
            "event_date": "Fecha del evento",
            "assessment_date": "Fecha de evaluacion",
            "justification": "Justificacion",
            "created_at": "Fecha de registro",
            "verified_at": "Fecha de revision independiente",
            "revoked_at": "Fecha de revocacion",
            "verification_reason": "Fundamento de revision",
            "revocation_reason": "Motivo de revocacion",
            "evidence_status": "Estado de la evidencia"
        }

        for row in rows:
            body += "<section>"

            for key, value in row.items():
                if value is not None:
                    body += (
                        f"<p>{escape(labels.get(key, key))}</p>"
                        f"<pre>{escape(str(value))}</pre>"
                    )

            if not row.get("revoked_at"):
                operations = []

                if actor["role"] == "admin":
                    operations.append((
                        "validation_revoke", "Revocar evidencia"
                    ))

                if (
                    registry.can_verify_normative(actor)
                    and not row.get("verified_at")
                ):
                    operations.append((
                        "validation_verify",
                        "Registrar revision independiente"
                    ))

                for operation, label in operations:
                    body += (
                        "<form method='post'>"
                        + hidden(session["csrf"], operation) +
                        f"<input type='hidden' name='evidence_id' "
                        f"value='{row['id']}'>"
                        "<label>Fundamento de la actuacion</label>"
                        "<textarea name='justification' required "
                        "maxlength='4000'></textarea>"
                        "<label><input type='checkbox' "
                        "name='confirmed' value='yes' required>"
                        " Confirmo esta actuacion.</label>"
                        f"<button>{label}</button></form>"
                    )

            body += "</section>"

        return render(
            body + "<a href='/portal/normative'>Nueva consulta</a>"
        )


    if data.get("operation") in {"revoke", "verify"}:
        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Confirmacion requerida.")

        try:
            review_id = int(data.get("review_id", ""))
        except ValueError:
            raise HTTPException(422, "Revision invalida.")

        result = await run_in_threadpool(
            registry.control_article_review,
            review_id,
            data["operation"],
            data.get("justification", ""),
            actor
        )

        return render(
            "<h2>Control de revision normativa</h2>"
            f"<p>Estado: {escape(result['status'])}</p>"
            "<p>Autenticidad y vigencia independientes.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )

    if data.get("operation") == "history":
        rows = await run_in_threadpool(
            registry.review_history, query, actor
        )

        body = "<h2>Historial de revisiones normativas</h2>"

        for row in rows:
            body += (
                "<section>"
                f"<h3>Revision {row['id']}</h3>"
            )

            for key, value in row.items():
                if value is not None:
                    body += (
                        f"<p>{escape(key)}</p>"
                        f"<pre>{escape(str(value))}</pre>"
                    )

            if not row["revoked_at"]:
                body += (
                    "<form method='post'>"
                    + hidden(session["csrf"], "revoke") +
                    f"<input type='hidden' name='review_id' "
                    f"value='{row['id']}'>"
                    "<label>Motivo de revocacion</label>"
                    "<textarea name='justification' required "
                    "maxlength='4000'></textarea>"
                    "<label><input type='checkbox' name='confirmed' "
                    "value='yes' required> Confirmo la revocacion.</label>"
                    "<button>Revocar revision</button></form>"
                )

            body += "</section>"

        return render(
            body + "<a href='/portal/normative'>Nueva consulta</a>"
        )


    if data.get("operation") == "review":
        require_manager(actor)

        if data.get("confirmed") != "yes":
            raise HTTPException(422, "Debe confirmar el cotejo documental.")

        result = await run_in_threadpool(
            registry.record_article_review,
            query,
            data.get("document_sha256", ""),
            data.get("reviewed_text", ""),
            data.get("justification", ""),
            actor
        )

        return render(
            "<h2>Revision normativa registrada</h2>"
            f"<p>Estado: {escape(result['status'])}</p>"
            f"<p>Revision: {result['review_id']}</p>"
            "<p>Texto revisado por el administrador. "
            "Autenticidad oficial y vigencia pendientes.</p>"
            "<a href='/portal/normative'>Nueva consulta</a>"
        )


    if data.get("operation") != "search":
        raise HTTPException(400, "Operación no admitida.")

    if not 2 <= len(query) <= 500:
        raise HTTPException(422, "Consulta inválida.")

    result = await run_in_threadpool(
        registry.retrieve_normative_context,
        query, actor
    )

    body = (
        "<h2>Resultado normativo</h2>"
        f"<p>Estado: {escape(result['status'])}</p>"
    )

    body += render_complementary_normative_sources(result, actor)
    for item in result["items"]:
        body += (
            "<section>"
            f"<h2>{escape(item['title'])}</h2>"
            f"<p>Artículo: {escape(item['article'])}</p>"
            f"<p>Páginas: {item['start_page']}–"
            f"{item['end_page']}</p>"
            f"<p>Versión: {item['version']}</p>"
            f"<p>Fuente declarada: "
            f"{escape(item['source_url'])}</p>"
            f"<p>{'Texto cotejado por el administrador; verificacion juridica independiente pendiente.' if item.get('article_text_reviewed') else 'Texto candidato pendiente de cotejo juridico.'}</p>"
            f"<pre>{escape(item['text'])}</pre>"
            f"<small>SHA-256: "
            f"{escape(item['document_sha256'])}</small>"
            "</section>"
        )

    for page in result.get("page_candidates", []):
        body += (
            "<section><h2>Página documental pendiente de cotejo</h2>"
            f"<p>{escape(str(page['instrument_type']))} "
            f"{escape(str(page['instrument_number']))} — página {page['page']}</p>"
            "<p>No acredita identidad de artículo, vigencia ni aplicabilidad.</p>"
            f"<pre>{escape(page['text'])}</pre>"
            f"<small>SHA-256: {escape(page['document_sha256'])}</small>"
            "</section>"
        )

    # Las operaciones de revisión requieren una referencia individual.
    if result["status"] not in {
        "ARTICLE_CANDIDATE", "ARTICLE_TEXT_REVIEWED", "ARTICLE_TEXT_VERIFIED"
    } or registry.parse_normative_reference(query) is None:
        return render(body + "<a href='/portal/normative'>Nueva consulta</a>")

    if (
        actor["role"] == "admin"
        and len(result["items"]) == 1
        and result["status"] in {
            "ARTICLE_CANDIDATE", "ARTICLE_TEXT_REVIEWED", "ARTICLE_TEXT_VERIFIED"
        }
        and not result["items"][0].get("truncated")
    ):
        item = result["items"][0]

        body += (
            "<section><h2>Cotejo documental del articulo</h2>"
            "<p>Confronte el texto con el PDF original antes "
            "de registrar una revision.</p>"
            "<form method='post'>"
            + hidden(session["csrf"], "review") +
            f"<input type='hidden' name='query' value='{escape(query)}'>"
            f"<input type='hidden' name='document_sha256' "
            f"value='{escape(item['document_sha256'])}'>"
            "<label>Texto cotejado</label>"
            f"<textarea name='reviewed_text' rows='24' "
            f"maxlength='50000' required>{escape(item['text'])}</textarea>"
            "<label>Justificacion de las correcciones</label>"
            "<textarea name='justification' rows='5' "
            "maxlength='4000' required></textarea>"
            "<label><input type='checkbox' name='confirmed' "
            "value='yes' required> He cotejado el texto con el PDF "
            "de esta version documental.</label>"
            "<button>Registrar revision documental</button>"
            "</form></section>"
        )


    if actor["role"] == "admin" and len(result["items"]) == 1:
        body += (
            "<form method='post'>"
            + hidden(session["csrf"], "history") +
            f"<input type='hidden' name='query' value='{escape(query)}'>"
            "<button>Consultar historial de revisiones</button>"
            "</form>"
        )

    if (
        registry.can_verify_normative(actor)
        and result["status"] == "ARTICLE_TEXT_REVIEWED"
        and len(result["items"]) == 1
    ):
        item = result["items"][0]

        body += (
            "<section><h2>Verificacion independiente</h2>"
            "<form method='post'>"
            + hidden(session["csrf"], "verify") +
            f"<input type='hidden' name='review_id' "
            f"value='{item['review_id']}'>"
            "<label>Fundamento del cotejo independiente</label>"
            "<textarea name='justification' required "
            "maxlength='4000'></textarea>"
            "<label><input type='checkbox' name='confirmed' "
            "value='yes' required> Confirmo la fidelidad literal "
            "tras examinar el documento original.</label>"
            "<button>Registrar verificacion independiente</button>"
            "</form></section>"
        )


    if actor["role"] == "admin" and len(result["items"]) == 1:
        item = result["items"][0]

        fields = (
            f"<input type='hidden' name='query' "
            f"value='{escape(query)}'>"
            f"<input type='hidden' name='document_sha256' "
            f"value='{escape(item['document_sha256'])}'>"
        )

        body += (
            "<section><h2>Autenticidad y vigencia normativa</h2>"
            "<form method='post'>"
            + hidden(session["csrf"], "official_compare")
            + fields +
            "<button>Comparar documento con fuente oficial</button>"
            "</form>"
            "<form method='post'>"
            + hidden(session["csrf"], "validation_history")
            + fields +
            "<button>Consultar evidencias normativas</button>"
            "</form>"
            "<form method='post'>"
            + hidden(session["csrf"], "validation_record")
            + fields +
            "<label>Tipo de evidencia</label>"
            "<select name='evidence_type'>"
        )

        labels = {
            "OFFICIAL_SOURCE": "Procedencia oficial",
            "INSTRUMENT_IDENTITY": "Identidad del instrumento",
            "PROMULGATION": "Promulgacion",
            "OFFICIAL_PUBLICATION": "Publicacion oficial",
            "ENTRY_INTO_FORCE": "Entrada en vigor",
            "AMENDMENT": "Modificacion",
            "REPEAL": "Derogacion",
            "TRANSITIONAL_PROVISION": "Disposicion transitoria",
            "TEMPORAL_APPLICABILITY": "Aplicabilidad temporal"
        }

        for key, label in labels.items():
            body += (
                f"<option value='{key}'>{label}</option>"
            )

        body += (
            "</select>"
            "<label>URL oficial declarada</label>"
            f"<input name='source_url' required maxlength='2000' "
            f"value='{escape(item['source_url'])}'>"
            "<label>SHA-256 de la evidencia</label>"
            f"<input name='source_sha256' required maxlength='64' "
            f"pattern='[0-9a-fA-F]{{64}}' "
            f"value='{escape(item['document_sha256'])}'>"
            "<small>Si utiliza otro documento, sustituya "
            "esta huella por la de la evidencia correspondiente.</small>"
            "<label>Pagina</label>"
            "<input type='number' name='source_page' min='1' required>"
            "<label>Fecha del evento juridico</label>"
            "<input type='date' name='event_date'>"
            "<label>Texto documental</label>"
            "<textarea name='evidence_text' required "
            "maxlength='50000'></textarea>"
            "<label>Justificacion</label>"
            "<textarea name='justification' required "
            "maxlength='4000'></textarea>"
            "<label><input type='checkbox' name='confirmed' "
            "value='yes' required> Confirmo el registro de evidencia "
            "pendiente de verificacion.</label>"
            "<button>Registrar evidencia normativa</button>"
            "</form></section>"
        )


    if (
        actor["role"] != "admin"
        and registry.can_verify_normative(actor)
        and len(result["items"]) == 1
    ):
        body += (
            "<form method='post'>"
            + hidden(session["csrf"], "validation_history") +
            f"<input type='hidden' name='query' value='{escape(query)}'>"
            "<button>Consultar evidencias normativas</button>"
            "</form>"
        )


    if len(result["items"]) == 1 and (
        actor["role"] == "admin"
        or registry.can_verify_normative(actor)
    ):
        item = result["items"][0]

        body += (
            "<section><h2>Decisiones jurídicas motivadas</h2>"
            "<p>Las conclusiones requieren motivación, evidencias "
            "determinantes y revisión independiente.</p>"
            "<form method='post'>"
            + hidden(session["csrf"], "decision_history")
            + f"<input type='hidden' name='query' "
            f"value='{escape(query)}'>"
            "<button>Consultar decisiones jurídicas</button>"
            "</form>"
        )

        if actor["role"] == "admin" and result["status"] in {
            "ARTICLE_CANDIDATE",
            "ARTICLE_TEXT_REVIEWED",
            "ARTICLE_TEXT_VERIFIED"
        }:
            body += (
                "<form method='post'>"
                + hidden(session["csrf"], "decision_record")
                + f"<input type='hidden' name='query' "
                f"value='{escape(query)}'>"
                f"<input type='hidden' name='document_sha256' "
                f"value='{escape(item['document_sha256'])}'>"
                "<label>Determinación jurídica</label>"
                "<select name='dimension' required>"
                "<option value='OFFICIAL_AUTHENTICITY'>"
                "Autenticidad oficial</option>"
                "<option value='INSTRUMENT_IDENTITY'>"
                "Identidad normativa</option>"
                "<option value='FORMAL_VALIDITY'>"
                "Validez formal</option>"
                "<option value='VIGENCY'>Vigencia</option>"
                "<option value='TEMPORAL_APPLICABILITY'>"
                "Aplicabilidad temporal</option>"
                "</select>"
                "<label>Conclusión jurídica</label>"
                "<select name='conclusion' required>"
                "<option value='UNDETERMINED'>Indeterminada</option>"
                "<option value='SUPPORTED'>Sustentada</option>"
                "<option value='NOT_SUPPORTED'>No sustentada</option>"
                "</select>"
                "<label>Fecha de referencia</label>"
                "<input type='date' name='reference_date' required>"
                "<label>Identificadores de evidencias revisadas</label>"
                "<input name='evidence_ids' required maxlength='2000' "
                "placeholder='1,2,3'>"
                "<label>Motivación jurídica</label>"
                "<textarea name='motivation' required "
                "minlength='30' maxlength='12000'></textarea>"
                "<label>Alcance y límites de la investigación</label>"
                "<textarea name='research_scope' required "
                "minlength='20' maxlength='12000'></textarea>"
                "<label><input type='checkbox' name='confirmed' "
                "value='yes' required> Confirmo el registro "
                "de esta decisión para revisión independiente.</label>"
                "<button>Registrar decisión jurídica</button>"
                "</form>"
            )

        body += "</section>"

    return render(
        body + "<a href='/portal/normative'>Nueva consulta</a>"
    )


@router.post("/portal/normative/import", include_in_schema=False)
async def normative_import(request: Request):
    session = await get_session(request)

    if not session:
        raise HTTPException(401, "Sesión requerida.")

    actor = await get_actor(session)
    require_manager(actor)

    raw = bytearray()

    async for part in request.stream():
        if len(raw) + len(part) > MAX_REQUEST:
            raise HTTPException(413, "Solicitud demasiado extensa.")
        raw.extend(part)

    pdf, evidence, metadata = await run_in_threadpool(
        parse_package,
        request.headers.get("content-type", ""),
        bytes(raw),
        session["csrf"]
    )

    from normative_historical_portal_165 import process_package
    result = await run_in_threadpool(
        process_package,
        pdf, evidence,
        metadata["kind"],
        metadata["number"],
        metadata["title"],
        metadata["source_url"],
        metadata["visibility"],
        actor, metadata.get("operation")
    )

    if result["status"] == "PREVIEW_READY":
        return render("<h2>Validación sin almacenamiento</h2><pre>" + escape(json.dumps(result, ensure_ascii=False, indent=2)) + "</pre><a href='/portal/normative'>Volver</a>")

    return render(
        "<section><h2>Resultado de incorporación</h2>"
        f"<p>Estado: {escape(result['status'])}</p>"
        f"<p>Versión: {result['version']}</p>"
        f"<p>SHA-256: {escape(result['sha256'])}</p>"
        "<p>Documento pendiente de verificación jurídica.</p>"
        "<a href='/portal/normative'>Volver al motor normativo</a>"
        "</section>"
    )
