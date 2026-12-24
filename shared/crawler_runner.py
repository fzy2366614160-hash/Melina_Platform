"""独立进程入口。只读本目录的 crawler.py，结果打到 stdout。

不要在后端进程里 import 这段生成代码。
"""

from __future__ import annotations

import builtins
import json
import os
import sys
from urllib.parse import urlparse

_REAL_OPEN = builtins.open


def _locked_open(path, mode="r", *args, **kwargs):
    text = str(mode or "r")
    if any(flag in text for flag in ("w", "a", "x", "+")):
        raise PermissionError("runner 不能写文件")
    return _REAL_OPEN(path, mode, *args, **kwargs)


def _block_remove(*_args, **_kwargs):
    raise PermissionError("runner 不能删文件")


def _install_guards() -> None:
    builtins.open = _locked_open
    os.remove = _block_remove
    os.unlink = _block_remove
    if hasattr(os, "system"):
        os.system = _block_remove  # type: ignore[assignment]


def _fetch_factory(allowed: set):
    def fetch(url: str) -> str:
        host = (urlparse(str(url or "")).hostname or "").lower()
        if host not in allowed:
            raise PermissionError(f"域名不在允许名单: {host}")
        import urllib.request

        req = urllib.request.Request(str(url), headers={"User-Agent": "llm-english-crawler"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read(200_000).decode("utf-8", "replace")

    return fetch


def main() -> int:
    if len(sys.argv) < 2:
        print("missing job dir", file=sys.stderr)
        return 2
    folder = sys.argv[1]
    with _REAL_OPEN(os.path.join(folder, "job.json"), "r", encoding="utf-8") as fh:
        job = json.load(fh)
    allowed = {str(h).lower() for h in (job.get("allowed_hosts") or []) if str(h).strip()}
    _install_guards()
    sys.path.insert(0, folder)
    import crawler  # type: ignore  # noqa: E402  生成文件，只在这个进程里加载

    rows = crawler.crawl(_fetch_factory(allowed))
    for row in rows or []:
        if isinstance(row, dict):
            print(json.dumps(row, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001  失败只留在这个进程
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
