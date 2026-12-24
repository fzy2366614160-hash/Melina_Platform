# -*- coding: utf-8 -*-
"""ASR 统一入口：按多模态目录走前端本地 runtime 或远端转写接口。"""

from __future__ import annotations

import os
from typing import Any, Dict

from app.common.asr.asr_process import asr_client
from app.common.asr.local_runtime import local_runtime
from app.common.multimodal_store import asr_settings


def probe_status() -> Dict[str, Any]:
    """检测当前 ASR 是否真能用。本地模式以权重已在本机为准。"""
    cfg = asr_settings()
    provider = cfg["provider"]
    if provider == "remote":
        remote = cfg["remote"]
        model = remote.get("model") or "whisper-1"
        if remote.get("api_key") and model:
            host = remote.get("base_url") or "默认 OpenAI 兼容地址"
            return {
                "ok": True,
                "provider": "remote",
                "detail": f"远端 API · {model} · {host}",
            }
        return {
            "ok": False,
            "provider": "remote",
            "detail": "未配置远端 ASR 的 API Key（模型管理 → 多模态）",
        }

    runtime = local_runtime()
    model_id = cfg["local"]["model"]
    err = runtime.package_error()
    if err:
        return {
            "ok": False,
            "provider": "local",
            "detail": "前端本地 runtime 不可用：未安装 faster-whisper（" + err + "）",
        }
    if runtime.is_loaded(model_id):
        return {
            "ok": True,
            "provider": "local",
            "detail": f"前端本地 · {model_id} · 已在内存",
        }
    if runtime.weights_present(model_id):
        return {
            "ok": True,
            "provider": "local",
            "detail": f"前端本地 · {model_id} · 权重已在本机，转写时载入内存",
        }
    return {
        "ok": False,
        "provider": "local",
        "detail": (
            f"本地 runtime 已安装，但还没有 {model_id} 权重。"
            "打开模型管理 → 多模态，点「下载并加载」。"
        ),
    }


def warm_local() -> str:
    """在独立子进程里加载模型，避免和 PySide 挤在同一个进程。"""
    return asr_client().warm()


def _remote_transcribe(path: str, language: str) -> Dict[str, Any]:
    remote = asr_settings()["remote"]
    api_key = remote.get("api_key") or ""
    if not api_key:
        return {
            "ok": False,
            "text": "",
            "error": "未配置远端 ASR API Key（模型管理 → 多模态）",
            "provider": "remote",
        }
    if not os.path.isfile(path):
        return {"ok": False, "text": "", "error": f"音频文件不存在：{path}", "provider": "remote"}
    base_url = str(remote.get("base_url") or "").strip().rstrip("/")
    if not base_url:
        base_url = "https://api.openai.com/v1"
    model = str(remote.get("model") or "").strip() or "whisper-1"
    url = f"{base_url}/audio/transcriptions"
    try:
        import httpx

        with open(path, "rb") as handle:
            files = {"file": (os.path.basename(path), handle, "application/octet-stream")}
            data = {"model": model, "language": language or "en"}
            headers = {"Authorization": f"Bearer {api_key}"}
            resp = httpx.post(url, headers=headers, data=data, files=files, timeout=60.0)
            resp.raise_for_status()
            body = resp.json()
        text = str(body.get("text", "") or "").strip()
        return {"ok": True, "text": text, "error": "", "provider": "remote", "language": language}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": str(exc), "provider": "remote"}


def transcribe_wav(path: str, language: str = "en") -> Dict[str, Any]:
    wav = str(path or "").strip()
    if not wav or not os.path.isfile(wav):
        return {"ok": False, "text": "", "error": f"音频文件不存在：{wav}", "provider": ""}
    cfg = asr_settings()
    if cfg["provider"] == "remote":
        return _remote_transcribe(wav, language)
    try:
        result = asr_client().transcribe(wav, language=language)
        if not str(result.get("text") or "").strip():
            result["ok"] = False
            result["error"] = result.get("error") or "本地模型没有识别出文本"
        return result
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": str(exc), "provider": "local"}
