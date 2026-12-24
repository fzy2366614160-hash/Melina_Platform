"""云端抓好新闻后，按现有快照格式推到 Melina。"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.observatory.news_sync import _ingest_base, build_snapshot, publish_snapshot
from app.repositories.json_repo import JsonRepository


def test_ingest_base_prefers_explicit_url(monkeypatch):
    monkeypatch.setenv("MELINA_NEWS_INGEST_URL", "http://127.0.0.1:9/")
    monkeypatch.setenv("TUNNEL_PROXY_WS_URL", "ws://melina.example/ws/tunnel-agent")
    assert _ingest_base() == "http://127.0.0.1:9"


def test_ingest_base_falls_back_to_tunnel_host(monkeypatch):
    monkeypatch.delenv("MELINA_NEWS_INGEST_URL", raising=False)
    monkeypatch.setenv("TUNNEL_PROXY_WS_URL", "ws://127.0.0.1/ws/tunnel-agent")
    assert _ingest_base() == "http://127.0.0.1"


def test_publish_snapshot_posts_built_payload(monkeypatch, tmp_path):
    repo = JsonRepository(str(tmp_path / "news" / "observatory.json"), {"version": 1, "roots": [], "items": []})
    repo.save(
        {
            "version": 1,
            "roots": [{"id": "global", "name": "全球重大事件", "children": []}],
            "items": [{"id": "n1", "title": "已抓好的新闻", "category_id": "global"}],
        }
    )
    posted = {}

    def fake_push(snapshot):
        posted["snapshot"] = snapshot

    monkeypatch.setattr("app.observatory.news_sync.push_snapshot_to_melina", fake_push)
    monkeypatch.setattr(
        "app.observatory.news_sync.list_subscriptions",
        lambda: {"version": 1, "subscriptions": [{"id": "bbc", "name": "BBC"}]},
    )
    publish_snapshot(repo)
    snap = posted["snapshot"]
    assert snap["observatory"]["items"][0]["title"] == "已抓好的新闻"
    assert snap["subscriptions"]["subscriptions"][0]["name"] == "BBC"
    assert [section["name"] for section in snap["summary"]["sections"]] == [
        "政治",
        "经济金融",
        "科技",
        "其他（环境、冲突、战争）",
        "小科技（订阅、开源项目、测评）",
    ]
    built = build_snapshot(repo)
    assert built["observatory"]["items"][0]["id"] == "n1"


def test_push_snapshot_posts_ingest_when_token_set(monkeypatch):
    from app.observatory import news_sync

    captured = {}

    class FakeResp:
        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=20):
        captured["url"] = req.full_url
        captured["token"] = req.headers.get("X-melina-news-token") or req.headers.get("X-Melina-News-Token")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResp()

    monkeypatch.setenv("MELINA_NEWS_INGEST_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("MELINA_CLOUD_NEWS_TOKEN", "news-token")
    monkeypatch.setattr(news_sync.urllib.request, "urlopen", fake_urlopen)
    news_sync.push_snapshot_to_melina(
        {
            "version": 1,
            "synced_at": "2026-12-24T15:00:00",
            "observatory": {"version": 1, "roots": [], "items": [{"id": "n1"}]},
            "subscriptions": {"version": 1, "subscriptions": []},
            "summary": {"sections": []},
        }
    )
    assert captured["url"] == "http://127.0.0.1:9/api/mobile/news/ingest"
    assert captured["body"]["observatory"]["items"][0]["id"] == "n1"
