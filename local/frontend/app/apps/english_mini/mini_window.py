"""英语小窗主类（紧凑版，复用 compact_widgets）。

只保留用户需要的五块功能：今日计划 / 单词书（过滤+学习） / 阅读 / 听力 / 查词收藏。
阅读/听力/学习依赖较重模块，全部惰性导入，缺失时该 tab 显示提示而非崩溃。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, Optional

from PySide2.QtCore import QEvent, QPoint, QSettings, Qt, QTimer, Signal
from PySide2.QtGui import QIcon, QPixmap, QCursor
from PySide2.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QStackedWidget,
    QSizeGrip,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QMenu,
)

from app.apps.english_learning import favorite_actions as fav
from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup
from app.apps.english_learning.widgets.daily_plan_view import ComprehensiveDailyPlanPage
from app.apps.english_learning.widgets.compact_widgets import (
    DictMiniWidget,
    WordBookMiniWidget,
    _wrap_scroll,
)


_BG = "#0b1220"
_PRIMARY = "#2563eb"
_ACCENT = "#60a5fa"
_MUTED = "#94a3b8"
_TEXT = "#e2e8f0"
_BORDER = "#334155"
_SETTINGS_ORG = "PersonalTools"
_SETTINGS_APP = "EnglishMini"
_KEY_GEOMETRY = "mini/window_geometry"


class EnglishMiniWindow(QWidget):
    """英语小窗主类（紧凑版）。"""

    word_added = Signal(dict)

    def __init__(self, workspace: Dict[str, Any], storage, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._storage = storage

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, False)
        self.setMinimumSize(760, 520)
        self.resize(980, 700)
        self.setStyleSheet(
            f"EnglishMiniWindow {{ background:{_BG}; border:1px solid {_BORDER}; border-radius:12px; }}"
        )
        self._drag_pos: Optional[QPoint] = None
        self._edge_resize = False
        self._edge_mask = 0
        self._edge_last = QPoint()
        self._geom_restored = False
        self._geom_persist_timer = QTimer(self)
        self._geom_persist_timer.setSingleShot(True)
        self._geom_persist_timer.setInterval(900)
        self._geom_persist_timer.timeout.connect(self._flush_geometry_persist)

        self._popup = MiniDictPopup()
        self._popup.set_workspace(workspace, on_save=self._save)
        self._popup.favorite_toggled.connect(self._on_popup_fav)

        self._global_selector = None
        self._hotkey = None

        self._build_ui()
        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(18, 18)
        self._grip.raise_()
        self._setup_tray()
        self._setup_hotkeys()

    # ---------- 保存 ----------
    def _save(self) -> None:
        try:
            saver = getattr(self._storage, "save_english_learning_workspace", None)
            if callable(saver):
                saver(self._ws)
                return
            self._storage.save(self._ws)
        except Exception:  # noqa: BLE001
            pass

    # ---------- 查词 / 划词 ----------
    def lookup_word(self, lemma: str) -> None:
        try:
            self._popup.lookup_and_show(lemma, QCursor.pos())
        except Exception:  # noqa: BLE001
            pass

    def _on_popup_fav(self, word: Any, fav_type: str) -> None:
        lemma = (word.get("lemma") if isinstance(word, dict) else None) or ""
        if not lemma:
            return
        shell = word if isinstance(word, dict) else None
        new_word = fav.set_word_favorite_state(
            self._ws,
            lemma,
            fav_type,
            fav_source="search",
            word_shell=shell,
        )
        self._save()
        self.word_added.emit(new_word)

    def _on_popup_favorite(self, word: Any, fav_type: str) -> None:
        """划词弹窗沿父级查找的收藏入口，与本窗口查词弹窗同一条保存路径。"""
        self._on_popup_fav(word, fav_type)

    def selector_enabled(self) -> bool:
        return self._global_selector is not None and self._global_selector.enabled

    def toggle_selector(self) -> None:
        if self._global_selector is None:
            try:
                from app.apps.english_mini.global_selector import GlobalSelector

                self._global_selector = GlobalSelector(self._ws, self, on_save=self._save)
                self._global_selector.favorite_toggled.connect(self._on_popup_fav)
            except Exception:  # noqa: BLE001
                return
        if self.selector_enabled():
            self._global_selector.disable()
        else:
            self._global_selector.enable()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(4)

        title_bar = QHBoxLayout()
        title = QLabel("🇬🇧 英语")
        title.setStyleSheet(f"color:{_ACCENT}; font-size:" + str(FONT_XS) + "px; font-weight:bold;")
        title_bar.addWidget(title, 1)
        self._btn_hide = QPushButton("—")
        self._btn_hide.setFixedSize(24, 24)
        self._btn_hide.setStyleSheet(
            f"QPushButton {{ background:{_BORDER}; color:white; border:none; border-radius:4px; }}"
        )
        self._btn_hide.clicked.connect(self.hide)
        title_bar.addWidget(self._btn_hide)
        self._btn_close = QPushButton("×")
        self._btn_close.setFixedSize(24, 24)
        self._btn_close.setStyleSheet(
            "QPushButton { background:#ef4444; color:white; border:none; border-radius:4px; }"
        )
        self._btn_close.clicked.connect(self._on_close)
        title_bar.addWidget(self._btn_close)
        root.addLayout(title_bar)

        tabs = QTabWidget()
        self._tabs = tabs
        self._tab_ids = ["today", "wordbook", "reading", "intake", "lookup"]
        tabs.setStyleSheet(
            "QTabWidget::pane { border:1px solid #334155; border-radius:6px; }"
            "QTabBar::tab { background:#0f172a; color:#94a3b8; padding:5px 8px; border-radius:4px; font-size:" + str(FONT_XS) + "px; }"
            "QTabBar::tab:selected { background:#2563eb; color:white; }"
        )

        dp = ComprehensiveDailyPlanPage(self._ws, self._save, compact=True)
        tabs.addTab(dp, "今日计划")

        wb = WordBookMiniWidget(self._ws, self._save, on_lookup=self.lookup_word)
        wb.word_added.connect(self.word_added.emit)
        tabs.addTab(wb, "单词书")

        tabs.addTab(self._build_placeholder_tab(self._build_reading), "阅读")

        from app.apps.english_learning.widgets.knowledge_intake import KnowledgeIntakePage

        tabs.addTab(KnowledgeIntakePage(self._ws, self._save), "知识收录")

        dt = DictMiniWidget(
            self._ws,
            self._save,
            on_lookup=self.lookup_word,
            on_toggle_selector=self.toggle_selector,
            selector_state=self.selector_enabled,
        )
        dt.word_added.connect(self.word_added.emit)
        tabs.addTab(dt, "查词")

        self._stack = QStackedWidget()
        self._stack.addWidget(tabs)
        root.addWidget(self._stack, 1)
        self._watch_edges(self)

    def open_word_link_page(self, kind: str, lemma: str = "", group_id: str = "") -> None:
        """查词页的加入组在小窗里打开，不另开窗口。"""
        from app.apps.english_learning.widgets.word_link_panel import WordLinkNavigator

        if not hasattr(self, "_link_nav"):
            self._link_nav = WordLinkNavigator(
                self._stack,
                self._ws,
                self._save,
                on_return=self._after_word_link_page,
            )
        self._link_nav.open(kind, lemma, group_id)

    def _after_word_link_page(self) -> None:
        from app.apps.english_learning.widgets.word_link_panel import WordLinkButtons

        for buttons in self.findChildren(WordLinkButtons):
            buttons.reload()

    def apply_tab_access(self, allowed) -> None:
        """None 表示四个标签都在。名单之外的标签藏起来。"""
        tabs = getattr(self, "_tabs", None)
        if tabs is None or not hasattr(tabs, "setTabVisible"):
            return
        ids = list(getattr(self, "_tab_ids", []))
        if allowed is None:
            for index in range(min(tabs.count(), len(ids))):
                tabs.setTabVisible(index, True)
            return
        allow = {str(tab) for tab in allowed}
        first = None
        for index, tab_id in enumerate(ids):
            show = tab_id in allow
            tabs.setTabVisible(index, show)
            if show and first is None:
                first = index
        current = tabs.currentIndex()
        current_id = ids[current] if 0 <= current < len(ids) else ""
        if current_id not in allow and first is not None:
            tabs.setCurrentIndex(first)

    # ---------- 惰性 tab ----------
    def _build_placeholder_tab(self, builder) -> QWidget:
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(0, 0, 0, 0)
        v.addStretch(1)
        from PySide2.QtCore import QTimer

        QTimer.singleShot(0, lambda: self._realize_tab(holder, builder))
        return holder

    def _realize_tab(self, holder: QWidget, builder) -> None:
        try:
            widget = builder()
        except Exception as e:  # noqa: BLE001
            msg = QLabel(f"该模块加载失败：{e}")
            msg.setStyleSheet(f"color:{_MUTED}; font-size:" + str(FONT_XS) + "px;")
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            widget = msg
        while holder.layout().count():
            it = holder.layout().takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        if isinstance(widget, QLabel) or widget.__class__.__name__ == "ReadingListeningApp":
            holder.layout().addWidget(widget, 1)
        else:
            holder.layout().addWidget(_wrap_scroll(widget))
        self._watch_edges(holder)

    def _build_reading(self) -> QWidget:
        from app.apps.english_learning.widgets.reading_app import ReadingListeningApp

        return ReadingListeningApp(self._ws, on_save=self._save)

    # ---------- 系统托盘 ----------
    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(self)
        pix = QPixmap(32, 32)
        pix.fill(Qt.darkGreen)
        self._tray.setIcon(QIcon(pix))
        self._tray.setToolTip("英语")
        menu = QMenu()
        act_show = menu.addAction("显示小窗")
        act_sel = menu.addAction("启用划词")
        menu.addSeparator()
        act_quit = menu.addAction("退出")
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        act_show.triggered.connect(self.show_normal)
        act_sel.triggered.connect(self.toggle_selector)
        act_quit.triggered.connect(self._on_close)
        self._tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self.show_normal()

    def show_normal(self) -> None:
        if not self._geom_restored:
            self._restore_geometry()
            self._geom_restored = True
        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if not self._geom_restored:
            self._restore_geometry()
            self._geom_restored = True

    def _restore_geometry(self) -> None:
        raw = QSettings(_SETTINGS_ORG, _SETTINGS_APP).value(_KEY_GEOMETRY)
        if not isinstance(raw, (list, tuple)) or len(raw) != 4:
            return
        try:
            x, y, w, h = (int(raw[0]), int(raw[1]), int(raw[2]), int(raw[3]))
        except (TypeError, ValueError):
            return
        if w >= self.minimumWidth() and h >= self.minimumHeight():
            self.setGeometry(x, y, w, h)

    def _schedule_geometry_persist(self) -> None:
        self._geom_persist_timer.start()

    def _flush_geometry_persist(self) -> None:
        g = self.geometry()
        QSettings(_SETTINGS_ORG, _SETTINGS_APP).setValue(
            _KEY_GEOMETRY, [g.x(), g.y(), g.width(), g.height()]
        )

    # ---------- 热键 ----------
    def _setup_hotkeys(self) -> None:
        try:
            from app.apps.english_mini.hotkey_manager import HotkeyManager

            self._hotkey = HotkeyManager(self)
            if self._hotkey.is_available():
                self._hotkey.hotkey_triggered.connect(self._on_hotkey)
                self._hotkey.register("toggle_mini", "ctrl+alt+e")
        except Exception:  # noqa: BLE001
            self._hotkey = None

    def _on_hotkey(self, name: str) -> None:
        if name == "toggle_mini":
            if self.isVisible():
                self.hide()
            else:
                self.show_normal()

    # ---------- 拖动 / 拖边改大小 ----------
    _EDGE = 6

    def _watch_edges(self, root: QWidget) -> None:
        pending = [root]
        pending.extend(root.findChildren(QWidget))
        for w in pending:
            if bool(w.property("_mini_edge")):
                continue
            w.setProperty("_mini_edge", True)
            w.setMouseTracking(True)
            w.installEventFilter(self)
            view = getattr(w, "viewport", None)
            if callable(view):
                vp = view()
                if isinstance(vp, QWidget) and not bool(vp.property("_mini_edge")):
                    vp.setProperty("_mini_edge", True)
                    vp.setMouseTracking(True)
                    vp.installEventFilter(self)

    def _hit_edges(self, global_pos: QPoint) -> int:
        """只认贴着窗口边的一圈。窗口外的查词卡片不算在拖边上。"""
        local = self.mapFromGlobal(global_pos)
        m = self._EDGE
        x, y = local.x(), local.y()
        w, h = self.width(), self.height()
        if x < -m or y < -m or x > w + m or y > h + m:
            return 0
        edges = 0
        if x <= m:
            edges |= 1
        if x >= w - m:
            edges |= 2
        if y <= m:
            edges |= 4
        if y >= h - m:
            edges |= 8
        return edges

    def _on_dict_popup(self, watched) -> bool:
        w = watched if isinstance(watched, QWidget) else None
        while w is not None:
            if isinstance(w, MiniDictPopup):
                return True
            w = w.parentWidget()
        return False

    def _cursor_for_edges(self, edges: int):
        left, right, top, bottom = edges & 1, edges & 2, edges & 4, edges & 8
        if (top and left) or (bottom and right):
            return Qt.SizeFDiagCursor
        if (top and right) or (bottom and left):
            return Qt.SizeBDiagCursor
        if left or right:
            return Qt.SizeHorCursor
        if top or bottom:
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def _begin_edge_resize(self, global_pos: QPoint) -> bool:
        edges = self._hit_edges(global_pos)
        if not edges:
            return False
        self._edge_resize = True
        self._drag_pos = None
        self._edge_mask = edges
        self._edge_last = global_pos
        return True

    def _apply_edge_resize(self, global_pos: QPoint) -> None:
        d = global_pos - self._edge_last
        self._edge_last = global_pos
        g = self.geometry()
        x, y, w, h = g.x(), g.y(), g.width(), g.height()
        e = self._edge_mask
        if e & 1:
            x += d.x()
            w -= d.x()
        if e & 2:
            w += d.x()
        if e & 4:
            y += d.y()
            h -= d.y()
        if e & 8:
            h += d.y()
        self.setGeometry(x, y, max(self.minimumWidth(), w), max(self.minimumHeight(), h))

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if self._on_dict_popup(watched):
            return False
        if event.type() == QEvent.ChildAdded and hasattr(event, "child"):
            child = event.child()
            if isinstance(child, QWidget):
                self._watch_edges(child)
        if watched is self or not hasattr(event, "globalPos"):
            return super().eventFilter(watched, event)
        gp = event.globalPos()
        et = event.type()
        if et == QEvent.MouseButtonPress and hasattr(event, "button"):
            if event.button() == Qt.LeftButton and self._begin_edge_resize(gp):
                return True
        elif et == QEvent.MouseMove:
            if self._edge_resize and event.buttons() & Qt.LeftButton:
                self._apply_edge_resize(gp)
                return True
            if not event.buttons():
                edges = self._hit_edges(gp)
                if edges:
                    cur = self._cursor_for_edges(edges)
                    self.setCursor(cur)
                    watched.setCursor(cur)
                elif not self._edge_resize:
                    shape = watched.cursor().shape()
                    if shape in (
                        Qt.SizeHorCursor,
                        Qt.SizeVerCursor,
                        Qt.SizeFDiagCursor,
                        Qt.SizeBDiagCursor,
                    ):
                        watched.unsetCursor()
                    self.unsetCursor()
        elif et == QEvent.MouseButtonRelease and hasattr(event, "button"):
            if event.button() == Qt.LeftButton and self._edge_resize:
                self._edge_resize = False
                self._schedule_geometry_persist()
                return True
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._begin_edge_resize(event.globalPos()):
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._edge_resize and event.buttons() & Qt.LeftButton:
            self._apply_edge_resize(event.globalPos())
            event.accept()
            return
        if event.buttons() == Qt.LeftButton and self._drag_pos:
            self.move(event.globalPos() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: D401
        self._edge_resize = False
        self._drag_pos = None

    def moveEvent(self, event) -> None:  # type: ignore[override]
        super().moveEvent(event)
        if self._geom_restored:
            self._schedule_geometry_persist()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if hasattr(self, "_grip"):
            self._grip.move(self.width() - 18, self.height() - 18)
            self._grip.raise_()
        if self._geom_restored:
            self._schedule_geometry_persist()

    # ---------- 关闭 ----------
    def _on_close(self) -> None:
        if self._global_selector and self._global_selector.enabled:
            self._global_selector.disable()
        if self._hotkey is not None:
            try:
                self._hotkey.unregister_all()
            except Exception:  # noqa: BLE001
                pass
        if self._tray:
            self._tray.hide()
        self.close()
