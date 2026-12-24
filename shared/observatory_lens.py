"""洞察天下望远镜：关注点、分层、关键词准入、导入校验、抓取熔断。

桌面端与后端共用。不发起网络请求。
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


WORLD_LENS_ID = "world-news"
TWIN_LENS_ID = "3d-twin"
UNCATEGORIZED_ID = "uncategorized"
FAIL_STREAK_LIMIT = 3

LAYER_LABELS: Dict[str, str] = {
    "academic": "学术源头",
    "oss": "开源工程",
    "vendor": "厂商与大会",
    "community": "社区与公众号",
}
CEILING_BY_LAYER: Dict[str, str] = {
    "academic": "evidence",
    "oss": "repro",
    "vendor": "engineering",
    "community": "signal",
}
CEILING_LABELS: Dict[str, str] = {
    "evidence": "证据",
    "repro": "可复现",
    "engineering": "工程参考",
    "signal": "信号",
}
LAYER_IDS = tuple(LAYER_LABELS.keys())


class LensImportError(ValueError):
    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [str(x) for x in errors if str(x).strip()]
        super().__init__("\n".join(self.errors))


def layer_label(layer_id: str) -> str:
    return LAYER_LABELS.get(str(layer_id or "").strip(), "")


def ceiling_label(ceiling: str) -> str:
    return CEILING_LABELS.get(str(ceiling or "").strip(), "")


def ceiling_for_layer(layer_id: str) -> str:
    return CEILING_BY_LAYER.get(str(layer_id or "").strip(), "signal")


def canonical_layers() -> List[Dict[str, str]]:
    return [
        {"id": lid, "name": LAYER_LABELS[lid], "ceiling": CEILING_BY_LAYER[lid]}
        for lid in LAYER_IDS
    ]


def _now_iso(now: Optional[datetime] = None) -> str:
    return (now or datetime.now()).isoformat(timespec="seconds")


def _parse_iso(raw: str) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _as_int(raw: Any, default: int = 0) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _keywords(raw: Any) -> List[str]:
    if isinstance(raw, str):
        parts = raw.replace("，", ",").replace("\n", ",").split(",")
    elif isinstance(raw, list):
        parts = [str(x) for x in raw]
    else:
        parts = []
    out: List[str] = []
    seen = set()
    for part in parts:
        key = str(part or "").strip()
        if not key:
            continue
        marker = key.casefold()
        if marker in seen:
            continue
        seen.add(marker)
        out.append(key)
    return out


def _new_category_id() -> str:
    return "cat_" + uuid.uuid4().hex[:8]


def uncategorized_node() -> Dict[str, Any]:
    return {"id": UNCATEGORIZED_ID, "name": "未分类", "system": True, "children": []}


def _normalize_category(raw: Any, seen: set) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    cid = str(raw.get("id") or "").strip() or _new_category_id()
    while cid in seen:
        cid = _new_category_id()
    seen.add(cid)
    children: List[Dict[str, Any]] = []
    nested = raw.get("children")
    if isinstance(nested, list):
        for child in nested:
            node = _normalize_category(child, seen)
            if node is not None:
                children.append(node)
    system = bool(raw.get("system")) or cid == UNCATEGORIZED_ID
    name = "未分类" if cid == UNCATEGORIZED_ID else (str(raw.get("name") or "").strip() or "未命名")
    return {"id": cid, "name": name, "system": system, "children": children}


def ensure_uncategorized(categories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for node in categories:
        if str(node.get("id") or "") == UNCATEGORIZED_ID:
            node["system"] = True
            node["name"] = "未分类"
            return categories
    categories.append(uncategorized_node())
    return categories


def world_categories() -> List[Dict[str, Any]]:
    return [
        {
            "id": "global",
            "name": "全球重大事件",
            "system": False,
            "children": [
                {"id": "g_politics", "name": "政治与地缘", "system": False, "children": []},
                {"id": "g_economy", "name": "宏观经济", "system": False, "children": []},
            ],
        },
        {
            "id": "ai",
            "name": "AI / 科技",
            "system": False,
            "children": [
                {"id": "ai_frontier", "name": "AI前沿", "system": False, "children": []},
                {"id": "opensource", "name": "开源动态", "system": False, "children": []},
                {"id": "product_update", "name": "产品更新", "system": False, "children": []},
            ],
        },
        {
            "id": "biz",
            "name": "商业 / 公司",
            "system": False,
            "children": [
                {"id": "biz_market", "name": "市场与资本", "system": False, "children": []},
                {"id": "biz_corp", "name": "大公司动态", "system": False, "children": []},
            ],
        },
        uncategorized_node(),
    ]


def twin_categories() -> List[Dict[str, Any]]:
    return [
        {"id": "gen3d", "name": "3D 生成", "system": False, "children": []},
        {"id": "twin", "name": "数字孪生", "system": False, "children": []},
        {"id": "sim", "name": "仿真", "system": False, "children": []},
        {"id": "web3d", "name": "Web3D", "system": False, "children": []},
        uncategorized_node(),
    ]


def twin_starter_sources() -> List[Dict[str, Any]]:
    """3D 模板源。默认停用，测通后再打开。"""
    rows = [
        ("arXiv cs.CV", "https://rss.arxiv.org/rss/cs.CV", "academic", "paper"),
        ("arXiv cs.GR", "https://rss.arxiv.org/rss/cs.GR", "academic", "paper"),
        ("arXiv cs.RO", "https://rss.arxiv.org/rss/cs.RO", "academic", "paper"),
        ("Nerfstudio releases", "https://github.com/nerfstudio-project/nerfstudio/releases.atom", "oss", "oss"),
        ("NVIDIA Blog", "https://blogs.nvidia.com/feed/", "vendor", "vendor"),
    ]
    return [
        {
            "name": name,
            "url": url,
            "layer_id": layer,
            "type": kind,
            "admit": "keyword",
            "enabled": False,
            "fetch_interval_minutes": 180,
        }
        for name, url, layer, kind in rows
    ]


def _starter_sources(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        layer = str(item.get("layer_id") or "community").strip()
        if layer not in LAYER_IDS:
            layer = "community"
        admit = str(item.get("admit") or "keyword").strip().lower()
        if admit not in ("all", "keyword"):
            admit = "keyword"
        out.append(
            {
                "name": str(item.get("name") or "").strip() or "未命名",
                "url": url,
                "layer_id": layer,
                "type": str(item.get("type") or "news").strip() or "news",
                "admit": admit,
                "enabled": bool(item.get("enabled", False)),
                "fetch_interval_minutes": max(5, _as_int(item.get("fetch_interval_minutes"), 180)),
            }
        )
    return out


def normalize_lens(raw: Any) -> Dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    lid = str(src.get("id") or "").strip() or ("lens-" + uuid.uuid4().hex[:8])
    seen: set = set()
    categories: List[Dict[str, Any]] = []
    incoming = src.get("categories")
    if isinstance(incoming, list):
        for item in incoming:
            node = _normalize_category(item, seen)
            if node is not None:
                categories.append(node)
    categories = ensure_uncategorized(categories)
    legacy = src.get("legacy_classifier")
    if legacy is None:
        legacy = lid == WORLD_LENS_ID
    return {
        "id": lid,
        "name": str(src.get("name") or "").strip() or "未命名望远镜",
        "keywords": _keywords(src.get("keywords")),
        "exclude_keywords": _keywords(src.get("exclude_keywords")),
        "legacy_classifier": bool(legacy),
        "categories": categories,
        "layers": canonical_layers(),
        "starter_sources": _starter_sources(src.get("starter_sources")),
    }


def world_lens() -> Dict[str, Any]:
    return normalize_lens(
        {
            "id": WORLD_LENS_ID,
            "name": "全球时事",
            "keywords": [],
            "exclude_keywords": ["娱乐", "明星", "八卦", "彩票", "绯闻", "搞笑"],
            "legacy_classifier": True,
            "categories": world_categories(),
            "starter_sources": [],
        }
    )


def twin_lens() -> Dict[str, Any]:
    return normalize_lens(
        {
            "id": TWIN_LENS_ID,
            "name": "3D 生成与数字孪生",
            "keywords": [
                "3D generation",
                "Gaussian Splatting",
                "NeRF",
                "OpenUSD",
                "digital twin",
                "simulation-ready",
                "articulated 3D",
                "physical AI",
                "高斯泼溅",
                "数字孪生",
            ],
            "exclude_keywords": [],
            "legacy_classifier": False,
            "categories": twin_categories(),
            "starter_sources": twin_starter_sources(),
        }
    )


def default_document() -> Dict[str, Any]:
    return {"version": 1, "active_lens_id": WORLD_LENS_ID, "lenses": [world_lens(), twin_lens()]}


def normalize_document(raw: Any) -> Dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    lenses: List[Dict[str, Any]] = []
    seen = set()
    incoming = src.get("lenses")
    if isinstance(incoming, list):
        for item in incoming:
            lens = normalize_lens(item)
            if lens["id"] in seen:
                continue
            seen.add(lens["id"])
            lenses.append(lens)
    if WORLD_LENS_ID not in seen:
        lenses.insert(0, world_lens())
    active = str(src.get("active_lens_id") or "").strip() or WORLD_LENS_ID
    ids = {str(x.get("id") or "") for x in lenses}
    if active not in ids:
        active = WORLD_LENS_ID
    return {"version": 1, "active_lens_id": active, "lenses": lenses}


def load_lenses(path: str) -> Dict[str, Any]:
    if not path or not os.path.isfile(path):
        return default_document()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return default_document()
    return normalize_document(raw)


def save_lenses(path: str, doc: Dict[str, Any]) -> Dict[str, Any]:
    payload = normalize_document(doc)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    return payload


def active_lens(doc: Dict[str, Any]) -> Dict[str, Any]:
    normalized = doc if isinstance(doc, dict) and isinstance(doc.get("lenses"), list) else normalize_document(doc)
    active_id = str(normalized.get("active_lens_id") or WORLD_LENS_ID)
    for lens in normalized.get("lenses") or []:
        if isinstance(lens, dict) and str(lens.get("id") or "") == active_id:
            return lens
    return world_lens()


def find_lens(doc: Dict[str, Any], lens_id: str) -> Optional[Dict[str, Any]]:
    for lens in (doc or {}).get("lenses") or []:
        if isinstance(lens, dict) and str(lens.get("id") or "") == str(lens_id or ""):
            return lens
    return None


def iter_categories(nodes: Iterable[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        yield node
        nested = node.get("children")
        if isinstance(nested, list):
            yield from iter_categories(nested)


def category_id_set(lens: Dict[str, Any]) -> set:
    return {str(node.get("id") or "") for node in iter_categories(lens.get("categories") or []) if node.get("id")}


def category_name(lens: Dict[str, Any], category_id: str) -> str:
    for node in iter_categories(lens.get("categories") or []):
        if str(node.get("id") or "") == str(category_id or ""):
            return str(node.get("name") or category_id)
    if str(category_id or "") == UNCATEGORIZED_ID:
        return "未分类"
    return str(category_id or "未分类")


def category_choices(lens: Dict[str, Any]) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []

    def walk(nodes: List[Dict[str, Any]], prefix: str) -> None:
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            name = str(node.get("name") or "未命名")
            label = name if not prefix else f"{prefix} / {name}"
            cid = str(node.get("id") or "")
            if cid:
                out.append((cid, label))
            children = node.get("children")
            if isinstance(children, list) and children:
                walk(children, label)

    walk(list(lens.get("categories") or []), "")
    return out


def subscription_lens_id(raw: Dict[str, Any]) -> str:
    return str((raw or {}).get("lens_id") or "").strip() or WORLD_LENS_ID


def stamp_subscription(raw: Dict[str, Any]) -> Dict[str, Any]:
    """镜头字段。不包含测通记录，调用方自行保留。"""
    src = raw if isinstance(raw, dict) else {}
    admit = str(src.get("admit") or "").strip().lower()
    if admit not in ("all", "keyword"):
        admit = "all"
    layer = str(src.get("layer_id") or "").strip()
    if layer not in LAYER_IDS:
        layer = "community"
    out: Dict[str, Any] = {
        "lens_id": subscription_lens_id(src),
        "layer_id": layer,
        "admit": admit,
        "fail_streak": max(0, _as_int(src.get("fail_streak"), 0)),
    }
    if src.get("last_fetch_at"):
        out["last_fetch_at"] = str(src.get("last_fetch_at") or "")
    if "last_fetch_ok" in src and src.get("last_fetch_ok") is not None:
        out["last_fetch_ok"] = bool(src.get("last_fetch_ok"))
    if src.get("last_fetch_error"):
        out["last_fetch_error"] = str(src.get("last_fetch_error") or "")[:200]
    return out


def item_lens_id(item: Dict[str, Any]) -> str:
    return str((item or {}).get("lens_id") or "").strip() or WORLD_LENS_ID


def find_hits(text: str, keywords: Sequence[str]) -> List[str]:
    blob = str(text or "").casefold()
    hits: List[str] = []
    seen = set()
    for key in keywords or []:
        token = str(key or "").strip()
        if not token:
            continue
        marker = token.casefold()
        if marker in seen or marker not in blob:
            continue
        seen.add(marker)
        hits.append(token)
    return hits


def admission(title: str, content: str, lens: Dict[str, Any], admit: str) -> Tuple[bool, List[str]]:
    """返回 (是否入库, 命中的关键词)。时事镜头不按关键词拦截。"""
    src = lens if isinstance(lens, dict) else {}
    if bool(src.get("legacy_classifier", True)):
        return True, []
    blob = f"{title or ''}\n{content or ''}"
    if find_hits(blob, src.get("exclude_keywords") or []):
        return False, []
    hits = find_hits(blob, src.get("keywords") or [])
    mode = str(admit or "keyword").strip().lower()
    if mode == "all":
        return True, hits
    if not (src.get("keywords") or []):
        return True, []
    return bool(hits), hits


def guess_category_id(title: str, content: str, lens: Dict[str, Any]) -> str:
    blob = f"{title or ''}\n{content or ''}".casefold()
    best_id = UNCATEGORIZED_ID
    best_len = 1
    for node in iter_categories((lens or {}).get("categories") or []):
        if bool(node.get("system")) or str(node.get("id") or "") == UNCATEGORIZED_ID:
            continue
        name = str(node.get("name") or "").strip()
        if len(name) < 2:
            continue
        if name.casefold() in blob and len(name) > best_len:
            best_id = str(node.get("id") or UNCATEGORIZED_ID)
            best_len = len(name)
    if best_id not in category_id_set(lens or {}):
        return UNCATEGORIZED_ID
    return best_id


def circuit_open(sub: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    streak = _as_int((sub or {}).get("fail_streak"), 0)
    if streak < FAIL_STREAK_LIMIT:
        return False
    last = _parse_iso(str((sub or {}).get("last_fetch_at") or ""))
    if last is None:
        return False
    moment = now or datetime.now()
    if last.tzinfo is not None and moment.tzinfo is None:
        moment = moment.replace(tzinfo=last.tzinfo)
    if last.tzinfo is None and moment.tzinfo is not None:
        last = last.replace(tzinfo=moment.tzinfo)
    interval = max(5, _as_int((sub or {}).get("fetch_interval_minutes"), 30)) * 4
    return moment < last + timedelta(minutes=interval)


def apply_fetch_result(
    sub: Dict[str, Any],
    ok: bool,
    error: str = "",
    now_iso: str = "",
) -> Dict[str, Any]:
    sub["last_fetch_at"] = now_iso or _now_iso()
    sub["last_fetch_ok"] = bool(ok)
    if ok:
        sub["fail_streak"] = 0
        sub["last_fetch_error"] = ""
    else:
        sub["fail_streak"] = max(0, _as_int(sub.get("fail_streak"), 0)) + 1
        sub["last_fetch_error"] = str(error or "")[:200]
    return sub


def subs_for_lens(subscriptions: Sequence[Dict[str, Any]], lens_id: str, *, enabled_only: bool = True) -> List[Dict[str, Any]]:
    target = str(lens_id or "").strip() or WORLD_LENS_ID
    out: List[Dict[str, Any]] = []
    for sub in subscriptions or []:
        if not isinstance(sub, dict):
            continue
        if enabled_only and not bool(sub.get("enabled", True)):
            continue
        if not str(sub.get("url") or "").strip():
            continue
        if subscription_lens_id(sub) != target:
            continue
        out.append(sub)
    return out


def _category_errors(nodes: Any, seen: List[str], errors: List[str]) -> None:
    if nodes is None:
        return
    if not isinstance(nodes, list):
        errors.append("分类必须是数组")
        return
    for node in nodes:
        if not isinstance(node, dict):
            errors.append("分类不是对象")
            continue
        cid = str(node.get("id") or "").strip()
        if not cid:
            errors.append("分类 id 为空")
        elif cid in seen:
            errors.append(f"分类 id 重复：{cid}")
        else:
            seen.append(cid)
        _category_errors(node.get("children"), seen, errors)


def validate_import(payload: Any) -> List[str]:
    errors: List[str] = []
    if not isinstance(payload, dict):
        return ["文件不是 JSON 对象"]
    kind = payload.get("kind")
    if kind not in (None, "", "observatory_lens"):
        errors.append("kind 必须是 observatory_lens")
    lens = payload.get("lens")
    if not isinstance(lens, dict):
        errors.append("缺少 lens")
        return errors
    if not str(lens.get("id") or "").strip():
        errors.append("镜头 id 为空")
    if not str(lens.get("name") or "").strip():
        errors.append("镜头名称为空")
    _category_errors(lens.get("categories"), [], errors)
    subs = payload.get("subscriptions") if "subscriptions" in payload else []
    if subs is None:
        subs = []
    if not isinstance(subs, list):
        errors.append("subscriptions 必须是数组")
        return errors
    urls: List[str] = []
    for index, sub in enumerate(subs, start=1):
        if not isinstance(sub, dict):
            errors.append(f"第 {index} 条源不是对象")
            continue
        url = str(sub.get("url") or "").strip()
        if not url:
            errors.append(f"第 {index} 条源 URL 为空")
        else:
            key = url.casefold()
            if key in urls:
                errors.append(f"文件内 URL 重复：{url}")
            else:
                urls.append(key)
        layer = str(sub.get("layer_id") or "community").strip() or "community"
        if layer not in LAYER_IDS:
            errors.append(f"层不存在：{layer}")
    return errors


def merge_import(
    doc: Dict[str, Any],
    subscriptions: List[Dict[str, Any]],
    payload: Any,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    """整份校验通过后才返回新文档。同镜头 URL 已存在则跳过该源。"""
    errors = validate_import(payload)
    if errors:
        raise LensImportError(errors)
    incoming = normalize_lens(payload.get("lens") or {})
    base = normalize_document(doc)
    lenses: List[Dict[str, Any]] = []
    replaced = False
    for lens in base.get("lenses") or []:
        if str(lens.get("id") or "") == incoming["id"]:
            lenses.append(incoming)
            replaced = True
        else:
            lenses.append(lens)
    if not replaced:
        lenses.append(incoming)
    merged_doc = normalize_document(
        {"version": 1, "active_lens_id": base.get("active_lens_id"), "lenses": lenses}
    )
    existing = {
        str(sub.get("url") or "").strip().casefold()
        for sub in subscriptions
        if isinstance(sub, dict) and subscription_lens_id(sub) == incoming["id"]
    }
    new_subs = [dict(sub) for sub in subscriptions if isinstance(sub, dict)]
    added = 0
    skipped = 0
    for sub in payload.get("subscriptions") or []:
        url = str(sub.get("url") or "").strip()
        if url.casefold() in existing:
            skipped += 1
            continue
        row = dict(sub)
        row["id"] = str(uuid.uuid4())
        row["lens_id"] = incoming["id"]
        row.update(stamp_subscription(row))
        new_subs.append(row)
        existing.add(url.casefold())
        added += 1
    report = {"lens_id": incoming["id"], "replaced": replaced, "added": added, "skipped": skipped}
    return merged_doc, new_subs, report


def export_payload(lens: Dict[str, Any], subscriptions: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    lid = str((lens or {}).get("id") or "")
    rows = [dict(sub) for sub in subscriptions if isinstance(sub, dict) and subscription_lens_id(sub) == lid]
    return {"kind": "observatory_lens", "version": 1, "lens": normalize_lens(lens), "subscriptions": rows}
