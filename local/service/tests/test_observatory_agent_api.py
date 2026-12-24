import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.observatory.agent_api import (
    add_sourced_report,
    is_public_feed_url,
    list_subscriptions,
    set_subscription_enabled,
    validate_report,
)
from app.observatory.clustering import same_event


class _Repo:
    def __init__(self):
        self.data = {"version": 1, "roots": [], "items": []}

    def load(self):
        return self.data

    def save(self, data):
        self.data = data
        return data


def test_unsourced_report_is_rejected():
    report, error = validate_report({"title": "无来源", "summary": "只有摘要"})
    assert report == {}
    assert error


def test_login_url_is_rejected():
    report, error = validate_report(
        {
            "title": "登录页",
            "url": "https://github.com/login",
            "source": "GitHub",
            "summary": "需要登录",
        }
    )
    assert report == {}
    assert "登录" in error


def test_wechat_and_github_require_public_feed_url():
    assert is_public_feed_url("https://github.com/nerfstudio-project/nerfstudio/releases.atom")
    assert not is_public_feed_url("https://github.com/nerfstudio-project/nerfstudio")
    assert not is_public_feed_url("https://mp.weixin.qq.com/s/example")
    assert is_public_feed_url("https://example.com/wechat/rss.xml")


def test_review_and_practice_stay_separate_unless_clearly_same():
    review = {
        "title": "Phone review after one week",
        "content": "Battery lasted 8 hours in daily use.",
        "url": "https://example.com/review-a",
        "source_kind": "review",
    }
    news = {
        "title": "Phone review after one week of use",
        "content": "Battery lasted 8 hours in daily use.",
        "url": "https://example.com/news-a",
        "source_kind": "news",
    }
    practice = {
        "title": "Phone review after one week",
        "content": "Battery lasted 8 hours in daily use.",
        "url": "https://example.com/practice-a",
        "source_kind": "practice",
    }
    assert same_event(review, news) is False
    assert same_event(practice, review) is True


def test_add_report_and_toggle_subscription(tmp_path, monkeypatch):
    news = tmp_path / "news"
    news.mkdir()
    sub_path = news / "subscriptions.json"
    sub_path.write_text(
        json.dumps(
            {
                "version": 1,
                "subscriptions": [
                    {
                        "id": "sub-1",
                        "name": "Demo",
                        "url": "https://example.com/feed.xml",
                        "enabled": True,
                        "kind": "rss",
                        "source_kind": "review",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    listed = list_subscriptions()
    assert listed["subscriptions"][0]["source_kind"] == "review"
    disabled = set_subscription_enabled("sub-1", False)
    assert disabled["enabled"] is False
    enabled = set_subscription_enabled("sub-1", True)
    assert enabled["enabled"] is True

    repo = _Repo()
    saved = add_sourced_report(
        repo,
        {
            "title": "公开报道标题",
            "url": "https://example.com/story",
            "source": "Example News",
            "summary": "这是一条带来源的摘要。",
            "source_kind": "practice",
        },
    )
    assert saved["accepted"] is True
    assert saved["item"]["source_kind"] == "practice"
    assert repo.data["items"][0]["article_url"] == "https://example.com/story"
