"""全球信息观察：RSS 抓取 + 规则筛选 + LLM 分析 + 入库。"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
import traceback
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Set, Tuple

from app.agent.jobs import run_job
from app.global_observatory_seed import global_observatory_sample
from app.observatory import clustering, governance
from app.observatory.sources import rss_sources


KEYWORDS_AI = ("ai", "gpt", "llm", "模型", "大模型", "deepmind", "openai", "copilot")
KEYWORDS_POLICY = ("政策", "法案", "regulation", "government", "欧盟", "央行", "监管")
KEYWORDS_BIZ = ("融资", "并购", "earnings", "revenue", "chip", "公司", "市场")
LOW_PRIORITY_WORDS = ("娱乐", "明星", "八卦", "彩票", "绯闻", "搞笑")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _ceiling_for_layer(layer_id: str) -> str:
    return {"academic": "evidence", "oss": "repro", "vendor": "engineering"}.get(str(layer_id or ""), "signal")


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return " ".join(txt.split())


def _title_norm(title: str) -> str:
    t = (title or "").strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t


def _item_id_from_url_or_title(url: str, title: str) -> str:
    base = (url or "").strip() or _title_norm(title)
    return "news_" + hashlib.md5(base.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _parse_dt_to_display(raw: str) -> Tuple[str, str]:
    txt = (raw or "").strip()
    if not txt:
        return _now_iso(), "刚刚"
    # 尝试几种常见格式
    dt: Optional[datetime] = None
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(txt, fmt)
            break
        except Exception:
            continue
    if dt is None:
        return _now_iso(), txt[:19]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    diff_h = max(0.0, (now - dt).total_seconds() / 3600.0)
    if diff_h < 1:
        disp = "刚刚"
    elif diff_h < 24:
        disp = f"{int(diff_h)}小时前"
    elif diff_h < 48:
        disp = "昨天"
    else:
        disp = f"{int(diff_h // 24)}天前"
    return dt.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds"), disp


def _fetch_xml(url: str, timeout_sec: float = 4.5) -> Optional[str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 GlobalObservatoryBot/1.0",
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None


def _parse_rss_or_atom(xml_text: str, source_name: str, source_type: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    def _ln(tag: str) -> str:
        return tag.split("}", 1)[-1].lower() if tag else ""

    def _child_text(node: ET.Element, names: Tuple[str, ...]) -> str:
        names_set = {x.lower() for x in names}
        for c in list(node):
            if _ln(c.tag) in names_set:
                return (c.text or "").strip()
        return ""

    def _child_attr(node: ET.Element, child_names: Tuple[str, ...], attr_name: str) -> str:
        names_set = {x.lower() for x in child_names}
        for c in list(node):
            if _ln(c.tag) in names_set:
                val = str(c.attrib.get(attr_name, "") or "").strip()
                if val:
                    return val
        return ""

    def _extract_img_from_html(txt: str) -> str:
        m = re.search(r"""<img[^>]+src=["']([^"']+)["']""", txt or "", flags=re.IGNORECASE)
        return m.group(1).strip() if m else ""

    for node in root.iter():
        n = _ln(node.tag)
        if n not in ("item", "entry"):
            continue
        title = _child_text(node, ("title",))
        if not title:
            continue
        link = _child_text(node, ("link",))
        if not link:
            link = _child_attr(node, ("link",), "href")
        desc = _child_text(node, ("description", "summary", "content", "encoded"))
        pub = _child_text(node, ("pubDate", "date", "updated", "published"))
        image_url = _child_attr(node, ("thumbnail", "enclosure", "content"), "url")
        if not image_url:
            image_url = _extract_img_from_html(desc)
        out.append(
            {
                "title": title,
                "content": _strip_html(desc),
                "source": source_name,
                "source_type": source_type,
                "time_raw": pub,
                "url": link,
                "image": image_url,
            }
        )
    return out


def _heuristic_category(title: str, content: str) -> List[str]:
    blob = f"{title} {content}".lower()
    cats: List[str] = []
    if any(k in blob for k in KEYWORDS_AI):
        cats.append("AI / 科技")
    if any(k in blob for k in KEYWORDS_POLICY):
        cats.append("政策 / 制度")
    if any(k in blob for k in KEYWORDS_BIZ):
        cats.append("商业 / 公司")
    if not cats:
        cats.append("全球重大事件")
    return cats


def _importance_rule(title: str, content: str, source_type: str) -> float:
    blob = f"{title} {content}".lower()
    score = 3.2
    if source_type.startswith("gov_") or source_type == "gov_cn":
        score += 0.8
    if any(k in blob for k in KEYWORDS_AI):
        score += 0.5
    if any(k in blob for k in KEYWORDS_POLICY):
        score += 0.4
    if any(k in blob for k in KEYWORDS_BIZ):
        score += 0.3
    if any(k in blob for k in LOW_PRIORITY_WORDS):
        score -= 1.2
    return max(1.0, min(5.0, score))


def _event_same(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ta = _title_norm(str(a.get("title", "") or ""))
    tb = _title_norm(str(b.get("title", "") or ""))
    if ta and tb and SequenceMatcher(None, ta, tb).ratio() >= 0.88:
        return True
    ca = _title_norm(_strip_html(str(a.get("summary", "") or str(a.get("content", "") or ""))))[:220]
    cb = _title_norm(_strip_html(str(b.get("summary", "") or str(b.get("content", "") or ""))))[:220]
    if ca and cb and SequenceMatcher(None, ca, cb).ratio() >= 0.84:
        return True
    return False


class ObservatoryRefreshService:
    def __init__(self, observatory_repo, llm_repo) -> None:
        self._observatory_repo = observatory_repo
        self._llm_repo = llm_repo
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_status: Dict[str, Any] = {"running": False, "last_refresh_at": "", "last_error": "", "stats": {}}
        data_dir = getattr(observatory_repo, "data_dir", os.getcwd())
        self._debug_log_path = os.path.join(str(data_dir), "global_observatory_fetch_debug.log")

    def _debug_log(self, stage: str, **kwargs: Any) -> None:
        try:
            payload = {"at": _now_iso(), "stage": stage, **kwargs}
            with open(self._debug_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception:
            # 日志失败不影响主流程
            pass

    def _debug_tail(self, max_lines: int = 120) -> List[str]:
        try:
            if not os.path.isfile(self._debug_log_path):
                return []
            with open(self._debug_log_path, "r", encoding="utf-8") as f:
                rows = f.readlines()
            return [x.rstrip("\n") for x in rows[-max(1, max_lines) :]]
        except Exception:
            return []

    def start_background(self, interval_sec: int = 1800) -> None:
        if self._thread and self._thread.is_alive():
            return

        def loop() -> None:
            while not self._stop_evt.is_set():
                try:
                    self.refresh_once(max_new_items=20, llm_limit=8)
                except Exception as e:  # pragma: no cover
                    self._last_status["last_error"] = str(e)
                self._stop_evt.wait(max(120, interval_sec))

        self._thread = threading.Thread(target=loop, name="observatory-refresh", daemon=True)
        self._thread.start()

    def stop_background(self) -> None:
        self._stop_evt.set()

    def status(self) -> Dict[str, Any]:
        payload = self._observatory_repo.load()
        if isinstance(payload, dict):
            rh = payload.get("refresh_history")
            if isinstance(rh, list):
                self._last_status["refresh_history"] = rh[-20:]
                if rh:
                    self._last_status["latest_record"] = rh[-1]
        self._last_status["debug_log_path"] = self._debug_log_path
        self._last_status["debug_tail"] = self._debug_tail(max_lines=80)
        return dict(self._last_status)

    def _llm_enrich(self, title: str, content: str) -> Dict[str, Any]:
        prompt = (
            "你是全球信息分析助手。请仅返回 JSON："
            '{"summary":"","category":[],"importance":0,"keywords":[],"impact":[]}. '
            "要求：summary 为2-3句中文；category 从 [AI / 科技, 政策 / 制度, 商业 / 公司, 全球重大事件] 中选择1-2项；"
            "importance 为1-5浮点；keywords最多5个；impact 为数组，每项含 type/impact/level(positive|negative|major|neutral)。\n\n"
            f"标题：{title}\n内容：{content[:3600]}"
        )
        result = run_job(
            self._llm_repo,
            messages=[{"role": "user", "content": prompt}],
            scene="洞察天下-新闻分析",
            temperature=0.2,
            max_tokens=400,
            expect_json=True,
            timeout=12.0,
            max_retries=0,
        )
        data = result.get("data")
        return data if isinstance(data, dict) else {}

    def _active_lens_or_world(self) -> Dict[str, Any]:
        lens = getattr(self, "_active_lens", None)
        if isinstance(lens, dict) and lens.get("id"):
            return lens
        return {"id": "world-news", "legacy_classifier": True, "keywords": [], "exclude_keywords": [], "categories": []}

    def _llm_enrich_lens(self, title: str, content: str, lens: Dict[str, Any]) -> Dict[str, Any]:
        try:
            from app.agent.shared_modules import load

            olm = load("observatory_lens")
            choices = olm.category_choices(lens)
        except Exception:
            choices = []
        listed = "、".join(f"{cid}:{name}" for cid, name in choices) or "uncategorized:未分类"
        prompt = (
            f"你是「{lens.get('name') or '望远镜'}」观察助手。请仅返回 JSON："
            '{"summary":"","category_id":"","importance":0,"keywords":[],"impact":[]}. '
            f"category_id 只能是这些 id 之一：{listed}。对不上时用 uncategorized。"
            "summary 为2-3句中文。importance 为1-5浮点。keywords最多5个。"
            "impact 为数组，每项含 type/impact/level(positive|negative|major|neutral)。"
            "按来源层做摘要：社区与公众号只写成待溯源的信号，不要写成已经复现。\n\n"
            f"标题：{title}\n内容：{content[:3600]}"
        )
        result = run_job(
            self._llm_repo,
            messages=[{"role": "user", "content": prompt}],
            scene="洞察天下-新闻分析",
            temperature=0.2,
            max_tokens=400,
            expect_json=True,
            timeout=12.0,
            max_retries=0,
        )
        data = result.get("data")
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _safe_int_env(name: str, default: int, min_v: int, max_v: int) -> int:
        try:
            val = int(os.getenv(name, str(default)) or default)
        except Exception:
            val = default
        return max(min_v, min(max_v, val))

    def _fetch_one_feed(self, fd: Dict[str, str]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        s_name = str(fd.get("name", "") or "")
        s_url = str(fd.get("url", "") or "")
        s_type = str(fd.get("type", "") or "news")
        identity = {
            "id": str(fd.get("id", "") or ""),
            "lens_id": str(fd.get("lens_id", "") or "world-news"),
            "layer_id": str(fd.get("layer_id", "") or "community"),
            "admit": str(fd.get("admit", "") or "all"),
        }
        ts0 = time.perf_counter()
        source_kind = str(fd.get("source_kind", "") or "news")
        if source_kind in ("wechat", "github"):
            from app.observatory.agent_api import is_public_feed_url

            if not is_public_feed_url(s_url):
                return [], {
                    "name": s_name,
                    "url": s_url,
                    "type": s_type,
                    "ok": False,
                    "status": "feed_required",
                    "elapsed_ms": int((time.perf_counter() - ts0) * 1000),
                    "raw_count": 0,
                    "sample_titles": [],
                    "error": "微信和 GitHub 只抓取用户提供的公开 RSS/Atom 地址",
                    **identity,
                }
        xml = _fetch_xml(s_url)
        if not xml:
            return [], {
                "name": s_name,
                "url": s_url,
                "type": s_type,
                "ok": False,
                "status": "fetch_fail",
                "elapsed_ms": int((time.perf_counter() - ts0) * 1000),
                "raw_count": 0,
                "sample_titles": [],
                "error": "fetch failed",
                **identity,
            }
        parsed = _parse_rss_or_atom(xml, source_name=s_name, source_type=s_type)
        for p in parsed:
            if isinstance(p, dict):
                p["feed_bias"] = str(fd.get("bias", "") or "neutral")
                p["feed_name_key"] = s_name
                p["source_id"] = identity["id"]
                p["lens_id"] = identity["lens_id"]
                p["layer_id"] = identity["layer_id"]
                p["admit"] = identity["admit"]
                p["source_kind"] = source_kind
        parsed_ok = len(parsed) > 0
        return parsed, {
            "name": s_name,
            "url": s_url,
            "type": s_type,
            "ok": parsed_ok,
            "status": "ok" if parsed_ok else "empty",
            "elapsed_ms": int((time.perf_counter() - ts0) * 1000),
            "raw_count": len(parsed),
            "sample_titles": [str(x.get("title", "")) for x in parsed[:5]],
            "error": "" if parsed_ok else "fetch ok but parsed empty",
            **identity,
        }

    def _build_item(self, it: Dict[str, Any], with_llm: bool) -> Tuple[Dict[str, Any], bool]:
        title = str(it.get("title", "") or "").strip()
        content = _strip_html(str(it.get("content", "") or ""))
        llm_content = content
        source = str(it.get("source", "") or "")
        source_type = str(it.get("source_type", "") or "news")
        url = str(it.get("url", "") or "").strip()
        image_url = str(it.get("image", "") or "").strip()
        members = it.get("merge_members") if isinstance(it.get("merge_members"), list) else []
        if members:
            briefs = []
            for member in members:
                if not isinstance(member, dict):
                    continue
                briefs.append(
                    "来源：{source}\n标题：{title}\n摘要：{summary}".format(
                        source=str(member.get("source", "") or ""),
                        title=str(member.get("title", "") or ""),
                        summary=_strip_html(str(member.get("content", "") or member.get("summary", "") or ""))[:600],
                    )
                )
            if briefs:
                llm_content = "\n\n".join(briefs)
        pub_iso, time_disp = _parse_dt_to_display(str(it.get("time_raw", "") or ""))

        lens = self._active_lens_or_world()
        legacy = bool(lens.get("legacy_classifier", True))
        olm = None
        if not legacy:
            try:
                from app.agent.shared_modules import load

                olm = load("observatory_lens")
            except Exception:
                legacy = True
        cats = _heuristic_category(title, content) if legacy else []
        importance = _importance_rule(title, content, source_type)
        summary = (content[:120] + "...") if len(content) > 123 else content
        impact = [{"type": "行业", "impact": "持续观察中", "level": "neutral"}]
        keywords = [k for k in ("AI", "政策", "商业", "科技", "全球") if k in " ".join(cats)][:4]
        matched = [str(x) for x in (it.get("matched_keywords") or []) if str(x).strip()][:5]
        if not legacy and matched:
            keywords = matched
        llm_used = False
        cat_id_override = ""

        if with_llm and legacy:
            ai = self._llm_enrich(title, llm_content)
        elif with_llm and olm is not None:
            ai = self._llm_enrich_lens(title, llm_content, lens)
        else:
            ai = {}
        if ai:
            llm_used = True
            summary = str(ai.get("summary", summary) or summary)
            if legacy:
                cc = ai.get("category")
                if isinstance(cc, list) and cc:
                    cats = [str(x) for x in cc[:2] if str(x).strip()]
            elif olm is not None:
                cid = str(ai.get("category_id") or "").strip()
                if cid in olm.category_id_set(lens):
                    cat_id_override = cid
            try:
                importance = max(1.0, min(5.0, float(ai.get("importance", importance) or importance)))
            except Exception:
                pass
            kk = ai.get("keywords")
            if isinstance(kk, list) and kk:
                keywords = [str(x) for x in kk[:5] if str(x).strip()]
            im = ai.get("impact")
            if isinstance(im, list) and im:
                impact = [x for x in im if isinstance(x, dict)][:3]

        if legacy:
            cat_name = cats[0] if cats else "全球重大事件"
            if "AI" in cat_name or "科技" in cat_name:
                cat_id = "ai_frontier"
            elif "政策" in cat_name:
                cat_id = "g_politics"
            elif "商业" in cat_name or "公司" in cat_name:
                cat_id = "biz_corp"
            else:
                cat_id = "global"
        else:
            if not cat_id_override and olm is not None:
                cat_id_override = olm.guess_category_id(title, content, lens)
            cat_id = cat_id_override or "uncategorized"
            cat_name = olm.category_name(lens, cat_id) if olm is not None else cat_id
            cats = [cat_name]

        source_claims: List[Dict[str, str]] = []
        if members:
            for m in members:
                if not isinstance(m, dict):
                    continue
                m_title = str(m.get("title", "") or "").strip()
                m_content = _strip_html(str(m.get("content", "") or ""))
                claim = (m_content[:140] + "...") if len(m_content) > 143 else m_content
                if not claim:
                    claim = m_title
                source_claims.append(
                    {
                        "source": str(m.get("source", "") or ""),
                        "url": str(m.get("url", "") or ""),
                        "title": m_title,
                        "claim": claim,
                    }
                )
                if not image_url:
                    image_url = str(m.get("image", "") or "").strip()
        else:
            claim = (content[:140] + "...") if len(content) > 143 else content
            source_claims.append({"source": source, "url": url, "title": title, "claim": claim or title})

        src_weight = governance.source_weight(source, str(it.get("feed_name_key", "") or ""))
        multi_source = len(source_claims) >= 2 or len(members) >= 2
        density_down = governance.should_downgrade_density(title, content)
        level = governance.resolve_level(score=importance, multi_source=multi_source, density_downgrade=density_down)
        event_id = governance.stable_event_id([x for x in members if isinstance(x, dict)] or [{"url": url, "title": title}])
        merged_srcs = governance.merged_source_labels([x for x in members if isinstance(x, dict)] or [{"source": source}])
        feed_bias = str(it.get("feed_bias", "") or "neutral")

        return (
            {
                "id": _item_id_from_url_or_title(url, title),
                "title": governance.normalize_geo_text(title),
                "source": source,
                "time_display": time_disp,
                "published_at": pub_iso,
                "tags": cats[:2],
                "summary": summary,
                "score": round(importance, 1),
                "image": image_url,
                "category_id": cat_id,
                "favorite": False,
                "ai_summary": {"headline": summary.split("。")[0] + ("。" if "。" in summary else ""), "body": summary},
                "key_points": [
                    f"来源：{source}",
                    f"类型：{source_type}",
                    f"多源数量：{max(1, len(source_claims))}",
                    f"关键词：{', '.join(keywords) if keywords else '无'}",
                ],
                "impact": impact,
                "article_url": url,
                "related_ids": [],
                "source_type": source_type,
                "source_kind": str(it.get("source_kind") or source_type or "news"),
                "keywords": keywords,
                "source_claims": source_claims,
                "source_count": max(1, len(source_claims)),
                "level": level,
                "level_manual": False,
                "source_weight": src_weight,
                "event_cluster_id": event_id,
                "merged_sources": merged_srcs,
                "source_bias": feed_bias,
                "feed_name_key": str(it.get("feed_name_key", "") or ""),
                "lens_id": str(it.get("lens_id") or lens.get("id") or "world-news"),
                "layer_id": str(it.get("layer_id") or "community"),
                "evidence_ceiling": _ceiling_for_layer(str(it.get("layer_id") or "community")),
                "matched_keywords": matched,
                "category_suggested": cat_id,
                "category_locked": False,
            },
            llm_used,
        )

    def refresh_once(self, max_new_items: int = 30, llm_limit: int = 10) -> Dict[str, Any]:
        with self._lock:
            self._last_status["running"] = True
            try:
                t0 = time.perf_counter()
                deadline_sec = float(os.getenv("OBS_REFRESH_DEADLINE_SEC", "240") or 240)
                deadline = t0 + max(60.0, deadline_sec)
                self._debug_log("refresh_start", max_new_items=max_new_items, llm_limit=llm_limit, deadline_sec=deadline_sec)
                try:
                    from app.observatory.lenses import load_active_lens

                    self._active_lens = load_active_lens()
                except Exception as lens_exc:
                    self._active_lens = self._active_lens_or_world()
                    self._debug_log("lens_load_failed", error=str(lens_exc))
                self._debug_log("lens_active", lens_id=str(self._active_lens.get("id") or ""))
                src = rss_sources()
                feed_defs: List[Dict[str, str]] = []
                for group in src.values():
                    if isinstance(group, list):
                        feed_defs.extend([x for x in group if isinstance(x, dict)])
                self._debug_log("feeds_loaded", feed_total=len(feed_defs))
                raw_items: List[Dict[str, Any]] = []
                fetch_ok = 0
                source_logs: List[Dict[str, Any]] = []
                feed_workers = self._safe_int_env("OBS_RSS_WORKERS", default=8, min_v=2, max_v=24)
                self._debug_log("rss_fetch_begin", workers=feed_workers)
                with ThreadPoolExecutor(max_workers=min(feed_workers, max(1, len(feed_defs)))) as ex:
                    futures = [ex.submit(self._fetch_one_feed, fd) for fd in feed_defs]
                    for fut in as_completed(futures):
                        if time.perf_counter() >= deadline:
                            self._debug_log("rss_deadline_reached", elapsed_ms=int((time.perf_counter() - t0) * 1000))
                            source_logs.append(
                                {
                                    "name": "(pipeline)",
                                    "url": "",
                                    "type": "meta",
                                    "ok": False,
                                    "elapsed_ms": int((time.perf_counter() - t0) * 1000),
                                    "raw_count": 0,
                                    "sample_titles": [],
                                    "error": "refresh deadline reached",
                                }
                            )
                            break
                        try:
                            parsed, slog = fut.result()
                        except Exception as e:
                            self._debug_log("rss_worker_exception", error=str(e))
                            parsed, slog = [], {
                                "name": "(unknown)",
                                "url": "",
                                "type": "unknown",
                                "ok": False,
                                "elapsed_ms": 0,
                                "raw_count": 0,
                                "sample_titles": [],
                                "error": f"worker error: {e}",
                            }
                        source_logs.append(slog)
                        self._debug_log(
                            "rss_source_done",
                            source=str(slog.get("name", "")),
                            ok=bool(slog.get("ok")),
                            status=str(slog.get("status", "")),
                            elapsed_ms=int(slog.get("elapsed_ms", 0) or 0),
                            raw_count=int(slog.get("raw_count", 0) or 0),
                            error=str(slog.get("error", "") or ""),
                        )
                        if slog.get("ok"):
                            fetch_ok += 1
                        if parsed:
                            raw_items.extend(parsed)
                try:
                    from app.observatory.lenses import record_source_results

                    record_source_results(source_logs)
                except Exception as rec_exc:
                    self._debug_log("record_fetch_failed", error=str(rec_exc))

                # 第一层去重（标题+URL）
                uniq: List[Dict[str, Any]] = []
                seen: Set[str] = set()
                for it in raw_items:
                    key = f"{_title_norm(str(it.get('title','')))}|{str(it.get('url','')).strip()}"
                    if key in seen:
                        continue
                    seen.add(key)
                    uniq.append(it)

                db = self._observatory_repo.load()
                if not isinstance(db, dict):
                    db = global_observatory_sample()
                roots = db.get("roots")
                items = db.get("items")
                if not isinstance(roots, list):
                    roots = global_observatory_sample()["roots"]
                if not isinstance(items, list):
                    items = []

                existing_urls: Set[str] = set()
                for old in items:
                    if not isinstance(old, dict):
                        continue
                    article = clustering.normalize_event_url(str(old.get("article_url", "") or ""))
                    if article:
                        existing_urls.add(article)
                    for claim in old.get("source_claims") or []:
                        if isinstance(claim, dict):
                            claim_url = clustering.normalize_event_url(str(claim.get("url", "") or ""))
                            if claim_url:
                                existing_urls.add(claim_url)

                candidates: List[Dict[str, Any]] = []
                for it in uniq:
                    title = str(it.get("title", "") or "").strip()
                    if not title:
                        continue
                    url = clustering.normalize_event_url(str(it.get("url", "") or ""))
                    if url and url in existing_urls:
                        continue
                    candidates.append(it)

                admitted: List[Dict[str, Any]] = []
                keyword_dropped = 0
                try:
                    from app.agent.shared_modules import load as load_shared

                    olm = load_shared("observatory_lens")
                    lens_for_gate = self._active_lens_or_world()
                    for it in candidates:
                        ok, hits = olm.admission(
                            str(it.get("title") or ""),
                            str(it.get("content") or ""),
                            lens_for_gate,
                            str(it.get("admit") or "all"),
                        )
                        if not ok:
                            keyword_dropped += 1
                            continue
                        it["matched_keywords"] = hits
                        admitted.append(it)
                    candidates = admitted
                except Exception as gate_exc:
                    self._debug_log("keyword_gate_failed", error=str(gate_exc))
                self._debug_log("keyword_gate", kept=len(candidates), dropped=keyword_dropped)

                # 不做 AI 删除：保留全部候选，全部走聚类与 LLM。
                pre_filtered = list(candidates)
                self._debug_log(
                    "after_dedup_filter",
                    raw_count=len(raw_items),
                    uniq_count=len(uniq),
                    candidate_count=len(candidates),
                    pre_filtered=len(pre_filtered),
                )

                cluster_lists = clustering.cluster_events_greedy(pre_filtered, deadline=deadline)
                self._debug_log("cluster_done", cluster_count=len(cluster_lists), mode="clustered")

                def _existing_probe(old: Dict[str, Any]) -> Dict[str, Any]:
                    return {
                        "title": str(old.get("title", "") or ""),
                        "content": str(old.get("summary", "") or ""),
                        "url": str(old.get("article_url", "") or ""),
                        "published_at": str(old.get("published_at", "") or ""),
                    }

                new_clusters: List[List[Dict[str, Any]]] = []
                merge_jobs: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]] = []
                for cl in cluster_lists:
                    target = None
                    for old in items:
                        if not isinstance(old, dict):
                            continue
                        probe = _existing_probe(old)
                        if any(clustering.same_event(member, probe) for member in cl if isinstance(member, dict)):
                            target = old
                            break
                        for claim in old.get("source_claims") or []:
                            if not isinstance(claim, dict):
                                continue
                            claim_probe = {
                                "title": str(claim.get("title", "") or ""),
                                "content": str(claim.get("claim", "") or ""),
                                "url": str(claim.get("url", "") or ""),
                                "published_at": str(old.get("published_at", "") or ""),
                            }
                            if any(clustering.same_event(member, claim_probe) for member in cl if isinstance(member, dict)):
                                target = old
                                break
                        if target is not None:
                            break
                    if target is None:
                        new_clusters.append(cl)
                    else:
                        merge_jobs.append((target, cl))

                filtered: List[Dict[str, Any]] = []
                for cl in new_clusters:
                    rep = cl[0]
                    merged = dict(rep)
                    merged["merge_members"] = cl
                    filtered.append(merged)
                new_items: List[Dict[str, Any]] = []
                llm_used = 0
                llm_attempted = 0
                llm_workers = self._safe_int_env("OBS_LLM_WORKERS", default=3, min_v=1, max_v=8)
                self._debug_log("llm_begin", workers=llm_workers, llm_limit=llm_limit, filtered=len(filtered), merges=len(merge_jobs))
                to_eval = filtered
                llm_attempted += len(to_eval)
                with ThreadPoolExecutor(max_workers=min(llm_workers, max(1, len(to_eval) or 1))) as ex:
                    future_map = {
                        ex.submit(self._build_item, it, True): idx for idx, it in enumerate(to_eval)
                    }
                    built: Dict[int, Dict[str, Any]] = {}
                    for fut in as_completed(future_map):
                        if time.perf_counter() >= deadline:
                            break
                        idx = future_map[fut]
                        try:
                            one, used = fut.result()
                            built[idx] = one
                            if used:
                                llm_used += 1
                        except Exception:
                            self._debug_log("llm_item_exception", item_idx=idx)
                            continue
                    for idx in sorted(built.keys()):
                        new_items.append(built[idx])
                for ni in new_items:
                    if isinstance(ni, dict):
                        items.insert(0, ni)
                append_count = len(new_items)
                merged_count = 0
                dropped_dup = 0
                for target, cl in merge_jobs:
                    if time.perf_counter() >= deadline:
                        break
                    locked_category = str(target.get("category_id") or "") if target.get("category_locked") else ""
                    old_claims = target.get("source_claims") if isinstance(target.get("source_claims"), list) else []
                    old_urls = {
                        clustering.normalize_event_url(str(c.get("url", "") or ""))
                        for c in old_claims
                        if isinstance(c, dict)
                    }
                    added_any = False
                    for member in cl:
                        if not isinstance(member, dict):
                            continue
                        nu = clustering.normalize_event_url(str(member.get("url", "") or ""))
                        if nu and nu in old_urls:
                            dropped_dup += 1
                            continue
                        claim_text = _strip_html(str(member.get("content", "") or ""))
                        claim = (claim_text[:140] + "...") if len(claim_text) > 143 else claim_text
                        old_claims.append(
                            {
                                "source": str(member.get("source", "") or ""),
                                "url": str(member.get("url", "") or ""),
                                "title": str(member.get("title", "") or ""),
                                "claim": claim or str(member.get("title", "") or ""),
                            }
                        )
                        if nu:
                            old_urls.add(nu)
                        added_any = True
                    if not added_any:
                        continue
                    target["source_claims"] = old_claims
                    labels = governance.merged_source_labels(
                        [{"source": c.get("source")} for c in old_claims if isinstance(c, dict)]
                    )
                    target["merged_sources"] = labels
                    target["source_count"] = max(1, len(labels))
                    target["source"] = " / ".join(labels[:6])
                    llm_attempted += 1
                    rebuilt, used = self._build_item(
                        {
                            "title": str(target.get("title", "") or ""),
                            "content": str(target.get("summary", "") or ""),
                            "source": str(target.get("source", "") or ""),
                            "source_type": str(target.get("source_type", "") or "news"),
                            "url": str(target.get("article_url", "") or ""),
                            "image": str(target.get("image", "") or ""),
                            "time_raw": str(target.get("published_at", "") or ""),
                            "feed_bias": str(target.get("source_bias", "") or "neutral"),
                            "feed_name_key": str(target.get("feed_name_key", "") or ""),
                            "lens_id": str(target.get("lens_id", "") or ""),
                            "layer_id": str(target.get("layer_id", "") or "community"),
                            "merge_members": [
                                {
                                    "source": c.get("source"),
                                    "title": c.get("title"),
                                    "content": c.get("claim"),
                                    "url": c.get("url"),
                                }
                                for c in old_claims
                                if isinstance(c, dict)
                            ],
                        },
                        True,
                    )
                    if used:
                        llm_used += 1
                    target["summary"] = rebuilt.get("summary", target.get("summary"))
                    target["ai_summary"] = rebuilt.get("ai_summary", target.get("ai_summary"))
                    target["score"] = rebuilt.get("score", target.get("score"))
                    target["impact"] = rebuilt.get("impact", target.get("impact"))
                    target["keywords"] = rebuilt.get("keywords", target.get("keywords"))
                    target["level"] = rebuilt.get("level", target.get("level"))
                    if not locked_category:
                        target["category_id"] = rebuilt.get("category_id", target.get("category_id"))
                        target["tags"] = rebuilt.get("tags", target.get("tags"))
                    if locked_category:
                        target["category_id"] = locked_category
                        target["category_locked"] = True
                    governance.ensure_item_fields(target)
                    merged_count += 1
                self._debug_log(
                    "merge_with_existing_done",
                    append_count=append_count,
                    merged_count=merged_count,
                    dropped_dup=dropped_dup,
                    total_items=len(items),
                )
                # 默认不截断条目（治理要求全量保留）；仅当 OBS_MAX_STORED_ITEMS>0 时硬性裁剪。
                try:
                    cap = int(os.getenv("OBS_MAX_STORED_ITEMS", "0") or "0")
                except Exception:
                    cap = 0
                if cap > 0 and len(items) > cap:
                    items = items[:cap]

                for x in items:
                    if isinstance(x, dict):
                        governance.ensure_item_fields(x)

                # 更新分类计数
                def _count(cat_id: str) -> int:
                    return sum(1 for x in items if isinstance(x, dict) and str(x.get("category_id", "")) == cat_id)

                for r in roots:
                    if not isinstance(r, dict):
                        continue
                    rid = str(r.get("id", ""))
                    if rid == "ai":
                        r["count"] = _count("ai_frontier") + _count("opensource") + _count("product_update")
                        for c in r.get("children") or []:
                            if isinstance(c, dict):
                                c["count"] = _count(str(c.get("id", "")))
                    elif rid == "biz":
                        r["count"] = _count("biz_market") + _count("biz_corp")
                        for c in r.get("children") or []:
                            if isinstance(c, dict):
                                c["count"] = _count(str(c.get("id", "")))
                    elif rid == "global":
                        r["count"] = _count("g_politics") + _count("g_economy")
                        for c in r.get("children") or []:
                            if isinstance(c, dict):
                                c["count"] = _count(str(c.get("id", "")))

                payload = dict(db)
                payload["version"] = int(payload.get("version", 1) or 1)
                payload["roots"] = roots
                payload["items"] = items
                payload["last_refresh_at"] = _now_iso()
                payload["pipeline_stats"] = {
                    "feed_total": len(feed_defs),
                    "feed_ok": fetch_ok,
                    "raw_count": len(raw_items),
                    "uniq_count": len(uniq),
                    "candidate_count": len(candidates),
                    "new_count": len(new_items),
                    "llm_used": llm_attempted,
                    "llm_success": llm_used,
                    "cluster_count": len(cluster_lists),
                    "cluster_mode": "clustered",
                }
                duration_ms = int((time.perf_counter() - t0) * 1000)
                payload["pipeline_stats"]["duration_ms"] = duration_ms
                self._debug_log(
                    "refresh_done",
                    duration_ms=duration_ms,
                    feed_ok=fetch_ok,
                    feed_total=len(feed_defs),
                    new_count=len(new_items),
                    llm_used=llm_used,
                )
                refresh_history = payload.get("refresh_history")
                if not isinstance(refresh_history, list):
                    refresh_history = []
                refresh_record = {
                    "at": payload["last_refresh_at"],
                    "duration_ms": duration_ms,
                    "stats": dict(payload["pipeline_stats"]),
                    "sources": source_logs,
                }
                refresh_history.append(refresh_record)
                payload["refresh_history"] = refresh_history[-60:]
                self._observatory_repo.save(payload)
                self._last_status = {
                    "running": False,
                    "last_refresh_at": payload["last_refresh_at"],
                    "last_error": "",
                    "stats": payload["pipeline_stats"],
                    "latest_record": refresh_record,
                    "refresh_history": payload["refresh_history"][-20:],
                }
                return dict(self._last_status)
            except Exception as e:
                self._last_status["last_error"] = str(e)
                self._debug_log("refresh_exception", error=str(e), traceback=traceback.format_exc()[-2000:])
                raise
            finally:
                self._last_status["running"] = False

