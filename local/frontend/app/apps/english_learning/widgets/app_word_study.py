# -*- coding: utf-8 -*-
"""单词复习：按艾宾浩斯节点选择认识、造句、听写单词或听写例句。"""

from __future__ import annotations

import random
import re
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QTimer, QUrl, Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.learning_events import WORD_STUDIED, record
from app.common.typography import FONT_BODY, FONT_H3, FONT_PAGE, FONT_XS, font, label_css

_BTN_H = int(FONT_BODY * 1.6) + 8


_METHOD_NAME = {1: "认识", 2: "造句", 3: "听写单词", 4: "听写例句"}

_CONTRACTIONS = {
    "i'm": "i am", "i'll": "i will", "i've": "i have", "i'd": "i would",
    "you're": "you are", "you'll": "you will", "you've": "you have", "you'd": "you would",
    "we're": "we are", "we'll": "we will", "we've": "we have", "we'd": "we would",
    "they're": "they are", "they'll": "they will", "they've": "they have", "they'd": "they would",
    "he's": "he is", "she's": "she is", "it's": "it is", "it'll": "it will",
    "that's": "that is", "there's": "there is", "here's": "here is", "what's": "what is",
    "who's": "who is", "let's": "let us",
    "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "can't": "cannot", "won't": "will not",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "haven't": "have not", "hasn't": "has not", "hadn't": "had not",
    "wouldn't": "would not", "shouldn't": "should not", "couldn't": "could not",
    "mustn't": "must not",
}


def _study(item: Dict[str, Any]) -> Dict[str, Any]:
    data = item.get("study")
    if not isinstance(data, dict):
        data = {}
        item["study"] = data
    data.setdefault("stage", 1)
    data.setdefault("status", "todo")
    data.setdefault("written", [])
    data.setdefault("copied", [])
    data.setdefault("reject_reason", "")
    data.setdefault("method", 0)
    data.setdefault("gate", "")
    data.setdefault("dictate_target", "")
    return data


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", str(text or "").lower())


def _norm_sentence(text: str) -> str:
    raw = str(text or "").lower().replace("’", "'").replace("‘", "'")
    raw = re.sub(r"[^a-z0-9'\s]", " ", raw)
    words: List[str] = []
    for token in raw.split():
        words.extend(_CONTRACTIONS.get(token, token).split())
    return " ".join(words)


def sentences_match(typed: str, target: str) -> bool:
    """例句听写：忽略大小写和标点，并接受 it's / it is 这类缩写。"""
    left = _norm_sentence(typed)
    right = _norm_sentence(target)
    if left == right:
        return True
    fold = lambda s: re.sub(r"\s+", " ", s.replace("'s", "").replace("'", "")).strip()
    return bool(left) and fold(left) == fold(right)


def _user_sentences(word: Optional[Dict[str, Any]]) -> List[str]:
    found: List[str] = []
    for row in (word or {}).get("app_examples") or []:
        if not isinstance(row, dict):
            continue
        for sentence in row.get("sentences") or []:
            text = str(sentence).strip()
            if text and text not in found:
                found.append(text)
    return found


def _example_lines(rows: Any) -> List[str]:
    found: List[str] = []
    for ex in rows or []:
        if isinstance(ex, dict):
            text = str(ex.get("en") or "").strip()
        else:
            text = str(ex or "").strip()
        if text and text not in found:
            found.append(text)
    return found


def _attach_examples(word: Optional[Dict[str, Any]], rows: Any) -> List[str]:
    """把查到的例句写进词条。没有词条时只返回句子，不改别的字段。"""
    lines = _example_lines(rows)
    if not isinstance(word, dict) or not lines:
        return lines
    cleaned = []
    for ex in rows or []:
        if isinstance(ex, dict):
            en = str(ex.get("en") or "").strip()
            zh = str(ex.get("zh") or "").strip()
        else:
            en = str(ex or "").strip()
            zh = ""
        if en and en in lines and all(item.get("en") != en for item in cleaned):
            cleaned.append({"en": en, "zh": zh})
    meanings = word.get("meanings")
    if not isinstance(meanings, list) or not meanings or not isinstance(meanings[0], dict):
        word["meanings"] = [{"pos": "", "definition": "", "examples": cleaned}]
    else:
        meanings[0]["examples"] = cleaned
    return lines


def _examples_of(word: Optional[Dict[str, Any]]) -> List[str]:
    return [row["en"] for row in _example_pairs(word)]


