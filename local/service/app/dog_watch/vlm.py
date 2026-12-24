"""视觉大模型调用（预标注 / 犯罪复核共用），经平台统一的 LlmGateway。

模型配置优先级：
  1. 环境变量 DOGWATCH_VLM_BASE_URL / DOGWATCH_VLM_API_KEY / DOGWATCH_VLM_MODEL
  2. backend/data/agent/models.json 中 base_url 含 dashscope 且填了 api_key 的条目
  3. 环境变量 DASHSCOPE_API_KEY（通义千问兼容接口）
  模型名取 DOGWATCH_VLM_MODEL，默认 qwen-vl-max
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

DEFAULT_VLM_MODEL = "qwen-vl-max"
DASHSCOPE_COMPAT_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _load_gateway_cls():
    # app.agent 包的 __init__ 会拉起整套 Agent Runtime；dog_watch 环境只需要网关本身
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "agent", "models", "llm_gateway.py")
    spec = importlib.util.spec_from_file_location("_dogwatch_llm_gateway", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.LlmGateway


def _models_json() -> List[dict]:
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    data_root = os.getenv("LLM_BACKEND_DATA_DIR", "").strip() or os.path.join(repo, "local", "data")
    p = os.path.join(data_root, "agent", "models.json")
    if not os.path.isfile(p):
        return []
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def vlm_settings(model_override: Optional[str] = None) -> Dict[str, str]:
    base = os.getenv("DOGWATCH_VLM_BASE_URL", "").strip()
    key = os.getenv("DOGWATCH_VLM_API_KEY", "").strip()
    model = model_override or os.getenv("DOGWATCH_VLM_MODEL", "").strip() or DEFAULT_VLM_MODEL
    if not (base and key):
        for m in _models_json():
            if "dashscope" in str(m.get("base_url", "")) and str(m.get("api_key") or "").strip():
                base = base or str(m["base_url"])
                key = key or str(m["api_key"]).strip()
                break
    if not key and os.getenv("DASHSCOPE_API_KEY", "").strip():
        key = os.getenv("DASHSCOPE_API_KEY", "").strip()
        base = base or DASHSCOPE_COMPAT_URL
    if not (base and key):
        raise RuntimeError(
            "未找到视觉模型 API Key：设置环境变量 DASHSCOPE_API_KEY（通义千问），"
            "或 DOGWATCH_VLM_BASE_URL + DOGWATCH_VLM_API_KEY（其他 OpenAI 兼容服务）"
        )
    return {"base_url": base, "api_key": key, "model": model}


def make_gateway(model_override: Optional[str] = None, timeout: float = 60.0):
    s = vlm_settings(model_override)
    cls = _load_gateway_cls()
    return cls(api_key=s["api_key"], base_url=s["base_url"], model=s["model"], temperature=0.1, timeout=timeout)


def image_data_url(img: np.ndarray, quality: int = 85) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("图片编码失败")
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def frame_grid(frames: List[np.ndarray], n: int = 6, cols: int = 3, cell: int = 256) -> np.ndarray:
    """均匀取 n 帧拼成网格（按时间从左到右、从上到下），每格左上角标序号。"""
    if not frames:
        raise ValueError("空片段")
    idx = np.linspace(0, len(frames) - 1, num=min(n, len(frames))).round().astype(int)
    cells = []
    for k, i in enumerate(idx):
        c = cv2.resize(frames[i], (cell, cell), interpolation=cv2.INTER_LINEAR)
        cv2.putText(c, str(k + 1), (8, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
        cells.append(c)
    while len(cells) % cols:
        cells.append(np.zeros_like(cells[0]))
    rows = [np.hstack(cells[r:r + cols]) for r in range(0, len(cells), cols)]
    return np.vstack(rows)


def parse_json_reply(text: str) -> Dict[str, Any]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError(f"模型未返回 JSON：{text[:200]!r}")
    return json.loads(m.group(0))


def ask_vision(gateway, prompt: str, images: List[np.ndarray], max_tokens: int = 300) -> Dict[str, Any]:
    content: List[Dict[str, Any]] = [{"type": "image_url", "image_url": {"url": image_data_url(im)}} for im in images]
    content.append({"type": "text", "text": prompt})
    resp = gateway.chat([{"role": "user", "content": content}], max_tokens=max_tokens)
    return parse_json_reply(resp.choices[0].message.content or "")
