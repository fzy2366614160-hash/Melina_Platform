"""同事件聚类：优先 sentence-transformers 向量余弦相似度，失败时回退到字符级相似度。"""

from __future__ import annotations

import os
import re
import time
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from app.observatory.governance import normalize_geo_text

_MODEL = None
_MODEL_LOCK = None


def _get_lock():
    global _MODEL_LOCK
    if _MODEL_LOCK is None:
        import threading

        _MODEL_LOCK = threading.Lock()
    return _MODEL_LOCK


def _get_embed_model():
    global _MODEL
    with _get_lock():
        if _MODEL is not None:
            return _MODEL
        try:
            from sentence_transformers import SentenceTransformer

            name = os.getenv("OBS_EMBED_MODEL", "all-MiniLM-L6-v2")
            _MODEL = SentenceTransformer(name)
        except Exception:
            _MODEL = False  # type: ignore[assignment]
        return _MODEL


def _strip_for_fuzzy(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def normalize_event_url(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    text = text.split("#", 1)[0]
    if "?" in text:
        base, query = text.split("?", 1)
        kept = []
        for part in query.split("&"):
            key = part.split("=", 1)[0].strip().lower()
            if key.startswith("utm_") or key in {"fbclid", "gclid", "mc_cid", "mc_eid"}:
                continue
            if part:
                kept.append(part)
        text = base + (("?" + "&".join(kept)) if kept else "")
    return text.rstrip("/").casefold()


def title_norm(title: str) -> str:
    text = normalize_geo_text(str(title or "")).strip().lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*[\|\-–—]\s*[^|\-–—]{1,40}$", "", text).strip()
    return text


def extract_entities(text: str) -> set:
    blob = str(text or "")
    found = set()
    for num in re.findall(r"\d+(?:\.\d+)?%?", blob):
        found.add(num)
    for word in re.findall(r"[A-Za-z][A-Za-z0-9\-]{3,}", blob):
        found.add(word.casefold())
    for word in re.findall(r"[\u4e00-\u9fff]{3,}", blob):
        found.add(word)
    return found


def _item_time(item: Dict[str, Any]):
    raw = str(item.get("time_raw") or item.get("published_at") or "").strip()
    if not raw:
        return None
    text = raw.replace("Z", "+00:00")
    try:
        from datetime import datetime

        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            from datetime import datetime

            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def _within_hours(a: Dict[str, Any], b: Dict[str, Any], hours: float = 48.0) -> bool:
    ta = _item_time(a)
    tb = _item_time(b)
    if ta is None or tb is None:
        return True
    if ta.tzinfo is None and tb.tzinfo is not None:
        ta = ta.replace(tzinfo=tb.tzinfo)
    if tb.tzinfo is None and ta.tzinfo is not None:
        tb = tb.replace(tzinfo=ta.tzinfo)
    return abs((ta - tb).total_seconds()) <= hours * 3600.0


def _fallback_same_event(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ta = _strip_for_fuzzy(str(a.get("title", "") or ""))
    tb = _strip_for_fuzzy(str(b.get("title", "") or ""))
    if ta and tb and SequenceMatcher(None, ta, tb).ratio() >= 0.86:
        return True
    ca = _strip_for_fuzzy(str(a.get("content", "") or a.get("summary", "") or ""))[:220]
    cb = _strip_for_fuzzy(str(b.get("content", "") or b.get("summary", "") or ""))[:220]
    if ca and cb and SequenceMatcher(None, ca, cb).ratio() >= 0.82:
        return True
    return False


_STANDALONE_KINDS = {"review", "practice"}


def item_source_kind(item: Dict[str, Any]) -> str:
    kind = str((item or {}).get("source_kind") or (item or {}).get("source_type") or "").strip().lower()
    return kind or "news"


def clearly_same_event(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ua = normalize_event_url(str(a.get("url") or a.get("article_url") or ""))
    ub = normalize_event_url(str(b.get("url") or b.get("article_url") or ""))
    if ua and ub and ua == ub:
        return True
    ta = title_norm(str(a.get("title") or ""))
    tb = title_norm(str(b.get("title") or ""))
    return bool(ta and tb and ta == tb)


def same_event(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """URL、规范化标题、实体时间窗，或现有相似度。测评和经验帖只在明确同一事件时合并。"""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    if item_source_kind(a) in _STANDALONE_KINDS or item_source_kind(b) in _STANDALONE_KINDS:
        return clearly_same_event(a, b)
    ua = normalize_event_url(str(a.get("url") or a.get("article_url") or ""))
    ub = normalize_event_url(str(b.get("url") or b.get("article_url") or ""))
    if ua and ub and ua == ub:
        return True
    ta = title_norm(str(a.get("title") or ""))
    tb = title_norm(str(b.get("title") or ""))
    if ta and tb and ta == tb:
        return True
    ea = extract_entities(f"{a.get('title') or ''} {a.get('content') or a.get('summary') or ''}")
    eb = extract_entities(f"{b.get('title') or ''} {b.get('content') or b.get('summary') or ''}")
    shared = ea & eb
    numbered = {x for x in shared if any(ch.isdigit() for ch in x)}
    words = {x for x in shared if x not in numbered and len(x) >= 4}
    if numbered and words and _within_hours(a, b):
        return True
    return _fallback_same_event(a, b)


def _cosine_matrix(vecs: "Any") -> Optional["Any"]:
    try:
        import numpy as np

        m = np.array(vecs, dtype=np.float32)
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        norms[norms == 0] = 1e-8
        m = m / norms
        return m @ m.T
    except Exception:
        return None


def cluster_events_greedy(
    items: List[Dict[str, Any]],
    *,
    threshold: float = 0.85,
    deadline: Optional[float] = None,
) -> List[List[Dict[str, Any]]]:
    """将候选条目聚成多组；每组即一个「事件」。"""
    clean = [x for x in items if isinstance(x, dict)]
    if not clean:
        return []
    texts: List[str] = []
    for it in clean:
        title = normalize_geo_text(str(it.get("title", "") or ""))
        body = str(it.get("content", "") or "")[:400]
        texts.append(f"{title}\n{body}".strip())

    model = _get_embed_model()
    sim_ok = False
    cos_mat = None
    if model and model is not False and deadline is not None and time.perf_counter() < deadline - 2.0:
        try:
            emb = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
            cos_mat = _cosine_matrix(emb)
            sim_ok = cos_mat is not None
        except Exception:
            sim_ok = False

    clusters: List[List[Dict[str, Any]]] = []
    reps: List[int] = []

    for idx, it in enumerate(clean):
        if deadline is not None and time.perf_counter() >= deadline:
            clusters.append([it])
            continue
        placed = False
        if sim_ok and cos_mat is not None:
            try:
                for j, rep_idx in enumerate(reps):
                    if float(cos_mat[idx][rep_idx]) < threshold:
                        continue
                    rep = clean[rep_idx]
                    if item_source_kind(it) in _STANDALONE_KINDS or item_source_kind(rep) in _STANDALONE_KINDS:
                        if not clearly_same_event(it, rep):
                            continue
                    clusters[j].append(it)
                    placed = True
                    break
            except Exception:
                placed = False
        if not placed:
            for j, cl in enumerate(clusters):
                if cl and any(same_event(it, member) for member in cl):
                    cl.append(it)
                    placed = True
                    break
        if not placed:
            clusters.append([it])
            reps.append(idx)
    return clusters