def _example_pairs(word: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen = set()
    for meaning in (word or {}).get("meanings") or []:
        if not isinstance(meaning, dict):
            continue
        for ex in meaning.get("examples") or []:
            if isinstance(ex, dict):
                en = str(ex.get("en") or "").strip()
                zh = str(ex.get("zh") or "").strip()
            else:
                en = str(ex or "").strip()
                zh = ""
            key = en.lower()
            if en and key not in seen:
                seen.add(key)
                found.append({"en": en, "zh": zh})
    return found


def _gloss(word: Optional[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for meaning in (word or {}).get("meanings") or []:
        if not isinstance(meaning, dict):
            continue
        pos = str(meaning.get("pos") or "").strip()
        defin = str(meaning.get("definition") or "").strip()
        line = (pos + " " + defin).strip()
        if line:
            parts.append(line)
    return "；".join(parts[:4])


def _history_lines(word: Optional[Dict[str, Any]]) -> str:
    rows = (word or {}).get("app_examples") or []
    lines: List[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind = "摘抄" if row.get("kind") == "copied" else "自写"
        sentences = [str(s).strip() for s in (row.get("sentences") or []) if str(s).strip()]
        if sentences:
            lines.append(kind + "：" + " / ".join(sentences))
        reason = str(row.get("reason") or "").strip()
        if reason:
            lines.append("打回：" + reason)
    return "\n".join(lines)


REVIEW_QUEUE_LIMIT = 10


def _lemma_of(item: Dict[str, Any]) -> str:
    return str(item.get("lemma") or "").strip().lower()


def _blocked_review(item: Dict[str, Any], passed: set) -> bool:
    """今天已经通过，或例句已经交出去等批改的，不再进入候选池。"""
    status = str(_study(item).get("status") or "")
    if status in ("pending", "queued"):
        return True
    lemma = _lemma_of(item)
    return not lemma or lemma in passed


def _review_pool(selected: List[Dict[str, Any]], occupied: set, passed: set) -> List[str]:
    pool: List[str] = []
    for item in selected:
        if not isinstance(item, dict):
            continue
        lemma = _lemma_of(item)
        if not lemma or lemma in occupied or lemma in pool or _blocked_review(item, passed):
            continue
        pool.append(lemma)
    return pool


def top_up_review_queue(
    selected: List[Dict[str, Any]],
    queue: List[str],
    passed: set,
    limit: int = REVIEW_QUEUE_LIMIT,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """把队列补到最多 limit 个。候选池里每个词概率相同。"""
    chooser = rng or random
    kept: List[str] = []
    for lemma in queue:
        text = str(lemma or "").strip().lower()
        if text and text not in kept:
            kept.append(text)
    pool = _review_pool(selected, set(kept), passed)
    order = list(pool)
    chooser.shuffle(order)
    need = max(0, limit - len(kept))
    return kept + order[:need]


def rotate_unknown(
    selected: List[Dict[str, Any]],
    queue: List[str],
    passed: set,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """不会：队头回到候选池，再从池里等概率抽一个接到队尾。"""
    chooser = rng or random
    if not queue:
        return top_up_review_queue(selected, [], passed, rng=chooser)
    rest = _unique([str(lemma or "").strip().lower() for lemma in queue[1:]])
    pool = _review_pool(selected, set(rest), passed)
    if not pool:
        return rest
    return rest + [chooser.choice(pool)]


def _unique(lemmas: List[str]) -> List[str]:
    out: List[str] = []
    for lemma in lemmas:
        if lemma and lemma not in out:
            out.append(lemma)
    return out


def drop_head_and_fill(
    selected: List[Dict[str, Any]],
    queue: List[str],
    passed: set,
    rng: Optional[random.Random] = None,
) -> List[str]:
    """队头已经通过或交了例句，从队列拿掉，再把队列补满。"""
    rest = _unique([str(lemma or "").strip().lower() for lemma in queue[1:]])
    return top_up_review_queue(selected, rest, passed, rng=rng or random)


def _split_sentences(text: str) -> List[str]:
    found: List[str] = []
    seen = set()
    for line in str(text or "").splitlines():
        sentence = line.strip()
        key = sentence.lower()
        if sentence and key not in seen:
            seen.add(key)
            found.append(sentence)
    return found


def _remember(word: Optional[Dict[str, Any]], kind: str, sentences: List[str], reason: str = "") -> None:
    if not isinstance(word, dict):
        return
    log = word.setdefault("app_examples", [])
    if not isinstance(log, list):
        log = []
        word["app_examples"] = log
    log.append({
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "kind": kind,
        "sentences": list(sentences),
        "reason": reason,
    })


class _SentenceEdit(QTextEdit):
    def __init__(self, placeholder: str, parent: Optional[QWidget] = None, lines: int = 1) -> None:
        super().__init__(parent)
        self.setObjectName("AppWordStudyEdit")
        self.setPlaceholderText(placeholder)
        self.setFont(font(FONT_BODY))
        self.setStyleSheet(
            "#AppWordStudyEdit { background:#0b1220; color:#f8fafc; border:1px solid #334155; "
            "border-radius:8px; padding:8px; }"
        )
        self.setMinimumHeight(int(FONT_BODY * 1.6 * max(1, lines)) + 16)
        self.setAcceptRichText(False)


class AppWordStudyPage(QWidget):
    """复习页。队列最多 10 个；方法 1 只判断认识；方法 2 起写例句；方法 3、4 先听写。"""

    closed = Signal()
    _graded = Signal(object)
    _spoken = Signal(str)
    _examples_ready = Signal(int, str, object)
    _more_ready = Signal(str, object)

    def __init__(self, task: Dict[str, Any], ws: Dict[str, Any], on_save: Optional[Callable] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._task = task
        self._ws = ws
        self._on_save = on_save
        self._busy = False
        self._graded.connect(self._on_graded)
        self._spoken.connect(self._play_file)
        self._examples_ready.connect(self._on_examples)
        self._more_ready.connect(self._on_more_examples)
        self._example_gen = 0
        self._example_note = ""
        self._expanded_examples: set = set()
        self._example_hold: Dict[str, List[Dict[str, str]]] = {}
        self._more_busy = False
        self._more_lemma = ""
        self._player = None
        self._dictate_item: Optional[Dict[str, Any]] = None
        self._seconds = 0
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick_dictation)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        head = QHBoxLayout()
        back = QPushButton("← 返回")
        back.setMinimumHeight(_BTN_H)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(self._leave)
        head.addWidget(back, 0)
        title = QLabel("生词复习" if str(task.get("kind") or "") == "new_words" else "应用单词复习")
        title.setFont(font(FONT_H3))
        title.setStyleSheet(label_css(FONT_H3, "#e2e8f0", weight=800))
        head.addWidget(title, 0)
        head.addStretch(1)
        self._prog = QLabel("")
        self._prog.setFont(font(FONT_XS))
        self._prog.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        head.addWidget(self._prog, 0)
        root.addLayout(head)

        self._stack = QStackedWidget()
        self._judge = self._build_judge()
        self._dictate = self._build_dictate()
        self._copy = self._build_copy()
        self._write = self._build_write()
        self._wait = self._build_wait()
        for page in (self._judge, self._dictate, self._copy, self._write, self._wait):
            self._stack.addWidget(page)
        root.addWidget(self._stack, 1)
        self._show_current()

    def _selected(self) -> List[Dict[str, Any]]:
        rows = [item for item in (self._task.get("selected") or []) if isinstance(item, dict)]
        self._task["selected"] = rows
        return rows

    def _word(self, lemma: str) -> Optional[Dict[str, Any]]:
        return elm.find_word_by_lemma(self._ws.get("words") or [], lemma)

    def _passed_set(self) -> set:
        return {
            str(item).strip().lower()
            for item in (self._task.get("passed_today") or [])
            if str(item).strip()
        }

    def _item_for(self, lemma: str) -> Optional[Dict[str, Any]]:
        key = str(lemma or "").strip().lower()
        if not key:
            return None
        for item in self._selected():
            if _lemma_of(item) == key:
                return item
        return None

    def _ensure_queue(self) -> List[str]:
        passed = self._passed_set()
        selected = self._selected()
        kept: List[str] = []
        for lemma in self._task.get("review_queue") or []:
            text = str(lemma or "").strip().lower()
            item = self._item_for(text)
            if not text or text in kept or item is None or _blocked_review(item, passed):
                continue
            kept.append(text)
        filled = top_up_review_queue(selected, kept, passed)
        self._task["review_queue"] = filled
        return filled

    def _current(self) -> Optional[Dict[str, Any]]:
        queue = self._ensure_queue()
        if not queue:
            return None
        return self._item_for(queue[0])

    def _head_lemma(self) -> str:
        queue = self._task.get("review_queue") or []
        return str(queue[0]).strip().lower() if queue else ""

    def _save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def _leave(self) -> None:
        self._clock.stop()
        self._save()
        self.closed.emit()

    def _prepare(self, item: Dict[str, Any]) -> Dict[str, Any]:
        state = _study(item)
        word = self._word(str(item.get("lemma") or ""))
        if int(state.get("method") or 0) <= 0:
            method = elm.review_method_for(word) if isinstance(word, dict) else 0
            if method <= 0:
                method = 1 if str(self._task.get("kind") or "") == "new_words" else 2
            if method >= 4 and not _user_sentences(word):
                method = 3
                state["method_note"] = "还没有自己写过的例句，这一次改为听写单词。"
            state["method"] = method
        return state

    def _counts(self) -> tuple:
        rows = self._selected()
        pending = sum(1 for item in rows if _study(item).get("status") == "pending")
        return len(rows) - pending, pending, len(rows)

    def _show_current(self) -> None:
        self._clock.stop()
        item = self._current()
        _open_n, pending, _total = self._counts()
        queue = list(self._task.get("review_queue") or [])
        pool_n = len(_review_pool(self._selected(), set(queue), self._passed_set()))
        self._prog.setText(f"队列 {len(queue)} · 候选 {pool_n} · 待批改 {pending}")
        if item is None:
            rows = self._selected()
            if any(_study(row).get("status") == "pending" for row in rows):
                self._start_grade()
            elif any(_study(row).get("status") == "queued" for row in rows):
                self._show_wait("已经提交的例句正在批改。批改完才能制定今天的计划。", grading=False)
            else:
                self._show_wait("这批单词已经学完。", grading=False)
            return
        state = self._prepare(item)
        method = int(state.get("method") or 1)
        self._prog.setText(
            f"{_METHOD_NAME.get(method, '复习')} · 队列 {len(queue)} · 候选 {pool_n} · 待批改 {pending}"
        )
        if state.get("example_offer") and int(state.get("stage") or 1) >= 2:
            self._show_write(item)
        elif method <= 1:
            self._show_judge(item, plain=True)
        elif method >= 3 and not state.get("gate"):
            self._show_dictate(item)
        elif int(state.get("stage") or 1) >= 2:
            self._show_write(item)
        else:
            self._show_judge(item, plain=False)

    def _build_judge(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        body = QVBoxLayout(host)
        body.setContentsMargins(8, 8, 8, 8)
        body.setSpacing(12)
        self._judge_word = QLabel("")
        self._judge_word.setAlignment(Qt.AlignCenter)
        self._judge_word.setFont(font(FONT_PAGE))
        self._judge_word.setStyleSheet(label_css(FONT_PAGE, "#f8fafc", weight=800))
        self._judge_hint = QLabel("把这个单词抄三遍，再点会或不会。空格或回车分开。")
        self._judge_hint.setWordWrap(True)
        self._judge_hint.setFont(font(FONT_XS))
        self._judge_hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._word_copy = QTextEdit()
        self._word_copy.setObjectName("AppWordCopy")
        self._word_copy.setAcceptRichText(False)
        self._word_copy.setFont(font(FONT_BODY))
        self._word_copy.setPlaceholderText("空格或回车分开，多抄也行。")
        self._word_copy.setMinimumHeight(int(FONT_BODY * 1.6 * 3 + 16))
        self._word_copy.setStyleSheet(
            "#AppWordCopy { background:#0b1220; color:#f8fafc; "
            "border:1px solid #334155; border-radius:8px; padding:8px; }"
        )
        self._word_copy.textChanged.connect(self._refresh_word_gate)
        self._gloss_btn = QPushButton("显示释义")
        self._gloss_btn.setMinimumHeight(_BTN_H)
        self._gloss_btn.setCursor(Qt.PointingHandCursor)
        self._gloss_btn.setStyleSheet(el_theme.btn_ghost_qss())
        self._gloss_btn.clicked.connect(self._reveal_judge)
        self._judge_columns = QWidget()
        columns = QHBoxLayout(self._judge_columns)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)
        gloss_col = QWidget()
        gloss_lay = QVBoxLayout(gloss_col)
        gloss_lay.setContentsMargins(0, 0, 0, 0)
        gloss_lay.setSpacing(8)
        gloss_title = QLabel("释义")
        gloss_title.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        self._judge_gloss = QLabel("")
        self._judge_gloss.setWordWrap(True)
        self._judge_gloss.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._judge_gloss.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._judge_gloss.setFont(font(FONT_BODY))
        self._judge_gloss.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        gloss_lay.addWidget(gloss_title)
        gloss_lay.addWidget(self._judge_gloss)
        gloss_lay.addStretch(1)
        example_col = QWidget()
        self._judge_example_lay = QVBoxLayout(example_col)
        self._judge_example_lay.setContentsMargins(0, 0, 0, 0)
        self._judge_example_lay.setSpacing(8)
        columns.addWidget(gloss_col, 1, Qt.AlignTop)
        columns.addWidget(example_col, 1, Qt.AlignTop)
        self._judge_columns.hide()
        body.addWidget(self._judge_word)
        body.addWidget(self._judge_hint)
        body.addWidget(self._word_copy)
        body.addWidget(self._gloss_btn, 0)
        body.addWidget(self._judge_columns)
        body.addStretch(1)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 8)
        self._judge_no = QPushButton("不会")
        self._judge_yes = QPushButton("会")
        for btn in (self._judge_no, self._judge_yes):
            btn.setMinimumHeight(_BTN_H)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setEnabled(False)
        self._judge_no.setStyleSheet(el_theme.btn_ghost_qss())
        self._judge_yes.setStyleSheet(el_theme.btn_primary_qss())
        self._judge_no.clicked.connect(lambda: self._on_know(False))
        self._judge_yes.clicked.connect(lambda: self._on_know(True))
        row.addWidget(self._judge_no, 1)
        row.addWidget(self._judge_yes, 1)
        lay.addLayout(row)
        return page

    def _build_dictate(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(12)
        self._dictate_title = QLabel("听写")
        self._dictate_title.setFont(font(FONT_H3))
        self._dictate_title.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        self._dictate_hint = QLabel("")
        self._dictate_hint.setWordWrap(True)
        self._dictate_hint.setFont(font(FONT_XS))
        self._dictate_hint.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._dictate_edit = QLineEdit()
        self._dictate_edit.setFont(font(FONT_BODY))
        self._dictate_edit.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        self._dictate_edit.setStyleSheet(
            "QLineEdit { background:#0b1220; color:#f8fafc; border:1px solid #334155; "
            "border-radius:8px; padding:8px; }"
        )
        self._dictate_edit.returnPressed.connect(self._submit_dictation)
        self._dictate_count = QLabel("")
        self._dictate_count.setFont(font(FONT_BODY))
        self._dictate_count.setStyleSheet(label_css(FONT_BODY, "#fbbf24"))
        again = QPushButton("再听一次")
        again.setMinimumHeight(_BTN_H)
        again.setCursor(Qt.PointingHandCursor)
        again.setStyleSheet(el_theme.btn_ghost_qss())
        again.clicked.connect(self._replay_dictation)
        submit = QPushButton("提交")
        submit.setMinimumHeight(_BTN_H)
        submit.setCursor(Qt.PointingHandCursor)
        submit.setStyleSheet(el_theme.btn_primary_qss())
        submit.clicked.connect(self._submit_dictation)
        lay.addWidget(self._dictate_title)
        lay.addWidget(self._dictate_hint)
        lay.addWidget(self._dictate_edit)
        lay.addWidget(self._dictate_count)
        row = QHBoxLayout()
        row.addWidget(again, 1)
        row.addWidget(submit, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _build_copy(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        host = QWidget()
        self._copy_lay = QVBoxLayout(host)
        self._copy_lay.setContentsMargins(8, 8, 8, 8)
        self._copy_lay.setSpacing(8)
        self._copy_word = QLabel("")
        self._copy_word.setFont(font(FONT_H3))
        self._copy_word.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        self._copy_gloss_btn = QPushButton("显示释义")
        self._copy_gloss_btn.setMinimumHeight(_BTN_H)
        self._copy_gloss_btn.setCursor(Qt.PointingHandCursor)
        self._copy_gloss_btn.setStyleSheet(el_theme.btn_ghost_qss())
        self._copy_gloss_btn.clicked.connect(self._toggle_copy_gloss)
        self._copy_gloss = QLabel("")
        self._copy_gloss.setWordWrap(True)
        self._copy_gloss.setFont(font(FONT_BODY))
        self._copy_gloss.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._copy_gloss.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._copy_gloss.hide()
        self._copy_detail = QLabel("")
        self._copy_detail.setWordWrap(True)
        self._copy_detail.setFont(font(FONT_BODY))
        self._copy_detail.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._copy_detail.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._copy_targets: List[str] = []
        self._copy_prompt_labs: List[QLabel] = []
        self._copy_edits = []
        self._copy_lay.addWidget(self._copy_word)
        self._copy_lay.addWidget(self._copy_gloss_btn, 0)
        self._copy_lay.addWidget(self._copy_gloss)
        self._copy_lay.addWidget(self._copy_detail)
        for index in range(1, 4):
            prompt = QLabel("")
            prompt.setWordWrap(True)
            prompt.setFont(font(FONT_BODY))
            prompt.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            prompt.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
            prompt.hide()
            edit = _SentenceEdit(f"抄写例句 {index}")
            edit.hide()
            self._copy_prompt_labs.append(prompt)
            self._copy_edits.append(edit)
            self._copy_lay.addWidget(prompt)
            self._copy_lay.addWidget(edit)
        self._copy_lay.addStretch(1)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        self._copy_retry = QPushButton("重新查找例句")
        self._copy_retry.setMinimumHeight(_BTN_H)
        self._copy_retry.setCursor(Qt.PointingHandCursor)
        self._copy_retry.setStyleSheet(el_theme.btn_ghost_qss())
        self._copy_retry.clicked.connect(self._retry_examples)
        self._copy_retry.hide()
        done = QPushButton("抄完，下一个")
        done.setMinimumHeight(_BTN_H)
        done.setCursor(Qt.PointingHandCursor)
        done.setStyleSheet(el_theme.btn_primary_qss())
        done.clicked.connect(self._finish_copy)
        self._copy_done = done
        lay.addWidget(self._copy_retry)
        lay.addWidget(done)
        return page

    def _build_write(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 0)
        lay.setSpacing(8)
        self._write_word = QLabel("")
        self._write_word.setFont(font(FONT_H3))
        self._write_word.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._write_word.setStyleSheet(label_css(FONT_H3, "#f8fafc", weight=800))
        self._write_gloss = QLabel("")
        self._write_gloss.setWordWrap(True)
        self._write_gloss.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._write_gloss.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._write_gloss.setFont(font(FONT_BODY))
        self._write_gloss.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        self._write_note = QLabel("")
        self._write_note.setWordWrap(True)
        self._write_note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._write_note.setFont(font(FONT_XS))
        self._write_note.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
        lay.addWidget(self._write_word)
        lay.addWidget(self._write_gloss)
        lay.addWidget(self._write_note)
        lower = QHBoxLayout()
        lower.setContentsMargins(0, 0, 0, 0)
        lower.setSpacing(16)
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 8, 0)
        left_lay.setSpacing(8)
        copy_title = QLabel("例句抄写")
        copy_title.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        self._copy_edit = _SentenceEdit("一行一句。这些句子会留下来，当作这个词的印象例句。", lines=5)
        self_title = QLabel("自编写例句")
        self_title.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        self._self_edit = _SentenceEdit("一行一句。可以不写。", lines=5)
        left_lay.addWidget(copy_title)
        left_lay.addWidget(self._copy_edit)
        left_lay.addWidget(self_title)
        left_lay.addWidget(self._self_edit)
        left_lay.addStretch(1)
        right = QWidget()
        self._write_example_lay = QVBoxLayout(right)
        self._write_example_lay.setContentsMargins(0, 0, 8, 0)
        self._write_example_lay.setSpacing(8)
        for host in (left, right):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QScrollArea.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(host)
            area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            lower.addWidget(area, 1)
        lay.addLayout(lower, 1)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 8, 8)
        no = QPushButton("不会")
        submit = QPushButton("提交")
        for btn in (no, submit):
            btn.setMinimumHeight(_BTN_H)
            btn.setCursor(Qt.PointingHandCursor)
        no.setStyleSheet(el_theme.btn_ghost_qss())
        submit.setStyleSheet(el_theme.btn_primary_qss())
        no.clicked.connect(self._write_unknown)
        submit.clicked.connect(self._submit_written)
        row.addWidget(no, 1)
        row.addWidget(submit, 1)
        lay.addLayout(row)
        return page

    def _build_wait(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        self._wait_label = QLabel("")
        self._wait_label.setWordWrap(True)
        self._wait_label.setFont(font(FONT_BODY))
        self._wait_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._wait_label.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
        lay.addWidget(self._wait_label)
        lay.addStretch(1)
        return page

    def _show_wait(self, text: str, grading: bool) -> None:
        self._busy = grading
        self._wait_label.setText(text)
        self._stack.setCurrentWidget(self._wait)

    def _show_judge(self, item: Dict[str, Any], plain: bool = False) -> None:
        self._judge_plain = plain
        self._example_note = ""
        self._judge_word.setText(str(item.get("lemma") or ""))
        if plain:
            self._judge_hint.setText("把这个单词抄三遍，再点会或不会。不会就先放回去，一会儿再随机遇到。")
        else:
            self._judge_hint.setText("把这个单词抄三遍。会了就去写例句。不会就先放回候选池，一会儿再随机遇到。")
        self._word_copy.blockSignals(True)
        self._word_copy.clear()
        self._word_copy.blockSignals(False)
        self._judge_columns.hide()
        self._gloss_btn.show()
        self._gloss_btn.setText("显示释义")
        self._refresh_word_gate()
        self._stack.setCurrentWidget(self._judge)
        QTimer.singleShot(0, self._word_copy.setFocus)

    def _show_dictate(self, item: Dict[str, Any]) -> None:
        state = self._prepare(item)
        word = self._word(str(item.get("lemma") or ""))
        method = int(state.get("method") or 3)
        if method >= 4:
            choices = _user_sentences(word)
            target = random.choice(choices) if choices else ""
            if not target:
                state["method"] = 3
                method = 3
        else:
            target = str(item.get("lemma") or "")
        state["dictate_target"] = target
        self._dictate_item = item
        self._dictate_edit.clear()
        note = str(state.get("method_note") or "").strip()
        if method >= 4:
            self._dictate_title.setText("听写例句")
            self._dictate_hint.setText((note + "\n" if note else "") + "听一句你以前写过的例句，然后写下来。不限时间，提交后核对。")
            self._dictate_count.setText("")
            self._seconds = 0
        else:
            self._dictate_title.setText("听写单词")
            self._dictate_hint.setText((note + "\n" if note else "") + "听这个单词，在 5 秒内写下来。时间到会自动提交。")
            self._seconds = 0
            self._dictate_count.setText("正在播放")
        self._stack.setCurrentWidget(self._dictate)
        self._dictate_edit.setFocus()
        self._replay_dictation()

    def _replay_dictation(self) -> None:
        item = self._dictate_item
        if item is None:
            return
        target = str(_study(item).get("dictate_target") or "")
        if target:
            threading.Thread(target=self._prepare_audio, args=(target,), daemon=True).start()

    def _prepare_audio(self, text: str) -> None:
        try:
            from app.apps.english_learning.tts_service import generate_tts

            rel = generate_tts(text) or ""
        except Exception:
            rel = ""
        self._spoken.emit(rel)

    def _play_file(self, rel: str) -> None:
        if self._stack.currentWidget() is not self._dictate:
            return
        if not rel:
            self._dictate_hint.setText(self._dictate_hint.text() + "\n这一次没有播放出来，可以点「再听一次」。")
            self._arm_dictation_clock()
            return
        try:
            from PySide2.QtMultimedia import QMediaContent, QMediaPlayer

            from app.common.data_paths import resolve_media_path

            path = resolve_media_path(rel)
            if self._player is None:
                self._player = QMediaPlayer(self)
            self._player.setMedia(QMediaContent(QUrl.fromLocalFile(path)))
            self._player.play()
            self._arm_dictation_clock()
        except Exception:
            self._dictate_hint.setText(self._dictate_hint.text() + "\n这一次没有播放出来，可以点「再听一次」。")
            self._arm_dictation_clock()

    def _arm_dictation_clock(self) -> None:
        item = self._dictate_item
        if item is None or self._stack.currentWidget() is not self._dictate:
            return
        state = _study(item)
        if int(state.get("method") or 0) >= 4 or state.get("gate") or self._clock.isActive():
            return
        if self._seconds > 0:
            return
        self._seconds = 5
        self._dictate_count.setText("5 秒后自动提交")
        self._clock.start()

    def _tick_dictation(self) -> None:
        if self._seconds <= 0:
            self._clock.stop()
            return
        self._seconds -= 1
        if self._seconds <= 0:
            self._clock.stop()
            self._dictate_count.setText("正在提交")
            self._submit_dictation()
            return
        self._dictate_count.setText(f"{self._seconds} 秒后自动提交")

    def _submit_dictation(self) -> None:
        self._clock.stop()
        item = self._dictate_item
        if item is None or self._current() is not item:
            return
        state = _study(item)
        if state.get("gate"):
            return
        typed = self._dictate_edit.text().strip()
        target = str(state.get("dictate_target") or "")
        method = int(state.get("method") or 3)
        ok = _letters(typed) == _letters(target) if method < 4 else sentences_match(typed, target)
        state["gate"] = "pass" if ok else "fail"
        self._save()
        if ok:
            state["stage"] = 2
            state["status"] = "todo"
            state["example_offer"] = ""
            self._show_write(item)
            return
        self._rotate_miss(item)

    def _refresh_word_gate(self) -> None:
        from app.apps.english_learning.widgets.wordbook_panel import study_copies_ready

        ok, _msg = study_copies_ready(self._word_copy.toPlainText(), self._judge_word.text())
        self._judge_yes.setEnabled(ok)
        self._judge_no.setEnabled(ok)

    def _reveal_judge(self) -> None:
        item = self._current()
        if item is None:
            return
        lemma = _lemma_of(item)
        word = self._word(lemma)
        self._judge_gloss.setText(_gloss(word) or "还没有释义。")
        self._gloss_btn.hide()
        self._judge_columns.show()
        self._load_example_column(item, self._judge_example_lay)

    def _pairs_for(self, lemma: str) -> List[Dict[str, str]]:
        pairs = _example_pairs(self._word(lemma))
        if pairs:
            return pairs
        return list(self._example_hold.get(lemma) or [])

    def _load_example_column(self, item: Dict[str, Any], layout: QVBoxLayout) -> None:
        lemma = _lemma_of(item)
        if self._pairs_for(lemma):
            self._paint_examples(layout, lemma, loading=False)
            return
        self._example_note = ""
        self._paint_examples(layout, lemma, loading=True)
        self._ensure_examples(item, lambda lines, error, key=lemma: self._deliver_examples(key, lines, error))

    def _deliver_examples(self, lemma: str, lines: List[str], error: str) -> None:
        if self._head_lemma() != lemma:
            return
        if error and not lines:
            self._example_note = error
        self._paint_visible_examples(lemma)

    def _paint_visible_examples(self, lemma: str) -> None:
        if self._head_lemma() != lemma:
            return
        if self._stack.currentWidget() is self._judge and self._judge_columns.isVisible():
            self._paint_examples(self._judge_example_lay, lemma, loading=False)
        if self._stack.currentWidget() is self._write:
            self._paint_examples(self._write_example_lay, lemma, loading=False)

    def _paint_examples(self, layout: QVBoxLayout, lemma: str, loading: bool) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        title = QLabel("例句")
        title.setStyleSheet(label_css(FONT_BODY, "#93c5fd", weight=700))
        layout.addWidget(title)
        pairs = self._pairs_for(lemma)
        if loading and not pairs:
            tip = QLabel("正在查找例句…")
            tip.setWordWrap(True)
            tip.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
            layout.addWidget(tip)
            layout.addStretch(1)
            return
        expanded = lemma in self._expanded_examples
        shown = pairs if expanded else pairs[:3]
        if not shown:
            tip = QLabel(self._example_note or "（未从有道获取到例句）")
            tip.setWordWrap(True)
            tip.setStyleSheet(label_css(FONT_XS, "#64748b"))
            layout.addWidget(tip)
        for row in shown:
            en = QLabel(row["en"])
            en.setWordWrap(True)
            en.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            en.setTextInteractionFlags(Qt.TextSelectableByMouse)
            en.setFont(font(FONT_BODY))
            en.setStyleSheet(label_css(FONT_BODY, "#e2e8f0"))
            layout.addWidget(en)
            zh = str(row.get("zh") or "").strip()
            if zh:
                zh_lab = QLabel(zh)
                zh_lab.setWordWrap(True)
                zh_lab.setAlignment(Qt.AlignLeft | Qt.AlignTop)
                zh_lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
                zh_lab.setFont(font(FONT_XS))
                zh_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
                layout.addWidget(zh_lab)
        if not expanded:
            busy = self._more_busy and self._more_lemma == lemma
            more = QPushButton("正在获取例句…" if busy else "显示更多例句")
            more.setEnabled(not self._more_busy)
            more.setMinimumHeight(_BTN_H)
            more.setCursor(Qt.PointingHandCursor)
            more.setStyleSheet(el_theme.btn_ghost_qss())
            more.clicked.connect(lambda _checked=False, key=lemma: self._load_more(key))
            layout.addWidget(more)
        note = self._example_note.strip()
        if note and shown:
            note_lab = QLabel(note)
            note_lab.setWordWrap(True)
            note_lab.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
            layout.addWidget(note_lab)
        layout.addStretch(1)

    def _load_more(self, lemma: str) -> None:
        if self._more_busy or self._head_lemma() != lemma:
            return
        pairs = self._pairs_for(lemma)
        if len(pairs) > 3 and lemma not in self._expanded_examples:
            self._expanded_examples.add(lemma)
            self._example_note = ""
            self._paint_visible_examples(lemma)
            return
        self._more_busy = True
        self._more_lemma = lemma
        self._example_note = ""
        self._paint_visible_examples(lemma)

        def _run() -> None:
            from app.apps.english_learning.vocab_crawler import fetch_more_examples

            try:
                rows = fetch_more_examples(lemma, limit=12)
            except Exception:
                rows = []
            self._more_ready.emit(lemma, rows)

        threading.Thread(target=_run, daemon=True).start()

    def _on_more_examples(self, lemma: str, rows: object) -> None:
        self._more_busy = False
        fresh = [item for item in (rows or []) if isinstance(item, dict) and str(item.get("en") or "").strip()]
        if not fresh:
            if self._head_lemma() == lemma:
                self._example_note = "这次没有取到更多例句。"
                self._paint_visible_examples(lemma)
            return
        self._store_examples(lemma, fresh)
        self._expanded_examples.add(lemma)
        if self._head_lemma() != lemma:
            return
        self._example_note = ""
        self._paint_visible_examples(lemma)

    def _store_examples(self, lemma: str, rows: List[Dict[str, Any]]) -> None:
        merged: List[Dict[str, str]] = []
        seen = set()
        for item in list(self._pairs_for(lemma)) + list(rows or []):
            if isinstance(item, dict):
                en = str(item.get("en") or "").strip()
                zh = str(item.get("zh") or "").strip()
            else:
                en = str(item or "").strip()
                zh = ""
            key = en.lower()
            if not en or key in seen:
                continue
            seen.add(key)
            merged.append({"en": en, "zh": zh})
            if len(merged) >= 12:
                break
        word = self._word(lemma)
        if isinstance(word, dict):
            _attach_examples(word, merged)
            self._save()
            return
        self._example_hold[lemma] = merged

    def _rotate_miss(self, item: Dict[str, Any]) -> None:
        state = _study(item)
        state["stage"] = 1
        state["status"] = "todo"
        state["gate"] = ""
        state["example_offer"] = ""
        lemma = _lemma_of(item)
        queue = [str(text or "").strip().lower() for text in (self._task.get("review_queue") or [])]
        if not queue or queue[0] != lemma:
            queue = [lemma] + [text for text in queue if text != lemma]
        self._task["review_queue"] = rotate_unknown(self._selected(), queue, self._passed_set())
        self._save()
        self._show_current()

    def _pass_head(self, item: Dict[str, Any]) -> None:
        lemma = _lemma_of(item)
        word = self._word(lemma)
        if isinstance(word, dict):
            elm.mark_review(word, True)
        bucket = self._task.setdefault("passed_today", [])
        if lemma and lemma not in bucket:
            bucket.append(lemma)
        ft = elm.fav_type_of(word) if isinstance(word, dict) else ""
        if not ft:
            ft = "yellow" if str(self._task.get("kind") or "") == "new_words" else "red"
        record(WORD_STUDIED, ref_id=lemma, meta={"fav_type": ft})
        rows = self._selected()
        if item in rows:
            rows.remove(item)
        queue = [str(text or "").strip().lower() for text in (self._task.get("review_queue") or [])]
        if not queue or queue[0] != lemma:
            queue = [lemma] + [text for text in queue if text != lemma]
        self._task["review_queue"] = drop_head_and_fill(self._selected(), queue, self._passed_set())
        self._save()
        self._show_current()

    def _retire_head(self, item: Dict[str, Any]) -> None:
        lemma = _lemma_of(item)
        queue = [str(text or "").strip().lower() for text in (self._task.get("review_queue") or [])]
        if not queue or queue[0] != lemma:
            queue = [lemma] + [text for text in queue if text != lemma]
        self._task["review_queue"] = drop_head_and_fill(self._selected(), queue, self._passed_set())

    def _keep_impressions(self, word: Optional[Dict[str, Any]], sentences: List[str]) -> None:
        if not isinstance(word, dict) or not sentences:
            return
        table = self._ws.setdefault("sentences_v2", [])
        if not isinstance(table, list):
            table = []
            self._ws["sentences_v2"] = table
        have = {
            str(row.get("en") or "").strip().lower()
            for row in elm.get_starred_examples(word, table)
            if isinstance(row, dict)
        }
        lemma = str(word.get("lemma") or "")
        for sentence in sentences:
            if sentence.lower() in have:
                continue
            elm.add_starred_example(word, table, sentence, "", dependency=lemma)
            have.add(sentence.lower())
        _remember(word, "copied", sentences)

    def _ensure_examples(self, item: Dict[str, Any], done: Callable[[List[str], str], None]) -> None:
        lemma = _lemma_of(item)
        if self._pairs_for(lemma):
            done([row["en"] for row in self._pairs_for(lemma)], "")
            return
        self._example_gen += 1
        gen = self._example_gen
        self._example_wait = (gen, lemma, done)
        threading.Thread(target=self._fetch_examples, args=(gen, lemma), daemon=True).start()

    def _fetch_examples(self, gen: int, lemma: str) -> None:
        try:
            from app.apps.english_learning.unified_lookup import _fetch_youdao_word

            data = _fetch_youdao_word(lemma)
        except Exception as exc:  # noqa: BLE001
            data = {"error": str(exc), "examples": []}
        self._examples_ready.emit(gen, lemma, data)

    def _on_examples(self, gen: int, lemma: str, data: object) -> None:
        waiting = getattr(self, "_example_wait", None)
        if not waiting or waiting[0] != gen or waiting[1] != lemma:
            return
        done = waiting[2]
        self._example_wait = None
        payload = data if isinstance(data, dict) else {}
        error = str(payload.get("error") or "").strip()
        lines: List[str] = []
        if not error:
            self._store_examples(lemma, payload.get("examples") or [])
            lines = [row["en"] for row in self._pairs_for(lemma)]
            if not lines:
                error = "这次没有取到例句。"
        done(lines, error)

    def _show_copy(self, item: Dict[str, Any]) -> None:
        self._copy_item_lemma = str(item.get("lemma") or "")
        self._copy_word.setText(self._copy_item_lemma)
        self._copy_gloss.hide()
        self._copy_gloss_btn.setText("显示释义")
        self._copy_detail.setText("正在查找例句…")
        self._copy_targets = []
        for prompt, edit in zip(self._copy_prompt_labs, self._copy_edits):
            prompt.hide()
            edit.hide()
            edit.clear()
        self._copy_retry.hide()
        self._copy_done.hide()
        self._stack.setCurrentWidget(self._copy)
        self._ensure_examples(item, self._fill_copy_examples)

    def _fill_copy_examples(self, lines: List[str], error: str) -> None:
        item = self._current()
        if item is None or str(item.get("lemma") or "") != getattr(self, "_copy_item_lemma", ""):
            return
        if self._stack.currentWidget() is not self._copy:
            return
        targets = [line for line in lines if line][:3]
        self._copy_targets = targets
        if not targets:
            self._copy_detail.setText(error or "这次没有取到例句。先查到例句，再抄。")
            self._copy_retry.show()
            self._copy_done.hide()
            return
        self._copy_detail.setText("把下面查到的例句抄下来。")
        self._copy_retry.hide()
        self._copy_done.show()
        for index, (prompt, edit) in enumerate(zip(self._copy_prompt_labs, self._copy_edits)):
            if index >= len(targets):
                prompt.hide()
                edit.hide()
                continue
            prompt.setText(targets[index])
            prompt.show()
            edit.clear()
            edit.show()

    def _retry_examples(self) -> None:
        item = self._current()
        if item is not None:
            self._show_copy(item)

    def _toggle_copy_gloss(self) -> None:
        if self._copy_gloss.isVisible():
            self._copy_gloss.hide()
            self._copy_gloss_btn.setText("显示释义")
            return
        item = self._current()
        word = self._word(str(item.get("lemma") or "")) if item is not None else None
        self._copy_gloss.setText(_gloss(word) or "还没有释义。")
        self._copy_gloss.show()
        self._copy_gloss_btn.setText("收起释义")

    def _show_write(self, item: Dict[str, Any]) -> None:
        lemma = _lemma_of(item)
        word = self._word(lemma)
        state = _study(item)
        self._example_note = ""
        self._write_word.setText(str(item.get("lemma") or ""))
        self._write_gloss.setText(_gloss(word) or "还没有释义。")
        reason = str(state.get("reject_reason") or "").strip()
        optional = state.get("example_offer") == "unknown"
        if optional:
            note = ["可以抄几句想记住的例句，也可以先不写。写了自己的句子才会送去批改。"]
            self._copy_edit.setPlaceholderText("一行一句。想记住的可以抄在这里，也可以留空。")
            self._self_edit.setPlaceholderText("一行一句。可以不写。")
        else:
            note = ["抄写至少一句。自己不写的话，这个词直接算复习通过。"]
            self._copy_edit.setPlaceholderText("一行一句。这些句子会留下来，当作这个词的印象例句。")
            self._self_edit.setPlaceholderText("一行一句。不写的话，这个词直接算复习通过。")
        if reason:
            note.insert(0, "上次被打回：" + reason)
        self._write_note.setText("\n".join(note))
        self._write_note.setStyleSheet(label_css(FONT_XS, "#fbbf24" if reason else "#94a3b8"))
        copied = [str(s) for s in (state.get("copied") or []) if str(s).strip()]
        written = [str(s) for s in (state.get("written") or []) if str(s).strip()]
        self._copy_edit.setPlainText("\n".join(copied))
        self._self_edit.setPlainText("\n".join(written))
        self._stack.setCurrentWidget(self._write)
        self._load_example_column(item, self._write_example_lay)

    def _on_know(self, known: bool) -> None:
        if self._busy:
            return
        item = self._current()
        if item is None:
            return
        state = self._prepare(item)
        if not self._judge_yes.isEnabled():
            return
        if known and int(state.get("method") or 1) <= 1:
            self._pass_head(item)
            return
        state["stage"] = 2
        state["status"] = "todo"
        state["example_offer"] = "" if known else "unknown"
        self._save()
        self._show_write(item)

    def _write_unknown(self) -> None:
        item = self._current()
        if item is None or self._busy:
            return
        self._rotate_miss(item)

    def _submit_written(self) -> None:
        item = self._current()
        if item is None or self._busy:
            return
        copied = _split_sentences(self._copy_edit.toPlainText())
        written = _split_sentences(self._self_edit.toPlainText())
        state = _study(item)
        optional = state.get("example_offer") == "unknown"
        if not copied and not optional:
            self._write_note.setText("至少抄一句你想记住的例句。一行一句。")
            self._write_note.setStyleSheet(label_css(FONT_XS, "#fbbf24"))
            return
        lemma = _lemma_of(item)
        word = self._word(lemma)
        state["example_offer"] = ""
        state["copied"] = copied
        if copied:
            self._keep_impressions(word, copied)
        if written:
            state["written"] = written
            state["stage"] = 2
            state["status"] = "pending"
            state["reject_reason"] = ""
            _remember(word, "written", written)
            self._retire_head(item)
            self._save()
            self._show_current()
            return
        state["written"] = []
        state["reject_reason"] = ""
        if optional:
            self._rotate_miss(item)
            return
        state["status"] = "done"
        self._pass_head(item)

    def _finish_copy(self) -> None:
        item = self._current()
        if item is None:
            return
        targets = list(self._copy_targets)
        if not targets:
            self._copy_detail.setText("还没有例句。先查到，再抄。")
            return
        sentences = [edit.toPlainText().strip() for edit in self._copy_edits[: len(targets)]]
        if any(not sentences_match(typed, target) for typed, target in zip(sentences, targets)):
            self._copy_detail.setText("要按查到的例句抄。大小写和标点可以不同。")
            return
        state = _study(item)
        state["copied"] = sentences
        state["stage"] = 1
        state["status"] = "todo"
        _remember(self._word(str(item.get("lemma") or "")), "copied", sentences)
        rows = self._selected()
        if item in rows:
            rows.remove(item)
            rows.append(item)
        self._save()
        self._show_current()

    def _start_grade(self) -> None:
        pending = [item for item in self._selected() if _study(item).get("status") == "pending"]
        if not pending or self._busy:
            if not pending:
                self._show_wait("这批单词已经学完。", grading=False)
            return
        self._show_wait(f"正在批改 {len(pending)} 个单词的例句…", grading=True)
        payload = []
        for item in pending:
            lemma = str(item.get("lemma") or "")
            word = self._word(lemma)
            payload.append({
                "lemma": lemma,
                "gloss": _gloss(word),
                "sentences": list(_study(item).get("written") or []),
            })
        threading.Thread(target=self._run_grade, args=(payload,), daemon=True).start()

    def _run_grade(self, payload: List[Dict[str, Any]]) -> None:
        try:
            from app.apps.english_learning.ai_analyzer import grade_app_examples

            result = grade_app_examples(payload)
        except Exception as exc:  # noqa: BLE001
            result = {"error": str(exc)}
        self._graded.emit(result)

    def _on_graded(self, result: object) -> None:
        self._busy = False
        if isinstance(result, dict) and result.get("error"):
            self._show_wait("批改失败：" + str(result.get("error")) + "\n返回后可以再进学习模式继续。", grading=False)
            return
        verdicts = {
            str(item.get("lemma") or "").strip().lower(): item
            for item in (result or [])
            if isinstance(item, dict)
        }
        passed = 0
        rejected = 0
        kept: List[Dict[str, Any]] = []
        for item in self._selected():
            state = _study(item)
            if state.get("status") != "pending":
                kept.append(item)
                continue
            lemma = str(item.get("lemma") or "").strip().lower()
            verdict = verdicts.get(lemma) or {}
            word = self._word(lemma)
            if verdict.get("ok"):
                passed += 1
                self._task.setdefault("passed_today", [])
                if lemma not in self._task["passed_today"]:
                    self._task["passed_today"].append(lemma)
                if isinstance(word, dict):
                    elm.mark_review(word, True)
                    history = word.get("app_examples") or []
                    if history and isinstance(history[-1], dict):
                        history[-1]["reason"] = ""
                ft = elm.fav_type_of(word) if isinstance(word, dict) else "red"
                record(WORD_STUDIED, ref_id=lemma, meta={"fav_type": ft or "red"})
                continue
            rejected += 1
            reason = str(verdict.get("reason") or "").strip() or "例句没有达到要求，请再写。"
            state["status"] = "rejected"
            state["stage"] = 2
            state["reject_reason"] = reason
            if isinstance(word, dict):
                history = word.get("app_examples") or []
                if history and isinstance(history[-1], dict) and history[-1].get("kind") == "written":
                    history[-1]["reason"] = reason
            kept.append(item)
        self._task["selected"] = kept
        self._save()
        if kept:
            self._show_current()
            self._prog.setText(f"通过 {passed} · 打回 {rejected}")
            return
        self._show_wait(f"这批已学完。通过 {passed} 个，打回 {rejected} 个。", grading=False)
