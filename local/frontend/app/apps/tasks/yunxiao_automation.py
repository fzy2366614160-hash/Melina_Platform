"""云效工时录入 StageHand / Playwright demo（可视化、不点提交）。"""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

LOGIN_URL = "http://10.16.120.11/login?redirect=%2Fhome"

_CONFIG_PATH = Path(__file__).resolve().parents[4] / "data" / "task_mgmt" / "yunxiao_local.json"

FrameLike = Any  # Page | Frame


def load_local_config() -> Dict[str, Any]:
    if _CONFIG_PATH.is_file():
        try:
            raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def resolve_credentials() -> tuple[str, str]:
    cfg = load_local_config()
    user = (
        os.environ.get("YUNXIAO_USERNAME")
        or str(cfg.get("username") or "")
        or ""
    ).strip()
    password = (
        os.environ.get("YUNXIAO_PASSWORD")
        or str(cfg.get("password") or "")
        or ""
    ).strip()
    return user, password


def playwright_available() -> bool:
    try:
        import playwright  # noqa: F401

        return True
    except ImportError:
        return False


def chromium_installed() -> bool:
    if not playwright_available():
        return False
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = p.chromium.executable_path
            return bool(exe and Path(exe).is_file())
    except Exception:
        return False


def automation_ready() -> tuple[bool, str]:
    if not playwright_available():
        return False, (
            "未安装 Playwright Python 包。\n\n请执行：\n"
            "pip install -r requirements/stagehand_demo.txt"
        )
    if not chromium_installed():
        return False, (
            "Playwright 已安装，但 Chromium 浏览器尚未下载。\n\n请执行：\n"
            "playwright install chromium"
        )
    return True, ""


def stagehand_available() -> bool:
    try:
        import stagehand  # noqa: F401

        return True
    except ImportError:
        return False


async def _wait_for_manual_step(
    pause: Callable[[str], None],
    message: str,
) -> None:
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, pause, message)


async def _fill_login_form(page, username: str, password: str) -> None:
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(800)
    user_box = page.locator(
        'input[placeholder*="账号"], input[placeholder*="用户"], '
        'input[name="username"], input[type="text"]'
    ).first
    pwd_box = page.locator('input[type="password"]').first
    await user_box.fill(username)
    await pwd_box.fill(password)


async def _navigate_to_work_hours_entry(page) -> None:
    """左侧菜单：工时管理 → 工时录入（Element UI el-menu）。"""
    sub = page.locator(".el-sub-menu").filter(has_text="工时管理").first
    if await sub.count():
        title = sub.locator(".el-sub-menu__title").first
        if await title.count():
            await title.click()
        else:
            await sub.click()
        await page.wait_for_timeout(500)
    else:
        mgmt = page.get_by_text("工时管理", exact=True).first
        if await mgmt.count():
            await mgmt.click()
            await page.wait_for_timeout(400)
    entry = page.locator(".el-menu-item").filter(has_text="工时录入").first
    if await entry.count():
        await entry.click()
    else:
        await page.get_by_text("工时录入", exact=True).first.click()
    await page.wait_for_timeout(1500)


async def _find_form_roots(page) -> List[FrameLike]:
    """主页面或 iframe 中含工时表单的区域。"""
    roots: List[FrameLike] = []
    for frame in page.frames:
        try:
            n = await frame.locator(
                ".el-form-item:has-text('项目名称'), .el-form-item:has-text('今日工作')"
            ).count()
            if n > 0:
                roots.append(frame)
        except Exception:
            continue
    if not roots:
        if await page.locator(".el-form-item").count() > 0:
            roots.append(page)
    return roots


async def _wait_form_ready(page, timeout_ms: int = 20000) -> FrameLike:
    deadline = asyncio.get_event_loop().time() + timeout_ms / 1000
    while asyncio.get_event_loop().time() < deadline:
        roots = await _find_form_roots(page)
        for root in roots:
            if await root.locator(".el-form-item").filter(has_text="项目名称").count():
                return root
        await page.wait_for_timeout(400)
    raise RuntimeError("未找到工时录入表单（项目名称字段），请确认已进入「工时管理 → 工时录入」页面。")


