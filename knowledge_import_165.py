"""Importación privada e íntegra del Knowledge Master."""
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
import hashlib
import re
import secrets

from fastapi import HTTPException
import knowledge_registry_165 as k

MAX_FILE = 1024 * 1024
MAX_REQUEST = MAX_FILE + 65536

ROOT = "Knowledge Master ELCOHE-JURIS RD"
TITLE = "Knowledge Master ELCOHE-JURIS RD 1.3 — Original"
SOURCE = "KNOWLEDGE-MASTER-ELCOHE-JURIS-RD-1.3.md"


def parse_master(data):
    if not data or len(data) > MAX_FILE:
        raise HTTPException(422, "Tamaño de archivo inválido.")

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "El archivo debe utilizar UTF-8.")

    if "\x00" in text:
        raise HTTPException(422, "Contenido binario no admitido.")

    matches = list(re.finditer(
        r"(?m)^## FUENTE INTERNA:[ \t]*(.+?)[ \t]*\r?$",
        text
    ))

    if not matches or len(matches) > 200:
        raise HTTPException(
            422, "No se reconoce la estructura del Knowledge Master."
        )

    modules = []
    names = set()

    for index, match in enumerate(matches):
        name = match.group(1).strip()
        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        content = text[match.start():end]

        if not name or len(name) > 250 or name in names:
            raise HTTPException(
                422, "Nombre de módulo inválido o duplicado."
            )

        names.add(name)
        modules.append((name, content.encode("utf-8")))

    return modules


def parse_upload(content_type, raw, expected_csrf):
    if (
        not content_type.lower().startswith("multipart/form-data;")
        or "\r" in content_type
        or "\n" in content_type
        or len(content_type) > 500
        or len(raw) > MAX_REQUEST
    ):
        raise HTTPException(400, "Solicitud de importación inválida.")

    try:
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii")
            + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw
        )
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Formulario inválido.")

    if not message.is_multipart() or message.defects:
        raise HTTPException(400, "Formulario inválido.")

    fields = {}

    for part in message.iter_parts():
        name = part.get_param(
            "name", header="content-disposition"
        )

        if (
            name not in {"csrf", "master"}
            or name in fields
            or part.is_multipart()
            or part.defects
            or part.get_content_disposition() != "form-data"
            or part.get("Content-Transfer-Encoding")
        ):
            raise HTTPException(400, "Campo de importación inválido.")

        fields[name] = (
            part.get_filename(),
            part.get_payload(decode=True)
        )

    if set(fields) != {"csrf", "master"}:
        raise HTTPException(422, "Archivo o autorización faltante.")

    if not secrets.compare_digest(
        fields["csrf"][1] or b"",
        expected_csrf.encode()
    ):
        raise HTTPException(403, "Solicitud no autorizada.")

    filename, data = fields["master"]

    if not filename or not filename.lower().endswith(".md"):
        raise HTTPException(422, "Seleccione un archivo Markdown.")

    if not data or len(data) > MAX_FILE:
        raise HTTPException(422, "Archivo vacío o demasiado extenso.")

    return data


def import_master(data, actor):
    k.require_manager(actor)
    modules = parse_master(data)
    digest = hashlib.sha256(data).hexdigest()

    # Todas las escrituras se realizan en una sola transacción.
    with k.connect_db() as conn:
        k.init_schema(conn)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (16513001,)
            )

            cur.execute("""
                INSERT INTO elcohe_knowledge_areas(name)
                VALUES (%s)
                ON CONFLICT(name) DO NOTHING
            """, (ROOT,))

            cur.execute("""
                SELECT id,parent_id
                FROM elcohe_knowledge_areas
                WHERE name=%s FOR UPDATE
            """, (ROOT,))

            root_id, parent_id = cur.fetchone()

            if parent_id is not None:
                raise HTTPException(
                    409, "El área matriz tiene una clasificación incompatible."
                )

            def store(area_id, title, content, source):
                sha = hashlib.sha256(content).hexdigest()

                cur.execute("""
                    INSERT INTO elcohe_knowledge_documents
                        (area_id,title,kind,source,visibility)
                    VALUES (%s,%s,'REFERENCE',%s,'ADMIN')
                    ON CONFLICT(area_id,title) DO NOTHING
                """, (area_id,title,source))

                cur.execute("""
                    SELECT id,visibility,kind,source
                    FROM elcohe_knowledge_documents
                    WHERE area_id=%s AND title=%s
                    FOR UPDATE
                """, (area_id,title))

                doc_id, visibility, kind, old_source = cur.fetchone()

                if (
                    visibility != "ADMIN"
                    or kind != "REFERENCE"
                    or old_source != source
                ):
                    raise HTTPException(
                        409, "Clasificación documental incompatible."
                    )

                cur.execute("""
                    SELECT version,content
                    FROM elcohe_knowledge_versions
                    WHERE document_id=%s AND sha256=%s
                """, (doc_id,sha))

                existing = cur.fetchone()

                if existing:
                    if bytes(existing[1]) != content:
                        raise HTTPException(
                            409, "Error de integridad documental."
                        )
                    return "DUPLICATE"

                cur.execute("""
                    SELECT COALESCE(MAX(version),0)+1
                    FROM elcohe_knowledge_versions
                    WHERE document_id=%s
                """, (doc_id,))

                version = cur.fetchone()[0]

                cur.execute("""
                    INSERT INTO elcohe_knowledge_versions
                        (document_id,version,sha256,content)
                    VALUES (%s,%s,%s,%s)
                    RETURNING id
                """, (doc_id,version,sha,content))

                version_id = cur.fetchone()[0]

                chunks = k.split_chunks(
                    content.decode("utf-8-sig")
                )

                cur.executemany("""
                    INSERT INTO elcohe_knowledge_chunks
                        (version_id,position,content)
                    VALUES (%s,%s,%s)
                """, [
                    (version_id,i,chunk)
                    for i,chunk in enumerate(chunks)
                ])

                cur.execute("""
                    INSERT INTO elcohe_knowledge_audit
                        (actor,action,document_id)
                    VALUES (%s,'IMPORT_MASTER',%s)
                """, (actor["sub"],doc_id))

                return "STORED"

            original_status = store(
                root_id,TITLE,data,SOURCE
            )

            imported = 0
            duplicates = 0

            for name, content in modules:
                status = store(
                    root_id,
                    "Módulo: " + name,
                    content,
                    SOURCE
                )

                if status == "STORED":
                    imported += 1
                else:
                    duplicates += 1

            return {
                "sha256": digest,
                "bytes": len(data),
                "modules": len(modules),
                "imported": imported,
                "duplicates": duplicates,
                "original_status": original_status
            }
