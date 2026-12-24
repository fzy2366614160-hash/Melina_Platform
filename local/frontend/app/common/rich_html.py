"""富文本 HTML 持久化：图片落成文件，正文只留短引用。"""

from __future__ import annotations

import base64
import hashlib
import os
import re
from html import unescape
from typing import Optional

from PySide2.QtCore import QByteArray, QBuffer, QIODevice, QUrl
from PySide2.QtGui import QImage, QPixmap, QTextCursor, QTextDocument, QTextImageFormat
from PySide2.QtWidgets import QTextEdit

_SRC_DATA_RE = re.compile(
    r"""src=(["'])(data:image/(png|jpeg|jpg|gif|webp);base64,[^"']+)\1""",
    re.IGNORECASE,
)
_BARE_DATA_RE = re.compile(
    r"data:image/(png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/=\r\n]{80,}?)(?=[^A-Za-z0-9+/=]|$)",
    re.IGNORECASE,
)
_SRC_RE = re.compile(r"""src=(["'])([^"']+)\1""", re.IGNORECASE)
_HASH_FILE_RE = re.compile(r"([0-9a-f]{64})\.(png|jpe?g|gif|webp)", re.IGNORECASE)


def media_root() -> str:
    from app.common.data_paths import resolve_data_directory

    root = os.path.join(resolve_data_directory(), "_media")
    os.makedirs(os.path.join(root, "img"), exist_ok=True)
    return root


def html_to_plain_text(raw: Optional[str], *, preserve_line_indent: bool = False) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    if "<" not in s or ">" not in s:
        return s
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</p\s*>", "\n", s)
    s = re.sub(r"(?i)</div\s*>", "\n", s)
    s = re.sub(r"(?i)</li\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = unescape(s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    if preserve_line_indent:
        return "\n".join(line.rstrip() for line in s.splitlines()).strip("\n")
    return " ".join(s.split()) if "\n" not in s else "\n".join(line.strip() for line in s.splitlines()).strip()


def _ext_for(mime_ext: str) -> str:
    ext = str(mime_ext or "").lower()
    if ext in ("jpeg", "jpg"):
        return "jpg"
    if ext in ("png", "gif", "webp"):
        return ext
    return "png"


def _store_bytes(raw: bytes, ext: str) -> str:
    digest = hashlib.sha256(raw).hexdigest()
    suffix = _ext_for(ext)
    folder = os.path.join(media_root(), "img")
    path = os.path.join(folder, f"{digest}.{suffix}")
    if not os.path.isfile(path):
        with open(path, "wb") as handle:
            handle.write(raw)
    return f"img/{digest}.{suffix}"


def _store_data_url(data_url: str) -> str:
    head, _, payload = data_url.partition(";base64,")
    mime_ext = head.rsplit("/", 1)[-1]
    raw = base64.b64decode(re.sub(r"\s+", "", payload))
    return _store_bytes(raw, mime_ext)


def pixmap_from_source(src: str) -> Optional[QPixmap]:
    """把粘贴进来的图片地址变成像素：data URL、本地文件、已保存的 img/，以及 http(s)。"""
    text = unescape(str(src or "").strip())
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    low = text.lower()
    if low.startswith("data:image"):
        try:
            rel = _store_data_url(text)
        except Exception:
            return None
        loaded = QPixmap(_path_for_ref(rel))
        return loaded if not loaded.isNull() else None
    path = ""
    if low.startswith("file:"):
        path = QUrl(text).toLocalFile() or ""
    elif os.path.isfile(text):
        path = text
    if path and os.path.isfile(path):
        loaded = QPixmap(path)
        if not loaded.isNull():
            return loaded
    media = _path_for_ref(text)
    if media and os.path.isfile(media):
        loaded = QPixmap(media)
        return loaded if not loaded.isNull() else None
    if low.startswith("http://") or low.startswith("https://"):
        return _fetch_http_pixmap(text)
    return None


def _fetch_http_pixmap(url: str) -> Optional[QPixmap]:
    from PySide2.QtCore import QEventLoop, QTimer
    from PySide2.QtNetwork import QNetworkAccessManager, QNetworkRequest

    manager = QNetworkAccessManager()
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"User-Agent", b"Mozilla/5.0")
    reply = manager.get(request)
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    reply.finished.connect(loop.quit)
    timer.start(8000)
    loop.exec_()
    if not timer.isActive():
        reply.abort()
        reply.deleteLater()
        return None
    timer.stop()
    raw = bytes(reply.readAll())
    reply.deleteLater()
    if not raw or len(raw) > 8 * 1024 * 1024:
        return None
    pix = QPixmap()
    if not pix.loadFromData(QByteArray(raw)):
        return None
    return pix


