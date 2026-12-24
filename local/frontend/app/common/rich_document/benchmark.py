"""Rich Document 性能基准 — Parser / Renderer / Pipeline。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence

from app.common.rich_document.ast import DocumentAST
from app.common.rich_document.engine import RichDocumentEngine, get_engine


@dataclass
class BenchmarkSample:
    name: str
    text: str
    input_format: Optional[str] = None


@dataclass
class BenchmarkTiming:
    name: str
    iterations: int
    total_ms: float
    avg_ms: float
    min_ms: float
    max_ms: float
    p95_ms: float

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "name": self.name,
            "iterations": self.iterations,
            "total_ms": round(self.total_ms, 3),
            "avg_ms": round(self.avg_ms, 3),
            "min_ms": round(self.min_ms, 3),
            "max_ms": round(self.max_ms, 3),
            "p95_ms": round(self.p95_ms, 3),
        }


@dataclass
class BenchmarkReport:
    timings: List[BenchmarkTiming] = field(default_factory=list)
    cache_stats: Optional[dict] = None

    def to_dict(self) -> dict:
        out = {"timings": [t.to_dict() for t in self.timings]}
        if self.cache_stats is not None:
            out["cache_stats"] = self.cache_stats
        return out


def _measure(name: str, fn: Callable[[], None], *, iterations: int) -> BenchmarkTiming:
    samples_ms: List[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        samples_ms.append((time.perf_counter() - t0) * 1000.0)
    samples_ms.sort()
    p95_idx = min(len(samples_ms) - 1, int(len(samples_ms) * 0.95))
    total = sum(samples_ms)
    return BenchmarkTiming(
        name=name,
        iterations=iterations,
        total_ms=total,
        avg_ms=total / len(samples_ms),
        min_ms=samples_ms[0],
        max_ms=samples_ms[-1],
        p95_ms=samples_ms[p95_idx],
    )


def run_parse_benchmark(
    samples: Sequence[BenchmarkSample],
    *,
    engine: Optional[RichDocumentEngine] = None,
    iterations: int = 20,
    use_cache: bool = False,
) -> BenchmarkReport:
    eng = engine or get_engine()
    if not use_cache:
        eng.cache.clear()
        eng.cache.options.enabled = False
    else:
        eng.cache.options.enabled = True
        eng.cache.clear()

    report = BenchmarkReport()
    for sample in samples:
        def _run(s=sample) -> None:
            eng.parse(s.text, input_format=s.input_format)

        report.timings.append(
            _measure(f"parse:{sample.name}", _run, iterations=iterations)
        )
    report.cache_stats = eng.cache.stats.to_dict()
    return report


def run_render_benchmark(
    ast_samples: Sequence[tuple[str, DocumentAST]],
    *,
    engine: Optional[RichDocumentEngine] = None,
    iterations: int = 20,
    use_cache: bool = False,
) -> BenchmarkReport:
    eng = engine or get_engine()
    if not use_cache:
        eng.cache.clear()
        eng.cache.options.enabled = False
    else:
        eng.cache.options.enabled = True
        eng.cache.clear()

    report = BenchmarkReport()
    for name, ast in ast_samples:
        def _doc(a=ast) -> None:
            eng.render_document(a)

        def _msg(a=ast) -> None:
            eng.render_message(a)

        report.timings.append(
            _measure(f"render_document:{name}", _doc, iterations=iterations)
        )
        report.timings.append(
            _measure(f"render_message:{name}", _msg, iterations=iterations)
        )
    report.cache_stats = eng.cache.stats.to_dict()
    return report


def run_pipeline_benchmark(
    samples: Sequence[BenchmarkSample],
    *,
    engine: Optional[RichDocumentEngine] = None,
    iterations: int = 10,
    use_cache: bool = True,
) -> BenchmarkReport:
    eng = engine or get_engine()
    eng.cache.options.enabled = use_cache
    eng.cache.clear()

    report = BenchmarkReport()
    for sample in samples:
        def _doc(s=sample) -> None:
            eng.to_document_html(s.text, input_format=s.input_format)

        def _msg(s=sample) -> None:
            eng.to_message_html(s.text, input_format=s.input_format)

        report.timings.append(
            _measure(f"pipeline_document:{sample.name}", _doc, iterations=iterations)
        )
        report.timings.append(
            _measure(f"pipeline_message:{sample.name}", _msg, iterations=iterations)
        )
    report.cache_stats = eng.cache.stats.to_dict()
    return report


DEFAULT_SAMPLES: List[BenchmarkSample] = [
    BenchmarkSample(
        name="short_md",
        text="## Hello\n\nThis is **bold** and `code`.",
    ),
    BenchmarkSample(
        name="table_code",
        text=(
            "| Name | Value |\n| --- | --- |\n| a | 1 |\n| b | 2 |\n\n"
            "```python\nfor i in range(10):\n    print(i)\n```"
        ),
    ),
    BenchmarkSample(
        name="mixed_blocks",
        text=(
            "<think>\nstep 1\n</think>\n\n"
            ":::tip\nTip body\n:::\n\n"
            '```json\n{"ok": true, "items": [1, 2, 3]}\n```\n\n'
            "```mermaid\ngraph LR; A-->B;\n```"
        ),
    ),
    BenchmarkSample(
        name="plain_log",
        text="2024-01-01 INFO start\n\tkey=value\n2024-01-01 INFO end",
        input_format="plain",
    ),
]


def run_default_benchmarks(*, iterations: int = 15) -> BenchmarkReport:
    eng = get_engine()
    eng.cache.options.enabled = True
    parse_report = run_parse_benchmark(DEFAULT_SAMPLES, engine=eng, iterations=iterations, use_cache=False)
    ast_samples = [
        (s.name, eng.parse(s.text, input_format=s.input_format)) for s in DEFAULT_SAMPLES
    ]
    render_report = run_render_benchmark(ast_samples, engine=eng, iterations=iterations, use_cache=False)
    pipeline_cold = run_pipeline_benchmark(DEFAULT_SAMPLES, engine=eng, iterations=iterations, use_cache=False)
    pipeline_warm = run_pipeline_benchmark(DEFAULT_SAMPLES, engine=eng, iterations=iterations, use_cache=True)

    combined = BenchmarkReport(
        timings=(
            parse_report.timings
            + render_report.timings
            + pipeline_cold.timings
            + pipeline_warm.timings
        ),
        cache_stats=pipeline_warm.cache_stats,
    )
    return combined


def format_report(report: BenchmarkReport) -> str:
    lines = ["Rich Document Benchmark", "=" * 40]
    for t in report.timings:
        lines.append(
            f"{t.name:32} avg={t.avg_ms:7.3f}ms  p95={t.p95_ms:7.3f}ms  n={t.iterations}"
        )
    if report.cache_stats:
        lines.append("-" * 40)
        lines.append(f"cache: {report.cache_stats}")
    return "\n".join(lines)
