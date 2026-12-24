# -*- mode: python ; coding: utf-8 -*-
"""前端 exe。在仓库根目录执行: .venv\\Scripts\\pyinstaller.exe scripts\\melina_frontend.spec"""

import os

from PyInstaller.utils.hooks import collect_all

root = os.path.abspath(os.path.join(SPECPATH, ".."))
datas, binaries, hidden = collect_all("PySide2")
# 录音和 wav 在 try 里导入，分析扫不到。soundfile 还带 libsndfile。
for _audio_pkg in ("soundfile", "sounddevice"):
    _d, _b, _h = collect_all(_audio_pkg)
    datas += _d
    binaries += _b
    hidden += _h
wordbook = os.path.join(root, "local", "frontend", "app", "apps", "english_learning", "data", "word_books.json")
datas.append((wordbook, os.path.join("app", "apps", "english_learning", "data")))
icon = os.path.join(root, "local", "frontend", "assets", "melina.ico")
datas.append((icon, "assets"))
_icons = os.path.join(root, "local", "frontend", "assets", "app_icons")
for _name in os.listdir(_icons):
    if _name.lower().endswith(".png"):
        datas.append((os.path.join(_icons, _name), os.path.join("assets", "app_icons")))
english_component = os.path.abspath(os.path.join(root, "..", "English_Component"))
# shared/*.py 由 importlib 按名字加载，静态分析扫不到，必须显式打进包。
shared_dir = os.path.join(root, "shared")
shared_hidden = sorted(
    os.path.splitext(name)[0]
    for name in os.listdir(shared_dir)
    if name.endswith(".py") and not name.startswith("_")
)

a = Analysis(
    [os.path.join(root, "local", "desktop.py")],
    pathex=[os.path.join(root, "local", "frontend"), shared_dir, english_component],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden + shared_hidden + [
        "feedparser",
        "bs4",
        "reading_engine",
        "reading_engine.common.imageloader",
        "reading_engine.common.worker",
        "reading_engine.novel.library",
        "reading_engine.novel.models",
        "reading_engine.novel.scraper",
        "reading_engine.novel.text_processor",
        "reading_engine.rss.engine",
        "reading_engine.rss.models",
        "reading_engine.article.reader",
    ],
    excludes=[
        "torch",
        "torchvision",
        "torchaudio",
        "tensorflow",
        "playwright",
        "cv2",
        "faster_whisper",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Melina",
    icon=icon,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="Melina",
)
