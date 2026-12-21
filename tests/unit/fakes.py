"""A shared, offline fake of the SensCritique client for tool-layer tests.

``FakeClient`` stands in for ``senscritique.SensCritique``: every method a tool
module reaches for is implemented here, records the call it received, and
answers from a plain attribute the test sets beforehand. Paginated methods are
genuine ``async`` generators (not plain iterables) so ``crawl.take`` closes
them early exactly as it does against the real library.

``install_fake_client`` monkeypatches ``get_client`` at one or more import
sites with a single shared instance, so a test can assert on the calls a tool
made without touching the network.
"""

from __future__ import annotations

import datetime
import inspect
import json
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from senscritique import (
    AuthenticatedSensCritique,
    AuthenticatedUser,
    CastMember,
    CollectionAction,
    ContactDetails,
    ContactSearchHit,
    ContactSummary,
    Discovery,
    DiscoveryPick,
    Genre,
    ListItem,
    ListItemMinimal,
    ListSummary,
    PollSummary,
    Review,
    Session,
    ShoutSummary,
    StreamingProvider,
    TopChartEntry,
    Universe,
    UserCollectionItem,
    UserProfile,
    UserStats,
    Versus,
    WorkDetails,
    WorkSummary,
)


@dataclass(frozen=True, slots=True)
class RecordedCall:
    """One call the fake received, in the order it arrived."""

    name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]


async def _async_iter[T](items: Iterable[T]) -> AsyncIterator[T]:
    """A genuine async generator, so callers can ``aclose()`` it early."""
    for item in items:
        yield item


