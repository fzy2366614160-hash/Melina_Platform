"""全球信息观察系统（洞察天下）— MVP 三栏 UI：分类树 | 信息流 | 详情分析。"""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timedelta
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Set

from app.common.backend_http_base import backend_http_base
from app.common.http_client import BackendHttpClient
from PySide2.QtCore import Qt, QSettings, QSize, QThread, QTimer, QUrl, Signal
from PySide2.QtGui import QColor, QDesktopServices, QPixmap
from PySide2.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from app.apps.global_observatory.display import format_desktop_summary
from app.apps.global_observatory.logic import (
    category_paths,
    descendant_category_ids,
    filter_by_level,
    filter_items,
    filter_items_within_hours,
    item_count_for_tree_node,
    sort_items,
)
from app.apps.global_observatory.display import (
    apply_source_hourly_display_cap,
    ceiling_label,
    dedupe_ai_summary_lines,
    item_accent_border,
    layer_label,
    stance_view,
)
from app.apps.global_observatory import theme as go_theme
from app.apps.global_observatory.subscriptions import (
    load_subscriptions_file,
    min_fetch_interval_minutes,
)
from app.common.storage import JsonStorage
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_PAGE, FONT_XS, font, label_css

ROLE_CAT_ID = Qt.UserRole + 210
ALL_SENTINEL = "__all__"
_FEED_DISPLAY_MAX = 100
_SETTINGS_ORG = "LLM"
_SETTINGS_APP = "news"


class _LoadObservatoryThread(QThread):
    """从后端/本地加载 global_observatory 全量数据（不触发 RSS）。"""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, storage: JsonStorage) -> None:
        super().__init__()
        self._storage = storage

    def run(self) -> None:  # type: ignore[override]
        try:
            data = self._storage.load_global_observatory()
            self.done.emit(data if isinstance(data, dict) else {})
        except Exception as e:  # noqa: BLE001 — 线程内需兜底
            self.failed.emit(str(e))


class _PostObservatoryRefreshThread(QThread):
    """触发后端抓取 RSS 并入库。"""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, base_url: str, timeout_sec: float = 420.0) -> None:
        super().__init__()
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = max(5.0, float(timeout_sec))

    def run(self) -> None:  # type: ignore[override]
        url = f"{self._base_url}/api/global-observatory/refresh"
        req = urllib.request.Request(url=url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else {}
                self.done.emit(data if isinstance(data, dict) else {})
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as e:
            self.failed.emit(str(e))


class _FetchStatusPollThread(QThread):
    """后台轮询抓取状态，避免主线程同步 HTTP 卡顿。"""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, base_url: str, timeout_sec: float = 3.0) -> None:
        super().__init__()
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = max(1.0, float(timeout_sec))

    def run(self) -> None:  # type: ignore[override]
        url = f"{self._base_url}/api/global-observatory/status"
        req = urllib.request.Request(url=url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_sec) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw else {}
                self.done.emit(data if isinstance(data, dict) else {})
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as e:
            self.failed.emit(str(e))


