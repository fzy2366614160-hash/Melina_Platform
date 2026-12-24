# -*- coding: utf-8 -*-
"""
今日计划（每日计划词汇表）。

- PlanGenerateDialog：生成 / 追加今日单词计划的大弹窗。
  · 全局模式（默认）：所有收藏单词都进入采集池。
  · 细致模式：勾选 检索词库 / 红星单词库 / 单词本词库 + 具体单词本（仅学习中词书）。
  抽取前统一过滤：排除「不再考虑」(consider=False) 与艾宾浩斯封锁 (next_review 未到期) 的词。
- TodayPlanPage：独立的「今日计划」应用页。
  · 未生成 → 大按钮生成；已生成 → 今日单词列表（可浏览）+ 开始学习 + 追加单词。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.common.tts import Speaker


# ── 生成 / 追加 弹窗 ────────────────────────────────────────────────────────────

class PlanGenerateDialog(QDialog):
    """生成或追加今日单词计划。"""

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: callable,
        mode: str = "create",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._mode_kind = "create" if mode != "append" else "append"
        self.setWindowTitle("生成今日单词计划" if self._mode_kind == "create" else "追加今日单词计划")
        self.setMinimumSize(560, 460)
        self._build_ui()
        self._recompute()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 模式选择
        mode_lay = QHBoxLayout()
        mode_lay.setSpacing(16)
        self._rad_global = QRadioButton("全局模式（全部收藏单词）")
        self._rad_global.setChecked(True)
        self._rad_global.toggled.connect(self._on_mode_toggled)
        self._rad_detail = QRadioButton("细致模式（自选数据源）")
        self._rad_detail.toggled.connect(self._on_mode_toggled)
        mode_lay.addWidget(self._rad_global, 0)
        mode_lay.addWidget(self._rad_detail, 0)
        mode_lay.addStretch(1)
        root.addLayout(mode_lay, 0)

        tip = QLabel("抽取前自动排除「不再考虑」的词与处于艾宾浩斯封锁期（刚复习过）的词。")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        root.addWidget(tip, 0)

        # 细致模式面板
        self._detail = QFrame()
        self._detail.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; border-radius:10px; }"
        )
        dl = QVBoxLayout(self._detail)
        dl.setContentsMargins(12, 10, 12, 10)
        dl.setSpacing(8)

        cap = QLabel("采集数据源（可多选）：")
        cap.setStyleSheet(label_css(FONT_XS, "#e2e8f0", weight=700))
        dl.addWidget(cap, 0)

        self._chk_search = QCheckBox("检索词库（搜索栏收藏的词）")
        self._chk_red = QCheckBox("红星单词库（应用加强型 red）")
        self._chk_wordbook = QCheckBox("单词本词库（词书内收藏的词）")
        for c in (self._chk_search, self._chk_red, self._chk_wordbook):
            c.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
            c.toggled.connect(self._recompute)
            dl.addWidget(c, 0)

        dl.addWidget(self._h_line(), 0)

        book_cap = QLabel("具体单词本（仅显示已设为「学习」的单词书）：")
        book_cap.setStyleSheet(label_css(FONT_XS, "#e2e8f0", weight=700))
        dl.addWidget(book_cap, 0)

        self._book_scroll = QScrollArea()
        self._book_scroll.setWidgetResizable(True)
        self._book_scroll.setFrameShape(QFrame.NoFrame)
        self._book_scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._book_inner = QWidget()
        self._book_lay = QVBoxLayout(self._book_inner)
        self._book_lay.setContentsMargins(0, 0, 0, 0)
        self._book_lay.setSpacing(4)
        self._book_checks: List[QCheckBox] = []
        self._build_book_checks()
        self._book_scroll.setWidget(self._book_inner)
        dl.addWidget(self._book_scroll, 1)

        root.addWidget(self._detail, 1)

        # 数量
        cnt_row = QHBoxLayout()
        cnt_row.setSpacing(10)
        cnt_lab = QLabel("本次抽取数量：")
        cnt_lab.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        cnt_row.addWidget(cnt_lab, 0)
        self._spin = QSpinBox()
        self._spin.setMinimum(1)
        self._spin.setMaximum(999)
        self._spin.setValue(20)
        self._spin.setMinimumHeight(34)
        self._spin.setStyleSheet(
            "QSpinBox { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._spin.valueChanged.connect(self._recompute)
        cnt_row.addWidget(self._spin, 0)
        self._avail = QLabel("")
        self._avail.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        cnt_row.addWidget(self._avail, 1)
        root.addLayout(cnt_row, 0)

        # 按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._btn_ok = QPushButton("生成计划" if self._mode_kind == "create" else "追加单词")
        self._btn_ok.setMinimumHeight(42)
        self._btn_ok.setCursor(Qt.PointingHandCursor)
        self._btn_ok.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_ok.clicked.connect(self._on_ok)
        btn_row.addWidget(self._btn_ok, 0)
        cancel = QPushButton("取消")
        cancel.setMinimumHeight(42)
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setStyleSheet(el_theme.btn_ghost_qss())
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(cancel, 0)
        btn_row.addStretch(1)
        root.addLayout(btn_row, 0)

    def _h_line(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("QFrame { background:#334155; max-height:1px; }")
        return line

    def _build_book_checks(self) -> None:
        for c in self._book_checks:
            self._book_lay.removeWidget(c)
            c.deleteLater()
        self._book_checks = []
        try:
            from app.apps.english_learning.widgets.wordbook_panel import load_word_books
            books = load_word_books()
        except Exception:
            books = []
        learning_ids = set(elm.learning_wordbook_ids(self._ws))
        any_learning = False
        for b in books:
            if not isinstance(b, dict):
                continue
            bid = str(b.get("id", ""))
            if bid not in learning_ids:
                continue
            any_learning = True
            c = QCheckBox(f"{b.get('name', bid)}")
            c.setProperty("book_id", bid)
            c.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
            c.toggled.connect(self._recompute)
            self._book_lay.addWidget(c, 0)
            self._book_checks.append(c)
        if not any_learning:
            hint = QLabel("（暂无设为「学习」的单词书。请在单词书内点「设为学习」开启。）")
            hint.setWordWrap(True)
            hint.setStyleSheet(label_css(FONT_XS, "#64748b"))
            self._book_lay.addWidget(hint, 0)

    # ── 交互 ──

    def _on_mode_toggled(self, _checked: bool) -> None:
        detailed = self._rad_detail.isChecked()
        self._detail.setVisible(detailed)
        self._recompute()

    def _is_global(self) -> bool:
        return self._rad_global.isChecked()

    def _collect_candidate_lemmas(self) -> List[str]:
        ws = self._ws
        words = ws.get("words") or []
        favset = elm.favorited_lemma_set(ws)
        if self._is_global():
            return list(favset)
        out: set = set()
        if self._chk_search.isChecked():
            out |= {str(w.get("lemma", "")).strip().lower()
                    for w in words if isinstance(w, dict) and elm.fav_source_of(w) == "search"}
        if self._chk_red.isChecked():
            out |= {str(w.get("lemma", "")).strip().lower()
                    for w in words if isinstance(w, dict) and elm.fav_type_of(w) == "red"}
        if self._chk_wordbook.isChecked():
            out |= {str(w.get("lemma", "")).strip().lower()
                    for w in words if isinstance(w, dict) and elm.fav_source_of(w) == "wordbook"}
        try:
            from app.apps.english_learning.widgets.wordbook_panel import load_word_books
            books = {b.get("id"): b for b in load_word_books() if isinstance(b, dict)}
        except Exception:
            books = {}
        for c in self._book_checks:
            if c.isChecked():
                bid = str(c.property("book_id") or "")
                b = books.get(bid)
                if not b:
                    continue
                for lem in (b.get("words") or []):
                    lem = str(lem).strip().lower()
                    if lem and lem in favset:
                        out.add(lem)
        return list(out)

    def _current_available(self) -> int:
        candidates = self._collect_candidate_lemmas()
        existing = elm.today_word_plan(self._ws).get("lemmas") if self._mode_kind == "append" else None
        _, avail = elm._draw_plan_lemmas(self._ws, candidates, 10 ** 9, existing_lemmas=existing)
        return avail

    def _recompute(self) -> None:
        avail = self._current_available()
        self._avail.setText(f"可抽取：{avail} 个（已排除忽略词与艾宾浩斯封锁词）")
        self._spin.setMaximum(max(1, avail))
        if avail == 0:
            self._avail.setStyleSheet(label_css(FONT_XS, "#f87171"))
            self._btn_ok.setEnabled(False)
            self._btn_ok.setToolTip("当前没有可生成的单词")
        else:
            self._avail.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            self._btn_ok.setEnabled(True)
            self._btn_ok.setToolTip("")

    def _on_ok(self) -> None:
        candidates = self._collect_candidate_lemmas()
        count = int(self._spin.value())
        sources_meta = self._sources_meta()
        if self._mode_kind == "create":
            plan, avail = elm.build_today_word_plan(self._ws, candidates, count, "global" if self._is_global() else "detailed", sources_meta)
        else:
            plan, avail = elm.append_today_word_plan(self._ws, candidates, count, "detailed", sources_meta)
        got = len(plan.get("lemmas") or [])
        if avail < count:
            from PySide2.QtWidgets import QMessageBox
            QMessageBox.information(
                self, "提示",
                f"可抽取的单词仅 {avail} 个，已自动生成 {got} 个。\n"
                f"若想增加：到过滤模式标记更多「学习收藏」，或在单词书内收藏更多单词。",
            )
        if callable(self._on_save):
            self._on_save()
        self.accept()

    def _sources_meta(self) -> Dict[str, Any]:
        if self._is_global():
            return {"mode": "global"}
        return {
            "mode": "detailed",
            "search": self._chk_search.isChecked(),
            "red": self._chk_red.isChecked(),
            "wordbook": self._chk_wordbook.isChecked(),
            "books": [str(c.property("book_id") or "")
                      for c in self._book_checks if c.isChecked()],
        }


# ── 今日计划页 ────────────────────────────────────────────────────────────────

class TodayPlanPage(QWidget):
    """独立的「今日计划」应用页。

    两阶段复习（认 / 听用）：
    - 认识训练（已有）：随机认读单词，覆盖释义与记忆；可中途退出，进度按词元累计。
    - 听用训练（新增）：听音写词 + 造句，进度按词元累计；造句存本地，可提交 AI 批改。
    两个阶段各自显示「剩余单词数」；追加单词同步增加两阶段剩余。
    """

    word_requested = Signal(str)
    plan_changed = Signal()  # 计划变化后用于同步首页摊位

    def __init__(
        self,
        ws: Dict[str, Any],
        on_save: callable,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._on_save = on_save
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 头部
        self._header = QLabel("")
        self._header.setStyleSheet(label_css(FONT_H2, "#e2e8f0", weight=800))
        root.addWidget(self._header, 0)

        # 两阶段卡片行
        self._phase_row = QHBoxLayout()
        self._phase_row.setSpacing(12)
        self._rec_card, self._rec_remain, self._rec_btn = self._build_phase_card(
            "认识训练", "随机顺序认读单词，覆盖释义与记忆。", primary=True)
        self._rec_btn.clicked.connect(self._on_recognize)
        self._lis_card, self._lis_remain, self._lis_btn = self._build_phase_card(
            "听用训练", "听音写词 + 造句（需 TTS 语音）。", primary=False)
        self._lis_btn.clicked.connect(self._on_listen)
        self._phase_row.addWidget(self._rec_card, 1)
        self._phase_row.addWidget(self._lis_card, 1)
        root.addLayout(self._phase_row, 0)

        # 追加按钮行
        self._btn_row_widget = QWidget()
        self._btn_row = QHBoxLayout(self._btn_row_widget)
        self._btn_row.setSpacing(10)
        self._btn_append = QPushButton("追加单词")
        self._btn_append.setMinimumHeight(40)
        self._btn_append.setCursor(Qt.PointingHandCursor)
        self._btn_append.setStyleSheet(el_theme.btn_ghost_qss())
        self._btn_append.clicked.connect(self._on_append)
        self._btn_row.addWidget(self._btn_append, 0)
        self._btn_row.addStretch(1)
        root.addWidget(self._btn_row_widget, 0)

        # 大生成按钮（未生成时）
        self._big_generate = QPushButton("生成今日单词计划")
        self._big_generate.setMinimumHeight(64)
        self._big_generate.setCursor(Qt.PointingHandCursor)
        self._big_generate.setStyleSheet(
            "QPushButton { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #1d4ed8, stop:1 #2563eb); color:#fff; border:none;"
            " border-radius:12px; font-size:" + str(FONT_H3) + "px; font-weight:800; }"
            "QPushButton:hover { background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #1e40af, stop:1 #1d4ed8); }"
        )
        self._big_generate.clicked.connect(self._on_generate)
        root.addWidget(self._big_generate, 0)

        # 造句记录
        self._log_frame = QFrame()
        self._log_frame.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; border-radius:10px; }"
        )
        self._log_lay = QVBoxLayout(self._log_frame)
        self._log_lay.setContentsMargins(12, 10, 12, 10)
        self._log_lay.setSpacing(6)
        root.addWidget(self._log_frame, 0)

        # 单词列表
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        self._list_inner = QWidget()
        self._list_lay = QVBoxLayout(self._list_inner)
        self._list_lay.setContentsMargins(0, 0, 0, 0)
        self._list_lay.setSpacing(6)
        self._scroll.setWidget(self._list_inner)
        root.addWidget(self._scroll, 1)

    def _build_phase_card(self, title: str, sub: str, primary: bool):
        card = QFrame()
        card.setObjectName("_Phase")
        card.setStyleSheet(
            "QFrame#_Phase { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
            "QFrame#_Phase:hover { border-color:#3b82f6; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        t = QLabel(title)
        t.setStyleSheet(label_css(FONT_EMPH, "#e2e8f0", weight=800))
        lay.addWidget(t, 0)
        s = QLabel(sub)
        s.setWordWrap(True)
        s.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        lay.addWidget(s, 0)
        remain = QLabel("剩余 0 / 0")
        remain.setStyleSheet(label_css(FONT_BODY, "#cbd5e1", weight=700))
        lay.addWidget(remain, 0)
        btn = QPushButton("开始 / 继续")
        btn.setMinimumHeight(38)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(el_theme.btn_primary_qss() if primary else el_theme.btn_ghost_qss())
        lay.addWidget(btn, 0)
        return card, remain, btn

    def refresh(self) -> None:
        plan = elm.today_word_plan(self._ws)
        has = plan is not None and bool(plan.get("lemmas"))
        self._big_generate.setVisible(not has)
        self._rec_card.setVisible(has)
        self._lis_card.setVisible(has)
        self._btn_row_widget.setVisible(has)
        self._log_frame.setVisible(has)
        self._header.setVisible(has)
        if not has:
            self._clear_list()
            self._scroll.setVisible(False)
            return
        self._scroll.setVisible(True)
        total = len(plan.get("lemmas") or [])
        self._header.setText(f"今日单词计划 · 共 {total} 个单词")
        self._rec_remain.setText(f"剩余 {elm.recognize_remaining(self._ws)} / 共 {total}")
        self._lis_remain.setText(f"剩余 {elm.listenuse_remaining(self._ws)} / 共 {total}")
        spk = Speaker.instance()
        if not spk.available:
            self._lis_btn.setEnabled(False)
            self._lis_btn.setToolTip("听用训练需要 TTS 语音，当前不可用")
        else:
            self._lis_btn.setEnabled(True)
            self._lis_btn.setToolTip("")
        self._render_list(plan.get("lemmas") or [])
        self._render_sentence_logs()

    def _clear_list(self) -> None:
        while self._list_lay.count():
            it = self._list_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _render_list(self, lemmas: List[str]) -> None:
        self._clear_list()
        wmap = elm._word_lemma_map(self._ws)
        for lem in lemmas:
            w = wmap.get(str(lem).strip().lower())
            card = QWidget()
            card.setStyleSheet(
                "QWidget { background:#1e293b; border:none; border-radius:8px; }"
                "QWidget:hover { background:#273449; }"
            )
            cl = QHBoxLayout(card)
            cl.setContentsMargins(12, 8, 12, 8)
            cl.setSpacing(10)
            lem_lab = QLabel(str(lem))
            lem_lab.setStyleSheet(label_css(FONT_XS, "#e2e8f0", weight=700))
            cl.addWidget(lem_lab, 0)
            defin = ""
            if w:
                for m in w.get("meanings") or []:
                    if isinstance(m, dict) and str(m.get("definition", "")).strip():
                        defin = str(m.get("definition", "")).strip()
                        break
            d_lab = QLabel(defin)
            d_lab.setWordWrap(True)
            d_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            cl.addWidget(d_lab, 1)
            card.setCursor(Qt.PointingHandCursor)
            card.mousePressEvent = (  # type: ignore[assignment]
                lambda _e, l=str(lem): self.word_requested.emit(l)
            )
            self._list_lay.addWidget(card, 0)
        self._list_lay.addStretch(1)

    # ── 造句记录 ──

    def _render_sentence_logs(self) -> None:
        while self._log_lay.count():
            it = self._log_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        cap = QLabel("造句记录（听用训练拼写正确后产生，可提交 AI 批改）")
        cap.setStyleSheet(label_css(FONT_BODY, "#f1f5f9", weight=800))
        self._log_lay.addWidget(cap, 0)
        logs = elm.get_sentence_logs(self._ws)
        if not logs:
            tip = QLabel("（暂无造句记录）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b"))
            self._log_lay.addWidget(tip, 0)
            return
        all_row = QHBoxLayout()
        all_btn = QPushButton("批改全部未批改")
        all_btn.setStyleSheet(el_theme.btn_ghost_qss())
        all_btn.setCursor(Qt.PointingHandCursor)
        all_btn.clicked.connect(self._on_grade_all)
        all_row.addWidget(all_btn, 0)
        all_row.addStretch(1)
        self._log_lay.addLayout(all_row, 0)
        for log in logs:
            self._log_lay.addWidget(self._make_log_row(log))

    def _make_log_row(self, log: Dict[str, Any]):
        row = QFrame()
        row.setStyleSheet("QFrame { background:#1e293b; border:none; border-radius:8px; }")
        rl = QVBoxLayout(row)
        rl.setContentsMargins(10, 8, 10, 8)
        rl.setSpacing(4)
        head = QHBoxLayout()
        lem_lab = QLabel(f"「{log.get('lemma', '')}」")
        lem_lab.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        head.addWidget(lem_lab, 0)
        grade = log.get("grade")
        if isinstance(grade, dict):
            sc = grade.get("scores") or {}
            overall = grade.get("overall", 0)
            correct = "正确" if grade.get("correct") else "有误"
            summ = (f"综合 {overall} · 生动 {sc.get('vividness', 0)} / 典型 {sc.get('typicality', 0)}"
                    f" / 复杂 {sc.get('complexity', 0)} / 正确 {sc.get('correctness', 0)}"
                    f" / 场景 {sc.get('scene_fit', 0)} · {correct}")
            gl = QLabel(summ)
            gl.setStyleSheet(label_css(FONT_XS, "#22c55e"))
            head.addWidget(gl, 1)
        else:
            st = QLabel("未批改")
            st.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
            head.addWidget(st, 1)
            gbtn = QPushButton("批改")
            gbtn.setStyleSheet(el_theme.btn_ghost_qss())
            gbtn.setCursor(Qt.PointingHandCursor)
            lid = str(log.get("id", ""))
            gbtn.clicked.connect(lambda _=False, i=lid: self._on_grade_one(i))
            head.addWidget(gbtn, 0)
        rl.addLayout(head)
        sent = QLabel(str(log.get("sentence", "") or ""))
        sent.setWordWrap(True)
        sent.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        rl.addWidget(sent)
        if isinstance(grade, dict) and grade.get("comment"):
            com = QLabel(str(grade.get("comment", "")))
            com.setWordWrap(True)
            com.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            rl.addWidget(com)
        return row

    def _on_grade_one(self, log_id: str) -> None:
        from app.apps.english_learning.word_ai_service import ai_grade_sentence
        from PySide2.QtWidgets import QMessageBox

        log = next((x for x in elm.get_sentence_logs(self._ws)
                    if str(x.get("id", "")) == log_id), None)
        if log is None:
            return
        res = ai_grade_sentence(log.get("lemma", ""), log.get("sentence", ""))
        if not res.get("ok"):
            QMessageBox.warning(self, "批改", str(res.get("error", "")))
            return
        elm.set_sentence_grade(self._ws, log_id, res.get("data"))
        if callable(self._on_save):
            self._on_save()
        self.refresh()

    def _on_grade_all(self) -> None:
        from app.apps.english_learning.word_ai_service import ai_grade_sentence
        from PySide2.QtWidgets import QMessageBox

        pending = [x for x in elm.get_sentence_logs(self._ws)
                   if not isinstance(x.get("grade"), dict)]
        if not pending:
            return
        for log in pending:
            res = ai_grade_sentence(log.get("lemma", ""), log.get("sentence", ""))
            if res.get("ok"):
                elm.set_sentence_grade(self._ws, str(log.get("id", "")), res.get("data"))
            else:
                QMessageBox.warning(
                    self, "批改",
                    f"「{log.get('lemma', '')}」批改失败：{res.get('error', '')}")
                break
        if callable(self._on_save):
            self._on_save()
        self.refresh()

    # ── 交互 ──

    def _on_generate(self) -> None:
        dlg = PlanGenerateDialog(self._ws, self._on_save, "create", self)
        if dlg.exec_() == QDialog.Accepted:
            self.refresh()
            self.plan_changed.emit()

    def _on_append(self) -> None:
        dlg = PlanGenerateDialog(self._ws, self._on_save, "append", self)
        if dlg.exec_() == QDialog.Accepted:
            self.refresh()
            self.plan_changed.emit()

    def _on_recognize(self) -> None:
        plan = elm.today_word_plan(self._ws)
        if not plan or not plan.get("lemmas"):
            return
        from app.apps.english_learning.widgets.study_session import StudySessionDialog

        lemmas = elm.recognize_remaining_lemmas(self._ws) or list(plan.get("lemmas") or [])
        dlg = StudySessionDialog(self._ws, lemmas, "study", "今日计划", self._on_save, self)
        dlg.exec_()
        presented = dlg.presented_lemmas()
        if presented:
            elm.mark_recognize_done(self._ws, presented)
        if callable(self._on_save):
            self._on_save()
        self.refresh()
        self.plan_changed.emit()

    def _on_listen(self) -> None:
        plan = elm.today_word_plan(self._ws)
        if not plan or not plan.get("lemmas"):
            return
        from app.apps.english_learning.widgets.dictation_session import DictationSessionDialog

        lemmas = elm.listenuse_remaining_lemmas(self._ws) or list(plan.get("lemmas") or [])
        dlg = DictationSessionDialog(self._ws, lemmas, self._on_save, self)
        dlg.exec_()
        if callable(self._on_save):
            self._on_save()
        self.refresh()
        self.plan_changed.emit()
