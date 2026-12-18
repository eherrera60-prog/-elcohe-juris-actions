from unittest.mock import MagicMock

import normative_registry_165 as registry


ADMIN = {"sub": "admin-test", "role": "admin"}


def connection():
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value

    cursor.fetchall.side_effect = [
        [(19, "ley", "834", 1)],
        [(1, "Texto documental de prueba.")]
    ]

    cursor.fetchone.return_value = None

    return conn, cursor


def statements(cursor):
    return [
        " ".join(call.args[0].split())
        for call in cursor.execute.call_args_list
    ]


def test_processed_empty_index_is_not_retried(monkeypatch):
    conn, cursor = connection()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        lambda *args: []
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    sql = statements(cursor)

    assert "elcohe_normative_article_index a" not in sql[0]
    assert "elcohe_normative_article_index a" not in sql[2]
    assert "parser_revision=2" in sql[0]
    assert "parser_revision=2" in sql[2]


def test_empty_reconstruction_preserves_existing_index(monkeypatch):
    conn, cursor = connection()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        lambda *args: []
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    sql = statements(cursor)

    assert not any(
        query.startswith("DELETE FROM")
        for query in sql
    )

    assert any(
        query.startswith(
            "INSERT INTO elcohe_normative_index_state"
        )
        for query in sql
    )


def test_successful_reconstruction_records_state(monkeypatch):
    conn, cursor = connection()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        lambda *args: [{
            "article": "1",
            "start_page": 1,
            "end_page": 1,
            "text": "Articulo 1. Texto sintetico."
        }]
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    sql = statements(cursor)

    assert any(
        query.startswith(
            "INSERT INTO elcohe_normative_article_index"
        )
        for query in sql
    )

    assert any(
        query.startswith(
            "INSERT INTO elcohe_normative_index_state"
        )
        for query in sql
    )


def test_completed_nonempty_index_is_preserved(monkeypatch):
    conn, cursor = connection()
    cursor.fetchone.return_value = (1,)

    builder = MagicMock()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        builder
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    builder.assert_not_called()

    assert not any(
        query.startswith("DELETE FROM")
        for query in statements(cursor)
    )


def test_incomplete_pages_preserve_index_and_record_attempt(monkeypatch):
    conn, cursor = connection()

    cursor.fetchall.side_effect = [
        [(19, "ley", "834", 2)],
        [(1, "Pagina incompleta.")]
    ]

    builder = MagicMock()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        builder
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    builder.assert_not_called()

    sql = statements(cursor)

    assert not any(
        query.startswith("DELETE FROM")
        for query in sql
    )

    assert any(
        query.startswith(
            "INSERT INTO elcohe_normative_index_state"
        )
        for query in sql
    )


def test_processed_empty_version_is_preserved(monkeypatch):
    conn, cursor = connection()
    cursor.fetchone.return_value = (1,)

    builder = MagicMock()

    monkeypatch.setattr(
        registry,
        "build_normative_article_index",
        builder
    )

    registry.ensure_normative_article_index(conn, ADMIN)

    builder.assert_not_called()

    assert not any(
        query.startswith(("DELETE FROM", "INSERT INTO"))
        for query in statements(cursor)
    )