class FakeClient:
    """A stand-in for ``SensCritique`` whose every network method is offline.

    Single-result methods answer from a ``*_result`` attribute the test sets
    before invoking the tool; paginated methods walk a ``*_items`` list. Every
    call, whatever its shape, lands in ``calls`` for later assertions.
    """

    def __init__(self) -> None:
        self.calls: list[RecordedCall] = []

        # single-shot results
        self.search_results: list[WorkSummary] = []
        self.work_details_result: WorkDetails | None = None
        # Per-id override, for tests fetching several distinct works (a Taste
        # Profile batch enriches more than one). Falls back to
        # ``work_details_result`` when an id has no entry here.
        self.work_details_by_id: dict[int, WorkDetails] = {}
        self.user_profile_result: UserProfile | None = None
        self.providers_result: list[StreamingProvider] = []
        self.genres_result: list[Genre] = []
        self.topchart_result: list[TopChartEntry] = []
        self.top10_list_result: ListSummary | None = None
        self.discover_result: Discovery | None = None
        self.list_details_result: ListSummary | None = None
        self.search_users_result: list[Any] = []
        self.search_lists_result: list[Any] = []
        self.search_polls_result: list[Any] = []
        self.search_contacts_result: list[ContactSearchHit] = []
        self.polls_result: list[PollSummary] = []
        self.top_polls_result: list[PollSummary] = []
        self.poll_result: PollSummary | None = None
        self.review_result: Review | None = None
        self.contact_result: ContactDetails | None = None
        self.autocomplete_result: list[Any] = []

        # paginated sources, walked in full; crawl.take/_native_page window them
        self.collection_items: list[UserCollectionItem] = []
        # Per-username override, for tests comparing two different collections
        # (a taste comparison walks each user's collection separately). Falls
        # back to ``collection_items`` when a username has no entry here.
        self.collection_items_by_username: dict[str, list[UserCollectionItem]] = {}
        self.work_reviews_items: list[Review] = []
        self.work_shouts_items: list[ShoutSummary] = []
        self.list_items_items: list[ListItem] = []
        self.poll_works_items: list[WorkSummary] = []
        self.genre_products_items: list[WorkSummary] = []
        self.products_by_release_items: list[WorkSummary] = []
        self.streaming_explorer_items: list[WorkSummary] = []
        self.contact_products_items: list[WorkSummary] = []
        # Per-person override, for tests giving each person id in a
        # discoveries call its own filmography. Falls back to
        # ``contact_products_items`` when a person id has no entry here.
        self.contact_products_items_by_id: dict[int, list[WorkSummary]] = {}
        self.group_products_items: list[WorkSummary] = []
        self.products_by_month_items: list[WorkSummary] = []
        self.products_by_day_items: list[WorkSummary] = []

    def _record(self, name: str, *args: Any, **kwargs: Any) -> None:
        # Binding against the real signature makes a renamed or removed
        # library parameter fail the test instead of passing silently.
        real = getattr(AuthenticatedSensCritique, name)
        inspect.signature(real).bind(None, *args, **kwargs)
        self.calls.append(RecordedCall(name, args, kwargs))

    def calls_named(self, name: str) -> list[RecordedCall]:
        """Every recorded call to the method ``name``, in call order."""
        return [call for call in self.calls if call.name == name]

    @staticmethod
    def _page(items: list[Any], kwargs: dict[str, Any]) -> list[Any]:
        """Slice a native-paged result the way a real server-side page would."""
        offset = kwargs.get("offset", 0) or 0
        limit = kwargs.get("limit")
        if limit is None:
            return items[offset:]
        return items[offset : offset + limit]

    # -- works ----------------------------------------------------------

    async def search(self, *args: Any, **kwargs: Any) -> list[WorkSummary]:
        self._record("search", *args, **kwargs)
        return self.search_results

    async def work_details(self, *args: Any, **kwargs: Any) -> WorkDetails:
        self._record("work_details", *args, **kwargs)
        work_id = args[0] if args else kwargs.get("id_or_url")
        if isinstance(work_id, int) and work_id in self.work_details_by_id:
            return self.work_details_by_id[work_id]
        assert self.work_details_result is not None, "work_details_result not set"
        return self.work_details_result

    def work_reviews(self, *args: Any, **kwargs: Any) -> AsyncIterator[Review]:
        self._record("work_reviews", *args, **kwargs)
        return _async_iter(self.work_reviews_items)

    def work_shouts(self, *args: Any, **kwargs: Any) -> AsyncIterator[ShoutSummary]:
        self._record("work_shouts", *args, **kwargs)
        return _async_iter(self.work_shouts_items)

    # -- users and collections -------------------------------------------

    async def user_profile(self, *args: Any, **kwargs: Any) -> UserProfile:
        self._record("user_profile", *args, **kwargs)
        assert self.user_profile_result is not None, "user_profile_result not set"
        return self.user_profile_result

    def collection(
        self, *args: Any, **kwargs: Any
    ) -> AsyncIterator[UserCollectionItem]:
        self._record("collection", *args, **kwargs)
        username = args[0] if args else kwargs.get("username")
        items = self.collection_items
        if isinstance(username, str) and username in self.collection_items_by_username:
            items = self.collection_items_by_username[username]
        return _async_iter(items)

    async def search_users(self, *args: Any, **kwargs: Any) -> list[Any]:
        self._record("search_users", *args, **kwargs)
        return self._page(self.search_users_result, kwargs)

    # -- browse -----------------------------------------------------------

    async def providers(self, *args: Any, **kwargs: Any) -> list[StreamingProvider]:
        self._record("providers", *args, **kwargs)
        return self.providers_result

    async def genres(self, *args: Any, **kwargs: Any) -> list[Genre]:
        self._record("genres", *args, **kwargs)
        return self.genres_result

    async def topchart(self, *args: Any, **kwargs: Any) -> list[TopChartEntry]:
        self._record("topchart", *args, **kwargs)
        return self.topchart_result

    async def top10_list(self, *args: Any, **kwargs: Any) -> ListSummary:
        self._record("top10_list", *args, **kwargs)
        assert self.top10_list_result is not None, "top10_list_result not set"
        return self.top10_list_result

    def genre_products(self, *args: Any, **kwargs: Any) -> AsyncIterator[WorkSummary]:
        self._record("genre_products", *args, **kwargs)
        return _async_iter(self.genre_products_items)

    def products_by_release(
        self, *args: Any, **kwargs: Any
    ) -> AsyncIterator[WorkSummary]:
        self._record("products_by_release", *args, **kwargs)
        return _async_iter(self.products_by_release_items)

    def streaming_explorer(
        self, *args: Any, **kwargs: Any
    ) -> AsyncIterator[WorkSummary]:
        self._record("streaming_explorer", *args, **kwargs)
        return _async_iter(self.streaming_explorer_items)

    async def discover_products(self, *args: Any, **kwargs: Any) -> Discovery:
        self._record("discover_products", *args, **kwargs)
        assert self.discover_result is not None, "discover_result not set"
        return self.discover_result

    # -- dispatch (senscritique_call) -------------------------------------

    async def autocomplete(self, *args: Any, **kwargs: Any) -> list[Any]:
        self._record("autocomplete", *args, **kwargs)
        return self.autocomplete_result

    async def search_lists(self, *args: Any, **kwargs: Any) -> list[Any]:
        self._record("search_lists", *args, **kwargs)
        return self._page(self.search_lists_result, kwargs)

    async def list_details(self, *args: Any, **kwargs: Any) -> ListSummary:
        self._record("list_details", *args, **kwargs)
        assert self.list_details_result is not None, "list_details_result not set"
        return self.list_details_result

    def list_items(self, *args: Any, **kwargs: Any) -> AsyncIterator[ListItem]:
        self._record("list_items", *args, **kwargs)
        return _async_iter(self.list_items_items)

    async def search_polls(self, *args: Any, **kwargs: Any) -> list[Any]:
        self._record("search_polls", *args, **kwargs)
        return self._page(self.search_polls_result, kwargs)

    async def polls(self, *args: Any, **kwargs: Any) -> list[PollSummary]:
        self._record("polls", *args, **kwargs)
        return self._page(self.polls_result, kwargs)

    async def top_polls(self, *args: Any, **kwargs: Any) -> list[PollSummary]:
        self._record("top_polls", *args, **kwargs)
        return self.top_polls_result

    async def poll(self, *args: Any, **kwargs: Any) -> PollSummary:
        self._record("poll", *args, **kwargs)
        assert self.poll_result is not None, "poll_result not set"
        return self.poll_result

    def poll_works(self, *args: Any, **kwargs: Any) -> AsyncIterator[WorkSummary]:
        self._record("poll_works", *args, **kwargs)
        return _async_iter(self.poll_works_items)

    async def review(self, *args: Any, **kwargs: Any) -> Review:
        self._record("review", *args, **kwargs)
        assert self.review_result is not None, "review_result not set"
        return self.review_result

    async def contact(self, *args: Any, **kwargs: Any) -> ContactDetails:
        self._record("contact", *args, **kwargs)
        assert self.contact_result is not None, "contact_result not set"
        return self.contact_result

    def contact_products(self, *args: Any, **kwargs: Any) -> AsyncIterator[WorkSummary]:
        self._record("contact_products", *args, **kwargs)
        person_id = args[0] if args else kwargs.get("id_or_url")
        items = self.contact_products_items
        if (
            isinstance(person_id, int)
            and person_id in self.contact_products_items_by_id
        ):
            items = self.contact_products_items_by_id[person_id]
        return _async_iter(items)

    async def search_contacts(
        self, *args: Any, **kwargs: Any
    ) -> list[ContactSearchHit]:
        self._record("search_contacts", *args, **kwargs)
        return self._page(self.search_contacts_result, kwargs)

    def group_products(self, *args: Any, **kwargs: Any) -> AsyncIterator[WorkSummary]:
        self._record("group_products", *args, **kwargs)
        return _async_iter(self.group_products_items)

    def products_by_month(
        self, *args: Any, **kwargs: Any
    ) -> AsyncIterator[WorkSummary]:
        self._record("products_by_month", *args, **kwargs)
        return _async_iter(self.products_by_month_items)

    def products_by_day(self, *args: Any, **kwargs: Any) -> AsyncIterator[WorkSummary]:
        self._record("products_by_day", *args, **kwargs)
        return _async_iter(self.products_by_day_items)


