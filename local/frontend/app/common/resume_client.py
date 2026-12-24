"""简历材料与 PPT 模板：读文件在本地，总结和改写走后端模型。"""

from __future__ import annotations

import json
import os
import shutil
from typing import Any, Dict

from app.common import shared_modules
from app.common.http_client import BackendHttpClient


def _template_state_path(data_dir: str) -> str:
    return os.path.join(data_dir, "resume", "template.json")


def remember_template(data_dir: str, path: str) -> str:
    folder = os.path.join(data_dir, "resume", "templates")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, os.path.basename(path) or "template.pptx")
    if os.path.abspath(path) != os.path.abspath(dest):
        shutil.copyfile(path, dest)
    os.makedirs(os.path.dirname(_template_state_path(data_dir)), exist_ok=True)
    with open(_template_state_path(data_dir), "w", encoding="utf-8") as fh:
        json.dump({"path": dest}, fh, ensure_ascii=False)
    return dest


def template_path(data_dir: str) -> str:
    path = _template_state_path(data_dir)
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        return ""
    candidate = str((saved or {}).get("path") or "")
    return candidate if os.path.isfile(candidate) else ""


def ingest_material(path: str) -> Dict[str, Any]:
    extracted = shared_modules.load("resume_import").extract_text(path)
    if not extracted.get("ok"):
        return extracted
    client = BackendHttpClient(timeout_sec=90)
    try:
        result = client.request_json_strict(
            "POST",
            "/api/resume/ingest",
            {"text": extracted["text"], "filename": extracted.get("filename") or ""},
            timeout_sec=90,
        )
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)}
    if extracted.get("clipped") and result.get("ok"):
        result["message"] = str(result.get("message") or "") + "（材料较长，只读了前一部分）"
    return result


def fill_saved_template(data_dir: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    src = template_path(data_dir)
    if not src:
        return {"ok": False, "error": "先导入一份 PPT 模板"}
    ppt = shared_modules.load("resume_ppt")
    dest = os.path.join(data_dir, "resume", "resume_filled.pptx")
    texts = ppt.read_shape_texts(src)
    joined = "\n".join(str(item.get("text") or "") for item in texts)
    replacements = None
    if "{{" not in joined:
        client = BackendHttpClient(timeout_sec=90)
        try:
            suggested = client.request_json_strict(
                "POST",
                "/api/resume/fill-template",
                {"texts": texts},
                timeout_sec=90,
            )
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc)}
        if not suggested.get("ok"):
            return suggested
        replacements = suggested.get("replacements") or []
    try:
        saved = ppt.fill_template(src, dest, profile, replacements)
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)}
    mode = "占位符" if replacements is None else "模型改写"
    return {"ok": True, "path": saved["path"], "message": f"已按{mode}写入 {saved['path']}"}
