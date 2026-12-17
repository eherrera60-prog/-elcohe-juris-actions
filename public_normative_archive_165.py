"""Opt-in PostgreSQL archive of operator-reviewed public PDF candidates.
No automatic imports, no legal certification, no user query persistence.
"""
import hashlib
import os
from auth_access import connect_db
from normative_engine_165 import MAX_BYTES, allowed_source

SCHEMA = '''CREATE TABLE IF NOT EXISTS elcohe_public_normative_archive (
 source_url TEXT NOT NULL, sha256 TEXT NOT NULL, pdf BYTEA NOT NULL,
 stored_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(source_url, sha256), CHECK(octet_length(pdf) BETWEEN 1 AND 26214400)
)'''


def eligible(url):
    from public_legislative_sources_165 import KNOWN_LAWS, GAZETTE_LAWS, ALTERNATE_LAWS, JCE_REGULATION
    from public_normative_bridge_165 import PUBLIC_EDITIONS
    return allowed_source(url) and url in {*(v[1] for v in PUBLIC_EDITIONS.values()),*KNOWN_LAWS.values(), *GAZETTE_LAWS.values(), JCE_REGULATION,
                                            *(u for urls in ALTERNATE_LAWS.values() for u in urls)}


def read_archive(url, diagnostics):
    if os.getenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE') != '1' or not eligible(url):
        return None
    try:
        with connect_db() as conn, conn.cursor(binary=True) as cur:
            cur.execute('SET LOCAL statement_timeout = 12000')
            cur.execute('SELECT sha256, pdf FROM elcohe_public_normative_archive WHERE source_url=%s AND octet_length(pdf)<=%s ORDER BY stored_at DESC, sha256 LIMIT 1', (url, MAX_BYTES))
            row = cur.fetchone()
        if row:
            data = bytes(row[1])
            if data.startswith(b'%PDF-') and hashlib.sha256(data).hexdigest() == row[0]:
                diagnostics.append({'status': 'PUBLIC_ARCHIVE_HIT'})
                return data
            diagnostics.append({'status': 'PUBLIC_ARCHIVE_INVALID'})
        else:
            diagnostics.append({'status': 'PUBLIC_ARCHIVE_MISS'})
    except Exception as exc:
        diagnostics.append({'status': 'PUBLIC_ARCHIVE_UNAVAILABLE', 'error_type': type(exc).__name__})
    return None


ARCHIVE_CHUNK_SIZE = 256 * 1024


def _insert_archive_chunks(cur, url, digest, data):
    """Transfer bounded binary blocks in one transaction."""
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("PDF SHA mismatch")

    cur.execute("""
        CREATE TEMP TABLE elcohe_archive_chunks (
            seq INTEGER PRIMARY KEY,
            part BYTEA NOT NULL
        ) ON COMMIT DROP
    """)

    with cur.copy(
        "COPY elcohe_archive_chunks (seq, part) FROM STDIN"
    ) as copy:
        for seq, offset in enumerate(
            range(0, len(data), ARCHIVE_CHUNK_SIZE)
        ):
            copy.write_row((
                seq, data[offset:offset + ARCHIVE_CHUNK_SIZE]
            ))

    cur.execute("""
        SELECT count(*), sum(octet_length(part))
        FROM elcohe_archive_chunks
    """)
    count, size = cur.fetchone()
    expected_count = (
        len(data) + ARCHIVE_CHUNK_SIZE - 1
    ) // ARCHIVE_CHUNK_SIZE

    if count != expected_count or size != len(data):
        raise ValueError("Incomplete archive transfer")

    cur.execute("""
        INSERT INTO elcohe_public_normative_archive
            (source_url, sha256, pdf)
        SELECT %s, %s,
               string_agg(part, ''::bytea ORDER BY seq)
        FROM elcohe_archive_chunks
        ON CONFLICT DO NOTHING
    """, (url, digest))

    cur.execute("""
        SELECT octet_length(pdf),
               encode(sha256(pdf), 'hex')
        FROM elcohe_public_normative_archive
        WHERE source_url=%s AND sha256=%s
    """, (url, digest))

    if cur.fetchone() != (len(data), digest):
        raise ValueError("Stored PDF integrity mismatch")

    cur.execute("DROP TABLE elcohe_archive_chunks")