async def call_tool(server: MCPServer[None], name: str, **arguments: Any) -> Any:
    """Call a tool the way an MCP client does and decode its JSON payload."""
    result = await server.call_tool(name, arguments)
    assert isinstance(result, CallToolResult), f"tool call needs input: {result!r}"
    content = result.content[0]
    assert isinstance(content, TextContent), f"expected text content, got {content!r}"
    return json.loads(content.text)


def install_fake_client(monkeypatch: pytest.MonkeyPatch, *targets: str) -> FakeClient:
    """Build a ``FakeClient`` and monkeypatch ``get_client`` at every target.

    ``targets`` are dotted paths to a ``get_client`` name imported into a
    module's own namespace, for example
    ``"senscritique_mcp.tools.works.get_client"``.
    """
    client = FakeClient()
    for target in targets:
        monkeypatch.setattr(target, lambda: client)
    return client


class FakeAuthClient(FakeClient):
    """A stand-in for ``AuthenticatedSensCritique``: adds login/session and every write.

    Inherits every read ``FakeClient`` offers (``discover_products`` included,
    which already accepts arbitrary keyword arguments such as ``hide_seen``
    through ``*args, **kwargs``) and adds ``me``, ``versus``,
    ``list_items_minimal``, and the thirteen write methods the authenticated
    client exposes. Every write records through ``_record`` so a test can
    assert on the exact library call it triggered, argument for argument.
    """

    def __init__(self) -> None:
        super().__init__()
        self._session: Session | None = None
        self.me_result: AuthenticatedUser | None = None
        self.versus_result: Versus | None = None
        self.list_items_minimal_result: tuple[ListItemMinimal, ...] = ()
        # mark_done/unmark_done answer with this: the library's own success flag.
        self.done_result: bool = True

    @property
    def session(self) -> Session | None:
        return self._session

    async def login(self, email: str, password: str) -> Session:
        self._record("login", email, password)
        self._session = make_session()
        return self._session

    async def me(self) -> AuthenticatedUser:
        self._record("me")
        assert self.me_result is not None, "me_result not set"
        return self.me_result

    async def versus(self, *args: Any, **kwargs: Any) -> Versus:
        self._record("versus", *args, **kwargs)
        assert self.versus_result is not None, "versus_result not set"
        return self.versus_result

    async def list_items_minimal(
        self, *args: Any, **kwargs: Any
    ) -> tuple[ListItemMinimal, ...]:
        self._record("list_items_minimal", *args, **kwargs)
        return self.list_items_minimal_result

    # -- writes: ratings and collection -----------------------------------

    async def rate(self, *args: Any, **kwargs: Any) -> None:
        self._record("rate", *args, **kwargs)

    async def unrate(self, *args: Any, **kwargs: Any) -> None:
        self._record("unrate", *args, **kwargs)

    async def wish(self, *args: Any, **kwargs: Any) -> None:
        self._record("wish", *args, **kwargs)

    async def unwish(self, *args: Any, **kwargs: Any) -> None:
        self._record("unwish", *args, **kwargs)

    async def mark_done(self, *args: Any, **kwargs: Any) -> bool:
        self._record("mark_done", *args, **kwargs)
        return self.done_result

    async def unmark_done(self, *args: Any, **kwargs: Any) -> bool:
        self._record("unmark_done", *args, **kwargs)
        return self.done_result

    async def set_date_done(self, *args: Any, **kwargs: Any) -> None:
        self._record("set_date_done", *args, **kwargs)

    async def recommend(self, *args: Any, **kwargs: Any) -> None:
        self._record("recommend", *args, **kwargs)

    async def unrecommend(self, *args: Any, **kwargs: Any) -> None:
        self._record("unrecommend", *args, **kwargs)

    async def set_current(self, *args: Any, **kwargs: Any) -> None:
        self._record("set_current", *args, **kwargs)

    async def remove_current(self, *args: Any, **kwargs: Any) -> None:
        self._record("remove_current", *args, **kwargs)

    # -- writes: people -----------------------------------------------------

    async def like_contact(self, *args: Any, **kwargs: Any) -> None:
        self._record("like_contact", *args, **kwargs)

    async def unlike_contact(self, *args: Any, **kwargs: Any) -> None:
        self._record("unlike_contact", *args, **kwargs)


