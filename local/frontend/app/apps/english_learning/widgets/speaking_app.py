# -*- coding: utf-8 -*-
"""口语应用：应用内部三 Tab —— 首页 / 用法详情 / 测试。

对应需求「八、口语练习」：
- 首页：口语场景大标题 + 场景卡片集群（一级节点入口，内容=二级场景）
        + 口语单词库/句子库/知识库/题库入口 + 自由文本区（可插入卡片）。
- 用法详情（文集）：左侧一级→二级树，右侧节点编辑器（无框文本区 + 可插入
        单词/句子/知识卡/口语题卡 inline-block）。规范：一级节点不创建题目，
        口语题卡只在二级节点里创建。
- 测试：三种模式（收录题目练习 / 雅思标准流程 / 盲题测试），含 4 类题型说明。
        （测试引擎 AI/录音/TTS 接入为本轮之后的「下一轮」工作；此处先搭好
          数据模型与可验证的 UI 框架。）

注：口语「主页」指口语**应用内部**的首页 Tab，不是英语系统总首页。
"""

from __future__ import annotations

import re
import urllib.request
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QThread, QTimer, QSettings, Signal
from PySide2.QtGui import QColor

from app.apps.english_learning.bank_merge import merge_speaking_collections
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from PySide2.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.block_flow import BlockFlowEditor
from app.apps.english_learning.widgets.cards import (
    CardBlock,
    KnowledgeCardWidget,
    SentenceCardWidget,
    WordCardWidget,
)
from app.apps.english_learning.widgets.writing_app import NodeEditor, ElideListWidget
from app.apps.english_learning.widgets.speaking_practice import SpeakingPracticePanel
from app.apps.english_learning.config import is_llm_ready
from app.apps.english_learning.widgets.speaking_blind_test import BlindTestDialog
from app.apps.english_learning.widgets.speaking_ielts import IELTSExamDialog


# ── 样式（与 WritingApp 一致的深蓝精致风）──────────────────────────────────────
_CSS_BORDERLESS = (
    "QTextEdit { background:transparent; color:#e2e8f0; border:none; "
    "padding:10px 6px; font-size:" + str(FONT_BODY) + "px; line-height:1.6; }"
)
_CSS_FIELD = (
    "QTextEdit, QLineEdit, QComboBox { background:#0f172a; color:#e2e8f0; "
    "border:1px solid #334155; border-radius:8px; padding:7px 9px; font-size:" + str(FONT_XS) + "px; }"
)
_BTN = (
    "QPushButton { background:#2563eb; color:#ffffff; border:none; border-radius:6px; "
    "padding:8px 16px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#1d4ed8; }"
    "QPushButton:disabled { background:#334155; color:#94a3b8; }"
)
_BTN_GHOST = (
    "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #475569; "
    "border-radius:6px; padding:8px 16px; font-size:" + str(FONT_XS) + "px; }"
    "QPushButton:hover { border-color:#3b82f6; }"
)
_BTN_INSERT = (
    "QPushButton { background:#0ea5e9; color:#ffffff; border:none; border-radius:6px; "
    "padding:7px 13px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
    "QPushButton:hover { background:#0284c7; }"
)
_CSS_CARD = (
    "QFrame#_TopCard { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
    "QFrame#_TopCard:hover { border-color:#3b82f6; }"
)
_CSS_SECTION = "QLabel { color:#f1f5f9; font-size:" + str(FONT_H3) + "px; font-weight:800; }"


def _tree_css() -> str:
    """左侧两栏列表的统一样式（对齐短语库的 QListWidget 风格）。"""
    return (
        "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
        "border-radius:8px; font-size:" + str(FONT_BODY) + "px; padding:4px; }"
        "QListWidget::item { padding:4px 6px; border-radius:6px; min-height:30px; }"
        "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
        "QListWidget::item:hover { background:#1e293b; }"
    )

# 口语文档可插入的块类型（含口语题卡）
SPOKEN_CARD_TYPES = [
    ("单词卡", "word_card"),
    ("句子卡", "sentence_card"),
    ("知识卡", "knowledge_card"),
]


def _ensure_speaking(ws: Dict[str, Any]) -> Dict[str, Any]:
    return elm._ensure_speaking(ws)


# ── 口语默认题库（IELTS 口语真题滚动更新站）──────────────────────────────────
_SPEAKING_BANK_URL = "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/"
_DEFAULT_MARK = " (Default)"   # 二级标题后缀，标识默认题库新增

# 口语热度四级：must 必考(灰) / hot 热点(橙) / keep 保留(蓝) / normal 普通(暗)
_HEAT_STYLE = {
    "must":   {"color": "#9ca3af", "label": "必考"},
    "hot":    {"color": "#f97316", "label": "热点"},
    "keep":   {"color": "#38bdf8", "label": "保留"},
    "normal": {"color": "#475569", "label": ""},
}
_BANK_TOPS = ("必考题", "Part 1", "人物类", "事物类", "事件类", "地点类")
_BANK_CATS = ("人物类", "事物类", "事件类", "地点类")  # Part 2&3 的四个子类，直接作为一级场景


def _clean_text(s: str) -> str:
    s = _html_unescape(s).strip()
    s = re.sub(r"^\d+[.、]\s*", "", s)                 # 去序号 "1. "
    s = re.sub(r"\(\s*[\d.]+\s*\)\s*$", "", s)         # 去尾部日期 "(5.22)"
    return s.strip()


def _html_unescape(s: str) -> str:
    from html import unescape
    return unescape(s)


