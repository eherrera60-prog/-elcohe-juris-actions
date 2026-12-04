
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
import subprocess

import psycopg
import pytest
from fastapi import HTTPException

import normative_registry_165 as r


PG = Path("/usr/lib/postgresql/18/bin")

MOTIVE = (
    "Motivación jurídica sintética para comprobar "
    "la concurrencia y la integridad transaccional."
)

ADMIN = {"sub": "admin-test", "role": "admin"}

REVIEWER = {
    "sub": "reviewer-test",
    "role": "user",
    "knowledge_read_restricted": True
}


@pytest.fixture
def database(tmp_path, monkeypatch):
    if not (PG / "initdb").exists():
        pytest.skip("PostgreSQL 18 local no disponible")

    data = tmp_path / "data"
    socket = tmp_path / "socket"
    socket.mkdir(mode=0o700)

    subprocess.run([
        str(PG / "initdb"),
        "-D", str(data),
        "-A", "trust",
        "--no-locale", "-E", "UTF8"
    ], check=True, capture_output=True)

    subprocess.run([
        str(PG / "pg_ctl"),
        "-D", str(data),
        "-l", str(tmp_path / "postgres.log"),
        "-o",
        f"-k {socket} -p 55432 -c listen_addresses=''",
        "-w", "start"
    ], check=True, capture_output=True)

    def connect():
        return psycopg.connect(
            host=str(socket),
            port=55432,
            dbname="postgres",
            sslmode="disable",
            options="-c statement_timeout=15000"
        )

    try:
        monkeypatch.setattr(r, "connect_db", connect)

        monkeypatch.setenv(
            "ELCOHE_NORMATIVE_REVIEWER_SUBJECTS",
            "reviewer-test,reviewer-test-2"
        )

        with connect() as conn:
            r.init_schema(conn)

            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO elcohe_normative_documents
                    (instrument_type,instrument_number,
                     title,visibility)
                    VALUES ('LEY','TEST-1',
                            'Instrumento sintético','ADMIN')
                    RETURNING id
                """)

                doc = cur.fetchone()[0]

                cur.execute("""
                    INSERT INTO elcohe_normative_versions
                    (document_id,version,sha256,original_pdf,
                     source_url,source_type,page_count)
                    VALUES (%s,1,%s,%s,%s,%s,1)
                    RETURNING id
                """, (
                    doc, "a"*64, b"synthetic",
                    "https://poderjudicial.gob.do/",
                    "ADMINISTRATOR_SUPPLIED"
                ))

                version = cur.fetchone()[0]

                cur.execute("""
                    INSERT INTO
                    elcohe_normative_validation_evidence
                    (version_id,evidence_type,article,
                     source_url,source_sha256,source_page,
                     evidence_text,justification,actor)
                    VALUES (%s,'INSTRUMENT_IDENTITY','14',
                            %s,%s,1,%s,%s,%s)
                    RETURNING id
                """, (
                    version,
                    "https://poderjudicial.gob.do/",
                    "a"*64, MOTIVE, MOTIVE, ADMIN["sub"]
                ))

                evidence = cur.fetchone()[0]

                cur.execute("""
                    INSERT INTO
                    elcohe_normative_validation_verifications
                    (evidence_id,verifier,justification)
                    VALUES (%s,%s,%s)
                """, (
                    evidence, REVIEWER["sub"], MOTIVE
                ))

                cur.execute("""
                    INSERT INTO elcohe_normative_legal_decisions
                    (version_id,article,dimension,conclusion,
                     reference_date,motivation,research_scope,
                     author)
                    VALUES (%s,'14','INSTRUMENT_IDENTITY',
                            'SUPPORTED','2026-12-04',%s,%s,%s)
                    RETURNING id
                """, (
                    version, MOTIVE, MOTIVE, ADMIN["sub"]
                ))

                decision = cur.fetchone()[0]

                cur.execute("""
                    INSERT INTO elcohe_normative_decision_evidence
                    (decision_id,evidence_id)
                    VALUES (%s,%s)
                """, (decision,evidence))

        yield connect, version, evidence, decision

    finally:
        subprocess.run([
            str(PG / "pg_ctl"),
            "-D", str(data),
            "-m", "fast", "-w", "stop"
        ], check=True, capture_output=True)


def concurrent(first, second):
    barrier = Barrier(2, timeout=10)

    def execute(operation):
        barrier.wait()
        try:
            return operation()["status"]
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(execute, first)
        b = pool.submit(execute, second)
        return a.result(timeout=40), b.result(timeout=40)


def test_concurrent_independent_review(database):
    connect, version, evidence, decision = database

    second_reviewer = {
        **REVIEWER,
        "sub": "reviewer-test-2"
    }

    results = concurrent(
        lambda: r.control_legal_decision(
            decision,"verify",MOTIVE,REVIEWER
        ),
        lambda: r.control_legal_decision(
            decision,"verify",MOTIVE,second_reviewer
        )
    )

    assert results.count(
        "LEGAL_DECISION_INDEPENDENTLY_REVIEWED"
    ) == 1

    assert results.count(409) == 1

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*)
                FROM elcohe_normative_decision_reviews
                WHERE decision_id=%s
            """, (decision,))

            assert cur.fetchone()[0] == 1


def test_concurrent_decision_revocation(database):
    _, version, evidence, decision = database

    results = concurrent(
        lambda: r.control_legal_decision(
            decision,"verify",MOTIVE,REVIEWER
        ),
        lambda: r.control_legal_decision(
            decision,"revoke",MOTIVE,ADMIN
        )
    )

    assert "LEGAL_DECISION_REVOKED" in results

    assert r.read_legal_decision_context(
        version,"14"
    ) == []


def test_concurrent_evidence_revocation(database):
    _, version, evidence, decision = database

    results = concurrent(
        lambda: r.control_legal_decision(
            decision,"verify",MOTIVE,REVIEWER
        ),
        lambda: r.control_normative_validation_evidence(
            evidence,"revoke",MOTIVE,ADMIN
        )
    )

    assert "EVIDENCE_REVOKED" in results

    assert r.read_legal_decision_context(
        version,"14"
    ) == []
