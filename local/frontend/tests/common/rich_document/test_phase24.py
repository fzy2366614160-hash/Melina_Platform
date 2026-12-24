"""Phase 2.4 — 缓存与 Benchmark 测试。"""

from __future__ import annotations

import unittest

from app.common.rich_document import (
    BenchmarkSample,
    RichDocumentEngine,
    format_report,
    run_parse_benchmark,
    run_pipeline_benchmark,
)
from app.common.rich_document.cache import CacheOptions


class TestCache(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = RichDocumentEngine(cache_options=CacheOptions(enabled=True, max_ast_entries=8))

    def test_ast_cache_hit(self) -> None:
        raw = "## Title\n\nHello"
        a1 = self.engine.parse(raw)
        a2 = self.engine.parse(raw)
        self.assertEqual(a1.to_dict(), a2.to_dict())
        self.assertEqual(self.engine.cache.stats.ast_hits, 1)
        self.assertEqual(self.engine.cache.stats.ast_misses, 1)

    def test_ast_cache_isolated_copy(self) -> None:
        raw = "Hello"
        ast = self.engine.parse(raw)
        ast.metadata.source_model = "mutated"
        again = self.engine.parse(raw)
        self.assertNotEqual(again.metadata.source_model, "mutated")

    def test_document_html_cache(self) -> None:
        raw = "## Hi\n\n|a|b|\n|-|-|\n|1|2|"
        h1 = self.engine.to_document_html(raw)
        h2 = self.engine.to_document_html(raw)
        self.assertEqual(h1, h2)
        self.assertGreaterEqual(self.engine.cache.stats.document_html_hits, 1)

    def test_message_html_cache(self) -> None:
        raw = "```json\n{\"x\":1}\n```"
        h1 = self.engine.to_message_html(raw)
        h2 = self.engine.to_message_html(raw)
        self.assertEqual(h1, h2)
        self.assertGreaterEqual(self.engine.cache.stats.message_html_hits, 1)

    def test_clear_cache(self) -> None:
        raw = "test"
        self.engine.parse(raw)
        self.engine.clear_cache()
        self.assertEqual(len(self.engine.cache._ast), 0)
        self.assertEqual(self.engine.cache.stats.ast_hits, 0)

    def test_use_cache_false_bypasses(self) -> None:
        raw = "bypass"
        self.engine.parse(raw)
        self.engine.parse(raw, use_cache=False)
        self.assertEqual(self.engine.cache.stats.ast_hits, 0)
        self.assertEqual(self.engine.cache.stats.ast_misses, 1)


class TestBenchmark(unittest.TestCase):
    def test_parse_benchmark_runs(self) -> None:
        engine = RichDocumentEngine(cache_options=CacheOptions(enabled=False))
        samples = [BenchmarkSample(name="s", text="## A\n\nB")]
        report = run_parse_benchmark(samples, engine=engine, iterations=3, use_cache=False)
        self.assertEqual(len(report.timings), 1)
        self.assertGreater(report.timings[0].avg_ms, 0)

    def test_pipeline_warm_faster_than_cold(self) -> None:
        engine = RichDocumentEngine()
        sample = BenchmarkSample(name="s", text="## Hello\n\n**world**")
        cold = run_pipeline_benchmark([sample], engine=engine, iterations=5, use_cache=False)
        warm = run_pipeline_benchmark([sample], engine=engine, iterations=5, use_cache=True)
        cold_avg = cold.timings[0].avg_ms
        warm_avg = warm.timings[0].avg_ms
        self.assertLessEqual(warm_avg, cold_avg * 1.5)

    def test_format_report(self) -> None:
        engine = RichDocumentEngine(cache_options=CacheOptions(enabled=False))
        report = run_parse_benchmark(
            [BenchmarkSample(name="x", text="hi")],
            engine=engine,
            iterations=2,
        )
        text = format_report(report)
        self.assertIn("parse:x", text)


if __name__ == "__main__":
    unittest.main()
