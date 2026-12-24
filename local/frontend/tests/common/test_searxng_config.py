"""SearXNG config resolution tests."""

from __future__ import annotations

from app.common.web_search.searxng_config import resolve_searxng_settings


def test_env_overrides_config(monkeypatch):
    monkeypatch.setenv("LLM_SEARXNG_URL", "http://search.example:9000")
    monkeypatch.setenv("LLM_SEARXNG_TIMEOUT", "30")
    base, timeout = resolve_searxng_settings({"searxng_base_url": "http://ignored"})
    assert base == "http://search.example:9000"
    assert timeout == 30


def test_config_fallback(monkeypatch):
    monkeypatch.delenv("LLM_SEARXNG_URL", raising=False)
    monkeypatch.delenv("LLM_SEARXNG_TIMEOUT", raising=False)
    base, timeout = resolve_searxng_settings(
        {"searxng_base_url": "http://local.searx/", "searxng_timeout_sec": 15}
    )
    assert base == "http://local.searx"
    assert timeout == 15
