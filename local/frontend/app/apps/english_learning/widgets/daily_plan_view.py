# -*- coding: utf-8 -*-
"""综合每日计划（新页面）。

设计要点（对照需求）：
1. 默认每日任务设置：用户可在设置面板调整各任务「默认数量」。
2. 生成今日计划：点击按钮 → 弹窗，数量预填默认设置，用户可现场调整；确认后生成今日计划。
3. 综合任务类型：单词书过滤推进 / 生单词学习 / 应用单词学习 / 阅读新闻网站 /
   小说阅读 / 作文写作 / 听力练习 / 模拟考试。计划只规定「数量」，不预选具体条目。
4. 完成统计：学习动作写入进度，卡片上显示已完成数量，不提供手动加减。

数据存放：
  ws["daily_plan_config"]: { <kind>: 默认数量, "wordbook_id":..., "novel_id":... }
  ws["daily_plan"]: { "date":..., "tasks":[...], "booths": {"words":[], "phrases":[], "sentences":[]} }
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtGui import QIntValidator
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.pending_reviews import pending_review_items, pending_runner
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from app.apps.english_learning.widgets.wordbook_panel import load_word_books
from .learning_events import (  # noqa: E402
    bus,
    record,
    WORD_FILTERED, WORD_STUDIED, PHRASE_STUDIED, SENTENCE_STUDIED,
    WRITING_SUBMITTED, SPEAKING_DONE, RECORDING_DONE, READING_DONE, LISTENING_DONE,
)


# ── 任务类型定义 ──────────────────────────────────────────────────────────────

# (kind, 标题, 单位, 默认数量, 是否支持单词摊位)
TASK_DEFS: List[Dict[str, Any]] = [
    {"kind": "wordbook_filter", "title": "单词书过滤推进", "unit": "词", "default": 200, "booth": "word"},
    {"kind": "new_words", "title": "生单词学习", "unit": "个", "default": 50, "booth": "word"},
    {"kind": "app_words", "title": "应用单词学习", "unit": "个", "default": 100, "booth": "word"},
    {"kind": "sentence_review", "title": "例句复习", "unit": "句", "default": 15, "booth": "sentence"},
    {"kind": "news_read", "title": "阅读新闻网站", "unit": "篇", "default": 30, "booth": None},
    {"kind": "novel_read", "title": "小说阅读", "unit": "篇", "default": 3, "booth": None},
    {"kind": "essay", "title": "作文写作", "unit": "篇", "default": 2, "booth": None},
    {"kind": "mock", "title": "口语练习", "unit": "题", "default": 4, "booth": None},
]

KIND_TITLE = {d["kind"]: d["title"] for d in TASK_DEFS}
KIND_UNIT = {d["kind"]: d["unit"] for d in TASK_DEFS}

DEFAULT_CONFIG: Dict[str, Any] = {d["kind"]: d["default"] for d in TASK_DEFS}


# ── 数据层 ────────────────────────────────────────────────────────────────────

def _today_str() -> str:
    return date.today().isoformat()


def ensure_config(ws: Dict[str, Any]) -> Dict[str, Any]:
    cfg = ws.setdefault("daily_plan_config", {})
    if not isinstance(cfg, dict):
        cfg = {}
        ws["daily_plan_config"] = cfg
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    cfg.setdefault("wordbook_id", "")
    cfg.setdefault("novel_id", "")
    cfg.setdefault("new_words_book", "")
    cfg.setdefault("mock_part1", 2)
    cfg.setdefault("mock_part23", 2)
    # 单词书过滤推进：支持按单词书分别设定（每个单词书为独立条目）
    if "wordbook_plans" not in cfg:
        old_bid = str(cfg.get("wordbook_id", "") or "")
        plans = []
        if old_bid:
            try:
                from app.apps.english_learning.widgets.wordbook_panel import load_word_books
                books = {str(b.get("id")): b for b in (load_word_books() or []) if isinstance(b, dict)}
                plans.append({
                    "book_id": old_bid,
                    "book_name": books.get(old_bid, {}).get("name", old_bid),
                    "count": int(cfg.get("wordbook_filter", 200)),
                })
            except Exception:
                plans.append({"book_id": old_bid, "book_name": old_bid, "count": int(cfg.get("wordbook_filter", 200))})
        cfg["wordbook_plans"] = plans
    return cfg


def retire_legacy_daily_plan_for_today(ws: Dict[str, Any]) -> None:
    """canonical daily_plan 生效后，归档同日 legacy daily_plans[] 条目，避免双源。"""
    today = _today_str()
    plans = ws.get("daily_plans")
    if not isinstance(plans, list):
        return
    kept: List[Any] = []
    archived = ws.setdefault("_archived_daily_plans", [])
    if not isinstance(archived, list):
        archived = []
        ws["_archived_daily_plans"] = archived
    for p in plans:
        if isinstance(p, dict) and str(p.get("date", "")) == today:
            snap = dict(p)
            snap["_archived_at"] = today
            snap["_reason"] = "superseded_by_daily_plan"
            archived.append(snap)
        else:
            kept.append(p)
    ws["daily_plans"] = kept


def ensure_daily_plan_shape(ws: Dict[str, Any]) -> None:
    """workspace 加载时：配置默认值 + legacy 迁移 + 退役双写。"""
    ensure_config(ws)
    migrate_legacy_daily_plans(ws)
    plan = ws.get("daily_plan")
    if isinstance(plan, dict) and str(plan.get("date", "")) == _today_str():
        retire_legacy_daily_plan_for_today(ws)


def get_today_plan(ws: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ensure_daily_plan_shape(ws)
    plan = ws.get("daily_plan")
    if isinstance(plan, dict) and plan.get("date") == _today_str():
        return plan
    return None


def migrate_legacy_daily_plans(ws: Dict[str, Any]) -> None:
    """将 legacy daily_plans[] 中「今日」条目迁入 ws.daily_plan（不丢数据）。"""
    raw = ws.get("daily_plan")
    if isinstance(raw, dict) and str(raw.get("date", "")) == _today_str():
        return
    plans = ws.get("daily_plans")
    if not isinstance(plans, list):
        return
    today = _today_str()
    legacy: Optional[Dict[str, Any]] = None
    for p in plans:
        if isinstance(p, dict) and str(p.get("date", "")) == today:
            legacy = p
            break
    if legacy is None:
        return
    cfg = ensure_config(ws)
    logs = legacy.get("practice_logs") if isinstance(legacy.get("practice_logs"), dict) else {}
    tasks: List[Dict[str, Any]] = []
    for d in TASK_DEFS:
        kind = str(d["kind"])
        target = int(cfg.get(kind, d["default"]))
        done = 0
        if kind == "mock" and isinstance(logs.get("speaking"), dict) and logs["speaking"].get("done"):
            done = target
        elif kind == "essay" and isinstance(logs.get("writing"), dict) and logs["writing"].get("done"):
            done = target
        elif kind in ("news_read", "novel_read") and isinstance(logs.get("reading"), dict) and logs["reading"].get("done"):
            done = target
        elif kind == "sentence_review" and isinstance(logs.get("listening"), dict) and logs["listening"].get("done"):
            done = min(target, max(1, target))
        tasks.append(
            {
                "id": kind,
                "kind": kind,
                "title": d["title"],
                "target": target,
                "done": done,
            }
        )
    ws["daily_plan"] = {
        "date": today,
        "tasks": tasks,
        "booths": {"words": [], "phrases": [], "sentences": []},
        "_migrated_from": "daily_plans",
        "_legacy_snapshot": {
            "review_word_ids": list(legacy.get("review_word_ids") or []),
            "practice_logs": dict(logs) if isinstance(logs, dict) else {},
        },
    }
    retire_legacy_daily_plan_for_today(ws)


def _task_is_complete(plan: Dict[str, Any], kind: str) -> bool:
    for t in plan.get("tasks") or []:
        if not isinstance(t, dict) or str(t.get("kind", "")) != kind:
            continue
        target = int(t.get("target", 0) or 0)
        done = int(t.get("done", 0) or 0)
        return target > 0 and done >= target
    return False


def _practice_scores_from_plan(plan: Dict[str, Any]) -> Dict[str, float]:
    snap = plan.get("_legacy_snapshot") if isinstance(plan.get("_legacy_snapshot"), dict) else {}
    logs = snap.get("practice_logs") if isinstance(snap.get("practice_logs"), dict) else {}
    out: Dict[str, float] = {}
    for key in ("listening", "speaking", "reading", "writing"):
        info = logs.get(key)
        if isinstance(info, dict):
            out[key] = float(info.get("score", 0) or 0)
    return out


def _plan_word_counts(plan: Dict[str, Any]) -> tuple[int, int]:
    """从 canonical tasks 推导复习/新词目标数；无任务时回退 legacy snapshot。"""
    review = 0
    new = 0
    for t in plan.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        kind = str(t.get("kind", ""))
        target = int(t.get("target", 0) or 0)
        if kind == "new_words":
            new += target
        elif kind in ("app_words", "wordbook_filter"):
            review += target
    if new or review:
        return review, new
    snap = plan.get("_legacy_snapshot") if isinstance(plan.get("_legacy_snapshot"), dict) else {}
    review_ids = snap.get("review_word_ids") if isinstance(snap.get("review_word_ids"), list) else []
    return len(review_ids), 0


def bump_practice_from_engine(ws: Dict[str, Any], practice_type: str, score: float = 0) -> None:
    """DailyEngine 标记完成时同步到 canonical daily_plan（若存在）。"""
    plan = get_today_plan(ws)
    if not plan:
        return
    task_map = {
        "listening": ("sentence_review",),
        "speaking": ("mock",),
        "writing": ("essay",),
        "reading": ("news_read", "novel_read"),
    }
    kinds = task_map.get(practice_type) or ()
    for t in plan.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        if str(t.get("kind", "")) not in kinds:
            continue
        target = int(t.get("target", 0) or 0)
        if target > 0:
            t["done"] = target
            break
    snap = plan.setdefault("_legacy_snapshot", {})
    if not isinstance(snap, dict):
        snap = {}
        plan["_legacy_snapshot"] = snap
    logs = snap.setdefault("practice_logs", {})
    if not isinstance(logs, dict):
        logs = {}
        snap["practice_logs"] = logs
    logs[practice_type] = {"done": True, "score": float(score)}


def home_practice_logs(ws: Dict[str, Any]) -> Dict[str, Any]:
    """首页「听说读写」进度：优先 canonical daily_plan，否则 legacy DailyEngine。"""
    plan = get_today_plan(ws)
    if plan:
        scores = _practice_scores_from_plan(plan)
        reading_done = _task_is_complete(plan, "news_read") or _task_is_complete(plan, "novel_read")
        return {
            "listening": {
                "done": _task_is_complete(plan, "sentence_review"),
                "score": scores.get("listening", 0),
            },
            "speaking": {
                "done": _task_is_complete(plan, "mock"),
                "score": scores.get("speaking", 0),
            },
            "reading": {
                "done": reading_done,
                "score": scores.get("reading", 0),
            },
            "writing": {
                "done": _task_is_complete(plan, "essay"),
                "score": scores.get("writing", 0),
            },
        }
    from app.apps.english_learning.daily_engine import DailyEngine

    legacy = DailyEngine(ws).get_or_create_today_plan()
    logs = legacy.get("practice_logs")
    return logs if isinstance(logs, dict) else {}


def home_plan_overview(ws: Dict[str, Any]) -> Dict[str, Any]:
    """首页概览数字：canonical plan 优先。"""
    plan = get_today_plan(ws)
    if plan:
        review_n, new_n = _plan_word_counts(plan)
        return {
            "date": plan.get("date", ""),
            "review_count": review_n,
            "new_count": new_n,
            "practice_logs": home_practice_logs(ws),
            "stats": {},
        }
    from app.apps.english_learning.daily_engine import DailyEngine

    legacy = DailyEngine(ws).get_or_create_today_plan()
    return {
        "date": legacy.get("date", ""),
        "review_count": len(legacy.get("review_word_ids") or []),
        "new_count": len(legacy.get("new_word_ids") or []),
        "practice_logs": legacy.get("practice_logs") or {},
        "stats": legacy.get("stats") or {},
    }


def generate_plan(
    ws: Dict[str, Any],
    tasks: List[Dict[str, Any]],
    on_save: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """生成（覆盖）今日计划。tasks 为已带 target 的任务列表。"""
    current = ws.get("daily_plan")
    if isinstance(current, dict) and str(current.get("date") or "") not in ("", _today_str()):
        ws["daily_plan_prev"] = current
    plan = {
        "date": _today_str(),
        "tasks": tasks,
        "booths": {"words": [], "phrases": [], "sentences": []},
    }
    ws["daily_plan"] = plan
    retire_legacy_daily_plan_for_today(ws)
    if callable(on_save):
        on_save()
    return plan


def plan_progress(ws: Dict[str, Any]) -> Dict[str, int]:
    plan = get_today_plan(ws)
    if not plan:
        return {"done": 0, "target": 0}
    done = 0
    target = 0
    for t in plan.get("tasks") or []:
        done += int(t.get("done", 0))
        target += int(t.get("target", 0))
    return {"done": done, "target": target}


# ── 弹窗：生成今日计划（数量可现场调整） ───────────────────────────────────────

# DailyPlanGenerateDialog 已移除：生成逻辑已合并到 ComprehensiveDailyPlanPage 的统一「生成今日计划」页

# ── 每日计划页 ───────────────────────────────────────────────────────────────

class ComprehensiveDailyPlanPage(QWidget):
    request_jump = Signal(str, str)  # (kind: word/phrase/sentence, ref_id)
    plan_changed = Signal()

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: Callable[[], None],
        parent: Optional[QWidget] = None,
        *,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._compact = bool(compact)
        self._build_ui()
        bus().activity.connect(self._on_activity)
        self._activity_refresh = QTimer(self)
        self._activity_refresh.setSingleShot(True)
        self._activity_refresh.timeout.connect(self._flush_activity_refresh)
        self._pending_blocked = False
        self._pending_day = ""
        pending_runner().applied.connect(self._on_pending_applied)
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        pad = 8 if self._compact else 16
        root.setContentsMargins(pad, pad, pad, pad)
        root.setSpacing(12)

        self._pending_box = QWidget()
        pending_row = QHBoxLayout(self._pending_box)
        pending_row.setContentsMargins(0, 0, 0, 0)
        pending_row.setSpacing(8)
        self._pending_banner = QLabel("")
        self._pending_banner.setWordWrap(True)
        self._pending_banner.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._pending_banner.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._pending_banner.setStyleSheet(label_css(FONT_BODY, "#fbbf24"))
        self._pending_retry = QPushButton("重新批改")
        self._pending_retry.setMinimumHeight(int(FONT_BODY * 1.6) + 8)
        self._pending_retry.setCursor(Qt.PointingHandCursor)
        self._pending_retry.setStyleSheet(el_theme.btn_ghost_qss())
        self._pending_retry.clicked.connect(self._kick_pending_grade)
        pending_row.addWidget(self._pending_banner, 1)
        pending_row.addWidget(self._pending_retry, 0)
        self._pending_box.hide()
        root.addWidget(self._pending_box, 0)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        # ── 主页 ──
        main = QWidget()
        ml = QVBoxLayout(main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(12)

        self._btn_settings = QPushButton("生成今日计划")
        self._btn_settings.setMinimumHeight(40)
        self._btn_settings.setCursor(Qt.PointingHandCursor)
        self._btn_settings.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_settings.clicked.connect(self._open_plan_settings)
        if not self._compact:
            head = QHBoxLayout()
            head.setSpacing(12)
            title = QLabel("每日计划")
            title.setStyleSheet(label_css(FONT_H2, "#e2e8f0", weight=800))
            head.addWidget(title, 0)
            head.addStretch(1)
            head.addWidget(self._btn_settings, 0)
            ml.addLayout(head, 0)

        # 主体滚动区
        self._scroll = QScrollArea()
        self._scroll.setObjectName("DailyPlanScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(
            "#DailyPlanScroll { background:transparent; border:none; }"
            "#DailyPlanScroll QScrollBar:vertical { width:6px; background:transparent; margin:0; }"
            "#DailyPlanScroll QScrollBar::handle:vertical { background:#475569; min-height:24px; border-radius:3px; }"
            "#DailyPlanScroll QScrollBar::add-line:vertical, #DailyPlanScroll QScrollBar::sub-line:vertical { height:0; width:0; }"
            "#DailyPlanScroll QScrollBar::add-page:vertical, #DailyPlanScroll QScrollBar::sub-page:vertical { background:transparent; }"
        )
        self._inner = QWidget()
        self._inner_lay = QVBoxLayout(self._inner)
        self._inner_lay.setContentsMargins(0, 0, 0, 0)
        self._inner_lay.setSpacing(12)
        self._scroll.setWidget(self._inner)
        ml.addWidget(self._scroll, 1)

        self._main_page = main
        self._stack.addWidget(main)

        # ── 设置页 ──
        self._settings_page = QWidget()
        self._build_settings_page()
        self._stack.addWidget(self._settings_page)
        self._stack.setCurrentWidget(main)

    # ── 设置页（默认计划，可精确到单词书） ──
    def _build_settings_page(self) -> None:
        page = self._settings_page
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # 头部：返回 + 标题
        head = QHBoxLayout()
        head.setSpacing(12)
        back = QPushButton("← 返回")
        back.setMinimumHeight(40)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(lambda: self._stack.setCurrentWidget(self._main_page))
        head.addWidget(back, 0)
        t = QLabel("生成今日计划")
        t.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        head.addWidget(t, 0)
        head.addStretch(1)
        lay.addLayout(head, 0)

        cap = QLabel("数量会先填成已保存的默认。改完只想用于今天，点「生成今日计划」。"
                     "想以后每天都这样，再点「保存为默认」。单词过滤和两种单词学习在这里只定数量，不选具体的书。")
        cap.setWordWrap(True)
        cap.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(cap, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(20)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        cfg = ensure_config(self._ws)

        from app.apps.english_learning.word_pools import app_word_summary, new_word_summary

        # ──1. 单词书过滤：只定数量，任何单词书的过滤都计入这一项──
        wb_sec = self._section("单词书过滤推进")
        wb_row = QFrame()
        wb_row.setStyleSheet("QFrame { background:#111c30; border:none; }")
        wb_lay = QHBoxLayout(wb_row)
        wb_lay.setContentsMargins(10, 8, 10, 8)
        wb_lay.setSpacing(10)
        wb_name = QLabel("过滤数量")
        wb_name.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        wb_name.setMinimumWidth(150)
        wb_lay.addWidget(wb_name, 0)
        self._filter_spin = QSpinBox()
        self._filter_spin.setRange(0, 9999)
        self._filter_spin.setValue(int(cfg.get("wordbook_filter", 200)))
        self._filter_spin.setMinimumHeight(42)
        self._filter_spin.setStyleSheet(_SPIN_QSS)
        wb_lay.addWidget(self._filter_spin, 0)
        wb_lay.addWidget(QLabel("词"), 0)
        wb_lay.addStretch(1)
        wb_sec.body.addWidget(wb_row)
        wb_hint = QLabel("不选具体单词书。之后在任何一本单词书里每过滤一个词，这项就加一。")
        wb_hint.setWordWrap(True)
        wb_hint.setStyleSheet(label_css(FONT_XS, "#64748b"))
        wb_sec.body.addWidget(wb_hint)
        il.addWidget(wb_sec.frame)

        # ──2. 生单词：只定数量，并给出库内可学统计──
        nw_sec = self._section("生单词学习")
        nw_row = QFrame()
        nw_row.setStyleSheet("QFrame { background:#111c30; border:none; }")
        nw_lay = QHBoxLayout(nw_row)
        nw_lay.setContentsMargins(10, 8, 10, 8)
        nw_lay.setSpacing(10)
        nw_name = QLabel("学习数量")
        nw_name.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        nw_name.setMinimumWidth(150)
        nw_lay.addWidget(nw_name, 0)
        self._new_words_spin = QSpinBox()
        self._new_words_spin.setRange(0, 9999)
        self._new_words_spin.setValue(int(cfg.get("new_words", 50)))
        self._new_words_spin.setMinimumHeight(42)
        self._new_words_spin.setStyleSheet(_SPIN_QSS)
        nw_lay.addWidget(self._new_words_spin, 0)
        nw_lay.addWidget(QLabel("个"), 0)
        nw_lay.addStretch(1)
        nw_sec.body.addWidget(nw_row)
        nw_stat = QLabel(self._new_word_stat_text(new_word_summary(self._ws)))
        nw_stat.setWordWrap(True)
        nw_stat.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        nw_sec.body.addWidget(nw_stat)
        il.addWidget(nw_sec.frame)
        self._new_word_stat = nw_stat

        app_stat = QLabel(self._app_word_stat_text(app_word_summary(self._ws)))
        app_stat.setWordWrap(True)
        app_stat.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._app_word_stat = app_stat

        # ──3. 小说阅读 ──
        nov_sec = self._build_novel_section(cfg.get("novel_plan") or {})
        il.addWidget(nov_sec)

        # ──4. 其他任务数量 ──
        other = self._section("其他任务数量")
        self._set_spins: Dict[str, QSpinBox] = {}
        ol = other.body
        ol.setSpacing(10)
        for d in TASK_DEFS:
            if d["kind"] in ("wordbook_filter", "new_words", "novel_read", "listening"):
                continue
            rf = QFrame()
            rf.setStyleSheet("QFrame { background:#111c30; border:none; }")
            row = QHBoxLayout(rf)
            row.setContentsMargins(10, 8, 10, 8)
            row.setSpacing(10)
            if d["kind"] == "mock":
                name = QLabel("口语练习")
                name.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
                name.setMinimumWidth(150)
                row.addWidget(name, 0)
                row.addWidget(QLabel("Part1"), 0)
                s1 = QSpinBox(); s1.setRange(0, 9999); s1.setValue(int(cfg.get("mock_part1", 2)))
                s1.setMinimumHeight(42); s1.setStyleSheet(_SPIN_QSS)
                row.addWidget(s1, 0)
                row.addWidget(QLabel("Part2&3"), 0)
                s2 = QSpinBox(); s2.setRange(0, 9999); s2.setValue(int(cfg.get("mock_part23", 2)))
                s2.setMinimumHeight(42); s2.setStyleSheet(_SPIN_QSS)
                row.addWidget(s2, 0)
                self._set_spins["mock_part1"] = s1
                self._set_spins["mock_part23"] = s2
                row.addStretch(1)
                ol.addWidget(rf)
                continue
            name = QLabel(d["title"])
            name.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
            name.setMinimumWidth(150)
            row.addWidget(name, 0)
            sp = QSpinBox()
            sp.setMinimum(0)
            sp.setMaximum(9999)
            sp.setValue(int(cfg.get(d["kind"], d["default"])))
            sp.setMinimumHeight(42)
            sp.setStyleSheet(_SPIN_QSS)
            self._set_spins[d["kind"]] = sp
            row.addWidget(sp, 0)
            unit = QLabel(d["unit"])
            unit.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            row.addWidget(unit, 0)
            row.addStretch(1)
            ol.addWidget(rf)
            if d["kind"] == "app_words" and getattr(self, "_app_word_stat", None) is not None:
                ol.addWidget(self._app_word_stat)
        self._carry_row = QFrame()
        self._carry_row.setObjectName("EssayCarryRow")
        self._carry_row.setStyleSheet("#EssayCarryRow { background:#111c30; border:none; }")
        carry_lay = QHBoxLayout(self._carry_row)
        carry_lay.setContentsMargins(10, 8, 10, 8)
        carry_lay.setSpacing(10)
        self._carry_box = QCheckBox()
        self._carry_box.setObjectName("EssayCarryCheck")
        self._carry_box.setChecked(True)
        self._carry_box.setCursor(Qt.PointingHandCursor)
        self._carry_box.setStyleSheet(
            "#EssayCarryCheck { color:#f8fafc; spacing:8px; }"
            "#EssayCarryCheck::indicator { width:18px; height:18px; }"
        )
        self._carry_label = QLabel("")
        self._carry_label.setWordWrap(True)
        self._carry_label.setStyleSheet(label_css(FONT_BODY, "#fbbf24"))
        carry_lay.addWidget(self._carry_box, 0, Qt.AlignTop)
        carry_lay.addWidget(self._carry_label, 1)
        ol.addWidget(self._carry_row)
        self._refresh_essay_carry()
        il.addWidget(other.frame)

        il.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        save_btn = QPushButton("保存为默认")
        save_btn.setMinimumHeight(44)
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setStyleSheet(el_theme.btn_ghost_qss())
        save_btn.clicked.connect(self._on_save_default)
        self._gen_btn = QPushButton("生成今日计划")
        self._gen_btn.setMinimumHeight(44)
        self._gen_btn.setCursor(Qt.PointingHandCursor)
        self._gen_btn.setStyleSheet(el_theme.btn_primary_qss())
        self._gen_btn.clicked.connect(self._on_generate_plan)
        actions.addWidget(save_btn, 1)
        actions.addWidget(self._gen_btn, 1)
        lay.addLayout(actions, 0)
    def _section(self, title: str):
        frame = QFrame()
        frame.setStyleSheet("QFrame { background:#0b1220; border:none; }")
        v = QVBoxLayout(frame)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)
        tl = QLabel(title)
        tl.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=800))
        v.addWidget(tl, 0)
        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        v.addLayout(body)

        class _Sec:
            pass
        sec = _Sec()
        sec.frame = frame
        sec.body = body
        return sec

    def _book_learnable_count(self, book: Dict[str, Any]) -> int:
        from app.apps.english_learning.model import _word_lemma_map
        words = book.get("words") or []
        learned = _word_lemma_map(self._ws)
        n = 0
        for w in words:
            lem = str(w).strip().lower()
            if lem and lem not in learned:
                n += 1
        return n

    def _book_reviewable_count(self, book: Dict[str, Any]) -> int:
        """本书中已进入本地词库（已学）的单词数 —— 即可用于复习的数量。"""
        from app.apps.english_learning.model import _word_lemma_map
        words = book.get("words") or []
        learned = _word_lemma_map(self._ws)
        n = 0
        for w in words:
            lem = str(w).strip().lower()
            if lem and lem in learned:
                n += 1
        return n

    def _add_nw_row(self, plan: Optional[Dict[str, Any]] = None) -> None:
        plan = plan or {"book_id": "", "count": 20}
        row = QFrame()
        row.setStyleSheet("QFrame { background:#111c30; border:none; }")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(10, 8, 10, 8)
        rl.setSpacing(10)

        combo = QComboBox()
        combo.setMinimumHeight(42)
        combo.setMaximumWidth(240)
        combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        combo.addItem("（选择单词书）", "")
        try:
            for b in (load_word_books() or []):
                if isinstance(b, dict) and b.get("id"):
                    combo.addItem(str(b.get("name", b["id"])), str(b["id"]))
        except Exception:
            pass
        idx = combo.findData(str(plan.get("book_id") or ""))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        rl.addWidget(combo, 0)

        info = QLabel("")
        info.setStyleSheet(label_css(FONT_XS, "#64748b"))
        rl.addWidget(info, 0)
        rl.addStretch(1)

        sp = QSpinBox()
        sp.setMinimum(0)
        sp.setMaximum(9999)
        sp.setValue(int(plan.get("count", 20)))
        sp.setMinimumHeight(42)
        sp.setStyleSheet(_SPIN_QSS)
        rl.addWidget(sp, 0)
        cnt_lab = QLabel("词")
        cnt_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        rl.addWidget(cnt_lab, 0)

        del_btn = QPushButton("删除")
        del_btn.setMinimumHeight(42)
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(el_theme.btn_ghost_qss())
        rl.addWidget(del_btn, 0)

        row._combo = combo
        row._spin = sp
        row._info = info
        self._nw_list.addWidget(row)

        def _refresh_info(_=None):
            bid = str(combo.currentData() or "")
            if not bid:
                info.setText("")
                return
            try:
                for b in (load_word_books() or []):
                    if isinstance(b, dict) and str(b.get("id")) == bid:
                        nn = self._book_learnable_count(b)
                        rv = self._book_reviewable_count(b)
                        info.setText("可复习 %d · 可学新词 %d" % (rv, nn))
                        sp.setMaximum(max(1, nn) if nn > 0 else 9999)
                        break
            except Exception:
                pass
        combo.currentIndexChanged.connect(_refresh_info)
        _refresh_info()
        del_btn.clicked.connect(lambda: self._remove_nw_row(row))

    def _remove_nw_row(self, row: QWidget) -> None:
        self._nw_list.removeWidget(row)
        row.deleteLater()

    def _build_novel_section(self, plan: Dict[str, Any]) -> QWidget:
        sec = self._section("小说阅读（从我的书架里选）")
        sel_frame = QFrame()
        sel_frame.setStyleSheet("QFrame { background:#111c30; border:none; }")
        sel = QHBoxLayout(sel_frame)
        sel.setContentsMargins(10, 8, 10, 8)
        sel.setSpacing(10)
        lab = QLabel("小说")
        lab.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        lab.setMinimumWidth(150)
        sel.addWidget(lab, 0)
        combo = QComboBox()
        combo.setMinimumHeight(42)
        combo.setMaximumWidth(280)
        combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        combo.addItem("（选择小说）", "")
        try:
            from app.apps.english_learning.widgets.reading_home import load_novel_list
            novels = load_novel_list(self._ws) or []
        except Exception:
            novels = []
        for ndata in novels:
            if isinstance(ndata, dict) and ndata.get("book_id"):
                combo.addItem(str(ndata.get("title", ndata["book_id"])), str(ndata["book_id"]))
        idx = combo.findData(str(plan.get("book_id") or ""))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        sel.addWidget(combo, 0)
        sel.addStretch(1)
        sec.body.addWidget(sel_frame)

        crow_frame = QFrame()
        crow_frame.setStyleSheet("QFrame { background:#111c30; border:none; }")
        crow = QHBoxLayout(crow_frame)
        crow.setContentsMargins(10, 8, 10, 8)
        crow.setSpacing(10)
        cl = QLabel("阅读章数")
        cl.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        cl.setMinimumWidth(150)
        crow.addWidget(cl, 0)
        sp = QSpinBox()
        sp.setMinimum(1)
        sp.setMaximum(999)
        sp.setValue(int(plan.get("chapters", 1)))
        sp.setMinimumHeight(42)
        sp.setStyleSheet(_SPIN_QSS)
        crow.addWidget(sp, 0)
        crow.addWidget(QLabel("章"), 0)
        crow.addStretch(1)
        sec.body.addWidget(crow_frame)

        self._novel_combo = combo
        self._novel_chapter_spin = sp
        return sec.frame

    def _form_snapshot(self) -> Dict[str, Any]:
        snap: Dict[str, Any] = {
            "wordbook_filter": int(self._filter_spin.value()) if getattr(self, "_filter_spin", None) else 0,
            "new_words": int(self._new_words_spin.value()) if getattr(self, "_new_words_spin", None) else 0,
        }
        for key, spin in self._set_spins.items():
            snap[key] = int(spin.value())
        novel_id = ""
        chapters = 1
        if getattr(self, "_novel_combo", None) is not None:
            novel_id = str(self._novel_combo.currentData() or "")
        if getattr(self, "_novel_chapter_spin", None) is not None:
            chapters = int(self._novel_chapter_spin.value())
        snap["novel_plan"] = {"book_id": novel_id, "chapters": chapters}
        return snap

    def _new_word_stat_text(self, summary: Dict[str, Any]) -> str:
        lines = [
            "单词表里黄星生词共 %d 个，当前可学 %d 个（没被遗忘曲线挡住，也还没进今天的计划）。"
            % (summary.get("yellow_total", 0), summary.get("learnable", 0)),
            "检索库可学 %d 个。同一词在两本书里各算一个，合计只算一个。" % summary.get("search", 0),
        ]
        bits = ["%s %d" % (b.get("name") or b.get("id"), b.get("learnable", 0)) for b in summary.get("books") or [] if b.get("learnable")]
        if bits:
            lines.append("各单词书可学：" + "，".join(bits))
        lines.append("数量定好后，在今日计划里再选单词书或检索库作为来源。")
        return "\n".join(lines)

    def _app_word_stat_text(self, summary: Dict[str, int]) -> str:
        return (
            "应用加强（红星）共 %d 个，当前可学 %d 个。生成时按这个数量自动抽一组，不按单词书挑选。"
            % (summary.get("red_total", 0), summary.get("learnable", 0))
        )

    def _on_save_default(self) -> None:
        cfg = ensure_config(self._ws)
        cfg.update(self._form_snapshot())
        cfg["wordbook_plans"] = []
        cfg["new_words_plan"] = []
        if callable(self._on_save):
            self._on_save()
        QMessageBox.information(self, "已保存", "这套数量已存为默认。以后每天打开都会先填这套，今天已经生成的计划不会被改掉。")

    def _open_plan_settings(self) -> None:
        if self._pending_blocked or pending_runner().is_running():
            QMessageBox.information(self, "先批改例句", "还有昨天提交的例句没批改完。批改完才能制定今天的计划。")
            self._kick_pending_grade()
            return
        self._refresh_essay_carry()
        self._stack.setCurrentWidget(self._settings_page)

    def _set_pending_locked(self, locked: bool, text: str, retry: bool = False) -> None:
        self._pending_blocked = locked
        self._pending_banner.setText(text)
        self._pending_box.setVisible(locked)
        self._pending_retry.setVisible(locked and retry)
        self._btn_settings.setEnabled(not locked)
        gen = getattr(self, "_gen_btn", None)
        if gen is not None:
            gen.setEnabled(not locked)

    def _kick_pending_grade(self) -> None:
        state = pending_runner().kick(self._ws, self._on_save)
        if state == "empty":
            if not pending_runner().is_running():
                self._set_pending_locked(False, "")
            return
        count = len(pending_review_items(self._ws))
        self._set_pending_locked(
            True,
            f"正在批改昨天提交的 {count} 个单词的例句。批改完才能制定今天的计划。",
            retry=False,
        )

    def _on_pending_applied(self, summary: object) -> None:
        if not isinstance(summary, dict):
            return
        waiting = int(summary.get("waiting") or 0)
        error = str(summary.get("error") or "").strip()
        if error or waiting:
            detail = error or "还有单词没有返回批改结果。"
            if "\n" in detail:
                text = "昨天提交的例句还没批改完。\n" + detail + "\n批改完才能制定今天的计划。"
            else:
                text = f"昨天提交的例句还没批改完：{detail}\n批改完才能制定今天的计划。"
            self._set_pending_locked(True, text, retry=True)
            return
        self._set_pending_locked(False, "")
        passed = int(summary.get("passed") or 0)
        rejected = int(summary.get("rejected") or 0)
        runner = pending_runner()
        if (passed or rejected) and not runner.told:
            runner.told = True
            QMessageBox.information(
                self,
                "例句已批改",
                f"昨天提交的例句已批改。通过 {passed} 个，这些词今天不会再被抽到。"
                f"未通过 {rejected} 个，和没写完例句的词一样，今天还能再抽到。",
            )

    def _on_generate_plan(self) -> None:
        from app.apps.english_learning.pending_reviews import harvest_pending_reviews

        harvest_pending_reviews(self._ws, include_today=True)
        if self._pending_blocked or pending_runner().is_running() or pending_review_items(self._ws):
            QMessageBox.information(self, "先批改例句", "还有昨天提交的例句没批改完。批改完才能制定今天的计划。")
            self._kick_pending_grade()
            return
        snap = self._form_snapshot()
        tasks: List[Dict[str, Any]] = []

        filter_n = int(snap.get("wordbook_filter") or 0)
        if filter_n > 0:
            tasks.append({
                "id": "t_wordbook_filter", "kind": "wordbook_filter",
                "title": "单词书过滤推进", "unit": "词", "target": filter_n, "done": 0,
                "note": "任意单词书里每过滤一个词，这里加一。", "selected": [],
            })

        new_n = int(snap.get("new_words") or 0)
        if new_n > 0:
            tasks.append({
                "id": "t_new_words", "kind": "new_words",
                "title": "生单词学习", "unit": "个", "target": new_n, "done": 0,
                "note": "只定了数量。点「添加」再选单词书或检索库。同一词不会从两个来源重复加入。",
                "selected": [],
            })

        nv = snap.get("novel_plan") or {}
        novel_id = str(nv.get("book_id") or "")
        if novel_id:
            novel_name = ""
            try:
                from app.apps.english_learning.widgets.reading_home import load_novel_list
                for ndata in (load_novel_list(self._ws) or []):
                    if ndata.get("book_id") == novel_id:
                        novel_name = ndata.get("title", "")
                        break
            except Exception:
                pass
            chapters = max(1, int(nv.get("chapters", 1)))
            tasks.append({
                "id": "t_novel_read", "kind": "novel_read", "title": "小说阅读",
                "unit": "章", "target": chapters, "done": 0,
                "note": ("来源：%s" % novel_name) if novel_name else "",
                "source": "novel", "novel_id": novel_id, "chapter": 1, "selected": [],
            })

        for d in TASK_DEFS:
            if d["kind"] in ("wordbook_filter", "new_words", "novel_read", "listening"):
                continue
            kind = d["kind"]
            title = d["title"]
            unit = d["unit"]
            if kind == "mock":
                s1 = self._set_spins.get("mock_part1")
                s2 = self._set_spins.get("mock_part23")
                p1 = max(0, int(s1.value())) if s1 is not None else 0
                p23 = max(0, int(s2.value())) if s2 is not None else 0
                tasks.append({
                    "id": "t_mock", "kind": "mock", "title": title, "unit": unit,
                    "target": p1 + p23, "done": 0, "part1": 0, "part23": 0,
                    "part1_target": p1, "part23_target": p23,
                    "note": "口语练习：Part1 与 Part2&3 分开计数（录音按 Part 归属）。",
                    "selected": [],
                })
                continue
            if kind == "essay":
                n = max(0, int(self._set_spins[d["kind"]].value()))
                self._refresh_essay_carry()
                box = getattr(self, "_carry_box", None)
                carry = list(getattr(self, "_carry_topics", []) or [])
                if box is None or not box.isVisible() or not box.isChecked():
                    carry = []
                topics = compose_essay_topics(n, carry, lambda: _pick_essay_topic(self._ws))
                note = "作文题目已在生成时选定。每一篇都可以单独换成别的题目。"
                if carry:
                    note = "含昨天没写完的作文。每一篇都可以单独换成别的题目。"
                tasks.append({
                    "id": "t_essay", "kind": "essay", "title": title, "unit": unit,
                    "target": len(topics), "done": 0, "topic": topics[0] if topics else "",
                    "topics": topics,
                    "carried_topics": carry,
                    "note": note,
                    "selected": [],
                })
                continue
            n = max(0, int(self._set_spins[d["kind"]].value()))
            note = ""
            if kind == "sentence_review":
                note = "会/不会复习，会则计入完成并移除"
            elif kind == "app_words":
                note = "已按红星自动抽好，不区分来自哪本单词书。"
            elif kind == "news_read":
                note = "需做批注才算阅读"
            selected: List[Dict[str, Any]] = []
            if kind == "app_words" and n > 0:
                from app.apps.english_learning.word_pools import app_word_pool

                for lem in app_word_pool(self._ws)[:n]:
                    selected.append({"lemma": lem, "book_id": None, "fav_type": "red", "source": "应用加强"})
            tasks.append({
                "id": "t_%s" % kind, "kind": kind, "title": title, "unit": unit,
                "target": n, "done": 0, "note": note, "selected": selected,
            })

        generate_plan(self._ws, tasks, self._on_save)
        self._stack.setCurrentWidget(self._main_page)
        self.refresh()
        self.plan_changed.emit()
    def _add_wb_plan_row(self, plan: Optional[Dict[str, Any]] = None) -> None:
        plan = plan or {"book_id": "", "book_name": "", "count": 200}
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        combo = QComboBox()
        combo.setMinimumHeight(42)
        combo.setMaximumWidth(260)
        combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        combo.addItem("（选择单词书）", "")
        try:
            from app.apps.english_learning.widgets.wordbook_panel import load_word_books
            for b in load_word_books() or []:
                if isinstance(b, dict) and b.get("id"):
                    combo.addItem(str(b.get("name", b["id"])), str(b["id"]))
        except Exception:
            pass
        idx = combo.findData(str(plan.get("book_id") or ""))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        rl.addWidget(combo, 0)
        rl.addStretch(1)

        sp = QSpinBox()
        sp.setMinimum(0)
        sp.setMaximum(9999)
        sp.setValue(int(plan.get("count", 200)))
        sp.setMinimumHeight(42)
        sp.setStyleSheet(
            "QSpinBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
        )
        rl.addWidget(sp, 0)

        del_btn = QPushButton("删除")
        del_btn.setMinimumHeight(42)
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(el_theme.btn_ghost_qss())
        del_btn.clicked.connect(lambda: self._remove_wb_plan_row(row))
        rl.addWidget(del_btn, 0)

        row._combo = combo
        row._spin = sp
        self._wb_plan_list.addWidget(row)

    def _remove_wb_plan_row(self, row: QWidget) -> None:
        self._wb_plan_list.removeWidget(row)
        row.deleteLater()

    def _save_settings(self) -> None:
        cfg = ensure_config(self._ws)
        cfg.update(self._form_snapshot())
        cfg["wordbook_plans"] = []
        cfg["new_words_plan"] = []
        for old in ("new_words_book", "novel_id"):
            cfg.pop(old, None)
        if callable(self._on_save):
            self._on_save()
        self.plan_changed.emit()
    # ── 生成（统一在设置页内完成）──
    # ── 活动埋点：根据事件自动累加 / 划掉个体 ──────────────────────────────────
    # 事件 → 任务类型 的初步映射（写作 / 口语 / 阅读 / 听力 的细分由后续优化）
    _EVENT_TASK_MAP = {
        WORD_FILTERED: "wordbook_filter",
        WORD_STUDIED: "new_words",
        PHRASE_STUDIED: "phrase_study",
        SENTENCE_STUDIED: "sentence_review",
        WRITING_SUBMITTED: "essay",
        SPEAKING_DONE: "mock",
        RECORDING_DONE: "mock",
        READING_DONE: "news_read",
        LISTENING_DONE: "listening",
    }

    def _on_activity(self, ev: Any) -> None:
        """总线回调：学习活动事件 → 更新今日计划进度并划掉对应个体。"""
        plan = get_today_plan(self._ws)
        if not plan:
            return
        changed = False
        for t in plan.get("tasks") or []:
            if self._event_matches_task(ev, t):
                if t.get("kind") == "mock" and ev.kind == RECORDING_DONE:
                    part = (ev.meta or {}).get("part") or "part1"
                    if part == "part1":
                        t["part1"] = (t.get("part1") or 0) + (ev.count or 1)
                    else:
                        t["part23"] = (t.get("part23") or 0) + (ev.count or 1)
                self._bump_task(t, ev.count)
                changed = True
        if self._cross_off_booths(ev):
            changed = True
        if changed:
            # 过滤模式每点一次都会发事件。进度刷新和落盘放到下一拍，
            # 当前这一下先把单词切走，避免界面卡住。
            self._activity_refresh.start(0)

    def _flush_activity_refresh(self) -> None:
        self.refresh()
        if callable(self._on_save):
            self._on_save()

    @staticmethod
    def _event_matches_task(ev: Any, t: Dict[str, Any]) -> bool:
        # 单词学习：按星标分流到「生单词学习」(黄星) / 「应用单词」(红星)
        if ev.kind == WORD_STUDIED:
            ft = (ev.meta or {}).get("fav_type") or ""
            if ft == "yellow":
                return t.get("kind") == "new_words"
            if ft == "red":
                return t.get("kind") == "app_words"
            # 向后兼容：未携带星标信息时计入生单词学习
            return t.get("kind") == "new_words"
        mapped = ComprehensiveDailyPlanPage._EVENT_TASK_MAP.get(ev.kind)
        if not mapped or mapped != t.get("kind"):
            return False
        # 过滤不绑定某一本书：任何单词书里过滤一个词，都计入这一项
        if ev.kind == WORD_FILTERED:
            return t.get("kind") == "wordbook_filter"
        # 阅读场景：按来源区分新闻 / 小说
        if ev.kind == READING_DONE:
            src = (ev.meta or {}).get("source")
            if src == "novel" and t.get("kind") != "novel_read":
                return False
            if src != "novel" and t.get("kind") != "news_read":
                return False
        # 口语模考：只按「单题录音」计数（按 Part 分别累加），不重复计考试完成
        if t.get("kind") == "mock":
            return ev.kind == RECORDING_DONE
        return True

    @staticmethod
    def _bump_task(t: Dict[str, Any], count: int) -> None:
        target = t.get("target") or 0
        t["done"] = min(target, (t.get("done") or 0) + count)

    def _cross_off_booths(self, ev: Any) -> bool:
        """把已完成个体的摊位项标记为 done（划掉）。返回是否有变化。"""
        plan = get_today_plan(self._ws)
        booths = (plan or {}).get("booths") or {}
        if ev.kind == WORD_STUDIED and ev.ref_id:
            return self._mark_booth_done(booths.get("words") or [], [ev.ref_id])
        if ev.kind == PHRASE_STUDIED and ev.ref_ids:
            return self._mark_booth_done(booths.get("phrases") or [], ev.ref_ids)
        if ev.kind == SENTENCE_STUDIED and ev.ref_id:
            return self._mark_booth_done(booths.get("sentences") or [], [ev.ref_id])
        return False

    @staticmethod
    def _mark_booth_done(items: List[Dict[str, Any]], ref_ids: List[str]) -> bool:
        ref_set = set(ref_ids)
        changed = False
        for it in items:
            if it.get("ref_id") in ref_set and not it.get("done"):
                it["done"] = True
                changed = True
        return changed

    # ── 刷新渲染 ──
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self.refresh)

    def _sync_essay_done(self) -> None:
        """作文进度以今天已经提交批改的文章为准，不靠手动加一。"""
        plan = get_today_plan(self._ws)
        if not plan:
            return
        from app.apps.english_learning.widgets.my_essays import essays_submitted_on

        count = essays_submitted_on(self._ws, _today_str())
        changed = False
        for task in plan.get("tasks") or []:
            if not isinstance(task, dict) or task.get("kind") != "essay":
                continue
            target = int(task.get("target") or 0)
            done = min(target, count) if target else count
            if int(task.get("done") or 0) != done:
                task["done"] = done
                changed = True
        if changed and callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        self._sync_essay_done()
        if self._pending_day != _today_str():
            self._pending_day = _today_str()
            QTimer.singleShot(0, self._kick_pending_grade)
        while self._inner_lay.count():
            it = self._inner_lay.takeAt(0)
            w = it.widget()
            if w is not None and w is not self._btn_settings:
                w.deleteLater()
        if self._compact:
            self._inner_lay.addWidget(self._btn_settings, 0, Qt.AlignRight)
        plan = get_today_plan(self._ws)
        if plan and plan.get("tasks"):
            self._render_summary(plan)
        else:
            self._render_no_plan()
        # 内容组件：即使没有计划也占位展示（单词 / 例句 / 阅读 / 作文 / 口语）
        tasks_by_kind = {t["kind"]: t for t in (plan or {}).get("tasks") or []}
        for d in TASK_DEFS:
            t = tasks_by_kind.get(d["kind"])
            self._inner_lay.addWidget(self._make_task_card(t, d), 0)
        self._inner_lay.addStretch(1)

    def _render_no_plan(self) -> None:
        box = QFrame()
        box.setStyleSheet("QFrame { background:#0b1220; border:none; border-radius:12px; }")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(20, 24, 20, 24)
        lay.setSpacing(10)
        lab = QLabel("今天还没有计划")
        lab.setStyleSheet(label_css(FONT_EMPH, "#e2e8f0", weight=800))
        lay.addWidget(lab, 0)
        hint = QLabel("点「生成今日计划」创建今日任务。下方各模块（单词 / 例句 / 阅读 / 作文 / 口语）会立即显示今日要学的内容占位。")
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(hint, 0)
        self._inner_lay.addWidget(box, 0)

    def _render_summary(self, plan: Dict[str, Any]) -> None:
        p = plan_progress(self._ws)
        frame = QFrame()
        frame.setStyleSheet("QFrame { background:#0b1220; border:none; border-radius:10px; }")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(14, 12, 14, 12)
        lab = QLabel(f"今日总进度：{p['done']} / {p['target']}（已完成 {self._pct(p['done'], p['target'])}%）")
        lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=700))
        lay.addWidget(lab, 1)
        bar = QProgressBar()
        bar.setRange(0, max(1, p["target"]))
        bar.setValue(p["done"])
        bar.setStyleSheet(
            "QProgressBar { background:#1e293b; border:none; border-radius:6px; height:14px; text-align:center; color:#e2e8f0; }"
            "QProgressBar::chunk { background:#22c55e; border-radius:6px; }"
        )
        bar.setMinimumWidth(220)
        lay.addWidget(bar, 0)
        self._inner_lay.addWidget(frame, 0)

    @staticmethod
    def _pct(done: int, target: int) -> int:
        return int(round(100 * done / target)) if target else 0

    @staticmethod
    def _selected_breakdown(sel: List[Dict[str, Any]]) -> "Dict[str, int]":
        """按来源汇总已选条目（跨模块来源同步：例 3检索 + 10四级）。"""
        cnt: Dict[str, int] = {}
        for it in sel:
            s = (it.get("source") or "其他") if isinstance(it, dict) else "其他"
            cnt[s] = cnt.get(s, 0) + 1
        return cnt

    def _make_task_card(self, t: Optional[Dict[str, Any]], d: Optional[Dict[str, Any]] = None) -> QFrame:
        kind = (t or {}).get("kind") or (d or {}).get("kind") or ""
        title = (t or {}).get("title") or KIND_TITLE.get(kind, kind)
        unit = (t or {}).get("unit") or KIND_UNIT.get(kind, "")
        card = QFrame()
        card.setStyleSheet("QFrame { background:#0f172a; border:none; border-radius:12px; }")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        name = QLabel(title)
        name.setStyleSheet(label_css(FONT_BODY, "#f1f5f9", weight=800))
        top.addWidget(name, 0)
        top.addStretch(1)
        if t is None:
            badge = QLabel("未计划")
            badge.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 8px"))
            top.addWidget(badge, 0)
        else:
            cnt = QLabel(f"{t.get('done', 0)} / {t.get('target', 0)} {unit}")
            cnt.setStyleSheet(label_css(FONT_XS, "#cbd5e1", weight=700))
            top.addWidget(cnt, 0)
        lay.addLayout(top, 0)

        if t is None:
            ph = QLabel("今日还未生成计划。点「生成今日计划」后，这里会显示今日要学的具体内容（可在各任务下「添加」条目）。")
            ph.setWordWrap(True)
            ph.setStyleSheet(label_css(FONT_XS, "#64748b"))
            lay.addWidget(ph, 0)
            lay.addStretch(1)
            return card

        if t.get("note"):
            note = QLabel(t["note"])
            note.setWordWrap(True)
            note.setStyleSheet(label_css(FONT_XS, "#64748b"))
            lay.addWidget(note, 0)

        bar = QProgressBar()
        bar.setRange(0, max(1, int(t.get("target", 0))))
        bar.setValue(int(t.get("done", 0)))
        bar.setStyleSheet(
            "QProgressBar { background:#1e293b; border:none; border-radius:6px; height:12px; text-align:center; color:#e2e8f0; }"
            "QProgressBar::chunk { background:#3b82f6; border-radius:6px; }"
        )
        lay.addWidget(bar, 0)

        body = self._make_card_body(t, kind)
        if body is not None:
            lay.addLayout(body, 0)

        # 可条目化任务：添加 / 学习模式
        if kind in ("new_words", "app_words", "sentence_review"):
            sel_row = QHBoxLayout(); sel_row.setSpacing(10)
            sel_label = QLabel(f"已选 {len(t.get('selected') or [])} / {t.get('target', 0)}")
            sel_label.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            sel_row.addWidget(sel_label, 0)
            add_btn = QPushButton("添加")
            study_btn = QPushButton("学习模式")
            for b in (add_btn, study_btn):
                b.setMinimumHeight(34); b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(el_theme.btn_ghost_qss())
            if kind == "sentence_review":
                add_btn.clicked.connect(lambda _=False, tt=t: self._on_add_sentence_items(tt))
                study_btn.clicked.connect(lambda _=False, tt=t: self._on_sentence_study_mode(tt))
            else:
                add_btn.clicked.connect(lambda _=False, tt=t: self._on_add_items(tt))
                study_btn.clicked.connect(lambda _=False, tt=t: self._on_study_mode(tt))
            sel_row.addWidget(add_btn, 0)
            sel_row.addWidget(study_btn, 0)
            sel_row.addStretch(1)
            lay.addLayout(sel_row, 0)

        extra = self._make_extra_controls(t)
        if extra is not None:
            lay.addLayout(extra, 0)
        return card

    def _make_card_body(self, t: Dict[str, Any], kind: str):
        """卡片内容区：单词 / 例句 显示已选条目；阅读 / 作文 / 口语 显示专项信息。"""
        if kind in ("wordbook_filter", "new_words", "app_words"):
            items = t.get("selected") or []
            if not items:
                return self._placeholder_layout("还没有添加具体单词，点「添加」选择要学习的条目。")
            grid = QGridLayout(); grid.setSpacing(6); grid.setContentsMargins(0, 0, 0, 0)
            cols = 2
            for idx, w in enumerate(items):
                r, c = divmod(idx, cols)
                lem = str(w.get("lemma", ""))
                src = str(w.get("source", ""))
                chip = QLabel(f"{lem}" + (f"  · {src}" if src else ""))
                chip.setWordWrap(True)
                chip.setStyleSheet("font-size:" + str(FONT_XS) + "px; color:#e2e8f0; background:#1e293b; "
                                   "border:none; border-radius:6px; padding:6px 8px;")
                grid.addWidget(chip, r, c)
            wrap = QVBoxLayout(); wrap.setContentsMargins(0, 0, 0, 0); wrap.addLayout(grid)
            return wrap
        if kind == "sentence_review":
            items = t.get("selected") or []
            if not items:
                return self._placeholder_layout("还没有添加例句，点「添加」从例句库选择。")
            box = QVBoxLayout(); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
            for s in items[:8]:
                en = str(s.get("en", ""))
                zh = str(s.get("zh", ""))
                lab = QLabel(f"{en}" + (f"\n{zh}" if zh else ""))
                lab.setWordWrap(True)
                lab.setStyleSheet("font-size:" + str(FONT_XS) + "px; color:#e2e8f0; background:#1e293b; "
                                  "border:none; border-radius:6px; padding:6px 8px;")
                box.addWidget(lab)
            if len(items) > 8:
                box.addWidget(self._muted_label(f"…还有 {len(items) - 8} 句"))
            return box
        if kind == "essay":
            topics = t.get("topics") or ([t.get("topic")] if t.get("topic") else [])
            if not topics:
                return self._placeholder_layout("还没有选定作文题目，点「随机选题」或生成计划时自动选定。")
            carried = {str(item).strip() for item in (t.get("carried_topics") or [])}
            box = QVBoxLayout(); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(8)
            for index, tp in enumerate(topics):
                row = QHBoxLayout(); row.setSpacing(8)
                mark = " · 昨天没写完" if str(tp).strip() in carried else ""
                lab = QLabel(f"{index + 1}. {tp}{mark}")
                lab.setWordWrap(True)
                lab.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
                swap = QPushButton("换一篇")
                go = QPushButton("去写")
                for button in (swap, go):
                    button.setMinimumHeight(int(FONT_BODY * 1.6 + 8))
                    button.setCursor(Qt.PointingHandCursor)
                    button.setStyleSheet(el_theme.btn_ghost_qss())
                swap.clicked.connect(lambda _=False, tt=t, i=index: self._replace_essay_at(tt, i))
                go.clicked.connect(lambda _=False, title=str(tp): self.request_jump.emit("essay", title))
                row.addWidget(lab, 1)
                row.addWidget(swap, 0)
                row.addWidget(go, 0)
                box.addLayout(row)
            return box
        if kind == "novel_read":
            box = QVBoxLayout(); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
            title = self._novel_title(t.get("novel_id"))
            box.addWidget(self._muted_label(f"小说：{title or '未选'}（从第 {t.get('chapter', 1)} 章起）"))
            return box
        if kind == "news_read":
            return self._placeholder_layout("阅读新闻网站并完成批注即计入完成。点下方「去阅读」。")
        if kind == "mock":
            box = QVBoxLayout(); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
            p1t = t.get("part1_target", 0); p23t = t.get("part23_target", 0)
            box.addWidget(self._muted_label(
                f"Part1：{t.get('part1', 0)} / {p1t} 题      Part2&3：{t.get('part23', 0)} / {p23t} 题"))
            return box
        return None

    @staticmethod
    def _placeholder_layout(text: str):
        lay = QVBoxLayout(); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(ComprehensiveDailyPlanPage._muted_label(text))
        return lay

    @staticmethod
    def _muted_label(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_XS, "#64748b"))
        return lab

    def _make_extra_controls(self, t: Dict[str, Any]) -> Optional[QHBoxLayout]:
        """E：新闻 / 小说 / 作文 / 口语 的专项操作行。"""
        kind = t.get("kind")
        if kind == "news_read":
            row = QHBoxLayout(); row.setSpacing(10)
            go = QPushButton("去阅读")
            go.setMinimumHeight(34); go.setCursor(Qt.PointingHandCursor)
            go.setStyleSheet(el_theme.btn_primary_qss())
            go.clicked.connect(lambda _=False: self.request_jump.emit("news_read", ""))
            row.addWidget(go); row.addStretch(1)
            return row
        if kind == "novel_read":
            row = QHBoxLayout(); row.setSpacing(10)
            ch = QSpinBox(); ch.setRange(1, 999); ch.setValue(int(t.get("chapter") or 1))
            ch.setMaximumWidth(90); ch.setMinimumHeight(42); ch.setStyleSheet(_SPIN_QSS)
            ch.valueChanged.connect(lambda v, tt=t: self._set_novel_chapter(tt, v))
            row.addWidget(QLabel("从第")); row.addWidget(ch); row.addWidget(QLabel("章"))
            go = QPushButton("去阅读")
            go.setMinimumHeight(34); go.setCursor(Qt.PointingHandCursor)
            go.setStyleSheet(el_theme.btn_primary_qss())
            go.clicked.connect(lambda _=False, tt=t: self.request_jump.emit(
                "novel_read", f"{tt.get('novel_id','')}|{tt.get('chapter',1)}"))
            row.addWidget(go); row.addStretch(1)
            return row
        if kind == "essay":
            topics = t.get("topics") or ([t.get("topic")] if t.get("topic") else [])
            if topics:
                return None
            row = QHBoxLayout(); row.setSpacing(10)
            pick = QPushButton("随机选题")
            pick.setMinimumHeight(int(FONT_BODY * 1.6 + 8)); pick.setCursor(Qt.PointingHandCursor)
            pick.setStyleSheet(el_theme.btn_ghost_qss())
            pick.clicked.connect(lambda _=False, tt=t: self._pick_essay(tt))
            go = QPushButton("去写作")
            go.setMinimumHeight(int(FONT_BODY * 1.6 + 8)); go.setCursor(Qt.PointingHandCursor)
            go.setStyleSheet(el_theme.btn_primary_qss())
            go.clicked.connect(lambda _=False, tt=t: self.request_jump.emit("essay", tt.get("topic") or ""))
            row.addWidget(pick); row.addWidget(go); row.addStretch(1)
            return row
        if kind == "mock":
            row = QHBoxLayout(); row.setSpacing(10)
            go = QPushButton("去口语练习")
            go.setMinimumHeight(34); go.setCursor(Qt.PointingHandCursor)
            go.setStyleSheet(el_theme.btn_primary_qss())
            go.clicked.connect(lambda _=False: self.request_jump.emit("mock", ""))
            row.addWidget(go); row.addStretch(1)
            return row
        return None

    def _novel_title(self, novel_id: Any) -> str:
        try:
            from app.apps.english_learning.widgets.reading_home import load_novel_list
            for r in load_novel_list() or []:
                if isinstance(r, dict) and str(r.get("book_id")) == str(novel_id):
                    return str(r.get("title") or r.get("book_id") or "")
        except Exception:
            pass
        return ""

    def _set_novel_chapter(self, t: Dict[str, Any], v: int) -> None:
        t["chapter"] = int(v)
        if callable(self._on_save):
            self._on_save()
        self.plan_changed.emit()

    def _refresh_essay_carry(self) -> None:
        topics = unfinished_yesterday_essays(self._ws)
        self._carry_topics = topics
        row = getattr(self, "_carry_row", None)
        label = getattr(self, "_carry_label", None)
        if row is None or label is None:
            return
        row.setVisible(bool(topics))
        if not topics:
            label.setText("")
            return
        shown = "；".join(topics)
        label.setText(f"昨天这些作文还没交：{shown}。勾选后，今天除了上面的篇数，还要写这些。")

    def _pick_essay(self, t: Dict[str, Any]) -> None:
        topic = _pick_essay_topic(self._ws)
        if topic:
            t["topic"] = topic
            t.setdefault("topics", [])
            if t["topics"]:
                t["topics"][0] = topic
            else:
                t["topics"] = [topic]
            if callable(self._on_save):
                self._on_save()
            self.refresh()
            self.plan_changed.emit()

    def _replace_essay_at(self, t: Dict[str, Any], index: int) -> None:
        topics = [str(item).strip() for item in (t.get("topics") or []) if str(item).strip()]
        if index < 0 or index >= len(topics):
            return
        old = topics[index]
        blocked = {item for i, item in enumerate(topics) if i != index}
        fresh = ""
        for _ in range(12):
            cand = str(_pick_essay_topic(self._ws) or "").strip()
            if cand and cand not in blocked and cand != old:
                fresh = cand
                break
        if not fresh:
            return
        topics[index] = fresh
        t["topics"] = topics
        t["topic"] = topics[0]
        carried = [str(item).strip() for item in (t.get("carried_topics") or []) if str(item).strip() and str(item).strip() != old]
        t["carried_topics"] = carried
        if callable(self._on_save):
            self._on_save()
        self.refresh()
        self.plan_changed.emit()

    def _on_add_items(self, t: Dict[str, Any]) -> None:
        """打开选择弹窗，按来源取词并追加到任务的 selected 列表。"""
        dlg = WordItemPickerDialog(t, self._ws, self)
        if dlg.exec_() == QDialog.Accepted:
            picked = dlg._picked or []
            t.setdefault("selected", [])
            for p in picked:
                lem = str(p.get("lemma", "")).strip().lower()
                if not lem:
                    continue
                if any(str(x.get("lemma", "")).strip().lower() == lem for x in t["selected"]):
                    continue
                t["selected"].append(p)
            if callable(self._on_save):
                self._on_save()
            self.refresh()
            self.plan_changed.emit()

    def _host_study(self, page: QWidget) -> None:
        """学习模式铺在当前页，不另开窗口。"""
        old = getattr(self, "_study_page", None)
        if old is not None:
            self._stack.removeWidget(old)
            old.deleteLater()
        self._study_page = page
        page.closed.connect(self._leave_study)  # type: ignore[attr-defined]
        self._stack.addWidget(page)
        self._stack.setCurrentWidget(page)

    def _leave_study(self) -> None:
        page = getattr(self, "_study_page", None)
        self._stack.setCurrentWidget(self._main_page)
        if page is not None:
            self._stack.removeWidget(page)
            page.deleteLater()
            self._study_page = None
        self.refresh()
        if callable(self._on_save):
            self._on_save()
        self.plan_changed.emit()

    def _on_study_mode(self, t: Dict[str, Any]) -> None:
        """进入学习模式。生词和应用单词都按当前复习节点留在本页。"""
        t.setdefault("selected", [])
        if not t["selected"]:
            QMessageBox.information(self, "提示", "请先点「添加」选择要学习的单词。")
            return
        if t.get("kind") in ("app_words", "new_words"):
            from app.apps.english_learning.widgets.app_word_study import AppWordStudyPage

            page = AppWordStudyPage(t, self._ws, self._on_save, self)
        else:
            page = WordStudyModeDialog(t, self._ws, self, self._on_save)
        self._host_study(page)

    def _on_add_sentence_items(self, t: Dict[str, Any]) -> None:
        """打开例句选择弹窗，追加到任务的 selected（跨模块例句表）。"""
        dlg = SentenceItemPickerDialog(self._ws, self)
        if dlg.exec_() == QDialog.Accepted:
            picked = dlg._picked or []
            t.setdefault("selected", [])
            have = {str(x.get("id", "")) for x in t["selected"] if isinstance(x, dict)}
            for s in picked:
                sid = str(s.get("id", ""))
                if not sid or sid in have:
                    continue
                have.add(sid)
                t["selected"].append(s)
            if callable(self._on_save):
                self._on_save()
            self.refresh()
            self.plan_changed.emit()

    def _on_sentence_study_mode(self, t: Dict[str, Any]) -> None:
        """例句复习学习模式：会/不会，会则计入完成并移除。"""
        t.setdefault("selected", [])
        if not t["selected"]:
            from PySide2.QtWidgets import QMessageBox
            QMessageBox.information(self, "提示", "请先点「添加」选择要复习的例句。")
            return
        self._host_study(SentenceStudyModeDialog(t, self._on_save, self))


# 让 linter 静默（grid.setWrap 在旧 Qt 不存在时不影响布局，使用 QHBoxLayout 的默认换行能力）


# ── 单词条目选择 / 学习模式 ────────────────────────────────────────────────────

def _collect_source_words(source_key: str, ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """某个来源里现在还能加入今日计划的词。已占用的词不会出现。"""
    from app.apps.english_learning.word_pools import app_word_pool, book_new_pool, search_new_pool

    out: List[Dict[str, Any]] = []
    if str(source_key).startswith("book:"):
        bid = str(source_key)[len("book:"):]
        try:
            from app.apps.english_learning.widgets.wordbook_panel import load_word_books
            for book in load_word_books() or []:
                if isinstance(book, dict) and str(book.get("id")) == bid:
                    name = str(book.get("name") or bid)
                    for lem in book_new_pool(ws, book):
                        out.append({"lemma": lem, "book_id": bid, "fav_type": "yellow", "source": name})
                    break
        except Exception:
            pass
        return out
    if source_key == "search_yellow":
        for lem in search_new_pool(ws):
            out.append({"lemma": lem, "book_id": None, "fav_type": "yellow", "source": "检索库"})
        return out
    if source_key == "app_due":
        for lem in app_word_pool(ws):
            out.append({"lemma": lem, "book_id": None, "fav_type": "red", "source": "应用加强"})
        return out
    return out


_ESSAY_FALLBACK_TOPICS = [
    "Some people think the best way to reduce crime is longer prison sentences. To what extent do you agree or disagree?",
    "In some countries, more and more adults live with their parents after graduating. What are the reasons and is it positive or negative?",
    "Many museums and historical sites charge admission fees, while others are free. Discuss both views and give your opinion.",
    "Some people believe universities should focus on academic subjects, while others think they should prepare students for the workplace. Discuss both views.",
    "In the future, nobody will buy printed newspapers or books because they will read everything online. To what extent do you agree?",
]


def _plan_on_day(ws: Dict[str, Any], day: str) -> Optional[Dict[str, Any]]:
    for key in ("daily_plan", "daily_plan_prev"):
        plan = ws.get(key)
        if isinstance(plan, dict) and str(plan.get("date") or "") == day:
            return plan
    return None


def _essay_task_topics(task: Dict[str, Any]) -> List[str]:
    topics = [str(item).strip() for item in (task.get("topics") or []) if str(item).strip()]
    single = str(task.get("topic") or "").strip()
    if single and single not in topics:
        topics.insert(0, single)
    return topics


def topic_was_submitted(ws: Dict[str, Any], title: str) -> bool:
    """这个题目下已经交过一次批改，就不再算没写完。"""
    wanted = str(title or "").strip()
    if not wanted:
        return False
    from app.apps.english_learning.widgets.my_essays import _article_cards

    writing = ws.get("writing") if isinstance(ws.get("writing"), dict) else {}

    def submitted(node: Dict[str, Any]) -> bool:
        for card in _article_cards(node.get("blocks")):
            for sub in card.get("submissions") or []:
                if isinstance(sub, dict) and str(sub.get("at") or "").strip():
                    return True
        for child in node.get("children") or []:
            if isinstance(child, dict) and submitted(child):
                return True
        return False

    def walk(node: Dict[str, Any]) -> bool:
        if str(node.get("title") or "").strip() == wanted and submitted(node):
            return True
        for child in node.get("children") or []:
            if isinstance(child, dict) and walk(child):
                return True
        return False

    for node in list(writing.get("collections") or []) + [writing.get("home")]:
        if isinstance(node, dict) and walk(node):
            return True
    return False


def unfinished_yesterday_essays(ws: Dict[str, Any]) -> List[str]:
    """昨天计划里选定、但还没交批改的作文题目。"""
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    plan = _plan_on_day(ws, yesterday)
    if not isinstance(plan, dict):
        return []
    found: List[str] = []
    for task in plan.get("tasks") or []:
        if not isinstance(task, dict) or task.get("kind") != "essay":
            continue
        for topic in _essay_task_topics(task):
            if topic in found or topic_was_submitted(ws, topic):
                continue
            found.append(topic)
    return found


def compose_essay_topics(today_count: int, carried: List[str], pick: Callable[[], str]) -> List[str]:
    """今天新抽的题目排在后面，昨天没写完的排在前面。篇数是两边加起来。"""
    kept: List[str] = []
    for topic in carried:
        text = str(topic or "").strip()
        if text and text not in kept:
            kept.append(text)
    fresh: List[str] = []
    tries = 0
    limit = max(int(today_count) * 6, int(today_count)) + 4
    while len(fresh) < max(0, int(today_count)) and tries < limit:
        tries += 1
        cand = str(pick() or "").strip()
        if cand and cand not in kept and cand not in fresh:
            fresh.append(cand)
    return kept + fresh


def _pick_essay_topic(ws: Dict[str, Any]) -> str:
    """作文随机选题：优先取遗忘曲线到期的题目（若有 review），否则从题库随机。"""
    import random
    cands: List[Dict[str, Any]] = []
    writing = ws.get("writing") if isinstance(ws.get("writing"), dict) else {}
    for c in (writing.get("collections") or []):
        if not isinstance(c, dict):
            continue
        for ch in (c.get("children") or []):
            if isinstance(ch, dict) and ch.get("title"):
                cands.append(ch)
    for x in _ESSAY_FALLBACK_TOPICS:
        cands.append({"title": x})
    if not cands:
        return ""
    due = [c for c in cands if isinstance(c, dict) and (c.get("review") or {}).get("due")]
    pool = due or cands
    pick = random.choice(pool)
    return str(pick.get("title", "")) if isinstance(pick, dict) else str(pick)


_SPIN_QSS = (
    "QSpinBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
    " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_BODY) + "px; }"
    "QSpinBox::up-button, QSpinBox::down-button { width:18px; }"
)


class WordItemPickerDialog(QDialog):
    """按来源（单词书 / 检索单词库）选取若干单词加入任务。"""

    def __init__(self, task: Dict[str, Any], ws: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._task = task
        self._ws = ws
        self._picked: List[Dict[str, Any]] = []
        self._avail: List[Dict[str, Any]] = []
        self.setWindowTitle("添加学习条目")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        src_row = QHBoxLayout()
        src_row.setSpacing(10)
        sl = QLabel("来源")
        sl.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        src_row.addWidget(sl, 0)
        self._combo = QComboBox()
        self._combo.setMinimumHeight(34)
        self._combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        for key, label in self._build_sources(self._task):
            self._combo.addItem(label, key)
        self._combo.currentIndexChanged.connect(self._on_src_changed)
        src_row.addWidget(self._combo, 1)
        lay.addLayout(src_row, 0)

        cnt_row = QHBoxLayout()
        cnt_row.setSpacing(10)
        cl = QLabel("数量")
        cl.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        cnt_row.addWidget(cl, 0)
        self._spin = QSpinBox()
        self._spin.setMinimum(1)
        self._spin.setMaximum(9999)
        self._spin.setValue(min(20, max(1, int(task.get("target", 0)))))
        self._spin.setMinimumHeight(34)
        self._spin.setStyleSheet(
            "QSpinBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
        )
        cnt_row.addWidget(self._spin, 0)
        cnt_row.addStretch(1)
        lay.addLayout(cnt_row, 0)

        self._hint = QLabel("")
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(self._hint, 0)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        cancel = QPushButton("取消")
        ok = QPushButton("确定")
        for b in (cancel, ok):
            b.setMinimumHeight(38)
            b.setCursor(Qt.PointingHandCursor)
        cancel.setStyleSheet(el_theme.btn_ghost_qss())
        ok.setStyleSheet(el_theme.btn_primary_qss())
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._on_ok)
        btns.addStretch(1)
        btns.addWidget(cancel, 0)
        btns.addWidget(ok, 0)
        lay.addLayout(btns, 0)

        self._on_src_changed()

    def _build_sources(self, task: Dict[str, Any]) -> List[Any]:
        """生单词可选检索库或某一本单词书。应用单词只从红星里抽，不按书。"""
        from app.apps.english_learning.word_pools import app_word_pool, book_new_pool, search_new_pool

        kind = task.get("kind")
        if kind == "app_words":
            return [("app_due", "应用加强（可学 %d）" % len(app_word_pool(self._ws)))]
        if kind != "new_words":
            return []
        srcs: List[Any] = [("search_yellow", "检索库（可学 %d）" % len(search_new_pool(self._ws)))]
        try:
            from app.apps.english_learning.widgets.wordbook_panel import load_word_books
            books = load_word_books() or []
        except Exception:
            books = []
        for book in books:
            if not isinstance(book, dict) or not book.get("id"):
                continue
            n = len(book_new_pool(self._ws, book))
            srcs.append(("book:%s" % book["id"], "%s（可学 %d）" % (book.get("name") or book["id"], n)))
        return srcs

    def _on_src_changed(self) -> None:
        key = self._combo.currentData()
        words = _collect_source_words(key, self._ws)
        already = {str(x.get("lemma", "")).strip().lower() for x in (self._task.get("selected") or [])}
        self._avail = [w for w in words if str(w.get("lemma", "")).strip().lower() not in already]
        n = len(self._avail)
        self._hint.setText(f"该来源共 {n} 个可选条目（已排除本任务已选）。")
        self._spin.setMaximum(max(1, n))
        if self._spin.value() > n:
            self._spin.setValue(max(1, n))

    def _on_ok(self) -> None:
        key = self._combo.currentData()
        n = int(self._spin.value())
        picked: List[Dict[str, Any]] = []
        for w in self._avail:
            if len(picked) >= n:
                break
            picked.append(w)
        self._picked = picked
        self.accept()


class WordStudyModeDialog(QWidget):
    """学习模式：仅 会 / 不会；会则计入完成并移除该条目。铺在当前页。"""

    closed = Signal()

    def __init__(self, task: Dict[str, Any], ws: Dict[str, Any], parent=None, on_save=None) -> None:
        super().__init__(parent)
        self._task = task
        self._ws = ws
        self._on_save = on_save
        self._queue: List[Dict[str, Any]] = list(task.get("selected") or [])
        self._wrong: List[Dict[str, Any]] = []
        self._idx = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)
        back = QPushButton("← 返回")
        back.setMinimumHeight(int(FONT_BODY * 1.6) + 8)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(self._finish)
        lay.addWidget(back, 0, Qt.AlignLeft)

        self._prog = QLabel("")
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(self._prog, 0)

        self._word = QLabel("")
        self._word.setStyleSheet(label_css(FONT_PAGE, "#f1f5f9", weight=800))
        self._word.setAlignment(Qt.AlignCenter)
        lay.addWidget(self._word, 0)

        self._info = QLabel("只判断「会 / 不会」：会则计入完成并移除，不会则留到后面再练。")
        self._info.setWordWrap(True)
        self._info.setStyleSheet(label_css(FONT_XS, "#64748b"))
        lay.addWidget(self._info, 0)
        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(12)
        no = QPushButton("不会")
        yes = QPushButton("会")
        for b in (no, yes):
            b.setMinimumHeight(46)
            b.setCursor(Qt.PointingHandCursor)
        no.setStyleSheet(
            "QPushButton { background:#334155; color:#e2e8f0; border:none;"
            " border-radius:10px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
            "QPushButton:hover { background:#475569; }"
        )
        yes.setStyleSheet(el_theme.btn_primary_qss())
        no.clicked.connect(lambda: self._answer(False))
        yes.clicked.connect(lambda: self._answer(True))
        btns.addStretch(1)
        btns.addWidget(no, 0)
        btns.addWidget(yes, 0)
        btns.addStretch(1)
        lay.addLayout(btns, 0)

        self._render()

    def _render(self) -> None:
        if self._idx >= len(self._queue):
            self._finish()
            return
        total = len(self._queue) + len(self._wrong)
        self._prog.setText(f"已学 {self._idx} / 共 {total}")
        self._word.setText(str(self._queue[self._idx].get("lemma", "")))

    def _answer(self, known: bool) -> None:
        if self._idx >= len(self._queue):
            self._finish()
            return
        item = self._queue[self._idx]
        if known:
            self._emit_done(item)
            self._queue.pop(self._idx)
        else:
            w = self._queue.pop(self._idx)
            self._wrong.append(w)
        self._task["selected"] = self._queue + self._wrong
        if callable(self._on_save):
            self._on_save()
        if self._idx >= len(self._queue):
            if self._wrong:
                self._queue = self._wrong
                self._wrong = []
                self._idx = 0
            else:
                self._finish()
                return
        self._render()

    def _emit_done(self, item: Dict[str, Any]) -> None:
        kind = self._task.get("kind")
        lem = str(item.get("lemma", ""))
        if kind == "wordbook_filter":
            record(WORD_FILTERED, book_id=self._task.get("book_id"), count=1)
        elif kind == "new_words":
            record(WORD_STUDIED, ref_id=lem, meta={"fav_type": "yellow"})
        elif kind == "app_words":
            record(WORD_STUDIED, ref_id=lem, meta={"fav_type": "red"})
        else:
            record(WORD_STUDIED, ref_id=lem, meta={"fav_type": item.get("fav_type") or ""})

    def _finish(self) -> None:
        self._task["selected"] = self._queue + self._wrong
        if callable(self._on_save):
            self._on_save()
        self.closed.emit()


class SentenceItemPickerDialog(QDialog):
    """从例句库（ws['sentences_v2']）多选例句加入任务的 selected。"""

    def __init__(self, ws: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._ws = ws
        self._picked: List[Dict[str, Any]] = []
        self.setWindowTitle("添加例句")
        self.setMinimumSize(460, 540)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        search = QLineEdit()
        search.setPlaceholderText("搜索英文 / 中文…")
        search.setMinimumHeight(34)
        search.setStyleSheet(
            "QLineEdit { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_XS) + "px; }"
        )
        search.textChanged.connect(self._filter)
        lay.addWidget(search, 0)

        self._list = QListWidget()
        self._list.setSelectionMode(QListWidget.MultiSelection)
        self._list.setStyleSheet(
            "QListWidget { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:6px; font-size:" + str(FONT_XS) + "px; }"
            "QListWidget::item { padding:6px; border-radius:4px; }"
            "QListWidget::item:selected { background:#1d4ed8; }"
        )
        lay.addWidget(self._list, 1)

        self._info = QLabel("")
        self._info.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(self._info, 0)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        cancel = QPushButton("取消")
        ok = QPushButton("确定")
        for b in (cancel, ok):
            b.setMinimumHeight(38)
            b.setCursor(Qt.PointingHandCursor)
        cancel.setStyleSheet(el_theme.btn_ghost_qss())
        ok.setStyleSheet(el_theme.btn_primary_qss())
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._on_ok)
        btns.addStretch(1)
        btns.addWidget(cancel, 0)
        btns.addWidget(ok, 0)
        lay.addLayout(btns, 0)

        self._populate([s for s in (ws.get("sentences_v2") or []) if isinstance(s, dict)])
        self._filter("")

    def _populate(self, sentences: List[Dict[str, Any]]) -> None:
        self._list.clear()
        for s in sentences:
            en = str(s.get("en", "")).strip()
            zh = str(s.get("zh", "")).strip()
            sid = s.get("id") or en
            label = f"{en}\n{zh}" if zh else en
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, {"id": sid, "en": en, "zh": zh, "source": "例句"})
            self._list.addItem(item)

    def _filter(self, text: str) -> None:
        text = (text or "").strip().lower()
        shown = 0
        for i in range(self._list.count()):
            it = self._list.item(i)
            if not it:
                continue
            hidden = bool(text) and text not in it.text().lower()
            it.setHidden(hidden)
            if not hidden:
                shown += 1
        self._info.setText(f"共 {shown} 句可多选（Ctrl / Shift 多选）。")

    def _on_ok(self) -> None:
        self._picked = []
        for it in self._list.selectedItems():
            d = it.data(Qt.UserRole)
            if isinstance(d, dict) and d.get("id"):
                self._picked.append(d)
        self.accept()


class SentenceStudyModeDialog(QWidget):
    """例句复习学习模式：会 / 不会，会则计入完成并移除。铺在当前页。"""

    closed = Signal()

    def __init__(self, task: Dict[str, Any], on_save=None, parent=None) -> None:
        super().__init__(parent)
        self._task = task
        self._on_save = on_save
        self._queue: List[Dict[str, Any]] = list(task.get("selected") or [])
        self._wrong: List[Dict[str, Any]] = []
        self._idx = 0
        self._done = 0
        self._total = len(self._queue)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(16)
        back = QPushButton("← 返回")
        back.setMinimumHeight(int(FONT_BODY * 1.6) + 8)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(self._leave)
        lay.addWidget(back, 0, Qt.AlignLeft)

        self._prog = QLabel("")
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(self._prog, 0)

        self._en = QLabel("")
        self._en.setWordWrap(True)
        self._en.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        lay.addWidget(self._en, 0)

        lay.addStretch(1)

        btns = QHBoxLayout()
        btns.setSpacing(12)
        unknow = QPushButton("不会")
        know = QPushButton("会")
        for b in (unknow, know):
            b.setMinimumHeight(44)
            b.setCursor(Qt.PointingHandCursor)
        unknow.setStyleSheet(el_theme.btn_ghost_qss())
        know.setStyleSheet(el_theme.btn_primary_qss())
        unknow.clicked.connect(lambda _=False: self._answer(False))
        know.clicked.connect(lambda _=False: self._answer(True))
        btns.addStretch(1)
        btns.addWidget(unknow, 0)
        btns.addWidget(know, 0)
        lay.addLayout(btns, 0)

        self._render()

    def _render(self) -> None:
        if self._idx >= len(self._queue):
            self._finish()
            return
        self._prog.setText(f"已学 {self._done} / 共 {self._total}")
        self._en.setText(str(self._queue[self._idx].get("en", "")))

    def _answer(self, known: bool) -> None:
        if self._idx >= len(self._queue):
            self._finish()
            return
        item = self._queue[self._idx]
        if known:
            record(SENTENCE_STUDIED, ref_id=str(item.get("id", "")), count=1)
            self._done += 1
            self._queue.pop(self._idx)
        else:
            w = self._queue.pop(self._idx)
            self._wrong.append(w)
        self._task["selected"] = self._queue + self._wrong
        if callable(self._on_save):
            self._on_save()
        if self._idx >= len(self._queue):
            if self._wrong:
                self._queue = self._wrong
                self._wrong = []
                self._idx = 0
            else:
                self._finish()
                return
        self._render()

    def _leave(self) -> None:
        self._task["selected"] = self._queue + self._wrong
        if callable(self._on_save):
            self._on_save()
        self.closed.emit()

    def _finish(self) -> None:
        self._task["selected"] = self._queue + self._wrong
        if callable(self._on_save):
            self._on_save()
        QMessageBox.information(self, "完成", f"本轮复习完成：{self._done} / 共 {self._total}")
        self.closed.emit()
