"""Code Camp FastAPI 路由。"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from app.code_camp.ai_service import CodeCampAiService, PracticeCoach
from app.code_camp.practice_bank import PracticeBank
from app.code_camp.schemas import (
    AiAskCodePayload,
    AiExplainCodePayload,
    AiGenerateCodePayload,
    AiGenerateQuizPayload,
    BlockAppendPayload,
    BlockDeletePayload,
    BlockUpdatePayload,
    DailyGradePayload,
    DailyNotePayload,
    DailyPickPayload,
    HomeCoachPayload,
    L1CreatePayload,
    L1DeletePayload,
    L1MovePayload,
    L1UpdatePayload,
    L2CreatePayload,
    L2DeletePayload,
    L2MovePayload,
    L2UpdatePayload,
    LanguageCreatePayload,
    PracticeCoachPayload,
    PracticePathPayload,
    PracticeSavePayload,
    PracticeScenarioPayload,
)
from app.code_camp.service import CodeCampService
from app.data_layout import DataLayout
from app.repositories.agent_repo import AgentRepository
from app.repositories.json_repo import JsonRepository

_layout = DataLayout()
_repo = JsonRepository(
    _layout.app_path("code_camp", "workspace.json"),
    default_data=__import__("app.code_camp.model", fromlist=["sample_workspace"]).sample_workspace(),
)
_service = CodeCampService(_repo)
_llm_repo = AgentRepository(_layout)
_ai = CodeCampAiService(_llm_repo)
_practice = PracticeBank()
_coach = PracticeCoach(_ai)

router = APIRouter(prefix="/api/code-camp", tags=["code-camp"])


@router.post("/tool")
def code_camp_tool(body: Dict[str, Any]) -> Dict[str, Any]:
    from app.code_camp.agent_tools import run_code_camp_tool

    name = str(body.get("name") or "")
    args = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
    raw = run_code_camp_tool(name, args)
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {"ok": False, "error": raw}
    if not isinstance(parsed, dict):
        parsed = {"ok": False, "error": "工具没有返回结果"}
    return parsed


@router.get("/languages")
def get_languages() -> Dict[str, Any]:
    return {"languages": _service.list_languages()}


@router.get("/cursor")
def get_cursor() -> Dict[str, Any]:
    ws = _service.load()
    cursor = ws.get("agent_cursor") if isinstance(ws.get("agent_cursor"), dict) else {}
    return {"cursor": cursor}


@router.get("/knowledge-tree/{lang}")
def get_knowledge_tree(lang: str) -> Dict[str, Any]:
    return {"language": lang, "blocks": _service.knowledge_tree(lang)}


@router.post("/language/create")
def create_language(body: LanguageCreatePayload) -> Dict[str, Any]:
    try:
        ws = _service.create_language(
            lang_id=body.lang_id,
            title=body.title,
            order=body.order,
        )
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/doc/{l1_id}")
def get_doc(l1_id: str) -> Dict[str, Any]:
    try:
        return _service.get_doc(l1_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/workspace")
def get_workspace() -> Dict[str, Any]:
    return _service.load()


@router.put("/workspace")
def put_workspace(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    return _service.save(data)


@router.post("/l1/create")
def create_l1(body: L1CreatePayload) -> Dict[str, Any]:
    return {"workspace": _service.create_l1(language=body.language, title=body.title, order=body.order)}


@router.post("/l1/move")
def move_l1(body: L1MovePayload) -> Dict[str, Any]:
    try:
        ws = _service.move_l1(
            block_id=body.block_id,
            language=body.language,
            new_order=body.new_order,
            target_language=body.target_language,
        )
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l1/update")
def update_l1(body: L1UpdatePayload) -> Dict[str, Any]:
    try:
        return {"workspace": _service.update_l1(block_id=body.block_id, title=body.title)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l1/delete")
def delete_l1(body: L1DeletePayload) -> Dict[str, Any]:
    try:
        return {"workspace": _service.delete_l1(block_id=body.block_id, language=body.language)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l2/create")
def create_l2(body: L2CreatePayload) -> Dict[str, Any]:
    try:
        ws = _service.create_l2(parent_l1=body.parent_l1, title=body.title, order=body.order)
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l2/update")
def update_l2(body: L2UpdatePayload) -> Dict[str, Any]:
    try:
        return {
            "workspace": _service.update_l2(
                parent_l1=body.parent_l1,
                sub_block_id=body.sub_block_id,
                title=body.title,
            )
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l2/move")
def move_l2(body: L2MovePayload) -> Dict[str, Any]:
    try:
        return {
            "workspace": _service.move_l2(
                parent_l1=body.parent_l1,
                sub_block_id=body.sub_block_id,
                new_order=body.new_order,
            )
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/l2/delete")
def delete_l2(body: L2DeletePayload) -> Dict[str, Any]:
    try:
        return {
            "workspace": _service.delete_l2(
                parent_l1=body.parent_l1,
                sub_block_id=body.sub_block_id,
            )
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/block/update")
def update_block(body: BlockUpdatePayload) -> Dict[str, Any]:
    try:
        ws = _service.update_block(
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
            block=body.block,
        )
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/block/append")
def append_block(body: BlockAppendPayload) -> Dict[str, Any]:
    try:
        ws = _service.append_block(
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block=body.block,
            index=body.index,
        )
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/block/delete")
def delete_block(body: BlockDeletePayload) -> Dict[str, Any]:
    try:
        ws = _service.delete_block(
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
        )
        return {"workspace": ws}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/ai/generate-code")
def ai_generate_code(body: AiGenerateCodePayload) -> Dict[str, Any]:
    ws = _service.load()
    try:
        code, stats = _ai.generate_code(
            ws,
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
            hint=body.hint,
            language=body.language,
        )
        lang_for_save = body.language or _block_lang(ws, body.l1_id, body.l2_id, body.block_index)
        ws = _service.update_block(
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
            block={"type": "code", "language": lang_for_save, "content": code},
        )
        return {"code": code, "stats": stats, "workspace": ws}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/ai/explain-code")
def ai_explain_code(body: AiExplainCodePayload) -> Dict[str, Any]:
    ws = _service.load()
    try:
        explanation, stats = _ai.explain_code(
            ws,
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
            language=body.language,
            code=body.code,
        )
        return {"explanation": explanation, "stats": stats}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/ai/ask-code")
def ai_ask_code(body: AiAskCodePayload) -> Dict[str, Any]:
    ws = _service.load()
    try:
        answer, stats = _ai.ask_code(
            ws,
            l1_id=body.l1_id,
            l2_id=body.l2_id,
            block_index=body.block_index,
            question=body.question,
            language=body.language,
            code=body.code,
        )
        return {"answer": answer, "stats": stats}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/ai/generate-quiz")
def ai_generate_quiz(body: AiGenerateQuizPayload) -> Dict[str, Any]:
    ws = _service.load()
    try:
        items, stats = _ai.generate_quiz(
            ws,
            l1_id=body.l1_id,
            count=body.count,
            quiz_types=body.quiz_types,
        )
        ws, created = _service.append_quizzes(body.l1_id, items)
        return {"quizzes": created, "stats": stats, "workspace": ws}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/practice/modules")
def practice_modules() -> Dict[str, Any]:
    try:
        return _practice.list_modules()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/practice/problems")
def practice_problems(module: str) -> Dict[str, Any]:
    try:
        return {"module": module, "problems": _practice.list_problems(module)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/practice/problem")
def practice_problem(path: str, include_analysis: bool = False) -> Dict[str, Any]:
    try:
        return _practice.read_problem(path, include_analysis=include_analysis)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/practice/save")
def practice_save(body: PracticeSavePayload) -> Dict[str, Any]:
    try:
        return _practice.save_code(body.path, body.code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/practice/daily-pick")
def practice_daily_pick(body: DailyPickPayload) -> Dict[str, Any]:
    try:
        return _practice.pick_daily(body.algorithm_count, body.scenario_count, body.exclude)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/practice/daily-note")
def practice_daily_note(body: DailyNotePayload) -> Dict[str, Any]:
    tasks = [item for item in body.tasks if isinstance(item, dict)][:8]
    if not tasks:
        return {"note": "今天还没有抽出题目。"}
    try:
        return {"note": _coach.daily_note(tasks)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/practice/home-coach")
def practice_home_coach(body: HomeCoachPayload) -> Dict[str, Any]:
    question = str(body.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="先写一句想问的")
    try:
        answer = _coach.home_reply(question=question, tasks=body.tasks, history=body.history)
        return {"answer": answer}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/practice/daily-grade")
def practice_daily_grade(body: DailyGradePayload) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    for path in body.paths[:8]:
        try:
            results.append(_practice.grade(path))
        except ValueError as exc:
            results.append({"path": path, "ok": False, "output": str(exc), "passed": 0, "total": 0})
    return {"results": results}


@router.post("/practice/grade")
def practice_grade(body: PracticePathPayload) -> Dict[str, Any]:
    added = 0
    cases_note = ""
    try:
        count = _practice.case_count(body.path)
        if count < 10:
            problem = _practice.read_problem(body.path)
            spec = _coach.draft_edge_cases(
                statement=str(problem.get("statement") or ""),
                signature=str(problem.get("required_fn") or ""),
                existing=_practice.existing_case_text(body.path),
                need=10 - count,
            )
            added = _practice.append_cases(body.path, spec.get("cases") if isinstance(spec, dict) else [])
    except Exception as e:
        cases_note = f"边界用例没有补上：{e}"
    try:
        result = _practice.grade(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    result["cases_added"] = added
    if cases_note:
        result["cases_note"] = cases_note
    return result


@router.post("/practice/coach")
def practice_coach(body: PracticeCoachPayload) -> Dict[str, Any]:
    try:
        ctx = _practice.practice_context(body.path, body.code, body.cursor)
        answer, stats = _coach.reply(mode=body.mode, context=ctx, question=body.question)
        return {"answer": answer, "stats": stats}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/practice/variant")
def practice_variant(body: PracticePathPayload) -> Dict[str, Any]:
    try:
        problem = _practice.read_problem(body.path)
        spec = _coach.draft_variant(
            context=_practice.practice_context(body.path, "", None),
            topic=str(problem.get("topic") or ""),
        )
        source_topic = str(problem.get("topic") or "")
        topic = str(spec.get("topic") or "")
        if source_topic and source_topic not in topic:
            spec["topic"] = (topic + "、" + source_topic).strip("、")
        return _practice.add_problem(str(problem.get("module") or ""), spec)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/practice/scenario")
def practice_scenario(body: PracticeScenarioPayload) -> Dict[str, Any]:
    try:
        return _practice.create_scenario(
            title=body.title,
            overview=body.overview,
            problems=[item.model_dump() for item in body.problems],
            plan=[item.model_dump() for item in body.plan],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _block_lang(ws: Dict[str, Any], l1_id: str, l2_id: str, block_index: int) -> str:
    from app.code_camp.model import get_l2

    l2 = get_l2(ws, l1_id, l2_id)
    if not l2:
        return "python"
    blocks = l2.get("content_blocks") or []
    if 0 <= block_index < len(blocks) and isinstance(blocks[block_index], dict):
        return str(blocks[block_index].get("language") or "python")
    return "python"
