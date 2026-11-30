"""Persistent, extensible legal knowledge registry."""
from __future__ import annotations

import hashlib
import re

from auth_access import connect_db
from fastapi import HTTPException

SCHEMA = """
CREATE TABLE IF NOT EXISTS elcohe_knowledge_areas (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    parent_id BIGINT REFERENCES elcohe_knowledge_areas(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS elcohe_knowledge_documents (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    area_id BIGINT NOT NULL REFERENCES elcohe_knowledge_areas(id),
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL CHECK (visibility IN ('GENERAL','ADMIN')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(area_id,title)
);

CREATE TABLE IF NOT EXISTS elcohe_knowledge_versions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id BIGINT NOT NULL
        REFERENCES elcohe_knowledge_documents(id),
    version INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    content BYTEA NOT NULL,
    verification_status TEXT NOT NULL
        DEFAULT 'PENDING_VERIFICATION',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(document_id,version),
    UNIQUE(document_id,sha256)
);

CREATE TABLE IF NOT EXISTS elcohe_knowledge_chunks (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id BIGINT NOT NULL
        REFERENCES elcohe_knowledge_versions(id),
    position INTEGER NOT NULL,
    content TEXT NOT NULL,
    UNIQUE(version_id,position)
);

CREATE INDEX IF NOT EXISTS idx_elcohe_knowledge_search
ON elcohe_knowledge_chunks USING GIN
(to_tsvector('spanish',content));

CREATE TABLE IF NOT EXISTS elcohe_knowledge_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    document_id BIGINT,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

KINDS = {
    "NORMATIVE", "JURISPRUDENCE", "DOCTRINE",
    "TEACHING", "PROTOCOL", "MODEL", "REFERENCE"
}

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024


def require_manager(actor):
    if actor.get("role") != "admin" or not actor.get("sub"):
        raise HTTPException(403, "Permiso administrativo requerido.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_integrity(data, expected):
    return digest(data) == expected


def split_chunks(text, size=1800, overlap=200):
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk configuration")
    text = text.strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def split_master(text):
    pattern = r"(?m)^## FUENTE INTERNA:\s*(.+?)\s*$"
    matches = list(re.finditer(pattern, text))
    modules = []
    for index, match in enumerate(matches):
        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )
        modules.append({
            "name": match.group(1),
            "content": text[match.end():end].strip()
        })
    return modules


def init_schema(conn):
    with conn.cursor() as cur:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                cur.execute(statement)


def create_area(name, actor, parent_id=None):
    require_manager(actor)
    name = name.strip()
    if not name or len(name) > 200:
        raise HTTPException(422, "Nombre de área inválido.")

    with connect_db() as conn:
        init_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO elcohe_knowledge_areas(name,parent_id)
                VALUES (%s,%s)
                ON CONFLICT(name) DO NOTHING
                RETURNING id
                """,
                (name,parent_id)
            )
            row = cur.fetchone()
            if row:
                cur.execute(
                    """
                    INSERT INTO elcohe_knowledge_audit(actor,action)
                    VALUES (%s,'CREATE_AREA')
                    """,
                    (actor["sub"],)
                )
                return row[0]

            cur.execute(
                "SELECT id FROM elcohe_knowledge_areas WHERE name=%s",
                (name,)
            )
            return cur.fetchone()[0]