def install_fake_auth_client(
    monkeypatch: pytest.MonkeyPatch, *targets: str
) -> FakeAuthClient:
    """Build a ``FakeAuthClient`` and monkeypatch ``authenticated_client`` at
    every target.

    ``targets`` are dotted paths to an ``authenticated_client`` name imported
    into a module's own namespace, for example
    ``"senscritique_mcp.tools.account.authenticated_client"``. Patches an
    async callable, since ``authenticated_client()`` is awaited.
    """
    client = FakeAuthClient()

    async def _authenticated_client() -> FakeAuthClient:
        return client

    for target in targets:
        monkeypatch.setattr(target, _authenticated_client)
    return client


# -- model factories ------------------------------------------------------
#
# One helper per model this fake hands back, with just enough defaults to be
# usable out of the box; every field can be overridden.


def make_work(
    id: int,
    title: str = "Parasite",
    *,
    universe: Universe = Universe.MOVIE,
    year: int | None = 2019,
    rating: float | None = 7.9,
    url: str | None = None,
    original_title: str | None = None,
) -> WorkSummary:
    return WorkSummary(
        id=id,
        title=title,
        original_title=original_title,
        year=year,
        url=url if url is not None else f"/film/work/{id}",
        rating=rating,
        universe=universe,
    )


def make_work_details(**overrides: Any) -> WorkDetails:
    defaults: dict[str, Any] = {
        "id": 1,
        "title": "Parasite",
        "universe": Universe.MOVIE,
        "year": 2019,
        "url": "/film/parasite/1",
        "rating": 7.9,
    }
    defaults.update(overrides)
    return WorkDetails(**defaults)


def make_collection_item(
    work: WorkSummary | None = None,
    *,
    action: CollectionAction = CollectionAction.DONE,
    user_rating: int | None = None,
    date_done: datetime.date | None = None,
    review_url: str | None = None,
    is_reviewed: bool = False,
) -> UserCollectionItem:
    return UserCollectionItem(
        work=work if work is not None else make_work(1),
        action=action,
        user_rating=user_rating,
        date_done=date_done,
        review_url=review_url,
        is_reviewed=is_reviewed,
    )


