# fixture: expect UI-F03
from PySide2.QtGui import QFont


def bad() -> None:
    f = QFont()
    f.setPointSize(18)
