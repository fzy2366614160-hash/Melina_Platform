"""主壳暗色底。

任务 022 去掉无前缀 ``QWidget { background }`` 之后，子页面不再继承底色，
Windows 上会露出白板。这里用调色板补上，不把 ``QWidget {`` 写回样式表。
"""

from __future__ import annotations

from PySide2.QtCore import QEvent, QObject
from PySide2.QtGui import QColor, QPalette
from PySide2.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QFrame,
    QLineEdit,
    QScrollArea,
    QStyleFactory,
    QWidget,
)

WINDOW = "#0b1220"
TEXT = "#e2e8f0"
BASE = "#111827"
BUTTON = "#1e293b"

_installed = False


def shell_palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(WINDOW))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(BASE))
    pal.setColor(QPalette.AlternateBase, QColor("#0f172a"))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.Button, QColor(BUTTON))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor("#2563eb"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#1e293b"))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#64748b"))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#64748b"))
    return pal


class _DarkSurfaceFilter(QObject):
    """空白 QWidget / QScrollArea 视口在父级样式表下会变白，显示时补暗色。"""

    def eventFilter(self, obj, event):  # noqa: ANN001
        if event.type() != QEvent.Show:
            return False
        if isinstance(obj, QScrollArea):
            vp = obj.viewport()
            if vp is not None and not vp.property("_shellDark"):
                vp.setProperty("_shellDark", True)
                if "background" not in (vp.styleSheet() or ""):
                    vp.setStyleSheet("background-color:" + WINDOW + ";")
            return False
        if isinstance(obj, (QAbstractScrollArea, QLineEdit)):
            sheet = (obj.styleSheet() or "").lower()
            # 只写了浅色字、没写底色时，Windows 样式会铺白板，字就看不见。
            if "color" in sheet and "background" not in sheet and not obj.property("_shellPaper"):
                obj.setProperty("_shellPaper", True)
                obj.setPalette(shell_palette())
                if isinstance(obj, QAbstractScrollArea):
                    vp = obj.viewport()
                    if vp is not None:
                        vp.setAutoFillBackground(True)
                        vp.setPalette(shell_palette())
            return False
        if type(obj) in (QWidget, QFrame) and obj.objectName() != "qt_scrollarea_viewport":
            if obj.property("_shellFill") or (obj.styleSheet() or "").strip():
                return False
            obj.setProperty("_shellFill", True)
            obj.setAutoFillBackground(True)
            obj.setPalette(shell_palette())
        return False


def install_dark_application(app: QApplication) -> None:
    """进程一开始就用 Fusion。Windows 原生样式不听调色板，菜单和下拉会变成白底白字。"""
    fusion = QStyleFactory.create("Fusion")
    if fusion is not None:
        app.setStyle(fusion)
    _install_app_palette(app)


def install_dark_surface(host: QWidget) -> None:
    """给宿主和进程补暗色调色板，并挂上视口填充。"""
    pal = shell_palette()
    host.setPalette(pal)
    host.setAutoFillBackground(True)
    app = QApplication.instance()
    if app is not None:
        _install_app_palette(app)


def _install_app_palette(app: QApplication) -> None:
    global _installed
    app.setPalette(shell_palette())
    if _installed:
        return
    app.installEventFilter(_DarkSurfaceFilter(app))
    _installed = True
