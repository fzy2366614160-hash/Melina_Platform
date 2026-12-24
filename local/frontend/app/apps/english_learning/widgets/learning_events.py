# -*- coding: utf-8 -*-
"""学习活动埋点 / 事件总线（阅读器与每日计划优化的总体初步框架）。

设计哲学：固定场景 + 埋点。
各学习场景在「完成一个可计数的原子动作」时，通过 record() 发送一个
ActivityEvent；每日计划页订阅总线，自动把增量累加到当日任务的对应条目，
并把「今日要完成的单词 / 短语 / 例句个体」在摊位表中划去。

事件类型（kind）：
  WORD_FILTERED     单词书过滤模式：cursor 前进一步 = 过滤了一个词
  WORD_STUDIED      完成一个单词的学习（生词 / 应用词）
  PHRASE_STUDIED    完成一组 / 一个短语的学习
  SENTENCE_STUDIED  完成一个例句的学习
  WRITING_SUBMITTED 写作提交评分
  SPEAKING_DONE     口语考试完成
  RECORDING_DONE    单题录音结束
  READING_DONE      阅读完成（meta.source: "news" / "novel"）
  LISTENING_DONE    听力提交

事件 → 每日计划任务的映射见 daily_plan_view._EVENT_TASK_MAP。
写作 / 口语 / 阅读 / 听力 的具体触发点目前为初步实现，后续可在此框架上细化。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from PySide2.QtCore import QObject, Signal


# ── 事件类型常量 ──────────────────────────────────────────────────────────────
WORD_FILTERED = "word_filtered"
WORD_STUDIED = "word_studied"
PHRASE_STUDIED = "phrase_studied"
SENTENCE_STUDIED = "sentence_studied"
WRITING_SUBMITTED = "writing_submitted"
SPEAKING_DONE = "speaking_done"
RECORDING_DONE = "recording_done"
READING_DONE = "reading_done"
LISTENING_DONE = "listening_done"


@dataclass
class ActivityEvent:
    kind: str
    ref_id: Optional[str] = None          # 单个个体（单词 / 例句）的引用 id
    ref_ids: List[str] = field(default_factory=list)  # 一组个体（短语组）
    book_id: Optional[str] = None         # 单词书 id（过滤场景专用）
    count: int = 1                        # 本次增量
    meta: Dict[str, Any] = field(default_factory=dict)  # 扩展信息，如 source
    ts: float = field(default_factory=time.time)


class _ActivityBus(QObject):
    activity = Signal(ActivityEvent)

    def post(self, ev: ActivityEvent) -> None:
        self.activity.emit(ev)


_bus = _ActivityBus()


def bus() -> _ActivityBus:
    """全局唯一的活动事件总线。"""
    return _bus


def record(
    kind: str,
    *,
    ref_id: Optional[str] = None,
    ref_ids: Optional[List[str]] = None,
    book_id: Optional[str] = None,
    count: int = 1,
    meta: Optional[Dict[str, Any]] = None,
) -> None:
    """发送一个学习活动事件（埋点）。"""
    _bus.post(
        ActivityEvent(
            kind=kind,
            ref_id=ref_id,
            ref_ids=list(ref_ids or []),
            book_id=book_id,
            count=count,
            meta=dict(meta or {}),
        )
    )
