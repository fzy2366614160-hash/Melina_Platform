# -*- coding: utf-8 -*-
"""一次下发整段动作，按顺序执行，并记下每一步网页的直接反应。"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

from app.smart_crawler.brain import (
    DoubaoPlanner,
    FixturePlanner,
    FixtureVision,
    Vision,
    origin_of,
)
from app.smart_crawler.fixture import DemoSite

_HTML_LIMIT = 12000
_MIN_MEDIA = 64
_MAX_PROGRAMS = 2
_SECRET_QUERY = re.compile(r"(?i)(password|passwd|pwd)=([^&]*)")
_SELECTOR = re.compile(r"^#[A-Za-z][\w-]*$")

_INSTALL_JS = """() => {
    if (window.__crawlerTrace) return;
    window.__crawlerTrace = [];
    const obs = new MutationObserver((records) => {
        for (const record of records) {
            const target = record.target;
            window.__crawlerTrace.push({
                id: (target && target.id) || '',
                attr: record.attributeName || '',
                kind: record.type,
            });
            if (window.__crawlerTrace.length > 40) window.__crawlerTrace.shift();
        }
    });
    obs.observe(document.documentElement, {
        subtree: true,
        attributes: true,
        childList: true,
        attributeFilter: ['style', 'class', 'hidden', 'src', 'href'],
    });
}"""

_VISIBLE_IDS_JS = """() => {
    function visible(el) {
        const style = getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }
    return Array.from(document.querySelectorAll('[id]')).filter(visible).map((el) => el.id);
}"""

_DRAIN_JS = """() => {
    const items = window.__crawlerTrace || [];
    window.__crawlerTrace = [];
    return items;
}"""


@dataclass
class Observation:
    url: str
    title: str
    text: str
    html: str
    elements: list[dict[str, Any]]
    screenshot: bytes

    def has(self, element_id: str) -> bool:
        return any(
            item.get("id") == element_id and item.get("visible")
            for item in self.elements
        )


@dataclass
class RunResult:
    ok: bool
    summary: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    homepage: str = ""
    download_path: str = ""
    failed_strategies: list[dict[str, str]] = field(default_factory=list)
    error: str = ""
    model_calls: int = 0
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "summary": self.summary,
            "homepage": self.homepage,
            "download_path": self.download_path,
            "failed_strategies": self.failed_strategies,
            "steps": self.steps,
            "error": self.error,
            "model_calls": self.model_calls,
            "elapsed_ms": self.elapsed_ms,
            "mode": "sequence",
        }


@dataclass
class Burst:
    ok: bool
    steps: list[dict[str, Any]]
    why: str = ""
    failed_action: dict[str, Any] | None = None
    resume_at: int = 0
    remaining: list[dict[str, Any]] = field(default_factory=list)
    blocker: dict[str, Any] | None = None


def run_demo(
    *,
    assistant_id: str = "",
    out_dir: str = "",
    username: str = "demo",
    password: str = "demo",
) -> dict[str, Any]:
    """打开本机演示站，一次下发整段动作并跑完。assistant_id 有值时，整段动作改问豆包。"""
    site = DemoSite()
    started = time.perf_counter()
    try:
        origin = site.start()
        vision = FixtureVision(site.code)
        planner = (
            DoubaoPlanner(assistant_id, vision)
            if assistant_id
            else FixturePlanner(username, password)
        )
        folder = out_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "data",
            "smart_crawler",
            "last_demo",
        )
        os.makedirs(folder, exist_ok=True)
        result = _run(origin, planner, vision, folder)
        result.model_calls = int(getattr(planner, "model_calls", 0))
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        result.steps.insert(0, {
            "action": "vision",
            "ok": True,
            "why": vision.name,
            "detail": "验证码只在读图那一步截一次。演示站用本机签发的答案代替尚未接入的模型。",
        })
        return result.to_dict()
    except Exception as exc:
        return RunResult(
            False,
            "演示没有跑完",
            error=f"{type(exc).__name__}: {exc}",
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        ).to_dict()
    finally:
        site.stop()


def _run(origin: str, planner: Any, vision: Vision, folder: str) -> RunResult:
    from playwright.sync_api import sync_playwright

    goal = "登录演示站，了解主页，下载目标视频。播放器地址不行就换直链，并且要校验文件。"
    steps: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    homepage = ""
    download_path = ""
    last_burst = Burst(False, [], why="还没有开始")

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except Exception as exc:
            raise RuntimeError(
                "Chromium 没有启动。请先执行：python -m playwright install chromium"
            ) from exc
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(origin + "/", wait_until="domcontentloaded")
        try:
            obs = _observe(page, folder, shot=bool(getattr(planner, "wants_vision", False)))
            program = planner.plan(obs, goal)
            for attempt in range(_MAX_PROGRAMS):
                slots = {"captcha": ""}
                last_burst = _execute(
                    page, program, vision, origin, folder, failed, slots,
                )
                steps.extend(last_burst.steps)
                homepage = _pick(steps, "homepage") or homepage
                download_path = _pick(steps, "download_path") or download_path
                if last_burst.ok:
                    break
                if attempt + 1 >= _MAX_PROGRAMS:
                    break
                obs = _observe(page, folder, shot=bool(getattr(planner, "wants_vision", False)))
                failed_step = dict(last_burst.failed_action or {})
                if "password" in str(failed_step.get("selector") or "").lower():
                    failed_step.pop("text", None)
                failed_step["reaction"] = (last_burst.steps[-1].get("reaction") if last_burst.steps else {})
                failed_step["why"] = last_burst.why
                failed_step["resume_at"] = last_burst.resume_at
                failed_step["remaining"] = last_burst.remaining
                if last_burst.blocker:
                    failed_step["blocker"] = last_burst.blocker
                program = planner.repair(obs, goal, failed_step)
        finally:
            browser.close()

    ok = bool(last_burst.ok and download_path)
    summary = (
        "整段动作已做完：登录后弹出的公告已让开，搜索从下一步继续，直链通过校验。"
        if ok
        else (last_burst.why or "没有完成")
    )
    return RunResult(ok, summary, steps, homepage, download_path, failed)


def _execute(
    page: Any,
    program: list[dict[str, Any]],
    vision: Vision,
    origin: str,
    folder: str,
    failed: list[dict[str, str]],
    slots: dict[str, str],
) -> Burst:
    """按程序计数器执行。预期达到之后如果多出挡板，先关掉，再从下一步继续。"""
    done_steps: list[dict[str, Any]] = []
    known = {item["id"] for item in _blockers(page)}
    pc = 0
    while pc < len(program):
        action = program[pc]
        name = str(action.get("action") or "")
        if name == "done":
            done_steps.append({
                "action": "done",
                "ok": True,
                "pc": pc,
                "why": str(action.get("why") or "序列跑完"),
            })
            return Burst(True, done_steps, resume_at=pc + 1)
        if name == "fail":
            why = str(action.get("why") or "停止")
            done_steps.append({"action": "fail", "ok": False, "pc": pc, "why": why})
            return Burst(False, done_steps, why=why, failed_action=action, resume_at=pc, remaining=program[pc:])
        fresh = _fresh_blockers(page, known)
        planned_close = name == "click" and str(action.get("selector") or "") == f"#{fresh[0]['close']}" if fresh else False
        if fresh and not planned_close:
            blocker = fresh[0]
            dismiss = _dismiss(page, blocker, vision, origin, folder, failed, slots, pc)
            done_steps.append(dismiss)
            if not dismiss.get("ok"):
                return Burst(
                    False,
                    done_steps,
                    why="原定下一步还没执行，挡板也没关掉",
                    failed_action=dismiss,
                    resume_at=pc,
                    remaining=program[pc:],
                    blocker=blocker,
                )
            known = {item["id"] for item in _blockers(page)}
            continue
        result = _act(page, action, vision, origin, folder, failed, slots)
        result["pc"] = pc
        done_steps.append(result)
        required = action.get("required")
        if required is None:
            required = name != "try_strategy"
        if not result.get("ok") and required:
            why = str(result.get("detail") or result.get("why") or "这一步没有达到预期")
            return Burst(
                False,
                done_steps,
                why=why,
                failed_action=action,
                resume_at=pc,
                remaining=program[pc:],
            )
        fresh = _fresh_blockers(page, known)
        if result.get("ok") and fresh:
            blocker = fresh[0]
            result["blocker"] = blocker
            result["resume_at"] = pc + 1
            reaction = result.setdefault("reaction", {})
            reaction["blocker"] = blocker["id"]
            dismiss = _dismiss(page, blocker, vision, origin, folder, failed, slots, pc)
            done_steps.append(dismiss)
            if not dismiss.get("ok"):
                return Burst(
                    False,
                    done_steps,
                    why="这一步的预期已经达到，但挡板没关掉，后面的步骤还没执行",
                    failed_action=dismiss,
                    resume_at=pc + 1,
                    remaining=program[pc + 1:],
                    blocker=blocker,
                )
        known = {item["id"] for item in _blockers(page)}
        pc += 1
    return Burst(
        False,
        done_steps,
        why="序列结束但没有完成",
        failed_action=program[-1] if program else None,
        resume_at=pc,
    )


def _act(
    page: Any,
    action: dict[str, Any],
    vision: Vision,
    origin: str,
    folder: str,
    failed: list[dict[str, str]],
    slots: dict[str, str],
) -> dict[str, Any]:
    name = str(action.get("action") or "")
    why = str(action.get("why") or "")
    selector = str(action.get("selector") or "")
    before_url = page.url
    before_ids = _arm(page)
    requests: list[dict[str, Any]] = []

    def on_response(response: Any) -> None:
        try:
            kind = response.request.resource_type
        except Exception:
            return
        if kind not in ("document", "xhr", "fetch", "media"):
            return
        requests.append({
            "url": _redact_url(str(response.url))[:180],
            "status": response.status,
            "type": kind,
        })

    page.on("response", on_response)
    try:
        if selector and name in ("click", "type", "read_captcha") and not _SELECTOR.match(selector):
            raise ValueError("选择器只允许 #id")
        if name == "click":
            page.click(selector, timeout=5000)
        elif name == "type":
            text = _resolve(str(action.get("text") or ""), slots, origin)
            if selector == "#code" and not text:
                raise ValueError("验证码还没有读到")
            page.fill(selector, text[:200])
        elif name == "goto":
            target = _same_origin(origin, _resolve(str(action.get("url") or ""), slots, origin))
            page.goto(target, wait_until="domcontentloaded")
        elif name == "read_captcha":
            png = page.locator(selector or "#captcha").screenshot()
            captcha_path = os.path.join(folder, "captcha.png")
            with open(captcha_path, "wb") as handle:
                handle.write(png)
            text = vision.read_captcha(png)
            slots[str(action.get("save_as") or "captcha")] = text
        elif name == "extract":
            text = page.locator("#overview").inner_text(timeout=3000)
            slots["homepage"] = text
        elif name == "try_strategy":
            media = _try_strategy(page, str(action.get("strategy") or ""), why, folder, failed)
        else:
            raise ValueError(f"不会执行 {name}")
        if name in ("click", "goto"):
            _arm(page)
        reaction = _reaction(page, before_url, before_ids, requests)
        expect_ok, expect_note = _check_expect(page, action.get("expect") or {}, name)
        if name == "type":
            secret = "password" in selector.lower()
            reaction["field_length"] = len(page.locator(selector).input_value())
            if secret:
                reaction["filled"] = "password"
        if name == "read_captcha":
            reaction["captcha_saved"] = True
        if name == "extract":
            reaction["homepage"] = slots.get("homepage", "")
        if name == "try_strategy":
            reaction.update(media.get("reaction") or {})
            step = {
                "action": name,
                "ok": bool(media.get("ok")),
                "why": why,
                "strategy": action.get("strategy"),
                "reaction": reaction,
            }
            if media.get("download_path"):
                step["download_path"] = media["download_path"]
            if not media.get("ok"):
                step["detail"] = media.get("detail") or ""
            return step
        if expect_note:
            reaction["expect"] = expect_note
        step = {"action": name, "ok": expect_ok, "why": why, "reaction": reaction}
        if selector and "password" not in selector.lower():
            step["selector"] = selector
        elif selector:
            step["selector"] = selector
        if name == "extract":
            step["homepage"] = slots.get("homepage", "")
        if name == "goto":
            step["url"] = page.url
        if not expect_ok:
            step["detail"] = expect_note or "预期没有达到"
        return step
    except Exception as exc:
        reaction = _reaction(page, before_url, before_ids, requests)
        return {
            "action": name,
            "ok": False,
            "why": why,
            "selector": selector,
            "detail": f"{type(exc).__name__}: {exc}",
            "reaction": reaction,
        }
    finally:
        page.remove_listener("response", on_response)


def _try_strategy(
    page: Any,
    strategy: str,
    why: str,
    folder: str,
    failed: list[dict[str, str]],
) -> dict[str, Any]:
    if strategy == "video_src":
        src = page.locator("#player").get_attribute("src") or ""
        url = urljoin(page.url, src)
    elif strategy == "direct_link":
        href = page.locator("#direct-file").get_attribute("href") or ""
        url = urljoin(page.url, href)
    else:
        return {"ok": False, "why": "没有这种策略", "detail": strategy, "reaction": {}}
    response = page.request.get(url)
    body = response.body()
    verified = response.status == 200 and _looks_like_media(body)
    note = f"HTTP {response.status}，长度 {len(body)}"
    reaction = {"checked_url": _redact_url(url), "http_status": response.status, "bytes": len(body)}
    if not verified:
        failed.append({"strategy": strategy, "reason": note})
        return {"ok": False, "why": why, "detail": note, "reaction": reaction}
    path = os.path.join(folder, "clip.bin")
    with open(path, "wb") as handle:
        handle.write(body)
    return {"ok": True, "why": why, "detail": note, "download_path": path, "reaction": reaction}


_BLOCKER_JS = """() => {
    function visible(el) {
        const style = getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }
    const width = window.innerWidth || 1;
    const height = window.innerHeight || 1;
    const hits = [];
    for (const el of Array.from(document.querySelectorAll('body *'))) {
        if (!el.id || !visible(el)) continue;
        const style = getComputedStyle(el);
        const dialog = el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true';
        const fixed = style.position === 'fixed' || style.position === 'sticky';
        if (!dialog && !fixed) continue;
        const rect = el.getBoundingClientRect();
        const cover = (Math.max(0, rect.width) * Math.max(0, rect.height)) / (width * height);
        if (!dialog && cover < 0.45) continue;
        const button = el.querySelector('button');
        if (!button || !button.id) continue;
        hits.push({id: el.id, close: button.id});
        if (hits.length >= 3) break;
    }
    return hits;
}"""


def _blockers(page: Any) -> list[dict[str, str]]:
    try:
        raw = page.evaluate(_BLOCKER_JS)
    except Exception:
        return []
    found: list[dict[str, str]] = []
    for item in raw or []:
        block_id = str(item.get("id") or "")
        close_id = str(item.get("close") or "")
        if _SELECTOR.match(f"#{block_id}") and _SELECTOR.match(f"#{close_id}"):
            found.append({"id": block_id, "close": close_id})
    return found


def _fresh_blockers(page: Any, known: set[str]) -> list[dict[str, str]]:
    return [item for item in _blockers(page) if item["id"] not in known]


def _dismiss(
    page: Any,
    blocker: dict[str, str],
    vision: Vision,
    origin: str,
    folder: str,
    failed: list[dict[str, str]],
    slots: dict[str, str],
    pc: int,
) -> dict[str, Any]:
    step = _act(
        page,
        {
            "action": "click",
            "selector": f"#{blocker['close']}",
            "expect": {"gone": f"#{blocker['id']}"},
            "why": "这一步的预期已经达到。弹窗是计划外的，先关掉，再执行序列里的下一步",
        },
        vision,
        origin,
        folder,
        failed,
        slots,
    )
    step["action"] = "dismiss"
    step["interrupt"] = True
    step["pc"] = pc
    step["resume_at"] = pc + 1
    step["blocker"] = blocker
    return step


def _arm(page: Any) -> list[str]:
    try:
        page.evaluate(_INSTALL_JS)
        return [str(item) for item in page.evaluate(_VISIBLE_IDS_JS)]
    except Exception:
        return []


def _reaction(
    page: Any,
    before_url: str,
    before_ids: list[str],
    requests: list[dict[str, Any]],
) -> dict[str, Any]:
    after_ids: list[str] = []
    mutations: list[dict[str, str]] = []
    try:
        after_ids = [str(item) for item in page.evaluate(_VISIBLE_IDS_JS)]
        raw = page.evaluate(_DRAIN_JS)
        seen: set[tuple[str, str]] = set()
        for item in raw:
            key = (str(item.get("id") or ""), str(item.get("attr") or ""))
            if not key[0] or key in seen:
                continue
            seen.add(key)
            mutations.append({"id": key[0], "attr": key[1]})
            if len(mutations) >= 8:
                break
    except Exception:
        after_ids = []
    before = set(before_ids)
    after = set(after_ids)
    return {
        "navigated": page.url != before_url,
        "url_before": before_url,
        "url_after": page.url,
        "disappeared": sorted(before - after)[:12],
        "appeared": sorted(after - before)[:12],
        "mutations": mutations,
        "requests": requests[:6],
    }


def _check_expect(page: Any, expect: dict[str, Any], name: str) -> tuple[bool, str]:
    del name
    if not expect:
        return True, ""
    if expect.get("gone"):
        selector = str(expect["gone"])
        gone = not _is_visible(page, selector)
        return gone, f"{selector} 已经不可见" if gone else f"{selector} 还在页面上"
    if expect.get("present"):
        selector = str(expect["present"])
        present = _is_visible(page, selector)
        return present, f"{selector} 已经出现" if present else f"{selector} 没有出现"
    if expect.get("url_contains"):
        needle = str(expect["url_contains"])
        ok = needle in (page.url or "")
        return ok, f"地址现在是 {page.url}" if ok else f"地址仍是 {page.url}"
    return True, ""


def _is_visible(page: Any, selector: str) -> bool:
    if not _SELECTOR.match(selector):
        return False
    try:
        return bool(page.locator(selector).is_visible())
    except Exception:
        return False


def _observe(page: Any, folder: str, shot: bool) -> Observation:
    screenshot = b""
    if shot:
        screenshot = page.screenshot(full_page=True)
        with open(os.path.join(folder, "page.png"), "wb") as handle:
            handle.write(screenshot)
    html = page.content()[:_HTML_LIMIT]
    with open(os.path.join(folder, "page.html"), "w", encoding="utf-8") as handle:
        handle.write(html)
    data = page.evaluate(
        """() => {
            function visible(el) {
                const style = getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') return false;
                const rect = el.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0;
            }
            const nodes = Array.from(document.querySelectorAll(
                'button, a, input, img, video, h1, main, div, p, form'
            ));
            return {
                text: (document.body.innerText || '').slice(0, 2000),
                elements: nodes.slice(0, 40).map((el) => ({
                    tag: el.tagName.toLowerCase(),
                    id: el.id || '',
                    text: (el.innerText || el.getAttribute('placeholder') || el.getAttribute('alt') || '').slice(0, 80),
                    href: el.getAttribute('href') || '',
                    src: el.getAttribute('src') || '',
                    visible: visible(el),
                })),
            };
        }"""
    )
    return Observation(
        url=page.url,
        title=page.title(),
        text=str(data.get("text") or ""),
        html=html,
        elements=list(data.get("elements") or []),
        screenshot=screenshot,
    )


def _resolve(value: str, slots: dict[str, str], origin: str) -> str:
    if value == "$captcha":
        return slots.get("captcha") or ""
    if value.startswith("$origin"):
        return origin + value[len("$origin"):]
    return value


def _pick(steps: list[dict[str, Any]], key: str) -> str:
    for step in reversed(steps):
        if step.get(key):
            return str(step[key])
    return ""


def _looks_like_media(body: bytes) -> bool:
    if len(body) < _MIN_MEDIA:
        return False
    head = body.lstrip()[:1]
    return head not in (b"<", b"{")


def _same_origin(origin: str, url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("只打开 http 页面")
    if origin_of(url) != origin.rstrip("/"):
        raise ValueError("演示只停留在本机演示站")
    return url


def _redact_url(url: str) -> str:
    return _SECRET_QUERY.sub(r"\1=•••", url)
