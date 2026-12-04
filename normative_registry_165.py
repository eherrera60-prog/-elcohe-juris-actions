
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



SCHEMA += '''
CREATE TABLE IF NOT EXISTS elcohe_normative_article_reviews (
    id BIGSERIAL PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES elcohe_normative_versions(id),
    article TEXT NOT NULL,
    start_page INTEGER NOT NULL CHECK (start_page > 0),
    end_page INTEGER NOT NULL CHECK (end_page >= start_page),
    candidate_text TEXT NOT NULL,
    reviewed_text TEXT NOT NULL,
    reviewed_sha256 TEXT NOT NULL,
    justification TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS elcohe_normative_reviews_lookup
ON elcohe_normative_article_reviews
(version_id, article, id DESC);
'''



SCHEMA += '''
CREATE TABLE IF NOT EXISTS elcohe_normative_review_revocations (
    review_id BIGINT PRIMARY KEY
        REFERENCES elcohe_normative_article_reviews(id),
    actor TEXT NOT NULL,
    justification TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS elcohe_normative_review_verifications (
    review_id BIGINT PRIMARY KEY
        REFERENCES elcohe_normative_article_reviews(id),
    verifier TEXT NOT NULL,
    reviewed_sha256 TEXT NOT NULL,
    justification TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
'''



SCHEMA += '''
CREATE TABLE IF NOT EXISTS elcohe_normative_validation_evidence (
    id BIGSERIAL PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES elcohe_normative_versions(id),
    evidence_type TEXT NOT NULL CHECK (
        evidence_type IN (
            'OFFICIAL_SOURCE',
            'INSTRUMENT_IDENTITY',
            'PROMULGATION',
            'OFFICIAL_PUBLICATION',
            'ENTRY_INTO_FORCE',
            'AMENDMENT',
            'REPEAL',
            'TRANSITIONAL_PROVISION',
            'TEMPORAL_APPLICABILITY'
        )
    ),
    article TEXT,
    source_url TEXT NOT NULL,
    source_sha256 TEXT,
    source_page INTEGER CHECK (source_page > 0),
    evidence_text TEXT NOT NULL,
    event_date DATE,
    assessment_date DATE NOT NULL DEFAULT CURRENT_DATE,
    justification TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS elcohe_normative_validation_lookup
ON elcohe_normative_validation_evidence
(version_id,evidence_type,id DESC);
'''



SCHEMA += '''
CREATE TABLE IF NOT EXISTS
elcohe_normative_validation_verifications (
    evidence_id BIGINT PRIMARY KEY REFERENCES
        elcohe_normative_validation_evidence(id),
    verifier TEXT NOT NULL,
    justification TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS
elcohe_normative_validation_revocations (
    evidence_id BIGINT PRIMARY KEY REFERENCES
        elcohe_normative_validation_evidence(id),
    actor TEXT NOT NULL,
    justification TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
'''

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

    if result["status"] not in {
        "ARTICLE_CANDIDATE", "ARTICLE_AMBIGUOUS"
    }:
        return response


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


    if (
        response["status"] == "ARTICLE_CANDIDATE"
        and len(response["items"]) == 1
    ):
        with connect_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT r.id,r.reviewed_text,
                           r.reviewed_sha256,r.created_at
                    FROM elcohe_normative_article_reviews r
                    WHERE r.version_id=%s AND r.article=%s
                      AND NOT EXISTS (
                          SELECT 1
                          FROM elcohe_normative_review_revocations x
                          WHERE x.review_id=r.id
                      )
                    ORDER BY r.id DESC LIMIT 1
                """, (version_id, reference["article"]))

                review = cur.fetchone()

        response["items"][0] = apply_article_review(
            response["items"][0], review
        )

        if response["items"][0].get("article_text_reviewed"):
            response["status"] = "ARTICLE_TEXT_REVIEWED"

            item = response["items"][0]

            with connect_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT f.reviewed_sha256,f.created_at
                        FROM elcohe_normative_review_verifications f
                        JOIN elcohe_normative_article_reviews r
                            ON r.id=f.review_id
                        WHERE f.review_id=%s
                          AND f.verifier<>r.reviewer
                          AND NOT EXISTS (
                              SELECT 1
                              FROM elcohe_normative_review_revocations x
                              WHERE x.review_id=f.review_id
                          )
                    """, (item["review_id"],))

                    verification = cur.fetchone()

            if (
                verification
                and verification[0] == item["reviewed_sha256"]
            ):
                item["article_verified"] = True
                item["text_status"] = "ARTICLE_TEXT_VERIFIED"
                item["verified_at"] = verification[1].isoformat()
                response["article_verified"] = True
                response["status"] = "ARTICLE_TEXT_VERIFIED"



    if len(response["items"]) == 1 and response["status"] in {
        "ARTICLE_CANDIDATE",
        "ARTICLE_TEXT_REVIEWED",
        "ARTICLE_TEXT_VERIFIED"
    }:
        response["items"][0]["validation_evidence"] = (
            read_validation_context(
                version_id, reference["article"]
            )
        )


    from normative_assessment_165 import assess_normative_evidence

    for item in response.get("items", []):
        evidence = read_validation_context(
            version_id, item["article"]
        )
        item["normative_assessment"] = (
            assess_normative_evidence(evidence)
        )

    return response


