"""桌面端访问本机数字人接口：上传视频、看进度、取形象和口型画面。"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

from app.common.backend_http_base import backend_http_base


class DigitalHumanClient:
    def __init__(self, base_url: str = "", timeout_sec: float = 20.0) -> None:
        self.base_url = (base_url or backend_http_base()).rstrip("/")
        self.timeout_sec = timeout_sec

    def start_avatar(self, persona_id: str, path: str) -> Dict[str, Any]:
        suffix = os.path.splitext(path)[1].lower() or ".mp4"
        with open(path, "rb") as handle:
            blob = handle.read()
        query = urllib.parse.urlencode({"persona_id": persona_id, "suffix": suffix})
        return self._send("POST", f"/api/digital-human/avatars?{query}", blob, "application/octet-stream", 60)

    def status(self, persona_id: str) -> Dict[str, Any]:
        return self._send("GET", f"/api/digital-human/avatars/{urllib.parse.quote(persona_id)}", None, "", 15)

    def preview(self, persona_id: str) -> bytes:
        return self._read(f"/api/digital-human/avatars/{urllib.parse.quote(persona_id)}/preview", 20)

    def render_speech(self, persona_id: str, wav_path: str) -> Dict[str, Any]:
        with open(wav_path, "rb") as handle:
            blob = handle.read()
        path = f"/api/digital-human/avatars/{urllib.parse.quote(persona_id)}/speech"
        return self._send("POST", path, blob, "audio/wav", 240)

    def frame(self, persona_id: str, index: int) -> bytes:
        path = f"/api/digital-human/avatars/{urllib.parse.quote(persona_id)}/speech-frames/{index}"
        return self._read(path, 20)

    def _send(self, method: str, path: str, blob: bytes | None, content_type: str, timeout: float) -> Dict[str, Any]:
        raw = self._read(path, timeout, method=method, blob=blob, content_type=content_type)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError as exc:
            raise RuntimeError("数字人接口没有返回结果") from exc
        if not isinstance(data, dict):
            raise RuntimeError("数字人接口没有返回结果")
        return data

    def _read(
        self,
        path: str,
        timeout: float,
        method: str = "GET",
        blob: bytes | None = None,
        content_type: str = "",
    ) -> bytes:
        from app.common.auth_session import authorization_headers

        headers = dict(authorization_headers())
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(self.base_url + path, data=blob, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(detail)
                detail = str(parsed.get("detail") or detail)
            except ValueError:
                detail = detail or exc.reason
            raise RuntimeError(str(detail)[:400] or "数字人接口失败") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError("连不上本机后端，数字人形象生成不了") from exc
