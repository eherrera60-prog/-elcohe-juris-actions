
import asyncio
from unittest.mock import patch, MagicMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

import auth_access as auth
import knowledge_registry_165 as knowledge


SUBJECT = "trusted-test-client@clients"


def request():
    return Request({
        "type": "http",
        "method": "POST",
        "scheme": "https",
        "path": "/mcp",
        "headers": [],
        "query_string": b"",
        "server": ("testserver", 443),
    })


def authenticate(status, readers):
    with patch.dict("os.environ", {
        "ELCOHE_BOOTSTRAP_ADMIN_SUBJECTS": "auth0|admin",
        "ELCOHE_KNOWLEDGE_READER_SUBJECTS": readers,
    }), patch.object(
        auth, "decode_access_token",
        return_value={
            "sub": SUBJECT,
            "permissions": [auth.REQUIRED_PERMISSION],
        },
    ), patch.object(
        auth, "get_authorized_user",
        return_value=(
            {"subject": SUBJECT, "status": status}
            if status else None
        ),
    ):
        return asyncio.run(
            auth.require_active_user(request(), token="test")
        )


def test_trusted_reader_remains_non_admin():
    actor = authenticate("ACTIVE", SUBJECT)
    assert actor["role"] == "user"
    assert actor["knowledge_read_restricted"] is True

    with pytest.raises(HTTPException) as exc:
        auth.require_admin(actor)

    assert exc.value.status_code == 403


@pytest.mark.parametrize("readers", ["", "another@clients"])
def test_ordinary_user_has_no_restricted_access(readers):
    actor = authenticate("ACTIVE", readers)
    assert actor["knowledge_read_restricted"] is False


@pytest.mark.parametrize("status", ["SUSPENDED", "REVOKED", None])
def test_reader_cannot_bypass_individual_authorization(status):
    with pytest.raises(HTTPException) as exc:
        authenticate(status, SUBJECT)

    assert exc.value.status_code == 403


@pytest.mark.parametrize("actor,allowed", [
    ({"role": "admin", "sub": "admin"}, True),
    ({
        "role": "user",
        "sub": SUBJECT,
        "knowledge_read_restricted": True
    }, True),
    ({"role": "user", "sub": SUBJECT}, False),
    ({
        "role": "user",
        "sub": SUBJECT,
        "knowledge_read_restricted": False
    }, False),
    ({
        "role": "user",
        "sub": SUBJECT,
        "knowledge_read_restricted": "true"
    }, False),
])
def test_document_access_filter(actor, allowed):
    connection = MagicMock()
    cursor = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value.__enter__.return_value = cursor
    cursor.description = []
    cursor.fetchall.return_value = []

    with patch.object(
        knowledge, "connect_db", return_value=connection
    ):
        knowledge.search_knowledge("novación", actor, 6)

    queries = [
        call.args for call in cursor.execute.call_args_list
        if "d.visibility='GENERAL'" in str(call.args[0])
    ]

    assert len(queries) == 1
    assert queries[0][1][-2] is allowed


def test_reader_cannot_reindex():
    actor = authenticate("ACTIVE", SUBJECT)

    with patch.object(knowledge, "connect_db") as db:
        with pytest.raises(HTTPException) as exc:
            knowledge.rebuild_knowledge_index(actor)

        assert exc.value.status_code == 403
        db.assert_not_called()