def validate_review(text, justification):
    if not isinstance(text, str) or not isinstance(justification, str):
        raise HTTPException(422, "Revision invalida.")

    text = text.strip()
    justification = justification.strip()

    if not 10 <= len(text) <= 50000:
        raise HTTPException(422, "Texto cotejado invalido.")

    if not 10 <= len(justification) <= 4000:
        raise HTTPException(422, "Justificacion insuficiente.")

    return text, justification


def apply_article_review(item, review):
    if review is None:
        return item

    review_id, text, sha, created_at = review

    if hashlib.sha256(text.encode("utf-8")).hexdigest() != sha:
        return {**item, "review_integrity_error": True}

    return {
        **item,
        "candidate_text": item["text"],
        "text": text,
        "text_status": "ADMINISTRATOR_TEXT_REVIEWED",
        "article_text_reviewed": True,
        "article_verified": False,
        "review_id": review_id,
        "reviewed_sha256": sha,
        "reviewed_at": created_at.isoformat(),
        "official_source_verified": False,
        "vigency_verified": False,
        "review_required": True,
    }


def record_article_review(
    query, expected_sha, text, justification, actor
):
    require_manager(actor)

    text, justification = validate_review(
        text, justification
    )

    evidence = retrieve_normative_evidence(query, actor)

    if len(evidence["items"]) != 1:
        raise HTTPException(409, "Articulo no identificado univocamente.")

    item = evidence["items"][0]

    if item["document_sha256"] != expected_sha:
        raise HTTPException(409, "La version documental ha cambiado.")

    candidate = item.get("candidate_text", item["text"])

    if item.get("truncated"):
        raise HTTPException(409, "Texto candidato incompleto.")

    from normative_engine_165 import ARTICLE_HEADER

    heading = ARTICLE_HEADER.match(text)

    if (
        not heading
        or heading.group(1).upper().replace("–", "-")
            != item["article"]
    ):
        raise HTTPException(422, "Numero de articulo incompatible.")

    if len(list(ARTICLE_HEADER.finditer(text))) != 1:
        raise HTTPException(422, "El texto contiene varios articulos.")

    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT d.id
                FROM elcohe_normative_documents d
                WHERE d.instrument_type=%s
                  AND d.instrument_number=%s
                  AND d.active=TRUE
                FOR UPDATE
            """, (
                item["instrument_type"],
                item["instrument_number"]
            ))

            document = cur.fetchone()

            if not document:
                raise HTTPException(409, "Documento no disponible.")

            cur.execute("""
                SELECT id,sha256
                FROM elcohe_normative_versions
                WHERE document_id=%s
                ORDER BY version DESC LIMIT 1
            """, (document[0],))

            version = cur.fetchone()

            if not version or version[1] != expected_sha:
                raise HTTPException(409, "Version documental modificada.")

            cur.execute("""
                INSERT INTO elcohe_normative_article_reviews
                    (version_id,article,start_page,end_page,
                     candidate_text,reviewed_text,reviewed_sha256,
                     justification,reviewer)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
            """, (
                version[0], item["article"],
                item["start_page"], item["end_page"],
                candidate, text, sha,
                justification, actor["sub"]
            ))

            review_id = cur.fetchone()[0]

            cur.execute("""
                INSERT INTO elcohe_normative_audit
                    (actor,action,version_id)
                VALUES (%s,'ARTICLE_TEXT_REVIEWED',%s)
            """, (actor["sub"], version[0]))

    return {
        "status": "ARTICLE_REVIEW_STORED",
        "review_id": review_id,
        "reviewed_sha256": sha,
        "article_verified": False,
        "official_source_verified": False,
        "vigency_verified": False,
    }


def normative_reviewer_subjects():
    import os
    return frozenset(
        subject.strip()
        for subject in os.getenv(
            "ELCOHE_NORMATIVE_REVIEWER_SUBJECTS", ""
        ).split(",")
        if subject.strip()
    )


def can_verify_normative(actor):
    return (
        actor.get("role") in {"admin", "user"}
        and bool(actor.get("sub"))
        and actor["sub"] in normative_reviewer_subjects()
    )


def require_independent_reviewer(actor, author):
    if not can_verify_normative(actor):
        raise HTTPException(403, "Revisor normativo no autorizado.")

    if actor["sub"] == author:
        raise HTTPException(
            403, "No se permite verificar el cotejo propio."
        )


def review_justification(value):
    if not isinstance(value, str):
        raise HTTPException(422, "Justificacion invalida.")

    value = value.strip()

    if not 10 <= len(value) <= 4000:
        raise HTTPException(422, "Justificacion insuficiente.")

    return value


def review_history(query, actor):
    require_manager(actor)

    evidence = retrieve_normative_evidence(query, actor)

    if len(evidence["items"]) != 1:
        raise HTTPException(409, "Articulo no identificado.")

    item = evidence["items"][0]

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.id,r.reviewer,r.created_at,
                       r.reviewed_text,r.reviewed_sha256,
                       r.justification,r.candidate_text,
                       x.actor,x.justification,x.created_at,
                       f.verifier,f.justification,f.created_at,
                       f.reviewed_sha256
                FROM elcohe_normative_article_reviews r
                JOIN elcohe_normative_versions v
                    ON v.id=r.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                LEFT JOIN elcohe_normative_review_revocations x
                    ON x.review_id=r.id
                LEFT JOIN elcohe_normative_review_verifications f
                    ON f.review_id=r.id
                WHERE v.sha256=%s
                  AND d.instrument_type=%s
                  AND d.instrument_number=%s
                  AND r.article=%s
                ORDER BY r.id DESC
            """, (
                item["document_sha256"],
                item["instrument_type"],
                item["instrument_number"],
                item["article"]
            ))

            keys = (
                "id", "reviewer", "created_at",
                "text", "sha256", "justification",
                "candidate_text", "revoked_by",
                "revocation_reason", "revoked_at",
                "verifier", "verification_reason",
                "verified_at", "verified_sha256"
            )

            return [
                dict(zip(keys, row))
                for row in cur.fetchall()
            ]


