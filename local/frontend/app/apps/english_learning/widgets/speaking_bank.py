# -*- coding: utf-8 -*-
"""口语题库页：汇总所有口语题卡（按一级 · 二级 分组展示）。

对应需求：首页点击「题库」后，把每一道题的上级（一级 + 二级节点）作为标题展示，
二级节点下的所有题目放一起；录音信息也可在这里查询 / 新增录音（做题）。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.apps.english_learning import theme as el_theme
from app.apps.english_learning.widgets.block_flow import SpeakingQuestionBlock


class SpeakingBankPage(QWidget):
    """口语题库：一级 · 二级 分组 + 每题口语题卡（含录音 UI）。"""

    def __init__(self, workspace: Dict[str, Any], on_save: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ws = workspace
        self._on_save = on_save

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # 搜索条
        search_row = QHBoxLayout()
        slabel = QLabel("搜索")
        slabel.setStyleSheet(f"color:{el_theme.TEXT_SECONDARY}; font-size:" + str(FONT_XS) + "px; font-weight:700;")
        self._search = QLineEdit()
        self._search.setPlaceholderText("按题目 / 场景过滤…")
        self._search.setStyleSheet(el_theme.dialog_input_qss())
        self._search.textChanged.connect(lambda _: self.refresh())
        search_row.addWidget(slabel)
        search_row.addWidget(self._search, 1)
        root.addLayout(search_row)

        self._summary = QLabel("")
        self._summary.setStyleSheet(f"color:{el_theme.TEXT_SECONDARY}; font-size:" + str(FONT_XS) + "px;")
        root.addWidget(self._summary)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:#0b1220; border:none; }")
        self._host = QWidget()
        self._lay = QVBoxLayout(self._host)
        self._lay.setContentsMargins(16, 14, 16, 14)
        self._lay.setSpacing(14)
        self._lay.addStretch(1)
        scroll.setWidget(self._host)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        q = self._search.text().strip().lower()
        items = elm.collect_all_speaking_questions(self._ws)
        if q:
            items = [it for it in items if self._match(it, q)]
        self._summary.setText(f"共 {len(items)} 道口语题" + (f"（匹配「{q}」）" if q else ""))

        # 按 二级节点 分组（保留顺序）
        groups: "Dict[str, Dict[str, Any]]" = {}
        order: List[str] = []
        for it in items:
            cid = str(it.get("child_id", ""))
            if cid not in groups:
                groups[cid] = {
                    "top": str(it.get("top_title", "")),
                    "child": str(it.get("child_title", "")),
                    "items": [],
                }
                order.append(cid)
            groups[cid]["items"].append(it)

        # 重建
        while self._lay.count() > 1:
            it = self._lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

        if not order:
            tip = QLabel("（暂无口语题：可在口语「题库」的二级场景文章里插入「口语题卡」）")
            tip.setStyleSheet(f"color:{el_theme.TEXT_DIM}; padding:8px;")
            self._lay.insertWidget(0, tip)
            return

        for cid in order:
            g = groups[cid]
            hdr = QLabel(f"{g['top']}  ·  {g['child']}")
            hdr.setStyleSheet(
                f"color:{el_theme.ACCENT}; font-size:" + str(FONT_BODY) + "px; font-weight:800; "
                f"padding:6px 0; border-bottom:1px solid {el_theme.BORDER};"
            )
            self._lay.insertWidget(self._lay.count() - 1, hdr)
            for it in g["items"]:
                blk = SpeakingQuestionBlock(it["card"], self._on_save, self._host)
                self._lay.insertWidget(self._lay.count() - 1, blk)

    @staticmethod
    def _match(it: Dict[str, Any], q: str) -> bool:
        card = it.get("card") or {}
        hay = " ".join([
            str(card.get("title", "")),
            str(card.get("scenario", "")),
            str(card.get("prompt", "")),
            str(it.get("top_title", "")),
            str(it.get("child_title", "")),
        ]).lower()
        return q in hay
