# -*- coding: utf-8 -*-
"""打一份干净的桌面测试包。

不包含后端，也不包含 backend/data 里的笔记本、聊天、任务、账号和日志。
词书 word_books.json 属于客户端固定数据，会打进去。
口语 / 写作题库不写死，仍由客户端按来源抓取后合并。

用法（在仓库根目录）:
    python scripts/package_client.py
    python scripts/package_client.py --publish
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def app_version() -> str:
    path = ROOT / "shared" / "product_access.py"
    spec = importlib.util.spec_from_file_location("product_access", path)
    if spec is None or spec.loader is None:
        return "0.1.1"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(getattr(module, "APP_VERSION", "0.1.1"))
DIST = ROOT / "dist" / "Melina-desktop"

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

README = """Melina 桌面客户端（测试包）版本 {version}

这个压缩包里没有你的笔记本、聊天记录、任务、账号、模型权重和运行日志。
词书（四级、六级、雅思等单词表）已经放在客户端里。
口语和写作题库没有写死，打开软件后仍从公开题库增量合并；重复的题目会并掉。

准备
1. 安装 Python 3.10 或更新版本，并确认命令行里能运行 python。
2. 在这个目录执行:  pip install -r requirements\\desktop.txt
3. 双击 启动Melina.bat
4. 用在 melina.com.cn 注册、并且已经被管理员开通的账号登录。

服务器在你自己的电脑上，不在这个压缩包里。
本地前后端用 python local/run.py。云端后端用 python net_backend/run.py，由它向 Melina 挂载隧道。移动端用 python app/run.py。
发给别人之前，把环境变量 LLM_AUTH_REQUIRED 设为 1，否则没有账号也能调用接口。
英语写作按登录账号分开。别人的账号看不到你的题目和作文。
家里的后端要换成这一版并重新启动后，这个区分才会在服务器上生效。

停用某个人：打开 melina.com.cn，用管理员登录，在页面里点「停用」。
对方当前的登录会马上失效。
"""

LAUNCHER = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set MELINA_LOGIN=1
set MELINA_PACKAGED=1
where python >nul 2>&1
if errorlevel 1 (
  echo 没有找到 python。请先安装 Python 3.10+，再执行 pip install -r requirements\\desktop.txt
  pause
  exit /b 1
)
python local\\desktop.py
if errorlevel 1 pause
"""


def _ignore(directory: str, names: list[str]) -> set[str]:
    skipped = set()
    for name in names:
        if name in SKIP_DIRS or name.startswith("."):
            skipped.add(name)
            continue
        if name == "data" and Path(directory).resolve() in {(ROOT / "local").resolve(), (DIST / "local").resolve()}:
            skipped.add(name)
            continue
        lower = name.lower()
        if any(lower.endswith(suffix) for suffix in SKIP_SUFFIXES):
            skipped.add(name)
    return skipped


def _assert_clean(zip_path: Path) -> None:
    banned_parts = (
        "local/data/",
        "local\\data\\",
        "backend/data/",
        "backend\\data\\",
        "users.json",
        "workspace.json",
        "conversations.json",
        ".env",
    )
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    leaked = [name for name in names if any(part in name for part in banned_parts)]
    if leaked:
        raise SystemExit("安装包混进了不该发布的文件:\n" + "\n".join(leaked[:20]))
    if not any(name.endswith("word_books.json") for name in names):
        raise SystemExit("安装包缺少固定词书 word_books.json")


def _release_repo():
    spec = importlib.util.spec_from_file_location("release_repo", ROOT / "melina" / "release_repo.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("安装包仓库无法加载")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ReleaseRepo(str(ROOT / "data" / "releases"))


def build(version: str | None = None) -> Path:
    version = (version or app_version()).strip()
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(ROOT / "shared", DIST / "shared", ignore=_ignore)
    shutil.copytree(ROOT / "local", DIST / "local", ignore=_ignore)
    req = DIST / "requirements"
    req.mkdir()
    shutil.copy2(ROOT / "requirements" / "desktop.txt", req / "desktop.txt")
    (DIST / "使用说明.txt").write_text(README.format(version=version), encoding="utf-8-sig")
    (DIST / "启动Melina.bat").write_text(LAUNCHER, encoding="utf-8-sig")
    (DIST / "version.json").write_text(
        json.dumps({"version": version}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    zip_path = ROOT / "dist" / f"Melina-{version}-win64.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in DIST.rglob("*"):
            if path.is_file():
                archive.write(path, Path("Melina-desktop") / path.relative_to(DIST))
    _assert_clean(zip_path)
    return zip_path


def publish(zip_path: Path, version: str | None = None, notes: str = "") -> None:
    version = (version or app_version()).strip()
    _release_repo().add_zip(
        version,
        notes or "不含个人数据。词书已内置。登录前需要管理员开通。",
        str(zip_path),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="打干净的 Melina 桌面测试包")
    parser.add_argument("--publish", action="store_true", help="把 zip 放进与 melina 同级的 data/releases，并记成当前版本")
    parser.add_argument("--version", default="", help="发布版本号，默认用 shared 里的 APP_VERSION")
    parser.add_argument("--notes", default="", help="这个版本的说明")
    args = parser.parse_args()
    version = args.version.strip() or app_version()
    zip_path = build(version)
    if args.publish:
        publish(zip_path, version, args.notes)
    print(zip_path)


if __name__ == "__main__":
    main()