def control_article_review(
    review_id, operation, justification, actor
):
    if operation == "revoke":
        require_manager(actor)
    elif operation == "verify":
        if not can_verify_normative(actor):
            raise HTTPException(403, "Revisor no autorizado.")
    else:
        raise HTTPException(422, "Operacion invalida.")

    if type(review_id) is not int or review_id < 1:
        raise HTTPException(422, "Revision invalida.")

    justification = review_justification(justification)

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT r.version_id,r.reviewer,
                       r.reviewed_text,r.reviewed_sha256,
                       d.visibility,d.active
                FROM elcohe_normative_article_reviews r
                JOIN elcohe_normative_versions v
                    ON v.id=r.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                WHERE r.id=%s
                FOR UPDATE OF r
            """, (review_id,))

            row = cur.fetchone()

            if not row:
                raise HTTPException(404, "Revision no localizada.")

            version_id, author, text, sha, visibility, active = row

            if not active:
                raise HTTPException(409, "Documento inactivo.")

            if (
                visibility == "ADMIN"
                and actor.get("role") != "admin"
                and actor.get("knowledge_read_restricted") is not True
            ):
                raise HTTPException(403, "Documento restringido.")

            cur.execute("""
                SELECT 1
                FROM elcohe_normative_review_revocations
                WHERE review_id=%s
            """, (review_id,))

            if cur.fetchone():
                raise HTTPException(409, "Revision ya revocada.")

            if operation == "revoke":
                cur.execute("""
                    INSERT INTO elcohe_normative_review_revocations
                        (review_id,actor,justification)
                    VALUES (%s,%s,%s)
                """, (review_id, actor["sub"], justification))

                status = "ARTICLE_REVIEW_REVOKED"

            else:
                require_independent_reviewer(actor, author)

                if hashlib.sha256(text.encode("utf-8")).hexdigest() != sha:
                    raise HTTPException(409, "Integridad incompatible.")

                cur.execute("""
                    SELECT 1
                    FROM elcohe_normative_review_verifications
                    WHERE review_id=%s
                """, (review_id,))

                if cur.fetchone():
                    raise HTTPException(409, "Revision ya verificada.")

                cur.execute("""
                    INSERT INTO elcohe_normative_review_verifications
                        (review_id,verifier,reviewed_sha256,justification)
                    VALUES (%s,%s,%s,%s)
                """, (
                    review_id, actor["sub"], sha, justification
                ))

                status = "ARTICLE_TEXT_VERIFIED"

            cur.execute("""
                INSERT INTO elcohe_normative_audit
                    (actor,action,version_id)
                VALUES (%s,%s,%s)
            """, (actor["sub"], status, version_id))

    return {
        "status": status,
        "review_id": review_id,
        "official_source_verified": False,
        "vigency_verified": False,
    }


VALIDATION_EVIDENCE_TYPES = frozenset({
    "OFFICIAL_SOURCE",
    "INSTRUMENT_IDENTITY",
    "PROMULGATION",
    "OFFICIAL_PUBLICATION",
    "ENTRY_INTO_FORCE",
    "AMENDMENT",
    "REPEAL",
    "TRANSITIONAL_PROVISION",
    "TEMPORAL_APPLICABILITY",
})


def validate_normative_evidence_payload(payload):
    from datetime import date
    from normative_engine_165 import allowed_source

    if not isinstance(payload, dict):
        raise HTTPException(422, "Evidencia invalida.")

    kind = payload.get("evidence_type")

    if not isinstance(kind, str) or kind not in VALIDATION_EVIDENCE_TYPES:
        raise HTTPException(422, "Tipo de evidencia invalido.")

    url = payload.get("source_url", "")

    if (
        not isinstance(url, str)
        or len(url) > 2000
        or not allowed_source(url)
    ):
        raise HTTPException(422, "Fuente oficial no admitida.")

    sha = payload.get("source_sha256", "")

    if isinstance(sha, str):
        sha = sha.strip().lower()

    if not isinstance(sha, str) or not re.fullmatch(
        r"[a-f0-9]{64}", sha
    ):
        raise HTTPException(422, "Huella documental invalida.")

    page = payload.get("source_page")

    if type(page) is not int or not 1 <= page <= 100000:
        raise HTTPException(422, "Pagina de evidencia invalida.")

    text = payload.get("evidence_text", "")

    if not isinstance(text, str) or not 10 <= len(text.strip()) <= 50000:
        raise HTTPException(422, "Texto de evidencia invalido.")

    justification = review_justification(
        payload.get("justification", "")
    )

    event_date = payload.get("event_date")

    if event_date:
        try:
            event_date = date.fromisoformat(event_date)
        except (ValueError, TypeError):
            raise HTTPException(422, "Fecha de evento invalida.")
    else:
        event_date = None

    if kind in {
        "PROMULGATION",
        "OFFICIAL_PUBLICATION",
        "ENTRY_INTO_FORCE",
        "TEMPORAL_APPLICABILITY"
    } and event_date is None:
        raise HTTPException(422, "Fecha juridica requerida.")

    return {
        "evidence_type": kind,
        "source_url": url,
        "source_sha256": sha,
        "source_page": page,
        "evidence_text": text.strip(),
        "event_date": event_date,
        "justification": justification,
    }


def record_normative_validation_evidence(
    query, expected_sha, payload, actor
):
    require_manager(actor)

    data = validate_normative_evidence_payload(payload)

    result = retrieve_normative_evidence(query, actor)

    if len(result["items"]) != 1 or result["status"] not in {
        "ARTICLE_CANDIDATE",
        "ARTICLE_TEXT_REVIEWED",
        "ARTICLE_TEXT_VERIFIED"
    }:
        raise HTTPException(409, "Articulo no identificado univocamente.")

    item = result["items"][0]

    if item["document_sha256"] != expected_sha:
        raise HTTPException(409, "Version documental incompatible.")

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT id
                FROM elcohe_normative_documents
                WHERE instrument_type=%s
                  AND instrument_number=%s
                  AND active=TRUE
                FOR UPDATE
            """, (
                item["instrument_type"],
                item["instrument_number"]
            ))

            document = cur.fetchone()

            if not document:
                raise HTTPException(404, "Documento no disponible.")

            cur.execute("""
                SELECT id,sha256,page_count
                FROM elcohe_normative_versions
                WHERE document_id=%s
                ORDER BY version DESC
                LIMIT 1
            """, (document[0],))

            version = cur.fetchone()

            if not version or version[1] != expected_sha:
                raise HTTPException(409, "Version documental modificada.")

            if data["source_sha256"] == expected_sha:
                if data["source_page"] > version[2]:
                    raise HTTPException(422, "Pagina fuera del documento.")

            cur.execute("""
                INSERT INTO elcohe_normative_validation_evidence (
                    version_id,evidence_type,article,
                    source_url,source_sha256,source_page,
                    evidence_text,event_date,justification,actor
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
            """, (
                version[0],
                data["evidence_type"],
                item["article"],
                data["source_url"],
                data["source_sha256"],
                data["source_page"],
                data["evidence_text"],
                data["event_date"],
                data["justification"],
                actor["sub"]
            ))

            evidence_id = cur.fetchone()[0]

            cur.execute("""
                INSERT INTO elcohe_normative_audit
                    (actor,action,version_id)
                VALUES (%s,'VALIDATION_EVIDENCE_RECORDED',%s)
            """, (actor["sub"], version[0]))

    return {
        "status": "VALIDATION_EVIDENCE_RECORDED",
        "evidence_id": evidence_id,
        "evidence_type": data["evidence_type"],
        "evidence_status": "PENDING_VERIFICATION",
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "review_required": True
    }


