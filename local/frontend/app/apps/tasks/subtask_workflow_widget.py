"""子任务工作流画布（固定场景边界 + 缩放 + 卡片完成）。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import QPointF, QRectF, Qt, Signal
from PySide2.QtGui import QBrush, QColor, QFont, QKeyEvent, QPainter, QPainterPath, QPainterPathStroker, QPen
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStyleOptionGraphicsItem,
    QVBoxLayout,
    QWidget,
)

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_XS, label_css
from app.apps.tasks.work_system_theme import (
    DS_BORDER,
    DS_CARD,
    DS_INPUT,
    DS_MUTED,
    DS_PRIMARY,
    DS_SUCCESS,
    DS_TEXT,
)

from app.common.typography import (
    FONT_BODY,
    FONT_EMPH,
    FONT_H2,
    FONT_H3,
    FONT_PAGE,
    FONT_XS,
)

FONT_SM = FONT_BODY
FONT_MD = FONT_EMPH
DS_GREEN = DS_SUCCESS

from app.apps.tasks.subtask_model import (
    CARD_H,
    CARD_W,
    SCENE_H,
    SCENE_W,
    STATUS_COMPLETED,
    STATUS_NOT_STARTED,
    add_edge,
    add_subtask,
    apply_seq_change,
    auto_layout_subtasks,
    clamp_card_position,
    complete_subtask,
    distribute_weights_evenly,
    ensure_subtasks,
    recalc_after_weight_change,
    remove_edge,
    remove_subtask,
    total_weight,
    weights_valid,
)

CARD_BG_DEFAULT = DS_CARD
CARD_BG_COMPLETED = "#152a1f"
ZOOM_MAX = 2.5


def _bezier_edge_path(p1: QPointF, p2: QPointF) -> QPainterPath:
    path = QPainterPath(p1)
    dx = max(80.0, abs(p2.x() - p1.x()) * 0.45)
    path.cubicTo(QPointF(p1.x() + dx, p1.y()), QPointF(p2.x() - dx, p2.y()), p2)
    return path


class SubtaskEdgeItem(QGraphicsPathItem):
    def __init__(self, edge: Dict[str, Any], owner: "SubtaskWorkflowWidget") -> None:
        super().__init__()
        self.edge = edge
        self._owner = owner
        self.setZValue(1)
        self.setFlag(QGraphicsPathItem.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        pen = QPen(QColor(DS_PRIMARY if not edge.get("dashed") else DS_MUTED), 2.5)
        if edge.get("dashed"):
            pen.setStyle(Qt.DashLine)
        self.setPen(pen)
        self.update_geometry()

    def update_geometry(self) -> None:
        fr = str(self.edge.get("from", ""))
        to = str(self.edge.get("to", ""))
        c1 = self._owner._cards.get(fr)
        c2 = self._owner._cards.get(to)
        if c1 is None or c2 is None:
            return
        self.setPath(_bezier_edge_path(c1.center_scene_pos(), c2.center_scene_pos()))

    def shape(self) -> QPainterPath:  # type: ignore[override]
        path = self.path()
        if path.isEmpty():
            return super().shape()
        stroker = QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(path)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget=None) -> None:  # type: ignore[override]
        pen = self.pen()
        if self.isSelected():
            pen = QPen(QColor("#FBBF24"), 3.5)
            if self.edge.get("dashed"):
                pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self.path())

    def contextMenuEvent(self, event) -> None:  # type: ignore[override]
        menu = QMenu()
        menu.addAction("删除连线", lambda: self._owner._delete_edge(self.edge))
        menu.exec_(event.screenPos())
        event.accept()


class SubtaskCardItem(QGraphicsObject):
    BTN_DONE_RECT = QRectF(CARD_W - 62, CARD_H - 30, 52, 22)

    def __init__(self, subtask: Dict[str, Any], owner: "SubtaskWorkflowWidget") -> None:
        super().__init__()
        self.subtask = subtask
        self._owner = owner
        self.setPos(float(subtask.get("x") or 0), float(subtask.get("y") or 0))
        self.setFlags(
            QGraphicsObject.ItemIsMovable
            | QGraphicsObject.ItemIsSelectable
            | QGraphicsObject.ItemSendsGeometryChanges
        )
        self.setZValue(2)

    def boundingRect(self) -> QRectF:  # type: ignore[override]
        return QRectF(0, 0, CARD_W, CARD_H)

    def _card_bg_color(self) -> str:
        if str(self.subtask.get("status")) == STATUS_COMPLETED:
            return CARD_BG_COMPLETED
        return CARD_BG_DEFAULT

    def paint(self, painter: QPainter, option, widget=None) -> None:  # type: ignore[override]
        done = str(self.subtask.get("status")) == STATUS_COMPLETED
        border = DS_GREEN if done else DS_BORDER
        if self.isSelected():
            border = DS_PRIMARY
        bg = self._card_bg_color()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QBrush(QColor(bg)))
        painter.setPen(QPen(QColor(border), 2))
        painter.drawRoundedRect(QRectF(1, 1, CARD_W - 2, CARD_H - 2), 10, 10)
        seq = self.subtask.get("seq")
        seq_txt = f"#{seq}" if seq is not None else "#-"
        painter.setPen(QColor(DS_MUTED))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(QRectF(10, 8, 48, 18), Qt.AlignLeft, seq_txt)
        painter.setPen(QColor(DS_TEXT))
        painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Bold))
        title = str(self.subtask.get("title", "") or "未命名")[:24]
        painter.drawText(QRectF(10, 28, CARD_W - 20, 40), Qt.AlignLeft | Qt.TextWordWrap, title)
        hours = float(self.subtask.get("hours") or 0)
        painter.setPen(QColor(DS_MUTED))
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.drawText(QRectF(10, 72, CARD_W - 80, 18), Qt.AlignLeft, f"时间: {hours:g}h" if hours else "时间: -")
        painter.drawText(QRectF(10, 90, CARD_W - 80, 18), Qt.AlignLeft, f"权重: {int(self.subtask.get('weight') or 0)}%")
        if not done:
            painter.setBrush(QBrush(QColor(DS_GREEN)))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(self.BTN_DONE_RECT, 6, 6)
            painter.setPen(QColor("#fff"))
            painter.setFont(QFont("Microsoft YaHei UI", 9, QFont.Bold))
            painter.drawText(self.BTN_DONE_RECT, Qt.AlignCenter, "完成")

    def itemChange(self, change, value):  # type: ignore[override]
        if change == QGraphicsObject.ItemPositionChange and isinstance(value, QPointF):
            cx, cy = clamp_card_position(float(value.x()), float(value.y()))
            self.subtask["x"] = cx
            self.subtask["y"] = cy
            value = QPointF(cx, cy)
        result = super().itemChange(change, value)
        if change == QGraphicsObject.ItemPositionHasChanged:
            self._owner._update_edge_paths()
        return result

    def center_scene_pos(self) -> QPointF:
        return self.scenePos() + QPointF(CARD_W / 2, CARD_H / 2)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and str(self.subtask.get("status")) != STATUS_COMPLETED:
            local = event.pos()
            if self.BTN_DONE_RECT.contains(local.x(), local.y()):
                self._owner._complete_subtask_card(self.subtask)
                event.accept()
                return
        super().mousePressEvent(event)


class _WorkflowView(QGraphicsView):
    def __init__(self, owner: "SubtaskWorkflowWidget") -> None:
        super().__init__()
        self._owner = owner
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.12 if delta > 0 else 1 / 1.12
        self._owner._zoom_by(factor)
        event.accept()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # type: ignore[override]
        super().scrollContentsBy(dx, dy)
        self._owner._clamp_scroll()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self._owner._delete_selected_edges()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        item = self.itemAt(event.pos())
        if isinstance(item, SubtaskEdgeItem) and event.button() == Qt.LeftButton:
            if not event.modifiers() & Qt.ControlModifier:
                self.scene().clearSelection()
            item.setSelected(True)
            super().mousePressEvent(event)
            return
        if event.button() == Qt.LeftButton:
            while item is not None and not isinstance(item, (SubtaskCardItem, SubtaskEdgeItem)):
                item = item.parentItem()  # type: ignore[assignment]
            if isinstance(item, SubtaskCardItem):
                self._owner._handle_card_click(item, event)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        item = self.itemAt(event.pos())
        while item is not None and not isinstance(item, SubtaskCardItem):
            item = item.parentItem()  # type: ignore[assignment]
        if isinstance(item, SubtaskCardItem):
            self._owner._edit_subtask(item.subtask)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class SubtaskWorkflowWidget(QWidget):
    workflowChanged = Signal()
    subtaskCompleted = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._task: Optional[Dict[str, Any]] = None
        self._cards: Dict[str, SubtaskCardItem] = {}
        self._edge_items: List[SubtaskEdgeItem] = []
        self._connect_from_id: Optional[str] = None
        self._connect_mode = False
        self._zoom = 1.0
        self._zoom_min = 0.15
        self._on_subtask_complete: Optional[Callable[[Dict[str, Any], float, int, int], None]] = None
        self._on_weight_recalc: Optional[Callable[[Dict[str, Any], int, int], None]] = None
        self._build_ui()

    def set_completion_handler(
        self, handler: Optional[Callable[[Dict[str, Any], float, int, int], None]]
    ) -> None:
        self._on_subtask_complete = handler

    def set_weight_recalc_handler(
        self, handler: Optional[Callable[[Dict[str, Any], int, int], None]]
    ) -> None:
        self._on_weight_recalc = handler

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        bar = QHBoxLayout()
        title = QLabel("子任务工作流")
        title.setStyleSheet(label_css(FONT_MD, DS_TEXT, weight=700))
        bar.addWidget(title, 0)
        bar.addStretch(1)
        self._btn_connect = QPushButton("连线")
        for text, slot in (
            ("+ 新建子任务", self._on_add),
            ("自动布局", self._on_auto_layout),
            ("权重总览", self._on_weight_overview),
            ("连线", self._toggle_connect),
        ):
            b = self._btn_connect if text == "连线" else QPushButton(text)
            if text != "连线":
                b.clicked.connect(slot)
            else:
                b.clicked.connect(slot)
            if text == "+ 新建子任务":
                b.setStyleSheet(
                    f"QPushButton {{ background:{DS_PRIMARY}; color:#fff; border:none; "
                    f"border-radius:8px; padding:6px 14px; font-size:{FONT_SM}px; font-weight:600; }}"
                    f"QPushButton:hover {{ background:#2563EB; }}"
                )
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background:transparent; color:{DS_TEXT}; border:1px solid {DS_BORDER}; "
                    f"border-radius:8px; padding:6px 12px; font-size:{FONT_SM}px; }}"
                    f"QPushButton:hover {{ background:{DS_INPUT}; border-color:{DS_PRIMARY}; }}"
                )
            bar.addWidget(b)
        self._lbl_weight = QLabel("总权重: 0%")
        self._lbl_weight.setStyleSheet(label_css(FONT_SM, DS_MUTED))
        bar.addWidget(self._lbl_weight, 0)
        root.addLayout(bar)

        self._scene = QGraphicsScene(self)
        self._scene.setSceneRect(0, 0, SCENE_W, SCENE_H)
        self._scene.setBackgroundBrush(QBrush(QColor("#0B1220")))
        self._view = _WorkflowView(self)
        self._view.setScene(self._scene)
        self._view.setRenderHint(QPainter.Antialiasing)
        self._view.setDragMode(QGraphicsView.ScrollHandDrag)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setFrameShape(QGraphicsView.NoFrame)
        self._view.setMinimumHeight(420)
        self._view.setStyleSheet(f"background:{DS_INPUT}; border:1px solid {DS_BORDER}; border-radius:12px;")
        root.addWidget(self._view, 1)

    def _calc_zoom_bounds(self) -> None:
        vp = self._view.viewport().size()
        if vp.width() <= 0 or vp.height() <= 0:
            self._zoom_min = 0.15
            return
        zx = vp.width() / SCENE_W
        zy = vp.height() / SCENE_H
        self._zoom_min = min(zx, zy, 1.0)

    def _clamp_scroll(self) -> None:
        rect = self._scene.sceneRect()
        scale = self._zoom
        vp = self._view.viewport().rect()
        hbar = self._view.horizontalScrollBar()
        vbar = self._view.verticalScrollBar()
        content_w = rect.width() * scale
        content_h = rect.height() * scale
        hbar.setMaximum(max(0, int(content_w - vp.width())))
        vbar.setMaximum(max(0, int(content_h - vp.height())))
        hbar.setValue(max(hbar.minimum(), min(hbar.value(), hbar.maximum())))
        vbar.setValue(max(vbar.minimum(), min(vbar.value(), vbar.maximum())))

    def bind_task(self, task: Dict[str, Any]) -> None:
        self._task = task
        ensure_subtasks(task)
        self.reload_scene()

    def reload_scene(self, *, focus_subtask_id: str = "") -> None:
        if self._task is None:
            return
        self._scene.clear()
        self._cards.clear()
        self._edge_items.clear()
        self._scene.setSceneRect(0, 0, SCENE_W, SCENE_H)
        self._draw_grid()
        for s in self._task.get("subtasks") or []:
            if isinstance(s, dict):
                card = SubtaskCardItem(s, self)
                self._scene.addItem(card)
                self._cards[str(s.get("id", ""))] = card
        self._rebuild_edges()
        self._update_weight_label()
        if focus_subtask_id:
            card = self._cards.get(focus_subtask_id)
            if card is not None:
                self._focus_on_card(card)
            else:
                self._fit_cards_in_view()
        elif self._cards:
            self._fit_cards_in_view()
        else:
            self._apply_view_zoom(self._zoom_min)
            self._clamp_scroll()

    def _cards_bounds(self) -> QRectF:
        rect: Optional[QRectF] = None
        for card in self._cards.values():
            br = card.mapRectToScene(card.boundingRect())
            rect = br if rect is None else rect.united(br)
        if rect is None:
            return QRectF(0, 0, SCENE_W, SCENE_H)
        return rect.adjusted(-80, -80, 80, 80)

    def _apply_view_zoom(self, zoom: float) -> None:
        self._calc_zoom_bounds()
        self._view.resetTransform()
        self._zoom = max(self._zoom_min, min(zoom, ZOOM_MAX))
        self._view.scale(self._zoom, self._zoom)

    def _focus_on_card(self, card: SubtaskCardItem) -> None:
        self._apply_view_zoom(max(self._zoom_min, min(1.0, ZOOM_MAX)))
        self._view.centerOn(card.center_scene_pos())
        self._clamp_scroll()
        self._scene.clearSelection()
        card.setSelected(True)

    def _fit_cards_in_view(self) -> None:
        bounds = self._cards_bounds()
        self._view.fitInView(bounds, Qt.KeepAspectRatio)
        self._zoom = float(self._view.transform().m11())
        self._calc_zoom_bounds()
        if self._zoom < self._zoom_min:
            self._apply_view_zoom(self._zoom_min)
        elif self._zoom > ZOOM_MAX:
            self._apply_view_zoom(ZOOM_MAX)
        self._clamp_scroll()

    def _draw_grid(self) -> None:
        pen = QPen(QColor(30, 41, 59, 90))
        for x in range(0, int(SCENE_W), 24):
            self._scene.addLine(x, 0, x, SCENE_H, pen).setZValue(0)
        for y in range(0, int(SCENE_H), 24):
            self._scene.addLine(0, y, SCENE_W, y, pen).setZValue(0)

    def _rebuild_edges(self) -> None:
        for e in self._edge_items:
            self._scene.removeItem(e)
        self._edge_items.clear()
        if self._task is None:
            return
        for raw in self._task.get("subtask_edges") or []:
            if isinstance(raw, dict):
                item = SubtaskEdgeItem(raw, self)
                self._scene.addItem(item)
                self._edge_items.append(item)

    def _update_edge_paths(self) -> None:
        for e in self._edge_items:
            e.update_geometry()

    def _update_weight_label(self) -> None:
        if self._task is None:
            return
        subs = self._task.get("subtasks") or []
        tw = total_weight(subs)
        txt = f"总权重: {tw}%"
        if subs and weights_valid(subs):
            txt += "  ✓ 权重正确"
        self._lbl_weight.setText(txt)
        self._lbl_weight.setStyleSheet(
            f"font-size:{FONT_XS}px; color:{'#22C55E' if weights_valid(subs) else '#F97316'}; font-weight:600;"
        )

    def _zoom_by(self, factor: float) -> None:
        self._calc_zoom_bounds()
        new_zoom = max(self._zoom_min, min(ZOOM_MAX, self._zoom * factor))
        actual = new_zoom / self._zoom
        self._zoom = new_zoom
        self._view.scale(actual, actual)
        self._clamp_scroll()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._calc_zoom_bounds()
        if self._zoom < self._zoom_min:
            self._view.resetTransform()
            self._zoom = self._zoom_min
            self._view.scale(self._zoom, self._zoom)
        self._clamp_scroll()

    def _complete_subtask_card(self, sub: Dict[str, Any]) -> None:
        if self._task is None or str(sub.get("status")) == STATUS_COMPLETED:
            return
        hours, ok = self._ask_hours()
        if not ok:
            return
        from_pct, to_pct = complete_subtask(self._task, str(sub.get("id", "")), hours=hours)
        note = str(sub.get("content") or sub.get("title") or "").strip()
        payload = {"subtask": sub, "hours": hours, "from_pct": from_pct, "to_pct": to_pct, "note": note}
        if self._on_subtask_complete:
            self._on_subtask_complete(sub, hours, from_pct, to_pct)
        self.subtaskCompleted.emit(payload)
        self.reload_scene()
        self.workflowChanged.emit()

    def _ask_hours(self) -> tuple:
        d = QDialog(self)
        d.setWindowTitle("完成子任务")
        form = QFormLayout(d)
        sp = QDoubleSpinBox()
        sp.setRange(0, 24)
        sp.setDecimals(1)
        sp.setSingleStep(0.5)
        sp.setValue(1.0)
        form.addRow("消耗时间（小时）", sp)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec_() != QDialog.Accepted:
            return 0.0, False
        return sp.value(), True

    def _delete_edge(self, edge: Dict[str, Any]) -> None:
        if self._task is None:
            return
        remove_edge(self._task, str(edge.get("id", "")))
        self._rebuild_edges()
        self.workflowChanged.emit()

    def _delete_selected_edges(self) -> None:
        if self._task is None:
            return
        sel = [i for i in self._scene.selectedItems() if isinstance(i, SubtaskEdgeItem)]
        if not sel:
            return
        if QMessageBox.question(self, "确认", f"删除选中的 {len(sel)} 条连线？") != QMessageBox.Yes:
            return
        for item in sel:
            remove_edge(self._task, str(item.edge.get("id", "")))
        self._rebuild_edges()
        self.workflowChanged.emit()

    def _on_add(self) -> None:
        if self._task is None:
            return
        new_sub = add_subtask(self._task)
        sid = str(new_sub.get("id", ""))
        card = SubtaskCardItem(new_sub, self)
        self._scene.addItem(card)
        self._cards[sid] = card
        self._rebuild_edges()
        self._update_weight_label()
        self._focus_on_card(card)
        self.workflowChanged.emit()

    def _on_auto_layout(self) -> None:
        if self._task:
            auto_layout_subtasks(self._task)
            self.reload_scene()
            self.workflowChanged.emit()

    def _on_weight_overview(self) -> None:
        if not self._task:
            return
        subs = [s for s in (self._task.get("subtasks") or []) if isinstance(s, dict)]
        if not subs:
            QMessageBox.information(self, "权重总览", "暂无子任务。")
            return
        if QMessageBox.question(self, "权重总览", "是否将权重平均分配到各子任务？") == QMessageBox.Yes:
            distribute_weights_evenly(self._task)
            self.reload_scene()
            self.workflowChanged.emit()

    def _toggle_connect(self) -> None:
        self._connect_mode = not self._connect_mode
        self._connect_from_id = None
        if self._connect_mode:
            self._btn_connect.setStyleSheet(
                f"QPushButton {{ background:rgba(59,130,246,0.25); color:{DS_PRIMARY}; "
                f"border:1px solid {DS_PRIMARY}; border-radius:8px; padding:6px 12px; }}"
            )
            self._view.setDragMode(QGraphicsView.NoDrag)
        else:
            self._btn_connect.setStyleSheet(
                f"QPushButton {{ background:transparent; color:{DS_TEXT}; border:1px solid {DS_BORDER}; "
                f"border-radius:8px; padding:6px 12px; }}"
            )
            self._view.setDragMode(QGraphicsView.ScrollHandDrag)

    def _handle_card_click(self, card: SubtaskCardItem, event) -> None:
        if event.button() == Qt.RightButton:
            self._card_context_menu(card, event.screenPos())
            return
        if self._connect_mode and self._task:
            tid = str(card.subtask.get("id", ""))
            if not self._connect_from_id:
                self._connect_from_id = tid
                card.setSelected(True)
                return
            if self._connect_from_id != tid:
                add_edge(self._task, self._connect_from_id, tid)
                self._connect_from_id = None
                self._connect_mode = False
                self._toggle_connect()
                self._rebuild_edges()
                self.workflowChanged.emit()

    def _card_context_menu(self, card: SubtaskCardItem, global_pos) -> None:
        menu = QMenu(self)
        menu.addAction("编辑", lambda: self._edit_subtask(card.subtask))
        if str(card.subtask.get("status")) != STATUS_COMPLETED:
            menu.addAction("完成", lambda: self._complete_subtask_card(card.subtask))
        menu.addAction("删除", lambda: self._delete_subtask(str(card.subtask.get("id", ""))))
        menu.exec_(global_pos)

    def _delete_subtask(self, sid: str) -> None:
        if self._task and QMessageBox.question(self, "确认", "删除该子任务？") == QMessageBox.Yes:
            remove_subtask(self._task, sid)
            self.reload_scene()
            self.workflowChanged.emit()

    def _edit_subtask(self, sub: Dict[str, Any]) -> None:
        if self._task is None:
            return
        d = QDialog(self)
        d.setWindowTitle("编辑子任务")
        d.resize(480, 420)
        form = QFormLayout(d)
        title = QLineEdit(str(sub.get("title", "")))
        seq = QSpinBox()
        seq.setRange(0, 999)
        seq.setSpecialValueText("未设置")
        cur_seq = sub.get("seq")
        seq.setValue(int(cur_seq) if cur_seq is not None else 0)
        weight = QSpinBox()
        weight.setRange(0, 100)
        weight.setValue(int(sub.get("weight") or 0))
        hours = QDoubleSpinBox()
        hours.setRange(0, 99)
        hours.setDecimals(1)
        hours.setValue(float(sub.get("hours") or 0))
        content = QPlainTextEdit(str(sub.get("content") or ""))
        content.setMinimumHeight(120)
        form.addRow("标题", title)
        form.addRow("任务序号", seq)
        form.addRow("权重 %", weight)
        form.addRow("时间（小时）", hours)
        form.addRow("任务内容", content)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec_() != QDialog.Accepted:
            return
        old_weight = int(sub.get("weight") or 0)
        was_done = str(sub.get("status")) == STATUS_COMPLETED
        sub["title"] = title.text().strip() or "未命名"
        new_seq = None if seq.value() == 0 else seq.value()
        apply_seq_change(self._task, str(sub.get("id", "")), new_seq)
        sub["weight"] = weight.value()
        sub["hours"] = hours.value()
        sub["content"] = content.toPlainText().strip()
        if was_done and old_weight != weight.value():
            delta = recalc_after_weight_change(self._task, str(sub.get("id", "")))
            if delta and self._on_weight_recalc:
                self._on_weight_recalc(sub, delta[0], delta[1])
        for card in self._cards.values():
            if str(card.subtask.get("id")) == str(sub.get("id")):
                card.update()
                break
        self._update_weight_label()
        self.workflowChanged.emit()
