"""桌面业务请求直连本机后端，登录仍走 Melina。"""

from app.common.backend_http_base import auth_http_base, backend_http_base


def test_business_api_stays_on_local_backend(monkeypatch):
    monkeypatch.delenv("LLM_BACKEND_URL", raising=False)
    monkeypatch.setenv("MELINA_AUTH_BASE", "http://melina.example")
    assert backend_http_base() == "http://127.0.0.1:8765"
    assert auth_http_base() == "http://melina.example"


def test_business_api_honors_local_override(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND_URL", "http://127.0.0.1:8767")
    assert backend_http_base() == "http://127.0.0.1:8767"
