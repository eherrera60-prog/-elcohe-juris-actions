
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

SCHEMA += """
CREATE TABLE IF NOT EXISTS elcohe_normative_historical_provenance (
    version_id BIGINT PRIMARY KEY REFERENCES elcohe_normative_versions(id),
    provenance JSONB NOT NULL,
    actor TEXT NOT NULL,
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
    source_url, visibility, actor, *, historical_provenance=None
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

    provenance = None
    if historical_provenance is not None:
        if visibility != "ADMIN":
            raise HTTPException(422, "Documento histórico requiere acceso ADMIN.")
        from normative_provenance_165 import validate_historical_provenance
        provenance = validate_historical_provenance(historical_provenance, package, source_url)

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
                if provenance is not None:
                    cur.execute("SELECT provenance FROM elcohe_normative_historical_provenance WHERE version_id=%s", (existing[0],))
                    previous = cur.fetchone()
                    if not previous or previous[0] != provenance:
                        raise HTTPException(409, "Procedencia histórica diferente o ausente.")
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
                source_url, ("HISTORICAL_SEGMENT_UNVERIFIED" if provenance is not None else "ADMINISTRATOR_SUPPLIED"),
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

            if provenance is not None:
                cur.execute("""
                    INSERT INTO elcohe_normative_historical_provenance
                        (version_id,provenance,actor)
                    VALUES (%s,%s::jsonb,%s)
                """, (version_id,json.dumps(provenance),actor["sub"]))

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



def normalize_historical_normative_query(query):
    """Normaliza referencias historicas conocidas."""
    if not isinstance(query, str):
        return query

    return re.sub(
        r"\b(ley\s+(?:(?:n[uú]m(?:ero)?|no)\.?\s*)?)"
        r"(834|845)(?:[-–](?:1978|78)|\s+de\s+1978)\b"
        r"(?![-–]\d)",
        lambda m: m.group(1) + m.group(2),
        query,
        flags=re.I
    )


def historical_page_metadata(hit):
    """Expose only consistent provenance for an already authorized page."""
    from normative_provenance_165 import historical_page_reference
    return historical_page_reference(hit)


def recover_normative_page_candidates(query, actor, limit):
    """Recupera paginas sin atribuir identidad de articulo."""
    hits = search_normative_pages(query, actor, limit)
    instrument_only = bool(MULTI_INSTRUMENT_PATTERN.fullmatch(
        normalize_historical_normative_query(query).strip()
    ))

    return [
        {
            "instrument_type": hit["instrument_type"],
            "instrument_number": hit["instrument_number"],
            "version_id": hit["version_id"],
            "document_sha256": hit["document_sha256"],
            "page": hit["page"],
            "text": hit["text"][:12000],
            "text_truncated": len(hit["text"]) > 12000,
            "relevance": float(hit["relevance"]),
            "retrieval_basis": ("INSTRUMENT_PAGE_CANDIDATE"
                                if instrument_only else "THEMATIC_PAGE_CANDIDATE"),
            "article_verified": False,
            "official_source_verified": False,
            "instrument_identity_verified": False,
            "vigency_verified": False,
            "legal_applicability_verified": False,
            "review_required": True,
            "text_status": "DOCUMENTARY_PAGE_PENDING_REVIEW",
            **historical_page_metadata(hit)
        }
        for hit in hits
    ]


def parse_normative_reference(query):
    query = normalize_historical_normative_query(query)
    import unicodedata
    from normative_engine_165 import named_normative_reference

    if re.search(r'\breglamento\b', query, re.I):
        parsed = parse_multiple_normative_references(query)
        references = parsed["references"]
        return references[0] if len(references) == 1 else None

    named = named_normative_reference(query)

    if named is not None:
        if (
            named["association_review_required"]
            or len(named["references"]) != 1
        ):
            return None

        reference = named["references"][0]

        return {
            "instrument_type": "instrumento",
            "instrument_number":
                reference["instrument_identity"],
            "article": reference["article"]
        }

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


def retrieve_normative_evidence(query, actor, *, documentary_enabled=False):
    if documentary_enabled is not True and documentary_enabled is not False:
        raise ValueError("INVALID_DOCUMENTARY_ACTIVATION")
    if documentary_enabled is True:
        from documentary_authority_165 import require_authority
        require_authority(actor)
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

    bounded_pages = []

    for page in pages:
        closure = re.search(
            r"(?im)^\s*Dada\s+en\s+la\s+ciudad\s+"
            r"de\s+[^,]+,[\s\S]{0,350}?"
            r"en\s+sesi[oó]n\s+extraordinaria"
            r"\s+de\s+la\s+C[aá]mara",
            page["text"]
        )

        if closure:
            bounded_pages.append({
                **page,
                "text": page["text"][:closure.start()]
            })
            break

        bounded_pages.append(page)

    body = separate_legislative_closure(
        bounded_pages
    )["body_pages"]
    body = [
        {
            **page,
            "text": re.sub(
                r"(?m)^[ \t]*-[ \t]*\d+[ \t]*-[ \t]*$",
                "",
                page["text"]
            )
        }
        for page in body
    ]

    result = locate_instrument_article(
        body,
        reference["instrument_type"],
        reference["instrument_number"],
        reference["article"]
    )

    if source == "HISTORICAL_SEGMENT_UNVERIFIED":
        from normative_provenance_165 import locate_historical_article
        with connect_db() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT v.original_pdf,h.provenance
                    FROM elcohe_normative_versions v
                    JOIN elcohe_normative_historical_provenance h ON h.version_id=v.id
                    JOIN elcohe_normative_documents d ON d.id=v.document_id
                    WHERE v.id=%s AND v.sha256=%s AND d.active=TRUE
                      AND d.instrument_type=%s AND d.instrument_number=%s
                      AND (d.visibility='GENERAL' OR %s)
                """, (version_id, sha, reference["instrument_type"],
                      reference["instrument_number"], restricted))
                historical = cur.fetchone()
        if historical:
            result = locate_historical_article(bytes(historical[0]), pages,
                reference["instrument_type"], reference["instrument_number"],
                reference["article"], sha, url, historical[1])
        else:
            result = {"status": "HISTORICAL_PROVENANCE_REVIEW_REQUIRED", "candidates": []}


    # C10.1: separate, explicitly enabled documentary channel.
    # Never insert alternative editions into ordinary items.
    if documentary_enabled is True:
        from documentary_registry_bridge_165 import (
            recover_complementary_documentary,
        )
        try:
            extension = recover_complementary_documentary(
                reference,
                actor,
                sha,
                enabled=True,
            )
        except (ValueError, OSError, TypeError, KeyError):
            extension = None
            if actor.get("role") == "admin" and actor.get("sub"):
                response["documentary_extension_status"] = (
                    "DOCUMENTARY_COMPLEMENT_UNAVAILABLE"
                )
        if extension is not None:
            from documentary_binding_guard_165 import validate_registered_binding
            response["documentary_extension"] = validate_registered_binding(
                reference, version_id, version, sha, extension
            )

    response["status"] = result["status"]

    if result["status"] not in {
        "ARTICLE_CANDIDATE", "ARTICLE_AMBIGUOUS",
        "HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW"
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


    from normative_assessment_165 import (
        assess_normative_evidence,
        prepare_legal_qualification,
    )

    for item in response.get("items", []):
        evidence = read_validation_context(
            version_id, item["article"]
        )
        item["normative_assessment"] = (
            assess_normative_evidence(evidence)
        )
        item["legal_qualification"] = (
            prepare_legal_qualification(evidence)
        )
        item["reviewed_legal_decisions"] = (
            read_legal_decision_context(
                version_id,item["article"]
            )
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


SCHEMA += "\nCREATE TABLE IF NOT EXISTS elcohe_normative_legal_decisions (\n    id BIGSERIAL PRIMARY KEY,\n    version_id BIGINT NOT NULL\n        REFERENCES elcohe_normative_versions(id),\n    article TEXT NOT NULL,\n    dimension TEXT NOT NULL CHECK (\n        dimension IN (\n            'OFFICIAL_AUTHENTICITY',\n            'INSTRUMENT_IDENTITY',\n            'FORMAL_VALIDITY',\n            'VIGENCY',\n            'TEMPORAL_APPLICABILITY'\n        )\n    ),\n    conclusion TEXT NOT NULL CHECK (\n        conclusion IN (\n            'SUPPORTED',\n            'NOT_SUPPORTED',\n            'UNDETERMINED'\n        )\n    ),\n    reference_date DATE NOT NULL,\n    motivation TEXT NOT NULL CHECK (\n        LENGTH(TRIM(motivation)) >= 30\n    ),\n    research_scope TEXT NOT NULL CHECK (\n        LENGTH(TRIM(research_scope)) >= 20\n    ),\n    author TEXT NOT NULL,\n    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n);\n\nCREATE TABLE IF NOT EXISTS elcohe_normative_decision_evidence (\n    decision_id BIGINT NOT NULL\n        REFERENCES elcohe_normative_legal_decisions(id),\n    evidence_id BIGINT NOT NULL\n        REFERENCES elcohe_normative_validation_evidence(id),\n    PRIMARY KEY(decision_id,evidence_id)\n);\n\nCREATE TABLE IF NOT EXISTS elcohe_normative_decision_reviews (\n    decision_id BIGINT PRIMARY KEY\n        REFERENCES elcohe_normative_legal_decisions(id),\n    reviewer TEXT NOT NULL,\n    motivation TEXT NOT NULL CHECK (\n        LENGTH(TRIM(motivation)) >= 30\n    ),\n    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n);\n\nCREATE TABLE IF NOT EXISTS elcohe_normative_decision_revocations (\n    decision_id BIGINT PRIMARY KEY\n        REFERENCES elcohe_normative_legal_decisions(id),\n    actor TEXT NOT NULL,\n    motivation TEXT NOT NULL CHECK (\n        LENGTH(TRIM(motivation)) >= 30\n    ),\n    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()\n);\n\nCREATE INDEX IF NOT EXISTS elcohe_normative_decision_lookup\nON elcohe_normative_legal_decisions\n(version_id,article,dimension,reference_date);\n"


LEGAL_DECISION_DIMENSIONS = {
    "OFFICIAL_AUTHENTICITY",
    "INSTRUMENT_IDENTITY",
    "FORMAL_VALIDITY",
    "VIGENCY",
    "TEMPORAL_APPLICABILITY",
}

LEGAL_DECISION_REQUIREMENTS = {
    "OFFICIAL_AUTHENTICITY": {
        "OFFICIAL_SOURCE", "INSTRUMENT_IDENTITY"
    },
    "INSTRUMENT_IDENTITY": {
        "INSTRUMENT_IDENTITY"
    },
    "FORMAL_VALIDITY": {
        "INSTRUMENT_IDENTITY", "PROMULGATION",
        "OFFICIAL_PUBLICATION", "ENTRY_INTO_FORCE"
    },
    "VIGENCY": {
        "OFFICIAL_SOURCE", "INSTRUMENT_IDENTITY",
        "PROMULGATION", "OFFICIAL_PUBLICATION",
        "ENTRY_INTO_FORCE", "TEMPORAL_APPLICABILITY"
    },
    "TEMPORAL_APPLICABILITY": {
        "OFFICIAL_SOURCE", "INSTRUMENT_IDENTITY",
        "PROMULGATION", "OFFICIAL_PUBLICATION",
        "ENTRY_INTO_FORCE", "TEMPORAL_APPLICABILITY"
    },
}


def legal_decision_text(value, minimum, maximum=12000):
    if not isinstance(value, str):
        raise HTTPException(422, "Texto juridico invalido.")
    value = value.strip()
    if not minimum <= len(value) <= maximum:
        raise HTTPException(422, "Motivacion o alcance insuficiente.")
    return value


def lock_legal_decision_version(cur, version_id):
    cur.execute(
        """
        SELECT d.id,d.active,d.visibility
        FROM elcohe_normative_versions v
        JOIN elcohe_normative_documents d
          ON d.id=v.document_id
        WHERE v.id=%s
        FOR UPDATE OF d
        """,
        (version_id,)
    )
    row = cur.fetchone()

    if not row:
        raise HTTPException(404, "Version inexistente.")

    if not row[1]:
        raise HTTPException(409, "Instrumento inactivo.")

    cur.execute(
        """
        SELECT id FROM elcohe_normative_versions
        WHERE document_id=%s
        ORDER BY version DESC LIMIT 1
        """,
        (row[0],)
    )

    if cur.fetchone()[0] != version_id:
        raise HTTPException(409, "Version desactualizada.")

    return row[2]


def validate_decision_evidence(
    cur, version_id, article, evidence_ids,
    dimension, conclusion, reference_date
):
    if not isinstance(evidence_ids, list):
        raise HTTPException(422, "Evidencias invalidas.")

    if not 1 <= len(evidence_ids) <= 100:
        raise HTTPException(422, "Cantidad de evidencias invalida.")

    if any(
        type(i) is not int or i < 1
        for i in evidence_ids
    ):
        raise HTTPException(422, "Identificador invalido.")

    if len(set(evidence_ids)) != len(evidence_ids):
        raise HTTPException(422, "Evidencias duplicadas.")

    cur.execute(
        """
        SELECT id FROM elcohe_normative_validation_evidence
        WHERE id=ANY(%s)
        ORDER BY id FOR UPDATE
        """,
        (evidence_ids,)
    )

    if len(cur.fetchall()) != len(evidence_ids):
        raise HTTPException(404, "Evidencia inexistente.")

    cur.execute(
        """
        SELECT e.id,e.evidence_type,e.event_date
        FROM elcohe_normative_validation_evidence e
        JOIN elcohe_normative_validation_verifications f
          ON f.evidence_id=e.id AND f.verifier<>e.actor
        LEFT JOIN elcohe_normative_validation_revocations r
          ON r.evidence_id=e.id
        WHERE e.id=ANY(%s)
          AND e.version_id=%s
          AND (e.article=%s OR e.article IS NULL)
          AND r.evidence_id IS NULL
        """,
        (evidence_ids,version_id,article)
    )

    rows = cur.fetchall()

    if len(rows) != len(evidence_ids):
        raise HTTPException(
            409, "Evidencia incompatible, pendiente o revocada."
        )

    if conclusion == "SUPPORTED":
        categories = set()

        for _, kind, event in rows:
            if kind in {
                "PROMULGATION",
                "OFFICIAL_PUBLICATION",
                "ENTRY_INTO_FORCE",
                "TEMPORAL_APPLICABILITY"
            }:
                if event is None or event > reference_date:
                    continue

                if (
                    kind == "TEMPORAL_APPLICABILITY"
                    and event != reference_date
                ):
                    continue

            categories.add(kind)

        missing = LEGAL_DECISION_REQUIREMENTS[
            dimension
        ].difference(categories)

        if missing:
            raise HTTPException(
                409,
                "Evidencias requeridas: " +
                ", ".join(sorted(missing))
            )


def record_legal_decision(
    query, expected_sha, dimension, conclusion,
    reference_date, evidence_ids, motivation,
    research_scope, actor
):
    from datetime import date

    require_manager(actor)

    if dimension not in LEGAL_DECISION_DIMENSIONS:
        raise HTTPException(422, "Dimension invalida.")

    if conclusion not in {
        "SUPPORTED", "NOT_SUPPORTED", "UNDETERMINED"
    }:
        raise HTTPException(422, "Conclusion invalida.")

    try:
        reference_date = date.fromisoformat(reference_date)
    except (TypeError, ValueError):
        raise HTTPException(422, "Fecha invalida.")

    motivation = legal_decision_text(motivation,30)
    research_scope = legal_decision_text(research_scope,20)

    result = retrieve_normative_evidence(query,actor)
    items = result.get("items",[])

    if len(items) != 1 or result.get("status") not in {
        "ARTICLE_CANDIDATE",
        "ARTICLE_TEXT_REVIEWED",
        "ARTICLE_TEXT_VERIFIED"
    }:
        raise HTTPException(409, "Referencia normativa ambigua.")

    item = items[0]

    if item["document_sha256"] != expected_sha:
        raise HTTPException(409, "Huella documental incompatible.")

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id
                FROM elcohe_normative_versions v
                JOIN elcohe_normative_documents d
                  ON d.id=v.document_id
                WHERE v.sha256=%s
                  AND d.instrument_type=%s
                  AND d.instrument_number=%s
                """,
                (
                    expected_sha,
                    item["instrument_type"],
                    item["instrument_number"]
                )
            )

            row = cur.fetchone()

            if not row:
                raise HTTPException(404, "Version inexistente.")

            version_id = row[0]
            lock_legal_decision_version(cur,version_id)

            validate_decision_evidence(
                cur,version_id,item["article"],
                evidence_ids,dimension,conclusion,
                reference_date
            )

            cur.execute(
                """
                INSERT INTO elcohe_normative_legal_decisions
                (version_id,article,dimension,conclusion,
                 reference_date,motivation,research_scope,author)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    version_id,item["article"],dimension,
                    conclusion,reference_date,motivation,
                    research_scope,actor["sub"]
                )
            )

            decision_id = cur.fetchone()[0]

            cur.executemany(
                """
                INSERT INTO elcohe_normative_decision_evidence
                (decision_id,evidence_id) VALUES (%s,%s)
                """,
                [(decision_id,i) for i in evidence_ids]
            )

            cur.execute(
                """
                INSERT INTO elcohe_normative_audit
                (actor,action,version_id)
                VALUES (%s,%s,%s)
                """,
                (
                    actor["sub"],
                    "LEGAL_DECISION_RECORDED",
                    version_id
                )
            )

    return {
        "status": "LEGAL_DECISION_PENDING_REVIEW",
        "decision_id": decision_id,
        "vigency_verified": False,
        "review_required": True
    }


