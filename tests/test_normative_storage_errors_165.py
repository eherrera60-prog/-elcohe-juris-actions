
import ast
import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException


def storage_block():
    tree = ast.parse(
        Path("normative_import_mcp_165.py").read_text()
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            if any(
                isinstance(n, ast.Attribute)
                and n.attr == "store_normative_document"
                for n in ast.walk(node)
            ):
                return node
    raise AssertionError("Storage exception block missing")


@pytest.mark.parametrize(
    "error,expected",
    [
        (HTTPException(409), "STORAGE_CONFLICT"),
        (HTTPException(422), "STORAGE_REJECTED"),
        (RuntimeError("private information"), "STORAGE_FAILED"),
    ]
)
def test_storage_error_response(error, expected):
    from types import SimpleNamespace

    async def fail(*args):
        raise error

    node = storage_block()

    function = ast.parse(
        "async def execute(): pass"
    ).body[0]

    function.body = [
        node,
        ast.Return(value=ast.Name(id="stored", ctx=ast.Load()))
    ]

    module = ast.fix_missing_locations(
        ast.Module(body=[function], type_ignores=[])
    )

    scope = {
        "run_in_threadpool": fail,
        "registry": SimpleNamespace(
            store_normative_document=None
        ),
        "HTTPException": HTTPException,
        "pdf": b"",
        "evidence": {},
        "instrument_type": "ley",
        "instrument_number": "5038",
        "title": "Condominios",
        "source_url": "",
        "visibility": "GENERAL",
        "actor": {},
        "response": {}
    }

    exec(compile(module, "<storage_test>", "exec"), scope)
    result = asyncio.run(scope["execute"]())

    assert result["status"] == expected
    assert result["document_stored"] is False
    assert result["storage_outcome"] == "UNCONFIRMED"
    assert "private information" not in str(result)