def seed_archive(url, data, expected_sha, number, article, *, apply=False, preserve_unresolved=False, instrument_type="law"):
    from public_legislative_sources_165 import extract_law, KNOWN_LAWS, GAZETTE_LAWS, ALTERNATE_LAWS
    from public_normative_bridge_165 import PUBLIC_EDITIONS, extract_public_articles
    from public_legislative_sources_165 import JCE_REGULATION, extract_regulation_articles
    if instrument_type == 'law':
        bound = url in {KNOWN_LAWS.get(number), GAZETTE_LAWS.get(number), *ALTERNATE_LAWS.get(number, ())}
    elif instrument_type == 'code':
        bound = number in PUBLIC_EDITIONS and url == PUBLIC_EDITIONS[number][1]
    elif instrument_type == 'regulation':
        bound = number == '4-23' and url == JCE_REGULATION
    else:
        bound = False
    if not eligible(url) or not bound:
        raise ValueError('URL/instrument not curated')
    if not data.startswith(b'%PDF-') or len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError('PDF or SHA mismatch')
    if instrument_type == 'code':
        pinned = PUBLIC_EDITIONS[number][2]
        if pinned and pinned != expected_sha:
            raise ValueError('Pinned edition mismatch')
        candidates = extract_public_articles(data, number, [article])
    elif instrument_type == 'regulation':
        candidates = extract_regulation_articles(data, [article])
    else:
        candidates = extract_law(data, url, number, article)
    if not candidates and preserve_unresolved:
        from normative_engine_165 import extract_pages
        if not extract_pages(data):
            raise ValueError("Empty PDF")
    elif not candidates:
        raise ValueError('No delimited article candidate; manual documentary processing required')
    if apply:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET LOCAL statement_timeout = 60000')
            cur.execute('SELECT pg_advisory_xact_lock(165834)')
            cur.execute(SCHEMA)
            cur.execute("SELECT 1 FROM elcohe_public_normative_archive WHERE source_url=%s AND sha256=%s", (url, expected_sha))
            duplicate = cur.fetchone() is not None
            if not duplicate:
                cur.execute('SELECT COALESCE(sum(octet_length(pdf)),0) FROM elcohe_public_normative_archive')
                if cur.fetchone()[0] + len(data) > 100 * 1024 * 1024:
                    raise ValueError('Archive budget exceeded (100 MiB)')
                _insert_archive_chunks(cur, url, expected_sha, data)
    return {'status': ('ARCHIVE_ALREADY_PRESENT' if duplicate else 'ARCHIVE_SEEDED') if apply else 'PREVIEW', 'sha256': expected_sha, 'bytes': len(data), 'article_candidates': len(candidates), 'documentary_status': 'ARTICLE_CANDIDATE' if candidates else 'DOCUMENT_PENDING_REVIEW', 'review_required': True, 'official_source_verified': False, 'vigency_verified': False}


# OCR is an operator-supplied derivative, never an official transcription.
OCR_SCHEMA = '''CREATE TABLE IF NOT EXISTS elcohe_public_normative_ocr (
 source_url TEXT NOT NULL, sha256 TEXT NOT NULL, payload TEXT NOT NULL,
 payload_sha256 TEXT NOT NULL, PRIMARY KEY(source_url, sha256),
 FOREIGN KEY(source_url, sha256) REFERENCES elcohe_public_normative_archive(source_url, sha256),
 CHECK(octet_length(payload) <= 8388608)
)'''
OCR_LIMIT = 8 * 1024 * 1024