def bind_html_images(html: str, alt: Optional[QPixmap] = None) -> str:
    """把 HTML 里的 img src 换成已落盘的 img/ 引用。下载失败时用剪贴板里的那张图。"""
    used_alt = False

    def _tag(match: re.Match[str]) -> str:
        nonlocal used_alt
        tag = match.group(0)
        src_match = re.search(
            r"""\bsrc\s*=\s*(['"])(.*?)\1""",
            tag,
            re.IGNORECASE | re.DOTALL,
        )
        if src_match is None:
            return tag
        pix = None
        if alt is not None and not alt.isNull() and not used_alt:
            pix = alt
            used_alt = True
        if pix is None or pix.isNull():
            pix = pixmap_from_source(src_match.group(2))
        if pix is None or pix.isNull():
            return ""
        rel = _store_pixmap(pix)
        start, end = src_match.span(2)
        return tag[:start] + rel + tag[end:]

    return re.sub(r"<img\b[^>]*>", _tag, html or "", flags=re.IGNORECASE)


_LIGHT_BG_RE = re.compile(
    r"(?:background-color|background)\s*:\s*"
    r"(?:white|#fff\b|#ffffff\b|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\))"
    r"\s*;?",
    re.IGNORECASE,
)
_BGCOLOR_ATTR_RE = re.compile(
    r"""\sbgcolor\s*=\s*(['"])(?:white|#fff|#ffffff)\1""",
    re.IGNORECASE,
)
_FONT_PX_RE = re.compile(r"font-size\s*:\s*(\d+)\s*px", re.IGNORECASE)


def strip_light_paper(html: str) -> str:
    """Qt 存盘会把编辑区底色写成白色。浅色字叠在这块白底上就看不见。"""
    if not html:
        return html or ""
    html = _LIGHT_BG_RE.sub("", html)
    return _BGCOLOR_ATTR_RE.sub("", html)


def lift_small_font_sizes(html: str) -> str:
    """过小的字号提到正文。先前误写成 28px 以上的，打开时收回正文，避免笔记整篇变成标题。"""
    if not html:
        return html or ""
    from app.common.typography import FONT_BODY, FONT_PAGE, FONT_XS

    def repl(match: re.Match[str]) -> str:
        size = int(match.group(1))
        if size < FONT_XS or size > FONT_PAGE:
            return f"font-size:{FONT_BODY}px"
        return match.group(0)

    return _FONT_PX_RE.sub(repl, html)


def prepare_editor_html(html: str) -> str:
    return lift_small_font_sizes(strip_light_paper(html or ""))


def paste_html_with_images(editor: QTextEdit, html: str, alt: Optional[QPixmap] = None) -> None:
    """插入带图的 HTML，并保证每个 img 都有像素，而不是破损图标。"""
    prepared = bind_html_images(prepare_editor_html(html), alt=alt)
    _apply_base_url(editor)
    editor.textCursor().insertHtml(prepared)
    repair_editor_images(editor)


def repair_editor_images(editor: QTextEdit) -> None:
    doc = editor.document()
    _apply_base_url(editor)
    editor.blockSignals(True)
    try:
        _repair_editor_images(editor)
    finally:
        editor.blockSignals(False)


def _repair_editor_images(editor: QTextEdit) -> None:
    doc = editor.document()
    for pos, length, imgf in _image_fragments(doc):
        name = str(imgf.name())
        pix = _as_pixmap(doc.resource(QTextDocument.ImageResource, name))
        if pix is None:
            pix = _as_pixmap(doc.resource(QTextDocument.ImageResource, QUrl(name)))
        if pix is None:
            pix = pixmap_from_source(name)
        if pix is None or pix.isNull():
            continue
        rel = _rel_from_src(name) if _path_for_ref(name) else ""
        if not rel:
            rel = _store_pixmap(pix)
        updated = QTextImageFormat(imgf)
        updated.setName(rel)
        if updated.width() <= 0:
            updated.setWidth(float(pix.width()))
        if updated.height() <= 0:
            updated.setHeight(float(pix.height()))
        cursor = QTextCursor(doc)
        cursor.setPosition(pos)
        cursor.setPosition(pos + length, QTextCursor.KeepAnchor)
        cursor.setCharFormat(updated)
        doc.addResource(QTextDocument.ImageResource, rel, pix)
        doc.addResource(QTextDocument.ImageResource, QUrl(rel), pix)


def _store_pixmap(pix: QPixmap) -> str:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    pix.save(buf, "PNG")
    return _store_bytes(bytes(ba), "png")


def normalize_stored_html(html: str) -> str:
    """把 data URL 换成 img/{sha256}.ext，避免 Qt 再打开时把 base64 铺成乱码。"""
    if not html or "data:image" not in html.lower():
        return html or ""

    def _src_repl(match: re.Match[str]) -> str:
        quote, data_url, _ext = match.group(1), match.group(2), match.group(3)
        try:
            rel = _store_data_url(data_url)
        except Exception:
            return match.group(0)
        return f"src={quote}{rel}{quote}"

    html = _SRC_DATA_RE.sub(_src_repl, html)

    def _bare_repl(match: re.Match[str]) -> str:
        try:
            raw = base64.b64decode(re.sub(r"\s+", "", match.group(2)))
            rel = _store_bytes(raw, match.group(1))
        except Exception:
            return match.group(0)
        return f'<img src="{rel}" />'

    return _BARE_DATA_RE.sub(_bare_repl, html)


