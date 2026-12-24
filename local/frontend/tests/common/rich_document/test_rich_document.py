"""Phase 2.1 — rich_document 单元测试。"""

from __future__ import annotations

import unittest

from app.common.rich_document import get_engine
from app.common.rich_document.ast import (
    BlockType,
    CodeBlock,
    DocumentAST,
    HeadingBlock,
    ListBlock,
    ParagraphBlock,
    PlainTextBlock,
    QuoteBlock,
    TableBlock,
    block_from_dict,
)
from app.common.rich_document.preprocess import PreProcessor
from app.common.rich_document.types import InputFormat
from app.common.rich_document.utils import looks_like_plaintext


class TestPreprocess(unittest.TestCase):
    def test_plaintext_detection(self) -> None:
        self.assertTrue(looks_like_plaintext("line1\n\tindented\nline3"))
        self.assertFalse(looks_like_plaintext("## Title\n\nHello **world**"))

    def test_think_tag_conversion(self) -> None:
        pp = PreProcessor()
        result = pp.run("<think>\nstep\n</think>\n\nHello")
        self.assertIn("```think", result.text)
        self.assertEqual(result.input_format, InputFormat.MARKDOWN)

    def test_explicit_plain_format(self) -> None:
        pp = PreProcessor()
        result = pp.run("hello\n\tworld", input_format="plain")
        self.assertEqual(result.input_format, InputFormat.PLAIN)


class TestEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = get_engine()

    def test_heading_and_paragraph(self) -> None:
        ast = self.engine.parse("## Title\n\nHello **world**")
        self.assertIsInstance(ast.blocks[0], HeadingBlock)
        self.assertEqual(ast.blocks[0].level, 2)
        self.assertIsInstance(ast.blocks[1], ParagraphBlock)

    def test_code_block(self) -> None:
        ast = self.engine.parse("```python\nprint('hi')\n```")
        block = ast.blocks[0]
        self.assertIsInstance(block, CodeBlock)
        self.assertEqual(block.language, "python")
        self.assertIn("print", block.content)

    def test_table_block(self) -> None:
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        ast = self.engine.parse(md)
        block = ast.blocks[0]
        self.assertIsInstance(block, TableBlock)
        self.assertEqual(len(block.headers), 2)
        self.assertEqual(len(block.rows), 1)

    def test_list_and_quote(self) -> None:
        ast = self.engine.parse("- one\n- two\n\n> quoted")
        types = [type(b).__name__ for b in ast.blocks]
        self.assertIn("ListBlock", types)
        self.assertIsInstance(ast.blocks[-1], QuoteBlock)

    def test_plaintext_block(self) -> None:
        raw = "config:\n\tkey: value\n\tkey2: 42"
        ast = self.engine.parse(raw, input_format="plain")
        self.assertEqual(len(ast.blocks), 1)
        self.assertIsInstance(ast.blocks[0], PlainTextBlock)
        self.assertIn("\t", ast.blocks[0].text)

    def test_ast_roundtrip(self) -> None:
        ast = self.engine.parse("# Hi\n\n|a|b|\n|-|-|\n|1|2|")
        data = ast.to_dict()
        restored = DocumentAST.from_dict(data)
        self.assertEqual(len(restored.blocks), len(ast.blocks))
        self.assertIsInstance(restored.blocks[0], HeadingBlock)
        self.assertIsInstance(restored.blocks[1], TableBlock)

    def test_block_from_dict_unknown(self) -> None:
        block = block_from_dict({"type": "unknown", "raw": "x", "reason": "test"})
        self.assertEqual(block.type, BlockType.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
