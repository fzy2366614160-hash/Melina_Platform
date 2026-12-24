"""运行 Rich Document 性能基准。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.common.rich_document.benchmark import (
    DEFAULT_SAMPLES,
    format_report,
    run_default_benchmarks,
    run_parse_benchmark,
    run_pipeline_benchmark,
)
from app.common.rich_document.engine import RichDocumentEngine


def main() -> None:
    parser = argparse.ArgumentParser(description="Rich Document benchmark")
    parser.add_argument("--iterations", type=int, default=20, help="每样本迭代次数")
    parser.add_argument(
        "--mode",
        choices=("all", "parse", "pipeline"),
        default="all",
        help="基准模式",
    )
    args = parser.parse_args()

    engine = RichDocumentEngine()
    if args.mode == "parse":
        report = run_parse_benchmark(
            DEFAULT_SAMPLES, engine=engine, iterations=args.iterations, use_cache=False
        )
    elif args.mode == "pipeline":
        report = run_pipeline_benchmark(
            DEFAULT_SAMPLES, engine=engine, iterations=args.iterations, use_cache=True
        )
    else:
        report = run_default_benchmarks(iterations=args.iterations)

    print(format_report(report))


if __name__ == "__main__":
    main()
