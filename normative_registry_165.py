
"""Registro normativo especializado de ELCOHE-JURIS RD."""
import hashlib
import json
import re

from fastapi import HTTPException
from auth_access import connect_db
from knowledge_registry_165 import require_manager
from normative_engine_165 import (
    MAX_BYTES,
    extract_pages,
    identify_instrument,
    prepare_normative_pages,
    separate_legislative_closure,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS elcohe_normative_documents (
    id BIGSERIAL PRIMARY KEY,
    instrument_type TEXT NOT NULL,
    instrument_number TEXT NOT NULL,
    title TEXT NOT NULL,
    visibility TEXT NOT NULL
        CHECK (visibility IN ('GENERAL','ADMIN')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(instrument_type,instrument_number)
);

CREATE TABLE IF NOT EXISTS elcohe_normative_versions (
    id BIGSERIAL PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES elcohe_normative_documents(id),
    version INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    original_pdf BYTEA NOT NULL,
    source_url TEXT NOT NULL,
    source_type TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    official_source_verified BOOLEAN NOT NULL DEFAULT FALSE,
    instrument_identity_verified BOOLEAN NOT NULL DEFAULT FALSE,
    vigency_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(document_id,version),
    UNIQUE(document_id,sha256)
);

CREATE TABLE IF NOT EXISTS elcohe_normative_pages (
    version_id BIGINT NOT NULL
        REFERENCES elcohe_normative_versions(id),
    page INTEGER NOT NULL,
    raw_text TEXT NOT NULL,
    prepared_text TEXT NOT NULL,
    extraction_method TEXT NOT NULL,
    PRIMARY KEY(version_id,page)
);

CREATE TABLE IF NOT EXISTS elcohe_normative_audit (
    id BIGSERIAL PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    version_id BIGINT NOT NULL
        REFERENCES elcohe_normative_versions(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def init_schema(conn):
    with conn.cursor() as cur:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                cur.execute(statement)


def validate_package(pdf, evidence, kind, number):
    if not isinstance(pdf, bytes) or not pdf:
        raise HTTPException(422, "PDF inválido.")

    if len(pdf) > MAX_BYTES:
        raise HTTPException(422, "Documento demasiado grande.")

    sha = hashlib.sha256(pdf).hexdigest()

    if evidence.get("sha256") != sha:
        raise HTTPException(422, "Huella documental incompatible.")

    try:
        actual_pages = extract_pages(pdf)
    except Exception:
        raise HTTPException(422, "PDF no procesable.")

    pages = evidence.get("pages", [])

    if (
        not evidence.get("complete_document_processed")
        or evidence.get("page_count") != len(actual_pages)
        or len(pages) != len(actual_pages)
        or [p.get("page") for p in pages]
            != list(range(1, len(actual_pages) + 1))
    ):
        raise HTTPException(422, "Procesamiento incompleto.")

    for page in pages:
        if (
            not isinstance(page.get("text"), str)
            or not page["text"].strip()
            or len(page["text"]) > 100000
            or page.get("extraction_method")
                not in {"DIRECT_TEXT", "OCR_SPA"}
        ):
            raise HTTPException(422, "Página inválida.")

    identity = identify_instrument(pages, kind, number)

    if identity["status"] != "INSTRUMENT_CANDIDATE":
        raise HTTPException(
            422, "Identificación normativa insuficiente."
        )

    prepared = prepare_normative_pages(pages)

    return {
        "sha256": sha,
        "instrument_type": identity["instrument_type"],
        "instrument_number": identity["instrument_number"],
        "pages": prepared,
        "page_count": len(actual_pages),
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
    }


def store_normative_document(
    pdf, evidence, kind, number, title,
    source_url, visibility, actor
):
    require_manager(actor)

    title = title.strip()

    if (
        not title or len(title) > 300
        or visibility not in {"GENERAL", "ADMIN"}
        or not isinstance(source_url, str)
        or len(source_url) > 2000
    ):
        raise HTTPException(422, "Metadatos inválidos.")

    package = validate_package(
        pdf, evidence, kind, number
    )

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO elcohe_normative_documents
                    (instrument_type,instrument_number,
                     title,visibility)
                VALUES (%s,%s,%s,%s)
                ON CONFLICT
                    (instrument_type,instrument_number)
                DO NOTHING
            """, (
                package["instrument_type"],
                package["instrument_number"],
                title, visibility
            ))

            cur.execute("""
                SELECT id,title,visibility
                FROM elcohe_normative_documents
                WHERE instrument_type=%s
                  AND instrument_number=%s
                FOR UPDATE
            """, (
                package["instrument_type"],
                package["instrument_number"]
            ))

            document_id, old_title, old_visibility = cur.fetchone()

            if old_title != title or old_visibility != visibility:
                raise HTTPException(
                    409, "Clasificación normativa diferente."
                )

            cur.execute("""
                SELECT id,version
                FROM elcohe_normative_versions
                WHERE document_id=%s AND sha256=%s
            """, (document_id, package["sha256"]))

            existing = cur.fetchone()

            if existing:
                return {
                    "status": "DUPLICATE",
                    "version_id": existing[0],
                    "version": existing[1],
                    "sha256": package["sha256"],
                }

            cur.execute("""
                SELECT COALESCE(MAX(version),0)+1
                FROM elcohe_normative_versions
                WHERE document_id=%s
            """, (document_id,))

            version = cur.fetchone()[0]

            cur.execute("""
                INSERT INTO elcohe_normative_versions
                    (document_id,version,sha256,
                     original_pdf,source_url,source_type,
                     page_count)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
            """, (
                document_id, version,
                package["sha256"], pdf,
                source_url, "ADMINISTRATOR_SUPPLIED",
                package["page_count"]
            ))

            version_id = cur.fetchone()[0]

            cur.executemany("""
                INSERT INTO elcohe_normative_pages
                    (version_id,page,raw_text,
                     prepared_text,extraction_method)
                VALUES (%s,%s,%s,%s,%s)
            """, [
                (
                    version_id,
                    p["page"],
                    p["raw_text"],
                    p["text"],
                    p["extraction_method"]
                )
                for p in package["pages"]
            ])

            cur.execute("""
                INSERT INTO elcohe_normative_audit
                    (actor,action,version_id)
                VALUES (%s,'STORE_VERSION',%s)
            """, (actor["sub"], version_id))

            return {
                "status": "STORED",
                "document_id": document_id,
                "version_id": version_id,
                "version": version,
                "sha256": package["sha256"],
                "official_source_verified": False,
                "instrument_identity_verified": False,
                "vigency_verified": False,
                "review_required": True,
            }


def parse_normative_reference(query):
    import unicodedata

    instruments = re.findall(
        r"\b(ley|decreto|resoluci[oó]n)\s+"
        r"(?:n[uú]m(?:ero)?\.?\s*|no\.?\s*)?"
        r"(\d+(?:-\d+)?)\b",
        query, re.I
    )

    instruments = list(dict.fromkeys(
        (
            "".join(
                c for c in unicodedata.normalize(
                    "NFKD", kind.lower()
                )
                if not unicodedata.combining(c)
            ),
            number
        )
        for kind, number in instruments
    ))

    articles = list(dict.fromkeys(
        re.findall(
            r"\bart(?:[íi]culo)?\.?\s+"
            r"(\d+(?:-[a-z0-9]+)?)\b",
            query, re.I
        )
    ))

    if len(instruments) != 1 or len(articles) != 1:
        return None

    kind, number = instruments[0]

    return {
        "instrument_type": kind,
        "instrument_number": number,
        "article": articles[0].upper(),
    }


def retrieve_normative_evidence(query, actor):
    from normative_engine_165 import locate_instrument_article

    if (
        actor.get("role") not in {"admin", "user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    reference = parse_normative_reference(query)

    response = {
        "status": "NO_EXPLICIT_NORMATIVE_REFERENCE",
        "reference": reference,
        "items": [],
        "official_source_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "vigency_status": "VIGENCY_UNDETERMINED",
        "review_required": True,
    }

    if reference is None:
        return response

    restricted = (
        actor["role"] == "admin"
        or actor.get("knowledge_read_restricted") is True
    )

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT v.id,v.version,v.sha256,
                       d.title,v.source_url,v.source_type,
                       v.page_count
                FROM elcohe_normative_documents d
                JOIN elcohe_normative_versions v
                    ON v.document_id=d.id
                WHERE d.instrument_type=%s
                  AND d.instrument_number=%s
                  AND d.active=TRUE
                  AND (d.visibility='GENERAL' OR %s)
                ORDER BY v.version DESC
                LIMIT 1
            """, (
                reference["instrument_type"],
                reference["instrument_number"],
                restricted
            ))

            row = cur.fetchone()

            if not row:
                response["status"] = "NORMATIVE_DOCUMENT_NOT_FOUND"
                return response

            version_id, version, sha, title, url, source, count = row

            cur.execute("""
                SELECT page,prepared_text,extraction_method
                FROM elcohe_normative_pages
                WHERE version_id=%s
                ORDER BY page
            """, (version_id,))

            pages = [
                {
                    "page": p,
                    "text": text,
                    "extraction_method": method,
                }
                for p, text, method in cur.fetchall()
            ]

    if [p["page"] for p in pages] != list(range(1, count + 1)):
        response["status"] = "NORMATIVE_EVIDENCE_INCOMPLETE"
        return response

    body = separate_legislative_closure(pages)["body_pages"]

    result = locate_instrument_article(
        body,
        reference["instrument_type"],
        reference["instrument_number"],
        reference["article"]
    )

    response["status"] = result["status"]

    response["items"] = [
        {
            **candidate,
            "instrument_number": reference["instrument_number"],
            "instrument_type": reference["instrument_type"],
            "title": title,
            "version": version,
            "document_sha256": sha,
            "source_url": url,
            "source_type": source,
            "article_verified": False,
            "official_source_verified": False,
            "vigency_verified": False,
            "review_required": True,
        }
        for candidate in result.get("candidates", [])
    ]

    return response
