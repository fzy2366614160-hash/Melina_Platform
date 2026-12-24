"""简历文字版：导出与语义只增校验。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))
sys.path.insert(0, os.path.join(_ROOT, "local", "frontend"))

import personal_store  # noqa: E402
import resume_import  # noqa: E402
import resume_store as rs  # noqa: E402
from app.apps.notebook.model import NB_ENGLISH, NB_ENGLISH_WORDS, ensure_knowledge_root  # noqa: E402


class ResumeStoreTests(unittest.TestCase):
    def test_reject_dropped_fact(self) -> None:
        old = "在阿里云做过通义千问接入\n英语口语可以开会"
        new = "英语口语可以开会"
        result = rs.apply_edit(old, new)
        self.assertFalse(result["ok"])
        self.assertIn("通义千问", result["missing"][0])
        self.assertEqual(result["text"], old)

    def test_user_instruction_allows_delete(self) -> None:
        old = "在阿里云做过通义千问接入"
        result = rs.apply_edit(old, "英语口语可以开会", user_instruction="把阿里云那段删掉")
        self.assertTrue(result["ok"])
        self.assertNotIn("通义千问", result["text"])

    def test_resume_skips_empty_sections(self) -> None:
        text = rs.resume_markdown({"sections": {"skills": {"text": "Python"}, "education": {"text": ""}}})
        self.assertIn("Python", text)
        self.assertNotIn("学历", text)

    def test_write_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            out = rs.write_markdown(folder, {"impression": "稳健", "sections": {"skills": {"text": "Python"}}})
            self.assertTrue(os.path.isfile(os.path.join(out, "resume.md")))
            self.assertTrue(os.path.isfile(os.path.join(out, "profile_full.md")))


class ResumeImportTests(unittest.TestCase):
    def test_docx_extract_and_append(self) -> None:
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "cv.docx")
        xml = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>本科毕业于某大学</w:t></w:r></w:p></w:body>"
            "</w:document>"
        )
        with zipfile.ZipFile(path, "w") as package:
            package.writestr("word/document.xml", xml)
        extracted = resume_import.extract_text(path)
        self.assertTrue(extracted["ok"])
        self.assertIn("某大学", extracted["text"])
        data = personal_store.normalize(personal_store.default_data())
        personal_store.set_section(data, "education", "已有：高中", mode="replace")
        summary = resume_import.parse_summary('{"education":"本科毕业于某大学","skills":""}')
        resume_import.apply_summary(data, summary["summary"])
        text = data["profile"]["sections"]["education"]["text"]
        self.assertIn("高中", text)
        self.assertIn("某大学", text)


class EnglishRootTests(unittest.TestCase):
    def test_ensure_inserts_english_partition(self) -> None:
        ws = {
            "roots": [
                {"id": "nb_wengao", "title": "文稿", "node_type": "folder", "children": []},
                {"id": "nb_knowledge", "title": "知识库", "node_type": "folder", "children": []},
                {"id": "nb_root_memo", "title": "备忘录", "node_type": "folder", "children": []},
            ]
        }
        self.assertTrue(ensure_knowledge_root(ws))
        ids = [r["id"] for r in ws["roots"]]
        self.assertEqual(ids[-1], NB_ENGLISH)
        child_ids = [c["id"] for c in ws["roots"][-1]["children"]]
        self.assertIn(NB_ENGLISH_WORDS, child_ids)
        self.assertFalse(ensure_knowledge_root(ws))


if __name__ == "__main__":
    unittest.main()
