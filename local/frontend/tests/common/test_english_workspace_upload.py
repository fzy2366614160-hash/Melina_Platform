"""英语工作区改完后，经 Melina 转到云端后端，不再把 Melina 当最终存放处。"""

import threading
import time

from app.common import data_sync_client


def test_schedule_english_upload_puts_workspace_through_melina(monkeypatch):
    calls = []
    done = threading.Event()

    def fake_upload(workspace):
        calls.append(workspace)
        done.set()
        return {"words": workspace.get("words") or []}

    monkeypatch.setattr(data_sync_client, "upload_english_workspace_to_cloud", fake_upload)
    monkeypatch.setattr(data_sync_client, "authorization_headers", lambda: {"Authorization": "Bearer test"})
    payload = {"version": 3, "words": [{"lemma": "apple"}]}
    data_sync_client.schedule_english_cloud_upload(payload, delay_sec=0.05)
    data_sync_client.schedule_english_cloud_upload(payload, delay_sec=0.05)
    assert done.wait(2)
    time.sleep(0.1)
    assert len(calls) == 1
    assert calls[0]["words"][0]["lemma"] == "apple"


def test_schedule_english_upload_skips_when_not_logged_in(monkeypatch):
    calls = []
    monkeypatch.setattr(data_sync_client, "upload_english_workspace_to_cloud", lambda workspace: calls.append(workspace))
    monkeypatch.setattr(data_sync_client, "authorization_headers", lambda: {})
    data_sync_client.schedule_english_cloud_upload({"version": 3, "words": []}, delay_sec=0.05)
    time.sleep(0.2)
    assert calls == []


def test_upload_english_workspace_targets_melina_forward_path(monkeypatch):
    seen = {}

    class FakeResponse:
        is_success = True
        status_code = 200

        def json(self):
            return {"version": 3, "words": [{"lemma": "pear"}]}

    class FakeClient:
        def __init__(self, timeout=60.0):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def put(self, url, headers=None, json=None):
            seen["url"] = url
            seen["json"] = json
            seen["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(data_sync_client, "auth_http_base", lambda: "http://melina.example")
    monkeypatch.setattr(data_sync_client, "authorization_headers", lambda: {"Authorization": "Bearer test"})
    monkeypatch.setattr(data_sync_client.httpx, "Client", FakeClient)
    saved = data_sync_client.upload_english_workspace_to_cloud({"version": 3, "words": [{"lemma": "pear"}]})
    assert seen["url"] == "http://melina.example/api/english-learning-workspace"
    assert seen["json"]["data"]["words"][0]["lemma"] == "pear"
    assert "/api/sync/mailbox/" not in seen["url"]
    assert saved["words"][0]["lemma"] == "pear"


def test_english_save_schedules_cloud_upload(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND_DATA_DIR", str(tmp_path))
    from app.common.storage import JsonStorage

    scheduled = []
    monkeypatch.setattr(
        "app.common.data_sync_client.schedule_english_cloud_upload",
        lambda workspace, delay_sec=None: scheduled.append(workspace),
    )
    storage = JsonStorage(str(tmp_path))
    storage._english_learning_backend.is_enabled = lambda: False
    storage.save_english_learning_workspace(
        {"version": 3, "words": [{"lemma": "apple"}]},
        background_remote=False,
    )
    assert scheduled and scheduled[0]["words"][0]["lemma"] == "apple"
    saved = storage._read_json(storage.english_learning_workspace_path, {})
    assert saved["words"][0]["lemma"] == "apple"


def test_mobile_english_surfaces_stay():
    from pathlib import Path

    root = Path(__file__).resolve().parents[4]
    html = (root / "app" / "site" / "m.html").read_text(encoding="utf-8")
    js = (root / "app" / "site" / "m.js").read_text(encoding="utf-8")
    for label in ("口语", "单词书", "词表", "阅读"):
        assert label in html
    assert "听力模式" in js
    assert "listen-toggle" in js
