
import pytest

from fastapi import HTTPException
from portal_normative_165 import parse_package


def package(csrf="test", extra=None):
    fields = [
        ("csrf", csrf.encode()),
        ("pdf", b"%PDF-1.4\nTEST"),
        ("evidence", b'{"pages":[]}'),
        ("kind", b"ley"),
        ("number", b"2-23"),
        ("title", b"Ley de casacion"),
        ("source_url", b""),
        ("visibility", b"ADMIN"),
    ]

    if extra:
        fields.append(extra)

    body = b""

    for name, value in fields:
        body += (
            b"--ELCOHE\r\n"
            + b'Content-Disposition: form-data; name="'
            + name.encode()
            + b'"\r\n\r\n'
            + value
            + b"\r\n"
        )

    body += b"--ELCOHE--\r\n"

    return "multipart/form-data; boundary=ELCOHE", body


def test_package_parser():
    content_type, body = package()
    pdf, evidence, metadata = parse_package(
        content_type, body, "test"
    )

    assert pdf.startswith(b"%PDF")
    assert evidence == {"pages": []}
    assert metadata["number"] == "2-23"


def test_invalid_csrf():
    content_type, body = package()

    with pytest.raises(HTTPException) as error:
        parse_package(content_type, body, "different")

    assert error.value.status_code == 403


def test_duplicate_field():
    content_type, body = package(
        extra=("number", b"3-23")
    )

    with pytest.raises(HTTPException):
        parse_package(content_type, body, "test")


def test_unexpected_field():
    content_type, body = package(
        extra=("unexpected", b"test")
    )

    with pytest.raises(HTTPException):
        parse_package(content_type, body, "test")


def test_invalid_content_type():
    with pytest.raises(HTTPException) as error:
        parse_package("text/plain", b"test", "test")

    assert error.value.status_code == 415
