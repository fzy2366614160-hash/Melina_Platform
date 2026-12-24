import re, pathlib

ROOT = pathlib.Path(r"E:\Python\pythonProjectAI\LLM\pyside\app\apps\english_learning")
# mini_dict_popup.py was already bumped in the previous session -> skip to avoid +4
SKIP_FILES = {"mini_dict_popup.py"}

# Only skip TRUE interactive controls (buttons / selects / scrollbars / indicators).
# NOTE: QFrame / QTreeWidget / QListWidget / QLabel / QTextEdit are content containers,
# so they are intentionally NOT skipped.
CONTROL = [
    "QPushButton", "QToolButton", "QCheckBox", "QRadioButton", "QTabBar",
    "QTabWidget", "QScrollBar", "QHeaderView", "QComboBox", "QSpinBox",
    "QDateTimeEdit", "QMenu", "QToolTip", "QSizeGrip", "QAbstractSpinBox",
]

fs_re = re.compile(r'font-size:\s*(\d+)\s*px')

for py in ROOT.rglob("*.py"):
    if py.name in SKIP_FILES:
        continue
    text = py.read_text(encoding="utf-8")
    lines = text.split("\n")
    changed = False
    for i, line in enumerate(lines):
        if "font-size" not in line:
            continue
        # skip lines that style a button/interactive control selector
        if any(c in line for c in CONTROL):
            continue
        def repl(m):
            return f"font-size:{int(m.group(1)) + 2}px"
        new_line, cnt = fs_re.subn(repl, line)
        if cnt:
            lines[i] = new_line
            changed = True
    if changed:
        py.write_text("\n".join(lines), encoding="utf-8")
        print("updated", py.relative_to(ROOT))