class _SummaryThread(QThread):
    """读取观察库总结。不触发刷新。"""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, base_url: str, timeout_sec: float = 8.0) -> None:
        super().__init__()
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = max(1.0, float(timeout_sec))

    def run(self) -> None:  # type: ignore[override]
        try:
            data = BackendHttpClient(self._base_url, timeout_sec=self._timeout_sec).request_json(
                "GET",
                "/api/global-observatory/summary",
                timeout_sec=self._timeout_sec,
            )
            self.done.emit(data if isinstance(data, dict) else {})
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class _SaveObservatoryThread(QThread):
    done = Signal()
    failed = Signal(str)

    def __init__(self, storage: JsonStorage, data: Dict[str, Any]) -> None:
        super().__init__()
        self._storage = storage
        self._data = data

    def run(self) -> None:  # type: ignore[override]
        try:
            self._storage.save_global_observatory(self._data)
            self.done.emit()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class _ThumbLoadThread(QThread):
    done = Signal(str, object)  # url, bytes|None

    def __init__(self, url: str, size: int = 72) -> None:
        super().__init__()
        self._url = (url or "").strip()
        self._size = int(size)

    def run(self) -> None:  # type: ignore[override]
        if not self._url:
            self.done.emit(self._url, None)
            return
        try:
            req = urllib.request.Request(
                self._url,
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Accept": "image/*,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=2.8) as resp:
                data = resp.read()
            if not data:
                self.done.emit(self._url, None)
                return
            self.done.emit(self._url, data)
        except Exception:
            self.done.emit(self._url, None)


class _FeedRow(QWidget):
    """VSCode 风格信息流行：左侧 4px 类型色条 + 三行文本。"""

    clicked = Signal(str)

    def __init__(self, item: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("obsFeedRow")
        self._nid = str(item.get("id", ""))
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(76)
        self._accent = item_accent_border(item)
        self._selected = False
        self._hover = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._bar = QFrame()
        self._bar.setFixedWidth(4)
        self._bar.setStyleSheet(f"background:{self._accent}; border:none;")
        root.addWidget(self._bar)

        body = QVBoxLayout()
        body.setContentsMargins(12, 8, 12, 8)
        body.setSpacing(3)

        title = QLabel(str(item.get("title", "无标题")))
        title.setWordWrap(True)
        title.setMaximumHeight(52)
        title.setStyleSheet(label_css(FONT_BODY, go_theme.TEXT, weight=600))
        title.setToolTip(str(item.get("title", "")))

        summary_full = str(item.get("summary", "") or "")
        summary_short = (summary_full[:96] + "…") if len(summary_full) > 96 else summary_full
        summ = QLabel(summary_short or "—")
        summ.setWordWrap(False)
        summ.setToolTip(summary_full)
        summ.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED))

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        ms = item.get("merged_sources") if isinstance(item.get("merged_sources"), list) else []
        src_hint = " / ".join(str(s) for s in ms[:3]) if ms else str(item.get("source", "") or "")
        if ms and len(ms) > 3:
            src_hint += "…"
        parts = [str(item.get("time_display", "") or ""), src_hint]
        layer_name = layer_label(str(item.get("layer_id") or ""))
        if layer_name:
            parts.append(layer_name)
        hit_words = [str(x) for x in (item.get("matched_keywords") or []) if str(x).strip()]
        if hit_words:
            parts.append("、".join(hit_words[:3]))
        tags = [str(t) for t in (item.get("tags") or [])[:3] if t]
        score = float(item.get("score", 0) or 0)
        meta_text = "  ·  ".join(p for p in parts if p)
        meta_lbl = QLabel(meta_text)
        meta_lbl.setToolTip(meta_text)
        meta_lbl.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        meta_row.addWidget(meta_lbl, 1)
        for tg in tags:
            chip = QLabel(str(tg))
            chip.setStyleSheet(label_css(FONT_XS, self._accent, extra="padding:0 2px;"))
            meta_row.addWidget(chip, 0)
        if score > 0:
            sc = QLabel(f"★ {score:.1f}")
            sc.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
            meta_row.addWidget(sc, 0)
        meta_row.addStretch(1)

        body.addWidget(title)
        body.addWidget(summ)
        body.addLayout(meta_row)
        root.addLayout(body, 1)
        self.apply_selected(False)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._nid)
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._hover = True
        self._apply_row_state()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hover = False
        self._apply_row_state()
        super().leaveEvent(event)

    def apply_selected(self, on: bool) -> None:
        self._selected = on
        self._apply_row_state()

    def _apply_row_state(self) -> None:
        self.setProperty("selected", "true" if self._selected else "false")
        self.setProperty("hovered", "true" if self._hover and not self._selected else "false")
        st = self.style()
        st.unpolish(self)
        st.polish(self)
        self.update()


class GlobalObservatoryWindow(QDialog):
    """嵌入主窗口时使用 Qt.Widget 标志。"""

    def __init__(
        self,
        data: Dict[str, Any],
        storage: JsonStorage,
        parent=None,
        embedded: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("洞察天下 — 全球信息观察系统")
        self.resize(1500, 860)
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self._data = data
        self._storage = storage
        self._roots: List[Dict[str, Any]] = data.setdefault("roots", [])
        self._items: List[Dict[str, Any]] = data.setdefault("items", [])
        self._active_lens_id = "world-news"
        self._active_lens: Dict[str, Any] = {}
        self._lens_doc: Dict[str, Any] = {}
        self._layer_filter = ""
        self._selected_category = ALL_SENTINEL
        self._cat_filter_ids: Optional[Set[str]] = None
        self._selected_feed_id: Optional[str] = None
        self._sort_mode = "composite"
        self._search_feed = ""
        self._dark = True
        # None：展示库中全部条目；若将来需要可按小时窗口再过滤。
        self._time_window_hours: Optional[float] = None
        self._active_level = "important"
        self._load_thread: Optional[_LoadObservatoryThread] = None
        self._fetch_thread: Optional[_PostObservatoryRefreshThread] = None
        self._summary_thread: Optional[_SummaryThread] = None
        self._image_cache: Dict[str, QPixmap] = {}
        self._detail_thumb_thread: Optional[_ThumbLoadThread] = None
        self._detail_thumb_url: str = ""
        self._detail_thumb_target: Optional[QLabel] = None
        self._spin_frames = ["◐", "◓", "◑", "◒"]
        self._spin_idx = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(120)
        self._spin_timer.timeout.connect(self._tick_spinner)
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(8000)
        self._status_timer.timeout.connect(self._poll_backend_fetch_status)
        self._status_poll_thread: Optional[_FetchStatusPollThread] = None
        self._backend_fetch_running = False
        self._feed_render_timer = QTimer(self)
        self._feed_render_timer.setSingleShot(True)
        self._feed_render_timer.timeout.connect(self._render_feed_chunk)
        self._feed_render_items: List[Dict[str, Any]] = []
        self._feed_render_index = 0
        self._feed_render_batch = 40
        self._feed_render_select_first = False
        self._feed_refresh_debounce = QTimer(self)
        self._feed_refresh_debounce.setSingleShot(True)
        self._feed_refresh_debounce.setInterval(280)
        self._feed_refresh_debounce.timeout.connect(self._refresh_feed_now)
        self._selected_feed_widget: Optional[_FeedRow] = None
        self._items_by_id: Dict[str, Dict[str, Any]] = {}
        self._category_paths_cache: Optional[Dict[str, List[str]]] = None
        self._obs_save_thread: Optional[_SaveObservatoryThread] = None
        self._detail_build_timer = QTimer(self)
        self._detail_build_timer.setSingleShot(True)
        self._detail_build_timer.setInterval(50)
        self._detail_build_timer.timeout.connect(self._build_detail_deferred)
        self._pending_detail_id: Optional[str] = None
        self._auto_fetch_timer = QTimer(self)
        self._auto_fetch_timer.timeout.connect(self._on_scheduled_fetch_data)
        self._fetch_result_silent = False
        self._load_context_initial = False
        self._reload_used_wait_cursor = False
        self._load_lens_into_window(rebuild_combo=False)
        self._sync_auto_fetch_interval()
        self._build_ui()
        self._rebuild_item_index()
        self._auto_fetch_timer.start()
        QTimer.singleShot(0, self._deferred_init_content)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        self._status_timer.start()
        self._poll_backend_fetch_status()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self._status_timer.stop()
        super().hideEvent(event)

    def _deferred_init_content(self) -> None:
        """首次进入：不在主线程拉库；数据为空时在后台载入已处理好的快照。"""
        try:
            self._storage.load_subscriptions()
        except Exception:
            pass
        has_items = any(isinstance(x, dict) for x in self._items)
        if not has_items:
            self._load_context_initial = True
            self._set_reload_loading(True, "载入中…", wait_cursor=False)
            self._start_load_from_db()
        else:
            self._after_load_refresh_ui()
            self._auto_fetch_if_stale()

    def _after_load_refresh_ui(self) -> None:
        self._set_center_loading(False)
        self._rebuild_item_index()
        self._category_paths_cache = None
        self._populate_tree()
        self._refresh_feed(select_first=True)
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)

    def _rebuild_item_index(self) -> None:
        idx: Dict[str, Dict[str, Any]] = {}
        for x in self._items:
            if isinstance(x, dict):
                nid = str(x.get("id", "") or "")
                if nid:
                    idx[nid] = x
        self._items_by_id = idx

    def _get_category_paths(self) -> Dict[str, List[str]]:
        if self._category_paths_cache is None:
            self._category_paths_cache = category_paths(self._roots)
        return self._category_paths_cache

    @staticmethod
    def _parse_iso(ts: str) -> Optional[datetime]:
        s = str(ts or "").strip().replace("Z", "+00:00")
        if not s:
            return None
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            return None

    def _sync_auto_fetch_interval(self) -> None:
        """用启用源的最小抓取间隔驱动定时「获取数据」。"""
        try:
            data = load_subscriptions_file(self._storage.subscriptions_path)
            mins = min_fetch_interval_minutes(
                list(data.get("subscriptions") or []),
                lens_id=str(getattr(self, "_active_lens_id", "") or "") or None,
            )
        except Exception:
            mins = 30
        mins = max(5, int(mins))
        self._auto_fetch_interval_min = mins
        self._auto_fetch_timer.setInterval(mins * 60 * 1000)

    def _lens_module(self):
        from app.common.shared_modules import load

        return load("observatory_lens")

    def _load_lens_into_window(self, *, rebuild_combo: bool = False) -> None:
        try:
            mod = self._lens_module()
            doc = mod.load_lenses(self._storage.lenses_path)
            lens = mod.active_lens(doc)
        except Exception:
            return
        self._lens_doc = doc
        self._active_lens = lens
        self._active_lens_id = str(lens.get("id") or "world-news")
        self._roots = copy.deepcopy(list(lens.get("categories") or []))
        self._category_paths_cache = None
        if rebuild_combo:
            self._refill_lens_combo()

    def _refill_lens_combo(self) -> None:
        combo = getattr(self, "lens_combo", None)
        if combo is None:
            return
        combo.blockSignals(True)
        combo.clear()
        for lens in (self._lens_doc.get("lenses") or []):
            if isinstance(lens, dict):
                combo.addItem(str(lens.get("name") or "未命名"), str(lens.get("id") or ""))
        index = combo.findData(self._active_lens_id)
        if index >= 0:
            combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _on_lens_changed(self, _idx: int) -> None:
        combo = self.lens_combo
        lid = str(combo.currentData() or "")
        if not lid or lid == self._active_lens_id:
            return
        try:
            mod = self._lens_module()
            doc = mod.load_lenses(self._storage.lenses_path)
            doc["active_lens_id"] = lid
            mod.save_lenses(self._storage.lenses_path, doc)
        except Exception as exc:
            QMessageBox.warning(self, "望远镜", f"切换失败：{exc}")
            self._refill_lens_combo()
            return
        self._selected_category = ALL_SENTINEL
        self._layer_filter = ""
        if getattr(self, "layer_combo", None) is not None:
            self.layer_combo.blockSignals(True)
            self.layer_combo.setCurrentIndex(0)
            self.layer_combo.blockSignals(False)
        self._load_lens_into_window(rebuild_combo=False)
        self._sync_auto_fetch_interval()
        self._populate_tree()
        self._refresh_feed(select_first=False)
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)

    def _on_layer_changed(self, _idx: int) -> None:
        self._layer_filter = str(self.layer_combo.currentData() or "")
        self._schedule_refresh_feed()

    def _auto_fetch_if_stale(self) -> None:
        last_at = str(self._data.get("last_refresh_at", "") or "")
        dt = self._parse_iso(last_at)
        mins = int(getattr(self, "_auto_fetch_interval_min", 30) or 30)
        if dt is None:
            self._start_fetch_data_thread(silent=True)
            return
        now = datetime.now(dt.tzinfo) if dt.tzinfo is not None else datetime.now()
        if now - dt >= timedelta(minutes=mins):
            self._start_fetch_data_thread(silent=True)

    @staticmethod
    def _main_qss() -> str:
        return go_theme.dark_main_qss()

    def _build_ui(self) -> None:
        self.setStyleSheet(self._main_qss())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        brand = QVBoxLayout()
        t1 = QLabel("洞察天下")
        t1.setStyleSheet(go_theme.brand_title_css())
        t2 = QLabel("你的个人信息雷达")
        t2.setStyleSheet(go_theme.brand_sub_css())
        brand.addWidget(t1)
        brand.addWidget(t2)
        top.addLayout(brand, 0)
        self.lens_combo = QComboBox()
        self.lens_combo.setMinimumWidth(168)
        self.lens_combo.setToolTip("切换望远镜。只显示这一关注点的条目，不重新抓取。")
        self._refill_lens_combo()
        self.lens_combo.currentIndexChanged.connect(self._on_lens_changed)
        top.addWidget(self.lens_combo, 0)
        self.top_search = QLineEdit()
        self.top_search.setPlaceholderText("搜索当前望远镜的标题、摘要…")
        self.top_search.textChanged.connect(self._on_top_search)
        top.addWidget(self.top_search, 1)
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.setToolTip("仅从本地库重载已处理好的数据（不触发 RSS / AI）")
        self.btn_refresh.clicked.connect(self._on_reload_from_database)
        self.btn_fetch_data = QPushButton("获取数据")
        self.btn_fetch_data.setToolTip(
            "从网络拉取 RSS、AI 分析与入库；自动周期取「信息源」中启用源的最小抓取间隔"
        )
        self.btn_fetch_data.clicked.connect(self._on_fetch_data_clicked)
        self.btn_refresh_logs = QPushButton("查询记录")
        self.btn_refresh_logs.clicked.connect(self._show_refresh_history)
        self.btn_summary = QPushButton("总结")
        self.btn_summary.setToolTip("按政治、经济金融、科技、其他、小科技总结近几天已存新闻。不触发刷新。")
        self.btn_summary.clicked.connect(self._on_summary_clicked)
        btn_filter = QPushButton("筛选")
        btn_filter.setToolTip("与左侧搜索一致，聚焦信息流")
        btn_filter.clicked.connect(lambda: self.feed_search.setFocus(Qt.OtherFocusReason))
        self.btn_settings = QPushButton("望远镜")
        self.btn_settings.setToolTip("编辑当前关注点、分类树和数据源")
        self.btn_settings.clicked.connect(self._open_lens_editor)
        for b in (self.btn_refresh, self.btn_fetch_data, self.btn_refresh_logs, self.btn_summary, btn_filter, self.btn_settings):
            b.setStyleSheet(go_theme.btn_qss())
        top.addWidget(self.btn_refresh, 0)
        top.addWidget(self.btn_fetch_data, 0)
        top.addWidget(self.btn_refresh_logs, 0)
        top.addWidget(self.btn_summary, 0)
        top.addWidget(btn_filter, 0)
        top.addWidget(self.btn_settings, 0)
        self.loading_label = QLabel("")
        self.loading_label.setStyleSheet(go_theme.loading_css())
        self.loading_label.setVisible(False)
        top.addWidget(self.loading_label, 0)
        self._busy_progress = QProgressBar(self)
        self._busy_progress.setRange(0, 0)
        self._busy_progress.setTextVisible(False)
        self._busy_progress.setFixedHeight(6)
        self._busy_progress.setFixedWidth(120)
        self._busy_progress.setVisible(False)
        top.addWidget(self._busy_progress, 0)
        outer.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        self._content_split = split
        split.setHandleWidth(2)
        split.setChildrenCollapsible(False)
        split.setStyleSheet(
            f"QSplitter::handle {{ background: {go_theme.BORDER}; width: 2px; }}"
            f"QSplitter::handle:hover {{ background: {go_theme.PRIMARY}; }}"
        )
        split.splitterMoved.connect(self._persist_splitter_sizes)

        # —— 左：内容分类树（由 AI/数据维护，非 RSS 分组）——
        left = QWidget()
        left.setMinimumWidth(200)
        left.setMaximumWidth(360)
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(16, 12, 8, 16)
        left_l.setSpacing(12)
        head_row = QHBoxLayout()
        head = QLabel("内容分类")
        head.setStyleSheet(label_css(FONT_BODY, go_theme.DIM, weight=500))
        head_row.addWidget(head, 1)
        cat_hint = QLabel("在「望远镜」中编辑")
        cat_hint.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        head_row.addWidget(cat_hint, 0)
        left_l.addLayout(head_row)
        self.tree_search = QLineEdit()
        self.tree_search.setPlaceholderText("搜索分类…")
        self.tree_search.textChanged.connect(self._on_tree_search)
        left_l.addWidget(self.tree_search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.currentItemChanged.connect(self._on_tree_changed)
        left_l.addWidget(self.tree, 1)
        self.chk_dark = QCheckBox("深色模式")
        self.chk_dark.setChecked(True)
        self.chk_dark.toggled.connect(self._on_dark_toggle)
        self.chk_dark.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        left_l.addWidget(self.chk_dark)
        split.addWidget(left)

        # —— 中：信息流（VSCode 列表） ——
        mid = QWidget()
        mid_l = QVBoxLayout(mid)
        mid_l.setContentsMargins(8, 12, 16, 16)
        mid_l.setSpacing(8)
        bar = QHBoxLayout()
        self.feed_title = QLabel("全部信息")
        self.feed_title.setStyleSheet(label_css(FONT_EMPH, go_theme.TEXT, weight=700))
        self.feed_level_tag = QLabel("（重要）")
        self.feed_level_tag.setStyleSheet(label_css(FONT_XS, go_theme.DIM, extra="padding-left:6px;"))
        self.feed_count = QLabel("0")
        self.feed_count.setStyleSheet(label_css(FONT_XS, go_theme.DIM, extra="padding-left:8px;"))
        bar.addWidget(self.feed_title, 0)
        bar.addWidget(self.feed_level_tag, 0)
        bar.addWidget(self.feed_count, 0)
        bar.addStretch(1)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("综合排序（重要性+时间）", "composite")
        self.sort_combo.addItem("按重要性", "score")
        self.sort_combo.addItem("按时间", "time")
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        bar.addWidget(self.sort_combo, 0)
        mid_l.addLayout(bar)
        self.feed_search = QLineEdit()
        self.feed_search.setPlaceholderText("在当前分类下筛选…")
        self.feed_search.textChanged.connect(self._on_feed_search)
        mid_l.addWidget(self.feed_search)
        self.layer_combo = QComboBox()
        self.layer_combo.addItem("全部层", "")
        for layer_id, layer_name in (
            ("academic", "学术源头"),
            ("oss", "开源工程"),
            ("vendor", "厂商与大会"),
            ("community", "社区与公众号"),
        ):
            self.layer_combo.addItem(layer_name, layer_id)
        self.layer_combo.setToolTip("按来源层筛选。旧条目没有层，只在「全部层」里出现。")
        self.layer_combo.currentIndexChanged.connect(self._on_layer_changed)
        mid_l.addWidget(self.layer_combo, 0)
        self.level_bar = QTabBar()
        for lab in ("重要新闻", "普通信息", "低价值信息"):
            self.level_bar.addTab(lab)
        self.level_bar.setExpanding(False)
        self.level_bar.currentChanged.connect(self._on_level_tab_changed)
        mid_l.addWidget(self.level_bar)
        self.feed_list = QListWidget()
        self.feed_list.setSpacing(0)
        self.feed_list.setUniformItemSizes(True)
        self.feed_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.feed_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.feed_list.customContextMenuRequested.connect(self._feed_context_menu)
        mid_l.addWidget(self.feed_list, 1)
        split.addWidget(mid)

        # —— 右：Notion 风详情 ——
        right = QScrollArea()
        right.setWidgetResizable(True)
        right.setFrameShape(QFrame.NoFrame)
        right.setStyleSheet(f"background:{go_theme.PAGE}; border:none;")
        self.detail_host = QWidget()
        self.detail_host.setStyleSheet(f"background:{go_theme.PAGE};")
        self.detail_layout = QVBoxLayout(self.detail_host)
        self.detail_layout.setContentsMargins(32, 28, 40, 48)
        self.detail_layout.setSpacing(24)
        right.setWidget(self.detail_host)
        split.addWidget(right)

        self._restore_splitter_sizes(split)
        from app.common.widgets.left_panel_guard import configure_protected_side_splitter

        configure_protected_side_splitter(split, fixed_indices=(0,))
        sizes0 = split.sizes()
        self._locked_left_w = int(sizes0[0]) if sizes0 and sizes0[0] >= 160 else 220
        self._center_loading = QLabel("加载中…")
        self._center_loading.setAlignment(Qt.AlignCenter)
        self._center_loading.setStyleSheet(go_theme.loading_css(bold=True))
        outer.addWidget(self._center_loading, 1)
        outer.addWidget(split, 1)
        self._set_center_loading(True)

    def _persist_splitter_sizes(self, *_args) -> None:
        if not hasattr(self, "_content_split") or self._content_split is None:
            return
        sizes = self._content_split.sizes()
        if not sizes or sum(sizes) <= 0:
            return
        if sizes[0] >= 160:
            self._locked_left_w = int(sizes[0])
        s = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
        s.setValue("observatory/splitter_sizes", sizes)

    def on_shell_right_panel_changed(self, collapsed: bool = False) -> None:
        del collapsed
        from app.common.widgets.left_panel_guard import reapply_splitter_left_width

        reapply_splitter_left_width(
            self._content_split,
            getattr(self, "_locked_left_w", 220),
            left_index=0,
            min_content=240,
        )

    def _restore_splitter_sizes(self, split: QSplitter) -> None:
        s = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
        raw = s.value("observatory/splitter_sizes")
        sizes: Optional[List[int]] = None
        if isinstance(raw, list) and len(raw) == 3:
            try:
                sizes = [max(120, int(x)) for x in raw]
            except (TypeError, ValueError):
                sizes = None
        if sizes:
            split.setSizes(sizes)
        else:
            split.setSizes([220, 560, 640])

    def _set_center_loading(self, on: bool) -> None:
        self._center_loading.setVisible(on)
        self._content_split.setVisible(not on)

    def _items_for_ui(self) -> List[Dict[str, Any]]:
        active = str(getattr(self, "_active_lens_id", "") or "world-news")
        raw = [
            x
            for x in self._items
            if isinstance(x, dict) and str(x.get("lens_id") or "world-news") == active
        ]
        if self._time_window_hours is None:
            return raw
        return filter_items_within_hours(raw, hours=float(self._time_window_hours))

    def _pool_items_before_category(self, *, include_level: bool = True) -> List[Dict[str, Any]]:
        """与卡片区联动的全局池：时间窗 + 搜索 + （可选）分级 + 来源每小时上限。"""
        merged_search = self._search_feed.strip()
        items = filter_items(self._items_for_ui(), category_ids=None, search=merged_search)
        if include_level:
            items = filter_by_level(items, self._active_level)
        items = sort_items(items, "time")
        items = apply_source_hourly_display_cap(items, per_hour=5)
        return items

    def _on_reload_from_database(self) -> None:
        if self._load_thread is not None and self._load_thread.isRunning():
            QMessageBox.information(self, "刷新", "正在刷新中，请稍候。")
            return
        self._load_context_initial = False
        self._set_center_loading(True)
        self._set_reload_loading(True, "刷新中", wait_cursor=True)
        self._start_load_from_db()

    def agent_refresh(self) -> None:
        """Agent refresh_apps 统一刷新（静默从库载入）。"""
        if self._load_thread is not None and self._load_thread.isRunning():
            return
        self._load_context_initial = False
        self._start_load_from_db()

    def _start_load_from_db(self) -> None:
        if self._load_thread is not None and self._load_thread.isRunning():
            return
        initial_snap = bool(self._load_context_initial)
        self._load_thread = _LoadObservatoryThread(self._storage)
        self._load_thread.done.connect(lambda d, ini=initial_snap: self._on_db_load_done(d, initial=ini))
        self._load_thread.failed.connect(self._on_db_load_failed)
        self._load_thread.finished.connect(self._on_db_load_finished)
        self._load_thread.start()

    def _on_fetch_data_clicked(self) -> None:
        self._start_fetch_data_thread(silent=False)

    def _on_scheduled_fetch_data(self) -> None:
        self._start_fetch_data_thread(silent=True)

    def _start_fetch_data_thread(self, *, silent: bool) -> None:
        if self._fetch_thread is not None and self._fetch_thread.isRunning():
            return
        if self._backend_fetch_running:
            if not silent:
                QMessageBox.information(self, "获取数据", "后端正在获取数据，请稍候完成后再试。")
            return
        self._fetch_result_silent = silent
        base = backend_http_base()
        self._fetch_thread = _PostObservatoryRefreshThread(base_url=base, timeout_sec=420.0)
        self._fetch_thread.done.connect(self._on_network_fetch_done)
        self._fetch_thread.failed.connect(self._on_network_fetch_failed)
        self._fetch_thread.finished.connect(self._on_network_fetch_finished)
        self._fetch_thread.start()
        self._sync_fetch_button_ui()

    def _poll_backend_fetch_status(self) -> None:
        if not self.isVisible():
            return
        if self._status_poll_thread is not None and self._status_poll_thread.isRunning():
            return
        self._status_poll_thread = _FetchStatusPollThread(backend_http_base(), timeout_sec=3.0)
        self._status_poll_thread.done.connect(self._on_status_poll_done)
        self._status_poll_thread.failed.connect(lambda _e: None)
        self._status_poll_thread.start()

    def _on_status_poll_done(self, st: Dict[str, Any]) -> None:
        self._backend_fetch_running = bool(st.get("running"))
        self._sync_fetch_button_ui(backend_running=self._backend_fetch_running)

    def _sync_fetch_button_ui(self, backend_running: Optional[bool] = None) -> None:
        if backend_running is None:
            backend_running = self._backend_fetch_running
        local = self._fetch_thread is not None and self._fetch_thread.isRunning()
        busy = bool(backend_running) or local
        self.btn_fetch_data.setEnabled(not busy)
        self.btn_fetch_data.setText("获取数据中" if busy else "获取数据")

    def _set_reload_loading(self, on: bool, text: str = "", *, wait_cursor: bool = True) -> None:
        self.btn_refresh.setEnabled(not on)
        self.loading_label.setVisible(on)
        self._busy_progress.setVisible(on)
        if on:
            self._reload_used_wait_cursor = bool(wait_cursor)
            if wait_cursor:
                QApplication.setOverrideCursor(Qt.WaitCursor)
            self._spin_idx = 0
            self.loading_label.setText(f"{self._spin_frames[self._spin_idx]} {text or '刷新中'}")
            self._spin_timer.start()
        else:
            self._spin_timer.stop()
            self.loading_label.clear()
            self.loading_label.setVisible(False)
            self._busy_progress.setVisible(False)
            if getattr(self, "_reload_used_wait_cursor", False):
                QApplication.restoreOverrideCursor()
            self._reload_used_wait_cursor = False

    def _tick_spinner(self) -> None:
        if not self.loading_label.isVisible():
            return
        txt = self.loading_label.text()
        msg = txt[2:] if len(txt) > 2 else "刷新中"
        self._spin_idx = (self._spin_idx + 1) % len(self._spin_frames)
        self.loading_label.setText(f"{self._spin_frames[self._spin_idx]} {msg}")

    def _on_db_load_done(self, fresh: Dict[str, Any], *, initial: bool) -> None:
        self._data.clear()
        self._data.update(fresh)
        self._roots = self._data.setdefault("roots", [])
        self._items = self._data.setdefault("items", [])
        self._time_window_hours = None
        self._load_context_initial = False
        self._rebuild_item_index()
        self._category_paths_cache = None
        self._after_load_refresh_ui()
        if initial:
            self._auto_fetch_if_stale()

    def _on_db_load_failed(self, err: str) -> None:
        was_initial = self._load_context_initial
        self._load_context_initial = False
        self._set_center_loading(False)
        if was_initial:
            QMessageBox.warning(self, "载入失败", f"无法从数据库载入洞察天下数据：{err}")
        else:
            QMessageBox.warning(self, "刷新失败", f"从数据库载入失败：{err}")

    def _on_db_load_finished(self) -> None:
        self._set_reload_loading(False)
        self._sync_fetch_button_ui()

    def _on_network_fetch_done(self, payload: Dict[str, Any]) -> None:
        stats = payload.get("stats") if isinstance(payload, dict) else None
        # 入库后重新走“从线程读库”避免主线程卡住。
        self._load_context_initial = False
        self._set_center_loading(True)
        self._set_reload_loading(True, "刷新中", wait_cursor=False)
        self._start_load_from_db()
        silent = bool(getattr(self, "_fetch_result_silent", False))
        self._fetch_result_silent = False
        if not silent:
            if isinstance(stats, dict):
                QMessageBox.information(
                    self,
                    "获取数据完成",
                    (
                        f"新增 {int(stats.get('new_count', 0) or 0)} 条，"
                        f"抓取源成功 {int(stats.get('feed_ok', 0) or 0)} / {int(stats.get('feed_total', 0) or 0)}，"
                        f"LLM 分析 {int(stats.get('llm_used', 0) or 0)} 条，"
                        f"总耗时 {int(stats.get('duration_ms', 0) or 0)}ms。"
                    ),
                )
            else:
                QMessageBox.information(self, "获取数据完成", "已更新并重新加载数据。")

    def _on_network_fetch_failed(self, err: str) -> None:
        err_text = str(err)
        if "404" in err_text:
            err_text += "\n\n后端可能仍在旧版本，请重启应用（或重启 python local/run.py）后再试。"
        if "timed out" in err_text.lower():
            err_text += "\n\n提示：本次是客户端等待超时，请查看“查询记录”底部的 debug 日志尾部，定位是 RSS、聚类还是 LLM 阶段超时。"
        silent = bool(getattr(self, "_fetch_result_silent", False))
        self._fetch_result_silent = False
        if not silent:
            QMessageBox.warning(self, "获取数据失败", err_text)

    def _on_network_fetch_finished(self) -> None:
        self._sync_fetch_button_ui()

    def _fetch_refresh_status(self, timeout_sec: float = 20.0) -> Dict[str, Any]:
        base = backend_http_base()
        url = f"{base}/api/global-observatory/status"
        req = urllib.request.Request(url=url, method="GET")
        with urllib.request.urlopen(req, timeout=max(2.0, float(timeout_sec))) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw else {}
            return data if isinstance(data, dict) else {}

    def _on_summary_clicked(self) -> None:
        if self._summary_thread is not None and self._summary_thread.isRunning():
            return
        self.btn_summary.setEnabled(False)
        self._summary_thread = _SummaryThread(backend_http_base(), timeout_sec=8.0)
        self._summary_thread.done.connect(self._on_summary_done)
        self._summary_thread.failed.connect(self._on_summary_failed)
        self._summary_thread.finished.connect(lambda: self.btn_summary.setEnabled(True))
        self._summary_thread.start()

    def _on_summary_done(self, payload: Dict[str, Any]) -> None:
        dlg = QDialog(self)
        dlg.setObjectName("ObservatorySummaryDialog")
        dlg.setWindowTitle("近几天新闻总结")
        dlg.resize(720, 560)
        dlg.setStyleSheet(go_theme.dialog_qss())
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(16, 16, 16, 16)
        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setPlainText(format_desktop_summary(payload))
        body.setFont(font(FONT_BODY))
        lay.addWidget(body, 1)
        close = QPushButton("关闭")
        close.clicked.connect(dlg.accept)
        lay.addWidget(close, 0, Qt.AlignRight)
        dlg.exec_()

    def _on_summary_failed(self, err: str) -> None:
        QMessageBox.warning(self, "总结", f"读不到观察库总结：{err}")

    def _show_refresh_history(self) -> None:
        try:
            status = self._fetch_refresh_status()
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as e:
            QMessageBox.warning(self, "查询记录", f"读取后端状态失败：{e}")
            return
        history = status.get("refresh_history")
        if not isinstance(history, list):
            history = []
        dlg = QDialog(self)
        dlg.setWindowTitle("查询记录（按次查询）")
        dlg.resize(1320, 820)
        lay = QVBoxLayout(dlg)
        top_stats = status.get("stats") if isinstance(status.get("stats"), dict) else {}
        top = QLabel(
            "总体："
            f"最近查询={status.get('last_refresh_at','')}  "
            f"查询网站数量={int(top_stats.get('feed_total', 0) or 0)}  "
            f"成功网站数量={int(top_stats.get('feed_ok', 0) or 0)}  "
            f"粗数据={int(top_stats.get('raw_count', 0) or 0)}  "
            f"去重后={int(top_stats.get('uniq_count', 0) or 0)}  "
            f"候选={int(top_stats.get('candidate_count', 0) or 0)}  "
            f"新增={int(top_stats.get('new_count', 0) or 0)}  "
            f"LLM尝试={int(top_stats.get('llm_used', 0) or 0)}  "
            f"LLM成功={int(top_stats.get('llm_success', 0) or 0)}  "
            f"耗时={int(top_stats.get('duration_ms', 0) or 0)}ms"
        )
        top.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        lay.addWidget(top, 0)

        tabs = QTabWidget()
        recs = [r for r in reversed(history) if isinstance(r, dict)]
        if not recs:
            pg = QWidget()
            pgl = QVBoxLayout(pg)
            pgl.addWidget(QLabel("暂无查询记录。"))
            tabs.addTab(pg, "无记录")
        else:
            for i, rec in enumerate(recs, 1):
                pg = QWidget()
                pgl = QVBoxLayout(pg)
                at = str(rec.get("at", "") or "")
                st = rec.get("stats") if isinstance(rec.get("stats"), dict) else {}
                summary = QLabel(
                    "本次查询："
                    f"时间={at}  "
                    f"查询网站数量={int(st.get('feed_total', 0) or 0)}  "
                    f"成功网站数量={int(st.get('feed_ok', 0) or 0)}  "
                    f"粗数据={int(st.get('raw_count', 0) or 0)}  "
                    f"去重后={int(st.get('uniq_count', 0) or 0)}  "
                    f"候选={int(st.get('candidate_count', 0) or 0)}  "
                    f"新增={int(st.get('new_count', 0) or 0)}  "
                    f"LLM尝试={int(st.get('llm_used', 0) or 0)}  "
                    f"LLM成功={int(st.get('llm_success', 0) or 0)}  "
                    f"耗时={int(rec.get('duration_ms', 0) or 0)}ms"
                )
                summary.setStyleSheet(label_css(FONT_XS, go_theme.TEXT))
                pgl.addWidget(summary, 0)
                sources = rec.get("sources")
                src_rows = [x for x in (sources if isinstance(sources, list) else []) if isinstance(x, dict)]
                table = QTableWidget()
                table.setColumnCount(8)
                table.setHorizontalHeaderLabels(
                    ["来源", "状态", "详情", "耗时(ms)", "获取条数", "URL", "样例标题", "错误信息"]
                )
                table.setRowCount(len(src_rows))
                for r, s in enumerate(src_rows):
                    status_text = "OK" if bool(s.get("ok")) else ("EMPTY" if str(s.get("status", "")) == "empty" else "FAIL")
                    detail_text = str(s.get("status", "") or "")
                    samples = s.get("sample_titles")
                    sample_text = " | ".join(str(x) for x in (samples if isinstance(samples, list) else [])[:3])
                    vals = [
                        str(s.get("name", "") or ""),
                        status_text,
                        detail_text,
                        str(int(s.get("elapsed_ms", 0) or 0)),
                        str(int(s.get("raw_count", 0) or 0)),
                        str(s.get("url", "") or ""),
                        sample_text,
                        str(s.get("error", "") or ""),
                    ]
                    for c, v in enumerate(vals):
                        table.setItem(r, c, QTableWidgetItem(v))
                hh = table.horizontalHeader()
                hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
                hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
                hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
                hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
                hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
                hh.setSectionResizeMode(5, QHeaderView.Stretch)
                hh.setSectionResizeMode(6, QHeaderView.Stretch)
                hh.setSectionResizeMode(7, QHeaderView.Stretch)
                pgl.addWidget(table, 1)
                tabs.addTab(pg, f"查询#{i}")
        lay.addWidget(tabs, 1)

        debug_tail = status.get("debug_tail")
        if isinstance(debug_tail, list) and debug_tail:
            dbg = QPlainTextEdit()
            dbg.setReadOnly(True)
            dbg.setPlainText("\n".join(str(x) for x in debug_tail[-40:]))
            dbg.setFixedHeight(180)
            dbg.setStyleSheet(go_theme.debug_plain_qss())
            lay.addWidget(dbg, 0)
        btn = QPushButton("关闭")
        btn.clicked.connect(dlg.accept)
        lay.addWidget(btn, 0, Qt.AlignRight)
        dlg.exec_()

    def _on_dark_toggle(self, on: bool) -> None:
        self._dark = on
        if on:
            self.setStyleSheet(go_theme.dark_main_qss())
        else:
            self.setStyleSheet(go_theme.light_main_qss())

    def _open_lens_editor(self) -> None:
        from app.apps.global_observatory.lens_editor_dialog import LensEditorDialog

        dlg = LensEditorDialog(self._storage.lenses_path, self._storage.subscriptions_path, self._active_lens_id, self)
        if dlg.exec_() != QDialog.Accepted:
            return
        self._load_lens_into_window(rebuild_combo=True)
        self._selected_category = ALL_SENTINEL
        self._sync_auto_fetch_interval()
        self._populate_tree()
        self._refresh_feed(select_first=False)
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)
        if getattr(dlg, "fetch_after_save", False):
            self._start_fetch_data_thread(silent=False)

    def _feed_context_menu(self, pos) -> None:
        it = self.feed_list.itemAt(pos)
        if not it:
            return
        w = self.feed_list.itemWidget(it)
        if not isinstance(w, _FeedRow):
            return
        item = self._find_item(w._nid)
        if not item:
            return
        menu = QMenu(self)
        url = str(item.get("article_url", "") or "").strip()
        if url:
            menu.addAction("打开原文", lambda u=url: self._open_url(u))
            menu.addAction("复制链接", lambda u=url: self._copy_url(u))
        menu.exec_(self.feed_list.mapToGlobal(pos))

    def _copy_url(self, url: str) -> None:
        from PySide2.QtWidgets import QApplication

        QApplication.clipboard().setText(url)

    def _on_top_search(self, t: str) -> None:
        if self.feed_search.text() != t:
            self.feed_search.blockSignals(True)
            self.feed_search.setText(t)
            self.feed_search.blockSignals(False)
        self._search_feed = t
        self._schedule_refresh_feed()

    def _on_tree_search(self, _t: str) -> None:
        self._apply_tree_filter()

    def _apply_tree_filter(self) -> None:
        q = self.tree_search.text().strip().lower()

        def walk(it: QTreeWidgetItem) -> bool:
            if not q:
                it.setHidden(False)
                for i in range(it.childCount()):
                    walk(it.child(i))
                return True
            child_vis = any(walk(it.child(i)) for i in range(it.childCount()))
            me = q in it.text(0).lower()
            vis = me or child_vis
            it.setHidden(not vis)
            return vis

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def _populate_tree(self) -> None:
        # 基于当前 items 动态计算计数，避免沿用种子静态 count 导致“子类 > 全部信息”。
        item_by_cat: Dict[str, int] = {}
        pool = self._pool_items_before_category(include_level=False)
        for it in pool:
            if not isinstance(it, dict):
                continue
            cid = str(it.get("category_id", "") or "")
            if not cid:
                continue
            item_by_cat[cid] = item_by_cat.get(cid, 0) + 1

        def sum_count(node: Dict[str, Any]) -> int:
            return item_count_for_tree_node(node, item_by_cat)

        self.tree.clear()
        all_it = QTreeWidgetItem(self.tree)
        all_it.setText(0, f"全部信息  ({len(pool)})")
        all_it.setData(0, ROLE_CAT_ID, ALL_SENTINEL)

        def add_nodes(parent: QTreeWidgetItem, nodes: List[Dict[str, Any]]) -> None:
            for n in nodes:
                if not isinstance(n, dict):
                    continue
                it = QTreeWidgetItem(parent)
                cnt = sum_count(n)
                it.setText(0, f"{n.get('name', '未命名')}  ({cnt})")
                it.setData(0, ROLE_CAT_ID, str(n.get("id", "")))
                ch = n.get("children")
                if isinstance(ch, list) and ch:
                    add_nodes(it, ch)

        for r in self._roots:
            if isinstance(r, dict):
                top = QTreeWidgetItem(self.tree)
                cnt = sum_count(r)
                top.setText(0, f"{r.get('name', '未命名')}  ({cnt})")
                top.setData(0, ROLE_CAT_ID, str(r.get("id", "")))
                add_nodes(top, r.get("children") or [])
        self.tree.expandToDepth(1)

    def _on_tree_changed(self, cur: QTreeWidgetItem, _prev: QTreeWidgetItem) -> None:
        if not cur:
            return
        cid = str(cur.data(0, ROLE_CAT_ID) or ALL_SENTINEL)
        self._selected_category = cid
        if cid == ALL_SENTINEL:
            self.feed_title.setText("全部信息")
            self._cat_filter_ids = None
        else:
            self.feed_title.setText(cur.text(0).split("  (")[0].strip())
            self._cat_filter_ids = descendant_category_ids(self._roots, cid)
        self._schedule_refresh_feed()

    def _on_sort_changed(self, _idx: int) -> None:
        self._sort_mode = str(self.sort_combo.currentData() or "composite")
        self._schedule_refresh_feed()

    def _on_feed_search(self, t: str) -> None:
        self._search_feed = t
        self._schedule_refresh_feed()

    def _on_level_tab_changed(self, idx: int) -> None:
        keys = ("important", "normal", "low")
        self._active_level = keys[idx] if 0 <= idx < len(keys) else "important"
        self._schedule_refresh_feed()

    def _schedule_refresh_feed(self) -> None:
        self._feed_refresh_debounce.start()

    def _schedule_save_observatory(self) -> None:
        if self._obs_save_thread is not None and self._obs_save_thread.isRunning():
            return
        data = self._data
        storage = self._storage
        self._obs_save_thread = _SaveObservatoryThread(storage, data)
        self._obs_save_thread.start()

    def _category_filter(self) -> Optional[Set[str]]:
        if self._selected_category == ALL_SENTINEL:
            return None
        return getattr(self, "_cat_filter_ids", None) or set()

    def _refresh_feed(self, *, select_first: bool = False) -> None:
        self._feed_render_select_first = bool(select_first)
        self._feed_refresh_debounce.stop()
        self._refresh_feed_now()

    def _refresh_feed_now(self) -> None:
        self._feed_render_timer.stop()
        self.feed_list.setUpdatesEnabled(False)
        self.feed_list.clear()
        self._selected_feed_widget = None
        cat_ids = self._category_filter()
        items = self._pool_items_before_category()
        if cat_ids is not None:
            items = [x for x in items if str(x.get("category_id", "")) in cat_ids]
        layer_id = str(getattr(self, "_layer_filter", "") or "")
        if layer_id:
            items = [x for x in items if str(x.get("layer_id") or "") == layer_id]
        items = sort_items(items, self._sort_mode)
        total = len(items)
        if total > _FEED_DISPLAY_MAX:
            items = items[:_FEED_DISPLAY_MAX]
        level_text = {"important": "（重要）", "normal": "（普通）", "low": "（垃圾）"}.get(self._active_level, "（重要）")
        self.feed_level_tag.setText(level_text)
        count_label = str(total) if total <= _FEED_DISPLAY_MAX else f"{_FEED_DISPLAY_MAX}/{total}"
        self.feed_count.setText(count_label)
        self.feed_count.setToolTip(
            f"仅展示前 {_FEED_DISPLAY_MAX} 条，请用搜索或分类缩小范围。" if total > _FEED_DISPLAY_MAX else ""
        )
        self._feed_render_items = list(items)
        self._feed_render_index = 0
        self.feed_list.setUpdatesEnabled(True)
        self._feed_render_timer.start(16)

    def _render_feed_chunk(self) -> None:
        items = self._feed_render_items
        n = len(items)
        if n == 0:
            self._selected_feed_id = None
            self._clear_detail()
            return
        self.feed_list.setUpdatesEnabled(False)
        end = min(n, self._feed_render_index + self._feed_render_batch)
        for i in range(self._feed_render_index, end):
            it = items[i]
            lw = QListWidgetItem(self.feed_list)
            lw.setSizeHint(QSize(0, 80))
            card = _FeedRow(it)
            card.clicked.connect(self._on_feed_card_clicked)
            self.feed_list.addItem(lw)
            self.feed_list.setItemWidget(lw, card)
        self._feed_render_index = end
        self.feed_list.setUpdatesEnabled(True)
        if self._feed_render_index < n:
            self._feed_render_timer.start(16)
            return
        self._restore_feed_selection(select_first=self._feed_render_select_first)
        self._feed_render_select_first = False

    def _restore_feed_selection(self, *, select_first: bool) -> None:
        items = self._feed_render_items
        if not items:
            self._selected_feed_id = None
            self._clear_detail()
            return
        ids = {str(x.get("id", "")) for x in items}
        prev = self._selected_feed_id
        if prev and prev in ids:
            self._select_feed_row(prev, show_detail=True)
        elif select_first:
            self._select_feed_row(str(items[0].get("id", "")), show_detail=True)
        elif not prev or prev not in ids:
            self._selected_feed_id = None
            self._clear_detail()

    def _select_feed_row(self, nid: str, *, show_detail: bool = True) -> None:
        prev_w = self._selected_feed_widget
        if isinstance(prev_w, _FeedRow):
            prev_w.apply_selected(False)
        self._selected_feed_id = nid
        self._selected_feed_widget = None
        for i in range(self.feed_list.count()):
            it = self.feed_list.item(i)
            w = self.feed_list.itemWidget(it)
            if isinstance(w, _FeedRow) and w._nid == nid:
                w.apply_selected(True)
                self._selected_feed_widget = w
                self.feed_list.setCurrentItem(it)
                break
        if show_detail:
            self._schedule_show_detail(nid)

    def _on_feed_card_clicked(self, nid: str) -> None:
        self._select_feed_row(nid, show_detail=True)

    def _schedule_show_detail(self, nid: str) -> None:
        self._pending_detail_id = nid
        self._detail_build_timer.start()

    def _build_detail_deferred(self) -> None:
        nid = self._pending_detail_id
        if not nid or nid != self._selected_feed_id:
            return
        self._show_detail(nid)

    def _clear_detail(self) -> None:
        self._clear_layout(self.detail_layout)
        lab = QLabel("请选择一条信息查看详情。")
        lab.setStyleSheet(label_css(FONT_BODY, go_theme.DIM))
        self.detail_layout.addWidget(lab)
        self.detail_layout.addStretch(1)

    def _clear_layout(self, lay: QVBoxLayout) -> None:
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
                continue
            sub = it.layout()
            if sub is not None:
                while sub.count():
                    sit = sub.takeAt(0)
                    sw = sit.widget()
                    if sw is not None:
                        sw.deleteLater()

    def _find_item(self, nid: str) -> Optional[Dict[str, Any]]:
        hit = self._items_by_id.get(nid)
        if isinstance(hit, dict):
            return hit
        for x in self._items:
            if isinstance(x, dict) and str(x.get("id", "")) == nid:
                return x
        return None

    def _show_detail(self, nid: str) -> None:
        item = self._find_item(nid)
        if not item:
            self._clear_detail()
            return
        self._clear_layout(self.detail_layout)
        ac = item_accent_border(item)

        title = QLabel(str(item.get("title", "")))
        title.setWordWrap(True)
        title.setStyleSheet(label_css(FONT_PAGE, go_theme.TEXT, weight=700, extra="line-height:1.35;"))
        self.detail_layout.addWidget(title)

        paths = self._get_category_paths()
        trail = paths.get(str(item.get("category_id", "")), [])
        crumb = " / ".join(trail) if trail else "未分类"
        tags_txt = " · ".join(str(t) for t in (item.get("tags") or [])[:6] if t)
        score = float(item.get("score", 0) or 0)
        meta_parts = [
            str(item.get("time_display", "") or ""),
            str(item.get("source", "") or ""),
            crumb,
            tags_txt,
            f"★ {score:.1f}" if score > 0 else "",
            layer_label(str(item.get("layer_id") or "")),
            (f"来源上限：{ceiling_label(str(item.get('evidence_ceiling') or ''))}"
             if ceiling_label(str(item.get("evidence_ceiling") or "")) else ""),
            ("、".join(str(x) for x in (item.get("matched_keywords") or [])[:3] if str(x).strip())),
        ]
        meta = QLabel("  ·  ".join(p for p in meta_parts if p))
        meta.setWordWrap(True)
        meta.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        self.detail_layout.addWidget(meta)

        meta_actions = QHBoxLayout()
        meta_actions.setSpacing(16)
        fav = QPushButton("★ 收藏" if not item.get("favorite") else "★ 已收藏")
        fav.setFlat(True)
        fav.setStyleSheet(label_css(FONT_XS, go_theme.MUTED, extra="border:none; padding:0;"))
        fav.clicked.connect(lambda _=False, i=item: self._toggle_favorite(i, fav))
        meta_actions.addWidget(fav, 0)
        lvl_cb = QComboBox()
        for lab, key in (("重要", "important"), ("普通", "normal"), ("低价值", "low")):
            lvl_cb.addItem(lab, key)
        cur_lv = str(item.get("level", "normal") or "normal")
        if cur_lv not in ("important", "normal", "low"):
            cur_lv = "normal"
        lvl_cb.blockSignals(True)
        lvl_cb.setCurrentIndex(("important", "normal", "low").index(cur_lv))
        lvl_cb.blockSignals(False)
        lvl_cb.setStyleSheet(f"font-size:{FONT_XS}px; color:{go_theme.MUTED}; min-width:88px;")
        lvl_cb.currentIndexChanged.connect(lambda _i, it=item, c=lvl_cb: self._on_manual_level_changed(it, c))
        meta_actions.addWidget(lvl_cb, 0)
        cat_cb = QComboBox()
        try:
            choices = self._lens_module().category_choices(self._active_lens)
        except Exception:
            choices = []
        current_cid = str(item.get("category_id") or "")
        if current_cid and current_cid not in {cid for cid, _name in choices}:
            cat_cb.addItem(current_cid, current_cid)
        for cid, label in choices:
            cat_cb.addItem(label, cid)
        cat_index = cat_cb.findData(current_cid)
        cat_cb.blockSignals(True)
        if cat_index >= 0:
            cat_cb.setCurrentIndex(cat_index)
        cat_cb.blockSignals(False)
        cat_cb.setToolTip("改分类会锁定这条，之后的分析不再覆盖。")
        cat_lock = QCheckBox("锁定分类")
        cat_lock.setChecked(bool(item.get("category_locked")))
        cat_lock.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        cat_lock.setToolTip("锁定后，重新分析不会改这条的分类。来源上限不会因锁定而改变。")
        cat_cb.currentIndexChanged.connect(
            lambda _i, it=item, c=cat_cb, lock=cat_lock: self._on_manual_category_changed(it, c, lock)
        )
        cat_lock.toggled.connect(lambda on, it=item: self._on_category_lock_toggled(it, on))
        meta_actions.addWidget(cat_cb, 0)
        meta_actions.addWidget(cat_lock, 0)
        if tags_txt:
            type_chip = QLabel((item.get("tags") or ["新闻"])[0] if item.get("tags") else "新闻")
            type_chip.setStyleSheet(label_css(FONT_XS, ac, extra="padding:0;"))
            meta_actions.addWidget(type_chip, 0)
        meta_actions.addStretch(1)
        self.detail_layout.addLayout(meta_actions)

        img_url = str(item.get("image", "") or "").strip()
        if img_url:
            self.detail_layout.addSpacing(16)
            img_box = QLabel()
            img_box.setAlignment(Qt.AlignCenter)
            img_box.setStyleSheet("background:transparent; border:none; padding:0;")
            img_box.setPixmap(self._placeholder_image(620, 220))
            self._load_detail_image_async(img_url, img_box, max_w=620, max_h=320)
            self.detail_layout.addWidget(img_box)
            self.detail_layout.addSpacing(8)

        summ = item.get("ai_summary") or {}
        combined = dedupe_ai_summary_lines(str(summ.get("headline", "") or ""), str(summ.get("body", "") or ""))
        if combined.strip():
            self.detail_layout.addWidget(self._section_title("摘要"))
            body = QLabel(combined)
            body.setWordWrap(True)
            body.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED, extra="line-height:1.65;"))
            self.detail_layout.addWidget(body)

        kps = [str(kp) for kp in (item.get("key_points") or []) if kp]
        if kps:
            self.detail_layout.addSpacing(8)
            self.detail_layout.addWidget(self._section_title("关键信息"))
            for kp in kps:
                row = QLabel(f"• {kp}")
                row.setWordWrap(True)
                row.setStyleSheet(label_css(FONT_BODY, go_theme.TEXT, extra="line-height:1.5;"))
                self.detail_layout.addWidget(row)

        impacts = [imp for imp in (item.get("impact") or []) if isinstance(imp, dict)]
        if impacts:
            self.detail_layout.addSpacing(8)
            self.detail_layout.addWidget(self._section_title("影响分析"))
            for imp in impacts:
                tp = str(imp.get("type", "") or "").strip()
                tx = str(imp.get("impact", "") or "").strip()
                row = QLabel(f"• {tp + ' — ' if tp else ''}{tx}")
                row.setWordWrap(True)
                row.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED, extra="line-height:1.5;"))
                self.detail_layout.addWidget(row)

        url = str(item.get("article_url", "") or "").strip()
        if url:
            self.detail_layout.addSpacing(16)
            link = QLabel(f'<a href="{url}" style="color:{go_theme.PRIMARY}; text-decoration:none;">{url}</a>')
            link.setOpenExternalLinks(True)
            link.setTextInteractionFlags(Qt.TextBrowserInteraction)
            link.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED))
            self.detail_layout.addWidget(link)

        claims = item.get("source_claims") if isinstance(item.get("source_claims"), list) else []
        claim_rows = [c for c in claims if isinstance(c, dict)]
        if claim_rows:
            self.detail_layout.addSpacing(16)
            self.detail_layout.addWidget(self._section_title("多源宣称"))
            for c in claim_rows:
                source = str(c.get("source", "") or "")
                c_title = str(c.get("title", "") or "")
                c_claim = str(c.get("claim", "") or "")
                row = QLabel(f"[{source}] {c_title}\n{c_claim}")
                row.setWordWrap(True)
                row.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED, extra="line-height:1.5; padding:4px 0;"))
                self.detail_layout.addWidget(row)

        stance = stance_view(item)
        self.detail_layout.addSpacing(16)
        if stance.get("cross_check"):
            note = QLabel(str(stance.get("cross_check")))
            note.setWordWrap(True)
            note.setStyleSheet(label_css(FONT_BODY, go_theme.TEXT, extra="line-height:1.5;"))
            self.detail_layout.addWidget(note)
        for heading, key in (("共同事实", "common_facts"), ("分歧", "disagreements"), ("单源说法", "single_source_claims")):
            self.detail_layout.addWidget(self._section_title(heading))
            rows = [str(x) for x in (stance.get(key) or []) if str(x).strip()]
            if not rows:
                empty = "单源，未交叉证实" if stance.get("cross_check") else "暂无"
                lab = QLabel(empty)
                lab.setWordWrap(True)
                lab.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED, extra="line-height:1.5;"))
                self.detail_layout.addWidget(lab)
                continue
            for text in rows:
                lab = QLabel(f"• {text}")
                lab.setWordWrap(True)
                lab.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED, extra="line-height:1.5;"))
                self.detail_layout.addWidget(lab)

        related = [str(rid) for rid in (item.get("related_ids") or []) if rid]
        if related:
            self.detail_layout.addSpacing(16)
            self.detail_layout.addWidget(self._section_title("相关"))
            rel = QVBoxLayout()
            rel.setSpacing(8)
            for rid in related:
                oth = self._find_item(rid)
                if not oth:
                    continue
                mini = QPushButton(str(oth.get("title", "")))
                mini.setFlat(True)
                mini.setStyleSheet(
                    f"QPushButton {{ text-align:left; color:{go_theme.PRIMARY}; background:transparent; "
                    f"border:none; padding:4px 0; font-size:{FONT_BODY}px; }}"
                )
                mini.clicked.connect(lambda _=False, i=rid: self._on_feed_card_clicked(i))
                rel.addWidget(mini)
            rw = QWidget()
            rw.setLayout(rel)
            self.detail_layout.addWidget(rw)

        self.detail_layout.addStretch(1)

    def _load_detail_image_async(self, url: str, target: QLabel, max_w: int = 620, max_h: int = 320) -> None:
        u = (url or "").strip()
        if not u:
            return
        if u in self._image_cache:
            target.setPixmap(self._image_cache[u])
            return
        self._detail_thumb_url = u
        self._detail_thumb_target = target
        if self._detail_thumb_thread is not None and self._detail_thumb_thread.isRunning():
            self._detail_thumb_thread.quit()
        th = _ThumbLoadThread(u, size=max(max_w, max_h))
        self._detail_thumb_thread = th

        def _done(done_url: str, data_obj: object) -> None:
            if done_url != self._detail_thumb_url:
                return
            pm = self._placeholder_image(max_w, max_h)
            if isinstance(data_obj, (bytes, bytearray)):
                p = QPixmap()
                if p.loadFromData(bytes(data_obj)):
                    pm = p.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._image_cache[done_url] = pm
            tgt = self._detail_thumb_target
            if tgt is not None:
                try:
                    tgt.setPixmap(pm)
                except RuntimeError:
                    pass

        th.done.connect(_done)
        th.start()

    def _on_manual_level_changed(self, item: Dict[str, Any], combo: QComboBox) -> None:
        nv = str(combo.currentData())
        if nv == str(item.get("level", "")):
            return
        item["level"] = nv
        item["level_manual"] = True
        self._schedule_save_observatory()
        self._populate_tree()
        self._schedule_refresh_feed()
        nid = str(item.get("id", "") or "")
        if nid:
            self._select_feed_row(nid, show_detail=False)

    @staticmethod
    def _placeholder_image(max_w: int = 620, max_h: int = 220) -> QPixmap:
        pm = QPixmap(min(640, max_w), min(360, max_h))
        pm.fill(QColor("#1e293b"))
        return pm.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _load_image_pixmap(self, url: str, max_w: int = 620, max_h: int = 320) -> Optional[QPixmap]:
        u = (url or "").strip()
        if not u:
            return None
        if u in self._image_cache:
            return self._image_cache[u]
        try:
            req = urllib.request.Request(
                u,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = resp.read()
            pm = QPixmap()
            if not pm.loadFromData(data):
                return GlobalObservatoryWindow._placeholder_image(max_w, max_h)
            pm = pm.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._image_cache[u] = pm
            return pm
        except Exception:
            return GlobalObservatoryWindow._placeholder_image(max_w, max_h)

    def _section_title(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_EMPH, go_theme.DIM, weight=600, extra="padding-top:8px; padding-bottom:0;"))
        return lab

    def _on_manual_category_changed(self, item: Dict[str, Any], combo: QComboBox, lock: QCheckBox) -> None:
        nv = str(combo.currentData() or "")
        if not nv or nv == str(item.get("category_id") or ""):
            return
        item["category_id"] = nv
        item["category_locked"] = True
        lock.blockSignals(True)
        lock.setChecked(True)
        lock.blockSignals(False)
        self._schedule_save_observatory()
        self._populate_tree()
        self._schedule_refresh_feed()
        nid = str(item.get("id", "") or "")
        if nid:
            self._select_feed_row(nid, show_detail=False)

    def _on_category_lock_toggled(self, item: Dict[str, Any], on: bool) -> None:
        item["category_locked"] = bool(on)
        self._schedule_save_observatory()

    def _toggle_favorite(self, item: Dict[str, Any], btn: QPushButton) -> None:
        item["favorite"] = not bool(item.get("favorite"))
        btn.setText("★ 已收藏" if item.get("favorite") else "★ 收藏")
        self._schedule_save_observatory()

    def _open_url(self, url: str) -> None:
        if not url.strip():
            return
        QDesktopServices.openUrl(QUrl(url))