def _form_item(root: FrameLike, label_text: str):
    """按表单项标签定位 Element UI el-form-item（兼容必填 * 前缀）。"""
    pattern = re.compile(rf"[\*※]?\s*{re.escape(label_text)}\s*")
    return root.locator(".el-form-item").filter(
        has=root.locator(".el-form-item__label").filter(has_text=pattern)
    ).first


async def _el_select_by_label(root: FrameLike, page, label_text: str, option_text: str) -> bool:
    """Element UI 下拉：点击 el-select → 选 el-select-dropdown 中的项。"""
    option_text = str(option_text or "").strip()
    if not option_text:
        return False
    item = _form_item(root, label_text)
    if not await item.count():
        item = root.locator(".el-form-item").filter(has_text=label_text).first
    if not await item.count():
        return False
    await item.scroll_into_view_if_needed()
    await page.wait_for_timeout(200)
    trigger = item.locator(".el-select .el-input__inner, .el-select, .ant-select-selector").first
    if not await trigger.count():
        trigger = item.locator("input[placeholder='请选择'], input[placeholder*='请']").first
    if not await trigger.count():
        return False
    await trigger.click(force=True)
    await page.wait_for_timeout(400)
    # 可搜索下拉：直接输入过滤
    filter_inp = item.locator(".el-select input.el-select__input, .el-select .el-input__inner").first
    if await filter_inp.count():
        try:
            await filter_inp.fill(option_text)
            await page.wait_for_timeout(500)
        except Exception:
            pass
    dropdown = page.locator(".el-select-dropdown:visible").last
    try:
        await dropdown.wait_for(state="visible", timeout=5000)
    except Exception:
        await page.keyboard.press("ArrowDown")
        await page.wait_for_timeout(300)
    for loc in (
        dropdown.locator(".el-select-dropdown__item").filter(has_text=option_text),
        page.locator(".el-select-dropdown:visible .el-select-dropdown__item").filter(has_text=option_text),
        page.get_by_role("option", name=option_text),
        page.locator(".ant-select-item-option").filter(has_text=option_text),
    ):
        if await loc.count():
            await loc.first.click()
            await page.wait_for_timeout(300)
            return True
    # 模糊匹配（一级项目名可能略有差异）
    items = page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
    cnt = await items.count()
    for i in range(cnt):
        txt = (await items.nth(i).inner_text()).strip()
        if option_text in txt or txt in option_text:
            await items.nth(i).click()
            await page.wait_for_timeout(300)
            return True
    await page.keyboard.press("Escape")
    return False


async def _el_textarea_by_label(root: FrameLike, label_text: str, value: str) -> bool:
    value = str(value or "").strip()
    if not value:
        return True
    item = _form_item(root, label_text)
    if not await item.count():
        item = root.locator(".el-form-item").filter(has_text=label_text).first
    if not await item.count():
        return False
    await item.scroll_into_view_if_needed()
    for sel in (
        "textarea.el-textarea__inner",
        "textarea",
        ".el-textarea textarea",
        "[contenteditable='true']",
    ):
        area = item.locator(sel).first
        if await area.count():
            await area.click()
            await area.fill(value)
            return True
    return False


async def _fill_work_hours_form(page, payload: Dict[str, Any]) -> List[str]:
    """填写工时表单，返回未成功的字段列表。"""
    root = await _wait_form_ready(page)
    await root.locator(".el-form-item").first.wait_for(state="visible", timeout=10000)
    await page.wait_for_timeout(500)

    project = str(payload.get("project_group") or "").strip()
    duration = str(payload.get("work_duration") or "1天").strip()
    failed: List[str] = []

    if project:
        ok = await _el_select_by_label(root, page, "项目名称", project)
        if not ok:
            failed.append(f"项目名称（{project}）")
    if duration:
        ok = await _el_select_by_label(root, page, "工作时长", duration)
        if not ok:
            failed.append(f"工作时长（{duration}）")

    date_str = str(payload.get("report_date") or "").strip()
    if date_str:
        date_item = _form_item(root, "日期")
        if await date_item.count():
            inp = date_item.locator("input.el-input__inner, input").first
            if await inp.count():
                await inp.click()
                await inp.fill(date_str)
                await page.keyboard.press("Enter")
                await page.wait_for_timeout(200)

    for label, key in (
        ("昨日计划", "yesterday_plan"),
        ("今日工作", "today_work"),
        ("明日计划", "tomorrow_plan"),
        ("待协调问题", "issues"),
    ):
        val = str(payload.get(key) or "").strip()
        if not val:
            continue
        ok = await _el_textarea_by_label(root, label, val)
        if not ok:
            failed.append(label)

    return failed


