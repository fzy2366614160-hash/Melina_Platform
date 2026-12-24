"""小窗文稿从剪贴板贴图片：要读到像素，不能只留下一块空白图。"""

from __future__ import annotations

import base64
import unittest

from PySide2.QtCore import QBuffer, QByteArray, QIODevice, QMimeData, Qt
from PySide2.QtGui import QColor, QImage, QTextDocument
from PySide2.QtWidgets import QApplication

from app.common.widgets.knowledge_content_edit import KnowledgeContentEdit, image_from_mime


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _red_png() -> QByteArray:
    img = QImage(20, 10, QImage.Format_RGB32)
    img.fill(QColor("#ff0000"))
    raw = QByteArray()
    buf = QBuffer(raw)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return raw


def _first_image_name(editor: KnowledgeContentEdit) -> str:
    block = editor.document().begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                return str(fmt.toImageFormat().name())
            it += 1
        block = block.next()
    return ""


class TestPasteImage(unittest.TestCase):
    def setUp(self) -> None:
        _app()

    def test_png_bytes_without_image_data_still_paste(self) -> None:
        raw = _red_png()
        mime = QMimeData()
        mime.setData("image/png", raw)
        self.assertFalse(image_from_mime(mime).isNull())

        editor = KnowledgeContentEdit()
        editor.resize(420, 240)
        editor.setStyleSheet("QTextEdit { padding:12px; background:#0f172a; font-size:18px; }")
        editor.show()
        cur = editor.textCursor()
        cur.insertText("前文")
        editor.setTextCursor(cur)
        editor.insertFromMimeData(mime)
        QApplication.processEvents()
        name = _first_image_name(editor)
        self.assertTrue(name)
        resource = editor.document().resource(QTextDocument.ImageResource, name)
        self.assertIsInstance(resource, QImage)
        self.assertFalse(resource.isNull())
        self.assertEqual(resource.pixelColor(0, 0), QColor("#ff0000"))

        grabbed = editor.viewport().grab().toImage()
        minx = miny = 10**9
        maxx = maxy = -1
        for y in range(grabbed.height()):
            for x in range(grabbed.width()):
                color = grabbed.pixelColor(x, y)
                if color.red() > 200 and color.green() < 40 and color.blue() < 40:
                    minx = min(minx, x)
                    miny = min(miny, y)
                    maxx = max(maxx, x)
                    maxy = max(maxy, y)
        self.assertGreater(maxx, minx)
        pos = 0
        block = editor.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                if it.fragment().charFormat().isImageFormat():
                    pos = it.fragment().position()
                it += 1
            block = block.next()
        frame = editor._image_viewport_rect(pos)
        self.assertIsNotNone(frame)
        self.assertAlmostEqual(frame.x(), minx, delta=1)
        self.assertAlmostEqual(frame.y(), miny, delta=1)
        self.assertAlmostEqual(frame.width(), maxx - minx + 1, delta=1)
        self.assertAlmostEqual(frame.height(), maxy - miny + 1, delta=1)

    def test_html_with_remote_image_keeps_text_and_pixels(self) -> None:
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        raw = bytes(_red_png())

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                body = raw
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _fmt: str, *_args) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            html = f'<p>前文还在</p><img src="http://127.0.0.1:{port}/shot.png">'
            mime = QMimeData()
            mime.setHtml(html)
            mime.setText("前文还在")
            editor = KnowledgeContentEdit()
            editor.resize(420, 240)
            editor.setStyleSheet("QTextEdit { padding:12px; background:#0f172a; }")
            editor.show()
            editor.insertFromMimeData(mime)
            QApplication.processEvents()
            self.assertIn("前文还在", editor.toPlainText())
            grabbed = editor.viewport().grab().toImage()
            reds = 0
            for y in range(grabbed.height()):
                for x in range(grabbed.width()):
                    color = grabbed.pixelColor(x, y)
                    if color.red() > 200 and color.green() < 40 and color.blue() < 40:
                        reds += 1
            self.assertGreater(reds, 50)
        finally:
            server.shutdown()
            server.server_close()

    def test_html_data_url_pastes_pixels(self) -> None:
        raw = bytes(_red_png())
        html = f'<img src="data:image/png;base64,{base64.b64encode(raw).decode("ascii")}">'
        mime = QMimeData()
        mime.setHtml(html)
        img = image_from_mime(mime)
        self.assertFalse(img.isNull())
        self.assertEqual(img.pixelColor(0, 0), QColor("#ff0000"))

    def test_selection_overlay_does_not_paint_a_plate(self) -> None:
        editor = KnowledgeContentEdit()
        overlay = editor._ensure_image_overlay()
        self.assertTrue(overlay.testAttribute(Qt.WA_TranslucentBackground))
        self.assertFalse(overlay.autoFillBackground())
