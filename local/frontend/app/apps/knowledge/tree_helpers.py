"""知识库树数据与图标路径等纯辅助逻辑（无窗口类）。"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PySide2.QtCore import Qt
from PySide2.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide2.QtWidgets import QTreeWidgetItem


def new_knowledge_id(prefix: str) -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def find_knowledge_node(roots: List[Dict[str, Any]], node_id: str) -> Optional[Dict[str, Any]]:
    for r in roots:
        if r.get("id") == node_id:
            return r
        found = find_knowledge_node(r.get("children") or [], node_id)
        if found:
            return found
    return None


def delete_knowledge_node(roots: List[Dict[str, Any]], node_id: str) -> bool:
    for i, r in enumerate(roots):
        if r.get("id") == node_id:
            roots.pop(i)
            return True
        if delete_knowledge_node(r.get("children") or [], node_id):
            return True
    return False


ROLE_KNOWLEDGE_ID = Qt.UserRole
ROLE_KNOWLEDGE_TYPE = Qt.UserRole + 1


def kb_project_root() -> str:
    from app.common.project_paths import frontend_root
    return frontend_root()


def kb_icon_paths() -> Tuple[str, str]:
    from app.common.project_paths import app_icons_dir
    d = app_icons_dir()
    return os.path.join(d, "dir.png"), os.path.join(d, "file.png")


def ensure_kb_png_icons() -> Tuple[str, str]:
    """优先复用记录本图标；缺失时再回退为生成图标。"""
    pdir, pfile = kb_icon_paths()
    if os.path.isfile(pdir) and os.path.isfile(pfile):
        return pdir, pfile
    size = 36

    def _draw_folder(path: str) -> None:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#1d4ed8"), 1))
        p.setBrush(QBrush(QColor("#2563eb")))
        p.drawRoundedRect(4, 6, 16, 12, 2, 2)
        p.drawRoundedRect(4, 12, 28, 20, 3, 3)
        p.end()
        pm.save(path, "PNG")

    def _draw_file(path: str) -> None:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#e2e8f0"), 1.2))
        p.setBrush(QBrush(QColor("#1e293b")))
        doc = QPainterPath()
        doc.moveTo(8, 6)
        doc.lineTo(22, 6)
        doc.lineTo(26, 10)
        doc.lineTo(26, 30)
        doc.lineTo(8, 30)
        doc.closeSubpath()
        p.drawPath(doc)
        p.setPen(QPen(QColor("#94a3b8"), 1))
        for y in (14, 18, 22):
            p.drawLine(11, y, 23, y)
        p.end()
        pm.save(path, "PNG")

    if not os.path.isfile(pdir):
        _draw_folder(pdir)
    if not os.path.isfile(pfile):
        _draw_file(pfile)
    return pdir, pfile


def breadcrumb_titles(roots: List[Dict[str, Any]], node_id: str) -> List[str]:
    out: List[str] = []

    def walk(nodes: List[Dict[str, Any]], acc: List[str]) -> bool:
        for n in nodes:
            nid = str(n.get("id", ""))
            tit = str(n.get("title", "") or "未命名")
            if nid == node_id:
                out.extend(acc + [tit])
                return True
            if walk(n.get("children") or [], acc + [tit]):
                return True
        return False

    walk(roots, [])
    return out


def filter_tree_item_visible(item: QTreeWidgetItem, q: str) -> bool:
    low = q.strip().lower()
    if not low:
        item.setHidden(False)
        for i in range(item.childCount()):
            filter_tree_item_visible(item.child(i), "")
        return True
    child_any = False
    for i in range(item.childCount()):
        if filter_tree_item_visible(item.child(i), q):
            child_any = True
    me = low in item.text(0).lower()
    vis = me or child_any
    item.setHidden(not vis)
    return vis
