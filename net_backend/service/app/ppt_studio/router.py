"""PPT Studio FastAPI 路由。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException

from app.ppt_studio.designer import PptDesignerAgent
from app.ppt_studio.model import ApplyPlanRequest, EditSlideRequest, TextToPlanRequest
from app.ppt_studio.service import PptStudioService

_service = PptStudioService()
_designer = PptDesignerAgent()

router = APIRouter(prefix="/api/ppt-studio", tags=["ppt-studio"])


@router.get("/projects")
def list_projects() -> Dict[str, Any]:
    return {"projects": _service.list_projects()}


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> Dict[str, Any]:
    project = _service.load_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project.model_dump()


@router.post("/design/plan")
def design_plan(body: TextToPlanRequest) -> Dict[str, Any]:
    """Text → Slide Plan（Designer Agent Step 1-3）。"""
    plan = _designer.plan_from_text(body.text, title=body.title)
    return {"ok": True, "plan": plan.model_dump()}


@router.post("/design/apply")
def apply_plan(body: ApplyPlanRequest) -> Dict[str, Any]:
    """Slide Plan → project.json（须由 Render 工具导出 pptx）。"""
    project = _service.load_project(body.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return {
        "ok": True,
        "message": "Phase 2：请在桌面端执行 apply；后端 Scene 将串联完整流水线。",
        "plan_items": len(body.plan.items),
        "project_id": body.project_id,
    }


@router.post("/design/edit-slide")
def edit_slide(body: EditSlideRequest) -> Dict[str, Any]:
    project = _service.load_project(body.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    if body.slide_index < 0 or body.slide_index >= len(project.slides):
        raise HTTPException(status_code=400, detail="幻灯片索引无效")
    return {
        "ok": True,
        "message": "Phase 2：单页 AI 编辑请在桌面端触发 Designer。",
        "instruction": body.instruction,
        "slide_index": body.slide_index,
    }
