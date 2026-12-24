# -*- coding: utf-8 -*-
"""
单词书学习会话：学习模式 / 复习模式 / 测试模式。

- 学习模式 (study)：从「加入到复习」集合随机抽取（范围限当前词书收藏词，数量手动设）；
  词卡默认隐藏释义，点「显示释义」后展示，再点「记得 / 不记得」。
- 复习模式 (review)：词卡 + 音标 + 「会 / 不会」按钮；不会则重新入随机队列。
- 测试模式 (test)：四选一释义测验，无返回按钮，必须完成才能退出（Goal 5）。

艾宾浩斯复习按收藏类型走节点：
  应用单词（红）节点 2,3,4,4,4，间隔 1/3/7/14 天；
  生单词（黄）节点 1,1,2,3,3,4,4，间隔 1/3/5/7/14/21 天。
方法 2 及以上在今日计划里复习。这里的会/不会只推进方法 1。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import random
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


def _esc(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _examples_of(word: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(word, dict):
        return []
    found: List[Dict[str, Any]] = []
    for ex in word.get("examples") or []:
        if isinstance(ex, dict) and str(ex.get("en") or "").strip():
            found.append(ex)
    for meaning in word.get("meanings") or []:
        if not isinstance(meaning, dict):
            continue
        for ex in meaning.get("examples") or []:
            if isinstance(ex, dict) and str(ex.get("en") or "").strip():
                found.append(ex)
    return found[:10]


def _reveal_html(data: Dict[str, Any]) -> str:
    """词性 + 释义、柯林斯、最多 10 条例句。"""
    parts: List[str] = []
    meanings = [m for m in (data.get("meanings") or []) if isinstance(m, dict)]
    if meanings:
        parts.append("<p style='margin:0 0 6px 0;'><b style='color:#93c5fd'>释义</b></p>")
        for meaning in meanings[:8]:
            pos = str(meaning.get("pos") or "").strip()
            definition = str(meaning.get("definition") or "").strip()
            if not definition and not pos:
                continue
            pos_html = f"<b style='color:#93c5fd'>{_esc(pos)}</b> " if pos else ""
            parts.append(
                f"<p style='margin:2px 0; line-height:1.6;'>{pos_html}{_esc(definition)}</p>"
            )
    collins = data.get("collins") or []
    glosses = []
    for item in collins:
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("gloss") or "").strip()
            label = str(item.get("label") or "").strip()
        else:
            text, label = str(item or "").strip(), ""
        if text:
            glosses.append((label, text))
    if glosses:
        parts.append("<p style='margin:10px 0 6px 0;'><b style='color:#93c5fd'>柯林斯</b></p>")
        for label, text in glosses[:8]:
            prefix = f"<b>{_esc(label)}</b> " if label else ""
            parts.append(f"<p style='margin:2px 0; line-height:1.6;'>{prefix}{_esc(text)}</p>")
    examples = _examples_of(data)
    if examples:
        parts.append("<p style='margin:10px 0 6px 0;'><b style='color:#93c5fd'>例句</b></p>")
        for ex in examples:
            en = str(ex.get("en") or "").strip()
            zh = str(ex.get("zh") or "").strip()
            line = _esc(en)
            if zh:
                line += f"<br><span style='color:#94a3b8'>{_esc(zh)}</span>"
            parts.append(f"<p style='margin:4px 0; line-height:1.6;'>{line}</p>")
    if not parts:
        return "（还没有释义）"
    return "".join(parts)


def _reveal_is_thin(word: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(word, dict):
        return True
    meanings = [m for m in (word.get("meanings") or []) if isinstance(m, dict)]
    has_pos = any(str(m.get("pos") or "").strip() for m in meanings)
    has_def = any(str(m.get("definition") or "").strip() for m in meanings)
    return not (has_def and has_pos and (_examples_of(word) or word.get("collins")))


def _merge_reveal(word: Dict[str, Any], data: Dict[str, Any]) -> None:
    from app.apps.english_learning.vocab_crawler import apply_crawler_data

    meanings = [m for m in (word.get("meanings") or []) if isinstance(m, dict)]
    has_pos = any(str(m.get("pos") or "").strip() for m in meanings)
    if not meanings or not has_pos:
        apply_crawler_data(word, data, replace_lists=True)
        return
    if not word.get("collins") and data.get("collins"):
        word["collins"] = data.get("collins")
    if data.get("examples") and not _examples_of(word):
        first = meanings[0]
        first["examples"] = [
            {
                "en": str(ex.get("en") or "").strip(),
                "zh": str(ex.get("zh") or "").strip(),
                "source": "network",
            }
            for ex in (data.get("examples") or [])[:10]
            if isinstance(ex, dict) and str(ex.get("en") or "").strip()
        ]


def _first_def(lemma: str, ws: Dict[str, Any]) -> str:
    """取词第一条中文释义；无则返回空。"""
    w = _find(ws, lemma)
    if not w:
        return ""
    for m in w.get("meanings") or []:
        if isinstance(m, dict):
            d = str(m.get("definition", "") or "").strip()
            if d:
                return d
    return ""


def _find(ws: Dict[str, Any], lemma: str) -> Optional[Dict[str, Any]]:
    from app.apps.english_learning import model as elm
    return elm.find_word_by_lemma(ws.get("words") or [], lemma)


def _phonetic(w: Optional[Dict[str, Any]]) -> str:
    if not w:
        return ""
    uk = str(w.get("phonetic_uk", "") or "").strip()
    us = str(w.get("phonetic_us", "") or "").strip()
    if uk or us:
        return f"英 {uk or '—'}    美 {us or '—'}"
    return ""


_MODE_LABELS = {
    "study": "学习模式",
    "review": "复习模式",
    "test": "测试模式",
}


class StudySessionPanel(QWidget):
    """学习/复习/测试会话面板（嵌入对话框使用）。"""

    finished = Signal()

    def __init__(
        self,
        ws: Dict[str, Any],
        pool: List[str],
        mode: str,
        book_name: str,
        on_save: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = ws
        self._pool = [str(x).strip().lower() for x in (pool or []) if str(x).strip()]
        self._mode = mode if mode in ("study", "review", "test") else "study"
        self._book_name = book_name or ""
        self._on_save = on_save

        self._queue: List[str] = []
        self._initial = 0
        self._done = 0
        self._correct = 0
        self._wrong = 0
        self._current = ""
        self._answered = False
        self._presented_lemmas: List[str] = []  # 已展示过的词元（用于今日计划进度统计）
        self._opts: List[str] = []
        self._correct_opt = -1
        self._def_map: Dict[str, str] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._build_start()
        self._build_card()
        self._build_done()

    # ── 构建三页 ──

    def _build_start(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(14)

        title = QLabel(_MODE_LABELS.get(self._mode, "学习"))
        title.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        v.addWidget(title, 0)

        scope = self._scope_text()
        cap = QLabel(scope)
        cap.setWordWrap(True)
        cap.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        v.addWidget(cap, 0)

        cnt_row = QHBoxLayout()
        cnt_lab = QLabel("本次抽取数量：")
        cnt_lab.setStyleSheet(label_css(FONT_BODY, "#cbd5e1"))
        cnt_row.addWidget(cnt_lab, 0)
        self._spin = QSpinBox()
        self._spin.setMinimum(1)
        self._spin.setMaximum(max(1, len(self._pool)))
        self._spin.setValue(min(20, max(1, len(self._pool))))
        self._spin.setMinimumHeight(34)
        self._spin.setStyleSheet(
            "QSpinBox { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:" + str(FONT_BODY) + "px; }"
        )
        cnt_row.addWidget(self._spin, 0)
        cnt_row.addStretch(1)
        v.addLayout(cnt_row, 0)

        self._start_note = QLabel("")
        self._start_note.setWordWrap(True)
        self._start_note.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
        v.addWidget(self._start_note, 0)

        v.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        start_btn = QPushButton("开始")
        start_btn.setMinimumHeight(42)
        start_btn.setCursor(Qt.PointingHandCursor)
        start_btn.setStyleSheet(self._action_qss(primary=True))
        start_btn.clicked.connect(self._on_start)
        btn_row.addWidget(start_btn, 0)
        # 测试模式：开始前允许取消；进入测试后无返回按钮（Goal 5）
        cancel_btn = QPushButton("取消")
        cancel_btn.setMinimumHeight(42)
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.setStyleSheet(self._action_qss())
        cancel_btn.clicked.connect(lambda: self.finished.emit())
        btn_row.addWidget(cancel_btn, 0)
        btn_row.addStretch(1)
        v.addLayout(btn_row, 0)

        self._stack.addWidget(page)

    def _build_card(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)

        prog_row = QHBoxLayout()
        prog_row.setSpacing(8)
        self._prog = QLabel("")
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        prog_row.addWidget(self._prog, 1)
        if self._mode != "test":
            quit_btn = QPushButton("退出")
            quit_btn.setMinimumHeight(42)
            quit_btn.setCursor(Qt.PointingHandCursor)
            quit_btn.setStyleSheet(self._action_qss())
            quit_btn.clicked.connect(self.finished.emit)
            prog_row.addWidget(quit_btn, 0)
        v.addLayout(prog_row, 0)

        self._word_lab = QLabel("")
        self._word_lab.setAlignment(Qt.AlignCenter)
        self._word_lab.setMinimumHeight(int(FONT_PAGE * 1.6))
        self._word_lab.setStyleSheet(label_css(FONT_PAGE, "#f8fafc", weight=800))
        v.addWidget(self._word_lab, 0)

        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        self._links = WordLinkButtons(self._ws, compact=True)
        self._links.setVisible(False)
        v.addWidget(self._links, 0, Qt.AlignHCenter)

        self._ph_lab = QLabel("")
        self._ph_lab.setAlignment(Qt.AlignCenter)
        self._ph_lab.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
        v.addWidget(self._ph_lab, 0)

        self._mean_frame = QFrame()
        self._mean_frame.setStyleSheet(
            "QFrame { background:#1e293b; border:none; border-radius:10px; }"
        )
        mf = QVBoxLayout(self._mean_frame)
        mf.setContentsMargins(8, 8, 8, 8)
        mf.setSpacing(0)
        self._mean_scroll = QScrollArea()
        self._mean_scroll.setWidgetResizable(True)
        self._mean_scroll.setFrameShape(QFrame.NoFrame)
        self._mean_scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
            "QScrollBar:vertical { width:6px; background:transparent; margin:0; }"
            "QScrollBar::handle:vertical { background:#475569; min-height:24px; border-radius:3px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; width:0; }"
        )
        self._mean_lab = QLabel("")
        self._mean_lab.setWordWrap(True)
        self._mean_lab.setTextFormat(Qt.RichText)
        self._mean_lab.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._mean_lab.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._mean_scroll.setWidget(self._mean_lab)
        mf.addWidget(self._mean_scroll)
        v.addWidget(self._mean_frame, 1)

        self._opts_frame = QFrame()
        og = QGridLayout(self._opts_frame)
        og.setContentsMargins(0, 0, 0, 0)
        og.setSpacing(10)
        self._opt_btns: List[QPushButton] = []
        for i in range(4):
            b = QPushButton("")
            b.setMinimumHeight(46)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(self._opt_qss())
            b.clicked.connect(lambda _=False, idx=i: self._on_option(idx))
            self._opt_btns.append(b)
            og.addWidget(b, i // 2, i % 2)
        v.addWidget(self._opts_frame, 0)

        self._fb = QLabel("")
        self._fb.setWordWrap(True)
        self._fb.setVisible(False)
        v.addWidget(self._fb, 0)

        self._action = QHBoxLayout()
        self._action.setSpacing(10)
        v.addLayout(self._action, 0)

        v.addStretch(1)
        self._stack.addWidget(page)

    def _build_done(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(16)
        v.addStretch(1)
        done_title = QLabel("本次学习完成")
        done_title.setAlignment(Qt.AlignCenter)
        done_title.setStyleSheet(label_css(FONT_PAGE, "#e2e8f0", weight=800))
        v.addWidget(done_title, 0)
        self._done_lab = QLabel("")
        self._done_lab.setAlignment(Qt.AlignCenter)
        self._done_lab.setWordWrap(True)
        self._done_lab.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        v.addWidget(self._done_lab, 0)
        v.addStretch(1)
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        finish_btn = QPushButton("完成并退出")
        finish_btn.setMinimumHeight(42)
        finish_btn.setMinimumWidth(160)
        finish_btn.setCursor(Qt.PointingHandCursor)
        finish_btn.setStyleSheet(self._action_qss(primary=True))
        finish_btn.clicked.connect(lambda: self.finished.emit())
        btn_row.addWidget(finish_btn, 0)
        btn_row.addStretch(1)
        v.addLayout(btn_row, 0)
        v.addStretch(1)
        self._stack.addWidget(page)

    # ── 开始 ──

    def _scope_text(self) -> str:
        n = len(self._pool)
        if self._mode == "study":
            return (f"从「加入到复习」集合随机抽取（范围：{self._book_name or '当前词书'} 内已收藏的词）。"
                    f"\n当前可学习词数：{n}。红/黄收藏一视同仁。")
        if self._mode == "review":
            return (f"复习 {self._book_name or '当前词书'} 内已收藏的词，词卡 + 音标 + 「会 / 不会」。"
                    f"\n当前词数：{n}；不会的词会重新进入队列。")
        return (f"测试 {self._book_name or '当前词书'} 内已收藏且含释义的词（四选一）。"
                f"\n无返回按钮，必须完成才能退出。当前可测词数：{n}。")

    def _pool_filtered(self) -> List[str]:
        """测试模式仅保留含释义的词；其余模式用全部池。"""
        if self._mode != "test":
            return list(self._pool)
        out = [lem for lem in self._pool if _first_def(lem, self._ws)]
        return out

    def _on_start(self) -> None:
        pool = self._pool_filtered()
        if not pool:
            self._start_note.setText("没有可使用的单词（测试模式需先收藏且含释义；其他模式需先「加入到复习」）。")
            return
        self._def_map = {lem: (_first_def(lem, self._ws) or "（暂无释义）") for lem in pool}
        n = max(1, min(int(self._spin.value()), len(pool)))
        self._queue = random.sample(pool, n)
        self._initial = n
        self._done = 0
        self._correct = 0
        self._wrong = 0
        self._stack.setCurrentIndex(1)
        self._next_card()

    # ── 卡片流转 ──

    def _next_card(self) -> None:
        if not self._queue:
            self._finish()
            return
        self._current = self._queue.pop(0)
        if self._current not in self._presented_lemmas:
            self._presented_lemmas.append(self._current)
        self._answered = False
        self._render_card()

    def _render_card(self) -> None:
        w = _find(self._ws, self._current)
        self._word_lab.setText(self._current)
        self._ph_lab.setText(_phonetic(w))
        self._links.set_lemma(self._current)
        self._links.setVisible(self._mode != "study")
        remain = len(self._queue) + 1
        self._prog.setText(f"{_MODE_LABELS.get(self._mode, '')}　·　剩余 {remain} 张")
        self._fb.setVisible(False)
        for b in self._opt_btns:
            b.setVisible(False)
            b.setText("")
            b.setEnabled(True)
            b.setStyleSheet(self._opt_qss())
        self._clear_action()

        if self._mode == "study":
            self._mean_frame.setVisible(False)
            self._opts_frame.setVisible(False)
            self._add_action("显示释义", primary=True, fn=self._reveal_meaning)
        elif self._mode == "review":
            self._mean_frame.setVisible(True)
            self._mean_lab.setTextFormat(Qt.PlainText)
            self._mean_lab.setText(self._def_text(self._current))
            self._opts_frame.setVisible(False)
            self._add_action("会 ✓", primary=True, fn=lambda: self._grade(True))
            self._add_action("不会 ✗", danger=True, fn=lambda: self._grade(False))
        else:  # test
            self._mean_frame.setVisible(False)
            self._opts_frame.setVisible(True)
            self._build_options(self._current)
        self._action.addStretch(1)

    def _def_text(self, lemma: str) -> str:
        t = _first_def(lemma, self._ws)
        return t or "（暂无释义，可在单词详情中补充）"

    def _reveal_meaning(self) -> None:
        self._mean_frame.setVisible(True)
        word = _find(self._ws, self._current)
        if not _reveal_is_thin(word):
            self._mean_lab.setTextFormat(Qt.RichText)
            self._mean_lab.setText(_reveal_html(word or {}))
        else:
            self._mean_lab.setTextFormat(Qt.PlainText)
            self._mean_lab.setText("正在获取释义、柯林斯与例句…")
            self._fetch_reveal()
        self._links.set_lemma(self._current)
        self._links.setVisible(True)
        self._clear_action()
        self._add_action("记得 ✓", primary=True, fn=lambda: self._study_known(True))
        self._add_action("不记得", danger=True, fn=lambda: self._study_known(False))
        self._action.addStretch(1)

    def _fetch_reveal(self) -> None:
        from app.apps.english_learning.widgets.wordbook_panel import WordBookCrawlerThread

        lemma = self._current
        thread = WordBookCrawlerThread(self._ws, lemma, self)
        thread.result_ready.connect(self._on_reveal_ready)
        self._reveal_thread = thread
        thread.start()

    def _on_reveal_ready(self, lemma: str, youdao: Dict[str, Any], _local_fav: bool) -> None:
        if lemma != self._current:
            return
        payload = youdao if isinstance(youdao, dict) else {}
        word = _find(self._ws, lemma)
        if word is not None and payload:
            _merge_reveal(word, payload)
            self._after_mutate()
            if not _reveal_is_thin(word):
                payload = word
        self._mean_lab.setTextFormat(Qt.RichText)
        self._mean_lab.setText(_reveal_html(payload if payload else (word or {})))

    def _study_known(self, known: bool) -> None:
        w = _find(self._ws, self._current)
        if w:
            from app.apps.english_learning import model as elm
            if elm.review_method_for(w) == 1:
                elm.mark_review(w, known)
        self._after_mutate()
        if not known:
            self._queue.append(self._current)  # 不记得 → 重新入队
        self._next_card()

    def _grade(self, known: bool) -> None:
        w = _find(self._ws, self._current)
        if w:
            from app.apps.english_learning import model as elm
            if elm.review_method_for(w) == 1:
                elm.mark_review(w, known)
        self._after_mutate()
        if known:
            self._correct += 1
        else:
            self._wrong += 1
            self._queue.append(self._current)  # 不会 → 重新入随机队列
        self._next_card()

    def _build_options(self, lemma: str) -> None:
        correct = self._def_map.get(lemma, "") or "（暂无释义）"
        others = [d for l, d in self._def_map.items() if l != lemma and d and d != correct]
        random.shuffle(others)
        distract = others[:3]
        while len(distract) < 3:
            distract.append("（干扰项）")
        opts = [correct] + distract
        random.shuffle(opts)
        self._opts = opts
        self._correct_opt = opts.index(correct)
        for i, b in enumerate(self._opt_btns):
            b.setVisible(True)
            b.setText(opts[i])
            b.setEnabled(True)
            b.setStyleSheet(self._opt_qss())

    def _on_option(self, idx: int) -> None:
        if self._answered:
            return
        self._answered = True
        correct = (idx == self._correct_opt)
        if correct:
            self._correct += 1
        else:
            self._wrong += 1
        w = _find(self._ws, self._current)
        if w:
            from app.apps.english_learning import model as elm
            if elm.review_method_for(w) == 1:
                elm.mark_review(w, correct)
        self._after_mutate()
        for j, b in enumerate(self._opt_btns):
            if j == self._correct_opt:
                b.setStyleSheet(self._opt_qss(correct=True))
            elif j == idx:
                b.setStyleSheet(self._opt_qss(wrong=True))
            else:
                b.setStyleSheet(self._opt_qss())
            b.setEnabled(False)
        self._fb.setText("✓ 回答正确！" if correct else f"✗ 正确释义：{self._opts[self._correct_opt]}")
        self._fb.setStyleSheet(
            "font-size:" + str(FONT_BODY) + "px; color:" + ("#22c55e" if correct else "#ef4444") + ";"
        )
        self._fb.setVisible(True)
        self._clear_action()
        last = (len(self._queue) == 0)
        if last:
            self._done = self._initial
        self._add_action("完成测试 ✓" if last else "下一题 →", primary=True,
                         fn=(self._finish if last else self._next_card))
        self._action.addStretch(1)

    # ── 结束 ──

    def _finish(self) -> None:
        if self._mode == "study":
            total = self._initial
            summary = (f"学习模式结束。\n本轮共 {total} 张词卡，"
                       f"已通过艾宾浩斯记录复习进度。")
        elif self._mode == "review":
            total = self._initial
            summary = (f"复习模式结束。\n共 {total} 张，答对 {self._correct} 张，"
                       f"答错 {self._wrong} 张（错词已重新入队）。")
        else:
            total = self._initial
            summary = (f"测试模式结束。\n共 {total} 题，答对 {self._correct} 题，"
                       f"答错 {self._wrong} 题。")
        self._done_lab.setText(summary)
        self._stack.setCurrentIndex(2)

    def _after_mutate(self) -> None:
        if callable(self._on_save):
            self._on_save()

    # ── 小工具 ──

    def _clear_action(self) -> None:
        while self._action.count():
            it = self._action.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

    def _add_action(self, text: str, primary: bool = False, danger: bool = False, fn=None) -> None:
        b = QPushButton(text)
        b.setMinimumHeight(42)
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet(self._action_qss(primary, danger))
        if fn is not None:
            b.clicked.connect(fn)
        self._action.addWidget(b, 0)

    @staticmethod
    def _action_qss(primary: bool = False, danger: bool = False) -> str:
        if primary:
            return ("QPushButton { background:#2563eb; color:#fff; border:none; border-radius:8px;"
                    " padding:8px 18px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
                    "QPushButton:hover { background:#1d4ed8; }")
        if danger:
            return ("QPushButton { background:#7f1d1d; color:#fecaca; border:none; border-radius:8px;"
                    " padding:8px 18px; font-size:" + str(FONT_BODY) + "px; font-weight:700; }"
                    "QPushButton:hover { background:#991b1b; }")
        return ("QPushButton { background:#0f172a; color:#cbd5e1; border:1px solid #334155;"
                " border-radius:8px; padding:8px 18px; font-size:" + str(FONT_BODY) + "px; }"
                "QPushButton:hover { border-color:#3b82f6; }")

    @staticmethod
    def _opt_qss(correct: bool = False, wrong: bool = False) -> str:
        if correct:
            return ("QPushButton { background:#14532d; color:#bbf7d0; border:1px solid #22c55e;"
                    " border-radius:8px; padding:10px 12px; font-size:" + str(FONT_BODY) + "px; text-align:left; }")
        if wrong:
            return ("QPushButton { background:#450a0a; color:#fecaca; border:1px solid #ef4444;"
                    " border-radius:8px; padding:10px 12px; font-size:" + str(FONT_BODY) + "px; text-align:left; }")
        return ("QPushButton { background:#0f172a; color:#e2e8f0; border:1px solid #334155;"
                " border-radius:8px; padding:10px 12px; font-size:" + str(FONT_BODY) + "px; text-align:left; }"
                "QPushButton:hover { border-color:#3b82f6; }")


class StudySessionDialog(QDialog):
    """会话对话框：测试模式下禁用关闭按钮且忽略关闭事件（必须完成才能退出）。"""

    def __init__(
        self,
        ws: Dict[str, Any],
        pool: List[str],
        mode: str,
        book_name: str,
        on_save: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._mode = mode
        self.setWindowTitle(_MODE_LABELS.get(mode, "学习") + (f" · {book_name}" if book_name else ""))
        self.setMinimumSize(720, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._panel = StudySessionPanel(ws, pool, mode, book_name, on_save, self)
        self._panel.finished.connect(self.accept)
        lay.addWidget(self._panel, 1)

    def presented_lemmas(self) -> List[str]:
        """返回本次会话实际展示过的词元（去重）。供今日计划统计认识训练完成数。"""
        return list(getattr(self._panel, "_presented_lemmas", []))
        if mode == "test":
            # Goal 5：测试模式无返回按钮，必须完成测试才能退出
            self.setWindowFlag(Qt.WindowCloseButtonHint, False)
            self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

    def closeEvent(self, event) -> None:
        if self._mode == "test":
            event.ignore()  # 必须完成测试才能退出
            return
        super().closeEvent(event)
