"""个人系统：档案与印象、长期计划、数字人形象。

纯数据逻辑与工具定义，后端 ToolExecutor 与桌面本地 Agent 共用这一份。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

FACETS = {
    "work": "工作",
    "tasks": "任务习惯",
    "preferences": "喜好",
    "learning": "学习",
    "life": "生活",
}
# 档案页只展示这四段，像简历正文。生活和学习不放在这里。
SECTIONS = {
    "skills": "我会什么",
    "education": "学历",
    "experience": "经历",
    "projects": "项目与成果",
}
LIFE_FACETS = ("preferences", "learning", "life")
HORIZONS = ("长期", "年度", "季度", "月度")
STEP_STATUS = {"todo": "未开始", "doing": "进行中", "done": "已完成"}
EMOTIONS = {
    "calm": "端庄",
    "warm": "温和",
    "serious": "严肃",
    "lively": "活泼",
}
VOICES = (
    ("zh-CN-XiaoxiaoNeural", "晓晓"),
    ("zh-CN-YunxiNeural", "云希"),
    ("zh-CN-XiaoyiNeural", "晓伊"),
    ("zh-CN-YunjianNeural", "云健"),
    ("zh-CN-YunyangNeural", "云扬"),
)
DEFAULT_ROLE_ID = "sys_personal_butler"
_NOTE_LIMIT = 200


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def default_data() -> Dict[str, Any]:
    return {
        "version": 1,
        "profile": {
            "impression": "",
            "impression_history": [],
            "facets": {k: [] for k in FACETS},
        },
        "plans": [],
        "personas": [],
        "active_persona_id": "",
    }


def normalize(raw: Any) -> Dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    base = default_data()
    profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    facets = profile.get("facets") if isinstance(profile.get("facets"), dict) else {}
    out_facets: Dict[str, List[Dict[str, Any]]] = {}
    for key in FACETS:
        notes = facets.get(key)
        out_facets[key] = [n for n in notes if isinstance(n, dict)] if isinstance(notes, list) else []
    raw_sections = profile.get("sections") if isinstance(profile.get("sections"), dict) else {}
    sections: Dict[str, Dict[str, str]] = {}
    for key in SECTIONS:
        raw = raw_sections.get(key)
        if isinstance(raw, str):
            raw = {"text": raw}
        if not isinstance(raw, dict):
            raw = {}
        sections[key] = {
            "text": str(raw.get("text") or ""),
            "updated_at": str(raw.get("updated_at") or ""),
        }
    base["profile"] = {
        "impression": str(profile.get("impression") or ""),
        "impression_history": [
            h for h in (profile.get("impression_history") or []) if isinstance(h, dict)
        ][-20:],
        "facets": out_facets,
        "sections": sections,
    }
    base["plans"] = [p for p in (data.get("plans") or []) if isinstance(p, dict)]
    base["personas"] = [p for p in (data.get("personas") or []) if isinstance(p, dict)]
    base["active_persona_id"] = str(data.get("active_persona_id") or "")
    for key, value in data.items():
        if key not in base:
            base[key] = value
    return base


def _same(a: str, b: str) -> bool:
    return "".join(str(a).split()) == "".join(str(b).split())


def add_note(data: Dict[str, Any], facet: str, text: str, source: str = "ai") -> Dict[str, Any]:
    key = facet if facet in FACETS else "life"
    body = str(text or "").strip()
    if not body:
        return {"ok": False, "error": "text required"}
    notes = data["profile"]["facets"].setdefault(key, [])
    for note in notes:
        if _same(note.get("text", ""), body):
            return {"ok": True, "changed": False, "facet": key, "note_id": note.get("id"), "duplicate": True}
    note = {"id": _new_id("pn"), "text": body[:600], "source": source, "at": _now()}
    notes.append(note)
    if len(notes) > _NOTE_LIMIT:
        del notes[: len(notes) - _NOTE_LIMIT]
    return {"ok": True, "changed": True, "facet": key, "note_id": note["id"]}


def remove_note(data: Dict[str, Any], facet: str, note_id: str) -> bool:
    notes = data["profile"]["facets"].get(facet) or []
    keep = [n for n in notes if str(n.get("id")) != str(note_id)]
    data["profile"]["facets"][facet] = keep
    return len(keep) != len(notes)


def set_section(data: Dict[str, Any], key: str, text: str, *, mode: str = "append") -> Dict[str, Any]:
    """档案正文。append 只补没有的段落；replace 整段替换（用户自己编辑时用）。"""
    if key not in SECTIONS:
        return {"ok": False, "error": "unknown section"}
    body = str(text or "").strip()
    section = data["profile"]["sections"].setdefault(key, {"text": "", "updated_at": ""})
    old = str(section.get("text") or "").strip()
    if mode == "replace" and not body:
        if not old:
            return {"ok": True, "changed": False, "section": key}
        section["text"] = ""
        section["updated_at"] = _now()
        return {"ok": True, "changed": True, "section": key}
    if not body:
        return {"ok": False, "error": "text required"}
    if mode != "replace":
        if old and body in old:
            return {"ok": True, "changed": False, "duplicate": True, "section": key}
        body = (old + "\n" + body).strip() if old else body
    if body == old:
        return {"ok": True, "changed": False, "section": key}
    section["text"] = body[:8000]
    section["updated_at"] = _now()
    return {"ok": True, "changed": True, "section": key}


def set_impression(data: Dict[str, Any], text: str, source: str = "ai") -> Dict[str, Any]:
    body = str(text or "").strip()
    if not body:
        return {"ok": False, "error": "text required"}
    profile = data["profile"]
    old = profile.get("impression") or ""
    if old and not _same(old, body):
        hist = profile.setdefault("impression_history", [])
        hist.append({"text": old, "at": _now()})
        del hist[:-20]
    profile["impression"] = body[:2000]
    profile["impression_source"] = source
    profile["impression_at"] = _now()
    return {"ok": True, "changed": not _same(old, body)}


def _norm_steps(steps: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for raw in steps if isinstance(steps, list) else []:
        if isinstance(raw, str):
            raw = {"title": raw}
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()
        if not title:
            continue
        status = str(raw.get("status") or "todo")
        out.append(
            {
                "id": _new_id("ps"),
                "title": title,
                "detail": str(raw.get("detail") or ""),
                "due": str(raw.get("due") or "")[:10],
                "status": status if status in STEP_STATUS else "todo",
                "task_id": "",
            }
        )
    return out


def find_plan(data: Dict[str, Any], plan_id: str) -> Optional[Dict[str, Any]]:
    for plan in data.get("plans") or []:
        if str(plan.get("id")) == str(plan_id):
            return plan
    return None


def find_step(plan: Dict[str, Any], step_id: str) -> Optional[Dict[str, Any]]:
    for step in plan.get("steps") or []:
        if str(step.get("id")) == str(step_id):
            return step
    return None


def create_plan(
    data: Dict[str, Any],
    title: str,
    goal: str = "",
    horizon: str = "长期",
    steps: Any = None,
    source: str = "ai",
) -> Dict[str, Any]:
    name = str(title or "").strip()
    if not name:
        return {"ok": False, "error": "title required"}
    plan = {
        "id": _new_id("plan"),
        "title": name,
        "goal": str(goal or ""),
        "horizon": horizon if horizon in HORIZONS else "长期",
        "status": "active",
        "source": source,
        "created_at": _now(),
        "updated_at": _now(),
        "steps": _norm_steps(steps),
    }
    data.setdefault("plans", []).append(plan)
    return {"ok": True, "changed": True, "plan_id": plan["id"], "steps": len(plan["steps"])}


def add_steps(data: Dict[str, Any], plan_id: str, steps: Any) -> Dict[str, Any]:
    plan = find_plan(data, plan_id)
    if plan is None:
        return {"ok": False, "error": "plan not found"}
    new_steps = _norm_steps(steps)
    existing = {"".join(str(s.get("title")).split()) for s in plan.get("steps") or []}
    added = [s for s in new_steps if "".join(s["title"].split()) not in existing]
    plan.setdefault("steps", []).extend(added)
    plan["updated_at"] = _now()
    return {"ok": True, "changed": bool(added), "added": len(added)}


def update_step(
    data: Dict[str, Any], plan_id: str, step_id: str, status: str = "", detail: Optional[str] = None
) -> Dict[str, Any]:
    plan = find_plan(data, plan_id)
    if plan is None:
        return {"ok": False, "error": "plan not found"}
    step = find_step(plan, step_id)
    if step is None:
        return {"ok": False, "error": "step not found"}
    if status in STEP_STATUS:
        step["status"] = status
    if detail is not None:
        step["detail"] = str(detail)
    plan["updated_at"] = _now()
    steps = plan.get("steps") or []
    if steps and all(s.get("status") == "done" for s in steps):
        plan["status"] = "done"
    elif plan.get("status") == "done":
        plan["status"] = "active"
    return {"ok": True, "changed": True, "plan_status": plan["status"]}


def delete_plan(data: Dict[str, Any], plan_id: str) -> Dict[str, Any]:
    plans = data.get("plans") or []
    keep = [p for p in plans if str(p.get("id")) != str(plan_id)]
    if len(keep) == len(plans):
        return {"ok": False, "error": "plan not found"}
    data["plans"] = keep
    return {"ok": True, "changed": True}


def link_step_task(
    data: Dict[str, Any],
    plan_id: str,
    step_id: str,
    create_task: Callable[[Dict[str, Any]], Optional[str]],
    kind: str = "normal",
) -> Dict[str, Any]:
    plan = find_plan(data, plan_id)
    if plan is None:
        return {"ok": False, "error": "plan not found"}
    step = find_step(plan, step_id)
    if step is None:
        return {"ok": False, "error": "step not found"}
    if step.get("task_id"):
        return {"ok": True, "changed": False, "task_id": step["task_id"], "already": True}
    task_id = create_task(
        {
            "title": step.get("title") or "",
            "content": f"来自个人计划「{plan.get('title')}」。{step.get('detail') or ''}".strip(),
            "kind": kind if kind in ("company", "normal") else "normal",
            "project_name": "个人计划",
            "end_date": step.get("due") or "",
            "start_date": step.get("due") or "",
        }
    )
    if not task_id:
        return {"ok": False, "error": "任务系统没有创建成功"}
    step["task_id"] = str(task_id)
    if step.get("status") == "todo":
        step["status"] = "doing"
    plan["updated_at"] = _now()
    return {"ok": True, "changed": True, "task_id": str(task_id)}


def find_persona(data: Dict[str, Any], persona_id: str) -> Optional[Dict[str, Any]]:
    for p in data.get("personas") or []:
        if str(p.get("id")) == str(persona_id):
            return p
    return None


def active_persona(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    found = find_persona(data, data.get("active_persona_id") or "")
    if found is not None:
        return found
    personas = data.get("personas") or []
    return personas[0] if personas else None


def upsert_persona(data: Dict[str, Any], fields: Dict[str, Any]) -> Dict[str, Any]:
    pid = str(fields.get("id") or "")
    persona = find_persona(data, pid) if pid else None
    if persona is None:
        persona = {
            "id": pid or _new_id("persona"),
            "name": "管家",
            "role_id": DEFAULT_ROLE_ID,
            "emotion": "calm",
            "voice": VOICES[0][0],
            "portrait": "",
            "duties": "",
            "appearance": "",
            "created_at": _now(),
        }
        data.setdefault("personas", []).append(persona)
    for key in ("name", "role_id", "emotion", "voice", "portrait", "duties", "appearance"):
        if key in fields and fields[key] is not None:
            persona[key] = str(fields[key])
    if persona.get("emotion") not in EMOTIONS:
        persona["emotion"] = "calm"
    persona["updated_at"] = _now()
    if not data.get("active_persona_id"):
        data["active_persona_id"] = persona["id"]
    return persona


def delete_persona(data: Dict[str, Any], persona_id: str) -> bool:
    personas = data.get("personas") or []
    keep = [p for p in personas if str(p.get("id")) != str(persona_id)]
    data["personas"] = keep
    if data.get("active_persona_id") == persona_id:
        data["active_persona_id"] = keep[0]["id"] if keep else ""
    return len(keep) != len(personas)


def personas_from_roles(data: Dict[str, Any], roles: List[Dict[str, Any]]) -> int:
    """把已有系统角色各生成一个形象；已有形象绑定的角色跳过。"""
    taken = {str(p.get("role_id")) for p in data.get("personas") or []}
    count = 0
    for i, role in enumerate(roles):
        rid = str(role.get("id") or "")
        if not rid or rid in taken:
            continue
        upsert_persona(
            data,
            {
                "name": str(role.get("name") or rid),
                "role_id": rid,
                "voice": VOICES[i % len(VOICES)][0],
                "duties": str(role.get("prompt_template") or "")[:200],
            },
        )
        taken.add(rid)
        count += 1
    return count


def brief(data: Dict[str, Any], per_facet: int = 4) -> str:
    """注入每轮对话的个人印象摘要。"""
    profile = data.get("profile") or {}
    lines: List[str] = []
    impression = str(profile.get("impression") or "").strip()
    if impression:
        lines.append(f"总体印象：{impression[:600]}")
    for key, label in FACETS.items():
        notes = (profile.get("facets") or {}).get(key) or []
        if notes:
            recent = "；".join(str(n.get("text") or "")[:80] for n in notes[-per_facet:])
            lines.append(f"{label}：{recent}")
    active = [p for p in data.get("plans") or [] if p.get("status") == "active"]
    if active:
        lines.append("进行中的长期计划：" + "；".join(str(p.get("title")) for p in active[:6]))
    if not lines:
        return ""
    head = "【主任个人档案】（称呼用户为主任；新了解到的长期信息用 mcp_personal_add_note 记下）"
    return head + "\n" + "\n".join(lines)


def persona_block(persona: Optional[Dict[str, Any]], role_name: str = "") -> str:
    if not persona:
        return ""
    emotion = EMOTIONS.get(str(persona.get("emotion") or "calm"), "端庄")
    parts = [
        "【数字人形象】",
        f"- 名字：{persona.get('name') or '管家'}",
        f"- 情绪基调：{emotion}。回复语气保持这个基调，有温度但不浮夸。",
    ]
    if role_name:
        parts.append(f"- 绑定角色：{role_name}")
    if str(persona.get("duties") or "").strip():
        parts.append(f"- 负责的工作：{persona.get('duties')}")
    if str(persona.get("appearance") or "").strip():
        parts.append(f"- 形象设定：{persona.get('appearance')}")
    parts.append(
        "- 主任可能只通过你和平台打交道，不打开具体应用。"
        "需要查、建、改数据时直接调用工具完成，再用一两句话汇报结果。"
    )
    return "\n".join(parts)


def summary(data: Dict[str, Any], section: str = "all") -> Dict[str, Any]:
    out: Dict[str, Any] = {"ok": True}
    if section in ("all", "profile"):
        out["profile"] = data.get("profile")
    if section in ("all", "plans"):
        out["plans"] = data.get("plans")
    if section in ("all", "personas"):
        out["personas"] = [
            {k: p.get(k) for k in ("id", "name", "role_id", "emotion", "duties", "appearance")}
            for p in data.get("personas") or []
        ]
        out["active_persona_id"] = data.get("active_persona_id")
    return out


def _step_schema() -> Dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "detail": {"type": "string"},
                "due": {"type": "string", "description": "YYYY-MM-DD，可空"},
            },
            "required": ["title"],
        },
    }


def tool_definitions() -> List[Dict[str, Any]]:
    def fn(name: str, desc: str, props: Dict[str, Any], required: List[str]) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": {"type": "object", "properties": props, "required": required},
            },
        }

    facet_enum = {"type": "string", "enum": list(FACETS.keys())}
    return [
        fn(
            "mcp_personal_get",
            "读取主任的个人档案、长期计划或数字人形象。",
            {"section": {"type": "string", "enum": ["all", "profile", "plans", "personas"]}},
            [],
        ),
        fn(
            "mcp_personal_add_note",
            "把对主任新了解到的长期信息记进档案（工作/任务习惯/喜好/学习/生活）。只增补，重复的会自动忽略。",
            {"facet": facet_enum, "text": {"type": "string"}},
            ["facet", "text"],
        ),
        fn(
            "mcp_personal_set_impression",
            "更新你对主任的总体印象。旧印象会保留在历史里。",
            {"text": {"type": "string"}},
            ["text"],
        ),
        fn(
            "mcp_personal_update_section",
            "给主任档案的某一段补内容：我会什么、学历、经历、项目与成果。默认只追加，不删已有句子。",
            {
                "section": {"type": "string", "enum": list(SECTIONS.keys())},
                "text": {"type": "string"},
            },
            ["section", "text"],
        ),
        fn(
            "mcp_personal_plan_create",
            "新建长期计划并附上分步计划。",
            {
                "title": {"type": "string"},
                "goal": {"type": "string"},
                "horizon": {"type": "string", "enum": list(HORIZONS)},
                "steps": _step_schema(),
            },
            ["title"],
        ),
        fn(
            "mcp_personal_plan_add_steps",
            "给已有长期计划追加分步计划，同名步骤会跳过。",
            {"plan_id": {"type": "string"}, "steps": _step_schema()},
            ["plan_id", "steps"],
        ),
        fn(
            "mcp_personal_step_update",
            "更新分步计划的状态或说明。",
            {
                "plan_id": {"type": "string"},
                "step_id": {"type": "string"},
                "status": {"type": "string", "enum": list(STEP_STATUS.keys())},
                "detail": {"type": "string"},
            },
            ["plan_id", "step_id"],
        ),
        fn(
            "mcp_personal_step_to_task",
            "把某个分步计划建成任务系统里的任务，并互相关联。",
            {
                "plan_id": {"type": "string"},
                "step_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["normal", "company"]},
            },
            ["plan_id", "step_id"],
        ),
        fn(
            "mcp_personal_persona_update",
            "调整数字人形象的情绪基调、负责的工作或形象设定。",
            {
                "persona_id": {"type": "string", "description": "可空，表示当前形象"},
                "emotion": {"type": "string", "enum": list(EMOTIONS.keys())},
                "duties": {"type": "string"},
                "appearance": {"type": "string"},
            },
            [],
        ),
        fn(
            "mcp_personal_plan_delete",
            "删除长期计划。只有主任明确要求删除时才调用，必须 confirm=true。",
            {"plan_id": {"type": "string"}, "confirm": {"type": "boolean"}},
            ["plan_id", "confirm"],
        ),
    ]


TOOL_NAMES = tuple(t["function"]["name"] for t in tool_definitions())


def execute_tool(
    data: Dict[str, Any],
    name: str,
    args: Dict[str, Any],
    create_task: Optional[Callable[[Dict[str, Any]], Optional[str]]] = None,
) -> Tuple[Dict[str, Any], bool]:
    """返回 (结果, 是否需要保存)。"""
    a = args if isinstance(args, dict) else {}
    if name == "mcp_personal_get":
        return summary(data, str(a.get("section") or "all")), False
    if name == "mcp_personal_add_note":
        r = add_note(data, str(a.get("facet") or ""), str(a.get("text") or ""))
    elif name == "mcp_personal_set_impression":
        r = set_impression(data, str(a.get("text") or ""))
    elif name == "mcp_personal_update_section":
        r = set_section(data, str(a.get("section") or ""), str(a.get("text") or ""), mode="append")
    elif name == "mcp_personal_plan_create":
        r = create_plan(
            data,
            str(a.get("title") or ""),
            str(a.get("goal") or ""),
            str(a.get("horizon") or "长期"),
            a.get("steps"),
        )
    elif name == "mcp_personal_plan_add_steps":
        r = add_steps(data, str(a.get("plan_id") or ""), a.get("steps"))
    elif name == "mcp_personal_step_update":
        r = update_step(
            data,
            str(a.get("plan_id") or ""),
            str(a.get("step_id") or ""),
            str(a.get("status") or ""),
            a.get("detail") if "detail" in a else None,
        )
    elif name == "mcp_personal_step_to_task":
        if create_task is None:
            return {"ok": False, "error": "任务系统不可用"}, False
        r = link_step_task(
            data,
            str(a.get("plan_id") or ""),
            str(a.get("step_id") or ""),
            create_task,
            str(a.get("kind") or "normal"),
        )
    elif name == "mcp_personal_persona_update":
        persona = find_persona(data, str(a.get("persona_id") or "")) or active_persona(data)
        if persona is None:
            return {"ok": False, "error": "还没有数字人形象"}, False
        fields = {"id": persona["id"]}
        for key in ("emotion", "duties", "appearance"):
            if key in a:
                fields[key] = a.get(key)
        p = upsert_persona(data, fields)
        r = {"ok": True, "changed": True, "persona_id": p["id"], "emotion": p.get("emotion")}
    elif name == "mcp_personal_plan_delete":
        r = delete_plan(data, str(a.get("plan_id") or ""))
    else:
        return {"ok": False, "error": f"unknown tool {name}"}, False
    return r, bool(r.get("changed"))


def dumps(result: Dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False)
