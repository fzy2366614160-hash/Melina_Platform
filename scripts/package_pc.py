# -*- coding: utf-8 -*-
"""打一份电脑包：桌面前端 + 本地后端。本地后端只同步新闻，不抓取。

不包含 backend/data、密钥和运行日志。

用法（在仓库根目录）:
    python scripts/package_pc.py
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "Melina-pc"

SKIP_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "tests",
    ".venv",
    ".git",
}
SKIP_SUFFIXES = {".pyc", ".pyo", ".log"}
SKIP_NAMES = {
    "cursor_local.json",
    "models.json",
    ".env",
}

README = """Melina 电脑版

这个压缩包里有桌面前端和本地后端。本地后端只监听 127.0.0.1，不抓取新闻，只同步已经抓好的结果。
云端抓取不在这个包里，也不要把 8765 映射到公网。

准备
1. 安装 Python 3.10 或更新版本。
2. 在这个目录执行: pip install -r requirements\\backend.txt
3. 如需同步新闻，设置 MELINA_CLOUD_NEWS_URL 和 MELINA_CLOUD_NEWS_TOKEN。
4. 双击 启动Melina电脑版.bat

手机只看 Melina 上已经同步的新闻，不在这个电脑包里。
"""

LAUNCHER = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set MELINA_RUNTIME=local
set MELINA_BACKEND_ROLE=local
set LLM_BACKEND_URL=http://127.0.0.1:8765
where python >nul 2>&1
if errorlevel 1 (
  echo 没有找到 python。请先安装 Python 3.10+，再执行 pip install -r requirements\\backend.txt
  pause
  exit /b 1
)
python local\\run.py
if errorlevel 1 pause
"""


def _ignore(directory: str, names: list[str]) -> set[str]:
    skipped = set()
    folder = Path(directory).resolve()
    for name in names:
        if name in SKIP_DIRS or name in SKIP_NAMES or name.startswith("."):
            skipped.add(name)
            continue
        if name == "data" and folder in {(ROOT / "local").resolve(), (DIST / "local").resolve()}:
            skipped.add(name)
            continue
        lower = name.lower()
        if any(lower.endswith(suffix) for suffix in SKIP_SUFFIXES):
            skipped.add(name)
    return skipped


def _assert_clean(zip_path: Path) -> None:
    banned = (
        "local/data/",
        "local\\data\\",
        "backend/data/",
        "backend\\data\\",
        "cursor_local.json",
        "models.json",
        ".env",
        "users.json",
    )
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    leaked = [name for name in names if any(part in name.replace("\\", "/") or part in name for part in banned)]
    if leaked:
        raise SystemExit("安装包混进了不该发布的文件:\n" + "\n".join(leaked[:20]))
    needed = ("local/run.py", "local/backend.py", "local/desktop.py", "local/service/app/main.py")
    normalized = [name.replace("\\", "/") for name in names]
    missing = [item for item in needed if not any(name.endswith(item) for name in normalized)]
    if missing:
        raise SystemExit("电脑包缺少: " + ", ".join(missing))


def build() -> Path:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(ROOT / "shared", DIST / "shared", ignore=_ignore)
    shutil.copytree(ROOT / "local", DIST / "local", ignore=_ignore)
    req = DIST / "requirements"
    req.mkdir()
    shutil.copy2(ROOT / "requirements" / "backend.txt", req / "backend.txt")
    shutil.copy2(ROOT / "requirements" / "desktop.txt", req / "desktop.txt")
    (DIST / "使用说明.txt").write_text(README, encoding="utf-8-sig")
    (DIST / "启动Melina电脑版.bat").write_text(LAUNCHER, encoding="utf-8-sig")
    (DIST / "version.json").write_text(json.dumps({"kind": "pc", "role": "local"}, ensure_ascii=False) + "\n", encoding="utf-8")
    zip_path = ROOT / "dist" / "Melina-pc-win64.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in DIST.rglob("*"):
            if path.is_file():
                archive.write(path, Path("Melina-pc") / path.relative_to(DIST))
    _assert_clean(zip_path)
    return zip_path


def main() -> None:
    print(build())


if __name__ == "__main__":
    main()
