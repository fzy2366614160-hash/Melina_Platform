"""共享后端 HTTP JSON 客户端（urllib，统一 timeout / 基址）。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Union

from app.common.auth_session import authorization_headers
from app.common.backend_http_base import backend_http_base


def _api_headers() -> Dict[str, str]:
    headers = {"Content-Type": "application/json; charset=utf-8", **authorization_headers()}
    try:
        from app.common.product_access_loader import client_version

        headers["X-Melina-Client"] = client_version()
    except Exception:
        pass
    try:
        from app.common.auth_session import load_user

        user = load_user()
        username = str(user.get("username") or "").strip()
        if username:
            headers["X-Melina-User"] = username
            headers["X-Melina-Role"] = str(user.get("role") or "user")
    except Exception:
        pass
    return headers


class BackendHttpClient:
    def __init__(self, base_url: Optional[str] = None, timeout_sec: float = 5.0) -> None:
        self.base_url = (base_url or backend_http_base()).rstrip("/")
        self.timeout_sec = max(0.2, float(timeout_sec))

    def is_enabled(self) -> bool:
        return bool(self.base_url)

    def request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data: Optional[bytes] = None
        headers = _api_headers()
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url=url, data=data, method=method, headers=headers)
        t = self.timeout_sec if timeout_sec is None else max(0.2, float(timeout_sec))
        with urllib.request.urlopen(req, timeout=t) as resp:
            raw = resp.read().decode("utf-8")
            obj = json.loads(raw) if raw else {}
            if not isinstance(obj, dict):
                raise RuntimeError("backend response must be object")
            return obj

    @staticmethod
    def fetch_public_json(
        url: str, *, timeout_sec: float = 30.0, headers: Optional[dict] = None
    ) -> Union[Dict[str, Any], list]:
        """抓取任意公开 JSON URL（非 backend 基址）。"""
        hdrs = {"User-Agent": "Mozilla/5.0", **(headers or {})}
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=max(1.0, float(timeout_sec))) as resp:
            raw = resp.read().decode("utf-8")
            obj = json.loads(raw) if raw else {}
            if isinstance(obj, (dict, list)):
                return obj
            return {"data": obj}

    def request_json_strict(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout_sec: Optional[float] = None,
        not_found_detail: Optional[str] = None,
    ) -> Dict[str, Any]:
        """同 request_json，HTTP/网络错误转为 RuntimeError（供 API 客户端复用）。"""
        url = f"{self.base_url}{path}"
        data: Optional[bytes] = None
        headers = _api_headers()
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url=url, data=data, method=method, headers=headers)
        t = self.timeout_sec if timeout_sec is None else max(0.2, float(timeout_sec))
        try:
            with urllib.request.urlopen(req, timeout=t) as resp:
                raw = resp.read().decode("utf-8")
                obj = json.loads(raw) if raw else {}
                return obj if isinstance(obj, dict) else {}
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and not_found_detail:
                raise RuntimeError(not_found_detail) from exc
            body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body).get("detail", body)
            except json.JSONDecodeError:
                parsed = body or str(exc)
            if not isinstance(parsed, str):
                parsed = json.dumps(parsed, ensure_ascii=False)
            raise RuntimeError(f"HTTP {exc.code} {method} {url}\n{parsed}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"无法连接 backend（{url}）：{exc.reason}"
            ) from exc

    def request_api(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout_sec: Optional[float] = None,
    ):
        """同 request_json_strict，但允许返回数组（用户列表）。"""
        url = f"{self.base_url}{path}"
        data: Optional[bytes] = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url=url, data=data, method=method, headers=_api_headers())
        t = self.timeout_sec if timeout_sec is None else max(0.2, float(timeout_sec))
        try:
            with urllib.request.urlopen(req, timeout=t) as resp:
                raw = resp.read().decode("utf-8")
                obj = json.loads(raw) if raw else {}
                if isinstance(obj, (dict, list)):
                    return obj
                return {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body).get("detail", body)
            except json.JSONDecodeError:
                parsed = body or str(exc)
            if not isinstance(parsed, str):
                parsed = json.dumps(parsed, ensure_ascii=False)
            raise RuntimeError(f"HTTP {exc.code} {method} {url}\n{parsed}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"无法连接 backend（{url}）：{exc.reason}") from exc

    def request_json_safe(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout_sec: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        if not self.is_enabled():
            return None
        try:
            return self.request_json_strict(method, path, payload, timeout_sec=timeout_sec)
        except (RuntimeError, TimeoutError, ValueError):
            return None
