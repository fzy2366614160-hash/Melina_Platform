# -*- coding: utf-8 -*-
"""隔夜例句批改。

昨天选了但没交例句的词，不进入遗忘曲线，第二天可以再抽。
已经交了例句、还没批改的，先收进队列。批改通过才推进曲线；没通过的仍算没复习。
"""

from __future__ import annotations

import threading
import time
from datetime import date
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal

from app.apps.english_learning import model as elm

QUEUE_KEY = "pending_sentence_reviews"


def _today() -> str:
    return date.today().isoformat()


def _gloss(word: Optional[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for meaning in (word or {}).get("meanings") or []:
        if not isinstance(meaning, dict):
            continue
        line = (str(meaning.get("pos") or "").strip() + " " + str(meaning.get("definition") or "").strip()).strip()
        if line:
            parts.append(line)
    return "；".join(parts[:4])


def _queue(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = ws.get(QUEUE_KEY)
    if not isinstance(raw, list):
        raw = []
        ws[QUEUE_KEY] = raw
    return raw


def harvest_pending_reviews(ws: Dict[str, Any], include_today: bool = False) -> int:
    """把已提交、未批改的例句收进队列。同一词只收一次。

    默认只收非今日计划，避免打断当天还在进行的学习。
    制定新计划前会把今天已经提交的例句也收进来，避免覆盖计划时丢掉。
    """
    plan = ws.get("daily_plan")
    if not isinstance(plan, dict):
        return 0
    if not include_today and str(plan.get("date") or "") == _today():
        return 0
    queue = _queue(ws)
    seen = {str(item.get("lemma") or "").strip().lower() for item in queue if isinstance(item, dict)}
    added = 0
    for task in plan.get("tasks") or []:
        if not isinstance(task, dict) or task.get("kind") not in ("new_words", "app_words"):
            continue
        for item in task.get("selected") or []:
            if not isinstance(item, dict):
                continue
            study = item.get("study") if isinstance(item.get("study"), dict) else {}
            if study.get("status") != "pending":
                continue
            sentences = [str(s).strip() for s in (study.get("sentences") or study.get("written") or []) if str(s).strip()]
            lemma = str(item.get("lemma") or "").strip().lower()
            if not lemma or not sentences:
                continue
            study["status"] = "queued"
            if lemma in seen:
                continue
            queue.append({
                "lemma": lemma,
                "sentences": sentences,
                "from_date": str(plan.get("date") or ""),
            })
            seen.add(lemma)
            added += 1
    return added


def pending_review_items(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    harvest_pending_reviews(ws)
    return [item for item in _queue(ws) if isinstance(item, dict) and str(item.get("lemma") or "").strip()]


def apply_review_verdicts(ws: Dict[str, Any], verdicts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """通过的词推进遗忘曲线。没通过的移出队列，但不封锁，今天仍可再抽。"""
    by_lemma: Dict[str, Dict[str, Any]] = {}
    for item in verdicts or []:
        if isinstance(item, dict):
            by_lemma[str(item.get("lemma") or "").strip().lower()] = item
    queue = [item for item in _queue(ws) if isinstance(item, dict)]
    if queue and not by_lemma:
        return {"passed": 0, "rejected": 0, "waiting": len(queue), "error": "批改没有返回结果"}
    kept: List[Dict[str, Any]] = []
    passed = 0
    rejected = 0
    for item in queue:
        lemma = str(item.get("lemma") or "").strip().lower()
        verdict = by_lemma.get(lemma)
        if not verdict:
            kept.append(item)
            continue
        word = elm.find_word_by_lemma(ws.get("words") or [], lemma)
        if verdict.get("ok") and isinstance(word, dict):
            elm.mark_review(word, True)
            history = word.get("app_examples") or []
            if history and isinstance(history[-1], dict):
                history[-1]["reason"] = ""
            passed += 1
            continue
        rejected += 1
        reason = str(verdict.get("reason") or "").strip() or "例句没有达到要求。"
        if isinstance(word, dict):
            history = word.get("app_examples") or []
            if history and isinstance(history[-1], dict) and history[-1].get("kind") == "written":
                history[-1]["reason"] = reason
    ws[QUEUE_KEY] = kept
    return {"passed": passed, "rejected": rejected, "waiting": len(kept), "error": ""}


def grade_service_down(detail: str) -> bool:
    """模型或隧道暂时崩了。这种失败隔一会儿再试还有机会。"""
    text = str(detail or "").strip()
    low = text.lower()
    if not text:
        return False
    markers = (
        "internal server error",
        "server error",
        "bad gateway",
        "service unavailable",
        "gateway timeout",
        "timeout",
        "timed out",
        "502",
        "503",
        "504",
    )
    return any(mark in low for mark in markers) or "无法连接" in text


def explain_grade_failure(detail: str) -> str:
    """给原文配一句原因。原文本身留着，方便对照。"""
    low = str(detail or "").lower()
    if "tunnel agent offline" in low or "tunnel closed" in low:
        return "公网入口有响应，云端后端没有挂上隧道。请确认 python net_backend/run.py 在运行。"
    if "无法连接" in str(detail or ""):
        return "桌面没有连上公网入口。"
    if "internal server error" in low or "server error" in low:
        return "请求到了服务器，但服务器内部报错。上面一行是原文。"
    return ""


def public_grade_error(detail: str) -> str:
    raw = str(detail or "").strip() or "没有错误原文"
    note = explain_grade_failure(raw)
    if note:
        return raw + "\n" + note
    return raw


def format_grade_debug(detail: str, *, attempt: int, tries: int, lemmas: List[str]) -> str:
    words = "、".join(lemma for lemma in lemmas if lemma) or "（没有词）"
    return f"单词：{words}\n第 {attempt}/{tries} 次\n{public_grade_error(detail)}"


def review_payload(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    payload: List[Dict[str, Any]] = []
    for item in pending_review_items(ws):
        lemma = str(item.get("lemma") or "").strip().lower()
        word = elm.find_word_by_lemma(ws.get("words") or [], lemma)
        payload.append({
            "lemma": lemma,
            "gloss": _gloss(word if isinstance(word, dict) else None),
            "sentences": list(item.get("sentences") or []),
        })
    return payload


class PendingReviewRunner(QObject):
    """后台批改隔夜例句。结果回到界面线程后再改单词和存盘。"""

    applied = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._running = False
        self._ws: Optional[Dict[str, Any]] = None
        self._on_save = None
        self._payload: List[Dict[str, Any]] = []
        self.told = False
        self._done.connect(self._apply)

    _done = Signal(object)

    def is_running(self) -> bool:
        return self._running

    def kick(self, ws: Dict[str, Any], on_save) -> str:
        self._ws = ws
        self._on_save = on_save
        harvest_pending_reviews(ws)
        items = pending_review_items(ws)
        if not items:
            return "empty"
        if self._running:
            return "busy"
        self._running = True
        self._payload = review_payload(ws)
        if callable(on_save):
            on_save()
        threading.Thread(target=self._work, daemon=True).start()
        return "started"

    def _work(self) -> None:
        from app.apps.english_learning.ai_analyzer import grade_app_examples

        last = ""
        for attempt in range(4):
            try:
                verdicts = grade_app_examples(self._payload)
                self._done.emit({"verdicts": verdicts if isinstance(verdicts, list) else []})
                return
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                if attempt >= 3 or not grade_service_down(last):
                    self._done.emit({
                        "error": format_grade_debug(
                            last,
                            attempt=attempt + 1,
                            tries=4,
                            lemmas=[str(item.get("lemma") or "") for item in self._payload],
                        ),
                    })
                    return
                time.sleep(2 + attempt * 3)

    def _apply(self, message: object) -> None:
        self._running = False
        ws = self._ws
        if not isinstance(ws, dict):
            return
        if isinstance(message, dict) and message.get("error"):
            summary = {
                "passed": 0,
                "rejected": 0,
                "waiting": len(pending_review_items(ws)),
                "error": str(message.get("error") or ""),
            }
        else:
            verdicts = message.get("verdicts") if isinstance(message, dict) else []
            summary = apply_review_verdicts(ws, verdicts if isinstance(verdicts, list) else [])
        if callable(self._on_save):
            self._on_save()
        self.applied.emit(summary)


_runner: Optional[PendingReviewRunner] = None


def pending_runner() -> PendingReviewRunner:
    global _runner
    if _runner is None:
        _runner = PendingReviewRunner()
    return _runner
