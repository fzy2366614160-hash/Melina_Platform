"""信息治理：来源权重、分级、低密度检测、地名归一化、条目字段补全。"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Tuple

# 地名 / 实体轻量归一化（可扩展）
_GEO_REPLACE: Tuple[Tuple[str, str], ...] = (
    (r"\bCopenhagen\b", "Denmark"),
    (r"\bcopenhagen\b", "Denmark"),
    (r"\b哥本哈根\b", "丹麦"),
    (r"\bKyiv\b", "Ukraine"),
    (r"\bKiev\b", "Ukraine"),
    (r"\bTaipei\b", "Taiwan"),
)

# 标题中的「低密度」措辞 → 触发降级
_LOW_DENSITY_TITLE_PHRASES = ("感到", "担忧", "可能", "分析认为", "或將", "或将", "恐", "擔憂", "担忧")

# 无具体事件：正文极短且无数字/无 URL 形态实体
_MIN_CONTENT_FOR_EVENT = 48


def normalize_geo_text(text: str) -> str:
    t = text or ""
    for pat, rep in _GEO_REPLACE:
        t = re.sub(pat, rep, t, flags=re.IGNORECASE)
    return t


def source_weight(source_name: str, feed_name_key: str = "") -> float:
    """BBC/Reuters=1.0，国内媒体=0.8，IT之家=0.6，其余默认 0.85。"""
    blob = f"{source_name} {feed_name_key}".lower()
    if "bbc" in blob or "reuters" in blob:
        return 1.0
    if "it之家" in blob or "ithome" in blob:
        return 0.6
    # 国内媒体（简中源、中国相关 bias）
    cn_markers = (
        "财新",
        "36kr",
        "36氪",
        "少数派",
        "sspai",
        "gov.cn",
        "中国",
        "新华网",
        "人民网",
        "澎湃",
        "观察者",
    )
    if any(m.lower() in blob for m in cn_markers):
        return 0.8
    if "cn_" in blob or "china" in blob or "cn" in blob:
        return 0.8
    return 0.85


def title_low_information_density(title: str) -> bool:
    t = title or ""
    return any(p in t for p in _LOW_DENSITY_TITLE_PHRASES)


def content_lacks_concrete_event(content: str) -> bool:
    c = (content or "").strip()
    if len(c) < _MIN_CONTENT_FOR_EVENT:
        return True
    if not re.search(r"\d", c) and len(c) < 120:
        return True
    return False


def should_downgrade_density(title: str, content: str) -> bool:
    return title_low_information_density(title) or content_lacks_concrete_event(content)


def base_level_from_score(score: float) -> str:
    if score >= 4.0:
        return "important"
    if score > 2.0:
        return "normal"
    return "low"


def downgrade_level(level: str) -> str:
    if level == "important":
        return "normal"
    if level == "normal":
        return "low"
    return "low"


def resolve_level(*, score: float, multi_source: bool, density_downgrade: bool) -> str:
    """多源≥2 → 至少 important；再按低密度规则降级。"""
    lvl = base_level_from_score(float(score or 0))
    if multi_source:
        lvl = "important"
    if density_downgrade:
        lvl = downgrade_level(lvl)
    if lvl not in ("important", "normal", "low"):
        return "normal"
    return lvl


def stable_event_id(members: List[Dict[str, Any]]) -> str:
    keys = []
    for m in members:
        if not isinstance(m, dict):
            continue
        u = str(m.get("url", "") or "").strip()
        t = str(m.get("title", "") or "").strip()[:80]
        keys.append(u or t)
    keys.sort()
    raw = "|".join(keys) or "empty"
    return "evt_" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]


def merged_source_labels(members: List[Dict[str, Any]]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for m in members:
        if not isinstance(m, dict):
            continue
        s = str(m.get("source", "") or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _claim_text(claim: Dict[str, Any]) -> str:
    title = str(claim.get("title", "") or "").strip()
    body = str(claim.get("claim", "") or "").strip()
    return f"{title} {body}".strip()


def _claim_tokens(text: str) -> set:
    blob = str(text or "")
    found = set()
    for num in re.findall(r"\d+(?:\.\d+)?%?", blob):
        found.add(num)
    for word in re.findall(r"[A-Za-z][A-Za-z0-9\-]{3,}", blob):
        found.add(word.casefold())
    for word in re.findall(r"[\u4e00-\u9fff]{2,}", blob):
        found.add(word)
    return found


def compare_source_claims(claims: List[Dict[str, Any]]) -> Dict[str, Any]:
    """按同一事件下的各来源说法生成共同事实、分歧和单源说法。"""
    rows = [c for c in claims if isinstance(c, dict)]
    sources = []
    seen = set()
    for row in rows:
        name = str(row.get("source", "") or "").strip() or "未知来源"
        if name not in seen:
            seen.add(name)
            sources.append(name)
    if len(sources) <= 1:
        only = []
        for row in rows:
            text = _claim_text(row)
            if text:
                only.append(text[:180])
        return {
            "cross_check": "单源，未交叉证实",
            "common_facts": [],
            "disagreements": [],
            "single_source_claims": only[:6],
        }

    token_sources: Dict[str, set] = {}
    numbers_by_source: Dict[str, set] = {}
    for row in rows:
        name = str(row.get("source", "") or "").strip() or "未知来源"
        tokens = _claim_tokens(_claim_text(row))
        numbers_by_source.setdefault(name, set()).update(x for x in tokens if any(ch.isdigit() for ch in x))
        for token in tokens:
            token_sources.setdefault(token, set()).add(name)

    common = sorted(token for token, owners in token_sources.items() if len(owners) >= 2)
    single = []
    for token, owners in token_sources.items():
        if len(owners) == 1 and (any(ch.isdigit() for ch in token) or len(token) >= 3):
            owner = next(iter(owners))
            single.append(f"{owner}：{token}")
    disagreements = []
    number_sets = [nums for nums in numbers_by_source.values() if nums]
    if len(number_sets) >= 2:
        union = set().union(*number_sets)
        shared_nums = set.intersection(*number_sets) if number_sets else set()
        diff = sorted(union - shared_nums)
        if diff:
            disagreements.append("数字不一致：" + "、".join(diff[:8]))
    titles = [str(row.get("title", "") or "").strip() for row in rows if str(row.get("title", "") or "").strip()]
    if len(set(titles)) >= 2:
        disagreements.append("各来源标题写法不同，需对照原句。")
    return {
        "cross_check": "",
        "common_facts": common[:12],
        "disagreements": disagreements[:6],
        "single_source_claims": single[:8],
    }


def ensure_item_fields(item: Dict[str, Any]) -> None:
    """为旧数据补全 level / 权重等字段（不删数据）。"""
    if not isinstance(item, dict):
        return
    title = str(item.get("title", "") or "")
    content = str(item.get("summary", "") or "") + " " + str((item.get("ai_summary") or {}).get("body", "") or "")
    sc = float(item.get("score", 0) or 0)
    src_c = int(item.get("source_count", 0) or 0)
    members = item.get("merge_members") if isinstance(item.get("merge_members"), list) else []
    multi = src_c >= 2 or len(members) >= 2
    den = should_downgrade_density(title, content)
    if item.get("level_manual"):
        pass
    elif str(item.get("level", "") or "").strip() not in ("important", "normal", "low"):
        item["level"] = resolve_level(score=sc, multi_source=multi, density_downgrade=den)
    if "source_weight" not in item:
        item["source_weight"] = source_weight(str(item.get("source", "") or ""), str(item.get("feed_name_key", "") or ""))
    if not str(item.get("event_cluster_id", "") or "").strip():
        if members:
            item["event_cluster_id"] = stable_event_id([x for x in members if isinstance(x, dict)])
        else:
            item["event_cluster_id"] = stable_event_id([item])
    if not str(item.get("source_kind") or "").strip():
        item["source_kind"] = str(item.get("source_type") or "news")
    if not isinstance(item.get("merged_sources"), list):
        if members:
            item["merged_sources"] = merged_source_labels([x for x in members if isinstance(x, dict)])
        else:
            item["merged_sources"] = merged_source_labels([item])
    claims = item.get("source_claims") if isinstance(item.get("source_claims"), list) else []
    if not claims:
        claims = [
            {
                "source": str(item.get("source", "") or ""),
                "url": str(item.get("article_url", "") or ""),
                "title": str(item.get("title", "") or ""),
                "claim": str(item.get("summary", "") or ""),
            }
        ]
    stance = compare_source_claims([c for c in claims if isinstance(c, dict)])
    item["cross_check"] = stance.get("cross_check") or ""
    item["common_facts"] = list(stance.get("common_facts") or [])
    item["disagreements"] = list(stance.get("disagreements") or [])
    item["single_source_claims"] = list(stance.get("single_source_claims") or [])