def control_legal_decision(
    decision_id, operation, motivation, actor
):
    if operation == "revoke":
        require_manager(actor)
    elif operation == "verify":
        if not can_verify_normative(actor):
            raise HTTPException(403, "Revisor no autorizado.")
    else:
        raise HTTPException(422, "Operacion invalida.")

    if type(decision_id) is not int or decision_id < 1:
        raise HTTPException(422, "Identificador invalido.")

    motivation = legal_decision_text(motivation,30)

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version_id,article,dimension,
                       conclusion,reference_date,author
                FROM elcohe_normative_legal_decisions
                WHERE id=%s FOR UPDATE
                """,
                (decision_id,)
            )

            row = cur.fetchone()

            if not row:
                raise HTTPException(404, "Decision inexistente.")

            version_id,article,dimension,conclusion,ref,author = row

            if operation == "verify":
                visibility = lock_legal_decision_version(
                    cur,version_id
                )
            else:
                cur.execute(
                    """
                    SELECT d.visibility
                    FROM elcohe_normative_versions v
                    JOIN elcohe_normative_documents d
                      ON d.id=v.document_id
                    WHERE v.id=%s
                    """,
                    (version_id,)
                )
                visibility = cur.fetchone()[0]

            if (
                visibility != "GENERAL"
                and actor.get("role") != "admin"
                and not actor.get("knowledge_read_restricted")
            ):
                raise HTTPException(403, "Acceso restringido.")

            cur.execute(
                """
                SELECT 1 FROM elcohe_normative_decision_revocations
                WHERE decision_id=%s
                """,
                (decision_id,)
            )

            if cur.fetchone():
                raise HTTPException(409, "Decision revocada.")

            if operation == "verify":
                require_independent_reviewer(actor,author)

                cur.execute(
                    """
                    SELECT 1 FROM elcohe_normative_decision_reviews
                    WHERE decision_id=%s
                    """,
                    (decision_id,)
                )

                if cur.fetchone():
                    raise HTTPException(409, "Decision ya revisada.")

                cur.execute(
                    """
                    SELECT evidence_id
                    FROM elcohe_normative_decision_evidence
                    WHERE decision_id=%s
                    ORDER BY evidence_id
                    """,
                    (decision_id,)
                )

                evidence_ids = [
                    r[0] for r in cur.fetchall()
                ]

                validate_decision_evidence(
                    cur,version_id,article,evidence_ids,
                    dimension,conclusion,ref
                )

                cur.execute(
                    """
                    INSERT INTO elcohe_normative_decision_reviews
                    (decision_id,reviewer,motivation)
                    VALUES (%s,%s,%s)
                    """,
                    (decision_id,actor["sub"],motivation)
                )

                status = "LEGAL_DECISION_INDEPENDENTLY_REVIEWED"

            else:
                cur.execute(
                    """
                    INSERT INTO elcohe_normative_decision_revocations
                    (decision_id,actor,motivation)
                    VALUES (%s,%s,%s)
                    """,
                    (decision_id,actor["sub"],motivation)
                )

                status = "LEGAL_DECISION_REVOKED"

            cur.execute(
                """
                INSERT INTO elcohe_normative_audit
                (actor,action,version_id)
                VALUES (%s,%s,%s)
                """,
                (actor["sub"],status,version_id)
            )

    return {
        "status": status,
        "decision_id": decision_id,
        "vigency_verified": False,
        "review_required": True
    }


def read_legal_decision_context(version_id,article):
    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.id,d.dimension,d.conclusion,
                       d.reference_date,d.motivation,
                       d.research_scope,d.created_at,
                       f.created_at,f.motivation,
                       ARRAY(
                           SELECT de.evidence_id
                           FROM elcohe_normative_decision_evidence de
                           WHERE de.decision_id=d.id
                           ORDER BY de.evidence_id
                       )
                FROM elcohe_normative_legal_decisions d
                JOIN elcohe_normative_decision_reviews f
                  ON f.decision_id=d.id AND f.reviewer<>d.author
                JOIN elcohe_normative_versions v
                  ON v.id=d.version_id
                JOIN elcohe_normative_documents n
                  ON n.id=v.document_id
                LEFT JOIN elcohe_normative_decision_revocations r
                  ON r.decision_id=d.id
                WHERE d.version_id=%s AND d.article=%s
                  AND n.active
                  AND v.version=(
                      SELECT MAX(v2.version)
                      FROM elcohe_normative_versions v2
                      WHERE v2.document_id=n.id
                  )
                  AND r.decision_id IS NULL
                  AND EXISTS (
                      SELECT 1
                      FROM elcohe_normative_decision_evidence de
                      WHERE de.decision_id=d.id
                  )
                  AND NOT EXISTS (
                      SELECT 1
                      FROM elcohe_normative_decision_evidence de
                      JOIN elcohe_normative_validation_evidence e
                        ON e.id=de.evidence_id
                      LEFT JOIN elcohe_normative_validation_revocations er
                        ON er.evidence_id=e.id
                      LEFT JOIN elcohe_normative_validation_verifications ef
                        ON ef.evidence_id=e.id
                       AND ef.verifier<>e.actor
                      WHERE de.decision_id=d.id
                        AND (
                            er.evidence_id IS NOT NULL
                            OR ef.evidence_id IS NULL
                            OR e.version_id<>d.version_id
                            OR (
                                e.article IS NOT NULL
                                AND e.article<>d.article
                            )
                        )
                  )
                ORDER BY d.id DESC LIMIT 100
                """,
                (version_id,article)
            )

            rows = cur.fetchall()

    return [
        {
            "decision_id": r[0],
            "dimension": r[1],
            "conclusion": r[2],
            "reference_date": r[3].isoformat(),
            "motivation": r[4],
            "research_scope": r[5],
            "created_at": r[6].isoformat(),
            "reviewed_at": r[7].isoformat(),
            "review_motivation": r[8],
            "supporting_evidence_ids": r[9],
            "status": "INDEPENDENTLY_REVIEWED_LEGAL_DECISION",
            "automatic_certification": False
        }
        for r in rows
    ]


