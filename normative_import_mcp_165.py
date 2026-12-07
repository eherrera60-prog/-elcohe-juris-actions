
import asyncio
import hashlib
import normative_ocr_165 as ocr
import re

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

import normative_engine_165 as engine
import normative_registry_165 as registry


def validate_request(
    source_url, instrument_type, instrument_number,
    title, operation, expected_sha256, visibility, actor
):
    if not actor or actor.get("role") != "admin":
        raise HTTPException(
            403, "Se requiere permiso administrativo."
        )

    registry.require_manager(actor)

    if not actor.get("sub"):
        raise HTTPException(403, "Identidad administrativa requerida.")

    if operation not in {"PREVIEW", "IMPORT"}:
        raise HTTPException(422, "Operacion invalida.")

    if visibility not in {"GENERAL", "ADMIN"}:
        raise HTTPException(422, "Visibilidad invalida.")

    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        raise HTTPException(422, "Titulo invalido.")

    if (
        not isinstance(source_url, str)
        or len(source_url) > 2000
        or not engine.allowed_source(source_url)
    ):
        raise HTTPException(422, "Fuente no autorizada.")

    if instrument_type not in {
        "ley", "decreto", "resolucion", "instrumento"
    }:
        raise HTTPException(422, "Tipo normativo no admitido.")

    if (
        not isinstance(instrument_number, str)
        or not instrument_number.strip()
        or len(instrument_number) > 100
    ):
        raise HTTPException(422, "Identificador invalido.")

    if operation == "IMPORT" and not (
        isinstance(expected_sha256, str)
        and re.fullmatch(r"[a-f0-9]{64}", expected_sha256)
    ):
        raise HTTPException(
            422, "La importacion requiere el SHA-256 de la vista previa."
        )


async def import_normative_document(
    source_url, instrument_type, instrument_number,
    title, actor, operation="PREVIEW",
    expected_sha256=None, visibility="GENERAL", enable_ocr=False
):
    try:
        validate_request(
            source_url, instrument_type, instrument_number,
            title, operation, expected_sha256, visibility, actor
        )
    except HTTPException as exc:
        if exc.status_code == 403:
            raise
        return {
            "status": "REQUEST_REJECTED",
            "http_status": exc.status_code,
            "reason": str(exc.detail),
            "document_stored": False,
            "review_required": True
        }

    try:
        recovered = await asyncio.wait_for(
            engine.recover_document(source_url),
            timeout=60
        )
    except asyncio.TimeoutError:
        return {
            "status": "DOCUMENT_RECOVERY_TIMEOUT",
            "document_stored": False,
            "review_required": True
        }

    pdf = recovered.pop("content", None)

    if not recovered.get("document_recovered"):
        return {
            **recovered,
            "document_stored": False,
            "review_required": True
        }

    if not isinstance(pdf, bytes):
        raise HTTPException(502, "Contenido documental invalido.")

    sha = hashlib.sha256(pdf).hexdigest()

    if sha != recovered.get("sha256"):
        raise HTTPException(502, "Integridad documental incompatible.")

    if operation == "IMPORT" and sha != expected_sha256:
        raise HTTPException(
            409, "El documento cambio desde la vista previa."
        )

    try:
        pages = await run_in_threadpool(engine.extract_pages, pdf)
    except Exception as exc:
        return {
            "status": "DOCUMENT_EXTRACTION_FAILED",
            "error_type": type(exc).__name__,
            "sha256": sha,
            "document_stored": False,
            "review_required": True
        }

    if not pages:
        raise HTTPException(422, "Documento sin paginas.")

    incomplete = [
        page["page"] for page in pages
        if not page["text"].strip()
    ]

    if incomplete:
        if not enable_ocr:
            return {
                "status": "OCR_REQUIRED",
                "sha256": sha,
                "page_count": len(pages),
                "pages_requiring_ocr": incomplete,
                "document_stored": False,
                "review_required": True
            }

        processed = await run_in_threadpool(
            ocr.recover_scanned_pages, pdf, pages
        )

        if processed["status"] != "OCR_COMPLETED":
            return {
                "status": processed["status"],
                "sha256": sha,
                "page_count": len(pages),
                "document_stored": False,
                "review_required": True
            }

        pages = processed["pages"]

    identity = await run_in_threadpool(
        engine.identify_instrument,
        pages, instrument_type, instrument_number
    )

    if identity.get("status") != "INSTRUMENT_CANDIDATE":
        return {
            "status": identity.get(
                "status", "INSTRUMENT_IDENTITY_UNRESOLVED"
            ),
            "sha256": sha,
            "identity": identity,
            "document_stored": False,
            "review_required": True
        }

    evidence = {
        "sha256": sha,
        "complete_document_processed": True,
        "page_count": len(pages),
        "pages": [
            {
                **page,
                "raw_text": page["text"],
                "extraction_method": page.get("extraction_method", "DIRECT_TEXT")
            }
            for page in pages
        ]
    }

    package = await run_in_threadpool(
        registry.validate_package,
        pdf, evidence, instrument_type, instrument_number
    )

    response = {
        "operation": operation,
        "source_url": source_url,
        "sha256": sha,
        "page_count": len(pages),
        "instrument_type": package["instrument_type"],
        "instrument_number": package["instrument_number"],
        "title": title.strip(),
        "visibility": visibility,
        "identity": identity,
        "official_host_validated": True,
        "document_recovered": True,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "title_verified": False,
        "vigency_verified": False,
        "legal_applicability_verified": False,
        "review_required": True
    }

    if operation == "PREVIEW":
        return {
            **response,
            "status": "PREVIEW_READY",
            "document_stored": False,
            "import_requires_expected_sha256": True
        }

    try:
        stored = await run_in_threadpool(
            registry.store_normative_document,
            pdf, evidence,
            instrument_type, instrument_number,
            title.strip(), source_url, visibility, actor
        )
    except HTTPException as exc:
        if exc.status_code == 403:
            raise
        return {
            **response,
            "status": (
                "STORAGE_CONFLICT"
                if exc.status_code == 409
                else "STORAGE_REJECTED"
            ),
            "http_status": exc.status_code,
            "document_stored": False,
            "storage_outcome": "UNCONFIRMED",
            "review_required": True
        }
    except Exception as exc:
        import logging
        import re

        sqlstate = getattr(exc, "sqlstate", None)
        if not isinstance(sqlstate, str) or not re.fullmatch(
            r"[A-Z0-9]{5}", sqlstate
        ):
            sqlstate = None

        logging.getLogger(__name__).error(
            "Normative storage failure: type=%s sqlstate=%s",
            type(exc).__name__, sqlstate
        )

        return {
            **response,
            "status": "STORAGE_FAILED",
            "error_type": type(exc).__name__,
            "sqlstate": sqlstate,
            "document_stored": False,
            "storage_outcome": "UNCONFIRMED",
            "review_required": True
        }

    return {
        **response,
        **stored,
        "document_stored": stored["status"] == "STORED",
        "already_registered": stored["status"] == "DUPLICATE"
    }
