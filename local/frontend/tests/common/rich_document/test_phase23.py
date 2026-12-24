"""Phase 2.3 — 扩展 Block 解析与渲染测试。"""

from __future__ import annotations

import unittest

from app.common.rich_document import get_engine
from app.common.rich_document.ast import (
    CalloutBlock,
    JsonBlock,
    LatexBlock,
    MermaidBlock,
    ThinkBlock,
    ToolCallBlock,
)
from app.common.rich_document.preprocess import PreProcessor


class TestPhase23Blocks(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = get_engine()

    def test_json_fence_becomes_json_block(self) -> None:
        ast = self.engine.parse('```json\n{"a": 1}\n```')
        self.assertIsInstance(ast.blocks[0], JsonBlock)
        self.assertIsNotNone(ast.blocks[0].parsed)

    def test_mermaid_fence(self) -> None:
        ast = self.engine.parse("```mermaid\ngraph TD; A-->B;\n```")
        self.assertIsInstance(ast.blocks[0], MermaidBlock)

    def test_think_fence_becomes_think_block(self) -> None:
        ast = self.engine.parse("```think\nstep\n```")
        self.assertIsInstance(ast.blocks[0], ThinkBlock)

    def test_tool_fence_json(self) -> None:
        raw = '```tool\n{"name": "search", "arguments": {"q": "x"}}\n```'
        ast = self.engine.parse(raw)
        block = ast.blocks[0]
        self.assertIsInstance(block, ToolCallBlock)
        self.assertEqual(block.name, "search")
        self.assertIn("q", block.args_json)

    def test_callout_fence(self) -> None:
        ast = self.engine.parse("```callout-warning\n注意内容\n```")
        self.assertIsInstance(ast.blocks[0], CalloutBlock)

    def test_callout_admonition_preprocess(self) -> None:
        raw = ":::tip\n提示内容\n:::"
        ast = self.engine.parse(raw)
        self.assertIsInstance(ast.blocks[0], CalloutBlock)

    def test_github_alert_preprocess(self) -> None:
        raw = "> [!NOTE]\n> 说明文字"
        ast = self.engine.parse(raw)
        self.assertIsInstance(ast.blocks[0], CalloutBlock)

    def test_latex_display_preprocess(self) -> None:
        raw = "formula $$E=mc^2$$ end"
        ast = self.engine.parse(raw)
        block_types = [type(b).__name__ for b in ast.blocks]
        self.assertIn("LatexBlock", block_types)

    def test_message_json_collapsible(self) -> None:
        html = self.engine.to_message_html('```json\n{"k": "v"}\n```')
        self.assertIn('class="rd-json"', html)
        self.assertIn("<details", html)

    def test_message_mermaid_collapsible(self) -> None:
        html = self.engine.to_message_html("```mermaid\nflowchart LR\n  A-->B\n```")
        self.assertIn("Mermaid", html)
        self.assertIn("<details", html)

    def test_document_callout_styled(self) -> None:
        html = self.engine.to_document_html("```callout-note\n内容\n```")
        self.assertIn("rd-callout-note", html)
        self.assertIn("rd-callout-title", html)

    def test_tool_result_tag_to_json(self) -> None:
        pp = PreProcessor()
        result = pp.run("<tool_result>{\"ok\": true}</tool_result>")
        self.assertIn("```json", result.text)


if __name__ == "__main__":
    unittest.main()
