"""简历材料总结、模板填空。模型调用留在后端，界面只送正文。"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from app.agent.jobs import run_job
from app.agent.shared_modules import load

_SUMMARY_SYSTEM = (
    "你把用户导入的个人材料整理成简历段落。"
    "只输出一个 JSON 对象，键为 skills、education、experience、projects、impression。"
    "每项是一段中文。材料里没有的信息用空字符串，不要编造公司、学校、时间或数字。"
    "合并重复句，保留材料中的事实。"
)


def summarize_material(text: str, llm_repo, personal_repo) -> Dict[str, Any]:
    body = str(text or "").strip()
    if len(body) < 8:
        return {"ok": False, "error": "文字太短，无法总结"}
    content = _ask(
        llm_repo,
        _SUMMARY_SYSTEM,
        "材料如下：\n" + body[:12000],
    )
    if not content.get("ok"):
        return content
    parsed = load("resume_import").parse_summary(str(content.get("text") or ""))
    if not parsed.get("ok"):
        return parsed
    store = load("personal_store")
    data = store.normalize(personal_repo.load())
    applied = load("resume_import").apply_summary(data, parsed["summary"])
    personal_repo.save(data)
    names = "、".join(applied.get("added") or []) or "没有新内容"
    return {"ok": True, "added": applied.get("added") or [], "message": f"已写入档案：{names}"}


def suggest_replacements(texts: List[Dict[str, Any]], llm_repo, personal_repo) -> Dict[str, Any]:
    store = load("personal_store")
    profile = store.normalize(personal_repo.load()).get("profile") or {}
    fields = load("resume_ppt").profile_fields(profile)
    if not any(fields.values()):
        return {"ok": False, "error": "档案还是空的，先导入材料或自己写一段"}
    joined = "\n".join(str(item.get("text") or "") for item in texts if isinstance(item, dict))
    if not joined.strip():
        return {"ok": False, "error": "模板里没有文字"}
    content = _ask(
        llm_repo,
        (
            "你在用户导入的 PPT 模板里注入简历，不改版式。"
            "只输出 JSON：{\"replacements\":[{\"old\":\"模板里的原句\",\"new\":\"写上简历后的句子\"}]}。"
            "old 必须是模板原文里连续出现的一段。没有把握就不要改。不要编造简历里没有的事实。"
        ),
        "简历：\n"
        + json.dumps(fields, ensure_ascii=False)
        + "\n\n模板原文：\n"
        + joined[:8000],
    )
    if not content.get("ok"):
        return content
    raw = str(content.get("text") or "")
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return {"ok": False, "error": "模型没有返回可写回模板的修改"}
    try:
        payload = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return {"ok": False, "error": "模型返回的模板修改不是 JSON"}
    rows = payload.get("replacements") if isinstance(payload, dict) else None
    kept = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        old = str(item.get("old") or "")
        new = str(item.get("new") or "")
        if len(old) >= 2 and new and old != new and old in joined:
            kept.append({"old": old, "new": new})
    if not kept:
        return {"ok": False, "error": "模型给出的修改对不上模板原文"}
    return {"ok": True, "replacements": kept}


def _ask(llm_repo, system: str, user: str) -> Dict[str, Any]:
    result = run_job(
        llm_repo,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        scene="简历",
        temperature=0.2,
        max_tokens=2000,
        role_id="sys_personal_butler",
    )
    if not result.get("ok"):
        error = str(result.get("error") or "模型调用失败")
        if "API Key" in error:
            error = "没有可用的模型密钥，请先在模型管理里保存"
        return {"ok": False, "error": error}
    text = str(result.get("text") or "").strip()
    if not text:
        return {"ok": False, "error": "模型没有返回内容"}
    return {"ok": True, "text": text}