def make_review(id: int = 1, **overrides: Any) -> Review:
    defaults: dict[str, Any] = {
        "id": id,
        "url": f"/film/work/critique/{id}",
        "title": "A review",
        "body_raw": "Some thoughts.",
        "rating": 8,
        "author_username": "someone",
    }
    defaults.update(overrides)
    return Review(**defaults)


def make_shout(id: int = 1, **overrides: Any) -> ShoutSummary:
    defaults: dict[str, Any] = {
        "id": id,
        "body": "A short comment.",
        "rating": 7,
        "author_username": "someone",
    }
    defaults.update(overrides)
    return ShoutSummary(**defaults)


def make_user_profile(username: str = "bbo8", **overrides: Any) -> UserProfile:
    defaults: dict[str, Any] = {
        "id": 1,
        "username": username,
        "display_name": username,
        "stats": UserStats(collection_count=10, rating_count=8),
    }
    defaults.update(overrides)
    return UserProfile(**defaults)


def make_genre(id: int = 1, label: str = "Drama") -> Genre:
    return Genre(id=id, label=label)


def make_streaming_provider(id: int = 1, name: str = "Netflix") -> StreamingProvider:
    return StreamingProvider(id=id, name=name)


def make_topchart_entry(
    position: int, work: WorkSummary | None = None
) -> TopChartEntry:
    return TopChartEntry(
        position=position, work=work if work is not None else make_work(position)
    )


def make_discovery(**overrides: Any) -> Discovery:
    defaults: dict[str, Any] = {"fresh": DiscoveryPick(work=make_work(1))}
    defaults.update(overrides)
    return Discovery(**defaults)


def make_list_summary(
    id: int = 1, label: str = "Top 10", **overrides: Any
) -> ListSummary:
    defaults: dict[str, Any] = {"id": id, "label": label}
    defaults.update(overrides)
    return ListSummary(**defaults)


def make_list_item(work: WorkSummary | None = None, **overrides: Any) -> ListItem:
    defaults: dict[str, Any] = {"work": work if work is not None else make_work(1)}
    defaults.update(overrides)
    return ListItem(**defaults)


def make_contact_details(
    id: int = 1, name: str = "Bong Joon-ho", **overrides: Any
) -> ContactDetails:
    defaults: dict[str, Any] = {"id": id, "name": name}
    defaults.update(overrides)
    return ContactDetails(**defaults)


def make_contact_search_hit(
    id: int = 1, name: str = "Bong Joon-ho", **overrides: Any
) -> ContactSearchHit:
    defaults: dict[str, Any] = {"id": id, "name": name}
    defaults.update(overrides)
    return ContactSearchHit(**defaults)


def make_poll_summary(
    id: int = 1, label: str = "Best of 2025", **overrides: Any
) -> PollSummary:
    defaults: dict[str, Any] = {"id": id, "label": label}
    defaults.update(overrides)
    return PollSummary(**defaults)


def make_contact_summary(
    id: int = 1, name: str = "Bong Joon-ho", *, url: str | None = None
) -> ContactSummary:
    """A ``ContactSummary``, the id-carrying credit ``WorkDetails`` exposes on
    ``directed_by``, ``written_by`` and ``produced_by``."""
    return ContactSummary(id=id, name=name, url=url)


def make_cast_member(
    name: str = "An Actor",
    *,
    person_id: int | None = 1,
    role: str | None = None,
    url: str | None = None,
) -> CastMember:
    return CastMember(name=name, role=role, url=url, person_id=person_id)


def make_session(
    token: str = "test-token",
    *,
    user_id: int = 1,
    username: str = "alice",
    expires_at: datetime.datetime | None = None,
) -> Session:
    return Session(
        token=token, user_id=user_id, username=username, expires_at=expires_at
    )


def make_authenticated_user(
    username: str = "alice", **overrides: Any
) -> AuthenticatedUser:
    defaults: dict[str, Any] = {
        "id": 1,
        "username": username,
        "display_name": username,
        "email": f"{username}@example.com",
        "email_validated": True,
        "has_password": True,
    }
    defaults.update(overrides)
    return AuthenticatedUser(**defaults)


def make_versus(user_id: int = 2, username: str = "bob", **overrides: Any) -> Versus:
    defaults: dict[str, Any] = {"user_id": user_id, "username": username}
    defaults.update(overrides)
    return Versus(**defaults)


def make_list_item_minimal(id: int = 1, **overrides: Any) -> ListItemMinimal:
    defaults: dict[str, Any] = {"id": id}
    defaults.update(overrides)
    return ListItemMinimal(**defaults)
