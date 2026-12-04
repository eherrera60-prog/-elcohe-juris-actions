
from pathlib import Path
import subprocess

import psycopg
import pytest
import normative_registry_165 as r


ADMIN = {"sub":"admin-test","role":"admin"}
USER = {"sub":"user-test","role":"user"}

PG = Path("/usr/lib/postgresql/18/bin")


def synthetic_pages():
    return [
        {
            "page":1,
            "text":"Ley núm. 999-26\n"
                   "Artículo 1. Objeto de la regulación.\n"
                   "Artículo 2. Disposición especial."
        },
        {
            "page":2,
            "text":"El plazo extraordinario de casación "
                   "se computará en días hábiles.\n"
                   "Artículo 3. Disposición final."
        }
    ]


def test_article_continuity():
    items = r.build_normative_article_index(
        synthetic_pages(),"ley","999-26"
    )

    article = next(
        item for item in items
        if item["article"] == "2"
    )

    assert article["start_page"] == 1
    assert article["end_page"] == 2
    assert "casación" in article["text"]


def test_ambiguous_article_excluded():
    pages = [{
        "page":1,
        "text":"Ley núm. 999-26\n"
               "Artículo 1. Primera disposición.\n"
               "Artículo 1. Segunda disposición."
    }]

    assert r.build_normative_article_index(
        pages,"ley","999-26"
    ) == []


@pytest.fixture
def database(tmp_path,monkeypatch):
    if not (PG/"initdb").exists():
        pytest.skip("PostgreSQL 18 no disponible")

    data = tmp_path/"data"
    socket = tmp_path/"socket"
    socket.mkdir(mode=0o700)

    subprocess.run([
        str(PG/"initdb"),
        "-D",str(data),
        "-A","trust",
        "--no-locale","-E","UTF8"
    ],check=True,capture_output=True)

    subprocess.run([
        str(PG/"pg_ctl"),
        "-D",str(data),
        "-l",str(tmp_path/"postgres.log"),
        "-o",f"-k {socket} -p 55432 -c listen_addresses=''",
        "-w","start"
    ],check=True,capture_output=True)

    def connect():
        return psycopg.connect(
            host=str(socket),
            port=55432,
            dbname="postgres",
            sslmode="disable"
        )

    try:
        monkeypatch.setattr(r,"connect_db",connect)

        with connect() as conn:
            r.init_schema(conn)

            with conn.cursor() as cur:
                for number,visibility,sha in [
                    ("999-26","GENERAL","a"*64),
                    ("998-26","ADMIN","b"*64)
                ]:
                    cur.execute("""
                        INSERT INTO elcohe_normative_documents
                        (instrument_type,instrument_number,
                         title,visibility)
                        VALUES ('ley',%s,%s,%s)
                        RETURNING id
                    """,(
                        number,
                        "Instrumento sintético",
                        visibility
                    ))

                    doc = cur.fetchone()[0]

                    cur.execute("""
                        INSERT INTO elcohe_normative_versions
                        (document_id,version,sha256,
                         original_pdf,source_url,
                         source_type,page_count)
                        VALUES (%s,1,%s,%s,%s,%s,2)
                        RETURNING id
                    """,(
                        doc,sha,b"synthetic",
                        "https://poderjudicial.gob.do/",
                        "ADMINISTRATOR_SUPPLIED"
                    ))

                    version = cur.fetchone()[0]

                    for page in synthetic_pages():
                        value = page["text"].replace(
                            "999-26",number
                        )

                        cur.execute("""
                            INSERT INTO elcohe_normative_pages
                            (version_id,page,raw_text,
                             prepared_text,extraction_method)
                            VALUES (%s,%s,%s,%s,'DIRECT_TEXT')
                        """,(
                            version,page["page"],value,value
                        ))

        yield connect

    finally:
        subprocess.run([
            str(PG/"pg_ctl"),
            "-D",str(data),
            "-m","fast","-w","stop"
        ],check=True,capture_output=True)


def test_real_postgresql_search(database):
    results = r.search_normative_articles(
        "Plazo extraordinario de casación",USER
    )

    assert results
    assert "Artículo 2" in results[0]["text"]
    assert "casación" in results[0]["text"]

    assert all(
        row["instrument_number"] == "999-26"
        for row in results
    )

    admin_results = r.search_normative_articles(
        "Plazo extraordinario de casación",ADMIN
    )

    assert {
        row["instrument_number"]
        for row in admin_results
    } == {"999-26","998-26"}

    filtered = r.search_normative_articles(
        "Plazo de casación en la Ley 999-26",ADMIN
    )

    assert filtered
    assert all(
        row["instrument_number"] == "999-26"
        for row in filtered
    )

    with database() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*)
                FROM elcohe_normative_article_index
            """)
            before = cur.fetchone()[0]

    r.search_normative_articles("Casación",ADMIN)

    with database() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*)
                FROM elcohe_normative_article_index
            """)
            assert cur.fetchone()[0] == before
