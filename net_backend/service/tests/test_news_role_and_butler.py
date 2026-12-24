import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.mobile_butler import butler_intent, match_project, parse_plan
from app.observatory.news_sync import apply_snapshot, build_snapshot
from app.observatory.role import backend_role, crawl_enabled
from app.repositories.json_repo import JsonRepository


def test_default_role_is_local_and_does_not_crawl(monkeypatch):
    monkeypatch.delenv("MELINA_BACKEND_ROLE", raising=False)
    monkeypatch.delenv("MELINA_RUNTIME", raising=False)
    assert backend_role() == "local"
    assert crawl_enabled() is False


def test_cloud_role_crawls(monkeypatch):
    monkeypatch.setenv("MELINA_BACKEND_ROLE", "cloud")
    assert crawl_enabled() is True


def test_apply_snapshot_writes_observatory_and_subscriptions(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    repo = JsonRepository(str(tmp_path / "news" / "observatory.json"), {"version": 1, "roots": [], "items": []})
    snapshot = {
        "observatory": {
            "version": 1,
            "roots": [{"id": "global", "name": "全球重大事件", "children": []}],
            "items": [{"id": "n1", "title": "已同步新闻", "category_id": "global"}],
        },
        "subscriptions": {
            "version": 1,
            "subscriptions": [{"id": "bbc", "name": "BBC", "enabled": True, "source_kind": "news", "fail_streak": 3}],
        },
    }
    apply_snapshot(repo, snapshot)
    saved = repo.load()
    assert saved["items"][0]["title"] == "已同步新闻"
    exported = build_snapshot(repo)
    assert exported["subscriptions"]["subscriptions"][0]["name"] == "BBC"
    assert [section["name"] for section in exported["summary"]["sections"]] == [
        "政治",
        "经济金融",
        "科技",
        "其他（环境、冲突、战争）",
        "小科技（订阅、开源项目、测评）",
    ]


def test_butler_matches_project_and_plan():
    projects = [{"id": "p1", "name": "洞察天下"}, {"id": "p2", "name": "英语"}]
    assert match_project("让洞察天下执行今晚的总结", projects)["id"] == "p1"
    assert parse_plan("让洞察天下执行今晚的总结", "洞察天下") == "今晚的总结"
    intent = butler_intent("让英语执行复习计划", projects)
    assert intent["matched"] is True
    assert intent["plan"] == "复习计划"
