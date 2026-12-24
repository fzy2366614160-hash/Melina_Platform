"""知识库树：v 形展开指示器样式。"""

from PySide2.QtCore import Qt
from PySide2.QtGui import QColor, QPainter, QPen
from PySide2.QtWidgets import QProxyStyle, QStyle


class KnowledgeTreeBranchStyle(QProxyStyle):
    """使用 v 形箭头风格的树展开指示器。"""

    def drawPrimitive(self, element, option, painter, widget=None):  # type: ignore[no-untyped-def]
        if element == QStyle.PE_IndicatorBranch:
            st = option.state
            if st & QStyle.State_Children:
                rect = option.rect
                size = max(9, min(rect.width(), rect.height(), 12))
                x = rect.left() + (rect.width() - size) // 2
                y = rect.top() + (rect.height() - size) // 2
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing, True)
                painter.setPen(QPen(QColor("#94a3b8"), 1.4))
                cx = x + size // 2
                cy = y + size // 2
                margin = max(2, size // 4)
                if st & QStyle.State_Open:
                    painter.drawLine(x + margin, y + margin, cx, y + size - margin)
                    painter.drawLine(cx, y + size - margin, x + size - margin - 1, y + margin)
                else:
                    painter.drawLine(x + margin, y + margin, x + size - margin - 1, cy)
                    painter.drawLine(x + margin, y + size - margin - 1, x + size - margin - 1, cy)
                painter.restore()
                return
        return super().drawPrimitive(element, option, painter, widget)