async def compare_official_document(
    query, expected_sha, actor
):
    from normative_engine_165 import recover_document
    from starlette.concurrency import run_in_threadpool

    require_manager(actor)

    evidence = await run_in_threadpool(
        retrieve_normative_evidence, query, actor
    )

    if len(evidence["items"]) != 1:
        raise HTTPException(409, "Articulo no identificado.")

    item = evidence["items"][0]

    if item["document_sha256"] != expected_sha:
        raise HTTPException(409, "Version documental incompatible.")

    document = await recover_document(item["source_url"])

    if not document.get("document_recovered"):
        return {
            "status": "OFFICIAL_SOURCE_UNAVAILABLE",
            "recovery_status": document.get("status"),
            "official_source_verified": False,
            "instrument_identity_verified": False,
            "vigency_verified": False,
            "review_required": True
        }

    content = document.get("content")

    if not isinstance(content, bytes):
        raise HTTPException(502, "Contenido documental invalido.")

    actual_sha = hashlib.sha256(content).hexdigest()

    if actual_sha != document.get("sha256"):
        raise HTTPException(502, "Integridad de recuperacion incompatible.")

    matches = actual_sha == expected_sha

    return {
        "status": (
            "OFFICIAL_DOCUMENT_HASH_MATCH"
            if matches else
            "OFFICIAL_DOCUMENT_HASH_MISMATCH"
        ),
        "source_url": item["source_url"],
        "stored_sha256": expected_sha,
        "recovered_sha256": actual_sha,
        "document_hash_matches": matches,
        "document_recovered": True,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "review_required": True
    }


