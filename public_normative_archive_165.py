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
    return allowed_source(url) and url in {*KNOWN_LAWS.values(), *GAZETTE_LAWS.values(), JCE_REGULATION,
                                            *(u for urls in ALTERNATE_LAWS.values() for u in urls)}


def read_archive(url, diagnostics):
    if os.getenv('ELCOHE_PUBLIC_NORMATIVE_ARCHIVE') != '1' or not eligible(url):
        return None
    try:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET LOCAL statement_timeout = 3000')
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


def seed_archive(url, data, expected_sha, number, article, *, apply=False):
    from public_legislative_sources_165 import extract_law, KNOWN_LAWS, GAZETTE_LAWS, ALTERNATE_LAWS
    if not eligible(url) or url not in {KNOWN_LAWS.get(number), GAZETTE_LAWS.get(number), *ALTERNATE_LAWS.get(number, ())}:
        raise ValueError('URL/instrument not curated')
    if not data.startswith(b'%PDF-') or len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError('PDF or SHA mismatch')
    candidates = extract_law(data, url, number, article)
    if not candidates:
        raise ValueError('No delimited article candidate; manual documentary processing required')
    if apply:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET LOCAL statement_timeout = 5000')
            cur.execute(SCHEMA)
            cur.execute('SELECT pg_advisory_xact_lock(165834)')
            cur.execute('SELECT COALESCE(sum(octet_length(pdf)),0) FROM elcohe_public_normative_archive')
            if cur.fetchone()[0] + len(data) > 100 * 1024 * 1024:
                raise ValueError('Archive budget exceeded (100 MiB)')
            cur.execute('INSERT INTO elcohe_public_normative_archive(source_url,sha256,pdf) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING', (url, expected_sha, data))
    return {'status': 'ARCHIVE_SEEDED' if apply else 'PREVIEW', 'sha256': expected_sha, 'bytes': len(data), 'article_candidates': len(candidates), 'review_required': True, 'official_source_verified': False, 'vigency_verified': False}


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument('--capacity', action='store_true')
    parser.add_argument('--url')
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--law')
    parser.add_argument('--article')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.capacity:
        with connect_db() as conn, conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT pg_database_size(current_database())')
            print(json.dumps({'database_bytes': cur.fetchone()[0], 'archive_budget_bytes': 100*1024*1024, 'provider_free_capacity_verified': False}))
    else:
        if not all((args.url,args.pdf,args.sha256,args.law,args.article)):
            parser.error('Supply URL, PDF, SHA256, law and article')
        with args.pdf.open('rb') as stream:
            data = stream.read(MAX_BYTES+1)
        print(json.dumps(seed_archive(args.url,data,args.sha256,args.law,args.article,apply=args.apply)))
