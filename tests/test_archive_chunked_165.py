import hashlib
from unittest.mock import MagicMock

import pytest
import public_normative_archive_165 as a


def test_chunked_archive_integrity():
    data = b'%PDF-' + b'x' * (600 * 1024)
    digest = hashlib.sha256(data).hexdigest()

    cur = MagicMock()
    cur.fetchone.side_effect = [
        (3, len(data)),
        (len(data), digest),
    ]

    a._insert_archive_chunks(cur, 'test', digest, data)

    copy = cur.copy.return_value.__enter__.return_value
    rows = [c.args[0] for c in copy.write_row.call_args_list]

    assert len(rows) == 3
    assert all(len(part) <= a.ARCHIVE_CHUNK_SIZE
               for _, part in rows)
    assert b''.join(part for _, part in rows) == data


def test_chunked_archive_rejects_incomplete_transfer():
    data = b'%PDF-fixture'
    digest = hashlib.sha256(data).hexdigest()

    cur = MagicMock()
    cur.fetchone.return_value = (1, len(data)-1)

    with pytest.raises(ValueError, match="Incomplete"):
        a._insert_archive_chunks(cur, 'test', digest, data)


def test_chunked_archive_rejects_stored_corruption():
    data = b'%PDF-fixture'
    digest = hashlib.sha256(data).hexdigest()

    cur = MagicMock()
    cur.fetchone.side_effect = [
        (1, len(data)),
        (len(data), 'incorrect'),
    ]

    with pytest.raises(ValueError, match="integrity"):
        a._insert_archive_chunks(cur, 'test', digest, data)


def test_chunked_archive_rejects_wrong_input_sha():
    cur = MagicMock()

    with pytest.raises(ValueError, match="SHA"):
        a._insert_archive_chunks(
            cur, 'test', 'incorrect', b'%PDF-fixture'
        )

    cur.execute.assert_not_called()