def _rel_from_src(src: str) -> str:
    found = _HASH_FILE_RE.search(src.replace("\\", "/"))
    if not found:
        return ""
    norm = src.replace("\\", "/")
    if "/_media/" not in norm and not norm.startswith("img/") and "/img/" not in norm:
        return ""
    return f"img/{found.group(1)}.{_ext_for(found.group(2))}"


def relativize_media_srcs(html: str) -> str:
    def repl(match: re.Match[str]) -> str:
        quote, src = match.group(1), match.group(2)
        rel = _rel_from_src(src)
        if not rel:
            return match.group(0)
        return f"src={quote}{rel}{quote}"

    return _SRC_RE.sub(repl, html or "")


def _path_for_ref(name: str) -> str:
    rel = _rel_from_src(name) or (name if name.startswith("img/") else "")
    if not rel.startswith("img/"):
        return ""
    return os.path.join(media_root(), rel.replace("/", os.sep))


def _as_pixmap(resource: object) -> Optional[QPixmap]:
    if isinstance(resource, QPixmap) and not resource.isNull():
        return resource
    if isinstance(resource, QImage) and not resource.isNull():
        return QPixmap.fromImage(resource)
    return None


def _pixmap_for(doc: QTextDocument, name: str) -> Optional[QPixmap]:
    pix = _as_pixmap(doc.resource(QTextDocument.ImageResource, name))
    if pix is not None:
        return pix
    if name.startswith("data:image") and "base64," in name:
        try:
            raw = base64.b64decode(name.split("base64,", 1)[1])
        except Exception:
            raw = b""
        loaded = QPixmap()
        if raw and loaded.loadFromData(raw):
            return loaded
    path = _path_for_ref(name)
    if path and os.path.isfile(path):
        loaded = QPixmap(path)
        if not loaded.isNull():
            return loaded
    return None


def _image_fragments(doc: QTextDocument) -> list:
    found = []
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            fmt = frag.charFormat()
            if fmt.isImageFormat() and frag.length() > 0:
                found.append((frag.position(), frag.length(), QTextImageFormat(fmt)))
            it += 1
        block = block.next()
    return found


def _retarget_images(editor: QTextEdit) -> None:
    doc = editor.document()
    for pos, length, imgf in _image_fragments(doc):
        name = str(imgf.name())
        pix = _pixmap_for(doc, name)
        if pix is None:
            continue
        rel = _store_pixmap(pix)
        updated = QTextImageFormat(imgf)
        updated.setName(rel)
        if updated.width() <= 0:
            updated.setWidth(pix.width())
        if updated.height() <= 0:
            updated.setHeight(pix.height())
        cursor = QTextCursor(doc)
        cursor.setPosition(pos)
        cursor.setPosition(pos + length, QTextCursor.KeepAnchor)
        cursor.setCharFormat(updated)
        doc.addResource(QTextDocument.ImageResource, rel, pix)


def _bind_media_resources(editor: QTextEdit) -> None:
    doc = editor.document()
    for _pos, _length, imgf in _image_fragments(doc):
        name = str(imgf.name())
        if _as_pixmap(doc.resource(QTextDocument.ImageResource, name)) is not None:
            continue
        path = _path_for_ref(name)
        if not path or not os.path.isfile(path):
            continue
        pix = QPixmap(path)
        if pix.isNull():
            continue
        doc.addResource(QTextDocument.ImageResource, name, pix)
        rel = _rel_from_src(name)
        if rel:
            doc.addResource(QTextDocument.ImageResource, rel, pix)


def _apply_base_url(editor: QTextEdit) -> None:
    editor.document().setBaseUrl(QUrl.fromLocalFile(media_root() + os.sep))


_exporting = False


def export_editor_html(editor: QTextEdit) -> str:
    """导出 HTML。图片写入 backend/data/_media/img，src 只保留短路径。"""
    global _exporting
    try:
        from app.common.paste_debug import note_activity

        note_activity("EXPORT")
    except Exception:
        pass
    if _exporting:
        return relativize_media_srcs(normalize_stored_html(editor.toHtml()))
    _exporting = True
    editor.blockSignals(True)
    try:
        _retarget_images(editor)
        html = editor.toHtml()
    finally:
        editor.blockSignals(False)
        _exporting = False
    html = normalize_stored_html(html)
    return relativize_media_srcs(html)


def import_editor_html(editor: QTextEdit, html: str) -> None:
    try:
        from app.common.paste_debug import note_activity

        note_activity(f"IMPORT len={len(html or '')}")
    except Exception:
        pass
    prepared = prepare_editor_html(relativize_media_srcs(normalize_stored_html(html or "")))
    _apply_base_url(editor)
    editor.setHtml(prepared)
    _bind_media_resources(editor)
