"""富文本编辑区内：选中图片时的蓝框与缩放把手（仅绘制，不拦截鼠标）。"""



from __future__ import annotations



from typing import TYPE_CHECKING



from PySide2.QtCore import QPoint, QRect, Qt

from PySide2.QtGui import QColor, QPainter, QPen

from PySide2.QtWidgets import QWidget



if TYPE_CHECKING:

    from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit





class ImageViewportOverlay(QWidget):

    """单张图片选中时的蓝框与四角把手（鼠标事件由编辑器处理）。"""



    HANDLE_R = 6

    HANDLE_MARGIN = 6



    def __init__(self, editor: "KnowledgeContentEdit") -> None:

        super().__init__(editor.viewport())

        self._editor = editor

        self._inner = QRect()

        self.setObjectName("ImageViewportOverlay")

        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.setAttribute(Qt.WA_NoSystemBackground, True)

        self.setAutoFillBackground(False)

        # 父编辑器有样式表时，子控件默认会铺一层不透明底，把图片盖成白块。

        self.setStyleSheet("#ImageViewportOverlay { background: transparent; border: none; }")



    def set_image_rect(self, rect: QRect) -> None:

        margin = self.HANDLE_MARGIN

        geo = rect.adjusted(-margin, -margin, margin, margin)

        self.setGeometry(geo)

        self._inner = QRect(margin, margin, rect.width(), rect.height())

        self.show()

        self.raise_()

        self.update()



    def hide_overlay(self) -> None:

        self._inner = QRect()

        self.hide()



    def _handle_rect_at(self, corner: QPoint) -> QRect:

        r = self.HANDLE_R + 4

        return QRect(corner.x() - r, corner.y() - r, r * 2, r * 2)



    def viewport_handle_hit(self, vp_pos: QPoint, image_vp_rect: QRect) -> bool:

        """四角把手命中（视口坐标，与绘制位置一致）。"""

        for corner in (

            image_vp_rect.topLeft(),

            image_vp_rect.topRight(),

            image_vp_rect.bottomLeft(),

            image_vp_rect.bottomRight(),

        ):

            if self._handle_rect_at(corner).contains(vp_pos):

                return True

        return False



    def paintEvent(self, event) -> None:  # type: ignore[override]

        if self._inner.isNull() or self._inner.width() < 2:

            return

        p = QPainter(self)

        p.setRenderHint(QPainter.Antialiasing, True)

        r = self._inner

        p.setPen(QPen(QColor("#2563eb"), 2))

        p.setBrush(Qt.NoBrush)

        p.drawRect(r.adjusted(0, 0, -1, -1))

        p.setBrush(QColor("#93c5fd"))

        for corner in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()):

            p.drawEllipse(corner.x() - self.HANDLE_R, corner.y() - self.HANDLE_R, self.HANDLE_R * 2, self.HANDLE_R * 2)


