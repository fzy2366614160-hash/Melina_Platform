"""全局划词模块（剪贴板监听方案）。

监听系统剪贴板，当出现英文单词/短语时弹出迷你翻译卡片。
最稳定的划词方案：用户在任意应用中选中文字 → Ctrl+C → 自动弹出翻译。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import QApplication, QWidget

from app.apps.english_learning.widgets.mini_dict_popup import MiniDictPopup


class GlobalSelector(QWidget):
    """全局划词监听器（剪贴板方案）。

    使用方式：
        selector = GlobalSelector(workspace, qapp)
        selector.enable()  # 开始监听
        selector.disable()  # 停止
    """

    # 向上传递收藏事件（word_dict, fav_type）
    favorite_toggled = Signal(object, str)
    # 加词事件（已废弃，统一由收藏代替）
    add_word_requested = Signal(str, dict)

    def __init__(self, workspace: Dict[str, Any], parent: Optional[QWidget] = None, on_save=None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save
        self._enabled = False
        self._app = QApplication.instance()
        self._clip = self._app.clipboard() if self._app else None

        self._popup = MiniDictPopup()
        self._popup.set_workspace(workspace, on_save=on_save)
        self._popup.favorite_toggled.connect(self._on_favorite_toggled)

        # 防抖：避免短时间内重复触发
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self._do_lookup)

        self._last_text = ""

    def enable(self) -> None:
        if self._enabled or self._clip is None:
            return
        self._clip.dataChanged.connect(self._on_clip_changed)
        self._enabled = True

    def disable(self) -> None:
        if not self._enabled or self._clip is None:
            return
        try:
            self._clip.dataChanged.disconnect(self._on_clip_changed)
        except Exception:
            pass
        self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _on_clip_changed(self) -> None:
        if not self._enabled or self._clip is None:
            return
        try:
            text = self._clip.text().strip()
        except Exception:
            return
        if not text or len(text) > 200:
            return
        if text == self._last_text:
            return
        self._last_text = text
        if self._is_english(text):
            self._debounce.start()

    def _do_lookup(self) -> None:
        text = self._last_text
        if not text:
            return
        # 和小窗口、主应用例句划词用同一个弹窗查词，不再另走一条只看本地空壳的路径。
        self._popup.set_workspace(self._ws, on_save=self._on_save)
        self._popup.lookup_and_show(text)

    def _on_favorite_toggled(self, word: Any, fav_type: str) -> None:
        """将收藏操作向上传递给 mini_window 处理。"""
        self.favorite_toggled.emit(word, fav_type)

    def update_workspace(self, ws: Dict[str, Any]) -> None:
        """workspace 变更时（如切换词库文件）更新引用。"""
        self._ws = ws
        self._popup.set_workspace(ws, on_save=self._on_save)

    @staticmethod
    def _is_english(text: str) -> bool:
        if not text:
            return False
        en_count = sum(1 for c in text if c.isascii() and c.isalpha())
        total = sum(1 for c in text if c.isalpha())
        if total == 0:
            return False
        return en_count / total > 0.6
