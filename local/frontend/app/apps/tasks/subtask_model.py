"""子任务结构化数据：迁移、权重、进度计算、序号与提交。"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional, Tuple

STATUS_COMPLETED = "completed"
STATUS_IN_PROGRESS = "in_progress"
STATUS_NOT_STARTED = "not_started"

STATUS_LABELS = {
    STATUS_COMPLETED: "已完成",
    STATUS_IN_PROGRESS: "进行中",
    STATUS_NOT_STARTED: "未开始",
}

STATUS_BORDER = {
    STATUS_COMPLETED: "#22C55E",
    STATUS_IN_PROGRESS: "#3B82F6",
    STATUS_NOT_STARTED: "#64748B",
}

# 工作流场景固定尺寸（30 列卡片宽 × 5 行卡片高）
CARD_W = 228
CARD_H = 132
SCENE_PAD = 48
SCENE_W = SCENE_PAD * 2 + CARD_W * 30
SCENE_H = SCENE_PAD * 2 + CARD_H * 5


def _new_subtask_id() -> str:
    return f"st_{uuid.uuid4().hex[:12]}"


def _new_edge_id() -> str:
    return f"se_{uuid.uuid4().hex[:10]}"


def normalize_subtask(raw: Dict[str, Any], index: int = 1) -> Dict[str, Any]:
    st = str(raw.get("status") or STATUS_NOT_STARTED)
    if st not in STATUS_LABELS:
        st = STATUS_NOT_STARTED
    try:
        w = int(raw.get("weight") or 0)
    except (TypeError, ValueError):
        w = 0
    seq_raw = raw.get("seq")
    seq: Optional[int]
    if seq_raw is None or str(seq_raw).strip() == "":
        seq = None
    else:
        try:
            seq = int(seq_raw)
        except (TypeError, ValueError):
            seq = None
    try:
        hours = float(raw.get("hours") or 0)
    except (TypeError, ValueError):
        hours = 0.0
    return {
        "id": str(raw.get("id") or _new_subtask_id()),
        "index": int(raw.get("index") or index),
        "seq": seq,
        "title": str(raw.get("title", "") or "").strip() or "未命名子任务",
        "status": st,
        "weight": max(0, min(100, w)),
        "hours": max(0.0, hours),
        "content": str(raw.get("content") or raw.get("description") or ""),
        "x": float(raw.get("x") or SCENE_PAD + ((index - 1) % 10) * (CARD_W + 20)),
        "y": float(raw.get("y") or SCENE_PAD + ((index - 1) // 10) * (CARD_H + 28)),
    }


def normalize_edge(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    fr = str(raw.get("from", "") or "").strip()
    to = str(raw.get("to", "") or "").strip()
    if not fr or not to or fr == to:
        return None
    return {
        "id": str(raw.get("id") or _new_edge_id()),
        "from": fr,
        "to": to,
        "dashed": bool(raw.get("dashed", False)),
    }


def migrate_outline_to_subtasks(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    outline = str(task.get("subtasks_outline", "") or "").strip()
    if not outline:
        return []
    out: List[Dict[str, Any]] = []
    for i, line in enumerate(outline.splitlines(), 1):
        t = line.strip()
        if not t:
            continue
        out.append(
            normalize_subtask(
                {
                    "title": t.lstrip("-•0123456789. ").strip() or t,
                    "status": STATUS_NOT_STARTED,
                    "weight": 0,
                    "seq": i,
                },
                index=i,
            )
        )
    if out and sum(s.get("weight", 0) for s in out) == 0:
        distribute_weights_evenly_on_list(out)
    return out


def distribute_weights_evenly_on_list(subs: List[Dict[str, Any]]) -> None:
    if not subs:
        return
    n = len(subs)
    base = 100 // n
    rem = 100 - base * n
    for i, s in enumerate(subs):
        s["weight"] = base + (1 if i < rem else 0)


def ensure_subtasks(task: Dict[str, Any]) -> bool:
    """确保 task 含 subtasks / subtask_edges；必要时从 outline 迁移。"""
    changed = False
    subs = task.get("subtasks")
    if not isinstance(subs, list):
        subs = []
        changed = True
    if not subs:
        migrated = migrate_outline_to_subtasks(task)
        if migrated:
            subs = migrated
            changed = True
    norm_subs: List[Dict[str, Any]] = []
    for i, s in enumerate(subs, 1):
        if isinstance(s, dict):
            norm_subs.append(normalize_subtask(s, index=i))
    if norm_subs != subs:
        changed = True
    task["subtasks"] = norm_subs
    for i, s in enumerate(task["subtasks"], 1):
        s["index"] = i
        if s.get("seq") is None:
            s["seq"] = i
            changed = True

    edges = task.get("subtask_edges")
    if not isinstance(edges, list):
        edges = []
        changed = True
    ids = {str(s.get("id", "")) for s in task["subtasks"]}
    norm_edges: List[Dict[str, Any]] = []
    for e in edges:
        if not isinstance(e, dict):
            continue
        ne = normalize_edge(e)
        if ne and ne["from"] in ids and ne["to"] in ids:
            norm_edges.append(ne)
    if norm_edges != edges:
        changed = True
    task["subtask_edges"] = norm_edges
    return changed


def total_weight(subtasks: List[Dict[str, Any]]) -> int:
    return sum(int(s.get("weight") or 0) for s in subtasks if isinstance(s, dict))


def weights_valid(subtasks: List[Dict[str, Any]]) -> bool:
    subs = [s for s in subtasks if isinstance(s, dict)]
    if not subs:
        return True
    return total_weight(subs) == 100


def progress_from_subtasks(subtasks: List[Dict[str, Any]]) -> int:
    if not subtasks:
        return 0
    done = 0
    for s in subtasks:
        if not isinstance(s, dict):
            continue
        if str(s.get("status")) == STATUS_COMPLETED:
            done += int(s.get("weight") or 0)
    return max(0, min(100, done))


def sync_parent_progress(task: Dict[str, Any]) -> None:
    subs = task.get("subtasks")
    if not isinstance(subs, list) or not subs:
        return
    pct = progress_from_subtasks(subs)
    task["progress"] = pct
    if pct < 100 and task.get("is_completed"):
        task["is_completed"] = False
        task["completed_at"] = None


def next_seq(task: Dict[str, Any]) -> int:
    ensure_subtasks(task)
    used = {int(s.get("seq")) for s in task.get("subtasks") or [] if isinstance(s, dict) and s.get("seq") is not None}
    n = 1
    while n in used:
        n += 1
    return n


def apply_seq_change(task: Dict[str, Any], subtask_id: str, new_seq: Optional[int]) -> None:
    """修改序号；若与已有冲突，将冲突者序号置空。"""
    ensure_subtasks(task)
    target = find_subtask(task, subtask_id)
    if target is None:
        return
    if new_seq is None:
        target["seq"] = None
        return
    new_seq = int(new_seq)
    for s in task.get("subtasks") or []:
        if not isinstance(s, dict):
            continue
        if str(s.get("id")) == str(subtask_id):
            continue
        if s.get("seq") == new_seq:
            s["seq"] = None
    target["seq"] = new_seq


def all_numbered_subtasks_completed(task: Dict[str, Any]) -> bool:
    """所有已设置序号的子任务均已完成。"""
    ensure_subtasks(task)
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return True
    numbered = [s for s in subs if s.get("seq") is not None]
    if not numbered:
        return False
    return all(str(s.get("status")) == STATUS_COMPLETED for s in numbered)


def can_complete_main_task(task: Dict[str, Any]) -> bool:
    ensure_subtasks(task)
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return True
    return all_numbered_subtasks_completed(task) and progress_from_subtasks(subs) >= 100


def complete_subtask(task: Dict[str, Any], subtask_id: str, *, hours: float = 0) -> Tuple[int, int]:
    """完成子任务，返回 (from_pct, to_pct) 供提交记录使用。"""
    ensure_subtasks(task)
    sub = find_subtask(task, subtask_id)
    if sub is None or str(sub.get("status")) == STATUS_COMPLETED:
        return int(task.get("progress") or 0), int(task.get("progress") or 0)
    from_pct = progress_from_subtasks(task.get("subtasks") or [])
    sub["status"] = STATUS_COMPLETED
    if hours > 0:
        sub["hours"] = hours
    to_pct = progress_from_subtasks(task.get("subtasks") or [])
    task["progress"] = to_pct
    sync_parent_progress(task)
    return from_pct, to_pct


def recalc_after_weight_change(task: Dict[str, Any], subtask_id: str) -> Optional[Tuple[int, int]]:
    """已完成子任务权重变更后，重算总进度并返回新的 (from, to) 用于更新提交记录。"""
    ensure_subtasks(task)
    sub = find_subtask(task, subtask_id)
    if sub is None or str(sub.get("status")) != STATUS_COMPLETED:
        return None
    old_pct = int(task.get("progress") or 0)
    sync_parent_progress(task)
    new_pct = int(task.get("progress") or 0)
    if new_pct == old_pct:
        return None
    return old_pct, new_pct


def subtask_tree_for_llm(task: Dict[str, Any]) -> Dict[str, Any]:
    """导出子任务树结构供大模型理解。"""
    ensure_subtasks(task)
    subs = subtasks_display_order(task)
    edges = task.get("subtask_edges") or []
    return {
        "nodes": [
            {
                "id": s.get("id"),
                "seq": s.get("seq"),
                "title": s.get("title"),
                "weight": s.get("weight"),
                "status": s.get("status"),
                "completed": str(s.get("status")) == STATUS_COMPLETED,
            }
            for s in subs
            if isinstance(s, dict)
        ],
        "edges": [
            {"from": e.get("from"), "to": e.get("to")}
            for e in edges
            if isinstance(e, dict)
        ],
    }


def add_subtask(
    task: Dict[str, Any],
    *,
    title: str = "新子任务",
    link_from_previous: bool = True,
) -> Dict[str, Any]:
    ensure_subtasks(task)
    subs: List[Dict[str, Any]] = task["subtasks"]
    prev_id = str(subs[-1].get("id", "")) if subs and link_from_previous else ""
    idx = len(subs) + 1
    seq_n = next_seq(task)
    st = normalize_subtask(
        {
            "title": title,
            "status": STATUS_NOT_STARTED,
            "weight": 0,
            "seq": seq_n,
            "x": SCENE_PAD + ((idx - 1) % 10) * (CARD_W + 20),
            "y": SCENE_PAD + ((idx - 1) // 10) * (CARD_H + 28),
        },
        index=idx,
    )
    subs.append(st)
    if prev_id:
        add_edge(task, prev_id, str(st["id"]))
    if subs and total_weight(subs) == 0:
        distribute_weights_evenly(task)
    return st


def subtasks_display_order(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    ensure_subtasks(task)
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return []
    edges = [e for e in (task.get("subtask_edges") or []) if isinstance(e, dict)]
    if not edges:
        return sorted(subs, key=lambda s: (s.get("seq") is None, int(s.get("seq") or 9999), int(s.get("index") or 0)))
    by_id = {str(s.get("id", "")): s for s in subs}
    incoming: Dict[str, List[str]] = {}
    outgoing: Dict[str, List[str]] = {}
    for e in edges:
        fr, to = str(e.get("from", "")), str(e.get("to", ""))
        if fr in by_id and to in by_id:
            outgoing.setdefault(fr, []).append(to)
            incoming.setdefault(to, []).append(fr)
    roots = [s for s in subs if str(s.get("id", "")) not in incoming]
    if not roots:
        roots = list(subs)
    roots.sort(key=lambda s: int(s.get("seq") or s.get("index") or 0))
    order: List[Dict[str, Any]] = []
    seen: set[str] = set()
    queue = [str(s["id"]) for s in roots]
    while queue:
        nid = queue.pop(0)
        if nid in seen or nid not in by_id:
            continue
        seen.add(nid)
        order.append(by_id[nid])
        children = sorted(outgoing.get(nid, []), key=lambda cid: int(by_id[cid].get("seq") or by_id[cid].get("index") or 0))
        for cid in children:
            if cid not in seen:
                queue.append(cid)
    for s in subs:
        sid = str(s.get("id", ""))
        if sid not in seen:
            order.append(s)
    return order


def remove_subtask(task: Dict[str, Any], subtask_id: str) -> None:
    ensure_subtasks(task)
    sid = str(subtask_id)
    task["subtasks"] = [s for s in task["subtasks"] if str(s.get("id")) != sid]
    task["subtask_edges"] = [
        e
        for e in task.get("subtask_edges") or []
        if isinstance(e, dict) and str(e.get("from")) != sid and str(e.get("to")) != sid
    ]
    for i, s in enumerate(task["subtasks"], 1):
        s["index"] = i


def find_subtask(task: Dict[str, Any], subtask_id: str) -> Optional[Dict[str, Any]]:
    for s in task.get("subtasks") or []:
        if isinstance(s, dict) and str(s.get("id")) == str(subtask_id):
            return s
    return None


def auto_layout_subtasks(task: Dict[str, Any]) -> None:
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return
    cols = 10
    for i, s in enumerate(subs):
        col = i % cols
        row = i // cols
        s["x"] = SCENE_PAD + col * (CARD_W + 20)
        s["y"] = SCENE_PAD + row * (CARD_H + 28)


def remove_edge(task: Dict[str, Any], edge_id: str) -> None:
    ensure_subtasks(task)
    eid = str(edge_id)
    task["subtask_edges"] = [
        e for e in (task.get("subtask_edges") or []) if isinstance(e, dict) and str(e.get("id")) != eid
    ]


def add_edge(task: Dict[str, Any], from_id: str, to_id: str, *, dashed: bool = False) -> None:
    ensure_subtasks(task)
    fr, to = str(from_id), str(to_id)
    if fr == to:
        return
    edges = task.setdefault("subtask_edges", [])
    if any(isinstance(e, dict) and str(e.get("from")) == fr and str(e.get("to")) == to for e in edges):
        return
    ne = normalize_edge({"from": fr, "to": to, "dashed": dashed})
    if ne:
        edges.append(ne)


def distribute_weights_evenly(task: Dict[str, Any]) -> None:
    subs = [s for s in (task.get("subtasks") or []) if isinstance(s, dict)]
    distribute_weights_evenly_on_list(subs)


def clamp_card_position(x: float, y: float) -> Tuple[float, float]:
    max_x = SCENE_W - CARD_W - SCENE_PAD
    max_y = SCENE_H - CARD_H - SCENE_PAD
    return max(float(SCENE_PAD), min(x, max_x)), max(float(SCENE_PAD), min(y, max_y))
