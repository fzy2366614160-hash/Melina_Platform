"""Cursor 桥接不把密钥写进响应，缺配置时直接说明。"""

from app.cursor_cloud import CursorCloudError, public_status, send_message


def test_status_without_key_does_not_invent_a_secret(monkeypatch):
    monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    monkeypatch.delenv("CURSOR_AGENT_ID", raising=False)
    monkeypatch.delenv("CURSOR_PROJECT_ID", raising=False)
    monkeypatch.setattr("app.cursor_cloud.read_local_config", lambda: {})
    body = public_status()
    assert body["key_configured"] is False
    assert body["ready"] is False
    assert "api_key" not in body
    dumped = str(body)
    assert "crsr_" not in dumped


def test_send_uses_bearer_and_returns_run_id(monkeypatch):
    monkeypatch.setenv("CURSOR_API_KEY", "crsr_test_secret")
    monkeypatch.setenv("CURSOR_AGENT_ID", "bc-test")
    seen = {}

    def fake(method, path, body=None):
        seen["method"] = method
        seen["path"] = path
        seen["body"] = body
        return {"run": {"id": "run-1", "status": "CREATING"}}

    monkeypatch.setattr("app.cursor_cloud.request_json", fake)
    result = send_message("你好", steer=False)
    assert seen["path"] == "/v1/agents/bc-test/runs"
    assert seen["body"] == {"prompt": {"text": "你好"}}
    assert result["run_id"] == "run-1"
    assert "crsr_test_secret" not in str(result)


def test_error_text_redacts_the_key(monkeypatch):
    monkeypatch.setenv("CURSOR_API_KEY", "crsr_test_secret")
    from app import cursor_cloud

    assert cursor_cloud._redact("bad crsr_test_secret here") == "bad [已隐藏] here"


def test_empty_local_file_is_not_a_key(monkeypatch, tmp_path):
    secret_file = tmp_path / "cursor_local.json"
    secret_file.write_text('{"api_key": "", "agent_id": "", "project_id": ""}\n', encoding="utf-8")
    monkeypatch.setenv("CURSOR_LOCAL_CONFIG", str(secret_file))
    monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    from app.cursor_cloud import api_key

    assert api_key() == ""


def test_save_local_key_does_not_echo_it(monkeypatch, tmp_path):
    secret_file = tmp_path / "cursor_local.json"
    secret_file.write_text('{"api_key": "", "agent_id": "", "project_id": ""}\n', encoding="utf-8")
    monkeypatch.setenv("CURSOR_LOCAL_CONFIG", str(secret_file))
    monkeypatch.delenv("CURSOR_API_KEY", raising=False)
    from app.cursor_cloud import connection_status, save_local_api_key

    saved = save_local_api_key("crsr_test_secret")
    assert saved["key_configured"] is True
    assert "crsr_test_secret" not in str(saved)
    assert "crsr_test_secret" not in str(connection_status())
    stored = secret_file.read_text(encoding="utf-8")
    assert "crsr_test_secret" in stored


def test_list_projects_hides_the_key(monkeypatch):
    monkeypatch.setenv("CURSOR_API_KEY", "crsr_test_secret")

    def fake(method, path, body=None):
        assert method == "GET"
        assert path.startswith("/v1/projects")
        return {
            "items": [
                {
                    "id": "bc-project",
                    "name": "Demo",
                    "status": "ACTIVE",
                    "coordinatorAgentId": "bc-project",
                }
            ]
        }

    monkeypatch.setattr("app.cursor_cloud.request_json", fake)
    from app.cursor_cloud import connection_status, list_projects

    listed = list_projects()
    assert listed["items"][0]["coordinator_agent_id"] == "bc-project"
    assert "crsr_test_secret" not in str(listed)
    assert connection_status()["key_configured"] is True
    assert "crsr_test_secret" not in str(connection_status())


def test_missing_target_raises_without_calling_network(monkeypatch):
    monkeypatch.setenv("CURSOR_API_KEY", "crsr_test_secret")
    monkeypatch.delenv("CURSOR_AGENT_ID", raising=False)
    monkeypatch.delenv("CURSOR_PROJECT_ID", raising=False)
    monkeypatch.setattr("app.cursor_cloud.read_local_config", lambda: {})

    def fail(*_args, **_kwargs):
        raise AssertionError("should not call Cursor")

    monkeypatch.setattr("app.cursor_cloud.request_json", fail)
    try:
        send_message("hi")
    except CursorCloudError as exc:
        assert exc.status == 503
        assert "agent_id" in exc.message
    else:
        raise AssertionError("expected CursorCloudError")
