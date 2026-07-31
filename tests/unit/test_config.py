"""Unit tests for the config helpers."""

from __future__ import annotations

import importlib
import logging

import pytest

from senscritique_mcp import config


def test_as_bool_parses_truthy_and_falsy_values() -> None:
    assert config._as_bool("true") is True
    assert config._as_bool("YES") is True
    assert config._as_bool("0") is False
    assert config._as_bool(None) is False
    assert config._as_bool(None, default=True) is True


def test_log_level_defaults_to_info(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    reloaded = importlib.reload(config)
    assert reloaded.LOG_LEVEL == logging.INFO


def test_log_level_reads_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    reloaded = importlib.reload(config)
    try:
        assert reloaded.LOG_LEVEL == logging.ERROR
    finally:
        monkeypatch.delenv("LOG_LEVEL", raising=False)
        importlib.reload(config)


def test_default_username_prefers_senscritique_username(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_USERNAME", "primary")
    monkeypatch.setenv("SENSCRITIQUE_USER", "fallback")
    assert config.default_username() == "primary"


def test_default_username_falls_back_to_senscritique_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SENSCRITIQUE_USERNAME", raising=False)
    monkeypatch.setenv("SENSCRITIQUE_USER", "fallback")
    assert config.default_username() == "fallback"


def test_default_username_is_none_when_neither_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SENSCRITIQUE_USERNAME", raising=False)
    monkeypatch.delenv("SENSCRITIQUE_USER", raising=False)
    assert config.default_username() is None


def test_cache_ttl_parses_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENSCRITIQUE_CACHE_TTL", "120")
    assert config.cache_ttl() == 120.0


def test_cache_ttl_clamps_negative_values_to_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_CACHE_TTL", "-5")
    assert config.cache_ttl() == 0.0


def test_cache_ttl_falls_back_on_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENSCRITIQUE_CACHE_TTL", "not-a-number")
    assert config.cache_ttl() == config.DEFAULT_CACHE_TTL


def test_cache_ttl_defaults_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SENSCRITIQUE_CACHE_TTL", raising=False)
    assert config.cache_ttl() == config.DEFAULT_CACHE_TTL


def test_max_collection_items_parses_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_MAX_COLLECTION_ITEMS", "200")
    assert config.max_collection_items() == 200


def test_max_collection_items_clamps_below_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_MAX_COLLECTION_ITEMS", "0")
    assert config.max_collection_items() == 1


def test_max_collection_items_falls_back_on_garbage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_MAX_COLLECTION_ITEMS", "lots")
    assert config.max_collection_items() == config.DEFAULT_MAX_COLLECTION_ITEMS


def test_rate_limit_interval_is_none_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SENSCRITIQUE_RATE_LIMIT", raising=False)
    assert config.rate_limit_interval() is None


def test_rate_limit_interval_parses_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_RATE_LIMIT", "1.5")
    assert config.rate_limit_interval() == 1.5


def test_rate_limit_interval_clamps_negative_values_to_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_RATE_LIMIT", "-2")
    assert config.rate_limit_interval() == 0.0


def test_rate_limit_interval_is_none_on_garbage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_RATE_LIMIT", "fast")
    assert config.rate_limit_interval() is None


def test_credentials_is_none_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config.credentials() is None


def test_credentials_is_none_when_only_email_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_EMAIL", "person@example.com")
    assert config.credentials() is None


def test_credentials_is_none_when_only_password_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_PASSWORD", "hunter2")
    assert config.credentials() is None


def test_credentials_is_none_when_email_is_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_EMAIL", "   ")
    monkeypatch.setenv("SENSCRITIQUE_PASSWORD", "hunter2")
    assert config.credentials() is None


def test_credentials_returns_the_stripped_pair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_EMAIL", "  person@example.com  ")
    monkeypatch.setenv("SENSCRITIQUE_PASSWORD", "  hunter2  ")
    assert config.credentials() == ("person@example.com", "hunter2")


def test_session_token_is_none_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config.session_token() is None


def test_session_token_is_none_when_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENSCRITIQUE_TOKEN", "   ")
    assert config.session_token() is None


def test_session_token_returns_the_stripped_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_TOKEN", "  abc123  ")
    assert config.session_token() == "abc123"


def test_auth_configured_is_false_with_nothing_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert config.auth_configured() is False


def test_auth_configured_is_true_with_only_a_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_TOKEN", "abc123")
    assert config.auth_configured() is True


def test_auth_configured_is_true_with_only_email_and_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_EMAIL", "person@example.com")
    monkeypatch.setenv("SENSCRITIQUE_PASSWORD", "hunter2")
    assert config.auth_configured() is True


def test_auth_configured_is_false_with_email_but_no_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSCRITIQUE_EMAIL", "person@example.com")
    assert config.auth_configured() is False


def test_writes_enabled_is_false_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config.writes_enabled() is False


def test_writes_enabled_is_true_when_truthy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENSCRITIQUE_ENABLE_WRITES", "true")
    assert config.writes_enabled() is True


def test_writes_enabled_is_false_on_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENSCRITIQUE_ENABLE_WRITES", "nope")
    assert config.writes_enabled() is False
