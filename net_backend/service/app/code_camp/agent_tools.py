"""代码训练营工具的唯一执行入口。对话和接口都走这里。"""

from __future__ import annotations

import json
from typing import Any, Dict


def run_code_camp_tool(name: str, args: Dict[str, Any]) -> str:
    from app.code_camp.practice_bank import PracticeBank

    bank = PracticeBank()
    payload = args if isinstance(args, dict) else {}
    try:
        if name == "code_camp_list_language":
            from app.code_camp.service import open_code_camp_service

            outline = open_code_camp_service().language_outline(str(payload.get("language") or ""))
            return json.dumps({"ok": True, **outline}, ensure_ascii=False)
        if name == "code_camp_write_chapter":
            from app.code_camp.service import open_code_camp_service

            service = open_code_camp_service()
            language = str(payload.get("language") or "")
            batch = payload.get("chapters")
            if isinstance(batch, list) and batch:
                written = service.write_chapters(language=language, chapters=batch)
            else:
                written = service.write_chapter(
                    language=language,
                    title=str(payload.get("title") or ""),
                    sections=payload.get("sections") if isinstance(payload.get("sections"), list) else [],
                    quizzes=payload.get("quizzes") if isinstance(payload.get("quizzes"), list) else [],
                )
            return json.dumps(written, ensure_ascii=False)
        if name == "code_camp_list_modules":
            data = bank.list_modules()
            today = data.get("today") if isinstance(data.get("today"), dict) else {}
            return json.dumps(
                {
                    "ok": True,
                    "root": data.get("root"),
                    "modules": data.get("modules"),
                    "today": {"date": today.get("date") or "", "excerpt": str(today.get("excerpt") or "")[:800]},
                },
                ensure_ascii=False,
            )
        if name == "code_camp_list_problems":
            module = str(payload.get("module") or "")
            return json.dumps({"ok": True, "module": module, "problems": bank.list_problems(module)}, ensure_ascii=False)
        if name == "code_camp_read_problem":
            problem = bank.read_problem(
                str(payload.get("path") or ""),
                include_analysis=bool(payload.get("include_analysis")),
            )
            problem["statement"] = str(problem.get("statement") or "")[:4000]
            problem["code"] = str(problem.get("code") or "")[:4000]
            return json.dumps({"ok": True, "problem": problem}, ensure_ascii=False)
        if name == "code_camp_grade":
            return json.dumps({"ok": True, "grade": bank.grade(str(payload.get("path") or ""))}, ensure_ascii=False)
        if name == "code_camp_add_problem":
            created = bank.add_problem(
                str(payload.get("module") or ""),
                {
                    "title": payload.get("title"),
                    "grade": payload.get("grade"),
                    "topic": payload.get("topic"),
                    "fn_name": payload.get("fn_name"),
                    "params": payload.get("params"),
                    "statement": payload.get("statement"),
                    "cases": payload.get("cases"),
                },
            )
            return json.dumps(created, ensure_ascii=False)
        if name == "code_camp_create_scenario":
            created = bank.create_scenario(
                title=str(payload.get("title") or ""),
                overview=str(payload.get("overview") or ""),
                problems=payload.get("problems") if isinstance(payload.get("problems"), list) else [],
                plan=payload.get("plan") if isinstance(payload.get("plan"), list) else None,
            )
            return json.dumps(created, ensure_ascii=False)
    except ValueError as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    return json.dumps({"ok": False, "error": f"未知工具 {name}"}, ensure_ascii=False)
