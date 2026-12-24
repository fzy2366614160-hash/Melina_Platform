"""英语模块统一配置中心。

集中管理 LLM 配置（文本/多模态）、爬虫后端地址、TTS/OCR/STT 引擎配置。
未配置的字段为空字符串，相关功能会优雅降级并提示用户去配置。

用户需在此填写：
  1. LLM_API_KEY / LLM_BASE_URL / LLM_MODEL  —— 文本大模型（用于 AI 解析、每日计划等）
  2. MULTIMODAL_API_KEY / MULTIMODAL_BASE_URL / MULTIMODAL_MODEL —— 多模态大模型（用于截图 OCR 翻译）
  3. 语音识别在模型管理 → 多模态（agent/multimodal.json），不在本文件单独配 Key
  4. TTS_ENGINE —— 'edge-tts'（免费）或留空
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict


# ---------------------------------------------------------------------------
# 默认配置（占位 —— 请替换为真实值）
# ---------------------------------------------------------------------------

_DEFAULT_CONFIG: Dict[str, Any] = {
    "version": 1,

    # ---- 文本大模型（LLM）：集中由「模型管理应用」维护，本场景不再单独配置 ----
    # 统一通过 get_llm_config() / is_llm_ready() 读取模型管理应用当前激活模型。

    # ---- 多模态大模型（截图翻译 OCR）----
    "multimodal": {
        # TODO[用户配置]: 多模态模型用于截图翻译的 OCR + 翻译
        # 可复用文本模型的 key（若支持 vision，如 gpt-4o / qwen-vl-max）
        "api_key": "",          # ← 留空则复用 llm.api_key
        "base_url": "",         # ← 留空则复用 llm.base_url
        "model": "",            # ← 如 gpt-4o 或 qwen-vl-max
    },

    # ---- 语音识别 STT（口语评分；可选）----
    "stt": {
        # TODO[用户配置]: 用于口语录音转文字 + 评分
        # 可用 OpenAI Whisper API 或通义听悟
        "api_key": "",
        "base_url": "",
        "model": "",            # 如 whisper-1
    },

    # ---- TTS 引擎 ----
    "tts": {
        "engine": "edge-tts",   # 'edge-tts'（免费）或 '' 禁用
        "voice_en_us": "en-US-AriaNeural",
        "voice_en_uk": "en-GB-SoniaNeural",
    },

    # ---- 爬虫后端 ----
    # base_url 默认走 backend_http_base()（隧道 melina / DIRECT 本机）；
    # 仅在 config.json 显式填写时覆盖。空串表示使用平台基址。
    "crawler": {
        "base_url": "",
        "default_sources": ["youdao", "iciba"],
        "timeout": 30,
    },

    # ---- 全局划词/小窗口热键 ----
    "hotkeys": {
        "toggle_mini_window": "ctrl+alt+e",
        "screenshot_translate": "ctrl+alt+s",
        "record_audio": "ctrl+alt+r",
        "record_screen": "ctrl+alt+shift+r",
        "enable_selector": "ctrl+shift+d",
    },

    # ---- 录屏配置 ----
    "recorder": {
        # 录屏前是否自动启动摄像头预览（视频预启动机制）
        "prestart_camera": False,
        # 摄像头预览窗位置：'top-right' / 'bottom-right' / 'hidden'
        "camera_position": "top-right",
        # 录屏帧率
        "fps": 15,
        # 是否画中画合成摄像头
        "pip_overlay": True,
    },

    # ---- 每日测试配置 ----
    "daily": {
        # 每日复习单词数上限
        "review_count_per_day": 20,
        # 每日新词学习数
        "new_words_per_day": 10,
        # 每日听力材料数
        "listening_count": 5,
        # 是否生成每日口语题/写作题
        "generate_topics": True,
    },

    # ---- 前端功能开关（设置页可改）----
    "features": {
        "word_selection": True,
        "screenshot": True,
        "audio_record": True,
        "screen_record": True,
        "camera": False,
    },
}


# ---------------------------------------------------------------------------
# 配置文件读写
# ---------------------------------------------------------------------------

def _config_dir() -> str:
    """配置文件存放目录：仓库根 backend/data/english_learning（禁止写 pyside/）。"""
    from app.common.data_paths import resolve_data_directory

    base = resolve_data_directory()
    cfg_dir = os.path.join(base, "english_learning")
    os.makedirs(cfg_dir, exist_ok=True)
    return cfg_dir


def _config_path() -> str:
    return os.path.join(_config_dir(), "config.json")


def load_config() -> Dict[str, Any]:
    """加载配置：先从文件读，不存在则用默认值并写入。"""
    path = _config_path()
    if not os.path.isfile(path):
        save_config(_DEFAULT_CONFIG)
        return dict(_DEFAULT_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        return dict(_DEFAULT_CONFIG)

    # 合并默认值（保证新字段有默认）
    merged = _deep_merge(dict(_DEFAULT_CONFIG), cfg)
    return merged


def save_config(cfg: Dict[str, Any]) -> None:
    path = _config_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in override.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


# ---------------------------------------------------------------------------
# 便捷访问
# ---------------------------------------------------------------------------

def _read_json_file(path: str, default: Any):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _central_model_config() -> Dict[str, Any]:
    """从「模型管理应用」读取当前激活模型的配置（LLM 集中管理，本场景不再单独配置）。

    模型管理应用将激活模型保存在 agent/config.json（current_model_id）+ agent/models.json。
    每个模型含 api_key / base_url / model_name。
    """
    try:
        from app.common.data_paths import agent_path, resolve_data_directory

        data_dir = resolve_data_directory()
        cfg = _read_json_file(agent_path(data_dir, "config.json"), {}) or {}
        models = _read_json_file(agent_path(data_dir, "models.json"), []) or []
        if isinstance(models, list):
            cur = str(cfg.get("current_model_id", "") or "")
            m = next((x for x in models if isinstance(x, dict) and str(x.get("id", "")) == cur), None)
            if m is None and models:
                m = models[0]
            if isinstance(m, dict):
                return {
                    "api_key": str(m.get("api_key", "") or "").strip(),
                    "base_url": str(m.get("base_url", "") or "").strip(),
                    "model": str(m.get("model_name", "") or "").strip(),
                    "temperature": 0.35,
                }
    except Exception:
        pass
    return {}


def get_llm_config() -> Dict[str, Any]:
    """返回当前文本大模型配置：直接取自模型管理应用的激活模型。"""
    return _central_model_config()


def get_multimodal_config() -> Dict[str, Any]:
    cfg = load_config()
    mm = dict(cfg.get("multimodal", {}))
    llm = get_llm_config()
    # 多模态留空时复用文本模型配置
    if not mm.get("api_key"):
        mm["api_key"] = llm.get("api_key", "")
    if not mm.get("base_url"):
        mm["base_url"] = llm.get("base_url", "")
    if not mm.get("model"):
        mm["model"] = llm.get("model", "")
    return mm


def get_stt_config() -> Dict[str, Any]:
    """兼容旧调用：返回多模态目录里的 ASR 配置，不再读英语设置里的 stt 块。"""
    from app.common.multimodal_store import asr_settings

    asr = asr_settings()
    remote = asr["remote"]
    return {
        "provider": asr["provider"],
        "api_key": remote.get("api_key", ""),
        "base_url": remote.get("base_url", ""),
        "model": remote.get("model", ""),
        "local_model": asr["local"].get("model", ""),
    }


def get_tts_config() -> Dict[str, Any]:
    return load_config().get("tts", {})


def get_crawler_config() -> Dict[str, Any]:
    """爬虫配置；base_url 空或遗留本机默认时回填 backend_http_base()。"""
    from app.common.backend_http_base import backend_http_base

    cfg = dict(load_config().get("crawler", {}) or {})
    base = str(cfg.get("base_url", "") or "").strip().rstrip("/")
    legacy_local = {"", "http://127.0.0.1:8765", "http://localhost:8765"}
    if base.lower() in {x.lower() for x in legacy_local}:
        cfg["base_url"] = backend_http_base()
    else:
        cfg["base_url"] = base
    return cfg


def get_hotkeys_config() -> Dict[str, Any]:
    return load_config().get("hotkeys", {})


def get_recorder_config() -> Dict[str, Any]:
    return load_config().get("recorder", {})


def get_daily_config() -> Dict[str, Any]:
    return load_config().get("daily", {})


def get_features_config() -> Dict[str, Any]:
    feat = load_config().get("features", {})
    if not isinstance(feat, dict):
        return {
            "word_selection": True,
            "screenshot": True,
            "audio_record": True,
            "screen_record": True,
            "camera": False,
        }
    return {
        "word_selection": bool(feat.get("word_selection", True)),
        "screenshot": bool(feat.get("screenshot", True)),
        "audio_record": bool(feat.get("audio_record", True)),
        "screen_record": bool(feat.get("screen_record", True)),
        "camera": bool(feat.get("camera", False)),
    }


def is_llm_ready() -> bool:
    """检查文本大模型是否已配置。"""
    c = get_llm_config()
    return bool(c.get("api_key") and c.get("model"))


def is_multimodal_ready() -> bool:
    """检查多模态模型是否已配置。"""
    c = get_multimodal_config()
    return bool(c.get("api_key") and c.get("model"))
