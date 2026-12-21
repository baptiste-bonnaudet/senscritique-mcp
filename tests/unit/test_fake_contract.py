"""The fakes must stay shaped like the library clients they stand in for."""

from __future__ import annotations

import inspect

import pytest
from senscritique import AuthenticatedSensCritique

from .fakes import FakeAuthClient


def _fake_methods() -> list[str]:
    return [
        name
        for name, member in inspect.getmembers(FakeAuthClient)
        if not name.startswith("_")
        and (inspect.iscoroutinefunction(member) or inspect.isasyncgenfunction(member))
    ]


@pytest.mark.parametrize("name", _fake_methods())
def test_every_fake_method_exists_on_the_library_with_the_same_kind(name: str) -> None:
    real = getattr(AuthenticatedSensCritique, name, None)
    fake = getattr(FakeAuthClient, name)

    assert real is not None, f"the library has no {name}()"
    assert inspect.isasyncgenfunction(real) == inspect.isasyncgenfunction(fake)
    assert inspect.iscoroutinefunction(real) == inspect.iscoroutinefunction(fake)


def test_a_call_the_library_would_reject_fails_in_the_fake() -> None:
    with pytest.raises(TypeError):
        FakeAuthClient()._record("rate", 1, 5, no_such_argument=True)


def test_a_method_the_library_lacks_fails_in_the_fake() -> None:
    with pytest.raises(AttributeError):
        FakeAuthClient()._record("no_such_method")
