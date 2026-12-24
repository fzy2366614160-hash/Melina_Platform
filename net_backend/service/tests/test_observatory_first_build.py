import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.observatory.clustering import cluster_events_greedy, same_event
from app.observatory.governance import compare_source_claims
from app.observatory.sources import _subscriptions_path, rss_sources


def test_live_subscription_path_is_news_file():
    path = _subscriptions_path().replace("\\", "/")
    assert path.endswith("/news/subscriptions.json")
    assert not path.endswith("/data/subscriptions.json")


def test_similar_titles_from_two_sources_cluster_together():
    items = [
        {
            "title": "Central bank holds rates steady",
            "content": "The central bank held rates at 3.5 percent.",
            "url": "https://example.com/a",
            "source": "Feed A",
        },
        {
            "title": "Central bank holds rates steady after meeting",
            "content": "Rates stayed at 3.5 percent after the meeting.",
            "url": "https://example.com/b",
            "source": "Feed B",
        },
    ]
    assert same_event(items[0], items[1])
    clusters = cluster_events_greedy(items)
    assert len(clusters) == 1
    assert len(clusters[0]) == 2


def test_single_source_says_not_cross_checked():
    stance = compare_source_claims(
        [{"source": "BBC World", "title": "Rates held", "claim": "The bank held rates."}]
    )
    assert stance["cross_check"] == "单源，未交叉证实"
    assert stance["common_facts"] == []


def test_two_sources_produce_common_and_single_claims():
    stance = compare_source_claims(
        [
            {"source": "BBC World", "title": "Bank holds 3.5 rate", "claim": "Policy rate stays 3.5"},
            {"source": "财新", "title": "央行维持利率", "claim": "利率维持 3.5 并提到就业"},
        ]
    )
    assert stance["cross_check"] == ""
    assert "3.5" in stance["common_facts"]
    assert any("就业" in row for row in stance["single_source_claims"])


def test_rss_sources_does_not_require_legacy_file(tmp_path, monkeypatch):
    news = tmp_path / "news"
    news.mkdir()
    (news / "subscriptions.json").write_text(
        '{"version":1,"subscriptions":[{"id":"a","name":"Demo","url":"https://example.com/rss.xml","enabled":true,"category":"global_news","type":"news"}]}',
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    grouped = rss_sources()
    urls = [row["url"] for rows in grouped.values() for row in rows]
    assert urls == ["https://example.com/rss.xml"]