def list_normative_validation_evidence(query, actor):
    if not (
        actor.get("role") == "admin" and actor.get("sub")
    ) and not can_verify_normative(actor):
        raise HTTPException(403, "Acceso no autorizado.")

    result = retrieve_normative_evidence(query, actor)

    if len(result["items"]) != 1:
        raise HTTPException(409, "Articulo no identificado.")

    item = result["items"][0]

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT e.id,e.evidence_type,e.article,
                       e.source_url,e.source_sha256,
                       e.source_page,e.evidence_text,
                       e.event_date,e.assessment_date,
                       e.justification,e.created_at,
                       f.created_at,x.created_at,
                       f.justification,x.justification
                FROM elcohe_normative_validation_evidence e
                LEFT JOIN
                    elcohe_normative_validation_verifications f
                    ON f.evidence_id=e.id AND f.verifier<>e.actor
                LEFT JOIN
                    elcohe_normative_validation_revocations x
                    ON x.evidence_id=e.id
                JOIN elcohe_normative_versions v
                    ON v.id=e.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                WHERE v.sha256=%s
                  AND d.instrument_type=%s
                  AND d.instrument_number=%s
                  AND e.article=%s
                ORDER BY e.id DESC
                LIMIT 100
            """, (
                item["document_sha256"],
                item["instrument_type"],
                item["instrument_number"],
                item["article"]
            ))

            keys = (
                "id", "evidence_type", "article",
                "source_url", "source_sha256",
                "source_page", "evidence_text",
                "event_date", "assessment_date",
                "justification", "created_at",
                "verified_at", "revoked_at",
                "verification_reason", "revocation_reason"
            )

            return [
                {
                    **dict(zip(keys, row)),
                    "evidence_status": validation_evidence_status(
                        bool(row[11]), bool(row[12])
                    )
                }
                for row in cur.fetchall()
            ]


def validation_evidence_status(verified, revoked):
    if revoked:
        return "EVIDENCE_REVOKED"
    if verified:
        return "INDEPENDENT_EVIDENCE_REVIEWED"
    return "PENDING_VERIFICATION"


def control_normative_validation_evidence(
    evidence_id, operation, justification, actor
):
    if operation == "revoke":
        require_manager(actor)
    elif operation == "verify":
        if not can_verify_normative(actor):
            raise HTTPException(403, "Revisor no autorizado.")
    else:
        raise HTTPException(422, "Operacion invalida.")

    if type(evidence_id) is not int or evidence_id < 1:
        raise HTTPException(422, "Evidencia invalida.")

    reason = review_justification(justification)

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                SELECT e.version_id,e.actor,
                       d.visibility,d.active
                FROM elcohe_normative_validation_evidence e
                JOIN elcohe_normative_versions v
                    ON v.id=e.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                WHERE e.id=%s
                FOR UPDATE OF e
            """, (evidence_id,))

            row = cur.fetchone()

            if not row:
                raise HTTPException(404, "Evidencia no localizada.")

            version_id, author, visibility, active = row

            if not active:
                raise HTTPException(409, "Documento inactivo.")

            if visibility != "GENERAL" and not (
                actor["role"] == "admin"
                or actor.get("knowledge_read_restricted") is True
            ):
                raise HTTPException(403, "Acceso restringido.")

            cur.execute("""
                SELECT 1
                FROM elcohe_normative_validation_revocations
                WHERE evidence_id=%s
            """, (evidence_id,))

            if cur.fetchone():
                raise HTTPException(409, "Evidencia revocada.")

            if operation == "verify":
                require_independent_reviewer(actor, author)

                cur.execute("""
                    SELECT 1
                    FROM elcohe_normative_validation_verifications
                    WHERE evidence_id=%s
                """, (evidence_id,))

                if cur.fetchone():
                    raise HTTPException(409, "Evidencia ya revisada.")

                cur.execute("""
                    INSERT INTO
                    elcohe_normative_validation_verifications
                    (evidence_id,verifier,justification)
                    VALUES (%s,%s,%s)
                """, (evidence_id, actor["sub"], reason))

                status = "INDEPENDENT_EVIDENCE_REVIEWED"

            else:
                cur.execute("""
                    INSERT INTO
                    elcohe_normative_validation_revocations
                    (evidence_id,actor,justification)
                    VALUES (%s,%s,%s)
                """, (evidence_id, actor["sub"], reason))

                status = "EVIDENCE_REVOKED"

            cur.execute("""
                INSERT INTO elcohe_normative_audit
                (actor,action,version_id)
                VALUES (%s,%s,%s)
            """, (actor["sub"], status, version_id))

    return {
        "status": status,
        "evidence_id": evidence_id,
        "official_source_verified": False,
        "instrument_identity_verified": False,
        "vigency_verified": False,
        "review_required": True
    }


