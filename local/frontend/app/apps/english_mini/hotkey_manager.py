"""全局热键管理器。

使用 keyboard 库注册全局热键。PySide2 事件循环中通过 Signal 通知。
若 keyboard 库不可用，则优雅降级（仅托盘菜单可用）。
"""

from __future__ import annotations

from typing import Callable, Dict, Optional

from PySide2.QtCore import QObject, Signal


class HotkeyManager(QObject):
    """全局热键管理器。"""

    hotkey_triggered = Signal(str)  # 热键名称

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._registered: Dict[str, str] = {}  # name -> hotkey_str
        self._callbacks: Dict[str, Callable] = {}
        self._listener_started = False

    def register(self, name: str, hotkey: str) -> bool:
        """注册一个全局热键。

        Args:
            name: 热键名称（如 'toggle_mini'）
            hotkey: 热键字符串（如 'ctrl+alt+e'）

        Returns:
            是否注册成功
        """
        try:
            import keyboard
        except ImportError:
            return False

        # 先取消旧的
        self.unregister(name)

        try:
            keyboard.add_hotkey(hotkey, lambda: self._on_triggered(name))
            self._registered[name] = hotkey
            return True
        except Exception:
            return False

    def unregister(self, name: str) -> None:
        try:
            import keyboard

            hotkey = self._registered.pop(name, "")
            if hotkey:
                keyboard.remove_hotkey(hotkey)
        except Exception:
            pass

    def unregister_all(self) -> None:
        for name in list(self._registered.keys()):
            self.unregister(name)

    def _on_triggered(self, name: str) -> None:
        """热键触发回调（在 keyboard 线程中执行，需转发到 Qt 线程）。"""
        self.hotkey_triggered.emit(name)

    def is_available(self) -> bool:
        try:
            import keyboard  # noqa: F401

            return True
        except ImportError:
            return False
