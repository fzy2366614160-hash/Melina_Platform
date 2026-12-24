# -*- coding: utf-8 -*-
"""看页面的接口，以及两个决策器。

决策器一次交出一整段动作。执行器按顺序做完，并把每一步网页的直接反应记下来。
只有某步预期没达到时才再要一段新动作，而不是每点一次就问一次模型。
"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

ALLOWED_ACTIONS = {
    "click",
    "type",
    "goto",
    "read_captcha",
    "extract",
    "try_strategy",
    "done",
    "fail",
}
ALLOWED_STRATEGIES = {"video_src", "direct_link"}


class Vision(Protocol):
    """截图理解。正式多模态模型以后替换这一层。"""

    name: str

    def read_captcha(self, png: bytes) -> str:
        ...

    def describe(self, png: bytes, question: str) -> str:
        ...


class VisionNotReady(RuntimeError):
    pass


class ModelVision:
    """占位。接入模型时实现 read_captcha / describe，入参是 PNG 字节。"""

    name = "pending_model"

    def read_captcha(self, png: bytes) -> str:
        del png
        raise VisionNotReady("多模态模型还没接入")

    def describe(self, png: bytes, question: str) -> str:
        del png, question
        raise VisionNotReady("多模态模型还没接入")


class FixtureVision:
    """只服务于本机演示站：答案是本进程签发的，用来把登录流程跑通。"""

    name = "local_demo_standin"

    def __init__(self, code: str) -> None:
        self._code = code

    def read_captcha(self, png: bytes) -> str:
        if not png:
            raise VisionNotReady("没有截到验证码")
        return self._code

    def describe(self, png: bytes, question: str) -> str:
        del question
        return f"已收到截图 {len(png)} 字节。演示站不调用外部模型。"


def parse_program(text: str) -> list[dict[str, Any]]:
    """从一段回复里取出动作数组。单个对象也收，但执行器仍按序列跑。"""
    raw = text or ""
    match = re.search(r"\[.*\]|\{.*\}", raw, re.S)
    if not match:
        return [{"action": "fail", "why": "回复里没有 JSON", "detail": raw[:240]}]
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return [{"action": "fail", "why": "JSON 无法解析", "detail": raw[:240]}]
    if isinstance(data, dict) and isinstance(data.get("steps"), list):
        items = data["steps"]
    elif isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = [data]
    else:
        return [{"action": "fail", "why": "步骤必须是一个数组"}]
    steps: list[dict[str, Any]] = []
    for item in items[:16]:
        if not isinstance(item, dict):
            return [{"action": "fail", "why": "步骤里有非对象"}]
        action = str(item.get("action") or "")
        if action not in ALLOWED_ACTIONS:
            return [{"action": "fail", "why": f"不认识的动作 {action}"}]
        if action == "try_strategy" and str(item.get("strategy") or "") not in ALLOWED_STRATEGIES:
            return [{"action": "fail", "why": "下载策略只能是 video_src 或 direct_link"}]
        steps.append(item)
    return steps or [{"action": "fail", "why": "没有步骤"}]


class FixturePlanner:
    """演示站一次交出整段动作。验证码用 $captcha 占位，执行时再填。"""

    wants_vision = False
    model_calls = 0

    def __init__(self, username: str = "demo", password: str = "demo") -> None:
        self._username = username or "demo"
        self._secret = password or "demo"

    def plan(self, obs: Any, goal: str) -> list[dict[str, Any]]:
        del goal
        path = url_path(obs.url)
        if path in ("", "/"):
            return self._login_script(close_ad=obs.has("ad"), origin=origin_of(obs.url))
        if path == "/home":
            return self._after_login(origin_of(obs.url))
        if path == "/watch":
            return self._download()
        return [{"action": "fail", "why": f"到了计划外的地址 {path}"}]

    def repair(self, obs: Any, goal: str, failed: dict[str, Any]) -> list[dict[str, Any]]:
        del goal
        action = str(failed.get("action") or "")
        selector = str(failed.get("selector") or "")
        origin = origin_of(obs.url)
        blocker = failed.get("blocker") if isinstance(failed.get("blocker"), dict) else {}
        close_id = str(blocker.get("close") or "")
        block_id = str(blocker.get("id") or "")
        remaining = [step for step in (failed.get("remaining") or []) if isinstance(step, dict)]
        if close_id and block_id:
            return [
                {
                    "action": "click",
                    "selector": f"#{close_id}",
                    "expect": {"gone": f"#{block_id}"},
                    "why": "先关掉挡板，再从还没执行的那一步继续",
                },
                *remaining,
            ]
        if action == "click" and selector == "#login":
            return self._login_script(close_ad=obs.has("ad"), origin=origin)
        if action == "click" and selector == "#close-ad":
            return self._login_script(close_ad=True, origin=origin)
        if action == "try_strategy":
            return [{"action": "fail", "why": "播放器地址和直链都没有通过校验"}]
        if remaining:
            return remaining
        if url_path(obs.url) == "/home":
            return self._after_login(origin)
        return [{"action": "fail", "why": str(failed.get("why") or "这一步的预期没有达到")}]

    def _login_script(self, close_ad: bool, origin: str) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []
        if close_ad:
            steps.append({
                "action": "click",
                "selector": "#close-ad",
                "expect": {"gone": "#ad"},
                "why": "关掉挡住页面的广告",
            })
        steps.extend([
            {
                "action": "type",
                "selector": "#user",
                "text": self._username,
                "why": "填写账号",
            },
            {
                "action": "type",
                "selector": "#password",
                "text": self._secret,
                "why": "填写密码",
            },
            {
                "action": "read_captcha",
                "selector": "#captcha",
                "save_as": "captcha",
                "why": "截下验证码图片并读出字符",
            },
            {
                "action": "type",
                "selector": "#code",
                "text": "$captcha",
                "why": "把刚读到的验证码填进去",
            },
            {
                "action": "click",
                "selector": "#login",
                "expect": {"url_contains": "/home"},
                "why": "提交登录",
            },
        ])
        steps.extend(self._after_login(origin))
        return steps

    def _after_login(self, origin: str) -> list[dict[str, Any]]:
        del origin
        return [
            {
                "action": "click",
                "selector": "#search-go",
                "expect": {"url_contains": "/watch"},
                "why": "登录后立刻搜索目标视频",
            },
            {"action": "extract", "why": "记下视频页的情况"},
            *self._download(),
        ]

    def _download(self) -> list[dict[str, Any]]:
        return [
            {
                "action": "try_strategy",
                "strategy": "video_src",
                "required": False,
                "why": "先按播放器地址下载",
            },
            {
                "action": "try_strategy",
                "strategy": "direct_link",
                "required": True,
                "expect": {"downloaded": True},
                "why": "播放器地址不可用就改走直链，并校验文件",
            },
            {"action": "done", "why": "直链已下载并通过校验"},
        ]


class DoubaoPlanner:
    """一次向已连上的豆包要整段动作。某步预期失败时，把网页的直接反应交回去再要一段。"""

    wants_vision = True

    def __init__(self, assistant_id: str, vision: Vision) -> None:
        self._assistant_id = assistant_id
        self._vision = vision
        self.model_calls = 0

    def plan(self, obs: Any, goal: str) -> list[dict[str, Any]]:
        return self._ask(obs, goal, failed=None)

    def repair(self, obs: Any, goal: str, failed: dict[str, Any]) -> list[dict[str, Any]]:
        return self._ask(obs, goal, failed=failed)

    def _ask(self, obs: Any, goal: str, failed: dict[str, Any] | None) -> list[dict[str, Any]]:
        from app.web_agent.web_agent import WebAgent

        self.model_calls += 1
        try:
            seen = self._vision.describe(obs.screenshot, "这一屏上，广告、登录框、视频地址分别在哪？")
        except VisionNotReady as exc:
            seen = str(exc)
        prompt = _prompt(goal, obs, seen, failed)
        reply = WebAgent(self._assistant_id).chat(prompt)
        if not reply.ok:
            return [{"action": "fail", "why": reply.error or "豆包没有回复"}]
        return parse_program(reply.content)


def url_path(url: str) -> str:
    path = urlparse_path(url)
    if path.endswith("/") and path != "/":
        return path[:-1]
    return path or "/"


def origin_of(url: str) -> str:
    match = re.match(r"https?://[^/]+", url or "")
    return match.group(0) if match else ""


def urlparse_path(url: str) -> str:
    from urllib.parse import urlparse

    return urlparse(url or "").path or "/"


def _redact_trace(value: Any) -> Any:
    if isinstance(value, list):
        return [_redact_trace(item) for item in value]
    if isinstance(value, dict):
        item = {key: _redact_trace(val) for key, val in value.items()}
        if "password" in str(item.get("selector") or "").lower():
            item.pop("text", None)
        return item
    return value


def _prompt(goal: str, obs: Any, seen: str, failed: dict[str, Any] | None) -> str:
    outline = json.dumps(obs.elements[:30], ensure_ascii=False)[:4000]
    text = (obs.text or "")[:1500]
    trace = json.dumps(_redact_trace(failed or {}), ensure_ascii=False)[:2000]
    return (
        "你在编排一段浏览器动作，执行器会按顺序快速做完，中途不再问你。\n"
        "只回复一个 JSON 数组，不要解释。每项是一个动作对象。\n"
        "动作只能是 click、type、goto、read_captcha、extract、try_strategy、done、fail。\n"
        "click/type/read_captcha 要有 selector。type 要有 text。goto 要有 url。\n"
        "需要确认网页反应时，加 expect：gone、present、url_contains、downloaded 四者之一。\n"
        "验证码不要猜。先 read_captcha，并写 save_as 为 captcha；后面的输入框 text 写 $captcha。\n"
        "下载先写 video_src，并设 required 为 false；再写 direct_link，expect 为 downloaded true。\n"
        "不要重复已经失败的策略。密码不要写进 why。\n"
        "如果失败信息里有 blocker 和 remaining，说明前面的步骤已经完成，只是多了挡板。"
        "先写关掉挡板的 click，再原样接上 remaining，不要从登录重做。\n"
        f"目标：{goal}\n"
        f"当前地址：{obs.url}\n"
        f"标题：{obs.title}\n"
        f"可见文字：{text}\n"
        f"可操作元素：{outline}\n"
        f"截图理解：{seen}\n"
        f"上一段里失败的那一步，以及网页的直接反应：{trace}\n"
    )