def validate_ocr(data, record):
    import json
    from normative_engine_165 import extract_pages
    digest = hashlib.sha256(data).hexdigest()
    original = extract_pages(data)
    if not original or record.get('sha256') != digest:
        raise ValueError('OCR/PDF mismatch')
    pages = record.get('pages')
    if not isinstance(pages, dict) or set(pages) != {str(p['page']) for p in original}:
        raise ValueError('Incomplete OCR coverage')
    clean = []
    for p in original:
        n = p['page']; item = pages[str(n)]
        if not isinstance(item, dict) or item.get('page') != n or not isinstance(item.get('text'), str):
            raise ValueError('Invalid OCR page')
        text = p['text'] if p['text'].strip() else item['text']
        if '\x00' in text or len(text) > 100000:
            raise ValueError('Invalid page text')
        clean.append({'page': n, 'text': text, 'extraction_method': 'DIRECT_TEXT' if p['text'].strip() else 'OCR_OPERATOR_SUPPLIED'})
    payload = json.dumps(clean, ensure_ascii=False, separators=(',', ':'))
    if len(payload.encode()) > OCR_LIMIT:
        raise ValueError('OCR payload too large')
    return payload


def seed_ocr(url, data, record, *, apply=False):
    if not eligible(url):
        raise ValueError('URL not curated')
    payload = validate_ocr(data, record)
    digest = hashlib.sha256(data).hexdigest()
    payload_sha = hashlib.sha256(payload.encode()).hexdigest()
    if apply:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET LOCAL statement_timeout = 5000')
            cur.execute('SELECT pg_advisory_xact_lock(165834)')
            cur.execute("SELECT 1 FROM elcohe_public_normative_archive WHERE source_url=%s AND sha256=%s AND octet_length(pdf)=%s AND encode(sha256(pdf), 'hex')=%s", (url,digest,len(data),digest))
            if cur.fetchone() is None:
                raise ValueError('Original PDF must be archived first')
            cur.execute(OCR_SCHEMA)
            cur.execute('SELECT payload_sha256 FROM elcohe_public_normative_ocr WHERE source_url=%s AND sha256=%s', (url,digest))
            existing = cur.fetchone()
            if existing and existing[0] != payload_sha:
                raise ValueError('Different OCR already stored; explicit review required')
            if not existing:
                cur.execute('SELECT COALESCE(sum(octet_length(payload)),0) FROM elcohe_public_normative_ocr')
                if cur.fetchone()[0] + len(payload.encode()) > 32 * 1024 * 1024:
                    raise ValueError('OCR archive budget exceeded')
                cur.execute('INSERT INTO elcohe_public_normative_ocr(source_url,sha256,payload,payload_sha256) VALUES (%s,%s,%s,%s)', (url,digest,payload,payload_sha))
    return {'status': 'OCR_ALREADY_PRESENT' if apply and existing else 'OCR_STORED' if apply else 'PREVIEW', 'sha256': digest, 'review_required': True, 'official_source_verified': False, 'vigency_verified': False}


def decode_persistent_pages(payload, payload_sha):
    """Validate stored pages without reparsing the original PDF."""
    import json
    from normative_engine_165 import MAX_PAGES

    if not isinstance(payload, str):
        return None

    encoded = payload.encode()

    if len(encoded) > OCR_LIMIT:
        return None

    if hashlib.sha256(encoded).hexdigest() != payload_sha:
        return None

    try:
        pages = json.loads(payload)
    except (ValueError, TypeError):
        return None

    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES:
        return None

    for number, page in enumerate(pages, 1):
        if not isinstance(page, dict):
            return None

        if set(page) != {"page", "text", "extraction_method"}:
            return None

        if type(page["page"]) is not int or page["page"] != number:
            return None

        text = page["text"]

        if not isinstance(text, str) or "\x00" in text or len(text) > 100000:
            return None

        if page["extraction_method"] not in {
            "DIRECT_TEXT", "OCR_OPERATOR_SUPPLIED"
        }:
            return None

    return pages


