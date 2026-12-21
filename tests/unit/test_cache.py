"""Unit tests for the in-memory TTL cache."""

from __future__ import annotations

import asyncio
import time

import pytest

from senscritique_mcp import cache as cache_module
from senscritique_mcp.cache import TTLCache


@pytest.fixture(autouse=True)
def fixed_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every test a deterministic, positive TTL unless it overrides it."""
    monkeypatch.setattr(cache_module, "cache_ttl", lambda: 60.0)


def test_value_round_trips() -> None:
    store = TTLCache()
    store.set("key", {"some": "value"})
    assert store.get("key") == {"some": "value"}


def test_get_of_absent_key_is_none() -> None:
    store = TTLCache()
    assert store.get("missing") is None


def test_stale_entry_disappears_once_the_ttl_has_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = {"now": 0.0}
    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(cache_module, "cache_ttl", lambda: 10.0)

    store = TTLCache()
    store.set("key", "value")

    clock["now"] = 9.0
    assert store.get("key") == "value"

    clock["now"] = 10.5
    assert store.get("key") is None


@pytest.mark.anyio
async def test_get_or_compute_calls_the_factory_once_when_two_coroutines_race() -> None:
    store = TTLCache()
    calls = 0

    async def factory() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0)
        return "computed"

    first, second = await asyncio.gather(
        store.get_or_compute("key", factory),
        store.get_or_compute("key", factory),
    )

    assert calls == 1
    assert first == "computed"
    assert second == "computed"


@pytest.mark.anyio
async def test_get_or_compute_serves_a_warm_key_without_calling_the_factory() -> None:
    store = TTLCache()
    store.set("key", "cached")
    calls = 0

    async def factory() -> str:
        nonlocal calls
        calls += 1
        return "computed"

    result = await store.get_or_compute("key", factory)

    assert result == "cached"
    assert calls == 0


@pytest.mark.parametrize("ttl", [0.0, -1.0])
def test_set_is_a_no_op_when_the_ttl_is_zero_or_less(
    monkeypatch: pytest.MonkeyPatch, ttl: float
) -> None:
    monkeypatch.setattr(cache_module, "cache_ttl", lambda: ttl)
    store = TTLCache()

    store.set("key", "value")

    assert store.get("key") is None


def test_evicts_the_oldest_entry_once_over_max_entries() -> None:
    store = TTLCache(max_entries=2)

    store.set("a", 1)
    store.set("b", 2)
    store.set("c", 3)

    assert store.get("a") is None
    assert store.get("b") == 2
    assert store.get("c") == 3


def test_reading_a_key_protects_it_from_eviction() -> None:
    store = TTLCache(max_entries=2)

    store.set("a", 1)
    store.set("b", 2)
    store.get("a")  # "a" is now the most recently used entry.
    store.set("c", 3)

    assert store.get("b") is None
    assert store.get("a") == 1
    assert store.get("c") == 3


def test_invalidate_user_drops_every_key_naming_that_user() -> None:
    store = TTLCache()
    store.set("collection|bbo8|movie|DONE|~|~|~|~", "a")
    store.set("collection_summary|bbo8|movie|WISH|~|~", "b")
    store.set("taste_profile|bbo8|movie|10|10", "c")
    store.set("taste-comparison|bbo8|other|movie|DONE|15", "d")

    dropped = store.invalidate_user("bbo8")

    assert dropped == 4
    assert store.get("collection|bbo8|movie|DONE|~|~|~|~") is None
    assert store.get("collection_summary|bbo8|movie|WISH|~|~") is None
    assert store.get("taste_profile|bbo8|movie|10|10") is None
    assert store.get("taste-comparison|bbo8|other|movie|DONE|15") is None


def test_invalidate_user_matches_the_second_party_of_a_comparison() -> None:
    store = TTLCache()
    store.set("taste-comparison|other|bbo8|movie|DONE|15", "d")

    assert store.invalidate_user("bbo8") == 1


def test_invalidate_user_is_case_and_whitespace_insensitive() -> None:
    store = TTLCache()
    store.set("collection|bbo8|movie|DONE|~|~|~|~", "a")

    assert store.invalidate_user("  BBO8  ") == 1


def test_invalidate_user_leaves_unrelated_keys_alone() -> None:
    store = TTLCache()
    store.set("collection|bbo8|movie|DONE|~|~|~|~", "a")
    store.set("collection|someoneelse|movie|DONE|~|~|~|~", "b")

    dropped = store.invalidate_user("bbo8")

    assert dropped == 1
    assert store.get("collection|someoneelse|movie|DONE|~|~|~|~") == "b"


def test_invalidate_user_never_touches_work_details() -> None:
    store = TTLCache()
    store.set("work_details|451178", "a")
    store.set("collection|bbo8|movie|DONE|~|~|~|~", "b")

    dropped = store.invalidate_user("bbo8")

    assert dropped == 1
    assert store.get("work_details|451178") == "a"


def test_invalidate_user_of_an_absent_user_drops_nothing() -> None:
    store = TTLCache()
    store.set("collection|bbo8|movie|DONE|~|~|~|~", "a")

    assert store.invalidate_user("nobody") == 0
    assert store.get("collection|bbo8|movie|DONE|~|~|~|~") == "a"
