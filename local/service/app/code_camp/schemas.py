"""Code Camp API 请求/响应模型。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class L1MovePayload(BaseModel):
    block_id: str
    language: str
    new_order: int = Field(..., ge=0)
    target_language: Optional[str] = None


class L2CreatePayload(BaseModel):
    parent_l1: str
    title: str
    order: Optional[int] = None


class BlockUpdatePayload(BaseModel):
    l1_id: str
    l2_id: str
    block_index: int = Field(..., ge=0)
    block: Dict[str, Any]


class BlockAppendPayload(BaseModel):
    l1_id: str
    l2_id: str
    block: Dict[str, Any]
    index: Optional[int] = None


class L1CreatePayload(BaseModel):
    language: str
    title: str
    order: Optional[int] = None


class L1UpdatePayload(BaseModel):
    block_id: str
    title: str


class L1DeletePayload(BaseModel):
    block_id: str
    language: Optional[str] = None


class L2UpdatePayload(BaseModel):
    parent_l1: str
    sub_block_id: str
    title: str


class L2MovePayload(BaseModel):
    parent_l1: str
    sub_block_id: str
    new_order: int = Field(..., ge=0)


class L2DeletePayload(BaseModel):
    parent_l1: str
    sub_block_id: str


class BlockDeletePayload(BaseModel):
    l1_id: str
    l2_id: str
    block_index: int = Field(..., ge=0)


class LanguageCreatePayload(BaseModel):
    lang_id: str
    title: str
    order: Optional[int] = None


class AiGenerateCodePayload(BaseModel):
    l1_id: str
    l2_id: str
    block_index: int = Field(..., ge=0)
    hint: str = ""
    language: str = ""


class AiExplainCodePayload(BaseModel):
    l1_id: str
    l2_id: str
    block_index: int = Field(..., ge=0)
    language: str = ""
    code: Optional[str] = None


class AiGenerateQuizPayload(BaseModel):
    l1_id: str
    count: int = Field(default=3, ge=1, le=10)
    quiz_types: List[str] = Field(default_factory=lambda: ["theory", "write", "fill_code", "debug", "output_predict"])


class AiAskCodePayload(BaseModel):
    l1_id: str
    l2_id: str
    block_index: int = Field(..., ge=0)
    question: str
    language: str = ""
    code: Optional[str] = None


class PracticePathPayload(BaseModel):
    path: str


class DailyPickPayload(BaseModel):
    algorithm_count: int = Field(default=1, ge=0, le=5)
    scenario_count: int = Field(default=1, ge=0, le=5)
    exclude: List[str] = Field(default_factory=list)


class DailyGradePayload(BaseModel):
    paths: List[str] = Field(default_factory=list)


class DailyNotePayload(BaseModel):
    tasks: List[Dict[str, Any]] = Field(default_factory=list)


class HomeCoachPayload(BaseModel):
    question: str = ""
    tasks: List[Dict[str, Any]] = Field(default_factory=list)
    history: List[Dict[str, Any]] = Field(default_factory=list)


class PracticeSavePayload(BaseModel):
    path: str
    code: str = ""


class PracticeCoachPayload(BaseModel):
    path: str
    mode: str = "ask"
    question: str = ""
    code: str = ""
    cursor: Dict[str, Any] = Field(default_factory=dict)


class PracticeCasePayload(BaseModel):
    args: List[Any]
    want: Any = None


class PracticeProblemPayload(BaseModel):
    title: str
    grade: str
    topic: str = ""
    fn_name: str
    params: List[str]
    statement: str
    cases: List[PracticeCasePayload]


class PracticePlanStepPayload(BaseModel):
    day: int = 1
    title: str = ""
    problem_nos: List[str] = Field(default_factory=list)
    note: str = ""


class PracticeScenarioPayload(BaseModel):
    title: str
    overview: str = ""
    problems: List[PracticeProblemPayload]
    plan: List[PracticePlanStepPayload] = Field(default_factory=list)