def read_validation_context(version_id, article):
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT e.id,e.evidence_type,e.source_url,
                       e.source_sha256,e.source_page,
                       LEFT(e.evidence_text,2000),
                       e.event_date,e.assessment_date,
                       f.created_at
                FROM elcohe_normative_validation_evidence e
                LEFT JOIN
                    elcohe_normative_validation_verifications f
                    ON f.evidence_id=e.id
                    AND f.verifier<>e.actor
                WHERE e.version_id=%s
                  AND e.article=%s
                  AND NOT EXISTS (
                      SELECT 1 FROM
                      elcohe_normative_validation_revocations x
                      WHERE x.evidence_id=e.id
                  )
                ORDER BY e.id DESC
                LIMIT 20
            """, (version_id, article))

            keys = (
                "evidence_id", "evidence_type", "source_url",
                "source_sha256", "source_page", "evidence_excerpt",
                "event_date", "assessment_date",
                "independent_review_at"
            )

            rows = []

            for row in cur.fetchall():
                item = dict(zip(keys, row))

                for key in (
                    "event_date", "assessment_date",
                    "independent_review_at"
                ):
                    if item[key] is not None:
                        item[key] = item[key].isoformat()

                item["evidence_status"] = validation_evidence_status(
                    bool(row[-1]), False
                )

                item["legal_effect_verified"] = False
                item["source_authenticity_verified"] = False
                rows.append(item)

            return rows
