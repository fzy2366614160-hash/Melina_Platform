"""洞察天下展示层：按来源的简化配色、与后端治理字段对齐（桌面端独立实现，避免依赖 backend 包）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


def _parse_iso(ts: str) -> Optional[datetime]:
    if not ts or not str(ts).strip():
        return None
    s = str(ts).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _lens_labels():
    from app.common.shared_modules import load

    mod = load("observatory_lens")
    return mod.LAYER_LABELS, mod.CEILING_LABELS


def layer_label(layer_id: str) -> str:
    try:
        layers, _ceilings = _lens_labels()
    except Exception:
        return ""
    return str(layers.get(str(layer_id or "").strip(), "") or "")


DESKTOP_SUMMARY_SECTIONS = (
    ("政治", "政治"),
    ("经济金融", "经济金融"),
    ("科技", "科技"),
    ("其他（环境、冲突、战争）", "其他"),
    ("小科技（订阅、开源项目、测评）", "小科技"),
)
EMPTY_SUMMARY_SECTION = "这一节暂无近几天的新闻。"


def format_desktop_summary(payload: Dict[str, Any]) -> str:
    """把总结接口的结果排成桌面可读文本。章节顺序固定。"""
    sections = payload.get("sections") if isinstance(payload, dict) else None
    by_name = {}
    if isinstance(sections, list):
        for section in sections:
            if isinstance(section, dict):
                by_name[str(section.get("name") or "")] = section
    lines = ["近几天新闻总结", ""]
    for api_name, title in DESKTOP_SUMMARY_SECTIONS:
        section = by_name.get(api_name) or by_name.get(title) or {}
        text = str(section.get("text") or "").strip()
        if not text:
            text = EMPTY_SUMMARY_SECTION
        lines.append(title)
        lines.append(text)
        lines.append("")
    return "\n".join(lines).strip()


def stance_view(item: Dict[str, Any]) -> Dict[str, Any]:
    """详情页对照：优先用刷新写入的字段，旧条目按来源数量给出单源说明。"""
    claims = item.get("source_claims") if isinstance(item.get("source_claims"), list) else []
    sources = []
    seen = set()
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        name = str(claim.get("source", "") or "").strip()
        if name and name not in seen:
            seen.add(name)
            sources.append(name)
    if not sources:
        name = str(item.get("source", "") or "").strip()
        if name:
            sources.append(name)
    stored = {
        "cross_check": str(item.get("cross_check", "") or ""),
        "common_facts": [str(x) for x in (item.get("common_facts") or []) if str(x).strip()],
        "disagreements": [str(x) for x in (item.get("disagreements") or []) if str(x).strip()],
        "single_source_claims": [str(x) for x in (item.get("single_source_claims") or []) if str(x).strip()],
    }
    if stored["cross_check"] or stored["common_facts"] or stored["disagreements"] or stored["single_source_claims"]:
        if len(sources) <= 1 and not stored["cross_check"]:
            stored["cross_check"] = "单源，未交叉证实"
        return stored
    if len(sources) <= 1:
        only = []
        for claim in claims:
            if not isinstance(claim, dict):
                continue
            text = str(claim.get("claim", "") or claim.get("title", "") or "").strip()
            if text:
                only.append(text[:180])
        if not only:
            text = str(item.get("summary", "") or item.get("title", "") or "").strip()
            if text:
                only.append(text[:180])
        return {
            "cross_check": "单源，未交叉证实",
            "common_facts": [],
            "disagreements": [],
            "single_source_claims": only[:6],
        }
    return {
        "cross_check": "",
        "common_facts": [],
        "disagreements": ["对照将在下次获取数据后按各来源摘要生成。"],
        "single_source_claims": [],
    }


def ceiling_label(ceiling: str) -> str:
    try:
        _layers, ceilings = _lens_labels()
    except Exception:
        return ""
    return str(ceilings.get(str(ceiling or "").strip(), "") or "")


def item_accent_border(item: Dict[str, Any]) -> str:
    """按来源/分类简化配色（非立场分析）。"""
    from app.apps.global_observatory import theme as go_theme

    cat = str(item.get("category_id", "") or "")
    tags = " ".join(str(t) for t in (item.get("tags") or []) if t).lower()
    title_blob = str(item.get("title", "") or "").lower()
    blob = f"{tags} {title_blob} {cat}"

    if any(k in blob for k in ("人权", "human right", "民权")):
        return go_theme.ACCENT_RIGHTS
    if cat.startswith("biz") or "商业" in blob or "公司" in blob or "市场" in blob:
        return go_theme.ACCENT_BIZ
    if "ai" in cat or "科技" in blob or "tech" in cat or "开源" in blob:
        return go_theme.ACCENT_TECH

    bias = str(item.get("source_bias", "") or item.get("feed_bias", "") or "").lower()
    src = str(item.get("source", "") or "").lower()
    if bias in ("middle_east",) or "al jazeera" in src or "中东" in blob:
        return go_theme.ACCENT_ME
    if bias in ("cn_market", "cn_tech", "official") or any(
        x in src for x in ("财新", "36", "少数派", "ithome", "之家", "人民", "新华", "澎湃")
    ):
        return go_theme.ACCENT_CN
    if bias in ("us_left", "us_right", "uk", "left", "eu", "neutral") or any(
        x in src for x in ("bbc", "reuters", "guardian", "cnn", "fox", "wired", "techcrunch")
    ):
        return go_theme.ACCENT_WEST
    return go_theme.ACCENT_DEFAULT


def dedupe_ai_summary_lines(headline: str, body: str) -> str:
    h = (headline or "").strip()
    b = (body or "").strip()
    if not h:
        return b
    if not b:
        return h
    if h in b or b.startswith(h):
        return b
    if b in h:
        return h
    if h == b:
        return h
    return f"{h}\n{b}"


def apply_source_hourly_display_cap(items: List[Dict[str, Any]], *, per_hour: int = 5) -> List[Dict[str, Any]]:
    """同一 source 在同一自然小时内最多保留 per_hour 条（已按时间新→旧排序更佳）。"""
    counts: Dict[Tuple[str, str], int] = {}
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        src = str(it.get("source", "") or "").strip() or "unknown"
        dt = _parse_iso(str(it.get("published_at", "") or ""))
        if dt is None:
            bucket = "na"
        else:
            bucket = dt.strftime("%Y%m%d%H")
        key = (src, bucket)
        if counts.get(key, 0) >= per_hour:
            continue
        counts[key] = counts.get(key, 0) + 1
        out.append(it)
    return out
