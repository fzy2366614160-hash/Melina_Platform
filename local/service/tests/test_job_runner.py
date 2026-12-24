"""一次性作业：缺模型时报错，成功时解析 JSON 并记下用量。"""

from __future__ import annotations

from app.agent.jobs import run_job


class _Repo:
    def __init__(self, models):
        self.models = models
        self.logs = []

    def load(self):
        return {"models": self.models, "config": {"current_model_id": "m1"}, "logs": self.logs}

    def append_log(self, event, *, limit=800):
        self.logs.append(event)
        self.logs = self.logs[-limit:]


class _Usage:
    prompt_tokens = 2
    completion_tokens = 3
    total_tokens = 5


class _Resp:
    class _Choice:
        class _Msg:
            content = '{"score": 6}'

        message = _Msg()

    choices = [_Choice()]
    usage = _Usage()


def test_missing_model_does_not_call_gateway():
    called = {"n": 0}

    def chat(messages, max_tokens):
        called["n"] += 1
        return _Resp()

    result = run_job(_Repo([]), messages=[{"role": "user", "content": "hi"}], scene="测试", chat=chat)
    assert result["ok"] is False
    assert "API Key" in result["error"]
    assert called["n"] == 0


def test_job_parses_json_and_records_usage():
    repo = _Repo([{"id": "m1", "api_key": "k", "model_name": "qwen-plus", "base_url": "https://example.invalid"}])

    def chat(messages, max_tokens):
        assert messages[0]["role"] == "user"
        assert max_tokens == 400
        return _Resp()

    result = run_job(
        repo,
        messages=[{"role": "user", "content": "批改这篇作文"}],
        scene="英语学习",
        max_tokens=400,
        expect_json=True,
        chat=chat,
    )
    assert result["ok"] is True
    assert result["data"]["score"] == 6
    assert result["usage"]["total_tokens"] == 5
    assert repo.logs and repo.logs[-1]["scene"] == "英语学习"
    assert repo.logs[-1]["event"] == "llm_usage"


def test_job_uses_the_role_model():
    repo = _Repo([
        {"id": "m1", "api_key": "k", "model_name": "default-model", "base_url": "https://example.invalid"},
        {"id": "m-en", "api_key": "k2", "model_name": "english-model", "base_url": "https://example.invalid"},
    ])

    def load():
        return {
            "models": repo.models,
            "config": {"current_model_id": "m1"},
            "system_roles": [{"id": "sys_english_shakespeare", "model_id": "m-en"}],
            "logs": repo.logs,
        }

    repo.load = load
    result = run_job(
        repo,
        messages=[{"role": "user", "content": "check this sentence"}],
        scene="应用单词",
        role_id="sys_english_shakespeare",
        chat=lambda messages, max_tokens: _Resp(),
    )
    assert result["ok"] is True
    assert result["model"] == "english-model"
