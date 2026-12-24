"""可复用 Studio 组件。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


def studio_card(title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("StudioCard")
    frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)
    head = QLabel(title)
    head.setStyleSheet("font-size:16px;font-weight:700;color:#e6edf3;")
    lay.addWidget(head)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("StudioMuted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
    return frame, lay


def badge(text: str, color: str = "#30363d") -> QLabel:
    lb = QLabel(text)
    lb.setStyleSheet(
        f"background:{color};color:#e6edf3;padding:3px 8px;border-radius:10px;font-size:11px;"
    )
    return lb


def status_dot(ok: bool) -> QLabel:
    color = "#3fb950" if ok else "#f85149"
    dot = QLabel("●")
    dot.setStyleSheet(f"color:{color};font-size:14px;")
    dot.setToolTip("healthy" if ok else "issue")
    return dot


class PipelineWidget(QFrame):
    def __init__(self, steps: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StudioCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(6)
        for i, step in enumerate(steps):
            if i > 0:
                arrow = QLabel("→")
                arrow.setStyleSheet("color:#8b949e;")
                row.addWidget(arrow)
            chip = QLabel(step)
            chip.setStyleSheet(
                "background:#21262d;border:1px solid #30363d;border-radius:6px;padding:6px 10px;color:#c9d1d9;"
            )
            row.addWidget(chip)
        row.addStretch(1)
