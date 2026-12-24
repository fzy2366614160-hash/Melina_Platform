# -*- coding: utf-8 -*-
"""题库场景：不知道网址时先搜索，丢掉不合适的站，展开隐藏内容，再写入系统。"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urljoin

from app.smart_crawler.catalog_site import CatalogSite
from app.smart_crawler.ingest import ingest_book, ingest_speaking

_KINDS = {
    "speaking": "口语题库",
    "reading": "阅读材料",
    "listening": "听力材料",
}

_VISIBLE_JS = """() => {
    function visible(el) {
        const style = getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        let node = el;
        while (node && node.nodeType === 1) {
            const current = getComputedStyle(node);
            if (current.display === 'none' || current.visibility === 'hidden') return false;
            node = node.parentElement;
        }
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }
    return Array.from(document.querySelectorAll('[data-item]')).filter(visible).length;
}"""

_ITEMS_JS = """() => {
    function visible(el) {
        let node = el;
        while (node && node.nodeType === 1) {
            const style = getComputedStyle(node);
            if (style.display === 'none' || style.visibility === 'hidden') return false;
            node = node.parentElement;
        }
        return true;
    }
    return Array.from(document.querySelectorAll('[data-item]')).filter(visible).map((article) => {
        const title = article.querySelector('[data-title]');
        const body = article.querySelector('[data-body]');
        const questions = Array.from(article.querySelectorAll('[data-qtext]')).map((node) => ({
            text: (node.innerText || '').trim(),
            part: node.getAttribute('data-part') || '',
            hints: Array.from((node.parentElement || article).querySelectorAll('[data-hint]'))
                .map((hint) => (hint.innerText || '').trim()).filter(Boolean),
        }));
        return {
            top: article.getAttribute('data-top') || '',
            title: title ? (title.innerText || '').trim() : '',
            body: body ? (body.innerText || '').trim() : '',
            lines: Array.from(article.querySelectorAll('[data-line]'))
                .map((line) => (line.innerText || '').trim()).filter(Boolean),
            questions: questions.filter((item) => item.text),
        };
    });
}"""

_HITS_JS = """() => Array.from(document.querySelectorAll('#hits a')).map((el) => ({
    id: el.id || '',
    fit: el.getAttribute('data-fit') || '',
    kind: el.getAttribute('data-kind') || '',
    href: el.getAttribute('href') || '',
    text: (el.innerText || '').trim(),
}))"""


def run_bank_suite(jobs: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    planned = jobs or [("speaking", "雅思"), ("reading", "托福"), ("listening", "四级")]
    site = CatalogSite()
    started = time.perf_counter()
    try:
        origin = site.start()
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True)
            except Exception as exc:
                raise RuntimeError(
                    "Chromium 没有启动。请先执行：python -m playwright install chromium"
                ) from exc
            results = []
            try:
                for kind, exam in planned:
                    page = browser.new_page()
                    page.set_default_timeout(5000)
                    results.append(_one(page, origin, kind, exam))
                    page.close()
            finally:
                browser.close()
        ok = all(item.get("ok") for item in results)
        return {
            "ok": ok,
            "mode": "bank",
            "summary": "三个场景都已写入系统。" if ok else "有场景没有写进去。",
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "model_calls": 0,
            "runs": results,
        }
    except Exception as exc:
        return {
            "ok": False,
            "mode": "bank",
            "summary": "题库演示没有跑完",
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "model_calls": 0,
            "runs": [],
        }
    finally:
        site.stop()


def run_bank_demo(kind: str = "speaking", exam: str = "雅思") -> dict[str, Any]:
    result = run_bank_suite([(kind, exam or "雅思")])
    runs = result.get("runs") or []
    if runs:
        one = dict(runs[0])
        one["elapsed_ms"] = result.get("elapsed_ms")
        one["model_calls"] = 0
        one["mode"] = "bank"
        return one
    return result


def _one(page: Any, origin: str, kind: str, exam: str) -> dict[str, Any]:
    label = _KINDS.get(kind)
    if not label:
        return {"ok": False, "kind": kind, "exam": exam, "error": "材料类型只能是 speaking、reading、listening"}
    query = f"{exam} {label}"
    steps: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    page.goto(origin + "/", wait_until="domcontentloaded")
    page.fill("#q", query)
    page.click("#search")
    steps.append({
        "action": "search",
        "ok": "/search" in page.url,
        "why": f"不知道该打开哪个站，先搜索「{query}」",
        "url": page.url,
    })
    hits = page.evaluate(_HITS_JS)
    chosen: list[dict[str, Any]] = []
    source = ""
    for hit in hits:
        target = urljoin(origin + "/", str(hit.get("href") or ""))
        if not target.startswith(origin):
            continue
        page.goto(target, wait_until="domcontentloaded")
        before = int(page.evaluate(_VISIBLE_JS))
        revealed = False
        if before == 0 and page.locator("#reveal").count():
            page.click("#reveal")
            revealed = True
        after = int(page.evaluate(_VISIBLE_JS))
        fit = str(hit.get("fit") or "") == "yes" and str(hit.get("kind") or "") == kind and after > 0
        step = {
            "action": "open",
            "ok": fit,
            "why": str(hit.get("text") or hit.get("href") or ""),
            "fit": hit.get("fit"),
            "visible_before": before,
            "visible_after": after,
            "revealed": revealed,
            "url": page.url,
        }
        steps.append(step)
        if not fit:
            reason = "没有可展开的结构化条目" if after == 0 else "类型不匹配"
            failed.append({"strategy": str(hit.get("id") or hit.get("href") or ""), "reason": reason})
            step["detail"] = reason
            continue
        chosen = list(page.evaluate(_ITEMS_JS))
        source = page.url
        break
    saved: dict[str, Any] = {}
    if chosen:
        saved = _save(kind, exam, chosen)
        steps.append({
            "action": "ingest",
            "ok": True,
            "why": f"调用 {saved.get('tool')}",
            "saved": saved,
        })
    else:
        steps.append({"action": "ingest", "ok": False, "why": "没有可写入的结构化条目"})
    ok = bool(chosen and saved)
    return {
        "ok": ok,
        "kind": kind,
        "exam": exam,
        "query": query,
        "source": source,
        "items": chosen,
        "saved": saved,
        "failed_strategies": failed,
        "steps": steps,
        "summary": _summary(kind, exam, saved) if ok else f"{exam} {label} 没有写入",
    }


def _save(kind: str, exam: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    if kind == "speaking":
        topics = []
        for item in items:
            topics.append({
                "title": item.get("title") or "未命名",
                "top": item.get("top") or "",
                "questions": item.get("questions") or [],
            })
        return ingest_speaking(exam, topics)
    chunks: list[str] = []
    title = ""
    for item in items:
        title = title or str(item.get("title") or "")
        if item.get("body"):
            chunks.append(str(item["body"]))
        chunks.extend(str(line) for line in (item.get("lines") or []))
    text = "\n".join(part for part in chunks if part.strip())
    return ingest_book(exam, kind, title or kind, text)


def _summary(kind: str, exam: str, saved: dict[str, Any]) -> str:
    if kind == "speaking":
        return (
            f"{exam} 口语题已写入「{saved.get('top')}」，"
            f"新增话题 {saved.get('added_topics')}，新增小问 {saved.get('added_questions')}。"
        )
    verb = "新增" if saved.get("added") else "书架里已有"
    return f"{exam} {'阅读' if kind == 'reading' else '听力'}{verb}《{saved.get('title')}》。"
