import asyncio
from unittest.mock import AsyncMock, patch
import juris_164 as j


def test_archive_budget_exhausted_does_not_start_request():
    async def run():
        token = j._scj_archive_deadline.set(asyncio.get_running_loop().time())
        try:
            with patch.object(j, '_search_scj_official_archive', new=AsyncMock()) as archive:
                result = await j._bounded_scj_archive('test', None, None)
                archive.assert_not_awaited()
                assert result['status'] == 'TIMEOUT'
                assert result['results'] == []
        finally:
            j._scj_archive_deadline.reset(token)
    asyncio.run(run())


def test_archive_timeout_is_explicit():
    with patch.object(j, '_search_scj_official_archive', new=AsyncMock(side_effect=asyncio.TimeoutError)):
        result = asyncio.run(j._bounded_scj_archive('test', None, None))
    assert result['status'] == 'TIMEOUT'
    assert not result['search_executed']


def test_primary_budget_restored_after_failure():
    async def run():
        with patch.object(j, '_search_scj_single_query', new=AsyncMock(side_effect=asyncio.TimeoutError)):
            try:
                await j._scj_primary_with_budget('test', None, None, None, None, 1, 1)
            except asyncio.TimeoutError:
                pass
        assert j._scj_archive_deadline.get() is None
    asyncio.run(run())
