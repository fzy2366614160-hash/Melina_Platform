"""文稿图片落盘后再次打开仍是图片，而不是 base64 乱码。"""

from __future__ import annotations

import os
import tempfile
import unittest

from PySide2.QtGui import QColor, QImage
from PySide2.QtWidgets import QApplication, QTextEdit

from app.common.rich_html import export_editor_html, import_editor_html, normalize_stored_html


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _red_image() -> QImage:
    img = QImage(24, 12, QImage.Format_RGB32)
    img.fill(QColor("#ff0000"))
    return img


def _image_count(editor: QTextEdit) -> int:
    count = 0
    block = editor.document().begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            if it.fragment().charFormat().isImageFormat():
                count += 1
            it += 1
        block = block.next()
    return count


class TestRichHtmlImages(unittest.TestCase):
    def setUp(self) -> None:
        _app()
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["LLM_BACKEND_DATA_DIR"] = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()
        os.environ.pop("LLM_BACKEND_DATA_DIR", None)

    def test_export_roundtrip_keeps_image_off_the_html_blob(self) -> None:
        editor = QTextEdit()
        editor.textCursor().insertImage(_red_image())
        html = export_editor_html(editor)
        self.assertNotIn("data:image", html.lower())
        self.assertIn("img/", html)
        self.assertNotIn("base64", html.lower())

        again = QTextEdit()
        import_editor_html(again, html)
        self.assertEqual(_image_count(again), 1)
        saved = export_editor_html(again)
        self.assertNotIn("data:image", saved.lower())

    def test_legacy_data_url_is_externalized_before_display(self) -> None:
        editor = QTextEdit()
        editor.textCursor().insertImage(_red_image())
        exported = export_editor_html(editor)
        # 模拟旧档：把短引用换回 data URL 再走导入。
        from app.common.rich_html import media_root

        rel = exported.split('src="', 1)[1].split('"', 1)[0]
        path = os.path.join(media_root(), rel.replace("/", os.sep))
        with open(path, "rb") as handle:
            raw = handle.read()
        import base64

        legacy = f'<p><img src="data:image/png;base64,{base64.b64encode(raw).decode("ascii")}" /></p>'
        normalized = normalize_stored_html(legacy)
        self.assertNotIn("base64", normalized.lower())
        self.assertIn("img/", normalized)

        loaded = QTextEdit()
        import_editor_html(loaded, legacy)
        self.assertEqual(_image_count(loaded), 1)
        self.assertNotIn("data:image", export_editor_html(loaded).lower())
