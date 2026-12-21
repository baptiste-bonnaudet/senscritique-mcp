"""Unit tests for paging and collection-crawl caching."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from senscritique import CollectionAction, Universe, UserCollectionItem, WorkSummary

from senscritique_mcp import crawl as crawl_module
from senscritique_mcp.cache import CACHE
from senscritique_mcp.crawl import CollectionQuery, fetch_collection, take


async def _counting_range(n: int, counter: list[int]) -> AsyncIterator[int]:
    for i in range(n):
        counter[0] += 1
        yield i


def _collection_item(work_id: int) -> UserCollectionItem:
    work = WorkSummary(id=work_id, title=f"Work {work_id}", universe=Universe.MOVIE)
    return UserCollectionItem(work=work, action=CollectionAction.DONE)


class FakeClient:
    """A stand-in for the library client whose ``collection()`` is offline.

    ``calls`` records, per invocation of ``collection()``, how many items the
    returned generator actually yielded before it was closed: proof that a
    walk stopped where the caller expected rather than draining the source.
    """

    def __init__(self, items: list[UserCollectionItem]) -> None:
        self._items = items
        self.calls: list[int] = []

    def collection(
        self,
        username: str,
        universe: Universe,
        status: CollectionAction,
        **kwargs: Any,
    ) -> AsyncIterator[UserCollectionItem]:
        return self._walk()

    async def _walk(self) -> AsyncIterator[UserCollectionItem]:
        index = len(self.calls)
        self.calls.append(0)
        for item in self._items:
            self.calls[index] += 1
            yield item


class SlowFakeClient(FakeClient):
    """A ``FakeClient`` whose walk actually suspends, so two concurrent
    ``fetch_collection`` calls can genuinely interleave instead of one
    running to completion before the other starts."""

    async def _walk(self) -> AsyncIterator[UserCollectionItem]:
        index = len(self.calls)
        self.calls.append(0)
        for item in self._items:
            await asyncio.sleep(0)
            self.calls[index] += 1
            yield item


def _query(username: str = "bbo8") -> CollectionQuery:
    return CollectionQuery(
        username=username, universe=Universe.MOVIE, status=CollectionAction.DONE
    )


@pytest.mark.anyio
async def test_take_returns_the_window_for_offset_and_limit() -> None:
    counter = [0]
    window, has_more = await take(_counting_range(100, counter), offset=2, limit=3)

    assert window == [2, 3, 4]
    assert has_more is True


@pytest.mark.anyio
async def test_take_reports_no_more_when_it_lands_exactly_on_the_end() -> None:
    counter = [0]
    window, has_more = await take(_counting_range(5, counter), offset=0, limit=5)

    assert window == [0, 1, 2, 3, 4]
    assert has_more is False


@pytest.mark.anyio
async def test_take_reports_no_more_past_the_end() -> None:
    counter = [0]
    window, has_more = await take(_counting_range(3, counter), offset=0, limit=10)

    assert window == [0, 1, 2]
    assert has_more is False


@pytest.mark.anyio
async def test_take_returns_an_empty_window_when_offset_exceeds_the_source() -> None:
    counter = [0]
    window, has_more = await take(_counting_range(3, counter), offset=5, limit=2)

    assert window == []
    assert has_more is False


@pytest.mark.anyio
async def test_take_closes_the_generator_early() -> None:
    counter = [0]
    generator = _counting_range(100, counter)

    window, has_more = await take(generator, offset=2, limit=3)

    assert window == [2, 3, 4]
    assert has_more is True
    # offset(2) + limit(3) + one lookahead item to confirm has_more, no more.
    assert counter[0] == 6
    with pytest.raises(StopAsyncIteration):
        await generator.__anext__()


@pytest.mark.anyio
async def test_fetch_collection_serves_a_cached_prefix_that_is_long_enough(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient([_collection_item(i) for i in range(10)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    first = await fetch_collection(_query(), count=5)
    assert first.count == 5
    assert first.exhausted is False

    second = await fetch_collection(_query(), count=3)
    assert second is first
    assert len(client.calls) == 1


@pytest.mark.anyio
async def test_fetch_collection_rewalks_when_a_longer_prefix_is_wanted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient([_collection_item(i) for i in range(10)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    first = await fetch_collection(_query(), count=5)
    assert first.count == 5

    second = await fetch_collection(_query(), count=8)
    assert second.count == 8
    assert len(client.calls) == 2
    assert client.calls[1] == 8


@pytest.mark.anyio
async def test_fetch_collection_serves_an_exhausted_prefix_whatever_the_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient([_collection_item(i) for i in range(3)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    first = await fetch_collection(_query(), count=5)
    assert first.count == 3
    assert first.exhausted is True

    second = await fetch_collection(_query(), count=100)
    assert second is first
    assert len(client.calls) == 1


@pytest.mark.anyio
async def test_fetch_collection_sets_exhausted_when_the_collection_runs_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient([_collection_item(i) for i in range(3)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    result = await fetch_collection(_query(), count=5)

    assert result.exhausted is True
    assert result.truncated is False


@pytest.mark.anyio
async def test_fetch_collection_sets_truncated_at_the_configured_ceiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeClient([_collection_item(i) for i in range(10)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)
    monkeypatch.setattr(crawl_module, "max_collection_items", lambda: 5)

    result = await fetch_collection(_query(), count=1000)

    assert result.count == 5
    assert result.exhausted is False
    assert result.truncated is True


@pytest.mark.anyio
async def test_fetch_collection_serves_a_racing_call_from_the_first_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two calls racing on the same cold key must not both walk."""
    client = SlowFakeClient([_collection_item(i) for i in range(5)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    first, second = await asyncio.gather(
        fetch_collection(_query(), count=5),
        fetch_collection(_query(), count=5),
    )

    assert first is second
    assert len(client.calls) == 1


@pytest.mark.anyio
async def test_fetch_collection_keys_are_independent_per_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two distinct users must not share a cache entry."""
    client = FakeClient([_collection_item(i) for i in range(3)])
    monkeypatch.setattr(crawl_module, "get_client", lambda: client)

    await fetch_collection(_query("bbo8"), count=2)
    await fetch_collection(_query("someone_else"), count=2)

    assert len(client.calls) == 2
    assert CACHE.get(_query("bbo8").key()) is not None
    assert CACHE.get(_query("someone_else").key()) is not None
