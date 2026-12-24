"""Phase 2.2 — Renderer / Normalize / Engine 集成测试。"""

from __future__ import annotations

import unittest

from app.common.markdown_html import markdown_to_chat_html, markdown_to_storage_html
from app.common.rich_document import get_engine
from app.common.rich_document.ast import DocumentAST, TableBlock, TextNode
from app.common.rich_document.normalize import DocumentNormalizer


class TestRenderer(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = get_engine()

    def test_document_html_has_semantic_classes(self) -> None:
        html = self.engine.to_document_html("## Title\n\nHello **world**")
        self.assertIn('class="rd-document"', html)
        self.assertIn('class="rd-heading"', html)
        self.assertIn('class="rd-paragraph"', html)
        self.assertIn('class="rd-bold"', html)

    def test_message_html_table(self) -> None:
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        html = self.engine.to_message_html(md)
        self.assertIn('class="rd-table"', html)
        self.assertIn('class="rd-td"', html)

    def test_code_block_document(self) -> None:
        html = self.engine.to_document_html("```python\nprint(1)\n```")
        self.assertIn('class="rd-code"', html)
        self.assertIn('data-language="python"', html)
        self.assertIn("print(1)", html)

    def test_think_fence_message_collapsible(self) -> None:
        raw = "<think>\nstep one\n</think>\n\nDone"
        html = self.engine.to_message_html(raw)
        self.assertIn("<details", html)
        self.assertIn("思考过程", html)

    def test_plaintext_document(self) -> None:
        html = self.engine.to_document_html("a:\n\t1\n\t2", input_format="plain")
        self.assertIn('class="rd-plain"', html)
        self.assertIn("\t", html)

    def test_markdown_html_shim_storage(self) -> None:
        html = markdown_to_storage_html("# Hi\n\n```js\nx=1\n```")
        self.assertIn("rd-document", html)
        self.assertIn("rd-code", html)

    def test_markdown_html_shim_chat(self) -> None:
        html = markdown_to_chat_html("**bold** and `code`")
        self.assertIn("rd-message", html)

    def test_normalize_merges_empty_paragraphs(self) -> None:
        ast = self.engine.parse("Hello\n\n\n\nWorld")
        normalizer = DocumentNormalizer()
        normalized = normalizer.normalize(ast)
        para_count = sum(1 for b in normalized.blocks if b.type.value == "paragraph")
        self.assertLessEqual(para_count, 2)

    def test_normalize_fixes_table_columns(self) -> None:
        ast = DocumentAST()
        ast.blocks = [
            TableBlock(
                headers=[[TextNode(text="A")], [TextNode(text="B")]],
                rows=[[[TextNode(text="1")]], [[TextNode(text="2")]], [[TextNode(text="3")]]],
            )
        ]
        normalizer = DocumentNormalizer()
        out = normalizer.normalize(ast)
        block = out.blocks[0]
        self.assertIsInstance(block, TableBlock)
        self.assertEqual(len(block.rows[0]), 2)


if __name__ == "__main__":
    unittest.main()
