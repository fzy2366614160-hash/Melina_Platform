# fixture: expect UI-F04
from PySide2.QtWidgets import QWidget


def apply(w: QWidget) -> None:
    w.setStyleSheet("QWidget { background:#000; }")
