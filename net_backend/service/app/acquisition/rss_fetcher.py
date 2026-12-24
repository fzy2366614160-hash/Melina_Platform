"""RSS/Atom fetch + parse for acquisition API."""

from __future__ import annotations

import hashlib
import html
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.acquisition.contracts import AcquiredItem, FeedSourceSpec, FetchResult


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _stable_item_id(url: str, title: str = "") -> str:
    base = (url or "").strip() or (title or "").strip().lower()
    return "acq_" + hashlib.md5(base.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    txt = html.unescape(txt)
    return " ".join(txt.split())


def _fetch_xml(url: str, timeout_sec: float = 8.0) -> Tuple[Optional[str], str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 LLMAcquisition/1.0"
            ),
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Cache-Control": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return resp.read().decode("utf-8", errors="replace"), ""
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return None, str(exc)


def _local_name(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if tag else ""


def _child_text(node: ET.Element, names: Tuple[str, ...]) -> str:
    names_set = {x.lower() for x in names}
    for child in list(node):
        if _local_name(child.tag) in names_set:
            return (child.text or "").strip()
    return ""


def _child_attr(node: ET.Element, child_names: Tuple[str, ...], attr_name: str) -> str:
    names_set = {x.lower() for x in child_names}
    for child in list(node):
        if _local_name(child.tag) in names_set:
            val = str(child.attrib.get(attr_name, "") or "").strip()
            if val:
                return val
    return ""


def _longest_html_text(node: ET.Element, names: Tuple[str, ...]) -> str:
    """原文优先取最长的一段，避免只有短简介、丢掉带逐字稿的 content:encoded。"""
    names_set = {x.lower() for x in names}
    best = ""
    for child in list(node):
        if _local_name(child.tag) not in names_set:
            continue
        text = _strip_html("".join(child.itertext()))
        if len(text) > len(best):
            best = text
    return best


def _media_urls(node: ET.Element) -> Tuple[str, str]:
    """enclosure 里的音频和图片分开。音频不能再被当成配图。"""
    audio = ""
    image = ""
    for child in list(node):
        name = _local_name(child.tag)
        if name not in ("enclosure", "content", "thumbnail"):
            continue
        url = str(child.attrib.get("url", "") or "").strip()
        if not url:
            continue
        kind = str(child.attrib.get("type", "") or "").lower()
        path = url.lower().split("?", 1)[0]
        is_audio = kind.startswith("audio") or path.endswith((".mp3", ".m4a", ".ogg", ".wav"))
        is_image = kind.startswith("image") or path.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))
        if is_audio and not audio:
            audio = url
        elif is_image and not image:
            image = url
        elif name == "thumbnail" and not image:
            image = url
    return audio, image


def _extract_img_from_html(txt: str) -> str:
    match = re.search(r"""<img[^>]+src=["']([^"']+)["']""", txt or "", flags=re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _parse_rss_or_atom(xml_text: str, source: FeedSourceSpec, max_items: int) -> List[AcquiredItem]:
    out: List[AcquiredItem] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out

    for node in root.iter():
        name = _local_name(node.tag)
        if name not in ("item", "entry"):
            continue
        title = _child_text(node, ("title",))
        if not title:
            continue
        link = _child_text(node, ("link",))
        if not link:
            link = _child_attr(node, ("link",), "href")
        body = _longest_html_text(node, ("encoded", "content", "description", "summary"))
        pub = _child_text(node, ("pubDate", "date", "updated", "published"))
        audio_url, image_url = _media_urls(node)
        if not image_url:
            image_url = _extract_img_from_html(body)
        extras = {"audio_url": audio_url} if audio_url else {}
        out.append(
            AcquiredItem(
                id=_stable_item_id(link, title),
                title=title,
                url=link,
                body_text=body,
                summary=body[:400],
                published_at=pub,
                source_name=source.name,
                source_kind=source.kind,
                image_url=image_url,
                language=source.language,
                extras=extras,
            )
        )
        if len(out) >= max_items:
            break
    return out


def fetch_source(source: FeedSourceSpec, *, max_items: int = 12, timeout_sec: float = 8.0) -> FetchResult:
    fetched_at = _now_iso()
    if not source.url:
        return FetchResult(
            source=source,
            items=[],
            error="缺少 URL",
            fetched_at=fetched_at,
            diagnostics={"http_status": 0},
        )
    xml_text, err = _fetch_xml(source.url, timeout_sec=timeout_sec)
    if not xml_text:
        return FetchResult(
            source=source,
            items=[],
            error=err or "无法下载 RSS",
            fetched_at=fetched_at,
            diagnostics={"fetch_error": err},
        )
    items = _parse_rss_or_atom(xml_text, source, max_items)
    if not items:
        return FetchResult(
            source=source,
            items=[],
            error="RSS 解析成功但未找到条目",
            fetched_at=fetched_at,
            diagnostics={"parsed_empty": True},
        )
    return FetchResult(
        source=source,
        items=items,
        error="",
        fetched_at=fetched_at,
        diagnostics={"item_count": len(items)},
    )


def spec_from_dict(raw: Dict[str, Any]) -> FeedSourceSpec:
    url = str(raw.get("url") or "").strip()
    kind = str(raw.get("kind") or "rss")
    if kind not in ("rss", "atom", "search_domain", "scrape_site", "dict"):
        kind = "atom" if url.rstrip("/").endswith(".atom") else "rss"
    return FeedSourceSpec(
        id=str(raw.get("id") or _stable_item_id(url, str(raw.get("name") or ""))),
        name=str(raw.get("name") or "未命名"),
        url=url,
        kind=kind,
        category=str(raw.get("category") or "global_news"),
        enabled=bool(raw.get("enabled", True)),
        fetch_interval_minutes=max(5, int(raw.get("fetch_interval_minutes") or 30)),
        language=str(raw.get("language") or "en"),
        type=str(raw.get("type") or "news"),
        bias=str(raw.get("bias") or "neutral"),
    )
