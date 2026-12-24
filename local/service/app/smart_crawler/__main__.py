# -*- coding: utf-8 -*-
"""运行演示。工作目录要在 backend/。

    python -m app.smart_crawler
    python -m app.smart_crawler bank
    python -m app.smart_crawler speaking 托福
    python -m app.smart_crawler video
"""

from __future__ import annotations

import json
import sys

from app.smart_crawler.bank_run import run_bank_demo, run_bank_suite
from app.smart_crawler.context_run import run_context_suite
from app.smart_crawler.session import run_demo


def main() -> int:
    argv = sys.argv[1:]
    if argv and argv[0] == "video":
        return _video()
    if argv and argv[0] == "bank":
        return _print_suite(run_bank_suite())
    if not argv or argv[0] == "context":
        return _print_context(run_context_suite())
    if argv and argv[0] in ("speaking", "reading", "listening"):
        exam = argv[1] if len(argv) > 1 else "雅思"
        return _print_bank(run_bank_demo(argv[0], exam))
    return _print_suite(run_bank_suite())


def _print_context(result: dict) -> int:
    print(result.get("summary") or "")
    print(f"问模型 {result.get('model_calls', 0)} 次，耗时 {result.get('elapsed_ms')} ms，模式 {result.get('mode')}")
    if result.get("error"):
        print(result["error"])
    for run in result.get("runs") or []:
        saved = run.get("saved") or {}
        print("")
        print(run.get("summary") or run.get("topic") or "")
        if saved.get("path"):
            print("写入：" + str(saved.get("tool")) + "  " + str(saved.get("path")))
        print(
            f"深度 {run.get('depth')}，打开 {run.get('pages_opened')} 页，"
            f"跳过 {run.get('pages_skipped')} 页"
        )
    return 0 if result.get("ok") else 1


def _print_suite(result: dict) -> int:
    print(result.get("summary") or "")
    print(f"问模型 {result.get('model_calls', 0)} 次，耗时 {result.get('elapsed_ms')} ms，模式 {result.get('mode')}")
    if result.get("error"):
        print(result["error"])
    for run in result.get("runs") or []:
        _print_run(run)
    return 0 if result.get("ok") else 1


def _print_bank(result: dict) -> int:
    if result.get("runs"):
        return _print_suite(result)
    _print_run(result)
    return 0 if result.get("ok") else 1


def _print_run(result: dict) -> None:
    print("")
    print(result.get("summary") or result.get("kind") or "")
    saved = result.get("saved") or {}
    if saved.get("path"):
        print("写入：" + str(saved.get("tool")) + "  " + str(saved.get("path")))
    for index, step in enumerate(result.get("steps") or [], start=1):
        mark = "通过" if step.get("ok") else "未通过"
        print(f"{index}. {step.get('action')} {mark}  {step.get('why') or ''}")
        if step.get("visible_before") is not None:
            print(
                f"   展开前可见条目 {step.get('visible_before')}，"
                f"展开后 {step.get('visible_after')}"
            )
        if step.get("detail") and not step.get("ok"):
            print("   " + str(step["detail"]))


def _video() -> int:
    result = run_demo()
    print(result["summary"])
    print(f"问模型 {result['model_calls']} 次，耗时 {result['elapsed_ms']} ms，模式 {result['mode']}")
    if result.get("error"):
        print(result["error"])
    if result.get("homepage"):
        print("主页：")
        print(result["homepage"])
    if result.get("download_path"):
        print("文件：" + result["download_path"])
    for index, step in enumerate(result.get("steps") or [], start=1):
        reaction = step.get("reaction") or {}
        bits = [f"{index}. {step.get('action')}"]
        if step.get("selector"):
            bits.append(str(step["selector"]))
        if step.get("strategy"):
            bits.append(str(step["strategy"]))
        if step.get("interrupt"):
            bits.append(f"插在序列第 {int(step.get('pc') or 0) + 1} 步之后")
        elif step.get("pc") is not None:
            bits.append(f"序列第 {int(step['pc']) + 1} 步")
        bits.append("通过" if step.get("ok") else "未通过")
        line = " ".join(bits)
        print(line)
        if step.get("why"):
            print("   " + str(step["why"]))
        blocker = step.get("blocker")
        if isinstance(blocker, dict) and not step.get("interrupt"):
            nxt = int(step.get("resume_at") or 0) + 1
            print(f"   预期已达到。挡板 #{blocker.get('id')} 是计划外的，序列停在这里，第 {nxt} 步还没执行")
        if reaction:
            print("   网页反应：" + _reaction_line(reaction))
        if step.get("detail") and not step.get("ok"):
            print("   " + str(step["detail"]))
    if not result.get("ok"):
        print(json.dumps({k: result[k] for k in ("ok", "error", "failed_strategies")}, ensure_ascii=False))
    return 0 if result.get("ok") else 1


def _reaction_line(reaction: dict) -> str:
    parts: list[str] = []
    if reaction.get("navigated"):
        parts.append("跳转到 " + str(reaction.get("url_after") or ""))
    else:
        parts.append("没有跳转")
    if reaction.get("disappeared"):
        parts.append("消失 " + ",".join(reaction["disappeared"]))
    if reaction.get("appeared"):
        parts.append("出现 " + ",".join(reaction["appeared"]))
    mutations = reaction.get("mutations") or []
    if mutations:
        parts.append("属性变化 " + ",".join(
            f"#{item.get('id')}.{item.get('attr')}" for item in mutations
        ))
    if reaction.get("field_length") is not None:
        label = "密码已写入" if reaction.get("filled") == "password" else "输入框长度"
        length = reaction["field_length"]
        parts.append(label if reaction.get("filled") == "password" else f"{label} {length}")
    if reaction.get("http_status") is not None:
        parts.append(f"HTTP {reaction['http_status']}，{reaction.get('bytes', 0)} 字节")
    if reaction.get("blocker"):
        parts.append("挡板 #" + str(reaction["blocker"]))
    if reaction.get("expect"):
        parts.append(str(reaction["expect"]))
    return "；".join(parts) if parts else "无可见变化"


if __name__ == "__main__":
    raise SystemExit(main())
