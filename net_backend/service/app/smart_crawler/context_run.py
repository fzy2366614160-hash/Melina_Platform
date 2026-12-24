# -*- coding: utf-8 -*-
"""按写入位置决定抓取深度：目录、一页示例，或若干知识卡。"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urljoin

from app.smart_crawler.context_site import ContextSite
from app.smart_crawler.ingest import ingest_cards, ingest_code_outline, ingest_manuscript

_JOBS = (
    {
        "topic": "python教学",
        "destination": "code_camp",
        "ask": "知识点分开，带一段示例代码和一道训练题，正文我自己写",
        "query": "python教程",
        "language": "python",
    },
    {
        "topic": "java资料",
        "destination": "research",
        "ask": "只要零碎条目，不要长文",
        "query": "java泛型",
    },
    {
        "topic": "唱歌教程",
        "destination": "manuscript",
        "ask": "文稿里用文字讲知识点，并列出练习",
        "query": "唱歌教程",
    },
    {
        "topic": "留学方案",
        "destination": "research",
        "ask": "小条目，不要单独整理一篇长文档",
        "query": "留学工签",
    },
)

_HITS_JS = """() => Array.from(document.querySelectorAll('#hits a')).map((el) => ({
    id: el.id || '',
    href: el.getAttribute('href') || '',
    text: (el.innerText || '').trim(),
}))"""

_INDEX_JS = """() => ({
    kind: (document.querySelector('#page-kind') || {}).textContent || '',
    source: (document.querySelector('#source') || {}).textContent || '',
    topics: Array.from(document.querySelectorAll('#topics a')).map((el) => ({
        title: (el.innerText || '').trim(),
        href: el.getAttribute('href') || '',
    })),
    cards: Array.from(document.querySelectorAll('[data-card]')).map((el) => ({
        title: el.getAttribute('data-title') || '',
        content: (el.innerText || '').trim(),
    })),
})"""

_LESSON_JS = """() => {
    const root = document.querySelector('#lesson');
    if (!root) return null;
    const text = (sel) => {
        const node = root.querySelector(sel);
        return node ? (node.innerText || '').trim() : '';
    };
    return {
        title: text('[data-title]'),
        explain: text('[data-explain]'),
        code: text('[data-code]'),
        exercise: text('[data-exercise]'),
    };
}"""


def run_context_suite() -> dict[str, Any]:
    site = ContextSite()
    started = time.perf_counter()
    try:
        origin = site.start()
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            runs = []
            try:
                for job in _JOBS:
                    page = browser.new_page()
                    page.set_default_timeout(5000)
                    runs.append(_one(page, origin, job))
                    page.close()
            finally:
                browser.close()
        ok = all(item.get("ok") for item in runs)
        return {
            "ok": ok,
            "mode": "context",
            "model_calls": 0,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "summary": "四个场景都按写入位置收束了，没有把目录里的知识点页逐个打开。" if ok else "有场景没有写完。",
            "runs": runs,
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "context",
            "model_calls": 0,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "summary": "上下文演示没有跑完",
            "error": f"{type(exc).__name__}: {exc}",
            "runs": [],
        }
    finally:
        site.stop()


def _one(page: Any, origin: str, job: dict[str, Any]) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    page.goto(origin + "/", wait_until="domcontentloaded")
    page.fill("#q", str(job["query"]))
    page.click("#search")
    hits = page.evaluate(_HITS_JS)
    indexes = []
    for hit in hits:
        target = urljoin(origin + "/", str(hit.get("href") or ""))
        if not target.startswith(origin):
            continue
        page.goto(target, wait_until="domcontentloaded")
        indexes.append(page.evaluate(_INDEX_JS))
    topics = _union_topics(indexes)
    cards = _union_cards(indexes, topics)
    depth, sample_href = _depth(str(job["destination"]), str(job["ask"]), topics)
    sample = None
    opened = 0
    if sample_href:
        page.goto(urljoin(origin + "/", sample_href), wait_until="domcontentloaded")
        sample = page.evaluate(_LESSON_JS)
        opened = 1 if sample else 0
    skipped = max(0, len(topics) - opened)
    steps.append({
        "action": "strategy",
        "ok": True,
        "destination": job["destination"],
        "depth": depth,
        "sources": [item.get("source") for item in indexes if item.get("source")],
        "topics": len(topics),
        "pages_opened": opened,
        "pages_skipped": skipped,
        "why": _why(job, depth, len(topics), opened, skipped),
    })
    saved = _save(job, topics, cards, sample if depth == "sample" else None)
    steps.append({"action": "ingest", "ok": bool(saved), "why": str(saved.get("tool") or "")})
    return {
        "ok": bool(saved),
        "topic": job["topic"],
        "destination": job["destination"],
        "depth": depth,
        "pages_opened": opened,
        "pages_skipped": skipped,
        "saved": saved,
        "steps": steps,
        "summary": steps[0]["why"],
    }


def _union_topics(indexes: list[dict[str, Any]]) -> list[dict[str, str]]:
    seen: set[str] = set()
    rows: list[dict[str, str]] = []
    for index in indexes:
        for topic in index.get("topics") or []:
            title = str(topic.get("title") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            rows.append({"title": title, "href": str(topic.get("href") or "")})
    return rows


def _union_cards(indexes: list[dict[str, Any]], topics: list[dict[str, str]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for index in indexes:
        source = str(index.get("source") or "")
        for card in index.get("cards") or []:
            title = str(card.get("title") or "").strip()
            if not title or title in seen:
                continue
            seen.add(title)
            rows.append({
                "title": title,
                "content": f"{card.get('content') or ''}\n来源：{source}".strip(),
            })
    if rows:
        return rows
    return [{"title": topic["title"], "content": "只记录知识点名称，正文未抓。"} for topic in topics]


def _depth(destination: str, ask: str, topics: list[dict[str, str]]) -> tuple[str, str]:
    if "每一页" in ask or "全文" in ask:
        return "full", ""
    if destination == "code_camp":
        href = next((topic["href"] for topic in topics if topic.get("href") == "/topic/print"), "")
        if not href and topics:
            href = topics[0].get("href") or ""
        return "sample", href
    return "outline", ""


def _why(job: dict[str, Any], depth: str, total: int, opened: int, skipped: int) -> str:
    place = {
        "code_camp": "代码训练营",
        "manuscript": "文稿",
        "research": "知识库卡片",
    }.get(str(job["destination"]), str(job["destination"]))
    if depth == "sample":
        return (
            f"{job['topic']} 要写入{place}。两个目录合成 {total} 个知识点，"
            f"只打开 {opened} 页拿示例代码和训练题，其余 {skipped} 页不抓，正文留给自己写。"
        )
    if str(job["destination"]) == "manuscript":
        return (
            f"{job['topic']} 要写入{place}。目录有 {total} 个知识点，"
            "文稿只列提纲和练习名，不逐页抓讲解。"
        )
    return (
        f"{job['topic']} 要写入{place}。要求是小条目，目录页上的卡片直接入库，"
        f"知识点正文页打开 {opened}、跳过 {skipped}。"
    )


def _save(
    job: dict[str, Any],
    topics: list[dict[str, str]],
    cards: list[dict[str, str]],
    sample: dict[str, Any] | None,
) -> dict[str, Any]:
    destination = str(job["destination"])
    if destination == "code_camp":
        return ingest_code_outline(
            str(job.get("language") or "python"),
            "【演示】Python 教程目录",
            [topic["title"] for topic in topics],
            sample,
            str((sample or {}).get("title") or ""),
        )
    if destination == "manuscript":
        lines = [f"# {job['topic']}", "", "下面是目录，讲解留空，练习只列名字。", ""]
        for topic in topics:
            lines.append(f"- {topic['title']}")
        lines.append("")
        lines.append("练习：每个知识点各做一小题，题面自己写。")
        return ingest_manuscript(f"【演示】{job['topic']}", "\n".join(lines))
    return ingest_cards("演示·条目", cards)
