"""Unit tests for acquisition mappers."""

from __future__ import annotations

from app.common.acquisition.contracts import FeedSourceSpec
from app.common.acquisition.mappers import (
    acquired_to_news_item,
    observatory_item_to_acquired,
    rss_entry_to_acquired,
    search_hit_to_acquired,
    stable_item_id,
    subscription_to_spec,
    workspace_source_to_spec,
)


def test_stable_item_id_prefers_url():
    a = stable_item_id("https://example.com/a", "Title A")
    b = stable_item_id("https://example.com/a", "Other")
    assert a == b
    assert a.startswith("acq_")


def test_rss_entry_maps_link_to_url():
    source = FeedSourceSpec(id="s1", name="Test", url="https://feed.example/rss")
    item = rss_entry_to_acquired(
        {"title": "Hello", "link": "https://example.com/1", "description": "<p>Body</p>"},
        source=source,
    )
    assert item.url == "https://example.com/1"
    assert item.title == "Hello"
    assert "Body" in item.body_text
    assert item.source_name == "Test"


def test_observatory_maps_article_url_and_ai_summary():
    item = observatory_item_to_acquired(
        {
            "title": "Policy shift",
            "article_url": "https://news.example/p",
            "content": "Summary text",
            "ai_summary": "AI one-liner",
        }
    )
    assert item.url == "https://news.example/p"
    assert item.extras.get("ai_summary") == "AI one-liner"


def test_search_hit_maps_content_to_summary():
    item = search_hit_to_acquired({"title": "Hit", "url": "https://x.com", "content": "snippet"})
    assert item.summary == "snippet"
    assert item.source_kind == "search_domain"


def test_workspace_source_defaults_english_category():
    spec = workspace_source_to_spec({"name": "NPR", "url": "https://feeds.npr.org/1001/rss.xml"})
    assert spec.category == "english_learning"


def test_acquired_to_news_item_display_text():
    view = acquired_to_news_item(
        rss_entry_to_acquired(
            {"title": "T", "link": "https://a", "content": "Para one"},
            source=FeedSourceSpec(id="x", name="S", url="https://feed"),
        )
    )
    assert view.title == "T"
    assert view.link == "https://a"
    assert "Para one" in view.display_text()


def test_subscription_to_spec_infers_atom_kind():
    spec = subscription_to_spec(
        {"name": "Gov", "url": "https://www.gov.uk/government/announcements.atom"}
    )
    assert spec.kind == "atom"
