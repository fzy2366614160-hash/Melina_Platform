"""支持从剪贴板粘贴图片的富文本编辑区（图片独占行、Tab 制表、撤销）。"""



from __future__ import annotations



import base64
import os
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse



from PySide2.QtCore import QByteArray, QEvent, QPoint, QRect, QRectF, QSize, QUrl, Signal, Qt, QTimer

from PySide2.QtGui import (

    QClipboard,

    QFont,

    QFontMetrics,

    QImage,

    QInputMethodEvent,

    QColor,

    QPainter,

    QPalette,

    QPixmap,

    QTextCharFormat,

    QTextCursor,

    QTextDocument,

    QTextImageFormat,

)

from PySide2.QtWidgets import QApplication, QMessageBox, QTextEdit, QWidget



from app.common import outline_tree
from app.common.rich_html import export_editor_html, import_editor_html

from app.common.widgets.image_preview_dialog import ImagePreviewDialog

from app.common.widgets.image_viewport_overlay import ImageViewportOverlay



_IMG_SRC_RE = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*['"]([^'"]+)['"]""", re.IGNORECASE)

_IMAGE_BYTE_PRIORITY = ("png", "jpeg", "jpg", "webp", "gif")





def _mime_format_name(fmt: Any) -> str:

    if isinstance(fmt, str):

        return fmt.lower()

    if isinstance(fmt, QByteArray):

        return bytes(fmt).decode("latin1", "ignore").lower()

    return str(fmt).lower()





def _bytes_of(data: Any) -> bytes:

    if data is None:

        return b""

    if isinstance(data, QByteArray):

        return bytes(data)

    if isinstance(data, (bytes, bytearray)):

        return bytes(data)

    try:

        return bytes(data)

    except Exception:

        return b""





def _qimage_from_dib(raw: bytes) -> QImage:

    """Windows 截图剪贴板里的 DIB 没有 BMP 文件头，Qt 的 loadFromData 会当成空图。"""

    if len(raw) < 40:

        return QImage()

    if raw[:2] == b"BM":

        img = QImage()

        img.loadFromData(QByteArray(raw), "BMP")

        return img

    header_size = int.from_bytes(raw[0:4], "little")

    if header_size not in (40, 52, 56, 108, 124) or header_size > len(raw):

        return QImage()

    bit_count = int.from_bytes(raw[14:16], "little")

    if bit_count not in (1, 4, 8, 16, 24, 32):

        return QImage()

    offset = 14 + header_size

    if bit_count <= 8:

        colors = int.from_bytes(raw[32:36], "little") or (1 << bit_count)

        offset += colors * 4

    file_size = 14 + len(raw)

    file_header = b"BM" + file_size.to_bytes(4, "little") + b"\x00\x00\x00\x00" + offset.to_bytes(4, "little")

    img = QImage()

    img.loadFromData(QByteArray(file_header + raw), "BMP")

    return img





def _qimage_from_bytes(data: Any) -> QImage:

    img = QImage()

    if data is None:

        return img

    raw = _bytes_of(data)

    if not raw:

        return img

    img.loadFromData(QByteArray(raw))

    if img.isNull():

        img = _qimage_from_dib(raw)

    return img





def _coerce_qimage(obj: Any) -> QImage:

    if isinstance(obj, QImage):

        return QImage(obj)

    if isinstance(obj, QPixmap):

        return obj.toImage()

    if obj is None:

        return QImage()

    to_image = getattr(obj, "toImage", None)

    if callable(to_image):

        try:

            got = to_image()

        except Exception:

            got = None

        if isinstance(got, QImage) and not got.isNull():

            return got

    try:

        made = QImage(obj)

    except Exception:

        return QImage()

    return made if isinstance(made, QImage) else QImage()





def _local_path_from_src(src: str) -> str:

    text = (src or "").strip()

    if not text:

        return ""

    if text.lower().startswith("file:"):

        path = unquote(urlparse(text).path or "")

        if len(path) >= 3 and path[0] == "/" and path[2] == ":":

            path = path[1:]

        return path

    return text if os.path.isfile(text) else ""





def _image_from_html(html: str) -> QImage:

    match = _IMG_SRC_RE.search(html or "")

    if match is None:

        return QImage()

    src = match.group(1).strip()

    if src.lower().startswith("data:image"):

        comma = src.find(",")

        if comma < 0:

            return QImage()

        try:

            raw = base64.b64decode(src[comma + 1:], validate=False)

        except Exception:

            return QImage()

        return _qimage_from_bytes(raw)

    path = _local_path_from_src(src)

    if path and os.path.isfile(path):

        return QImage(path)

    return QImage()





def image_from_mime(source: Any, *, include_html: bool = True) -> QImage:

    """从剪贴板取出真正的像素。Windows 上 imageData() 经常是空白 DIB，PNG 字节才是原图。"""

    formats = []

    try:

        formats = list(source.formats())

    except Exception:

        formats = []

    named = [(_mime_format_name(fmt), fmt) for fmt in formats]

    for token in _IMAGE_BYTE_PRIORITY:

        for name, fmt in named:

            if token not in name:

                continue

            img = _qimage_from_bytes(source.data(fmt))

            if not img.isNull():

                return img

    if getattr(source, "hasImage", lambda: False)():

        img = _coerce_qimage(source.imageData())

        if not img.isNull():

            return img

    for name, fmt in named:

        if not any(token in name for token in ("bmp", "dib", "bitmap", "x-qt-image", "image/")):

            continue

        img = _qimage_from_bytes(source.data(fmt))

        if not img.isNull():

            return img

    if not include_html:

        return QImage()

    html = ""

    if getattr(source, "hasHtml", lambda: False)():

        try:

            html = str(source.html() or "")

        except Exception:

            html = ""

    return _image_from_html(html)





class KnowledgeContentEdit(QTextEdit):

    """支持从剪贴板粘贴图片的富文本编辑区（图片独占行、Tab 制表、撤销）。"""



    paste_max_image_width = 900

    cursorContextChanged = Signal()

    compositionCommitted = Signal()

    treeModeChanged = Signal(bool)

    PASTE_IMAGE_HEIGHT = 100

    DEFAULT_TAB_ASCII = 4
    DEFAULT_TAB_CJK = 4



    def __init__(self, parent: Optional[QWidget] = None) -> None:

        super().__init__(parent)

        paper = self.palette()
        paper.setColor(QPalette.Base, QColor("#111827"))
        paper.setColor(QPalette.Text, QColor("#e2e8f0"))
        self.setPalette(paper)

        self.setUndoRedoEnabled(True)

        self._img_aspect: Dict[str, float] = {}

        self._img_overlay: Optional[ImageViewportOverlay] = None
        self._img_resize_dragging = False
        self._img_resize_start_global_x = 0
        self._img_resize_start_w = 0
        self._preedit_active = False

        self._cursor_ctx_timer = QTimer(self)

        self._cursor_ctx_timer.setSingleShot(True)

        self._cursor_ctx_timer.timeout.connect(self._emit_cursor_context_deferred)

        self.selectionChanged.connect(self._on_selection_for_image_overlay)

        self.selectionChanged.connect(self._schedule_cursor_context_refresh)

        self.cursorPositionChanged.connect(self._on_cursor_position_changed_impl)

        self._tab_stop_font_key: Optional[Tuple[float, str]] = None

        if self.property("tab_indent_ascii") is None:
            self.setProperty("tab_indent_ascii", self.DEFAULT_TAB_ASCII)
        if self.property("tab_indent_cjk") is None:
            self.setProperty("tab_indent_cjk", self.DEFAULT_TAB_CJK)
        if self.property("tab_continue_on_enter") is None:
            self.setProperty("tab_continue_on_enter", True)
        if self.property("tree_mode") is None:
            self.setProperty("tree_mode", False)
        if self.property("indent_mode") is None:
            self.setProperty("indent_mode", "char")

        self._apply_tab_stop_width()
        self.setCursor(Qt.IBeamCursor)
        self.viewport().setCursor(Qt.IBeamCursor)

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self.setCursor(Qt.IBeamCursor)
        self.viewport().setCursor(Qt.IBeamCursor)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self.unsetCursor()
        self.viewport().unsetCursor()
        super().leaveEvent(event)

    def is_tab_continue_on_enter_enabled(self) -> bool:
        v = self.property("tab_continue_on_enter")
        return True if v is None else bool(v)

    def set_tab_continue_on_enter(self, on: bool) -> None:
        self.setProperty("tab_continue_on_enter", bool(on))

    def uses_block_indent(self) -> bool:
        return str(self.property("indent_mode") or "char").strip().lower() == "block"

    def is_tree_mode_enabled(self) -> bool:
        return bool(self.property("tree_mode"))

    def set_tree_mode(self, on: bool) -> None:
        on = bool(on)
        if self.is_tree_mode_enabled() == on:
            return
        self.setProperty("tree_mode", on)
        self.treeModeChanged.emit(on)

    def apply_tree_format_to_selection(self) -> bool:
        """将选区（无选区则当前行）转为 ● 列表；层级仅由行首 Tab 表示。"""
        cur = self.textCursor()
        if not cur.hasSelection():
            cur.select(QTextCursor.LineUnderCursor)
        text = cur.selectedText().replace("\u2029", "\n")
        if not text.strip():
            return False
        ascii_n, _ = self.tab_indent_units()
        new_text = outline_tree.format_text_block_as_tree(text, ascii_tab_width=ascii_n)
        cur.insertText(new_text)
        self.set_tree_mode(True)
        if self.uses_block_indent():
            self.migrate_leading_tabs_to_block_indent()
        return True

    def _plain_lines(self) -> List[str]:
        return self.document().toPlainText().replace("\r\n", "\n").replace("\r", "\n").split("\n")

    def _line_index_at_position(self, pos: int) -> int:
        if pos <= 0:
            return 0
        head = self.document().toPlainText()[:pos]
        return head.count("\n")

    def _current_line_context(self) -> Tuple[int, str, List[str]]:
        cur = self.textCursor()
        pos = cur.position()
        lines = self._plain_lines()
        line_idx = min(self._line_index_at_position(pos), max(0, len(lines) - 1))
        c = QTextCursor(self.document())
        c.setPosition(pos)
        c.movePosition(QTextCursor.StartOfLine)
        c.movePosition(QTextCursor.EndOfLine, QTextCursor.KeepAnchor)
        line_text = c.selectedText().replace("\u2029", "")
        return line_idx, line_text, lines

    def _leading_indent_units(self, line_text: str) -> int:
        """行首缩进层级；块模式下读段落 indent，字符模式下数 Tab/空格。"""
        if self.uses_block_indent():
            return max(0, self.textCursor().blockFormat().indent())
        ascii_n, _ = self.tab_indent_units()
        if self.is_tree_mode_enabled():
            return outline_tree.indent_depth_for_tree(line_text, ascii_tab_width=ascii_n)
        return outline_tree.count_leading_indent_levels(line_text, ascii_tab_width=ascii_n)

    def _leading_raw_indent_chars(self, line_text: str) -> int:
        ascii_n, _ = self.tab_indent_units()
        return outline_tree.leading_raw_indent_chars(line_text, ascii_tab_width=ascii_n)

    def _one_level_indent_text(self) -> str:
        self._apply_tab_stop_width()
        return "\t"

    def _indent_continuation_text(self, levels: int) -> str:
        if levels <= 0:
            return ""
        return "\t" * levels

    def _handle_return_key(self) -> bool:
        tree = self.is_tree_mode_enabled()
        tab_cont = self.is_tab_continue_on_enter_enabled()
        if not tree and not tab_cont:
            return False
        if self.uses_block_indent():
            return self._handle_return_key_block()
        line_idx, line_text, all_lines = self._current_line_context()
        levels = self._leading_indent_units(line_text)
        if not tree and levels <= 0:
            return False
        ascii_n, _ = self.tab_indent_units()
        if tree:
            suffix = outline_tree.new_line_after_enter(
                line_idx, all_lines, tree_mode=True, ascii_tab_width=ascii_n
            )
        else:
            suffix = self._indent_continuation_text(levels)
        if not suffix:
            return False
        self.textCursor().insertText("\n" + suffix)
        return True

    def _handle_return_key_block(self) -> bool:
        """块缩进：换行后整段（含自动折行）保持同一缩进，树模式仅续 ●。"""
        cur = self.textCursor()
        levels = max(0, cur.blockFormat().indent())
        tree = self.is_tree_mode_enabled()
        if not tree and levels <= 0:
            return False
        suffix = outline_tree._TREE_BULLET if tree else ""
        cur.beginEditBlock()
        cur.insertText("\n" + suffix)
        fmt = cur.blockFormat()
        fmt.setIndent(levels)
        cur.setBlockFormat(fmt)
        cur.endEditBlock()
        self.setTextCursor(cur)
        return True

    def migrate_leading_tabs_to_block_indent(self) -> None:
        """把行首 Tab 转为段落 block indent，避免折行后缩进丢失。"""
        if not self.uses_block_indent():
            return
        self._apply_tab_stop_width()
        doc = self.document()
        ascii_n, _ = self.tab_indent_units()
        block = doc.firstBlock()
        while block.isValid():
            text = block.text()
            if self.is_tree_mode_enabled():
                tab_depth = outline_tree.indent_depth_for_tree(text, ascii_tab_width=ascii_n)
                _, rest = outline_tree.split_leading_tabs(text)
                new_text = rest
            else:
                tab_depth = outline_tree.count_leading_indent_levels(text, ascii_tab_width=ascii_n)
                new_text = text[outline_tree.leading_raw_indent_chars(text, ascii_tab_width=ascii_n) :]
            bc = QTextCursor(block)
            fmt = block.blockFormat()
            if abs(float(fmt.textIndent())) > 0.02:
                fmt.setTextIndent(0.0)
            existing = max(0, int(fmt.indent()))
            if tab_depth > 0:
                target_indent = tab_depth
            elif existing > 0:
                target_indent = existing
            else:
                target_indent = 0
            if fmt.indent() != target_indent:
                fmt.setIndent(target_indent)
                bc.setBlockFormat(fmt)
            if new_text != text:
                bc.setPosition(block.position())
                bc.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                bc.insertText(new_text)
            block = block.next()

    def tab_indent_units(self) -> Tuple[int, int]:
        """(英文字符数, 汉字数) — Tab 缩进 / Shift+Tab 反缩进步长。"""
        try:
            ascii_n = int(self.property("tab_indent_ascii"))
        except (TypeError, ValueError):
            ascii_n = self.DEFAULT_TAB_ASCII
        try:
            cjk_n = int(self.property("tab_indent_cjk"))
        except (TypeError, ValueError):
            cjk_n = self.DEFAULT_TAB_CJK
        return max(1, ascii_n), max(1, cjk_n)

    @staticmethod
    def _is_cjk_char(ch: str) -> bool:
        if not ch or ch == "\t" or ch == " ":
            return False
        o = ord(ch)
        return (
            0x4E00 <= o <= 0x9FFF
            or 0x3400 <= o <= 0x4DBF
            or 0x3000 <= o <= 0x303F
            or 0xFF00 <= o <= 0xFFEF
        )

    def is_preedit_active(self) -> bool:
        return bool(self._preedit_active)

    def _ime_busy(self) -> bool:
        if self._preedit_active:
            return True
        im = QApplication.inputMethod()
        return im is not None and im.isVisible()

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:  # type: ignore[override]
        self._preedit_active = bool(event.preeditString())
        super().inputMethodEvent(event)
        if event.commitString():
            self._preedit_active = False
            self.compositionCommitted.emit()

    def export_html_for_storage(self) -> str:

        return export_editor_html(self)



    def load_html_from_storage(self, html: str) -> None:

        import_editor_html(self, html)
        if self.uses_block_indent():
            self.migrate_leading_tabs_to_block_indent()



    def _schedule_cursor_context_refresh(self) -> None:

        if self._ime_busy():
            return
        self._cursor_ctx_timer.stop()

        self._cursor_ctx_timer.start(250)



    def _emit_cursor_context_deferred(self) -> None:

        self.cursorContextChanged.emit()



    def _on_cursor_position_changed_impl(self) -> None:

        if self._ime_busy():
            return
        f = self.currentFont()

        if f.pointSizeF() <= 0 and f.pointSize() <= 0:

            f = self.font()

        key = (round(float(f.pointSizeF() or f.pointSize()), 2), str(f.family()))

        if self._tab_stop_font_key != key:

            self._tab_stop_font_key = key

            self._apply_tab_stop_width()

        self._schedule_cursor_context_refresh()



    def _indent_pixel_width(self) -> int:
        """一个 Tab 制表位 = ascii_n 个拉丁字母平均宽度（像素）。"""
        f = self.currentFont()
        if f.pointSizeF() <= 0 and f.pointSize() <= 0:
            f = self.font()
        fm = QFontMetrics(f)
        ascii_n, _ = self.tab_indent_units()
        try:
            avg = float(fm.averageCharWidth())
        except Exception:
            avg = 0.0
        if avg <= 0:
            samples = "ABCD"
            avg = sum(fm.horizontalAdvance(c) for c in samples) / len(samples)
        return max(8, int(round(ascii_n * avg)))

    def _apply_tab_stop_width(self) -> None:
        tab_px = self._indent_pixel_width()
        try:
            self.document().setIndentWidth(float(tab_px))
        except Exception:
            pass
        doc = self.document()
        if doc is not None:
            try:
                opt = doc.defaultTextOption()
                opt.setTabStopDistance(float(tab_px))
                doc.setDefaultTextOption(opt)
            except Exception:
                pass
        try:
            self.setTabStopDistance(float(tab_px))
        except Exception:
            try:
                self.setTabStopWidth(tab_px)
            except Exception:
                pass

    def _blocks_in_range(self, start: int, end: int) -> List[Any]:
        seen: List[Any] = []
        c = QTextCursor(self.document())
        c.setPosition(max(0, start))
        limit = max(start, end)
        while c.position() <= limit:
            block = c.block()
            if block not in seen:
                seen.append(block)
            if not c.movePosition(QTextCursor.NextBlock):
                break
        return seen

    def _adjust_block_indent_lines(self, delta: int) -> None:
        """块缩进：光标在行内任意位置时，调整当前行或选区各行缩进。"""
        cur = self.textCursor()
        cur.beginEditBlock()
        if cur.hasSelection():
            for block in self._blocks_in_range(cur.selectionStart(), cur.selectionEnd()):
                bc = QTextCursor(block)
                fmt = block.blockFormat()
                fmt.setIndent(max(0, fmt.indent() + delta))
                bc.setBlockFormat(fmt)
        else:
            fmt = cur.blockFormat()
            fmt.setIndent(max(0, fmt.indent() + delta))
            cur.setBlockFormat(fmt)
        cur.endEditBlock()
        self.setTextCursor(cur)

    def _aspect_for_image_name(self, name: str) -> float:

        if name in self._img_aspect:

            return float(self._img_aspect[name])

        pix = self.document().resource(QTextDocument.ImageResource, name)

        if isinstance(pix, (QPixmap, QImage)) and not pix.isNull() and pix.height() > 0:

            a = float(pix.width()) / float(pix.height())

            self._img_aspect[name] = a

            return a

        return 1.0



    def _viewport_content_offset(self) -> QPoint:
        """PySide2 部分版本未导出 contentOffset，用 frame 边距近似。"""
        try:
            off = super().contentOffset()  # type: ignore[attr-defined]
            if off is not None:
                return off
        except AttributeError:
            pass
        fw = max(0, self.frameWidth())
        return QPoint(fw, fw)

    def _doc_to_viewport(self, doc_rect: QRectF) -> QRect:
        if doc_rect.isNull() or doc_rect.width() < 1 or doc_rect.height() < 1:
            return QRect()
        # 视口原点就是文档原点。样式表 padding 已经算进 frame，不能再加一遍。
        sx = self.horizontalScrollBar().value()
        sy = self.verticalScrollBar().value()
        return QRect(
            int(round(doc_rect.x() - sx)),
            int(round(doc_rect.y() - sy)),
            max(1, int(round(doc_rect.width()))),
            max(1, int(round(doc_rect.height()))),
        )



    def _image_format_at(self, pos: int) -> Optional[QTextImageFormat]:

        doc = self.document()

        if pos < 0 or pos >= doc.characterCount():

            return None

        c = QTextCursor(doc)

        c.setPosition(pos)

        if not c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1):

            return None

        fmt = c.charFormat()

        if not fmt.isImageFormat():

            return None

        return QTextImageFormat(fmt.toImageFormat())



    @staticmethod

    def _line_cursor_x(line, index: int) -> float:

        try:

            val = line.cursorToX(index)

        except Exception:

            return 0.0

        if isinstance(val, tuple):

            return float(val[0])

        return float(val)



    def _resource_image_size(self, name: str) -> Tuple[int, int]:

        doc = self.document()

        for key in (name, QUrl(name)):

            res = doc.resource(QTextDocument.ImageResource, key)

            if isinstance(res, (QPixmap, QImage)) and not res.isNull() and res.height() > 0:

                return int(res.width()), int(res.height())

        return 0, 0



    def _image_doc_rect(self, pos: int) -> Optional[QRectF]:

        imgf = self._image_format_at(pos)

        if imgf is None:

            return None

        w = int(round(imgf.width())) if imgf.width() > 0 else 0

        h = int(round(imgf.height())) if imgf.height() > 0 else 0

        if w <= 0 or h <= 0:

            rw, rh = self._resource_image_size(str(imgf.name()))

            w = w or rw

            h = h or rh

        if w <= 0 or h <= 0:

            return None

        c = QTextCursor(self.document())

        c.setPosition(pos)

        block = c.block()

        bl = block.layout()

        if bl is None:

            return None

        pos_in_block = pos - block.position()

        line = bl.lineForTextPosition(pos_in_block)

        if not line.isValid():

            return None

        block_rect = self.document().documentLayout().blockBoundingRect(block)

        x0 = self._line_cursor_x(line, pos_in_block)

        x1 = self._line_cursor_x(line, pos_in_block + 1)

        layout_w = x1 - x0

        img_w = layout_w if layout_w >= 1.0 else float(w)

        img_h = float(h)

        img_x = block_rect.x() + line.x() + x0

        img_y = block_rect.y() + line.y() + line.ascent() - img_h

        return QRectF(img_x, img_y, img_w, img_h)



    def _image_viewport_rect(self, pos: int) -> Optional[QRect]:
        """文档布局坐标转视口坐标（勿混用 cursorRect 与 line.x/y）。"""
        doc_r = self._image_doc_rect(pos)
        if doc_r is None:
            return None
        vp = self._doc_to_viewport(doc_r)
        return vp if not vp.isNull() else None



    def _image_hit_margin(self) -> int:
        return ImageViewportOverlay.HANDLE_R + ImageViewportOverlay.HANDLE_MARGIN

    def _image_at_viewport_pos(self, vp_pos) -> Optional[Tuple[int, QRect]]:

        c = QTextCursor(self.document())

        c.movePosition(QTextCursor.Start)

        pad = self._image_hit_margin()

        while True:

            pos = c.position()

            if self._image_format_at(pos) is not None:

                r = self._image_viewport_rect(pos)

                if r is not None and r.adjusted(-pad, -pad, pad, pad).contains(vp_pos):

                    return pos, r

            if not c.movePosition(QTextCursor.NextCharacter):

                break

        return None



    def _select_image_at(self, pos: int) -> Optional[QRect]:

        c = QTextCursor(self.document())

        c.setPosition(pos)

        c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)

        self.setTextCursor(c)

        r = self._image_viewport_rect(pos)

        if r is not None:

            self._ensure_image_overlay().set_image_rect(r)

        return r



    def _on_selection_for_image_overlay(self) -> None:

        if self._ime_busy():
            return
        if self._img_overlay is None:

            return

        cur = self.textCursor()

        if cur.hasSelection() and (cur.selectionEnd() - cur.selectionStart()) == 1:

            if cur.charFormat().isImageFormat():

                r = self._image_viewport_rect(cur.selectionStart())

                if r is not None:

                    self._img_overlay.set_image_rect(r)

                    return

        self._img_overlay.hide_overlay()



    def _ensure_image_overlay(self) -> ImageViewportOverlay:

        if self._img_overlay is None:

            self._img_overlay = ImageViewportOverlay(self)

            self.viewport().installEventFilter(self)

        return self._img_overlay



    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:  # type: ignore[override]

        if watched == self.viewport():

            if event.type() == QEvent.Resize and self._img_overlay is not None:

                if self._img_overlay.isVisible():

                    self._on_selection_for_image_overlay()

            elif event.type() == QEvent.Leave and not self._img_resize_dragging:

                self.viewport().setCursor(Qt.IBeamCursor)

        return super().eventFilter(watched, event)



    def _resize_selected_image(self, target_width: int) -> None:

        cur = self.textCursor()

        if not cur.hasSelection() or not cur.charFormat().isImageFormat():

            return

        tw = max(40, min(4096, int(target_width)))

        imgf = QTextImageFormat(cur.charFormat().toImageFormat())

        name = str(imgf.name())

        aspect = self._aspect_for_image_name(name)

        th = max(1, int(round(tw / max(0.01, aspect))))

        imgf.setWidth(tw)

        imgf.setHeight(th)

        cur.mergeCharFormat(imgf)

        self._on_selection_for_image_overlay()



    def copy(self) -> None:  # type: ignore[override]

        cur = self.textCursor()

        if cur.hasSelection() and (cur.selectionEnd() - cur.selectionStart()) == 1:

            if cur.charFormat().isImageFormat():

                imgf = cur.charFormat().toImageFormat()

                pix = self.document().resource(QTextDocument.ImageResource, str(imgf.name()))

                if isinstance(pix, QPixmap) and not pix.isNull():

                    QApplication.clipboard().setPixmap(pix)

                    return

        super().copy()



    def _line_start_and_column(self) -> Tuple[int, int, str]:
        cur = self.textCursor()
        pos = cur.position()
        c = QTextCursor(self.document())
        c.setPosition(pos)
        c.movePosition(QTextCursor.StartOfLine)
        line_start = c.position()
        c.movePosition(QTextCursor.EndOfLine, QTextCursor.KeepAnchor)
        line_text = c.selectedText().replace("\u2029", "")
        return line_start, pos - line_start, line_text

    def _shrink_indent_before_cursor(self, line_start: int, col: int, line_text: str) -> int:
        """在缩进区内退一格：删光标前的一个 Tab 或一组空格缩进。"""
        ascii_n, _ = self.tab_indent_units()
        indent_chars = self._leading_raw_indent_chars(line_text)
        if col <= 0 or col > indent_chars:
            return 0
        i = col - 1
        if line_text[i] == "\t":
            n = 1
        elif line_text[i] == " ":
            run_start = i
            while run_start > 0 and line_text[run_start - 1] == " ":
                run_start -= 1
            n = min(ascii_n, i - run_start + 1)
        else:
            return 0
        c = QTextCursor(self.document())
        c.setPosition(line_start + col - n)
        c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, n)
        c.removeSelectedText()
        return n

    def _shrink_indent_at_cursor(self, line_start: int, col: int, line_text: str) -> int:
        """在缩进区内 Delete：删光标处的一个 Tab 或一组空格缩进。"""
        ascii_n, _ = self.tab_indent_units()
        indent_chars = self._leading_raw_indent_chars(line_text)
        if col >= indent_chars or col >= len(line_text):
            return 0
        if line_text[col] == "\t":
            n = 1
        elif line_text[col] == " ":
            run_end = col
            while run_end < len(line_text) and line_text[run_end] == " ":
                run_end += 1
            n = min(ascii_n, run_end - col)
        else:
            return 0
        c = QTextCursor(self.document())
        c.setPosition(line_start + col)
        c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, n)
        c.removeSelectedText()
        return n

    def _outdent_at_line_start(self, c: QTextCursor, line_start: int) -> int:
        """从行首删除一个缩进单位：制表符 / ascii_n 空格 / cjk_n 汉字。"""
        ascii_n, cjk_n = self.tab_indent_units()
        c.setPosition(line_start)
        c.movePosition(QTextCursor.EndOfLine, QTextCursor.KeepAnchor)
        line_text = c.selectedText().replace("\u2029", "")
        if not line_text:
            return 0
        c.setPosition(line_start)
        if line_text[0] == "\t":
            c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
            c.removeSelectedText()
            return 1
        space_run = 0
        for ch in line_text:
            if ch == " ":
                space_run += 1
            else:
                break
        if space_run >= ascii_n:
            c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, ascii_n)
            c.removeSelectedText()
            return ascii_n
        if space_run > 0:
            c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, space_run)
            c.removeSelectedText()
            return space_run
        cjk_run = 0
        for ch in line_text:
            if self._is_cjk_char(ch):
                cjk_run += 1
            else:
                break
        if cjk_run >= cjk_n:
            c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, cjk_n)
            c.removeSelectedText()
            return cjk_n
        if cjk_run > 0:
            c.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, cjk_run)
            c.removeSelectedText()
            return cjk_run
        return 0

    def _line_starts_in_range(self, start: int, end: int) -> List[int]:
        """[start, end] 选区覆盖到的各行行首位置（升序）。"""
        out: List[int] = []
        c = QTextCursor(self.document())
        c.setPosition(max(0, start))
        c.movePosition(QTextCursor.StartOfLine)
        line_start = c.position()
        while line_start <= end:
            out.append(line_start)
            if not c.movePosition(QTextCursor.NextBlock):
                break
            line_start = c.position()
        return out

    def _indent_current_line_or_selection(self) -> None:
        """Tab：无论光标在行内何处，均在各行行首增加一层缩进。"""
        if self.uses_block_indent():
            self._adjust_block_indent_lines(1)
            return
        cur = self.textCursor()
        indent = self._one_level_indent_text()
        n = len(indent)
        cur.beginEditBlock()
        if cur.hasSelection():
            start, end = cur.selectionStart(), cur.selectionEnd()
            line_starts = self._line_starts_in_range(start, end)
            for ls in reversed(line_starts):
                ic = QTextCursor(self.document())
                ic.setPosition(ls)
                ic.insertText(indent)
            new_start = start + (n if start > line_starts[0] else 0)
            new_end = end + n * len(line_starts)
            cur.setPosition(new_start)
            cur.setPosition(new_end, QTextCursor.KeepAnchor)
        else:
            line_start, col, _ = self._line_start_and_column()
            ic = QTextCursor(self.document())
            ic.setPosition(line_start)
            ic.insertText(indent)
            cur.setPosition(line_start + col + n)
        cur.endEditBlock()
        self.setTextCursor(cur)

    def _outdent_current_line_or_selection(self) -> None:
        """Shift+Tab：无论光标在行内何处，均在各行行首减少一层缩进。"""
        if self.uses_block_indent():
            self._adjust_block_indent_lines(-1)
            return
        cur = self.textCursor()
        cur.beginEditBlock()
        if cur.hasSelection():
            start, end = cur.selectionStart(), cur.selectionEnd()
            line_starts = self._line_starts_in_range(start, end)
            total_removed = 0
            removed_first = 0
            first_ls = line_starts[0] if line_starts else start
            for ls in reversed(line_starts):
                oc = QTextCursor(self.document())
                removed = self._outdent_at_line_start(oc, ls)
                total_removed += removed
                if ls == first_ls:
                    removed_first = removed
            new_start = start - (removed_first if start > first_ls else 0)
            cur.setPosition(new_start)
            cur.setPosition(end - total_removed, QTextCursor.KeepAnchor)
        else:
            line_start, col, _ = self._line_start_and_column()
            oc = QTextCursor(self.document())
            removed = self._outdent_at_line_start(oc, line_start)
            cur.setPosition(line_start + max(0, col - removed))
        cur.endEditBlock()
        self.setTextCursor(cur)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]

        if event.key() == Qt.Key_Tab and event.modifiers() == Qt.NoModifier:
            self._indent_current_line_or_selection()
            event.accept()
            return

        if event.key() == Qt.Key_Backtab or (
            event.key() == Qt.Key_Tab and event.modifiers() & Qt.ShiftModifier
        ):
            self._outdent_current_line_or_selection()
            event.accept()
            return

        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() == Qt.NoModifier:
            if self._handle_return_key():
                event.accept()
                return

        if event.key() == Qt.Key_Backspace and event.modifiers() == Qt.NoModifier:
            if not self.uses_block_indent():
                cur = self.textCursor()
                if not cur.hasSelection():
                    line_start, col, line_text = self._line_start_and_column()
                    if self._shrink_indent_before_cursor(line_start, col, line_text):
                        event.accept()
                        return

        if event.key() == Qt.Key_Delete and event.modifiers() == Qt.NoModifier:
            if not self.uses_block_indent():
                cur = self.textCursor()
                if not cur.hasSelection():
                    line_start, col, line_text = self._line_start_and_column()
                    if self._shrink_indent_at_cursor(line_start, col, line_text):
                        event.accept()
                        return

        super().keyPressEvent(event)



    def loadResource(self, type_, name):  # type: ignore[no-untyped-def]

        if int(type_) == int(QTextDocument.ImageResource):

            from app.common.rich_html import pixmap_from_source

            text = name.toString() if hasattr(name, "toString") else str(name)

            pix = pixmap_from_source(text)

            if pix is not None and not pix.isNull():

                return pix

        return super().loadResource(type_, name)



    def canInsertFromMimeData(self, source) -> bool:  # type: ignore[no-untyped-def]

        if not image_from_mime(source, include_html=False).isNull():

            return True

        return super().canInsertFromMimeData(source)



    def insertFromMimeData(self, source):  # type: ignore[no-untyped-def]

        from app.common.paste_debug import PasteTrace

        trace = PasteTrace(self, source)

        try:

            preserve = bool(self.property("preserve_rich_paste")) if self.property("preserve_rich_paste") is not None else True

            if (not preserve) and source.hasText():

                trace.branch = "plain-text"

                self.textCursor().insertText(str(source.text()))

                return

            html = ""

            if source.hasHtml():

                try:

                    html = str(source.html() or "")

                except Exception:

                    html = ""

            bitmap = image_from_mime(source, include_html=False)

            if not bitmap.isNull():

                trace.branch = f"bitmap {bitmap.width()}x{bitmap.height()}"

                if html and "<img" in html.lower():

                    cleaned = re.sub(r"<img\b[^>]*>", "", html, flags=re.IGNORECASE)

                    visible = re.sub(r"<[^>]+>", "", cleaned)

                    visible = re.sub(r"&nbsp;", " ", visible, flags=re.IGNORECASE).strip()

                    if visible:

                        self.textCursor().insertHtml(cleaned)

                self._insert_pasted_image(bitmap)

                return

            if html and "<img" in html.lower():

                trace.branch = "html-img"

                from app.common.rich_html import paste_html_with_images

                paste_html_with_images(self, html, alt=None)

                return

            if source.hasUrls():

                from app.common.rich_html import pixmap_from_source

                pasted = False

                for url in source.urls():

                    pix = pixmap_from_source(url.toString())

                    if pix is None or pix.isNull():

                        continue

                    self._insert_pasted_image(pix.toImage())

                    pasted = True

                if pasted:

                    trace.branch = "urls"

                    return

            trace.branch = "qt-default"

            super().insertFromMimeData(source)

            from app.common.rich_html import repair_editor_images

            repair_editor_images(self)

        except Exception as exc:

            trace.fail(exc)

            raise

        finally:

            trace.finish()



    def _insert_pasted_image(self, img: QImage) -> None:

        img = img.convertToFormat(QImage.Format_ARGB32)

        if img.isNull() or img.width() < 1 or img.height() < 1:

            return

        if img.height() > self.PASTE_IMAGE_HEIGHT:

            img = img.scaledToHeight(self.PASTE_IMAGE_HEIGHT, Qt.SmoothTransformation)

        if img.width() > self.paste_max_image_width:

            img = img.scaledToWidth(self.paste_max_image_width, Qt.SmoothTransformation)

        cur = self.textCursor()

        at_empty_start = cur.atBlockStart() and cur.block().length() <= 1

        if not at_empty_start:

            cur.insertBlock()

        # insertImage 会在 C++ 里登记像素。自己用相对路径 addResource(QImage) 画出来是破损图标。

        cur.insertImage(img)

        pos = max(0, cur.position() - 1)

        stamped = QTextCursor(self.document())

        stamped.setPosition(pos)

        stamped.setPosition(pos + 1, QTextCursor.KeepAnchor)

        if stamped.charFormat().isImageFormat():

            imgf = stamped.charFormat().toImageFormat()

            name = str(imgf.name())

            imgf.setWidth(float(img.width()))

            imgf.setHeight(float(img.height()))

            stamped.setCharFormat(imgf)

            if name:

                self._img_aspect[name] = float(img.width()) / max(1.0, float(img.height()))

        self.setTextCursor(cur)



    def _image_resize_handle_hit(self, vp_pos, img_rect: QRect) -> bool:
        if self._img_overlay is None:
            return False
        return self._img_overlay.viewport_handle_hit(vp_pos, img_rect)

    def _try_start_image_resize(self, event, pos: int, r: QRect) -> bool:
        if not self._image_resize_handle_hit(event.pos(), r):
            return False
        self._select_image_at(pos)
        cur = self.textCursor()
        imgf = cur.charFormat().toImageFormat()
        self._img_resize_dragging = True
        self._img_resize_start_global_x = event.globalPos().x()
        self._img_resize_start_w = int(imgf.width()) if imgf.width() > 0 else r.width()
        self.viewport().setCursor(Qt.SizeFDiagCursor)
        event.accept()
        return True

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton:
            if self._img_overlay is not None and self._img_overlay.isVisible():
                cur = self.textCursor()
                if (
                    cur.hasSelection()
                    and (cur.selectionEnd() - cur.selectionStart()) == 1
                    and cur.charFormat().isImageFormat()
                ):
                    pos = cur.selectionStart()
                    r = self._image_viewport_rect(pos)
                    if r is not None and self._try_start_image_resize(event, pos, r):
                        return
            hit = self._image_at_viewport_pos(event.pos())
            if hit is not None:
                pos, r = hit
                if self._try_start_image_resize(event, pos, r):
                    return
                self._select_image_at(pos)
                event.accept()
                return
        if self._img_overlay is not None and self._img_overlay.isVisible():
            self._img_overlay.hide_overlay()
        super().mousePressEvent(event)

    def _update_image_hover_cursor(self, vp_pos) -> None:
        if self._img_resize_dragging:
            self.viewport().setCursor(Qt.SizeFDiagCursor)
            return
        try:
            hit = self._image_at_viewport_pos(vp_pos)
        except Exception:
            hit = None
        if hit is not None:
            _pos, r = hit
            if self._image_resize_handle_hit(vp_pos, r):
                self.viewport().setCursor(Qt.SizeFDiagCursor)
                return
        self.viewport().setCursor(Qt.IBeamCursor)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._img_resize_dragging and (event.buttons() & Qt.LeftButton):
            dx = event.globalPos().x() - self._img_resize_start_global_x
            self._resize_selected_image(max(40, self._img_resize_start_w + dx))
            self._img_resize_start_global_x = event.globalPos().x()
            cur = self.textCursor()
            if cur.charFormat().isImageFormat():
                self._img_resize_start_w = int(cur.charFormat().toImageFormat().width())
            self.viewport().setCursor(Qt.SizeFDiagCursor)
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self._img_resize_dragging:
            return
        self._update_image_hover_cursor(event.pos())

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.LeftButton and self._img_resize_dragging:
            self._img_resize_dragging = False
            self._update_image_hover_cursor(event.pos())
            event.accept()
            return
        super().mouseReleaseEvent(event)



    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]

        if event.button() == Qt.LeftButton:

            hit = self._image_at_viewport_pos(event.pos())

            if hit is not None:

                pos, _r = hit

                imgf = self._image_format_at(pos)

                if imgf is None:

                    return

                name = str(imgf.name())

                pix = self.document().resource(QTextDocument.ImageResource, name)

                if isinstance(pix, QImage) and not pix.isNull():

                    pix = QPixmap.fromImage(pix)

                if isinstance(pix, QPixmap) and not pix.isNull():

                    dlg = ImagePreviewDialog(pix, self)

                    dlg.exec_()

                    event.accept()

                    return

        super().mouseDoubleClickEvent(event)



    def scale_selected_image_width(self, target_width: int) -> None:

        """将光标处或选区内的图片缩放到指定显示宽度（像素）。"""

        tw = max(40, min(4096, int(target_width)))

        doc = self.document()

        cur = self.textCursor()



        def _apply_at(c: QTextCursor) -> bool:

            fmt = c.charFormat()

            if not fmt.isImageFormat():

                return False

            imgf = QTextImageFormat(fmt.toImageFormat())

            name = str(imgf.name())

            aspect = self._aspect_for_image_name(name)

            th = max(1, int(round(tw / max(0.01, aspect))))

            imgf.setWidth(tw)

            imgf.setHeight(th)

            c.mergeCharFormat(imgf)

            return True



        if _apply_at(cur):

            self._on_selection_for_image_overlay()

            return

        if cur.hasSelection():

            c = QTextCursor(doc)

            p = cur.selectionStart()

            end = cur.selectionEnd()

            any_ok = False

            c.beginEditBlock()

            while p < end:

                c.setPosition(p)

                if c.charFormat().isImageFormat():

                    _apply_at(c)

                    any_ok = True

                p += 1

            c.endEditBlock()

            if any_ok:

                self._on_selection_for_image_overlay()

                return

        QMessageBox.information(self, "提示", "请将光标放在图片上，或选中包含图片的区域后再调整宽度。")