async def run_yunxiao_fill_demo(
    payload: Dict[str, Any],
    *,
    username: str,
    password: str,
    on_pause: Callable[[str], None],
    on_progress: Optional[Callable[[str], None]] = None,
    use_stagehand: bool = False,
) -> str:
    """打开可视化浏览器 → 登录（验证码人工）→ 填工时表单，不提交。"""
    if not playwright_available():
        raise RuntimeError(
            "未安装 Playwright。请执行：pip install playwright && playwright install chromium"
        )
    from playwright.async_api import async_playwright

    cfg = load_local_config()
    slow_mo = int(cfg.get("slow_mo_ms", 150))
    keep_open = bool(cfg.get("keep_browser_open", True))

    def prog(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            slow_mo=slow_mo,
            args=["--start-maximized"],
        )
        context = await browser.new_context(no_viewport=True)
        page = await context.new_page()
        fill_failed: List[str] = []
        try:
            prog("正在打开可视化浏览器…")
            await page.bring_to_front()
            prog("打开登录页…")
            await _fill_login_form(page, username, password)
            await _wait_for_manual_step(
                on_pause,
                "已在浏览器中填入账号密码。\n\n"
                "请看着浏览器窗口：手动输入验证码并完成登录，进入系统首页后点击「确定」继续。\n\n"
                "（图形验证码无法自动识别，这是 demo 的必要人工步骤。）",
            )
            prog("导航至工时录入…")
            await _navigate_to_work_hours_entry(page)
            if use_stagehand and stagehand_available():
                prog("尝试 StageHand act 辅助填表（可选）…")
                try:
                    from stagehand import Stagehand  # type: ignore

                    sh = Stagehand(local=True)
                    await sh.init()
                    sh_page = sh.page
                    await sh_page.act(f'在项目名称下拉框中选择"{payload.get("project_group")}"')
                    await sh_page.act(f'在工作时长下拉框中选择"{payload.get("work_duration")}"')
                    await sh_page.act(f'在今日工作文本框中输入以下内容:\n{payload.get("today_work")}')
                except Exception:
                    prog("StageHand 不可用，回退 Playwright 选择器填表…")
                    fill_failed = await _fill_work_hours_form(page, payload)
            else:
                prog("填写工时表单（不提交）…")
                fill_failed = await _fill_work_hours_form(page, payload)

            if fill_failed:
                warn = "以下字段未能自动填写，请在浏览器中手动补全：\n" + "\n".join(f"  · {x}" for x in fill_failed)
                await _wait_for_manual_step(
                    on_pause,
                    f"部分字段填写失败。\n\n{warn}\n\n"
                    "浏览器窗口保持打开。补全后点击「确定」结束 demo。",
                )
                return f"云效 demo 部分完成，未填字段：{', '.join(fill_failed)}"
            await _wait_for_manual_step(
                on_pause,
                "表单已填写（未点击提交/暂存）。\n\n"
                "请在浏览器中核对：项目名称、工作时长、今日工作等是否已填入。\n"
                "窗口保持打开，确认无误后可手动提交。点击「确定」结束 demo。",
            )
            return "云效工时 demo 已完成（未自动提交）。"
        finally:
            if not keep_open:
                await context.close()
                await browser.close()


def run_yunxiao_fill_sync(
    payload: Dict[str, Any],
    *,
    username: str,
    password: str,
    on_pause: Callable[[str], None],
    on_progress: Optional[Callable[[str], None]] = None,
) -> str:
    cfg = load_local_config()
    use_sh = bool(cfg.get("use_stagehand", False))
    return asyncio.run(
        run_yunxiao_fill_demo(
            payload,
            username=username,
            password=password,
            on_pause=on_pause,
            on_progress=on_progress,
            use_stagehand=use_sh,
        )
    )
