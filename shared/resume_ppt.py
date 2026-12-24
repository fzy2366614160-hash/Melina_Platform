"""用户导入的 PPT 模板。占位符直接替换；其余原文交给模型改，再写回。"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

_KEYS = (
    ("skills", "我会什么"),
    ("education", "学历"),
    ("experience", "经历"),
    ("projects", "项目与成果"),
    ("impression", "总体印象"),
)


def profile_fields(profile: Dict[str, Any]) -> Dict[str, str]:
    data = profile if isinstance(profile, dict) else {}
    sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
    fields = {"impression": str(data.get("impression") or "").strip()}
    for key, _title in _KEYS:
        if key == "impression":
            continue
        raw = sections.get(key) if isinstance(sections.get(key), dict) else {}
        fields[key] = str((raw or {}).get("text") or "").strip()
    return fields


def read_shape_texts(path: str) -> List[Dict[str, Any]]:
    presentation = _open(path)
    rows: List[Dict[str, Any]] = []
    for slide_index, slide in enumerate(presentation.slides):
        for shape_index, shape in enumerate(slide.shapes):
            if not getattr(shape, "has_text_frame", False):
                continue
            text = str(shape.text_frame.text or "").strip()
            if text:
                rows.append({"slide": slide_index, "shape": shape_index, "text": text})
    return rows


def fill_template(
    src: str,
    dest: str,
    profile: Dict[str, Any],
    replacements: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    presentation = _open(src)
    fields = profile_fields(profile)
    count = _replace_placeholders(presentation, fields)
    if replacements:
        count += _replace_exact(presentation, replacements)
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    presentation.save(dest)
    return {"ok": True, "path": dest, "changed": count}


def _replace_placeholders(presentation, fields: Dict[str, str]) -> int:
    changed = 0
    for slide in presentation.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    updated = run.text
                    for key, value in fields.items():
                        token = "{{" + key + "}}"
                        if token in updated and value:
                            updated = updated.replace(token, value)
                    if updated != run.text:
                        run.text = updated
                        changed += 1
    return changed


def _replace_exact(presentation, replacements: List[Dict[str, Any]]) -> int:
    pairs = []
    for item in replacements or []:
        if not isinstance(item, dict):
            continue
        old = str(item.get("old") or "")
        new = str(item.get("new") or "")
        if len(old) >= 2 and new and old != new:
            pairs.append((old, new))
    changed = 0
    for slide in presentation.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    updated = run.text
                    for old, new in pairs:
                        if old in updated:
                            updated = updated.replace(old, new)
                    if updated != run.text:
                        run.text = updated
                        changed += 1
    return changed


def _open(path: str):
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise RuntimeError("未安装 python-pptx") from exc
    return Presentation(path)
