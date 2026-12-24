import json
import os
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _client(tmp_path, monkeypatch, token="news-token"):
    monkeypatch.setenv("MELINA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MELINA_CLOUD_NEWS_TOKEN", token)
    import importlib
    import mobile_news
    import settings

    importlib.reload(settings)
    importlib.reload(mobile_news)
    app = FastAPI()
    app.include_router(mobile_news.router)
    app.dependency_overrides[mobile_news.require_login] = lambda: {"username": "tester"}
    return TestClient(app), mobile_news


def test_mobile_news_reads_synced_snapshot_only(tmp_path, monkeypatch):
    client, mobile_news = _client(tmp_path, monkeypatch)
    empty = client.get("/api/mobile/news")
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["read_only"] is True

    payload = {
        "synced_at": "2026-12-24T11:00:00",
        "observatory": {
            "roots": [{"id": "global", "name": "全球重大事件", "children": [{"id": "g_politics", "name": "政治与地缘", "children": []}]}],
            "items": [
                {
                    "id": "n1",
                    "title": "多源新闻",
                    "category_id": "g_politics",
                    "source_claims": [
                        {"source": "甲", "title": "甲标题", "claim": "甲的说法"},
                        {"source": "乙", "title": "乙标题", "claim": "乙的说法"},
                    ],
                    "common_facts": ["两边都提到开会"],
                    "disagreements": ["时间说法不同"],
                    "single_source_claims": ["只有甲提到细节"],
                }
            ],
        },
        "subscriptions": {
            "subscriptions": [
                {"id": "bbc", "name": "BBC", "source_kind": "news", "enabled": True, "fail_streak": 3, "last_fetch_error": "超时"}
            ]
        },
        "summary": {
            "sections": [
                {"name": "政治", "text": "议会开会"},
                {"name": "经济金融", "text": "这一节暂无近几天的新闻。"},
                {"name": "科技", "text": "这一节暂无近几天的新闻。"},
                {"name": "其他（环境、冲突、战争）", "text": "这一节暂无近几天的新闻。"},
                {"name": "小科技（订阅、开源项目、测评）", "text": "这一节暂无近几天的新闻。"},
            ]
        },
    }
    denied = client.post("/api/mobile/news/ingest", json=payload)
    assert denied.status_code == 401
    ingested = client.post("/api/mobile/news/ingest", json=payload, headers={"X-Melina-News-Token": "news-token"})
    assert ingested.status_code == 200

    news = client.get("/api/mobile/news").json()
    assert news["roots"][0]["name"] == "全球重大事件"
    assert news["items"][0]["common_facts"] == ["两边都提到开会"]
    summary = client.get("/api/mobile/news/summary").json()
    assert [section["name"] for section in summary["sections"]] == [
        "政治",
        "经济金融",
        "科技",
        "其他（环境、冲突、战争）",
        "小科技（订阅、开源项目、测评）",
    ]
    subs = client.get("/api/mobile/news/subscriptions").json()
    assert subs["subscriptions"][0]["circuit_open"] is True
    assert subs["read_only"] is True
    stored = json.loads((tmp_path / "news" / "snapshot.json").read_text(encoding="utf-8"))
    assert stored["observatory"]["items"][0]["id"] == "n1"
    assert mobile_news._store_path().is_file()