def read_ocr(url, data, diagnostics):
    import json
    if os.getenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE') != '1' or not eligible(url):
        return None
    try:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET LOCAL statement_timeout = 3000')
            cur.execute('SELECT payload,payload_sha256 FROM elcohe_public_normative_ocr WHERE source_url=%s AND sha256=%s AND octet_length(payload)<=%s', (url,hashlib.sha256(data).hexdigest(),OCR_LIMIT))
            row = cur.fetchone()
        if row:
            pages = decode_persistent_pages(row[0], row[1])
            if pages is not None:
                diagnostics.append({'status': 'PUBLIC_ARCHIVE_OCR_HIT'})
                return pages
        diagnostics.append({'status': 'PUBLIC_ARCHIVE_OCR_MISS_OR_INVALID'})
    except Exception as exc:
        diagnostics.append({'status': 'PUBLIC_ARCHIVE_OCR_UNAVAILABLE', 'error_type': type(exc).__name__})
    return None


async def recover_archived_articles(url, extract, diagnostics):
    """Shared archive-first path for curated codes and regulations."""
    import asyncio
    data = await asyncio.to_thread(read_archive, url, diagnostics)
    if data is None:
        return []
    pages = await asyncio.to_thread(read_ocr, url, data, diagnostics)
    if pages is not None:
        items = await asyncio.to_thread(extract, data, pages=pages)

        # Preserve the historical read_ocr adapter contract.
        # Actual persisted records require explicit metadata.
        methods = {
            p["page"]: p.get("extraction_method", "OCR_OPERATOR_SUPPLIED")
            for p in pages
        }

        for item in items:
            start = item.get("start_page")
            end = item.get("end_page")

            if type(start) is int and type(end) is int and 1 <= start <= end <= len(pages):
                observed = {
                    methods.get(n, "PERSISTENT_PAGES")
                    for n in range(start, end + 1)
                }

                if "OCR_OPERATOR_SUPPLIED" in observed:
                    item["extraction_method"] = "OCR_OPERATOR_SUPPLIED"
                elif observed == {"DIRECT_TEXT"}:
                    item["extraction_method"] = "DIRECT_TEXT"
                else:
                    item["extraction_method"] = "PERSISTENT_PAGES"
            else:
                item["extraction_method"] = "PERSISTENT_PAGES"

        diagnostics.append({"status": "PERSISTENT_PAGES_REUSED"})
    else:
        items = await asyncio.to_thread(extract, data)
    for item in items:
        item.update(review_required=True, official_source_verified=False,
                    article_verified=False, public_bytes_matched=False, vigency_verified=False)
        item['notice'] = 'Archivo aportado por operador; procedencia institucional, fidelidad y vigencia pendientes de cotejo.'
    if items:
        diagnostics.append({'status': 'ARCHIVED_ARTICLE_CANDIDATES', 'count': len(items)})
    return items


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument('--capacity', action='store_true')
    parser.add_argument('--url')
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--law', help='Law number, code identity or regulation number')
    parser.add_argument('--instrument-type', choices=['law','code','regulation'], default='law')
    parser.add_argument('--article')
    parser.add_argument('--preserve-unresolved', action='store_true', help='Operator-reviewed curated PDF; no article certification')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--ocr-json', type=Path, help='Attach reviewed OCR checkpoint to previously archived PDF')
    args = parser.parse_args()
    if args.capacity:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT pg_database_size(current_database())')
            print(json.dumps({'database_bytes': cur.fetchone()[0], 'archive_budget_bytes': 100*1024*1024, 'provider_free_capacity_verified': False}))
    else:
        if not all((args.url,args.pdf,args.sha256)) or (not args.ocr_json and not all((args.law,args.article))):
            parser.error('Supply URL, PDF, SHA256, law and article')
        with args.pdf.open('rb') as stream:
            data = stream.read(MAX_BYTES+1)
        if args.ocr_json:
            if hashlib.sha256(data).hexdigest() != args.sha256:
                raise ValueError('PDF SHA mismatch')
            with args.ocr_json.open('rb') as stream:
                raw = stream.read(OCR_LIMIT + 1)
            if len(raw) > OCR_LIMIT:
                raise ValueError('OCR checkpoint too large')
            print(json.dumps(seed_ocr(args.url, data, json.loads(raw), apply=args.apply)))
        else:
            print(json.dumps(seed_archive(args.url,data,args.sha256,args.law,args.article,apply=args.apply, preserve_unresolved=args.preserve_unresolved, instrument_type=args.instrument_type)))
