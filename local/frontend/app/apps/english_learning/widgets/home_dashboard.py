"""英语学习主页。

- compact=True（小窗）：仅一行标题条，点击进入分区
- compact=False（主应用）：两列网格卡片；标题在表头左侧；设置内嵌于主页
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import config as el_config

# 字号约束：26 / 20 / 18（整体上调 2px）
_FS_TITLE = "26px"
_FS_BODY = "20px"
_FS_SMALL = "18px"

_LIST_MIN_ROWS = 10
_ROW_H = 32  # 约 18px 字 + 内边距，保证至少 10 行可视

# (section_id, 标题) — 已去掉独立音频库
_HOME_SECTIONS: List[Tuple[str, str]] = [
    ("words", "单词表"),
    ("sentences", "句子表"),
    ("writing", "写作"),
    ("spoken", "口语用法"),
    ("practice", "今日听说读写"),
]


def _label_css(size: str, color: str = "#e2e8f0", weight: str = "400") -> str:
    return (
        f"QLabel {{ background:transparent; border:none; color:{color}; "
        f"font-size:{size}; font-weight:{weight}; }}"
    )


class _CompactStrip(QFrame):
    """小窗用：仅展示分区名的一条。"""

    clicked = Signal(str)

    def __init__(self, section_id: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self._section_id = section_id
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QFrame { background:transparent; border:1px solid #2A3446; border-radius:8px; }"
            "QFrame:hover { border-color:#3B82F6; }"
        )
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        self._title = QLabel(title)
        self._title.setStyleSheet(_label_css(_FS_BODY, "#e2e8f0", "700"))
        self._badge = QLabel("")
        self._badge.setStyleSheet(_label_css(_FS_SMALL, "#60A5FA", "700"))
        self._badge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self._title, 1)
        lay.addWidget(self._badge, 0)

    def set_badge(self, text: str) -> None:
        self._badge.setText(text)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._section_id)
        super().mousePressEvent(event)


class _SectionList(QFrame):
    """主应用：带表头的卡片；标题在表头左侧。"""

    open_section = Signal(str)
    open_item = Signal(str, str)  # section_id, item_id

    def __init__(self, section_id: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self._section_id = section_id
        self.setStyleSheet(
            "QFrame#_SectionCard {"
            "  background:transparent; border:1px solid #334155; border-radius:8px;"
            "}"
        )
        self.setObjectName("_SectionCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 表头：标题左侧 + badge 右侧
        head = QFrame()
        head.setObjectName("_SectionHead")
        head.setCursor(Qt.PointingHandCursor)
        head.setStyleSheet(
            "QFrame#_SectionHead {"
            "  background:#1e293b; border:none; border-bottom:1px solid #334155;"
            "  border-top-left-radius:8px; border-top-right-radius:8px;"
            "}"
        )
        head_lay = QHBoxLayout(head)
        head_lay.setContentsMargins(12, 8, 12, 8)
        self._title = QLabel(title)
        self._title.setStyleSheet(_label_css(_FS_TITLE, "#f8fafc", "800"))
        self._badge = QLabel("")
        self._badge.setStyleSheet(_label_css(_FS_SMALL, "#60A5FA", "700"))
        self._badge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head_lay.addWidget(self._title, 1)
        head_lay.addWidget(self._badge, 0)
        head.mousePressEvent = self._on_title_click  # type: ignore[method-assign]
        root.addWidget(head)

        self._list = QListWidget()
        self._list.setStyleSheet(
            "QListWidget {"
            "  background:transparent; color:#e2e8f0; border:none;"
            f"  font-size:{_FS_BODY}; padding:2px;"
            "  border-bottom-left-radius:8px; border-bottom-right-radius:8px;"
            "}"
            "QListWidget::item { background:transparent; padding:6px 10px; border:none; }"
            "QListWidget::item:selected { background:#1e3a8a; color:#f8fafc; }"
            "QListWidget::item:hover { background:#1e293b; }"
        )
        self._list.setMinimumHeight(_LIST_MIN_ROWS * _ROW_H)
        self._list.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._list.itemClicked.connect(self._on_item)
        root.addWidget(self._list)

    def _on_title_click(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.open_section.emit(self._section_id)

    def _on_item(self, it: QListWidgetItem) -> None:
        iid = str(it.data(Qt.UserRole) or "")
        if iid:
            self.open_item.emit(self._section_id, iid)
        else:
            self.open_section.emit(self._section_id)

    def set_badge(self, text: str) -> None:
        self._badge.setText(text)

    def set_rows(self, rows: List[Tuple[str, str]]) -> None:
        """rows: [(item_id, display_text), ...] 最近优先。"""
        self._list.clear()
        if not rows:
            it = QListWidgetItem("（暂无数据，点击标题进入）")
            it.setFlags(it.flags() & ~Qt.ItemIsSelectable)
            self._list.addItem(it)
            return
        for iid, text in rows[: max(_LIST_MIN_ROWS, len(rows))]:
            it = QListWidgetItem(text or "（空）")
            it.setData(Qt.UserRole, iid)
            self._list.addItem(it)


class _InlineSettings(QWidget):
    """主页内嵌设置（无需再点进设置页）。"""

    features_changed = Signal(dict)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        title = QLabel("设置")
        title.setStyleSheet(_label_css(_FS_TITLE, "#f8fafc", "800"))
        root.addWidget(title)

        tip = QLabel("划词、截图、录音、录屏等开关（改后点保存）")
        tip.setStyleSheet(_label_css(_FS_SMALL, "#94a3b8"))
        tip.setWordWrap(True)
        root.addWidget(tip)

        self._chk_selector = QCheckBox("划词监听（复制英文触发查词）")
        self._chk_screenshot = QCheckBox("截图翻译")
        self._chk_audio = QCheckBox("录音")
        self._chk_screen = QCheckBox("录屏")
        self._chk_camera = QCheckBox("录屏前预启动摄像头")
        chk_css = (
            f"QCheckBox {{ background:transparent; color:#e2e8f0; font-size:{_FS_BODY}; spacing:8px; }}"
            "QCheckBox::indicator { width:16px; height:16px; }"
        )
        for chk in (
            self._chk_selector,
            self._chk_screenshot,
            self._chk_audio,
            self._chk_screen,
            self._chk_camera,
        ):
            chk.setStyleSheet(chk_css)
            root.addWidget(chk)

        # ASR 只在模型管理 → 多模态里配置，这里只回显能不能用。
        stt_lab = QLabel("语音识别（ASR）")
        stt_lab.setStyleSheet(_label_css(_FS_BODY, "#94a3b8", "700"))
        root.addWidget(stt_lab)
        stt_tip = QLabel("在「模型管理 → 多模态」选择前端本地模型或填写远端 API。本页不再另存一套 Key。")
        stt_tip.setStyleSheet(_label_css(_FS_SMALL, "#64748b"))
        stt_tip.setWordWrap(True)
        root.addWidget(stt_tip)
        self._stt_state = QLabel("正在读取语音识别状态…")
        self._stt_state.setStyleSheet(_label_css(_FS_SMALL, "#cbd5e1"))
        self._stt_state.setWordWrap(True)
        root.addWidget(self._stt_state)

        self._hk_fields: Dict[str, QLineEdit] = {}
        ed_css = (
            f"QLineEdit {{ background:transparent; color:#e2e8f0; border:1px solid #334155; "
            f"border-radius:6px; padding:6px 8px; font-size:{_FS_BODY}; }}"
        )

        hk_lab = QLabel("热键")
        hk_lab.setStyleSheet(_label_css(_FS_BODY, "#94a3b8", "700"))
        root.addWidget(hk_lab)

        for key, label in (
            ("enable_selector", "划词"),
            ("screenshot_translate", "截图翻译"),
            ("record_audio", "录音"),
            ("record_screen", "录屏"),
            ("toggle_mini_window", "英语小窗"),
        ):
            row = QHBoxLayout()
            lab = QLabel(label)
            lab.setStyleSheet(_label_css(_FS_BODY, "#cbd5e1"))
            lab.setFixedWidth(90)
            ed = QLineEdit()
            ed.setStyleSheet(ed_css)
            self._hk_fields[key] = ed
            row.addWidget(lab)
            row.addWidget(ed, 1)
            root.addLayout(row)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._btn_save = QPushButton("保存设置")
        self._btn_save.setStyleSheet(
            f"QPushButton {{ background:#2563eb; color:white; border:none; border-radius:8px; "
            f"padding:8px 16px; font-size:{_FS_BODY}; font-weight:700; }}"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        self._btn_save.clicked.connect(self._save)
        btn_row.addWidget(self._btn_save)
        root.addLayout(btn_row)

        self._status = QLabel("")
        self._status.setStyleSheet(_label_css(_FS_SMALL, "#64748b"))
        root.addWidget(self._status)
        self.reload()

    def reload(self) -> None:
        cfg = el_config.load_config()
        feat = cfg.get("features") if isinstance(cfg.get("features"), dict) else {}
        self._chk_selector.setChecked(bool(feat.get("word_selection", True)))
        self._chk_screenshot.setChecked(bool(feat.get("screenshot", True)))
        self._chk_audio.setChecked(bool(feat.get("audio_record", True)))
        self._chk_screen.setChecked(bool(feat.get("screen_record", True)))
        self._chk_camera.setChecked(bool(feat.get("camera", False)))
        hotkeys = cfg.get("hotkeys") if isinstance(cfg.get("hotkeys"), dict) else {}
        for key, ed in self._hk_fields.items():
            ed.setText(str(hotkeys.get(key, "") or ""))
        rec = cfg.get("recorder") if isinstance(cfg.get("recorder"), dict) else {}
        if "prestart_camera" in rec:
            self._chk_camera.setChecked(bool(rec.get("prestart_camera")))
        try:
            from app.common.asr import probe_status

            status = probe_status()
            mark = "可用" if status.get("ok") else "不可用"
            self._stt_state.setText(f"{mark}。{status.get('detail', '')}")
        except Exception as exc:  # noqa: BLE001
            self._stt_state.setText(f"不可用。{exc}")

    def _save(self) -> None:
        try:
            cfg = el_config.load_config()
            cfg["features"] = {
                "word_selection": self._chk_selector.isChecked(),
                "screenshot": self._chk_screenshot.isChecked(),
                "audio_record": self._chk_audio.isChecked(),
                "screen_record": self._chk_screen.isChecked(),
                "camera": self._chk_camera.isChecked(),
            }
            hk = dict(cfg.get("hotkeys") or {})
            for key, ed in self._hk_fields.items():
                text = ed.text().strip()
                if text:
                    hk[key] = text
            cfg["hotkeys"] = hk
            rec = dict(cfg.get("recorder") or {})
            rec["prestart_camera"] = self._chk_camera.isChecked()
            cfg["recorder"] = rec
            el_config.save_config(cfg)
            self._status.setText("已保存")
            self.features_changed.emit(dict(cfg["features"]))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "设置", f"保存失败：{e}")


class HomeDashboard(QWidget):
    """英语学习主页。"""

    navigate_requested = Signal(str)
    item_requested = Signal(str, str)  # section_id, item_id

    def __init__(self, parent: Optional[QWidget] = None, compact: bool = False) -> None:
        super().__init__(parent)
        self._compact = compact
        self._strips: Dict[str, _CompactStrip] = {}
        self._sections: Dict[str, _SectionList] = {}
        self._inline_settings: Optional[_InlineSettings] = None
        self.setStyleSheet("HomeDashboard { background:transparent; }")
        self._build_ui()

    def _build_ui(self) -> None:
        if self._compact:
            self._build_compact()
        else:
            self._build_full()

    def _build_compact(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        title = QLabel("英语学习")
        title.setStyleSheet(_label_css(_FS_TITLE, "#f8fafc", "800"))
        root.addWidget(title)
        self._overview = QLabel("")
        self._overview.setStyleSheet(_label_css(_FS_SMALL, "#94a3b8"))
        self._overview.setWordWrap(True)
        root.addWidget(self._overview)
        for sid, name in _HOME_SECTIONS:
            strip = _CompactStrip(sid, name)
            strip.clicked.connect(self.navigate_requested.emit)
            self._strips[sid] = strip
            root.addWidget(strip)
        settings_strip = _CompactStrip("settings", "设置")
        settings_strip.clicked.connect(self.navigate_requested.emit)
        self._strips["settings"] = settings_strip
        root.addWidget(settings_strip)
        root.addStretch(1)

    def _build_full(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        root = QVBoxLayout(body)
        root.setContentsMargins(16, 12, 16, 16)
        root.setSpacing(16)

        title = QLabel("英语学习")
        title.setStyleSheet(_label_css(_FS_TITLE, "#f8fafc", "800"))
        root.addWidget(title)

        self._overview = QLabel("今日概览加载中…")
        self._overview.setWordWrap(True)
        self._overview.setStyleSheet(_label_css(_FS_SMALL, "#94a3b8"))
        root.addWidget(self._overview)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for i, (sid, name) in enumerate(_HOME_SECTIONS):
            sec = _SectionList(sid, name)
            sec.open_section.connect(self.navigate_requested.emit)
            sec.open_item.connect(self.item_requested.emit)
            self._sections[sid] = sec
            grid.addWidget(sec, i // 2, i % 2)
        root.addLayout(grid)

        self._inline_settings = _InlineSettings()
        root.addWidget(self._inline_settings)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def refresh_stats(self, workspace: Dict[str, Any], practice_summary: str = "") -> None:
        words = [w for w in (workspace.get("words") or []) if isinstance(w, dict)]
        sents = [s for s in (workspace.get("sentences") or []) if isinstance(s, dict)]
        writing = [e for e in (workspace.get("writing_excerpts") or []) if isinstance(e, dict)]
        spoken = [s for s in (workspace.get("spoken_usage") or []) if isinstance(s, dict)]

        overview = self._build_overview(workspace, practice_summary)
        self._overview.setText(overview)

        if self._compact:
            self._strips["words"].set_badge(f"{len(words)}")
            self._strips["sentences"].set_badge(f"{len(sents)}")
            self._strips["writing"].set_badge(f"{len(writing)}")
            scenes_n = len([s for s in (workspace.get("spoken_scenes") or []) if isinstance(s, dict)])
            self._strips["spoken"].set_badge(f"{scenes_n or len(spoken)}")
            self._strips["practice"].set_badge(self._practice_badge(workspace))
            if "settings" in self._strips:
                self._strips["settings"].set_badge("")
            return

        def _recent(
            items: List[Dict[str, Any]], text_key: str, fallback_keys: Tuple[str, ...] = ()
        ) -> List[Tuple[str, str]]:
            out: List[Tuple[str, str]] = []
            for it in reversed(items):
                iid = str(it.get("id", "") or "")
                text = str(it.get(text_key, "") or "").strip()
                if not text:
                    for k in fallback_keys:
                        text = str(it.get(k, "") or "").strip()
                        if text:
                            break
                out.append((iid, text[:80] or "（空）"))
                if len(out) >= _LIST_MIN_ROWS:
                    break
            return out

        self._sections["words"].set_badge(f"{len(words)} 词")
        self._sections["words"].set_rows(_recent(words, "lemma"))
        self._sections["sentences"].set_badge(f"{len(sents)} 句")
        self._sections["sentences"].set_rows(_recent(sents, "en"))
        self._sections["writing"].set_badge(f"{len(writing)} 篇")
        self._sections["writing"].set_rows(_recent(writing, "title", ("en", "body")))
        self._sections["spoken"].set_badge(f"{len(spoken)} 条")
        # spoken 首页预览优先场景树
        scenes = [s for s in (workspace.get("spoken_scenes") or []) if isinstance(s, dict)]
        if scenes:
            self._sections["spoken"].set_badge(f"{len(scenes)} 景")
            self._sections["spoken"].set_rows(_recent(scenes, "title", ("category",)))
        else:
            self._sections["spoken"].set_rows(_recent(spoken, "en", ("scenario",)))

        practice_rows = self._practice_rows(workspace)
        self._sections["practice"].set_badge(self._practice_badge(workspace))
        self._sections["practice"].set_rows(practice_rows)

        if self._inline_settings is not None:
            self._inline_settings.reload()

    @staticmethod
    def _practice_badge(workspace: Dict[str, Any]) -> str:
        try:
            from app.apps.english_learning.widgets.daily_plan_view import home_practice_logs

            logs = home_practice_logs(workspace)
            done = sum(
                1
                for k in ("listening", "speaking", "reading", "writing")
                if isinstance(logs.get(k), dict) and logs[k].get("done")
            )
            return f"{done}/4"
        except Exception:
            return "0/4"

    @staticmethod
    def _practice_rows(workspace: Dict[str, Any]) -> List[Tuple[str, str]]:
        labels = (("listening", "听"), ("speaking", "说"), ("reading", "读"), ("writing", "写"))
        rows: List[Tuple[str, str]] = []
        try:
            from app.apps.english_learning.widgets.daily_plan_view import home_practice_logs

            logs = home_practice_logs(workspace)
            for key, lab in labels:
                info = logs.get(key) if isinstance(logs, dict) else None
                done = isinstance(info, dict) and bool(info.get("done"))
                score = info.get("score", 0) if isinstance(info, dict) else 0
                rows.append((key, f"{lab}　{'已完成' if done else '未完成'}　分数 {score}"))
            while len(rows) < _LIST_MIN_ROWS:
                rows.append(("", "—"))
        except Exception:
            for key, lab in labels:
                rows.append((key, f"{lab}　未开始"))
            while len(rows) < _LIST_MIN_ROWS:
                rows.append(("", "—"))
        return rows

    @staticmethod
    def _build_overview(workspace: Dict[str, Any], practice_summary: str = "") -> str:
        try:
            from app.apps.english_learning.widgets.daily_plan_view import home_plan_overview

            overview = home_plan_overview(workspace)
            logs = overview.get("practice_logs") or {}
            review_n = int(overview.get("review_count", 0) or 0)
            new_n = int(overview.get("new_count", 0) or 0)
            bits = []
            for key, label in (
                ("listening", "听"),
                ("speaking", "说"),
                ("reading", "读"),
                ("writing", "写"),
            ):
                info = logs.get(key) if isinstance(logs, dict) else None
                bits.append(f"{label}{'✓' if isinstance(info, dict) and info.get('done') else '○'}")
            text = f"今日复习 {review_n} 词 · 新词 {new_n} · 听说读写：{' '.join(bits)}"
            if practice_summary:
                text = f"{text}\n{practice_summary}"
            return text
        except Exception:
            n_w = len(workspace.get("words") or [])
            n_s = len(workspace.get("sentences") or [])
            return f"词库 {n_w} · 句子 {n_s}"
