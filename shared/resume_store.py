"""简历文字版：从个人档案正文导出，并校验「语义上只增不删」。

正式简历只收档案四段（我会什么、学历、经历、项目与成果）。
生活和学习不写进来。AI 给出的新全文如果让旧事实整句消失，就拒绝。
用户明确说了要删改时，带上原话，跳过这道检查。
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional

_SECTIONS = (
    ("skills", "我会什么"),
    ("education", "学历"),
    ("experience", "经历"),
    ("projects", "项目与成果"),
)
_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+.#-]{1,}|[\u4e00-\u9fff]{2,}|\d+(?:\.\d+)?")


def fact_units(text: str) -> List[str]:
    units: List[str] = []
    for raw in str(text or "").splitlines():
        line = raw.strip().lstrip("-").strip()
        if len(line) >= 4:
            units.append(line)
    return units


def _tokens(text: str) -> set:
    return set(_TOKEN.findall(text))


def coverage_gaps(old: str, new: str) -> List[str]:
    """旧事实里的词在新文中一个都不剩，就视为被删掉。"""
    fresh = _tokens(new)
    missing: List[str] = []
    for unit in fact_units(old):
        need = _tokens(unit)
        if need and not (need & fresh):
            missing.append(unit)
    return missing


def apply_edit(old: str, new: str, *, user_instruction: str = "") -> Dict[str, Any]:
    proposed = str(new or "").strip()
    if str(user_instruction or "").strip():
        return {"ok": True, "text": proposed, "skipped_check": True, "missing": []}
    gaps = coverage_gaps(old, proposed)
    if gaps:
        return {"ok": False, "error": "missing", "text": str(old or ""), "missing": gaps}
    return {"ok": True, "text": proposed, "skipped_check": False, "missing": []}


def profile_markdown(profile: Dict[str, Any]) -> str:
    data = profile if isinstance(profile, dict) else {}
    lines = ["# 个人档案", ""]
    impression = str(data.get("impression") or "").strip()
    if impression:
        lines.extend(["## 总体印象", "", impression, ""])
    sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
    for key, title in _SECTIONS:
        raw = sections.get(key) if isinstance(sections.get(key), dict) else {}
        body = str((raw or {}).get("text") or "").strip() or "（未填写）"
        lines.extend([f"## {title}", "", body, ""])
    return "\n".join(lines).rstrip() + "\n"


def resume_markdown(profile: Dict[str, Any]) -> str:
    """正式简历不含总体印象和生活记录。"""
    data = profile if isinstance(profile, dict) else {}
    sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
    lines = ["# 简历", ""]
    for key, title in _SECTIONS:
        raw = sections.get(key) if isinstance(sections.get(key), dict) else {}
        body = str((raw or {}).get("text") or "").strip()
        if not body:
            continue
        lines.extend([f"## {title}", "", body, ""])
    if len(lines) == 2:
        lines.append("（档案还是空的）")
    return "\n".join(lines).rstrip() + "\n"


def write_markdown(data_dir: str, profile: Dict[str, Any]) -> str:
    folder = os.path.join(data_dir, "resume")
    os.makedirs(folder, exist_ok=True)
    full_path = os.path.join(folder, "profile_full.md")
    resume_path = os.path.join(folder, "resume.md")
    with open(full_path, "w", encoding="utf-8") as fh:
        fh.write(profile_markdown(profile))
    with open(resume_path, "w", encoding="utf-8") as fh:
        fh.write(resume_markdown(profile))
    return folder


def week_key(day: date) -> str:
    iso = day.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def _state_path(data_dir: str) -> str:
    return os.path.join(data_dir, "resume", "state.json")


def load_state(data_dir: str) -> Dict[str, Any]:
    path = _state_path(data_dir)
    if not os.path.isfile(path):
        return {"last_week_key": "", "last_update_at": ""}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return raw if isinstance(raw, dict) else {"last_week_key": "", "last_update_at": ""}
    except (OSError, ValueError):
        return {"last_week_key": "", "last_update_at": ""}


def _save_state(data_dir: str, state: Dict[str, Any]) -> None:
    folder = os.path.join(data_dir, "resume")
    os.makedirs(folder, exist_ok=True)
    with open(_state_path(data_dir), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=2)


def work_additions(journal: List[Dict[str, Any]], since: str) -> List[str]:
    """只收工作记录，按日期接在上次更新之后。"""
    stamp = str(since or "")[:10]
    lines: List[str] = []
    for item in journal or []:
        if not isinstance(item, dict) or not item.get("work"):
            continue
        day = str(item.get("date") or item.get("at") or "")[:10]
        text = str(item.get("text") or item.get("note") or "").strip()
        if not text or (stamp and day and day < stamp):
            continue
        line = f"{day} {text}".strip()
        if line not in lines:
            lines.append(line)
    return lines


def run_weekly(
    data_dir: str,
    profile: Dict[str, Any],
    journal: List[Dict[str, Any]],
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """本周已经记过就不动。没有新的工作事实只盖周戳。有则追加到项目与成果。"""
    day = today or date.today()
    current = week_key(day)
    state = load_state(data_dir)
    if state.get("last_week_key") == current:
        return {"ok": True, "updated": False, "reason": "本周已检查"}
    since = str(state.get("last_update_at") or "")
    additions = work_additions(journal, since)
    state["last_week_key"] = current
    if not additions:
        _save_state(data_dir, state)
        return {"ok": True, "updated": False, "reason": "这周没有新的工作记录"}
    data = profile if isinstance(profile, dict) else {}
    sections = data.setdefault("sections", {})
    projects = sections.get("projects") if isinstance(sections.get("projects"), dict) else {"text": ""}
    old = str(projects.get("text") or "")
    extra = "\n".join(additions)
    merged = apply_edit(old, (old + "\n" + extra).strip() if old else extra)
    if not merged.get("ok"):
        _save_state(data_dir, state)
        return {"ok": False, "updated": False, "reason": "补丁会丢掉已有事实", "missing": merged.get("missing")}
    projects["text"] = merged["text"]
    projects["updated_at"] = datetime.now().isoformat(timespec="seconds")
    sections["projects"] = projects
    state["last_update_at"] = projects["updated_at"]
    _save_state(data_dir, state)
    write_markdown(data_dir, data)
    return {"ok": True, "updated": True, "added": additions}


def render_pptx(data_dir: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    """两套版式都从同一份简历正文生成。没装 python-pptx 时只说明原因。"""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except ImportError:
        return {"ok": False, "error": "未安装 python-pptx"}
    folder = os.path.join(data_dir, "resume")
    os.makedirs(folder, exist_ok=True)
    sections = []
    data = profile if isinstance(profile, dict) else {}
    raw_sections = data.get("sections") if isinstance(data.get("sections"), dict) else {}
    for key, title in _SECTIONS:
        raw = raw_sections.get(key) if isinstance(raw_sections.get(key), dict) else {}
        body = str((raw or {}).get("text") or "").strip()
        if body:
            sections.append((title, body))
    classic = _pptx_classic(Presentation, Inches, Pt, sections)
    compact = _pptx_compact(Presentation, Inches, Pt, sections)
    classic_path = os.path.join(folder, "resume_classic.pptx")
    compact_path = os.path.join(folder, "resume_compact.pptx")
    classic.save(classic_path)
    compact.save(compact_path)
    return {"ok": True, "classic": classic_path, "compact": compact_path}


def _pptx_classic(presentation_cls, inches, pt, sections: List[tuple]) -> Any:
    prs = presentation_cls()
    title = prs.slides.add_slide(prs.slide_layouts[0])
    title.shapes.title.text = "简历"
    blank = prs.slide_layouts[5] if len(prs.slide_layouts) > 5 else prs.slide_layouts[-1]
    for name, body in sections:
        slide = prs.slides.add_slide(blank)
        box = slide.shapes.add_textbox(inches(0.6), inches(0.4), inches(9), inches(6.5))
        frame = box.text_frame
        frame.word_wrap = True
        frame.text = name
        frame.paragraphs[0].font.size = pt(28)
        for line in body.splitlines():
            if not line.strip():
                continue
            para = frame.add_paragraph()
            para.text = line.strip()
            para.font.size = pt(16)
    return prs


def _pptx_compact(presentation_cls, inches, pt, sections: List[tuple]) -> Any:
    prs = presentation_cls()
    slide = prs.slides.add_slide(prs.slide_layouts[5] if len(prs.slide_layouts) > 5 else prs.slide_layouts[-1])
    box = slide.shapes.add_textbox(inches(0.5), inches(0.3), inches(9), inches(7))
    frame = box.text_frame
    frame.word_wrap = True
    frame.text = "简历"
    frame.paragraphs[0].font.size = pt(28)
    for name, body in sections:
        head = frame.add_paragraph()
        head.text = name
        head.font.size = pt(20)
        para = frame.add_paragraph()
        para.text = " ".join(body.split())[:400]
        para.font.size = pt(14)
    return prs
