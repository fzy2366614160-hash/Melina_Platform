# -*- coding: utf-8 -*-
"""多模态模型目录：前端本地 runtime 与远端 API 的唯一配置。

对话大模型仍在 agent/models.json。语音识别、生图登记在 agent/multimodal.json，
避免英语模块再写一套 STT Key。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict

from app.common.data_paths import agent_path, resolve_data_directory


def _defaults() -> Dict[str, Any]:
    return {
        "version": 1,
        "asr": {
            "provider": "local",
            "local": {
                "model": "base.en",
                "device": "cpu",
                "compute_type": "int8",
            },
            "remote": {
                "base_url": "",
                "api_key": "",
                "model": "whisper-1",
            },
        },
        "image": {
            "provider": "remote",
            "remote": {
                "base_url": "",
                "api_key": "",
                "model": "",
            },
        },
    }


def catalog_path() -> str:
    return agent_path(resolve_data_directory(), "multimodal.json")


def asr_download_root() -> str:
    root = os.path.join(resolve_data_directory(), "models", "faster-whisper")
    os.makedirs(root, exist_ok=True)
    return root


def _merge(base: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _legacy_remote_asr() -> Dict[str, str]:
    """英语设置里曾经单独写过的 STT。只在多模态目录还不存在时用来填远端。"""
    try:
        from app.apps.english_learning.config import load_config

        cfg = load_config()
    except Exception:
        return {}
    stt = cfg.get("stt") if isinstance(cfg.get("stt"), dict) else {}
    api_key = str(stt.get("api_key", "") or "").strip()
    base_url = str(stt.get("base_url", "") or "").strip()
    model = str(stt.get("model", "") or "").strip()
    if not (api_key or base_url or model):
        return {}
    return {
        "base_url": base_url,
        "api_key": api_key,
        "model": model or "whisper-1",
    }


def load_catalog() -> Dict[str, Any]:
    path = catalog_path()
    data = _defaults()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            if isinstance(raw, dict):
                data = _merge(data, raw)
        except Exception:
            data = _defaults()
    else:
        legacy = _legacy_remote_asr()
        if legacy.get("api_key"):
            data["asr"]["provider"] = "remote"
            data["asr"]["remote"] = _merge(data["asr"]["remote"], legacy)
    asr = data.setdefault("asr", {})
    if str(asr.get("provider") or "") not in ("local", "remote"):
        asr["provider"] = "local"
    image = data.setdefault("image", {})
    image["provider"] = "remote"
    return data


def save_catalog(catalog: Dict[str, Any]) -> None:
    path = catalog_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    merged = _merge(_defaults(), catalog if isinstance(catalog, dict) else {})
    merged["image"]["provider"] = "remote"
    if str(merged["asr"].get("provider") or "") not in ("local", "remote"):
        merged["asr"]["provider"] = "local"
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)


def asr_settings() -> Dict[str, Any]:
    asr = load_catalog().get("asr") or {}
    provider = str(asr.get("provider") or "local")
    if provider not in ("local", "remote"):
        provider = "local"
    local = asr.get("local") if isinstance(asr.get("local"), dict) else {}
    remote = asr.get("remote") if isinstance(asr.get("remote"), dict) else {}
    return {
        "provider": provider,
        "local": {
            "model": str(local.get("model") or "base.en").strip() or "base.en",
            "device": str(local.get("device") or "cpu").strip() or "cpu",
            "compute_type": str(local.get("compute_type") or "int8").strip() or "int8",
        },
        "remote": {
            "base_url": str(remote.get("base_url") or "").strip(),
            "api_key": str(remote.get("api_key") or "").strip(),
            "model": str(remote.get("model") or "").strip() or "whisper-1",
        },
    }


def image_settings() -> Dict[str, Any]:
    image = load_catalog().get("image") or {}
    remote = image.get("remote") if isinstance(image.get("remote"), dict) else {}
    return {
        "provider": "remote",
        "remote": {
            "base_url": str(remote.get("base_url") or "").strip(),
            "api_key": str(remote.get("api_key") or "").strip(),
            "model": str(remote.get("model") or "").strip(),
        },
    }
