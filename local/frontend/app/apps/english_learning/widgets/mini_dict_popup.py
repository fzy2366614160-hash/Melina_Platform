"""迷你翻译卡片（划词弹出 / 查询结果浮层）。

无边框置顶小窗，跟随鼠标位置显示。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, Optional

from PySide2.QtCore import QEvent, QPoint, QRect, Qt, QThread, QTimer, Signal
from PySide2.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


def _phonetic_lines(word: Dict[str, Any]) -> str:
    uk = str((word or {}).get("phonetic_uk") or "").strip()
    us = str((word or {}).get("phonetic_us") or "").strip()
    lines = []
    if uk:
        lines.append(f"英 {uk}")
    if us:
        lines.append(f"美 {us}")
    return "\n".join(lines)


def _esc(s: str) -> str:
    return (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def find_owner(widget, attr):
    """沿 parent 链向上查找首个拥有指定属性的祖先控件。

    子面板的顶层窗口是 MainWindow，而收藏等处理方法实际在中间的
    EnglishLearningWindow 页上，因此用 self.window() 找不到；沿 parent
    链查找能可靠命中真正的归属对象。
    """
    p = widget.parent()
    while p is not None:
        if hasattr(p, attr):
            return p
        p = p.parent()
    return None


def invoke_owner(widget, method, *args):
    """在祖先控件中找到拥有 method 的 owner 并调用它（不依赖 self.window()）。"""
    owner = find_owner(widget, method)
    if owner is not None:
        getattr(owner, method)(*args)


def lookup_popup_word(text: str, ws: Optional[Dict[str, Any]]) -> tuple:
    """划词查词。只读数据，不碰界面，给后台线程用。"""
    from app.apps.english_learning.model import find_word_by_lemma
    from app.apps.english_learning.vocab_crawler import direct_youdao_gloss

    lemma = (text or "").strip()
    local = find_word_by_lemma((ws or {}).get("words") or [], lemma) if lemma else None
    crawled: Dict[str, Any] = {}
    if not (isinstance(local, dict) and (local.get("meanings") or local.get("examples"))):
        try:
            fetched = direct_youdao_gloss(lemma)
            if isinstance(fetched, dict):
                crawled = fetched
        except Exception:
            crawled = {}
    if not isinstance(local, dict) and not (
        crawled.get("meanings") or crawled.get("examples")
        or crawled.get("phonetic_uk") or crawled.get("phonetic_us")
    ):
        if str(crawled.get("error") or "").strip() or not local:
            return None, str(crawled.get("error") or "").strip()
    word = dict(local) if isinstance(local, dict) else {}
    for key in ("phonetic_uk", "phonetic_us", "meanings", "examples", "collins", "pos_summary"):
        if not word.get(key) and crawled.get(key):
            word[key] = crawled.get(key)
    word["lemma"] = str(word.get("lemma") or crawled.get("lemma") or lemma).strip()
    if isinstance(local, dict):
        word["_library_id"] = str(local.get("id") or "")
    if not word:
        return None, str(crawled.get("error") or "").strip()
    return word, ""


class _PopupLookupThread(QThread):
    """划词查询。网络和解析都在这条线程里，主界面只收结果。"""

    ready = Signal(str, object)

    def __init__(self, text: str, ws: Optional[Dict[str, Any]], parent=None) -> None:
        super().__init__(parent)
        self._text = text
        self._ws = ws if isinstance(ws, dict) else {}

    def run(self) -> None:
        from app.apps.english_learning.unified_lookup import QueryKind, classify_query

        text = self._text
        try:
            kind = classify_query(text)
            if kind == QueryKind.WORD:
                word, reason = lookup_popup_word(text, self._ws)
                result = {
                    "kind": kind,
                    "word": word,
                    "reason": reason,
                    "found": bool(word),
                }
            else:
                from app.apps.english_learning.vocab_crawler import lookup_reader_selection

                fetched = lookup_reader_selection(text)
                if not isinstance(fetched, dict):
                    fetched = {}
                word = fetched if fetched.get("meanings") else None
                translation = str(fetched.get("translation") or "")
                result = {
                    "kind": kind,
                    "word": word,
                    "translation": translation,
                    "reason": str(fetched.get("error") or ""),
                    "found": bool(word) or bool(translation),
                }
        except Exception:
            result = {"kind": "word", "word": None, "reason": "", "found": False}
        self.ready.emit(text, result)


class _PopupHeader(QWidget):
    """单词必须完整露出。放得下才和音标同一行，星星只占那一行剩下的空。"""

    def __init__(self, lemma: QLabel, phonetic: QLabel, star_y: QPushButton, star_r: QPushButton) -> None:
        super().__init__()
        self._lemma = lemma
        self._phonetic = phonetic
        self._star_y = star_y
        self._star_r = star_r
        self._placing = False
        for widget in (lemma, phonetic, star_y, star_r):
            widget.setParent(self)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(int(FONT_H2 * 1.6))

    def reflow(self) -> None:
        if self._placing:
            return
        self._placing = True
        try:
            width = self.width() if self.width() >= 40 else 360
            height = self._place(width)
            self.setFixedHeight(max(int(FONT_H2 * 1.6), height))
        finally:
            self._placing = False

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self._placing or self.width() < 40:
            return
        self.reflow()

    def _place(self, width: int) -> int:
        gap = 8
        inner = max(40, int(width))
        stars_w = self._star_y.width() + 2 + self._star_r.width()
        stars_h = max(self._star_y.height(), self._star_r.height())
        text = self._lemma.text()
        fm = self._lemma.fontMetrics()
        word_w = (fm.horizontalAdvance(text) + 6) if text else 0
        word_h = max(fm.lineSpacing() + 4, int(FONT_H2 * 1.6))
        lines = [ln for ln in (self._phonetic.text() or "").split("\n") if ln.strip()]
        pfm = self._phonetic.fontMetrics()
        phon_w = (max(pfm.horizontalAdvance(ln) for ln in lines) + 6) if lines else 0
        phon_h = max(pfm.lineSpacing(), int(FONT_XS * 1.6)) * len(lines) if lines else 0
        wrap = word_w > inner
        self._lemma.setWordWrap(wrap)
        if wrap:
            word_box_w = inner
            word_box_h = max(word_h, self._lemma.heightForWidth(inner))
        else:
            word_box_w = max(1, word_w)
            word_box_h = word_h
        side_by_side = bool(lines) and not wrap and word_box_w + gap + phon_w <= inner
        if side_by_side:
            room = inner - (word_box_w + gap + phon_w)
            stars_here = room >= stars_w + gap
            row_h = max(word_box_h, phon_h, stars_h if stars_here else 0)
            self._lemma.setFixedSize(word_box_w, word_box_h)
            self._lemma.move(0, max(0, (row_h - word_box_h) // 2))
            self._phonetic.setFixedSize(phon_w, phon_h)
            self._phonetic.move(word_box_w + gap, max(0, (row_h - phon_h) // 2))
            self._phonetic.show()
            if stars_here:
                self._place_stars(inner - stars_w, max(0, (row_h - stars_h) // 2))
                return row_h
            self._place_stars(inner - stars_w, row_h + 4)
            return row_h + 4 + stars_h
        stars_on_word = (not wrap) and inner - word_box_w >= stars_w + gap
        row_h = max(word_box_h, stars_h if stars_on_word else 0)
        self._lemma.setFixedSize(inner if wrap else word_box_w, word_box_h if wrap else row_h)
        self._lemma.move(0, 0)
        y = self._lemma.height()
        if stars_on_word:
            self._place_stars(inner - stars_w, max(0, (row_h - stars_h) // 2))
        if lines:
            y += 4
            stars_on_phon = (not stars_on_word) and inner - phon_w >= stars_w + gap
            block_h = max(phon_h, stars_h if stars_on_phon else 0)
            self._phonetic.setFixedSize(min(phon_w, inner), max(phon_h, 1))
            self._phonetic.move(0, y + max(0, (block_h - phon_h) // 2))
            self._phonetic.show()
            if stars_on_phon:
                self._place_stars(inner - stars_w, y + max(0, (block_h - stars_h) // 2))
            y += block_h
        else:
            self._phonetic.hide()
        if not stars_on_word and not (lines and inner - phon_w >= stars_w + gap):
            y += 4
            self._place_stars(inner - stars_w, y)
            y += stars_h
        return y

    def _place_stars(self, x: int, y: int) -> None:
        self._star_y.move(max(0, x), max(0, y))
        self._star_r.move(max(0, x) + self._star_y.width() + 2, max(0, y))
        self._star_y.show()
        self._star_r.show()


class MiniDictPopup(QFrame):
    """无边框置顶翻译卡片。"""

    # Qt 信号必须声明为类属性（实例属性赋值的是未绑定 Signal 对象，无 connect/emit）
    add_word_requested = Signal(str, dict)   # deprecated, kept for signal compat
    favorite_toggled = Signal(object, str)   # (word_dict, fav_type)
    detail_requested = Signal(object)        # (word_dict) 请求打开单词详情面板

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(
            "MiniDictPopup { background:#0f172a; border:1px solid #334155; border-radius:10px; }"
            "QLabel { color:#e2e8f0; }"
        )
        self.setFixedWidth(384)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # 单词按自身宽度占位。和音标挤在一行会截断时，音标另起一行。星星填进空位。
        self._lemma = QLabel("")
        from app.common.typography import font

        self._lemma.setFont(font(FONT_H2))
        self._lemma.setWordWrap(False)
        self._lemma.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._lemma.setStyleSheet(label_css(FONT_H2, "#60a5fa", weight=800))
        self._star_yellow = QPushButton("☆")
        self._star_yellow.setFixedSize(36, 36)
        self._star_yellow.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#facc15; font-size:" + str(FONT_EMPH) + "px; }"
        )
        self._star_yellow.setCursor(Qt.PointingHandCursor)
        self._star_yellow.clicked.connect(lambda: self._on_star("yellow"))
        self._star_red = QPushButton("☆")
        self._star_red.setFixedSize(36, 36)
        self._star_red.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#f87171; font-size:" + str(FONT_EMPH) + "px; }"
        )
        self._star_red.setCursor(Qt.PointingHandCursor)
        self._star_red.clicked.connect(lambda: self._on_star("red"))
        self._phonetic = QLabel("")
        self._phonetic.setWordWrap(False)
        self._phonetic.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._phonetic.setStyleSheet(label_css(FONT_XS, "#94a3b8"))
        self._header = _PopupHeader(self._lemma, self._phonetic, self._star_yellow, self._star_red)
        layout.addWidget(self._header)

        # 释义区
        self._content = QTextBrowser()
        self._content.setStyleSheet(
            "QTextBrowser { background:#0b1220; color:#e2e8f0; border:none; font-size:" + str(FONT_BODY) + "px; }"
        )
        self._content.setOpenExternalLinks(False)
        self._content.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._content.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._content.setMinimumHeight(int(FONT_BODY * 1.6))
        layout.addWidget(self._content)

        self._ws_ref: Optional[Dict[str, Any]] = None
        self._link_save = None
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        self._links = WordLinkButtons(None, ws_getter=self._workspace)
        layout.addWidget(self._links)

        # 「查看单词详情」按钮（放在弹窗最下方）
        detail_btn = QPushButton("查看单词详情")
        detail_btn.setCursor(Qt.PointingHandCursor)
        detail_btn.setFixedHeight(36)
        detail_btn.setStyleSheet(
            "QPushButton { background:#1e293b; color:#e2e8f0; border:1px solid #3B82F6;"
            " border-radius:7px; font-size:" + str(FONT_XS) + "px; font-weight:600; }"
            "QPushButton:hover { background:#273449; }"
        )
        detail_btn.clicked.connect(
            lambda _=False: self.detail_requested.emit(self._current_word)
            if self._current_word else None)
        layout.addWidget(detail_btn)

        self._fav_type: Optional[str] = None
        self._update_stars()

        # 自动隐藏定时器
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self._hide_timer.setInterval(8000)

        self._current_word: Optional[Dict[str, Any]] = None
        self._loading_key: Optional[str] = None
        self._last_pos: Any = None

        # 点击弹窗外部即隐藏（无关闭按钮）
        self._app = QApplication.instance()
        if self._app is not None:
            self._app.installEventFilter(self)

        # 外部传入 workspace（用于查询收藏状态）。
        # 不能叫 _workspace：下面有同名方法，实例属性会把方法盖住，
        # 划词一调用就抛错，弹窗立刻显示「搜不到」，请求根本发不出去。

    # ------------------------------------------------------------------ 公开接口
    def set_workspace(self, ws: Dict[str, Any], on_save=None) -> None:
        """注入 workspace（用于查询单词当前收藏状态，以及单词联系）。"""
        self._ws_ref = ws
        if on_save is not None:
            self._link_save = on_save
        if getattr(self, "_links", None) is not None:
            self._links.set_store(ws if isinstance(ws, dict) else None)

    def _query_fav_type(self, lemma: str) -> Optional[str]:
        """从 workspace 查询单词当前收藏类型（统一是否已收藏校验）。

        查找策略（任一命中即可，确保「划词 / 例句 / 详情」等各处弹窗都能正确回显收藏状态）：
          1) set_workspace 注入的 workspace；
          2) 沿 parent 链向主窗口取回 _get_ws_for_popup（各面板 parent 链最终到达
             EnglishLearningWindow）；
          3) 直接沿 parent 链查找持有 ``_ws`` 的对象；
          4) 退一步用 self.window() 兜底。
        命中后用 model.fav_type_of 解析（兼容老字段），并以「已收藏(favorited)」为唯一判定，
        从而与统一收藏表保持一致：未收藏 / 已取消收藏的词一律视为未点亮。
        """
        if not lemma:
            return None
        ws = self._ws_ref
        if ws is None:
            try:
                owner = find_owner(self, "_get_ws_for_popup")
                if owner is None:
                    owner = find_owner(self, "_ws")
                if owner is None:
                    win = self.window()
                    if win is not None and (
                        hasattr(win, "_get_ws_for_popup") or hasattr(win, "_ws")
                    ):
                        owner = win
                if owner is not None:
                    getter = getattr(owner, "_get_ws_for_popup", None)
                    if callable(getter):
                        ws = getter()
                    elif hasattr(owner, "_ws"):
                        ws = owner._ws
            except Exception:  # noqa: BLE001
                ws = None
        if not ws:
            return None
        return self._fav_type_in(ws, lemma)

    def _workspace(self) -> Optional[Dict[str, Any]]:
        ws = self._ws_ref
        if isinstance(ws, dict):
            return ws
        try:
            owner = find_owner(self, "_get_ws_for_popup")
            if owner is None:
                owner = find_owner(self, "_ws")
            if owner is None:
                win = self.window()
                if win is not None and win is not self and (
                    hasattr(win, "_get_ws_for_popup") or hasattr(win, "_ws")
                ):
                    owner = win
            if owner is not None:
                getter = getattr(owner, "_get_ws_for_popup", None)
                if callable(getter):
                    found = getter()
                    if isinstance(found, dict):
                        return found
                held = getattr(owner, "_ws", None)
                if isinstance(held, dict):
                    return held
        except Exception:  # noqa: BLE001
            return None
        return None

    @staticmethod
    def _fav_type_in(ws: Dict[str, Any], lemma: str) -> Optional[str]:
        from app.apps.english_learning.model import find_word_by_lemma, fav_type_of
        existing = find_word_by_lemma(ws.get("words") or [], lemma)
        if existing and existing.get("favorited"):
            return fav_type_of(existing)
        return None

    # ------------------------------------------------------------------ UI 更新
    def _update_stars(self) -> None:
        y_on = self._fav_type == "yellow"
        r_on = self._fav_type == "red"
        self._star_yellow.setText("★" if y_on else "☆")
        self._star_yellow.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#facc15; font-size:" + str(FONT_EMPH) + "px; }"
            "QPushButton:hover { color:#fde047; }"
        )
        self._star_red.setText("★" if r_on else "☆")
        self._star_red.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#f87171; font-size:" + str(FONT_EMPH) + "px; }"
            "QPushButton:hover { color:#fca5a5; }"
        )

    def _on_star(self, kind: str) -> None:
        if self._fav_type == kind:
            self._fav_type = None  # 再次点击取消收藏
        else:
            self._fav_type = kind
        self._update_stars()
        if self._current_word:
            self.favorite_toggled.emit(self._current_word, self._fav_type or "none")

    def _set_header_text(self, lemma: str, phonetic: str) -> None:
        self._lemma.setText(lemma)
        self._phonetic.setText(phonetic)
        self._header.reflow()
        if getattr(self, "_links", None) is not None:
            self._links.set_lemma(lemma)

    # ------------------------------------------------------------------ 显示
    def show_loading(self, text: str, pos: Any = None) -> None:
        """显示加载态（查询尚未完成时弹窗先出来，内容显示「正在查询」）。"""
        from PySide2.QtGui import QCursor

        self._loading_key = text
        self._last_pos = pos
        self._current_word = None
        self._fav_type = None
        self._update_stars()
        self._set_header_text(text, "")
        self._content.setHtml(
            f"<p style='color:#7dd3fc; font-weight:600;'>{_esc(text)}</p>"
            f"<p style='color:#94a3b8;'>⏳ 正在查询释义…</p>"
        )
        if pos is None:
            pos = QCursor.pos()
        self._fit_content_height()
        self.adjustSize()
        self._move_near(pos)
        self.show()
        self.raise_()
        self._hide_timer.stop()

    def _fit_content_height(self) -> None:
        """释义区跟文字走，短释义不要留一大块空白。"""
        doc = self._content.document()
        doc.setTextWidth(max(160, self.width() - 36))
        height = int(doc.size().height()) + 8
        floor = int(FONT_BODY * 1.6)
        self._content.setFixedHeight(max(floor, min(160, height)))

    def show_not_found(self, text: str, reason: str = "") -> None:
        """查询无结果时展示提示。限流和超时不要说成「没有这个词」。"""
        self._loading_key = None
        self._set_header_text(text, "")
        from app.apps.english_learning.vocab_crawler import public_crawl_error

        note = public_crawl_error(reason) if (reason or "").strip() else (
            "这次没有取到释义。词典站点可能暂时限流，请再试一次。"
        )
        self._content.setHtml(
            f"<p style='color:#94a3b8;'>{_esc(note)}</p>"
        )
        self._fit_content_height()
        self.adjustSize()
        if self._last_pos is not None:
            self._move_near(self._last_pos)
        self.show()
        self.raise_()
        self._hide_timer.stop()

    def show_translation(self, text: str, translation: str, pos: Any = None) -> None:
        """短语和句子的译文留在这个提示里，点到外面才收起。"""
        from PySide2.QtGui import QCursor

        self._loading_key = None
        self._current_word = {"lemma": text, "translation": translation, "meanings": []}
        shown = text if len(text) <= 32 else "译文"
        self._set_header_text(shown, "")
        self._update_stars()
        zh = (translation or "").strip() or "这次没有取到翻译。请再试一次。"
        self._content.setHtml(
            f"<p style='color:#e2e8f0;'>{_esc(text)}</p>"
            f"<p style='color:#93c5fd;'>{_esc(zh)}</p>"
        )
        if pos is None:
            pos = self._last_pos if self._last_pos is not None else QCursor.pos()
        self._last_pos = pos
        self._fit_content_height()
        self.adjustSize()
        self._move_near(pos)
        self.show()
        self.raise_()
        self._hide_timer.stop()

    def is_loading_for(self, text: str) -> bool:
        return self._loading_key == text and self.isVisible()

    def lookup_and_show(self, text: str, pos: Any = None) -> None:
        """划词后先弹出 loading，查词放在后台线程，结果回来再填。"""
        from app.apps.english_learning.unified_lookup import normalize_lookup_text

        text = normalize_lookup_text(text)
        if not text:
            return
        if self._loading_key == text and self.isVisible():
            return
        self.show_loading(text, pos)
        ws = self._workspace()
        thread = _PopupLookupThread(text, ws if isinstance(ws, dict) else {}, self)
        thread.ready.connect(self._on_lookup_ready)
        self._lookup_thread = thread
        thread.start()

    def _on_lookup_ready(self, text: str, result: Any) -> None:
        if self._loading_key != text or not self.isVisible():
            return
        payload = result if isinstance(result, dict) else {}
        word = payload.get("word")
        translation = str(payload.get("translation") or "")
        if isinstance(word, dict) and word:
            self.show_word(word, self._last_pos)
        elif translation:
            self.show_translation(text, translation, self._last_pos)
        else:
            self.show_not_found(text, str(payload.get("reason") or ""))

    def show_word(self, word: Dict[str, Any], pos: Any = None) -> None:
        """展示词条信息（显示前从 workspace 查询当前收藏状态）。"""
        from PySide2.QtGui import QCursor

        self._current_word = word
        self._loading_key = None
        self._last_pos = pos

        # 优先用 workspace 查询收藏状态（比 word 自带更权威）
        from app.apps.english_learning.unified_lookup import normalize_lookup_text

        lemma = normalize_lookup_text(str(word.get("lemma", "") or ""))
        self._fav_type = self._query_fav_type(lemma)
        self._update_stars()

        self._set_header_text(lemma, _phonetic_lines(word))

        # 释义 HTML
        html_parts: list = []
        for m in (word.get("meanings") or [])[:3]:
            if not isinstance(m, dict):
                continue
            pos_str = str(m.get("pos", "") or "").strip()
            defn = str(m.get("definition", "") or "").strip()
            if pos_str or defn:
                html_parts.append(f"<p><b style='color:#60a5fa'>{pos_str}</b> {defn}</p>")
        for m in (word.get("meanings") or [])[:2]:
            if isinstance(m, dict):
                for ex in (m.get("examples") or [])[:1]:
                    if isinstance(ex, dict) and ex.get("en"):
                        html_parts.append(
                            f"<p style='color:#94a3b8; font-size:" + str(FONT_XS) + "px;'>"
                            f"{ex.get('en','')}<br><span style='color:#64748b'>{ex.get('zh','')}</span></p>"
                        )
        if not html_parts:
            html_parts.append("<p style='color:#64748b;'>无释义数据</p>")

        self._content.setHtml("".join(html_parts))
        self._fit_content_height()

        if pos is None:
            pos = QCursor.pos()
        self.show()
        self._header.reflow()
        self.adjustSize()
        self._move_near(pos)
        self.raise_()
        self._hide_timer.start()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._header.reflow()

    def _move_near(self, pos: Any) -> None:
        """贴着光标弹出，并收进所在小窗口，避免星号落到窗口外侧。"""
        x = int(pos.x()) + 12
        y = int(pos.y()) + 12
        host = None
        parent = self.parentWidget()
        if parent is not None:
            host = parent.window()
        if host is None or host is self:
            under = QApplication.widgetAt(pos)
            if under is not None and under.window() is not self:
                host = under.window()
        if host is None or host is self:
            host = getattr(self, "_anchor_window", None)
        elif host is not self:
            self._anchor_window = host
        margin = 8
        if host is not None and host is not self and host.isVisible():
            fg = host.frameGeometry()
            if x + self.width() > fg.right() - margin:
                x = fg.right() - margin - self.width()
            if y + self.height() > fg.bottom() - margin:
                y = fg.bottom() - margin - self.height()
            x = max(fg.left() + margin, x)
            y = max(fg.top() + margin, y)
        self.move(x, y)

    def _contains_global(self, gp: Any) -> bool:
        origin = self.mapToGlobal(QPoint(0, 0))
        return QRect(origin, self.size()).contains(gp)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._loading_key = None

    def eventFilter(self, obj: Any, event: Any) -> bool:
        # 监听全局鼠标按下：若点在弹窗之外，则自动隐藏（无关闭按钮）
        if event.type() == QEvent.MouseButtonPress and self.isVisible():
            gp = event.globalPos()
            target = QApplication.widgetAt(gp)
            on_self = target is not None and (
                target is self or self.isAncestorOf(target)
            )
            if not on_self and not self._contains_global(gp):
                self.hide()
        return super().eventFilter(obj, event)
