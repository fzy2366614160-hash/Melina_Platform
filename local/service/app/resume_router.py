"""简历导入：文字材料总结，以及把总结写进用户自己的 PPT 模板。"""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.resume_service import suggest_replacements, summarize_material

router = APIRouter(prefix="/api/resume", tags=["resume"])


class IngestBody(BaseModel):
    text: str = ""
    filename: str = ""


class FillBody(BaseModel):
    texts: List[Dict[str, Any]] = Field(default_factory=list)


def build_router(llm_repo, personal_repo) -> APIRouter:
    @router.post("/ingest")
    def ingest(body: IngestBody) -> Dict[str, Any]:
        return summarize_material(body.text, llm_repo, personal_repo)

    @router.post("/fill-template")
    def fill_template(body: FillBody) -> Dict[str, Any]:
        return suggest_replacements(body.texts, llm_repo, personal_repo)

    return router
