"""粘贴图片诊断。每次粘贴追加一行到 backend/data/_media/paste_debug.log。"""

from __future__ import annotations

import os
import time
import traceback
from typing import Any, List

_until = 0.0
_seq = 0


def log_path() -> str:
    from app.common.data_paths import resolve_data_directory

    folder = os.path.join(resolve_data_directory(), "_media")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "paste_debug.log")


def write(text: str) -> None:
    try:
        path = log_path()
        if os.path.isfile(path) and os.path.getsize(path) > 200_000:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                tail = handle.readlines()[-80:]
            with open(path, "w", encoding="utf-8") as handle:
                handle.writelines(tail)
        stamp = time.strftime("%H:%M:%S")
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {text.rstrip()}\n")
    except Exception:
        return


def note_activity(kind: str) -> None:
    """粘贴后 2 秒内如果发生导出或重新载入，把调用栈记下来。"""
    if time.monotonic() > _until:
        return
    frames = traceback.extract_stack()[:-2][-8:]
    stack = " | ".join(f"{os.path.basename(f.filename)}:{f.lineno}:{f.name}" for f in frames)
    write(f"{kind} {stack}")


def _formats(source: Any) -> List[str]:
    try:
        return [str(item) for item in source.formats()]
    except Exception:
        return []


def describe_mime(source: Any) -> str:
    parts: List[str] = []
    for fmt in _formats(source):
        size = -1
        head = ""
        try:
            raw = bytes(source.data(fmt))
            size = len(raw)
            head = raw[:12].hex()
        except Exception:
            size = -1
        parts.append(f"{fmt} bytes={size} head={head}")
    flags = []
    for name in ("hasImage", "hasHtml", "hasText", "hasUrls"):
        fn = getattr(source, name, None)
        if callable(fn):
            try:
                flags.append(f"{name}={bool(fn())}")
            except Exception:
                flags.append(f"{name}=err")
    html = ""
    if getattr(source, "hasHtml", lambda: False)():
        try:
            html = str(source.html() or "").replace("\n", " ")[:180]
        except Exception:
            html = "<html-error>"
    text = ""
    if getattr(source, "hasText", lambda: False)():
        try:
            text = str(source.text() or "").replace("\n", " ")[:80]
        except Exception:
            text = "<text-error>"
    return "formats=[" + "; ".join(parts) + "] " + " ".join(flags) + f" text={text!r} html={html!r}"


def describe_document(editor: Any) -> str:
    from PySide2.QtGui import QTextDocument

    doc = editor.document()
    base = ""
    try:
        base = doc.baseUrl().toString()
    except Exception:
        base = ""
    images: List[str] = []
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                imgf = fmt.toImageFormat()
                name = str(imgf.name())
                res = doc.resource(QTextDocument.ImageResource, name)
                kind = type(res).__name__ if res is not None else "None"
                null = ""
                if res is not None and hasattr(res, "isNull"):
                    null = f" null={res.isNull()}"
                images.append(
                    f"name={name!r} res={kind}{null} fmt={imgf.width():.0f}x{imgf.height():.0f}"
                )
            it += 1
        block = block.next()
    html_imgs: List[str] = []
    try:
        import re

        for match in re.finditer(r"<img\b[^>]*>", editor.toHtml() or "", flags=re.IGNORECASE):
            html_imgs.append(match.group(0)[:160])
    except Exception:
        html_imgs.append("<html-error>")
    state = "NO_IMAGE" if not images else "HAS_IMAGE"
    if any("res=None" in item for item in images):
        state = "BROKEN_RESOURCE"
    return f"{state} base={base!r} images=[{' ; '.join(images)}] html=[{' ; '.join(html_imgs)}]"


def sample_viewport(editor: Any) -> str:
    if not editor.isVisible():
        return "viewport=hidden"
    try:
        grab = editor.viewport().grab()
        image = grab.toImage()
    except Exception as exc:
        return f"viewport=grab-failed {exc}"
    white = 0
    saturated = 0
    width = min(image.width(), 240)
    height = min(image.height(), 160)
    for y in range(height):
        for x in range(width):
            color = image.pixelColor(x, y)
            if color.red() > 235 and color.green() > 235 and color.blue() > 235:
                white += 1
            elif max(color.red(), color.green(), color.blue()) - min(color.red(), color.green(), color.blue()) > 80:
                saturated += 1
    return f"viewport white={white} saturated={saturated} sample={width}x{height}"


class PasteTrace:
    def __init__(self, editor: Any, source: Any) -> None:
        global _seq, _until
        _seq += 1
        _until = time.monotonic() + 2.0
        self.editor = editor
        self.seq = _seq
        self.branch = "unset"
        self._finished = False
        write(f"--- paste#{self.seq} {describe_mime(source)}")

    def finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        write(f"paste#{self.seq} branch={self.branch} {describe_document(self.editor)} {sample_viewport(self.editor)}")
        self._show_hint()
        for delay, label in ((0, "t0"), (500, "t500"), (1200, "t1200")):
            _schedule(self.editor, self.seq, delay, label)

    def fail(self, exc: BaseException) -> None:
        write(f"paste#{self.seq} EXCEPTION {type(exc).__name__}: {exc}")

    def _show_hint(self) -> None:
        try:
            from PySide2.QtCore import QPoint
            from PySide2.QtWidgets import QToolTip

            if not self.editor.isVisible():
                return
            QToolTip.showText(
                self.editor.mapToGlobal(QPoint(16, 16)),
                f"粘贴调试 #{self.seq} {self.branch}\n{log_path()}",
                self.editor,
            )
        except Exception:
            return


def _schedule(editor: Any, seq: int, delay: int, label: str) -> None:
    from PySide2.QtCore import QTimer

    def shot() -> None:
        try:
            write(f"paste#{seq} {label} {describe_document(editor)} {sample_viewport(editor)}")
        except RuntimeError:
            write(f"paste#{seq} {label} editor-deleted")
        except Exception as exc:
            write(f"paste#{seq} {label} error {exc}")

    QTimer.singleShot(delay, shot)
