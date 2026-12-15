import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import juris_164 as j


def fake_app():
    return patch.dict(sys.modules, {'app': SimpleNamespace(
        allowed_host=lambda _: True, validate_official_url=lambda _: None,
        canonical_scj_identifier=lambda _: None)})


def test_archive_overlaps_primary_and_is_reused():
    async def run():
        started = asyncio.Event()
        async def archive(*args):
            started.set()
            return {'status': 'CANDIDATES_FOUND', 'search_url': j.SCJ_ARCHIVE_SEARCH_URL,
                    'search_executed': True, 'results': [{'decision_number': '16'}]}
        async def primary(*args):
            await asyncio.wait_for(started.wait(), 2)
            first = await j._bounded_scj_archive(args[0], None, None)
            assert first['status'] == 'CANDIDATES_FOUND'
            raise asyncio.TimeoutError
        mock = AsyncMock(side_effect=archive)
        with fake_app(), patch.object(j, '_search_scj_official_archive', mock), patch.object(j, '_search_scj_single_query', primary):
            result = await j.search_scj_candidates('consulta')
        assert result['status'] == 'CANDIDATES_FOUND'
        assert result['primary_search']['status'] == 'TIMEOUT'
        mock.assert_awaited_once()
        assert j._scj_shared_archive.get() is None
    asyncio.run(run())


def test_fast_primary_avoids_archive():
    primary = AsyncMock(return_value={'status': 'CANDIDATES_FOUND', 'results': [{'decision_number': '16'}]})
    archive = AsyncMock()
    with fake_app(), patch.object(j, '_search_scj_single_query', primary), patch.object(j, '_search_scj_official_archive', archive):
        result = asyncio.run(j.search_scj_candidates('consulta'))
    assert result['results']
    archive.assert_not_awaited()


def test_filtered_search_does_not_speculate():
    async def primary(*args):
        await asyncio.sleep(.15)
        return {'status': 'CANDIDATES_FOUND', 'results': [{'decision_number': '16'}]}
    archive = AsyncMock()
    with fake_app(), patch.object(j, '_search_scj_single_query', primary), patch.object(j, '_search_scj_official_archive', archive):
        result = asyncio.run(j.search_scj_candidates('consulta', chamber='civil'))
    assert result['results']
    archive.assert_not_awaited()


def test_cancel_unused_archive_preserves_primary():
    async def run():
        started, stopped = asyncio.Event(), asyncio.Event()
        async def archive(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
        async def primary(*args):
            await asyncio.wait_for(started.wait(), 2)
            return {'status': 'CANDIDATES_FOUND', 'results': [{'decision_number': '16'}]}
        with fake_app(), patch.object(j, '_search_scj_single_query', primary), patch.object(j, '_search_scj_official_archive', archive):
            result = await j.search_scj_candidates('consulta')
        assert result['results'] and stopped.is_set()
    asyncio.run(run())