class _BankHTMLParser(HTMLParser):
    """解析口语题库存页：
    - h2(新题/保留题/必考题) → 热度；h3(Part 1 / Part 2&3) + h4(人物/事物/事件/地点) → 一级分类
    - 顶层 <details class="topic-card"> = 一个话题（summary 标题 + p/li 条目）
    - Part 2：Describe 题干才是题目本体；"You should say" 及其 li 提示点归入该题 hints
    - Part 3：每个 li 是一道独立追问
    - 【Part 2】/【Part 3】分节标记只作结构信息，不产生题目
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.h2 = self.h3 = self.h4 = ""
        self.topics: List[Dict[str, Any]] = []
        self._htag: Optional[str] = None
        self._hbuf: List[str] = []
        self._cards: List[Dict[str, Any]] = []
        self._capture: Optional[str] = None   # summary / item / subheading
        self._item_tag = ""                    # 当前条目来自 p 还是 li
        self._buf: List[str] = []

    # -- 事件 -----------------------------------------------------------
    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in ("h2", "h3", "h4"):
            self._htag, self._hbuf = tag, []
            return
        if tag == "details":
            # 只有 topic-card 才是话题；nav-group/nav-subgroup 是顶部目录，直接忽略
            if "topic-card" in dict(attrs).get("class", ""):
                self._cards.append({"summary": "", "items": [], "cur_part": ""})
            return
        if not self._cards:
            return
        if tag == "summary":
            self._capture, self._buf = "summary", []
        elif tag in ("p", "li"):
            self._capture, self._buf, self._item_tag = "item", [], tag
        elif tag == "div" and "topic-subheading" in dict(attrs).get("class", ""):
            self._capture, self._buf = "subheading", []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("h2", "h3", "h4") and self._htag == tag:
            text = _clean_text("".join(self._hbuf))
            setattr(self, tag, text)
            if tag == "h2":
                self.h3 = self.h4 = ""
            elif tag == "h3":
                self.h4 = ""
            self._htag = None
        elif tag == "summary" and self._capture == "summary":
            self._cards[-1]["summary"] = _clean_text("".join(self._buf))
            self._capture = None
        elif tag in ("p", "li") and self._capture == "item":
            t = _clean_text("".join(self._buf))
            if t and not t.startswith("<!--") and "小问待补充" not in t:
                card = self._cards[-1]
                card["items"].append({"text": t, "tag": tag, "part": card["cur_part"]})
            self._capture = None
        elif tag == "div" and self._capture == "subheading":
            t = _clean_text("".join(self._buf))
            if t:
                self._cards[-1]["cur_part"] = t
            self._capture = None
        elif tag == "details" and self._cards:
            card = self._cards.pop()
            if self._cards:
                parent = self._cards[-1]
                if card["summary"]:
                    parent["items"].append(
                        {"text": card["summary"], "tag": "p", "part": card["cur_part"]})
                parent["items"].extend(card["items"])
            else:
                self._emit(card)

    def handle_data(self, data: str) -> None:
        if self._htag:
            self._hbuf.append(data)
        elif self._capture:
            self._buf.append(data)

    # -- 题目构建 ---------------------------------------------------------
    @staticmethod
    def _build_questions(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """items → questions。每题 {"text", "part", "hints"}：
        part: "part2" / "part3" / ""（Part 1 与必考为空）"""
        questions: List[Dict[str, Any]] = []
        for it in items:
            text, part = it["text"], it["part"]
            if part == "Part 2":
                if it["tag"] == "p":
                    if text.lower().rstrip(":") == "you should say":
                        continue
                    questions.append({"text": text, "part": "part2", "hints": []})
                else:  # li → 上一道 Part 2 题的提示点
                    if questions and questions[-1].get("part") == "part2":
                        questions[-1]["hints"].append(text)
                    else:
                        questions.append({"text": text, "part": "part2", "hints": []})
            elif part == "Part 3":
                questions.append({"text": text, "part": "part3", "hints": []})
            else:
                questions.append({"text": text, "part": "", "hints": []})
        return questions

    # -- 归类 -----------------------------------------------------------
    def _emit(self, card: Dict[str, Any]) -> None:
        title = card["summary"]
        if not title:
            return
        questions = self._build_questions(card["items"])
        if "必考" in self.h2:
            # 必考区源站索引编号混乱（1,2,4,3,7,15,4…），句子型卡片（如
            # "Please describe your hometown a little."）也是独立话题，逐卡建话题
            top, heat = "必考题", "must"
        elif "Part 1" in self.h3:
            top = "Part 1"
            heat = "hot" if "新题" in self.h2 else "keep"
        else:
            # Part 2&3：人物/事物/事件/地点四类直接作为一级场景
            top = self.h4 if self.h4 in _BANK_CATS else "其他主题"
            heat = "hot" if "新题" in self.h2 else "keep"
        self.topics.append({"top": top, "heat": heat,
                            "title": title, "questions": questions})


def _parse_speaking_html(html: str) -> List[Dict[str, Any]]:
    """把题库存页解析为话题列表：
    {"top": 必考题/Part 1/人物类/事物类/事件类/地点类, "heat": must/hot/keep,
     "title", "questions": [{"text", "part", "hints"}]}"""
    parser = _BankHTMLParser()
    parser.feed(html)
    return parser.topics


class _SpeakingFetchThread(QThread):
    """后台抓取口语题库页面，避免阻塞 UI。"""
    ok = Signal(list)
    fail = Signal(str)

    def run(self) -> None:
        try:
            req = urllib.request.Request(
                _SPEAKING_BANK_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                html = resp.read().decode("utf-8")
            self.ok.emit(_parse_speaking_html(html))
        except Exception as e:  # noqa: BLE001
            self.fail.emit(str(e))


# ─────────────────────────────────────────────────────────────────────────────
# 题目卡片区（左侧）：展示/编辑当前二级场景的口语小问，与右侧文本区不互动
# ─────────────────────────────────────────────────────────────────────────────
def _widget_alive(widget) -> bool:
    """控件的 C++ 对象还在。deleteLater 之后 Python 引用还在，但不能再改样式。"""
    if widget is None:
        return False
    try:
        import shiboken2
        return bool(shiboken2.isValid(widget))
    except Exception:
        return True


class ClickableFrame(QFrame):
    """可点击的卡片容器：鼠标抬起时发出 clicked。"""
    clicked = Signal()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        self.clicked.emit()
        super().mouseReleaseEvent(ev)


class QuestionCardsPanel(QWidget):
    changed = Signal()
    question_selected = Signal(object)  # 选中的题目 dict（切场景时发 None）

    def __init__(self, on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_save = on_save
        self._node: Optional[Dict[str, Any]] = None
        self._edit = False
        self._selected_card: Optional[ClickableFrame] = None
        self._selected_border: Optional[str] = None
        self._selected_q: Optional[Dict[str, Any]] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)
        head = QHBoxLayout()
        t = QLabel("题目卡片")
        t.setStyleSheet(_CSS_SECTION)
        head.addWidget(t)
        self._heat_lab = QLabel("")
        self._heat_lab.setStyleSheet("font-size:" + str(FONT_XS) + "px; font-weight:700; padding:2px 8px; "
                                     "border-radius:8px;")
        head.addWidget(self._heat_lab)
        head.addStretch(1)
        self._show_text = False
        self._show_btn = QPushButton("显示全部题目")
        self._show_btn.setStyleSheet(_BTN_GHOST)
        self._show_btn.setCheckable(True)
        self._show_btn.clicked.connect(self._toggle_text)
        head.addWidget(self._show_btn)
        self._toggle = QPushButton("编辑模式")
        self._toggle.setStyleSheet(_BTN_GHOST)
        self._toggle.setCheckable(True)
        self._toggle.clicked.connect(self._toggle_edit)
        head.addWidget(self._toggle)
        root.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        host = QWidget()
        host.setStyleSheet("background:transparent;")
        self._lay = QVBoxLayout(host)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(8)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        self._add_btn = QPushButton("+ 新增题目")
        self._add_btn.setStyleSheet(_BTN)
        self._add_btn.clicked.connect(self._add_question)
        self._add_btn.hide()
        root.addWidget(self._add_btn, 0)

    def _toggle_text(self, checked: bool) -> None:
        self._show_text = checked
        self._show_btn.setText("隐藏题目" if checked else "显示全部题目")
        self._rebuild()

    def _text_visible(self) -> bool:
        return self._edit or self._show_text

    def _toggle_edit(self, checked: bool) -> None:
        self._edit = checked
        self._toggle.setText("完成" if checked else "编辑模式")
        self._add_btn.setVisible(checked)
        self._rebuild()

    def set_node(self, node: Optional[Dict[str, Any]]) -> None:
        same = (
            isinstance(node, dict) and isinstance(self._node, dict)
            and str(node.get("id") or "") == str(self._node.get("id") or "")
            and str(node.get("id") or "") != ""
        )
        keep_id = ""
        if same and isinstance(self._selected_q, dict):
            keep_id = str(self._selected_q.get("id") or "")
        self._node = node
        self._selected_card = None
        self._selected_border = None
        self._selected_q = None
        if not same:
            self.question_selected.emit(None)
        self._rebuild()
        if keep_id:
            self._reselect(keep_id)

    def _reselect(self, qid: str) -> None:
        border = (_HEAT_STYLE.get(str((self._node or {}).get("heat") or "")) or _HEAT_STYLE["normal"])["color"]
        for q in self._questions():
            if str(q.get("id") or "") != qid:
                continue
            for i in range(self._lay.count()):
                item = self._lay.itemAt(i)
                widget = item.widget() if item is not None else None
                if widget is not None and str(widget.property("qid") or "") == qid:
                    self._on_card_click(q, widget, border)
                    return

    def _questions(self) -> List[Dict[str, Any]]:
        if not isinstance(self._node, dict):
            return []
        qs = self._node.setdefault("questions", [])
        return [q for q in qs if isinstance(q, dict)]

    def _rebuild(self) -> None:
        self._selected_card = None
        while self._lay.count():
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        heat = str((self._node or {}).get("heat") or "")
        style = _HEAT_STYLE.get(heat)
        if style and style["label"]:
            self._heat_lab.setText(style["label"])
            self._heat_lab.setStyleSheet(
                f"font-size:" + str(FONT_XS) + "px; font-weight:700; padding:2px 8px; border-radius:8px; "
                f"color:{style['color']}; border:1px solid {style['color']};")
            self._heat_lab.show()
        else:
            self._heat_lab.hide()
        if not isinstance(self._node, dict) or self._node.get("children") is not None:
            tip = QLabel("选择左侧二级场景查看题目" if not isinstance(self._node, dict)
                         else "一级场景不含题目，请选择其下的二级场景")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:6px"))
            tip.setWordWrap(True)
            self._lay.addWidget(tip)
            self._lay.addStretch(1)
            return
        qs = self._questions()
        border = (_HEAT_STYLE.get(heat) or _HEAT_STYLE["normal"])["color"]
        for q in qs:
            self._lay.addWidget(self._make_card(q, border))
        if not qs:
            tip = QLabel("（暂无题目，可开启编辑模式新增）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:6px"))
            self._lay.addWidget(tip)
        self._lay.addStretch(1)

    def _make_card(self, q: Dict[str, Any], border: str) -> QFrame:
        fr = ClickableFrame()
        fr.setProperty("qid", str(q.get("id") or ""))
        fr.setCursor(Qt.PointingHandCursor)
        fr.setStyleSheet(f"QFrame {{ background:#0f172a; border:1px solid {border}; "
                         "border-radius:10px; }")
        fr.clicked.connect(lambda q=q, fr=fr, border=border: self._on_card_click(q, fr, border))
        lay = QVBoxLayout(fr)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        # Part 徽章（P2 题干 / P3 追问），不再作为独立题目卡片出现
        part = str(q.get("part", "") or "")
        if part in ("part2", "part3"):
            brow = QHBoxLayout()
            badge = QLabel("P2" if part == "part2" else "P3")
            bc = "#0ea5e9" if part == "part2" else "#f97316"
            badge.setStyleSheet(f"color:{bc}; border:1px solid {bc}; border-radius:6px; "
                                "font-size:" + str(FONT_XS) + "px; font-weight:800; padding:0px 8px;")
            brow.addWidget(badge, 0)
            brow.addStretch(1)
            lay.addLayout(brow)
        shown = self._text_visible()
        lab = QLabel(str(q.get("text", "") or "") if shown else "题目已隐藏")
        lab.setWordWrap(True)
        lab.setStyleSheet(label_css(FONT_H2, "#e2e8f0") if shown else label_css(FONT_BODY, "#64748b"))
        lay.addWidget(lab)
        if shown:
            for h in (q.get("hints") or []):
                hl = QLabel("· " + str(h))
                hl.setWordWrap(True)
                hl.setStyleSheet(label_css(FONT_BODY, "#94a3b8"))
                lay.addWidget(hl)
        if self._edit:
            row = QHBoxLayout()
            row.addStretch(1)
            eb = QPushButton("编辑")
            eb.setStyleSheet(_BTN_GHOST)
            eb.clicked.connect(lambda _=False, x=q: self._edit_question(x))
            db = QPushButton("删除")
            db.setStyleSheet(_BTN_GHOST)
            db.clicked.connect(lambda _=False, x=q: self._del_question(x))
            row.addWidget(eb)
            row.addWidget(db)
            lay.addLayout(row)
        return fr

    def _edit_question(self, q: Dict[str, Any]) -> None:
        text, ok = QInputDialog.getMultiLineText(
            self, "编辑题目", "题目内容：", str(q.get("text", "") or ""))
        text = (text or "").strip()
        if not ok or not text:
            return
        q["text"] = text
        self._rebuild()
        self._emit()

    def _del_question(self, q: Dict[str, Any]) -> None:
        if not isinstance(self._node, dict):
            return
        qid = str(q.get("id", ""))
        self._node["questions"] = [
            x for x in self._questions() if str(x.get("id", "")) != qid]
        self._rebuild()
        self._emit()

    def _add_question(self) -> None:
        if not isinstance(self._node, dict):
            return
        text, ok = QInputDialog.getMultiLineText(self, "新增题目", "题目内容：")
        text = (text or "").strip()
        if not ok or not text:
            return
        self._node.setdefault("questions", []).append(
            {"id": elm.new_id("sq"), "text": text})
        self._rebuild()
        self._emit()

    def _emit(self) -> None:
        if callable(self._on_save):
            self._on_save()
        self.changed.emit()

    def _on_card_click(self, q: Dict[str, Any], frame: ClickableFrame,
                       border: str) -> None:
        prev = self._selected_card
        if prev is not None and prev is not frame and _widget_alive(prev):
            prev.setStyleSheet(
                f"QFrame {{ background:#0f172a; border:1px solid "
                f"{self._selected_border}; border-radius:10px; }}")
        if not _widget_alive(frame):
            self._selected_card = None
            return
        self._selected_card = frame
        self._selected_border = border
        self._selected_q = q
        frame.setStyleSheet(
            "QFrame { background:#0f172a; border:2px solid #3b82f6; "
            "border-radius:10px; }")
        self.question_selected.emit(q)


# ─────────────────────────────────────────────────────────────────────────────
# 节点编辑器（口语：可插入口语题卡）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingNodeEditor(NodeEditor):
    def __init__(self, workspace: Dict[str, Any],
                 on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(
            workspace, on_save=on_save,
            card_types=SPOKEN_CARD_TYPES,
            child_label="二级场景（一级节点管辖的具体场景）",
            show_child_manager=False,
            card_ops_on_card=True,
            parent=parent,
        )


# ─────────────────────────────────────────────────────────────────────────────
# 用法详情页（一级→二级树 + 节点编辑器）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingCollectionPage(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(3)
        root.addWidget(split, 1)

        # 左：两栏列表（一级场景 | 二级场景），像短语库
        left = QWidget()
        # 左栏总宽扩大一倍（340→600），一级/二级场景分栏各扩大一倍。
        left.setFixedWidth(600)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 8, 8)
        ll.setSpacing(6)

        nav = QSplitter(Qt.Horizontal)
        nav.setChildrenCollapsible(False)

        # 一级栏
        c1 = QWidget()
        c1l = QVBoxLayout(c1)
        c1l.setContentsMargins(0, 0, 0, 0)
        c1l.setSpacing(4)
        h1 = QHBoxLayout()
        t1 = QLabel("一级场景")
        t1.setStyleSheet(_CSS_SECTION)
        h1.addWidget(t1)
        h1.addStretch(1)
        c1l.addLayout(h1)
        self._list1 = ElideListWidget()
        self._list1.setStyleSheet(_tree_css())
        self._list1.currentItemChanged.connect(self._on_top_sel)
        c1l.addWidget(self._list1, 1)
        nav.addWidget(c1)

        # 二级栏
        c2 = QWidget()
        c2l = QVBoxLayout(c2)
        c2l.setContentsMargins(0, 0, 0, 0)
        c2l.setSpacing(4)
        h2 = QHBoxLayout()
        t2 = QLabel("二级场景")
        t2.setStyleSheet(_CSS_SECTION)
        h2.addWidget(t2)
        h2.addStretch(1)
        c2l.addLayout(h2)
        self._list2 = ElideListWidget()
        self._list2.setStyleSheet(_tree_css())
        self._list2.currentItemChanged.connect(self._on_child_sel)
        c2l.addWidget(self._list2, 1)
        nav.addWidget(c2)

        nav.setSizes([240, 320])
        ll.addWidget(nav, 1)
        split.addWidget(left)

        # 中：题目卡片区（查看/编辑当前二级场景的口语小问，与右侧文本区不互动）
        mid = QWidget()
        mid.setFixedWidth(640)
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 8, 8, 8)
        self._qpanel = QuestionCardsPanel(self._on_editor_save)
        ml.addWidget(self._qpanel, 1)
        split.addWidget(mid)

        # 右：文本区（原节点编辑器，压缩到右侧）
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 8, 8, 8)

        # 右侧区域再按 70/30 纵向分隔：上为文本区，下为练习/录音面板（可拖动记忆）
        self._rsplit = QSplitter(Qt.Vertical)
        self._rsplit.setHandleWidth(3)
        self._rsplit.setStyleSheet("QSplitter::handle { background:#e2e8f0; }")

        self._editor = SpeakingNodeEditor(self._ws, self._on_editor_save)
        self._editor.navigate_to_word.connect(self.navigate_to_word.emit)
        self._editor.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._editor.emphasize_child.connect(self._emphasize)
        self._editor.children_changed.connect(self._on_children_changed)
        self._editor.title_changed.connect(self._on_editor_title_changed)
        self._rsplit.addWidget(self._editor)

        self._practice = SpeakingPracticePanel(
            self._ws, on_save=self._on_editor_save)
        self._rsplit.addWidget(self._practice)
        self._rsplit_inited = False
        self._rsplit_settings = QSettings("CodeBuddy", "EnglishLearning")

        self._qpanel.question_selected.connect(
            self._practice.set_selected_question)

        rl.addWidget(self._rsplit, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 0)
        split.setStretchFactor(2, 1)
        # 题库（左 / 中）与文本区（右）之间划一道白线分隔（显式置于「题目卡片」右侧）
        split.setHandleWidth(3)
        split.handle(1).setStyleSheet("QSplitter::handle { background:#94a3b8; }")
        self._splitter = split
        self._splitter_inited = False

        # 底部固定操作栏
        bar = QFrame()
        bar.setStyleSheet("QFrame { background:#0f172a; border-top:1px solid #1f2937; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(8)
        add_top = QPushButton("+ 一级场景")
        add_top.setStyleSheet(_BTN)
        add_top.clicked.connect(self._add_top)
        bl.addWidget(add_top)

        self._bank_btn = QPushButton("刷新题库")
        self._bank_btn.setStyleSheet(_BTN_GHOST)
        self._bank_btn.setToolTip(
            "从 IELTS 口语滚动题库抓取最新话题：新题→热点、保留题→保留、必考题→必考；"
            "重合话题只更新热度与补题，不重复添加；下架话题自动降为普通（不删除）")
        self._bank_btn.clicked.connect(self._fetch_speaking_bank)
        bl.addWidget(self._bank_btn)
        bl.addStretch(1)
        root.addWidget(bar, 0)

        self._refresh_lists()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 兜底：首次显示时用 setSizes 强制「左窄、中定宽、右占满」。
        if not self._splitter_inited and self._splitter.width() > 0:
            self._splitter_inited = True
            total = self._splitter.width()
            self._splitter.setSizes([340, 640, max(200, total - 980)])
        # 右侧 70/30（文本区 / 练习面板）默认比例，且可手动调整并记忆
        if not self._rsplit_inited and self._rsplit.height() > 0:
            self._rsplit_inited = True
            saved = self._rsplit_settings.value("speaking_practice_split")
            if isinstance(saved, (list, tuple)) and len(saved) == 2:
                self._rsplit.setSizes([int(saved[0]), int(saved[1])])
            else:
                h = self._rsplit.height()
                self._rsplit.setSizes([int(h * 0.7), int(h * 0.3)])
            self._rsplit.splitterMoved.connect(self._save_rsplit)

    def _save_rsplit(self, *_a) -> None:
        self._rsplit_settings.setValue(
            "speaking_practice_split", self._rsplit.sizes())

    def _collections(self) -> List[Dict[str, Any]]:
        return _ensure_speaking(self._ws).setdefault("collections", [])

    def _refresh_lists(self) -> None:
        top_id = ""
        current = self._list1.currentItem()
        if current is not None:
            top_id = str(current.data(Qt.UserRole) or "")
        child_id = ""
        current_child = self._list2.currentItem()
        if current_child is not None:
            child_id = str(current_child.data(Qt.UserRole) or "")
        self._list1.blockSignals(True)
        self._list1.clear()
        self._items1: Dict[str, QListWidgetItem] = {}
        for node in self._collections():
            if not isinstance(node, dict):
                continue
            it = QListWidgetItem(str(node.get("title", "") or "未命名"))
            it.setData(Qt.UserRole, str(node.get("id", "")))
            self._list1.addItem(it)
            self._items1[str(node.get("id", ""))] = it
        target = self._items1.get(top_id)
        if target is None and self._list1.count():
            target = self._list1.item(0)
            child_id = ""
        if target is not None:
            self._list1.setCurrentItem(target)
        self._list1.blockSignals(False)
        if target is None:
            self._list2.clear()
            self._editor.set_node({"title": "", "blocks": []}, False)
            self._qpanel.set_node(None)
            self._practice.set_scene(None)
            return
        node = self._node_by_id(str(target.data(Qt.UserRole) or ""))
        if node is None:
            return
        self._refresh_child_list(node, keep_id=child_id)
        scene = node
        is_top = True
        kept = self._list2.currentItem()
        if kept is not None:
            child = self._node_by_id(str(kept.data(Qt.UserRole) or ""))
            if isinstance(child, dict):
                scene = child
                is_top = False
        previous = getattr(self._practice, "_scene", None)
        previous_id = str(previous.get("id") or "") if isinstance(previous, dict) else ""
        if str(scene.get("id") or "") != previous_id:
            self._editor.set_node(scene, is_top)
            self._qpanel.set_node(scene)
            self._practice.set_scene(scene)

    def _refresh_child_list(self, top_node: Dict[str, Any], keep_id: Optional[str] = None) -> None:
        if keep_id is None:
            current = self._list2.currentItem()
            keep_id = str(current.data(Qt.UserRole) or "") if current is not None else ""
        self._list2.blockSignals(True)
        self._list2.clear()
        self._items2: Dict[str, QListWidgetItem] = {}
        for ch in (top_node.get("children") or []):
            if not isinstance(ch, dict):
                continue
            it = QListWidgetItem(str(ch.get("title", "") or "未命名"))
            it.setData(Qt.UserRole, str(ch.get("id", "")))
            hs = _HEAT_STYLE.get(str(ch.get("heat") or ""))
            if hs and hs["label"]:
                it.setForeground(QColor(hs["color"]))
                it.setToolTip(f"热度：{hs['label']}")
            self._list2.addItem(it)
            self._items2[str(ch.get("id", ""))] = it
        kept = self._items2.get(keep_id) if keep_id else None
        if kept is not None:
            self._list2.setCurrentItem(kept)
        self._list2.blockSignals(False)

    def _on_top_sel(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            self._list2.clear()
            return
        nid = str(current.data(Qt.UserRole) or "")
        node = self._node_by_id(nid)
        if node is None:
            return
        self._refresh_child_list(node)
        self._editor.set_node(node, True)
        self._qpanel.set_node(node)
        self._practice.set_scene(node)

    def _on_child_sel(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            return
        cid = str(current.data(Qt.UserRole) or "")
        node = self._node_by_id(cid)
        if node is not None:
            self._editor.set_node(node, False)
            self._qpanel.set_node(node)
            self._practice.set_scene(node)

    def _on_children_changed(self) -> None:
        top = self._selected_top_node()
        if top is not None:
            self._refresh_child_list(top)

    def _selected_top_node(self) -> Optional[Dict[str, Any]]:
        it = self._list1.currentItem()
        if it is None:
            return None
        return self._node_by_id(str(it.data(Qt.UserRole) or ""))

    def _node_by_id(self, nid: str) -> Optional[Dict[str, Any]]:
        for n in self._collections():
            if str(n.get("id")) == nid:
                return n
            for c in (n.get("children") or []):
                if str(c.get("id")) == nid:
                    return c
        return None

    def _add_top(self) -> None:
        node = elm.default_speaking_node("新场景", is_top=True)
        self._collections().append(node)
        self._refresh_lists()
        self._on_save and self._on_save()
        it = self._items1.get(str(node.get("id", "")))
        if it is not None:
            self._list1.setCurrentItem(it)

    def _add_child(self) -> None:
        top = self._selected_top_node()
        if top is None:
            QMessageBox.information(self, "新增二级场景", "请先在左侧选择一个一级场景。")
            return
        ch = elm.default_speaking_node("新场景", is_top=False)
        top.setdefault("children", []).insert(0, ch)
        self._refresh_child_list(top)
        self._on_save and self._on_save()
        it = self._items2.get(str(ch.get("id", "")))
        if it is not None:
            self._list2.setCurrentItem(it)

    # ── 刷新题库：抓取 → 增量合并 + 热度更新（季度机制见 _bank_btn 提示）────
    def _fetch_speaking_bank(self) -> None:
        th = getattr(self, "_bank_thread", None)
        if th is not None and th.isRunning():
            return
        self._bank_btn.setEnabled(False)
        self._bank_btn.setText("刷新中…")
        self._bank_thread = _SpeakingFetchThread(self)
        self._bank_thread.ok.connect(self._merge_speaking_bank)
        self._bank_thread.fail.connect(self._on_bank_fail)
        self._bank_thread.finished.connect(self._on_bank_done)
        self._bank_thread.start()

    def _on_bank_done(self) -> None:
        self._bank_btn.setEnabled(True)
        self._bank_btn.setText("刷新题库")

    def _on_bank_fail(self, msg: str) -> None:
        QMessageBox.warning(self, "刷新题库", f"获取失败：{msg}\n请检查网络后重试。")

    @staticmethod
    def _norm_title(t: str) -> str:
        return str(t or "").replace(_DEFAULT_MARK, "").strip()

    def _merge_speaking_bank(self, topics: List[Dict[str, Any]]) -> None:
        """增量合并：
        - 一级（必考题 / Part 1 / 人物类 / 事物类 / 事件类 / 地点类）缺失则创建；
        - 历史遗留的「其他主题」中带 [类别] 前缀的话题自动迁移到对应一级分类；
        - 同一主题取并集；另一来源没有主题名、但小题文本已经存在时，视为重复；
        - 旧版误抓的垃圾题目（【Part x】/You should say/提示点）自动清洗，
          提示点并入 Describe 题的 hints；
        - 热度：新题→hot，保留题→keep，必考→must（must 一经设定不降级）；
        - 上次导入但本次未再出现的热点/保留题 → 降为 normal（过气，不删除）。
        """
        s = _ensure_speaking(self._ws)
        cols = s.setdefault("collections", [])
        tops: Dict[str, Dict[str, Any]] = {}
        for n in cols:
            if isinstance(n, dict):
                tops[str(n.get("title", ""))] = n
        for t in _BANK_TOPS:
            if t not in tops:
                node = elm.default_speaking_node(t, is_top=True)
                node["source"] = "bank"
                cols.append(node)
                tops[t] = node

        # 迁移历史「其他主题」：带 [人物类] 等前缀的子话题搬到对应一级分类
        legacy = tops.get("其他主题")
        if isinstance(legacy, dict):
            remain = []
            for ch in legacy.get("children") or []:
                if not isinstance(ch, dict):
                    continue
                t = self._norm_title(ch.get("title"))
                m = re.match(r"^\[(.+?)\]\s*(.*)$", t)
                if m and m.group(1) in _BANK_CATS and m.group(2).strip():
                    cat, bare = m.group(1), m.group(2).strip()
                    tgt = tops[cat]
                    dup = any(
                        isinstance(x, dict) and self._norm_title(x.get("title")) == bare
                        for x in tgt.get("children") or [])
                    if not dup:
                        ch["title"] = bare + _DEFAULT_MARK
                        tgt.setdefault("children", []).append(ch)
                else:
                    remain.append(ch)
            legacy["children"] = remain
            if not remain:
                # 全部迁出后移除空的「其他主题」一级节点
                cols[:] = [n for n in cols
                           if not (isinstance(n, dict) and str(n.get("title", "")) == "其他主题")]
                tops.pop("其他主题", None)

        # 旧版曾把必考区句子型卡片（如 "Please describe the room you live in."）
        # 误并入上一话题的小问：本次这些卡片已恢复为独立话题，把误并的小问剔出
        must_titles = {t["title"] for t in topics if t["top"] == "必考题"}
        must_top = tops.get("必考题")
        if must_titles and isinstance(must_top, dict):
            for ch in must_top.get("children") or []:
                if not isinstance(ch, dict):
                    continue
                qs = ch.get("questions") or []
                ch["questions"] = [
                    q for q in qs
                    if not (isinstance(q, dict)
                            and str(q.get("text", "")).strip() in must_titles)]

        stats = merge_speaking_collections(
            cols,
            topics,
            new_node=lambda title, is_top: elm.default_speaking_node(title, is_top=is_top),
            new_qid=lambda: elm.new_id("sq"),
            mark=_DEFAULT_MARK,
            bank_tops=_BANK_TOPS,
        )
        self._refresh_lists()
        if callable(self._on_save):
            self._on_save()
        QMessageBox.information(
            self, "刷新题库",
            f"刷新完成：\n新增话题 {stats['added_topics']} 个\n"
            f"热度更新 {stats['heat_updates']} 个\n补充小问 {stats['added_questions']} 道\n"
            f"重复小题 {stats['duplicate_questions']} 道\n"
            f"降为普通（过气）{stats['demoted']} 个")

    def _emphasize(self, node_id: str) -> None:
        it = self._items1.get(str(node_id))
        if it is not None:
            self._list1.setCurrentItem(it)
            return
        it = self._items2.get(str(node_id))
        if it is not None:
            self._list2.setCurrentItem(it)

    def _on_editor_title_changed(self, node_id: str, title: str) -> None:
        for lst in (self._list1, self._list2):
            for i in range(lst.count()):
                it = lst.item(i)
                if it is None:
                    continue
                if str(it.data(Qt.UserRole)) == str(node_id):
                    it.setText(title)
                    it.setToolTip(title)
                    it.setData(Qt.UserRole + 1, title)
            if isinstance(lst, ElideListWidget):
                lst._elide_refresh()

    def _on_editor_save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        self._refresh_lists()


# ─────────────────────────────────────────────────────────────────────────────
# 首页（场景卡片集群 + 口语库入口 + 自由文本区）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingHomePage(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 on_open_cards: Optional[Callable[[str], None]] = None,
                 on_open_bank: Optional[Callable[[], None]] = None,
                 on_jump_node: Optional[Callable[[str], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._on_open_cards = on_open_cards
        self._on_open_bank = on_open_bank
        self._on_jump_node = on_jump_node

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        host = QWidget()
        self._lay = QVBoxLayout(host)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(14)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

        title = QLabel("口语场景")
        title.setStyleSheet(label_css(FONT_PAGE, "#f8fafc", weight=800))
        self._lay.addWidget(title)

        self._cards_grid = QGridLayout()
        self._cards_grid.setSpacing(14)
        self._cards_wrap = QWidget()
        self._cards_wrap.setLayout(self._cards_grid)
        self._lay.addWidget(self._cards_wrap, 0)

        add_card = QPushButton("+ 新增场景卡片（一级节点）")
        add_card.setStyleSheet(_BTN)
        add_card.clicked.connect(self._add_top)
        self._lay.addWidget(add_card, 0)

        # 口语库入口
        summary = QLabel("口语库")
        summary.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        self._lay.addWidget(summary, 0)
        sumrow = QHBoxLayout()
        for lab, kind in (("口语单词库", "word"), ("口语句子库", "sentence"), ("口语知识库", "knowledge")):
            b = QPushButton(lab)
            b.setStyleSheet(_BTN_GHOST)
            b.clicked.connect(lambda _=False, k=kind: self._open_cards(k))
            sumrow.addWidget(b)
        bank = QPushButton("口语题库")
        bank.setStyleSheet(_BTN_INSERT)
        bank.clicked.connect(self._open_bank)
        sumrow.addWidget(bank)
        sumrow.addStretch(1)
        self._lay.addLayout(sumrow, 0)

        # 自由文本区
        free = QLabel("自由文本区（可输入大标题、解释，并插入单词/句子/知识卡）")
        free.setStyleSheet(label_css(FONT_H3, "#f1f5f9", weight=800))
        self._lay.addWidget(free, 0)
        self._free_editor = NodeEditor(
            self._ws, self._on_save, card_types=SPOKEN_CARD_TYPES,
            show_child_manager=False, card_ops_on_card=True)
        self._free_editor.navigate_to_word.connect(self.navigate_to_word.emit)
        self._free_editor.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._lay.addWidget(self._free_editor, 0)

        self._lay.addStretch(1)
        self.refresh()

    def _collections(self) -> List[Dict[str, Any]]:
        return _ensure_speaking(self._ws).setdefault("collections", [])

    def _add_top(self) -> None:
        node = elm.default_speaking_node("新场景", is_top=True)
        self._collections().append(node)
        self.refresh()
        if callable(self._on_save):
            self._on_save()
        if self._on_jump_node:
            self._on_jump_node(str(node.get("id", "")))

    def _open_cards(self, kind: str) -> None:
        if self._on_open_cards:
            self._on_open_cards(kind)

    def _open_bank(self) -> None:
        if self._on_open_bank:
            self._on_open_bank()

    def refresh(self) -> None:
        while self._cards_grid.count():
            it = self._cards_grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        cols = max(2, min(3, self.width() // 420)) if self.width() > 0 else 2
        for c in range(cols):
            self._cards_grid.setColumnStretch(c, 1)
        for idx, node in enumerate(self._collections()):
            if not isinstance(node, dict):
                continue
            self._cards_grid.addWidget(self._make_top_card(node), idx // cols, idx % cols)
        home = _ensure_speaking(self._ws)["home"]
        if self._free_editor._node is not home:
            self._free_editor.set_node(home, is_top=False)

    def _make_top_card(self, node: Dict[str, Any]) -> QFrame:
        fr = QFrame()
        fr.setObjectName("_TopCard")
        fr.setStyleSheet(_CSS_CARD)
        lay = QVBoxLayout(fr)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        name = QPushButton((str(node.get("title", "") or "未命名")).replace("&", "&&"))
        name.setStyleSheet("QPushButton { background:transparent; color:#f8fafc; border:none; "
                           "font-size:" + str(FONT_XS) + "px; font-weight:800; text-align:left; }"
                           "QPushButton:hover { color:#93c5fd; }")
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        name.clicked.connect(lambda _=False, n=node: self._jump(n))
        head.addWidget(name, 1)
        delb = QPushButton("删除")
        delb.setStyleSheet(_BTN_GHOST)
        delb.clicked.connect(lambda _=False, n=node: self._del_top(n))
        head.addWidget(delb)
        lay.addLayout(head)
        # 题库导入后可能上百条，首页只预览前 10 条（长文本省略号截断防撑宽）
        children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
        for ch in children[:10]:
            row = QPushButton()
            raw = str(ch.get("title", "") or "未命名")
            row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            fm = row.fontMetrics()
            row.setText("• " + fm.elidedText(raw.replace("&", "&&"), Qt.ElideRight, 380))
            row.setToolTip(raw)
            hs = _HEAT_STYLE.get(str(ch.get("heat") or ""))
            color = hs["color"] if hs and hs["label"] else "#cbd5e1"
            row.setStyleSheet(f"QPushButton {{ background:transparent; color:{color}; border:none; "
                              "text-align:left; font-size:" + str(FONT_XS) + "px; padding:2px 4px; }"
                              "QPushButton:hover { color:#93c5fd; }")
            row.clicked.connect(lambda _=False, c=ch: self._jump(c))
            lay.addWidget(row)
        if len(children) > 10:
            more = QLabel(f"…共 {len(children)} 个二级场景，请到「用法详情」页查看全部")
            more.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 4px"))
            lay.addWidget(more)
        if not children:
            tip = QLabel("（暂无二级场景）")
            tip.setStyleSheet(label_css(FONT_XS, "#64748b", extra="padding:2px 4px"))
            lay.addWidget(tip)
        return fr

    def _jump(self, node: Dict[str, Any]) -> None:
        if self._on_jump_node:
            self._on_jump_node(str(node.get("id", "")))

    def _add_child(self, node: Dict[str, Any]) -> None:
        node.setdefault("children", []).append(
            elm.default_speaking_node("新场景", is_top=False))
        self.refresh()
        if callable(self._on_save):
            self._on_save()

    def _del_top(self, node: Dict[str, Any]) -> None:
        nid = str(node.get("id", ""))
        data = _ensure_speaking(self._ws)
        data["collections"] = [
            n for n in data["collections"] if str(n.get("id")) != nid
        ]
        self.refresh()
        if callable(self._on_save):
            self._on_save()

    def _on_cols_changed(self) -> None:
        self.refresh()


# ─────────────────────────────────────────────────────────────────────────────
# 测试页（三种模式 + 4 类题型说明；测试引擎下一轮接入）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingExamPage(QWidget):
    def __init__(
        self,
        workspace: Dict[str, Any],
        on_save: Optional[Callable[[], None]] = None,
        *,
        on_start_collected: Optional[Callable[[int], bool]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._start_collected_cb = on_start_collected

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 模式一：收录题目练习
        p1 = QFrame()
        p1.setStyleSheet("QFrame { background:#0f172a; border:none; }")
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(14, 12, 14, 12)
        l1.setSpacing(10)
        t1 = QLabel("模式一 · 收录题目练习")
        t1.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=800))
        l1.addWidget(t1)
        self._exam_count_label = QLabel("")
        self._exam_count_label.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        l1.addWidget(self._exam_count_label)
        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("本次练习题数："))
        self._count_spin = QSpinBox()
        self._count_spin.setMinimum(1)
        self._count_spin.setMaximum(999)
        self._count_spin.setValue(10)
        self._count_spin.setStyleSheet(_CSS_FIELD)
        ctrl.addWidget(self._count_spin)
        start = QPushButton("开始练习")
        start.setStyleSheet(_BTN)
        start.setToolTip("跳转到「题库」右侧整体测试，按上方数量顺序练收录题")
        start.clicked.connect(self._on_start_collected)
        ctrl.addWidget(start)
        ctrl.addStretch(1)
        l1.addLayout(ctrl)
        root.addWidget(p1, 0)

        # 模式二：雅思标准流程（全屏模考）
        p2 = QFrame()
        p2.setStyleSheet("QFrame { background:#0f172a; border:none; }")
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(14, 12, 14, 12)
        l2.setSpacing(10)
        t2 = QLabel("模式二 · 雅思标准流程（全屏模考）")
        t2.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=800))
        l2.addWidget(t2)
        desc2 = QLabel(
            "模拟真实雅思口语考试：考官开场白 → 依次念题（Part1/3 自动录音，"
            "Part2 仅展示题干并留 1 分钟思考）→ 逐题录音，结束可保存。")
        desc2.setWordWrap(True)
        desc2.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        l2.addWidget(desc2)
        ielts = QPushButton("开始雅思模考")
        ielts.setStyleSheet(_BTN)
        ielts.setToolTip("打开全屏雅思口语模考对话框（复用本地 Kokoro TTS 口述）")
        ielts.clicked.connect(self._on_start_ielts)
        l2.addWidget(ielts)
        root.addWidget(p2, 0)

        # 模式三：盲题测试（口语教官角色扮演）
        p3 = QFrame()
        p3.setStyleSheet("QFrame { background:#0f172a; border:none; }")
        l3 = QVBoxLayout(p3)
        l3.setContentsMargins(14, 12, 14, 12)
        l3.setSpacing(10)
        t3 = QLabel("模式三 · 盲题测试（口语教官角色扮演）")
        t3.setStyleSheet(label_css(FONT_EMPH, "#f8fafc", weight=800))
        l3.addWidget(t3)
        desc = QLabel(
            "口语教官（平台「模型管理」新建的 LLM 角色，固定场景）依据当前口语设置的一级/二级目录，"
            "随机出题目。对应需求中的 4 类题型：")
        desc.setWordWrap(True)
        desc.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        l3.addWidget(desc)
        for k in ("basic", "long", "scene", "dialogue"):
            row = QLabel("• " + elm.SPOKEN_QUESTION_TYPES[k])
            row.setWordWrap(True)
            row.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
            l3.addWidget(row)
        self._blind_btn = QPushButton("开始盲题测试")
        self._blind_btn.setStyleSheet(_BTN)
        self._blind_btn.clicked.connect(self._on_start_blind)
        l3.addWidget(self._blind_btn)
        self._refresh_blind_btn()
        root.addWidget(p3, 0)

        # 已收录题目清单
        ql = QLabel("已收录口语题")
        ql.setStyleSheet(label_css(FONT_EMPH, "#f1f5f9", weight=800))
        root.addWidget(ql, 0)
        self._q_list = QListWidget()
        self._q_list.setStyleSheet(
            "QListWidget { background:#0f172a; color:#e2e8f0; border:1px solid #334155; "
            "border-radius:8px; font-size:" + str(FONT_XS) + "px; padding:4px; }"
            "QListWidget::item { padding:4px 6px; border-radius:6px; }"
        )
        root.addWidget(self._q_list, 1)

    def _collected(self) -> List[Dict[str, Any]]:
        return elm.collect_all_speaking_questions(self._ws)

    def _on_start_collected(self) -> None:
        count = int(self._count_spin.value())
        if callable(self._start_collected_cb):
            self._start_collected_cb(count)
            return
        from PySide2.QtWidgets import QMessageBox

        QMessageBox.information(
            self,
            "收录题目练习",
            "请切换到「题库」Tab，在右侧「整体测试」里开始练习。",
        )

    def _on_start_ielts(self) -> None:
        ws = self._ws
        if not ws:
            return
        dlg = IELTSExamDialog(ws, self._on_save, self)
        dlg.exec_()

    def _refresh_blind_btn(self) -> None:
        if not hasattr(self, "_blind_btn"):
            return
        if is_llm_ready():
            self._blind_btn.setEnabled(True)
            self._blind_btn.setText("开始盲题测试")
            self._blind_btn.setToolTip(
                "LLM 依据口语场景随机出题 → TTS 念题 → 思考 → 录音 → 转写与评分。"
            )
        else:
            self._blind_btn.setEnabled(False)
            self._blind_btn.setText("开始盲题测试（需配置 LLM）")
            self._blind_btn.setToolTip(
                "请在「模型管理」配置并激活 LLM 后再使用盲题模考。"
            )

    def _on_start_blind(self) -> None:
        if not is_llm_ready():
            QMessageBox.information(
                self,
                "盲题测试",
                "LLM 未配置。请在「模型管理」中填写 API Key 并激活模型。",
            )
            return
        ws = self._ws
        if not ws:
            return
        dlg = BlindTestDialog(ws, self._on_save, self)
        dlg.exec_()

    def refresh(self) -> None:
        self._refresh_blind_btn()
        qs = self._collected()
        self._exam_count_label.setText(
            f"当前已收录 {len(qs)} 道口语题（按遗忘曲线 + 优先未复习策略抽取练习）。")
        self._q_list.clear()
        for q in qs:
            card = q["card"]
            item = QListWidgetItem(f"【{q['top_title']} · {q['child_title']}】{card.get('title','')}")
            item.setData(Qt.UserRole, str(card.get("id", "")))
            self._q_list.addItem(item)


# ─────────────────────────────────────────────────────────────────────────────
# 口语应用容器（三 Tab）
# ─────────────────────────────────────────────────────────────────────────────
class SpeakingApp(QWidget):
    navigate_to_word = Signal(str)
    navigate_to_sentence = Signal(str)

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 on_open_cards: Optional[Callable[[str], None]] = None,
                 on_open_bank: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._on_open_cards = on_open_cards
        self._on_open_bank = on_open_bank
        _ensure_speaking(self._ws)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QFrame()
        self._tab_bar = bar
        self._knowledge_page = None
        bar.setStyleSheet("QFrame { background:#0f172a; border-bottom:1px solid #1f2937; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 6, 12, 6)
        bl.setSpacing(6)
        self._tab_btns: List[QPushButton] = []
        for i, lab in enumerate(("首页", "题库", "测试")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:transparent; color:#94a3b8; border:none; "
                "border-radius:6px; padding:8px 18px; font-size:" + str(FONT_XS) + "px; font-weight:700; }"
                "QPushButton:hover { color:#e2e8f0; background:#1e293b; }"
                "QPushButton:checked { color:#fff; background:#2563eb; }"
            )
            b.clicked.connect(lambda _=False, idx=i: self._select_tab(idx))
            bl.addWidget(b)
            self._tab_btns.append(b)
        bl.addStretch(1)
        root.addWidget(bar)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._home = SpeakingHomePage(
            self._ws, on_save=self._save, on_open_cards=self._open_cards,
            on_open_bank=self._open_bank, on_jump_node=self._jump_node)
        self._collection = SpeakingCollectionPage(self._ws, on_save=self._save)
        self._exam = SpeakingExamPage(
            self._ws,
            on_save=self._save,
            on_start_collected=self._start_collected_practice,
        )
        self._home.navigate_to_word.connect(self.navigate_to_word.emit)
        self._home.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._collection.navigate_to_word.connect(self.navigate_to_word.emit)
        self._collection.navigate_to_sentence.connect(self.navigate_to_sentence.emit)
        self._stack.addWidget(self._home)
        self._stack.addWidget(self._collection)
        self._stack.addWidget(self._exam)
        self._select_tab(0)

    def _select_tab(self, idx: int) -> None:
        for i, b in enumerate(self._tab_btns):
            b.blockSignals(True)
            b.setChecked(i == idx)
            b.blockSignals(False)
        self._stack.setCurrentIndex(idx)
        if idx == 0:
            self._home.refresh()
        elif idx == 1:
            self._collection.refresh()
        elif idx == 2:
            self._exam.refresh()

    def open_knowledge_fill(self, card: Dict[str, Any], on_done=None, on_change=None) -> None:
        """知识卡全屏：铺满口语页，不另开窗口。"""
        from app.apps.english_learning.widgets.cards import KnowledgeReadSurface

        if self._knowledge_page is not None:
            self._stack.removeWidget(self._knowledge_page)
            self._knowledge_page.deleteLater()
            self._knowledge_page = None
        page = KnowledgeReadSurface(card, on_change=on_change)
        back = self._stack.currentIndex()

        def _leave() -> None:
            self._stack.setCurrentIndex(back)
            for i, button in enumerate(self._tab_btns):
                button.setChecked(i == back)
            self._tab_bar.show()
            if callable(on_done):
                on_done()

        page.exit_requested.connect(_leave)
        self._stack.addWidget(page)
        self._knowledge_page = page
        self._tab_bar.hide()
        self._stack.setCurrentWidget(page)

    def _open_cards(self, kind: str) -> None:
        if self._on_open_cards:
            self._on_open_cards(kind)

    def _open_bank(self) -> None:
        if self._on_open_bank:
            self._on_open_bank()

    def _start_collected_practice(self, count: int) -> bool:
        self._select_tab(1)
        practice = getattr(self._collection, "_practice", None)
        if practice is None:
            return False
        return practice.start_collected_session(count)

    def _jump_node(self, node_id: str) -> None:
        self._select_tab(1)
        self._collection._emphasize(node_id)  # type: ignore[attr-defined]

    def jump_node(self, node_id: str) -> None:
        """公开接口：跳转到用法详情并高亮指定二级节点（供窗口层转发）。"""
        self._jump_node(node_id)

    def add_top(self) -> None:
        self._select_tab(0)
        self._home._add_top()

    def set_workspace(self, ws: Dict[str, Any]) -> None:
        self._ws = ws
        _ensure_speaking(self._ws)
        self.refresh()

    def set_save_handler(self, handler: Callable[[], None]) -> None:
        self._on_save = handler

    def _save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def refresh(self) -> None:
        # 防重入：set_node 等渲染过程可能间接触发 _on_save → _refresh_spoken_usage → refresh()
        if getattr(self, "_refreshing", False):
            return
        self._refreshing = True
        try:
            self._home.refresh()
            self._collection.refresh()
            self._exam.refresh()
        finally:
            self._refreshing = False

    def save_position(self) -> Dict[str, Any]:
        """记录当前子 tab 与滚动位置，供跳转「单词表」后「返回」恢复。"""
        page = self._stack.currentWidget()
        scroll = page.findChild(QScrollArea) if page is not None else None
        val = scroll.verticalScrollBar().value() if scroll is not None else 0
        return {"tab": self._stack.currentIndex(), "scroll": val}

    def restore_position(self, pos: Dict[str, Any]) -> None:
        """恢复子 tab 与滚动位置（不触发 refresh，避免滚动被重置）。"""
        if not isinstance(pos, dict):
            return
        tab = int(pos.get("tab", self._stack.currentIndex()))
        self._stack.setCurrentIndex(tab)
        for i, b in enumerate(self._tab_btns):
            b.blockSignals(True)
            b.setChecked(i == tab)
            b.blockSignals(False)
        page = self._stack.currentWidget()
        scroll = page.findChild(QScrollArea) if page is not None else None
        if scroll is not None:
            scroll.verticalScrollBar().setValue(int(pos.get("scroll", 0)))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._home.refresh()