def legal_decision_history(query, actor):
    if (
        actor.get("role") != "admin"
        and not can_verify_normative(actor)
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    result = retrieve_normative_evidence(query, actor)
    items = result.get("items", [])

    if len(items) != 1 or result.get("status") not in {
        "ARTICLE_CANDIDATE",
        "ARTICLE_TEXT_REVIEWED",
        "ARTICLE_TEXT_VERIFIED"
    }:
        raise HTTPException(409, "Referencia normativa ambigua.")

    item = items[0]

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.id,d.dimension,d.conclusion,
                       d.reference_date,d.motivation,
                       d.research_scope,d.created_at,
                       f.created_at,f.motivation,
                       r.created_at,r.motivation,
                       d.author=%s,
                       ARRAY(
                           SELECT de.evidence_id
                           FROM elcohe_normative_decision_evidence de
                           WHERE de.decision_id=d.id
                           ORDER BY de.evidence_id
                       ),
                       EXISTS (
                           SELECT 1
                           FROM elcohe_normative_decision_evidence de
                           JOIN elcohe_normative_validation_evidence e
                             ON e.id=de.evidence_id
                           LEFT JOIN elcohe_normative_validation_revocations er
                             ON er.evidence_id=e.id
                           LEFT JOIN elcohe_normative_validation_verifications ef
                             ON ef.evidence_id=e.id
                            AND ef.verifier<>e.actor
                           WHERE de.decision_id=d.id
                             AND (
                                 er.evidence_id IS NOT NULL
                                 OR ef.evidence_id IS NULL
                                 OR e.version_id<>d.version_id
                                 OR (
                                     e.article IS NOT NULL
                                     AND e.article<>d.article
                                 )
                             )
                       ),
                       v.version,v.sha256,
                       f.reviewer=d.author
                FROM elcohe_normative_legal_decisions d
                JOIN elcohe_normative_versions v
                  ON v.id=d.version_id
                JOIN elcohe_normative_documents n
                  ON n.id=v.document_id
                LEFT JOIN elcohe_normative_decision_reviews f
                  ON f.decision_id=d.id
                LEFT JOIN elcohe_normative_decision_revocations r
                  ON r.decision_id=d.id
                WHERE n.instrument_type=%s
                  AND n.instrument_number=%s
                  AND n.active
                  AND (
                      n.visibility='GENERAL' OR %s
                  )
                  AND d.article=%s
                ORDER BY d.id DESC LIMIT 100
                """,
                (
                    actor["sub"],
                    item["instrument_type"],
                    item["instrument_number"],
                    actor.get("role") == "admin"
                    or bool(actor.get("knowledge_read_restricted")),
                    item["article"]
                )
            )

            rows = cur.fetchall()

    output = []

    for row in rows:
        obsolete = row[15] != item["document_sha256"]

        if row[9]:
            status = "LEGAL_DECISION_REVOKED"
        elif obsolete:
            status = "SUPERSEDED_DOCUMENT_VERSION"
        elif row[13] or not row[12] or row[16]:
            status = "SUPPORTING_EVIDENCE_INVALID"
        elif row[7]:
            status = "INDEPENDENTLY_REVIEWED_LEGAL_DECISION"
        else:
            status = "LEGAL_DECISION_PENDING_REVIEW"

        output.append({
            "decision_id": row[0],
            "dimension": row[1],
            "conclusion": row[2],
            "reference_date": row[3].isoformat(),
            "motivation": row[4],
            "research_scope": row[5],
            "created_at": row[6].isoformat(),
            "reviewed_at": row[7].isoformat() if row[7] else None,
            "review_motivation": row[8],
            "revoked_at": row[9].isoformat() if row[9] else None,
            "revocation_motivation": row[10],
            "own_decision": row[11],
            "supporting_evidence_ids": row[12],
            "version": row[14],
            "document_sha256": row[15],
            "status": status,
            "automatic_certification": False
        })

    return output


MULTI_INSTRUMENT_PATTERN = re.compile(
    r"\b(ley|decreto|resoluci[oó]n)\s+"
    r"(?:n[uú]m(?:ero)?\.?\s*|no\.?\s*)?"
    r"(\d+(?:-\d+)?)\b",
    re.I
)

MULTI_ARTICLE_PATTERN = re.compile(
    r"\bart(?:[íi]culos?|s)?\.?\s+"
    r"(\d+(?:-[a-z0-9]+)?"
    r"(?:\s*(?:,|;|\by\b|\be\b)\s*"
    r"\d+(?:-[a-z0-9]+)?)*)",
    re.I
)


def parse_multiple_normative_references(query):
    query = normalize_historical_normative_query(query)
    import unicodedata

    if not isinstance(query, str):
        raise HTTPException(422, "Consulta inválida.")

    if not 2 <= len(query.strip()) <= 500:
        raise HTTPException(422, "Consulta inválida.")

    def normalize(value):
        return "".join(
            c for c in unicodedata.normalize(
                "NFKD", value.lower()
            )
            if not unicodedata.combining(c)
        )

    instruments = [
        {
            "kind": normalize(m.group(1)),
            "number": m.group(2),
            "start": m.start(),
            "end": m.end()
        }
        for m in MULTI_INSTRUMENT_PATTERN.finditer(query)
    ]

    groups = [
        {
            "articles": [
                value.upper()
                for value in re.findall(
                    r"\d+(?:-[a-z0-9]+)?",
                    m.group(1), re.I
                )
            ],
            "start": m.start(),
            "end": m.end()
        }
        for m in MULTI_ARTICLE_PATTERN.finditer(query)
    ]

    filters = list(dict.fromkeys(
        (item["kind"], item["number"])
        for item in instruments
    ))

    def response(status, references=None):
        return {
            "status": status,
            "references": references or [],
            "instrument_filters": filters
        }

    if groups and re.search(
        r"\b(?:c[oó]digo|constituci[oó]n)\b",
        query,re.I
    ):
        return response("INSTRUMENT_UNSPECIFIED")

    if groups and re.search(
        r"\b\d+\s+(?:al|hasta(?:\s+el)?)\s+\d+\b",
        query,re.I
    ):
        return response("AMBIGUOUS_INSTRUMENT_ASSOCIATION")

    if not groups:
        return response("NO_EXPLICIT_ARTICLES")

    if re.search(r'\breglamento\b', query, re.I):
        from public_legislative_sources_165 import is_jce_regulation_reference

        if not is_jce_regulation_reference(query):
            return response("AMBIGUOUS_INSTRUMENT_ASSOCIATION")

        articles = list(dict.fromkeys(
            article
            for group in groups
            for article in group["articles"]
        ))

        if len(articles) > 20:
            raise HTTPException(
                422, "Máximo de veinte referencias por consulta."
            )

        filters = [("reglamento", "4-23")]

        return response(
            "EXPLICIT_REFERENCES_PARSED",
            [
                {
                    "instrument_type": "reglamento",
                    "instrument_number": "4-23",
                    "article": article
                }
                for article in articles
            ]
        )

    if not instruments:
        return response("INSTRUMENT_UNSPECIFIED")

    references = []

    if len(filters) == 1:
        kind, number = filters[0]

        for group in groups:
            for article in group["articles"]:
                references.append((kind, number, article))

    else:
        for group in groups:
            following = [
                item for item in instruments
                if item["start"] >= group["end"]
            ]

            if not following:
                return response(
                    "AMBIGUOUS_INSTRUMENT_ASSOCIATION"
                )

            item = following[0]

            connector = query[
                group["end"]:item["start"]
            ].strip().lower()

            if not re.fullmatch(
                r"(?:de\s+la|del|de)", connector
            ):
                return response(
                    "AMBIGUOUS_INSTRUMENT_ASSOCIATION"
                )

            for article in group["articles"]:
                references.append((
                    item["kind"], item["number"], article
                ))

    references = list(dict.fromkeys(references))

    if len(references) > 20:
        raise HTTPException(
            422, "Máximo de veinte referencias por consulta."
        )

    return response(
        "EXPLICIT_REFERENCES_PARSED",
        [
            {
                "instrument_type": kind,
                "instrument_number": number,
                "article": article
            }
            for kind, number, article in references
        ]
    )


def _aggregatable_article_items(result):
    """Keep historical alternatives as evidence, never as certified text."""
    items = result.get("items", [])
    if result["status"] == "HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW":
        return [{**item, "article_verified": False,
                 "official_source_verified": False, "vigency_verified": False,
                 "review_required": True, "boundary_review_required": True,
                 "historical_candidate_count": len(items)} for item in items]
    if result["status"] in {"ARTICLE_CANDIDATE", "ARTICLE_TEXT_REVIEWED",
                            "ARTICLE_TEXT_VERIFIED"} and len(items) == 1:
        return items
    return []


def retrieve_multiple_normative_evidence(query, actor):
    if (
        actor.get("role") not in {"admin", "user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    parsed = parse_multiple_normative_references(query)

    response = {
        **parsed,
        "items": [],
        "unresolved_references": [],
        "retrieval_mode": "EXPLICIT_MULTIARTICLE",
        "official_source_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "review_required": True
    }

    if not parsed["references"]:
        return response

    for reference in parsed["references"]:
        canonical = (
            f"Artículo {reference['article']} "
            f"de {reference['instrument_type']} "
            f"{reference['instrument_number']}"
        )

        result = retrieve_normative_evidence(
            canonical, actor
        )

        items = _aggregatable_article_items(result)
        if items:
            response["items"].extend({
                **item,
                "retrieval_basis": "EXPLICIT_REFERENCE",
                "individual_retrieval_status": result["status"],
                "legal_applicability_verified": False
            } for item in items)

        else:
            response["unresolved_references"].append({
                **reference,
                "status": result["status"]
            })

    if response["items"]:
        response["status"] = (
            "MULTIPLE_REFERENCES_PARTIALLY_RECOVERED"
            if response["unresolved_references"]
            else "MULTIPLE_REFERENCES_RECOVERED"
        )
    else:
        response["status"] = "NO_REFERENCES_RECOVERED"

    return response


# BLOQUE III: RECUPERACION TEMATICA NORMATIVA

SCHEMA += """
CREATE INDEX IF NOT EXISTS elcohe_normative_pages_spanish_fts
ON elcohe_normative_pages
USING GIN (to_tsvector('spanish', prepared_text));
"""


def search_normative_pages(query, actor, limit=24):
    query = normalize_historical_normative_query(query)
    if (
        actor.get("role") not in {"admin", "user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    if (
        not isinstance(query, str)
        or not 2 <= len(query.strip()) <= 500
        or type(limit) is not int
        or not 1 <= limit <= 50
    ):
        raise HTTPException(422, "Consulta inválida.")

    parsed = parse_multiple_normative_references(query)

    filters = parsed["instrument_filters"]

    restricted = (
        actor["role"] == "admin"
        or actor.get("knowledge_read_restricted") is True
    )

    thematic_query = MULTI_INSTRUMENT_PATTERN.sub(" ", query)
    thematic_query = MULTI_ARTICLE_PATTERN.sub(" ", thematic_query)
    thematic_query = thematic_query.strip()

    instrument_only = bool(filters) and not thematic_query
    if not thematic_query and not instrument_only:
        return []

    with connect_db() as conn:
        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("""
                WITH terms AS (
                    SELECT
                        websearch_to_tsquery(
                            'spanish', %s
                        ) AS strict_query,
                        to_tsvector(
                            'spanish', %s
                        ) AS words
                ),
                queries AS (
                    SELECT strict_query,
                        COALESCE(
                            (
                                SELECT to_tsquery(
                                    'spanish',
                                    string_agg(
                                        quote_literal(word),
                                        ' | '
                                    )
                                )
                                FROM unnest(
                                    tsvector_to_array(words)
                                ) AS word
                            ),
                            ''::tsquery
                        ) AS broad_query
                    FROM terms
                )
                SELECT
                    d.instrument_type,
                    d.instrument_number,
                    v.id,
                    v.sha256,
                    p.page,
                    p.prepared_text,
                    (
                        4 * ts_rank(
                            to_tsvector(
                                'spanish',p.prepared_text
                            ),
                            q.strict_query
                        )
                        + ts_rank(
                            to_tsvector(
                                'spanish',p.prepared_text
                            ),
                            q.broad_query
                        )
                    ) AS relevance, h.provenance, v.source_url, v.source_type
                FROM elcohe_normative_pages p
                JOIN elcohe_normative_versions v
                    ON v.id=p.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                LEFT JOIN elcohe_normative_historical_provenance h
                    ON h.version_id=v.id
                CROSS JOIN queries q
                WHERE d.active=TRUE
                  AND (d.visibility='GENERAL' OR %s)
                  AND v.version=(
                      SELECT MAX(v2.version)
                      FROM elcohe_normative_versions v2
                      WHERE v2.document_id=d.id
                  )
                  AND (
                      %s OR
                      (d.instrument_type || ':' ||
                       d.instrument_number) = ANY(%s::text[])
                  )
                  AND (%s OR to_tsvector(
                      'spanish',p.prepared_text
                  ) @@ q.broad_query)
                ORDER BY relevance DESC,
                         v.id,p.page
                LIMIT %s
            """, (
                thematic_query,
                thematic_query,
                restricted,
                not bool(filters),
                [f"{kind}:{number}" for kind,number in filters],
                instrument_only,
                limit
            ))

            keys = (
                "instrument_type",
                "instrument_number",
                "version_id",
                "document_sha256",
                "page",
                "text",
                "relevance", "historical_provenance", "source_url", "source_type"
            )

            return [
                dict(zip(keys,row))
                for row in cur.fetchall()
            ]


def search_thematic_normative_evidence(
    query, actor, limit=6
):
    from normative_engine_165 import ARTICLE_HEADER

    if type(limit) is not int or not 1 <= limit <= 10:
        raise HTTPException(422, "Límite inválido.")

    from normative_engine_165 import NAMED_INSTRUMENTS
    instrument_only = bool(MULTI_INSTRUMENT_PATTERN.fullmatch(
        normalize_historical_normative_query(query).strip()
    ))
    hits = [] if instrument_only else search_normative_articles(query,actor,24)

    response = {
        "status": "NO_THEMATIC_CANDIDATES",
        "retrieval_mode": "POSTGRESQL_SPANISH_LEXICAL",
        "items": [],
        "unresolved_references": [],
        "official_source_verified": False,
        "article_verified": False,
        "vigency_verified": False,
        "legal_applicability_verified": False,
        "corpus_search_complete": False,
        "review_required": True
    }

    seen = set()
    attempts = 0

    for hit in hits:
        for heading in ARTICLE_HEADER.finditer(hit["text"]):
            article = heading.group(1).upper().replace("–","-")

            key = (
                hit["instrument_type"],
                hit["instrument_number"],
                article
            )

            if key in seen:
                continue

            seen.add(key)
            attempts += 1

            kind, number, article = key

            canonical = (
                f"Artículo {article} de {NAMED_INSTRUMENTS[number][0]}"
                if number in NAMED_INSTRUMENTS else
                f"Artículo {article} de {kind} {number}"
            )

            result = retrieve_normative_evidence(
                canonical,actor
            )

            items = [item for item in _aggregatable_article_items(result)
                     if item.get("document_sha256") == hit["document_sha256"]]
            if items:
                response["items"].extend({
                    **item,
                    "retrieval_basis": "THEMATIC_CANDIDATE",
                    "individual_retrieval_status": result["status"],
                    "matched_page": hit["page"],
                    "page_relevance": float(hit["relevance"]),
                    "legal_applicability_verified": False
                } for item in items[:limit-len(response["items"])])

            else:
                response["unresolved_references"].append({
                    "instrument_type": kind,
                    "instrument_number": number,
                    "article": article,
                    "status": (
                        "VERSION_CHANGED_OR_UNRESOLVED"
                    )
                })

            if (
                len(response["items"]) >= limit
                or attempts >= 24
            ):
                break

        if (
            len(response["items"]) >= limit
            or attempts >= 24
        ):
            break

    if response["items"]:
        response["status"] = "THEMATIC_CANDIDATES_RECOVERED"

    response["matched_pages"] = len(hits)

    if not response["items"]:
        candidates = recover_normative_page_candidates(
            query, actor, limit
        )

        if candidates:
            response["page_candidates"] = candidates
            response["status"] = "DOCUMENTARY_PAGE_CANDIDATES_RECOVERED"
            response["page_retrieval_basis"] = (
                "INSTRUMENT_LOOKUP" if instrument_only else "LEXICAL_FALLBACK"
            )
            response["article_recovery_complete"] = False

    return response



def explicit_historical_penal_selection(query):
    """Seleccion documental expresa, sin determinar vigencia."""
    import unicodedata

    text = "".join(
        c for c in unicodedata.normalize(
            "NFKD", query.casefold()
        )
        if not unicodedata.combining(c)
    )

    text = " ".join(text.split())

    if re.search(
        r"\b(?:compar\w*|contrastar|versus|vs)\b"
        r"|\b74-25\b|\b97-25\b",
        text
    ):
        return False

    return bool(re.search(
        r"\bcodigo penal(?: dominicano)?\s+"
        r"(?:historico|(?:de\s+)?1884"
        r"|(?:de\s+)?(?:la\s+)?edicion\s+(?:de\s+)?2007)\b",
        text
    ))


def _retrieve_normative_context_base(query, actor):
    from normative_engine_165 import named_normative_reference

    if (
        actor.get("role") not in {"admin", "user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    named = named_normative_reference(query)

    if named is not None:
        import unicodedata

        normalized = "".join(
            c for c in unicodedata.normalize(
                "NFKD", query.casefold()
            )
            if not unicodedata.combining(c)
        )

        penal_laws = {
            "74-25": "CODIGO_PENAL",
            "97-25": "CODIGO_PROCESAL_PENAL"
        }

        explicit_laws = list(dict.fromkeys(
            re.findall(
                r"\bley\s+(?:(?:num(?:ero)?\.?|no\.?)\s*)?(\d+-\d+)\b",
                normalized
            )
        ))

        identities = {
            item["instrument_identity"]
            for item in named["recognized_instruments"]
        }

        if (
            len(explicit_laws) == 1
            and explicit_laws[0] in penal_laws
            and identities == {penal_laws[explicit_laws[0]]}
            and 0 < len(named["requested_articles"]) <= 20
            and not re.search(
                r"\d+\s+(?:al|hasta)\s+\d+",
                normalized
            )
        ):
            number = explicit_laws[0]

            recovered = retrieve_multiple_normative_evidence(
                "Articulos "
                + ", ".join(named["requested_articles"])
                + " de la Ley " + number,
                actor
            )

            recovered["temporal_selection"] = {
                "basis": "EXPLICIT_LEGISLATIVE_NUMBER",
                "instrument_number": number,
                "vigency_verified": False,
                "legal_applicability_verified": False,
                "review_required": True
            }

            return recovered

        if named["association_review_required"]:
            return {
                **named,
                "items": [],
                "retrieval_mode": "NAMED_INSTRUMENT",
                "unresolved_references": named["references"],
                "document_recovered": False
            }

        if named["references"]:
            if (
                identities == {"CODIGO_PENAL"}
                and explicit_historical_penal_selection(query)
            ):
                named = {
                    **named,
                    "explicit_historical_selection": True
                }

            return retrieve_named_normative_evidence(
                named, actor
            )

        thematic = search_thematic_normative_evidence(
            query, actor
        )

        thematic["named_instrument_recognition"] = named
        return thematic

    parsed = parse_multiple_normative_references(query)

    if parsed["references"] and all(
        r["instrument_type"] == "reglamento"
        for r in parsed["references"]
    ):
        return {
            **parsed,
            "status": "PUBLIC_REGULATION_RECOVERY_REQUIRED",
            "items": [],
            "unresolved_references": parsed["references"],
            "official_source_verified": False,
            "article_verified": False,
            "vigency_verified": False,
            "review_required": True,
        }

    if len(parsed["references"]) == 1:
        reference = parsed["references"][0]

        canonical = (
            f"Artículo {reference['article']} de "
            f"{reference['instrument_type']} "
            f"{reference['instrument_number']}"
        )

        result = retrieve_normative_evidence(canonical, actor)
        if (result.get("status") == "INSTRUMENT_BOUNDARY_UNDETERMINED"
                and not result.get("items")
                and reference["instrument_type"] == "ley"
                and reference["instrument_number"] in {"834", "845"}):
            pages = recover_normative_page_candidates(
                f"Ley {reference['instrument_number']}", actor, 6
            )
            if pages:
                result = {**result, "page_candidates": pages,
                          "page_retrieval_basis": "INSTRUMENT_LOOKUP_NOT_ARTICLE_MATCH",
                          "article_recovery_complete": False}
        return result

    if len(parsed["references"]) > 1:
        return retrieve_multiple_normative_evidence(
            query,actor
        )

    if parsed["status"] in {
        "AMBIGUOUS_INSTRUMENT_ASSOCIATION",
        "INSTRUMENT_UNSPECIFIED"
    }:
        return retrieve_multiple_normative_evidence(
            query,actor
        )

    return search_thematic_normative_evidence(
        query,actor
    )


SCHEMA += """
CREATE TABLE IF NOT EXISTS elcohe_normative_article_index (
    version_id BIGINT NOT NULL
        REFERENCES elcohe_normative_versions(id),
    article TEXT NOT NULL,
    start_page INTEGER NOT NULL,
    end_page INTEGER NOT NULL,
    candidate_text TEXT NOT NULL,
    PRIMARY KEY(version_id,article)
);

CREATE TABLE IF NOT EXISTS elcohe_normative_index_state (
    version_id BIGINT PRIMARY KEY
        REFERENCES elcohe_normative_versions(id),
    indexed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS elcohe_normative_articles_fts
ON elcohe_normative_article_index
USING GIN (to_tsvector('spanish',candidate_text));
"""


def build_normative_article_index(pages,kind,number):
    from normative_engine_165 import (
        documentary_article_headings,
        locate_instrument_article
    )

    body = separate_legislative_closure(pages)["body_pages"]

    articles = list(dict.fromkeys(
        heading.group(1).upper().replace("–","-")
        for page in body
        for heading in documentary_article_headings(
            page["text"],
            historical=str(number) in {"834", "845"}
        )
    ))

    if str(kind).lower() == "ley" and str(number) == "834":
        from normative_engine_165 import historical_834_safe_numbers

        safe = historical_834_safe_numbers(body)

        articles = [
            article for article in articles
            if article in safe
        ]

    indexed = []

    for article in articles:
        result = locate_instrument_article(
            body,kind,number,article
        )

        candidates = result.get("candidates",[])

        if (
            result["status"] == "ARTICLE_CANDIDATE"
            and len(candidates) == 1
            and not candidates[0].get("truncated")
        ):
            indexed.append(candidates[0])

    return indexed


def ensure_normative_article_index(conn,actor):
    restricted = (
        actor["role"] == "admin"
        or actor.get("knowledge_read_restricted") is True
    )

    with conn.cursor() as cur:
        cur.execute("""
            SELECT v.id,d.instrument_type,
                   d.instrument_number,v.page_count
            FROM elcohe_normative_versions v
            JOIN elcohe_normative_documents d
                ON d.id=v.document_id
            WHERE d.active=TRUE
              AND (d.visibility='GENERAL' OR %s)
              AND v.version=(
                  SELECT MAX(v2.version)
                  FROM elcohe_normative_versions v2
                  WHERE v2.document_id=d.id
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM elcohe_normative_index_state s
                  WHERE s.version_id=v.id
                    AND s.parser_revision=2
              )
            ORDER BY v.id
            LIMIT 20
        """,(restricted,))

        pending = cur.fetchall()

        for version_id,kind,number,count in pending:
            cur.execute("""
                SELECT id FROM elcohe_normative_versions
                WHERE id=%s FOR UPDATE
            """,(version_id,))

            cur.execute("""
                SELECT 1 FROM elcohe_normative_index_state s
                WHERE s.version_id=%s AND s.parser_revision=2
            """,(version_id,))

            if cur.fetchone():
                continue

            cur.execute("""
                SELECT page,prepared_text
                FROM elcohe_normative_pages
                WHERE version_id=%s
                ORDER BY page
            """,(version_id,))

            pages = [
                {"page":page,"text":text}
                for page,text in cur.fetchall()
            ]

            if [p["page"] for p in pages] != list(
                range(1,count+1)
            ):
                # Incomplete pages require controlled documentary repair.
                cur.execute("""
                    INSERT INTO elcohe_normative_index_state
                    (version_id,parser_revision) VALUES (%s,2)
                    ON CONFLICT(version_id)
                    DO UPDATE SET
                        parser_revision=2,indexed_at=NOW()
                """,(version_id,))
                continue

            articles = build_normative_article_index(
                pages,kind,number
            )

            if not articles:
                # Record the processing attempt, not article verification.
                # Preserve existing rows and prevent repeated rebuilding.
                cur.execute("""
                    INSERT INTO elcohe_normative_index_state
                    (version_id,parser_revision) VALUES (%s,2)
                    ON CONFLICT(version_id)
                    DO UPDATE SET
                        parser_revision=2,indexed_at=NOW()
                """,(version_id,))
                continue

            cur.execute(
                "DELETE FROM elcohe_normative_article_index "
                "WHERE version_id=%s",(version_id,)
            )

            for item in articles:
                cur.execute("""
                    INSERT INTO elcohe_normative_article_index
                    (version_id,article,start_page,
                     end_page,candidate_text)
                    VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT(version_id,article)
                    DO NOTHING
                """,(
                    version_id,
                    item["article"],
                    item["start_page"],
                    item["end_page"],
                    item["text"]
                ))

            cur.execute("""
                INSERT INTO elcohe_normative_index_state
                (version_id,parser_revision) VALUES (%s,2)
                ON CONFLICT(version_id)
                DO UPDATE SET
                    parser_revision=2,indexed_at=NOW()
            """,(version_id,))



def search_normative_articles(query,actor,limit=24):
    query = normalize_historical_normative_query(query)
    if (
        actor.get("role") not in {"admin","user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403,"Acceso no autorizado.")

    if type(limit) is not int or not 1 <= limit <= 50:
        raise HTTPException(422,"Límite inválido.")

    parsed = parse_multiple_normative_references(query)

    filters = [
        f"{kind}:{number}"
        for kind,number in parsed["instrument_filters"]
    ]

    from normative_engine_165 import recognize_named_instruments
    named_filters = ["instrumento:" + item["instrument_identity"]
                     for item in recognize_named_instruments(query)]
    filters = list(dict.fromkeys(filters + named_filters))

    terms = MULTI_INSTRUMENT_PATTERN.sub(" ",query)
    terms = MULTI_ARTICLE_PATTERN.sub(" ",terms)

    restricted = (
        actor["role"] == "admin"
        or actor.get("knowledge_read_restricted") is True
    )

    with connect_db() as conn:
        init_schema(conn)
        ensure_normative_article_index(conn,actor)

        with conn.cursor() as cur:
            cur.execute("""
                WITH terms AS (
                    SELECT websearch_to_tsquery(
                        'spanish',%s
                    ) AS strict_query,
                    to_tsvector('spanish',%s) AS words
                ),
                queries AS (
                    SELECT strict_query,
                        COALESCE((
                            SELECT to_tsquery(
                                'spanish',
                                string_agg(
                                    quote_literal(word),' | '
                                )
                            )
                            FROM unnest(
                                tsvector_to_array(words)
                            ) AS word
                        ),''::tsquery) AS broad_query
                    FROM terms
                )
                SELECT d.instrument_type,
                       d.instrument_number,
                       v.id,v.sha256,
                       a.start_page,a.candidate_text,
                       (
                           4 * ts_rank(
                               to_tsvector(
                                   'spanish',a.candidate_text
                               ),q.strict_query
                           )
                           + ts_rank(
                               to_tsvector(
                                   'spanish',a.candidate_text
                               ),q.broad_query
                           )
                       + 3 * ts_rank(
                           to_tsvector(
                               'spanish',
                               split_part(
                                   a.candidate_text,
                                   chr(10),1
                               )
                           ),q.broad_query
                       )
                       ) AS relevance
                FROM elcohe_normative_article_index a
                JOIN elcohe_normative_versions v
                    ON v.id=a.version_id
                JOIN elcohe_normative_documents d
                    ON d.id=v.document_id
                CROSS JOIN queries q
                WHERE d.active=TRUE
                  AND (d.visibility='GENERAL' OR %s)
                  AND v.version=(
                      SELECT MAX(v2.version)
                      FROM elcohe_normative_versions v2
                      WHERE v2.document_id=d.id
                  )
                  AND (
                      %s OR
                      (d.instrument_type || ':' ||
                       d.instrument_number)=ANY(%s::text[])
                  )
                  AND to_tsvector(
                      'spanish',a.candidate_text
                  ) @@ q.broad_query
                ORDER BY relevance DESC,v.id,a.article
                LIMIT %s
            """,(
                terms,terms,restricted,
                not bool(filters),filters,limit
            ))

            keys = (
                "instrument_type",
                "instrument_number",
                "version_id",
                "document_sha256",
                "page",
                "text",
                "relevance"
            )

            return [
                dict(zip(keys,row))
                for row in cur.fetchall()
            ]


SCHEMA += """
ALTER TABLE elcohe_normative_index_state
ADD COLUMN IF NOT EXISTS parser_revision
INTEGER NOT NULL DEFAULT 1;
"""


def retrieve_named_normative_evidence(named, actor):
    from normative_engine_165 import NAMED_INSTRUMENTS

    if (
        actor.get("role") not in {"admin", "user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    response = {
        **named,
        "status": "NAMED_INSTRUMENT_TEXT_NOT_RECOVERED",
        "retrieval_mode": "NAMED_INSTRUMENT",
        "items": [],
        "unresolved_references": [],
        "document_recovered": False,
        "document_availability_verified": False,
        "legal_applicability_verified": False
    }

    for reference in named["references"]:
        identity = reference["instrument_identity"]
        article = reference["article"]

        if identity not in NAMED_INSTRUMENTS:
            raise HTTPException(
                422, "Instrumento no reconocido."
            )

        alias = NAMED_INSTRUMENTS[identity][0]
        canonical = f"Articulo {article} de {alias}"

        legislative_links = {
            "CODIGO_PENAL": "74-25",
            "CODIGO_PROCESAL_PENAL": "97-25",
        }

        if identity in legislative_links:
            number = legislative_links[identity]

            alternatives = [
                (
                    "LATER_LEGISLATIVE_TEXT",
                    f"Articulo {article} de la Ley {number}"
                ),
                (
                    "HISTORICAL_REGISTERED_TEXT",
                    canonical
                ),
            ]

            historical_selected = (
                identity == "CODIGO_PENAL"
                and named.get("explicit_historical_selection") is True
            )

            if historical_selected:
                alternatives = [
                    alternative for alternative in alternatives
                    if alternative[0] == "HISTORICAL_REGISTERED_TEXT"
                ]

            available = []
            unavailable = []

            for basis, reference_query in alternatives:
                candidate = retrieve_normative_evidence(
                    reference_query, actor
                )

                items = _aggregatable_article_items(candidate)
                if items:
                    available.extend({
                        **item,
                        "retrieval_basis": basis,
                        "individual_retrieval_status": candidate["status"],
                        "requested_instrument_identity": identity,
                        "temporal_selection_required": True,
                        "legal_applicability_verified": False
                    } for item in items)

                else:
                    unavailable.append({
                        "reference": reference_query,
                        "status": candidate["status"]
                    })

            response["items"].extend(available)

            response.setdefault(
                "temporal_selection", []
            ).append({
                "instrument_identity": identity,
                "article": article,
                "status": (
                    "EXPLICIT_HISTORICAL_DOCUMENT_SELECTION"
                    if historical_selected
                    else "TEMPORAL_REVIEW_REQUIRED"
                ),
                "linked_law": number,
                "explicit_historical_selection": historical_selected,
                "later_legislative_text_requested": not historical_selected,
                "available_versions": len({item["retrieval_basis"] for item in available}),
                "unavailable_references": unavailable,
                "automatic_version_selection": False,
                "vigency_verified": False,
                "legal_applicability_verified": False,
                "review_required": True
            })

            if not available:
                response["unresolved_references"].append({
                    **reference,
                    "status": "NO_LINKED_TEXT_RECOVERED"
                })

            continue

        retrieved = retrieve_normative_evidence(
            canonical, actor
        )

        items = _aggregatable_article_items(retrieved)
        if items:
            response["items"].extend({
                **item,
                "retrieval_basis": "NAMED_EXPLICIT_REFERENCE",
                "individual_retrieval_status": retrieved["status"],
                "legal_applicability_verified": False
            } for item in items)

        else:
            response["unresolved_references"].append({
                **reference,
                "status": retrieved["status"]
            })

    if response["items"]:
        response["status"] = (
            "NAMED_REFERENCES_PARTIALLY_RECOVERED"
            if response["unresolved_references"]
            else "NAMED_REFERENCES_RECOVERED"
        )
        response["document_recovered"] = True
        response["document_availability_verified"] = True

    return response


def _normative_modification_links_base(number, article):
    number, article = str(number), str(article)

    if number == "74-25" and article in {
        "8", "9", "10", "11"
    }:
        return [
            {
                "instrument_number": "44-26",
                "article": "31",
                "relationship": "TEMPORAL_PROVISION"
            },
            {
                "instrument_number": "88-26",
                "article": "3",
                "relationship":
                    "MODIFIES_TEMPORAL_PROVISION"
            }
        ]

    if number == "44-26" and article == "31":
        return [{
            "instrument_number": "88-26",
            "article": "3",
            "relationship": "MODIFYING_PROVISION"
        }]

    return []


SUBSTANTIVE_AMENDMENTS_44_26 = {'8': '3', '11': '4', '104': '5', '121': '6', '122': '7', '123': '8', '124': '9', '141': '10', '142': '11', '144': '12', '170': '13', '173': '14', '176': '15', '177': '16', '192': '17', '207': '18', '208': '19', '209': '20', '214': '22', '215': '23', '238': '24', '248': '25', '269': '26', '303': '27', '310': '28', '354': '29'}


def normative_modification_links(number, article):
    number, article = str(number), str(article)

    links = _normative_modification_links_base(
        number, article
    )

    if (
        number == "74-25"
        and article in SUBSTANTIVE_AMENDMENTS_44_26
    ):
        links.insert(0, {
            "instrument_number": "44-26",
            "article":
                SUBSTANTIVE_AMENDMENTS_44_26[article],
            "relationship": "SUBSTANTIVE_AMENDMENT",
            "affected_instrument": number,
            "affected_article": article
        })

    return links


def rank_historical_pages(pages, articles, limit=6):
    """Rank documentary pages by nearby numbered headings, not inferred text."""
    from normative_engine_165 import ARTICLE_HEADER
    targets = [int(a) for a in articles if str(a).isdigit()]
    if not targets:
        return pages[:limit]
    selected = []
    # Page windows reviewed against the supplied historical derivatives.
    # Bind to the exact PDF digest; these are NOT article transcriptions.
    historical_windows = {
        ('834', '42a0645a23930173efeb2b8a3fac43ca4eb40b4c647df7887eddf6e3218c63af'): {1: (1, 2), 44: (11, 12, 10)},
        ('845', '9013ae3f0731b2b0416c1357f3772b236ceb0b2a22525c6fda8e5f6d3b1a91e3'): {1: (1, 2), 3: (10, 9, 11)},
    }
    for target in targets:
        anchored = []
        for page in pages:
            window = historical_windows.get((page.get('instrument_number'), page.get('document_sha256')), {}).get(target, ())
            if (page.get('historical_provenance_status') == 'STRUCTURALLY_CONSISTENT_PENDING_REVIEW'
                    and page['page'] in window):
                anchored.append((window.index(page['page']), page))
        if anchored:
            selected.extend(p for _, p in sorted(anchored, key=lambda x: x[0]))
            continue
        ranked = []
        for page in pages:
            text = page.get("text", "")
            headings = list(ARTICLE_HEADER.finditer(text))
            headings += list(re.finditer(r"(?im)^[ \t]*[¿¡|.:;,]?[ \t]*art[.,][ \t]+(\d+)(?=[ \t]*[.,:–—-])", text))
            numbers = [int(m.group(1)) for m in headings if m.group(1).isdigit()]
            if numbers:
                distance = min(abs(n - target) for n in numbers)
                # A badly recognized early heading must not send article 1
                # to the middle of a historical instrument.
                if target == 1 and page["page"] > 3:
                    continue
                ranked.append((distance, page["page"], page))
        if ranked:
            _, anchor, best = min(ranked, key=lambda x: x[:2])
            neighbors = [p for p in pages if p.get("version_id") == best.get("version_id")
                         and abs(p["page"] - anchor) <= 1]
            selected.extend(sorted(neighbors, key=lambda p: (abs(p["page"]-anchor), p["page"])))
    unique = {(p.get("version_id"), p["page"]): p for p in selected}
    return list(unique.values())[:limit] or pages[:limit]


def retrieve_normative_context(query, actor):
    from scj_query_strategy_165 import legal_routes
    routes = legal_routes(query)
    route = routes[0] if len(routes) == 1 else None
    if len(routes) > 1 and all(r["article"] for r in routes):
        parts = [_retrieve_normative_context_base(r["reference"], actor) for r in routes]
        response = {"status": "NAMED_REFERENCES_RECOVERED", "items": [],
                    "references": [], "unresolved_references": [],
                    "original_query": query, "review_required": True,
                    "official_source_verified": False, "vigency_verified": False,
                    "legal_applicability_verified": False}
        for part in parts:
            for field in ("items", "references", "unresolved_references"):
                response[field].extend(part.get(field, []))
        if not response["items"]:
            response["status"] = "NO_REFERENCES_RECOVERED"
    elif route:
        # Instrument-only routes keep the issue in the search for relevance.
        target = route["reference"] if route["article"] else route["reference"] + " " + query
        response = _retrieve_normative_context_base(target, actor)
        response["thematic_reference_hint"] = route["reference"]
        response["original_query"] = query
        response["legal_applicability_verified"] = False
        response["review_required"] = True
    else:
        response = _retrieve_normative_context_base(query, actor)

    # Preserve authorized historical pages even when exact OCR headings fail.
    # These are instrument-level candidates, never resolved article references.
    pages = response.setdefault("page_candidates", [])
    seen_pages = {(p.get("version_id"), p.get("page")) for p in pages}
    unresolved = list(response.get("unresolved_references", []))
    # Single-reference retrieval uses a singular reference, unlike multi-law retrieval.
    if response.get("status") == "ARTICLE_NOT_LOCATED" and not response.get("items"):
        reference = response.get("reference") or parse_normative_reference(query)
        if isinstance(reference, dict):
            unresolved.append(reference)
    historical_numbers = {r.get("instrument_number") for r in unresolved
                          if r.get("instrument_type") == "ley" and r.get("instrument_number") in {"834", "845"}}
    for number in sorted(historical_numbers):
        articles = [r.get("article") for r in unresolved
                    if r.get("instrument_number") == number]
        candidates = recover_normative_page_candidates(f"Ley {number}", actor, 50)
        candidates = [p for p in candidates if p.get("instrument_type") == "ley"
                      and p.get("instrument_number") == number]
        for page in rank_historical_pages(candidates, articles):
            key = (page.get("version_id"), page.get("page"))
            if (page.get("instrument_type") == "ley" and page.get("instrument_number") == number
                    and key not in seen_pages and len(pages) < 12):
                pages.append({**page, "retrieval_basis": "INSTRUMENT_LOOKUP_NOT_ARTICLE_MATCH"})
                seen_pages.add(key)
    if pages and not response.get("items"):
        # Preserve the explicit boundary failure even when pages are available.
        if response.get("status") != "INSTRUMENT_BOUNDARY_UNDETERMINED":
            response["status"] = "DOCUMENTARY_PAGE_CANDIDATES_RECOVERED"
        response["article_recovery_complete"] = False

    related = []
    seen = set()

    for item in response.get("items", []):
        if item.get("instrument_type") != "ley":
            continue

        for link in normative_modification_links(
            item.get("instrument_number"),
            item.get("article")
        ):
            key = (
                link["instrument_number"],
                link["article"]
            )

            if key in seen:
                continue

            seen.add(key)

            evidence = retrieve_normative_evidence(
                f"Articulo {key[1]} de la Ley {key[0]}",
                actor
            )

            related.append({
                **link,
                "retrieval_status": evidence["status"],
                "items": evidence.get("items", []),
                "relationship_verified": False,
                "vigency_verified": False,
                "legal_applicability_verified": False,
                "review_required": True
            })

    if related:
        response["related_normative_evidence"] = related
        response["modification_search_complete"] = False
        response["temporal_review_required"] = True

    return response

SUBSTANTIVE_AMENDMENTS_44_26["211"] = "21"



def describe_normative_index(record):
    """Distinguish processing, candidate coverage and legal verification."""
    result = dict(record)

    version_exists = result.get("version_id") is not None
    processed = bool(
        version_exists and result.get("article_index_built")
    )
    count = result.get("indexed_article_count")
    indexed = bool(version_exists and count is not None and count > 0)

    if not version_exists:
        status = "NO_DOCUMENT_VERSION"
    elif indexed and processed:
        status = "INDEXED_CANDIDATES"
    elif indexed:
        status = "INDEXED_WITHOUT_STATE"
    elif processed:
        status = "PROCESSED_EMPTY"
    else:
        status = "NOT_PROCESSED"

    result.update(
        document_version_registered=version_exists,
        index_processing_recorded=processed,
        article_index_built=indexed,
        index_status=status,
        indexed_candidates_available=indexed,
        candidate_coverage_complete=None,
        coverage_status=(
            "NOT_ASSESSED" if version_exists else "NOT_APPLICABLE"
        ),
        index_constitutes_legal_verification=False,
        index_review_required=version_exists,
    )

    return result


def get_normative_inventory(
    actor, instrument_type=None,
    instrument_number=None, limit=100
):
    require_manager(actor)

    if not isinstance(limit, int) or not 1 <= limit <= 500:
        raise HTTPException(422, "Limite invalido.")

    filters = []
    params = []

    if instrument_type:
        filters.append("d.instrument_type = %s")
        params.append(instrument_type.strip().lower())

    if instrument_number:
        filters.append("d.instrument_number = %s")
        params.append(instrument_number.strip())

    where = (
        " WHERE " + " AND ".join(filters)
        if filters else ""
    )

    query = """
        SELECT d.id, d.instrument_type,
               d.instrument_number, d.title,
               d.visibility, d.active,
               v.id, v.version, v.sha256,
               v.page_count, v.source_url,
               v.official_source_verified,
               v.instrument_identity_verified,
               v.vigency_verified,
               CASE WHEN v.id IS NULL THEN NULL ELSE (
                   SELECT COUNT(*)
                   FROM elcohe_normative_article_index a
                   WHERE a.version_id = v.id
               ) END AS indexed_article_count,
               EXISTS (
                   SELECT 1
                   FROM elcohe_normative_index_state i
                   WHERE i.version_id = v.id
               ) AS article_index_built
        FROM elcohe_normative_documents d
        LEFT JOIN elcohe_normative_versions v
            ON v.document_id = d.id
    """ + where + """
        ORDER BY d.instrument_type,
                 d.instrument_number,
                 v.version DESC
        LIMIT %s
    """

    params.append(limit + 1)

    fields = (
        "document_id", "instrument_type",
        "instrument_number", "title",
        "visibility", "active",
        "version_id", "version", "sha256",
        "page_count", "source_url",
        "official_source_verified",
        "instrument_identity_verified",
        "vigency_verified",
        "indexed_article_count",
        "article_index_built"
    )

    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(query, tuple(params))
            rows = cur.fetchall()

    return {
        "status": "INVENTORY_READY",
        "read_only": True,
        "count": min(len(rows), limit),
        "truncated": len(rows) > limit,
        "records": [
            describe_normative_index(dict(zip(fields, row)))
            for row in rows[:limit]
        ]
    }


# C.10.9.4 — complementary documentary registration, isolated from primary versions.
# An independently registered transcription never becomes a normative version,
# a reviewable article in the principal registry, or a source for generation.
_C1094_DIGITAL_SHA = '38198f18e8ce1da47e004c3f589184d4559b3f92bd44fe9ce02933e592f04a5e'
_C1094_HISTORICAL_SHA = '9013ae3f0731b2b0416c1357f3772b236ceb0b2a22525c6fda8e5f6d3b1a91e3'
_C1094_PROVENANCE = {
    'source_role': 'STRUCTURAL_COMPLEMENTARY_REVIEW_ONLY',
    'source_type': 'DIGITAL_TRANSCRIPTION_UNVERIFIED',
    'source_origin': 'PDF digital suministrado por el usuario; identidad editorial binaria no acreditada.',
    'reference_url': 'https://docs.republica-dominicana.justia.com/nacionales/leyes/ley-845.pdf',
    'government_reference_url': 'https://www.consultoria.gov.do/api/document/3313573',
    'discrepancy': 'Cotejo previo reportado: «personales y mobiliarias» / «personales o mobiliarias». Concordancia íntegra no certificada.',
    'visibility': 'ADMIN',
    'review_required': True,
}
_C1094_SPANS = ((1,5),(5,5),(5,5),(5,5),(5,5),(5,5),(5,6),(6,6),(6,6),(6,6),(6,6))
_C1094_TABLE = 'public.elcohe_normative_complementary_sources'
# Explicit migration only. Do NOT append this DDL to SCHEMA or execute it on normal reads.
C1094_COMPLEMENTARY_SCHEMA = '''
CREATE TABLE IF NOT EXISTS public.elcohe_normative_complementary_sources (
    source_sha256 TEXT PRIMARY KEY CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    historical_version_id BIGINT NOT NULL REFERENCES public.elcohe_normative_versions(id),
    historical_sha256 TEXT NOT NULL CHECK (historical_sha256 ~ '^[0-9a-f]{64}$'),
    original_pdf BYTEA NOT NULL,
    page_count INTEGER NOT NULL CHECK (page_count BETWEEN 1 AND 2000),
    pages JSONB NOT NULL CHECK (jsonb_typeof(pages)='array'),
    article_candidates JSONB NOT NULL CHECK (jsonb_typeof(article_candidates)='object'),
    provenance JSONB NOT NULL CHECK (jsonb_typeof(provenance)='object' AND provenance->>'visibility'='ADMIN'),
    registration_run TEXT NOT NULL CHECK (registration_run ~ '^[0-9a-f]{32}$'),
    registered_by TEXT NOT NULL CHECK (length(registered_by)>0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (source_sha256<>historical_sha256),
    CHECK (jsonb_array_length(pages)=page_count)
)'''


def _c1094_require(condition, code):
    if not condition:
        raise ValueError(code)


def _c1094_permitted(actor):
    return (isinstance(actor, dict) and isinstance(actor.get('sub'), str)
            and bool(actor['sub'].strip()) and (actor.get('role') == 'admin'
            or (actor.get('role') == 'user' and actor.get('knowledge_read_restricted') is True)))


def build_complementary_package_845(pdf):
    """Use the validated native extraction and corrected legislative locator.

    The index is private and keyed by article. It is NOT the ordinary article
    index, a verified transcription, or a grant of external-transfer rights.
    """
    from normative_engine_165 import locate_instrument_article
    _c1094_require(isinstance(pdf, bytes) and len(pdf) == 22625
                  and hashlib.sha256(pdf).hexdigest() == _C1094_DIGITAL_SHA,
                  'C1094_DIGITAL_SOURCE_IDENTITY_MISMATCH')
    extracted = extract_pages(pdf)
    _c1094_require(len(extracted) == 7, 'C1094_DIGITAL_PAGE_COUNT')
    evidence = {'sha256': _C1094_DIGITAL_SHA, 'page_count': 7,
                'complete_document_processed': True,
                'pages': [{**p, 'extraction_method': 'DIRECT_TEXT'} for p in extracted]}
    package = validate_package(pdf, evidence, 'ley', '845')
    _c1094_require(package['instrument_type'] == 'ley' and package['instrument_number'] == '845'
                  and package['page_count'] == 7 and all(package.get(k) is False for k in
                  ('official_source_verified','instrument_identity_verified','vigency_verified')),
                  'C1094_PACKAGE_NOT_CONFORMING')
    body = separate_legislative_closure(package['pages'])['body_pages']
    indexed = {}
    for n, span in enumerate(_C1094_SPANS, 1):
        result = locate_instrument_article(body, 'ley', '845', n)
        _c1094_require(result.get('status') == 'ARTICLE_CANDIDATE'
                      and result.get('structural_cotejo_only') is True
                      and result.get('review_required') is True
                      and result.get('article_recovery_complete') is False
                      and all(result.get(k) is False for k in ('official_host_validated',
                          'instrument_identity_verified','article_verified','vigency_verified'))
                      and len(result.get('candidates', [])) == 1, 'C1094_ARTICLE_STRUCTURE:'+str(n))
        c = result['candidates'][0]
        _c1094_require(c.get('article') == str(n) and (c['start_page'],c['end_page']) == span
                      and c.get('article_recovery_complete') is False
                      and c.get('truncated') is (n == 1) and 0 < len(c['text']) <= 12000,
                      'C1094_ARTICLE_BOUNDARY:'+str(n))
        indexed[str(n)] = {**c, 'candidate_sha256': hashlib.sha256(c['text'].encode('utf-8')).hexdigest()}
    return {'sha256':_C1094_DIGITAL_SHA, 'page_count':7, 'pages':package['pages'],
            'article_candidates':indexed, 'provenance':dict(_C1094_PROVENANCE)}


def _c1094_table_exists(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.elcohe_normative_complementary_sources') IS NOT NULL")
        return cur.fetchone()[0] is True


def _c1094_binding(conn, *, lock=False):
    # Resolve the same registered historical source, not a later version.
    sql = '''SELECT v.id,v.sha256,v.original_pdf,v.page_count,v.source_type,
                    d.id,d.title,d.visibility,v.official_source_verified,
                    v.instrument_identity_verified,v.vigency_verified
             FROM public.elcohe_normative_versions v
             JOIN public.elcohe_normative_documents d ON d.id=v.document_id
             WHERE d.instrument_type='ley' AND d.instrument_number='845'
               AND d.active=TRUE AND d.visibility='ADMIN' AND v.sha256=%s'''
    with conn.cursor() as cur:
        cur.execute(sql + (' FOR UPDATE OF d,v' if lock else ''), (_C1094_HISTORICAL_SHA,))
        rows = cur.fetchall()
    _c1094_require(len(rows) == 1, 'C1094_HISTORICAL_BINDING_MISSING')
    row = rows[0]
    _c1094_require(row[1] == hashlib.sha256(bytes(row[2])).hexdigest() == _C1094_HISTORICAL_SHA
                  and row[3:5] == (14,'HISTORICAL_SEGMENT_UNVERIFIED')
                  and row[7:] == ('ADMIN',False,False,False), 'C1094_HISTORICAL_BINDING_MISMATCH')
    return {'historical_version_id':row[0], 'historical_sha256':row[1],
            'document_id':row[5], 'title':row[6]}


def _c1094_read_row(conn):
    with conn.cursor() as cur:
        cur.execute('''SELECT source_sha256,historical_version_id,historical_sha256,
                       original_pdf,page_count,pages,article_candidates,provenance,registration_run
                       FROM public.elcohe_normative_complementary_sources WHERE source_sha256=%s''',
                    (_C1094_DIGITAL_SHA,))
        row = cur.fetchone()
    return row


def _c1094_validate_row(row,binding):
    _c1094_require(row is not None and row[:3] == (_C1094_DIGITAL_SHA,binding['historical_version_id'],_C1094_HISTORICAL_SHA)
                  and row[4] == 7, 'C1094_REGISTERED_SOURCE_BINDING_MISMATCH')
    package = build_complementary_package_845(bytes(row[3]))
    _c1094_require(row[5:8] == (package['pages'],package['article_candidates'],package['provenance']),
                  'C1094_STORED_COMPLEMENT_CONTENT_MISMATCH')
    return package


def register_complementary_source_845(conn,pdf,actor,registration_run):
    """Explicit transaction-owned administrative action; never commits itself.

    The caller must select the isolated database and own rollback/commit.
    A previous identical registration is reused; no update or replacement.
    """
    require_manager(actor)
    _c1094_require(isinstance(registration_run,str) and re.fullmatch('[0-9a-f]{32}',registration_run) is not None,
                  'C1094_INVALID_REGISTRATION_RUN')
    package = build_complementary_package_845(pdf)
    binding = _c1094_binding(conn, lock=True)
    with conn.cursor() as cur:
        cur.execute(C1094_COMPLEMENTARY_SCHEMA)
    existing = _c1094_read_row(conn)
    if existing is not None:
        _c1094_validate_row(existing,binding)
        return {'status':'EXACT_EXISTING_COMPLEMENT_REUSED',**binding,'source_sha256':package['sha256'],
                'pages':7,'articles':11,'registration_run':existing[-1]}
    with conn.cursor() as cur:
        cur.execute('''INSERT INTO public.elcohe_normative_complementary_sources
                   (source_sha256,historical_version_id,historical_sha256,original_pdf,page_count,
                    pages,article_candidates,provenance,registration_run,registered_by)
                   VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s)''',
                    (package['sha256'],binding['historical_version_id'],binding['historical_sha256'],pdf,7,
                     json.dumps(package['pages'],ensure_ascii=False),json.dumps(package['article_candidates'],ensure_ascii=False),
                     json.dumps(package['provenance'],ensure_ascii=False),registration_run,actor['sub']))
    _c1094_validate_row(_c1094_read_row(conn),binding)
    return {'status':'COMPLEMENT_INSERTED_IN_TRANSACTION',**binding,'source_sha256':package['sha256'],
            'pages':7,'articles':11,'registration_run':registration_run}


def _c1094_candidate(conn,query,actor):
    # The authorization test must precede every database read.
    if not _c1094_permitted(actor):
        return []
    reference = parse_normative_reference(query)
    if not reference or reference.get('instrument_type')!='ley' or reference.get('instrument_number')!='845' \
            or reference.get('article') not in {str(i) for i in range(1,12)}:
        return []
    if not _c1094_table_exists(conn):
        return []
    row = _c1094_read_row(conn)
    if row is None:
        return []
    binding = _c1094_binding(conn)
    package = _c1094_validate_row(row,binding)
    c = package['article_candidates'][reference['article']]
    # The historical version is a binding, not the identity of this transcription.
    return [{**c,'instrument_type':'ley','instrument_number':'845','title':binding['title'],
             'historical_version_id':binding['historical_version_id'],'historical_sha256':binding['historical_sha256'],
             'source_sha256':package['sha256'],'source_page_count':7,
             'source_role':_C1094_PROVENANCE['source_role'],'source_type':_C1094_PROVENANCE['source_type'],
             'declared_source_url':_C1094_PROVENANCE['reference_url'],
             'source_discrepancy':_C1094_PROVENANCE['discrepancy'],
             'reference_kind':'RESTRICTED_COMPLEMENTARY_DOCUMENTARY_CANDIDATE','visibility':'ADMIN',
             'candidate_index_scope':'LOCAL_COMPLEMENTARY_ONLY','structural_cotejo_only':True,
             'official_source_verified':False,'instrument_identity_verified':False,'article_verified':False,
             'vigency_verified':False,'legal_applicability_verified':False,'literal_fidelity_verified':False,
             'boundary_verified':False,'article_recovery_complete':False,'automatic_legal_certification':False,
             'automatic_text_selection':False,'external_transfer_authorized':False,'public_exposure_authorized':False,
             'persistent_index_authorized':False,'review_required':True}]


def retrieve_complementary_normative_evidence(query,actor):
    if not _c1094_permitted(actor):
        return []
    reference = parse_normative_reference(query)
    if not reference or reference.get('instrument_type')!='ley' or reference.get('instrument_number')!='845' \
            or reference.get('article') not in {str(i) for i in range(1,12)}:
        return []
    with connect_db() as conn:
        return _c1094_candidate(conn,query,actor)


_c1094_primary_retrieve_context = retrieve_normative_context

def retrieve_normative_context(query,actor):
    primary = _c1094_primary_retrieve_context(query,actor)
    complementary = retrieve_complementary_normative_evidence(query,actor)
    if complementary:
        # Do not alter primary status, items, page_candidates, unresolved references
        # or review flags. Keep the two documentary channels independent.
        primary = {**primary,'complementary_documentary_sources':complementary,
                   'complementary_boundary_status':'COMPLEMENTARY_STRUCTURAL_CANDIDATE_RECOVERED'}
    return primary


_c1094_primary_inventory = get_normative_inventory

def get_normative_inventory(actor,instrument_type=None,instrument_number=None,limit=100):
    inventory = _c1094_primary_inventory(actor,instrument_type,instrument_number,limit)
    if (instrument_type is not None and str(instrument_type).strip().lower()!='ley') or \
       (instrument_number is not None and str(instrument_number).strip()!='845'):
        return inventory
    with connect_db() as conn:
        if not _c1094_table_exists(conn):
            return inventory
        row = _c1094_read_row(conn)
        if row is None:
            return inventory
        binding = _c1094_binding(conn)
        package = _c1094_validate_row(row,binding)
    return {**inventory,'complementary_sources':[{'instrument_type':'ley','instrument_number':'845',
            'source_sha256':package['sha256'],'historical_sha256':binding['historical_sha256'],
            'historical_version_id':binding['historical_version_id'],'page_count':7,'indexed_candidate_count':11,
            'source_role':_C1094_PROVENANCE['source_role'],'visibility':'ADMIN',
            'index_constitutes_legal_verification':False,'official_source_verified':False,
            'instrument_identity_verified':False,'vigency_verified':False,'article_verified':False,
            'legal_applicability_verified':False,'review_required':True,'external_transfer_authorized':False}]}
