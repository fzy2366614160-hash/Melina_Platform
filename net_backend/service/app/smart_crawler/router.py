# -*- coding: utf-8 -*-
"""智能爬虫 demo 的 HTTP 入口。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.smart_crawler.bank_run import run_bank_demo
from app.smart_crawler.context_run import run_context_suite
from app.smart_crawler.session import run_demo

router = APIRouter(prefix="/api/smart-crawler", tags=["smart-crawler"])


class DemoPayload(BaseModel):
    assistant_id: str = ""
    username: str = Field("demo", max_length=64)
    password: str = Field("demo", max_length=64)


class BankPayload(BaseModel):
    kind: str = "speaking"
    exam: str = Field("雅思", max_length=32)


@router.post("/demo")
def run_crawler_demo(body: DemoPayload | None = None) -> Dict[str, Any]:
    payload = body or DemoPayload()
    return run_demo(
        assistant_id=payload.assistant_id.strip(),
        username=payload.username,
        password=payload.password,
    )


@router.post("/bank")
def run_bank(body: BankPayload | None = None) -> Dict[str, Any]:
    payload = body or BankPayload()
    return run_bank_demo(payload.kind.strip(), payload.exam.strip() or "雅思")


@router.post("/context")
def run_context() -> Dict[str, Any]:
    return run_context_suite()