def store_document(area_id, title, kind, source,
                   visibility, data, actor):

    require_manager(actor)

    title = title.strip()
    if (
        not title or len(title) > 300
        or kind not in KINDS
        or visibility not in {"GENERAL","ADMIN"}
        or not isinstance(data,bytes)
        or not data
        or len(data) > MAX_DOCUMENT_BYTES
    ):
        raise HTTPException(422, "Documento inválido.")

    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(422, "Se requiere texto UTF-8.")

    chunks = split_chunks(content)
    if not chunks:
        raise HTTPException(422, "Documento vacío.")

    sha = digest(data)

    with connect_db() as conn:
        init_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO elcohe_knowledge_documents
                    (area_id,title,kind,source,visibility)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT(area_id,title) DO NOTHING
                """,
                (area_id,title,kind,source,visibility)
            )

            cur.execute(
                """
                SELECT id,visibility,kind,source
                FROM elcohe_knowledge_documents
                WHERE area_id=%s AND title=%s
                FOR UPDATE
                """,
                (area_id,title)
            )

            document_id, old_visibility, old_kind, old_source = (
                cur.fetchone()
            )

            if (
                old_visibility != visibility
                or old_kind != kind
                or old_source != source
            ):
                raise HTTPException(
                    409,
                    "La clasificación documental existente es diferente."
                )

            cur.execute(
                """
                SELECT id,version
                FROM elcohe_knowledge_versions
                WHERE document_id=%s AND sha256=%s
                """,
                (document_id,sha)
            )
            existing = cur.fetchone()

            if existing:
                return {
                    "status":"DUPLICATE",
                    "document_id":document_id,
                    "version":existing[1],
                    "sha256":sha
                }

            cur.execute(
                """
                SELECT COALESCE(MAX(version),0)+1
                FROM elcohe_knowledge_versions
                WHERE document_id=%s
                """,
                (document_id,)
            )
            version = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO elcohe_knowledge_versions
                    (document_id,version,sha256,content)
                VALUES (%s,%s,%s,%s)
                RETURNING id
                """,
                (document_id,version,sha,data)
            )
            version_id = cur.fetchone()[0]

            cur.executemany(
                """
                INSERT INTO elcohe_knowledge_chunks
                    (version_id,position,content)
                VALUES (%s,%s,%s)
                """,
                [
                    (version_id,i,chunk)
                    for i,chunk in enumerate(chunks)
                ]
            )

            cur.execute(
                """
                INSERT INTO elcohe_knowledge_audit
                    (actor,action,document_id)
                VALUES (%s,'STORE_VERSION',%s)
                """,
                (actor["sub"],document_id)
            )

            return {
                "status":"STORED",
                "document_id":document_id,
                "version":version,
                "sha256":sha,
                "verification_status":"PENDING_VERIFICATION"
            }


def search_knowledge(query, actor, limit=10):
    if (
        actor.get("role") not in {"admin","user"}
        or not actor.get("sub")
    ):
        raise HTTPException(403, "Acceso no autorizado.")

    query = query.strip()
    if not 2 <= len(query) <= 500 or not 1 <= limit <= 50:
        raise HTTPException(422, "Consulta inválida.")

    with connect_db() as conn:
        init_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT d.id,d.title,a.name,d.kind,d.source,
                       v.version,v.sha256,v.verification_status,
                       c.position,c.content,
                       ts_rank(
                           to_tsvector('spanish',c.content),
                           websearch_to_tsquery('spanish',%s)
                       ) AS relevance
                FROM elcohe_knowledge_chunks c
                JOIN elcohe_knowledge_versions v
                    ON v.id=c.version_id
                JOIN elcohe_knowledge_documents d
                    ON d.id=v.document_id
                JOIN elcohe_knowledge_areas a
                    ON a.id=d.area_id
                WHERE d.active=TRUE
                  AND (d.visibility='GENERAL' OR %s)
                  AND v.version=(
                      SELECT MAX(v2.version)
                      FROM elcohe_knowledge_versions v2
                      WHERE v2.document_id=d.id
                  )
                  AND to_tsvector('spanish',c.content)
                      @@ websearch_to_tsquery('spanish',%s)
                ORDER BY relevance DESC,c.id
                LIMIT %s
                """,
                (query,actor["role"]=="admin",query,limit)
            )

            fields = [column.name for column in cur.description]
            return [dict(zip(fields,row)) for row in cur.fetchall()]


def set_document_active(document_id, active, actor):
    require_manager(actor)

    with connect_db() as conn:
        init_schema(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE elcohe_knowledge_documents
                SET active=%s WHERE id=%s RETURNING id
                """,
                (active,document_id)
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "Documento no encontrado.")

            cur.execute(
                """
                INSERT INTO elcohe_knowledge_audit
                    (actor,action,document_id)
                VALUES (%s,%s,%s)
                """,
                (
                    actor["sub"],
                    "ACTIVATE" if active else "DEACTIVATE",
                    document_id
                )
            )
