# -*- mode: python ; coding: utf-8 -*-
"""本地后端。不包含隧道。在仓库根目录执行 PyInstaller，dist 指到 dist/MelinaLocal。"""

import os

root = os.path.abspath(os.path.join(SPECPATH, ".."))
icon = os.path.join(root, "local", "frontend", "assets", "melina.ico")
shared_dir = os.path.join(root, "shared")
shared_hidden = sorted(
    os.path.splitext(name)[0]
    for name in os.listdir(shared_dir)
    if name.endswith(".py") and not name.startswith("_")
)

a = Analysis(
    [os.path.join(root, "local", "backend.py")],
    pathex=[os.path.join(root, "shared", "service"), os.path.join(root, "local"), shared_dir],
    binaries=[],
    datas=[],
    hiddenimports=shared_hidden + [
        "app.main",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
    ],
    excludes=[
        "torch",
        "torchvision",
        "torchaudio",
        "tensorflow",
        "playwright",
        "cv2",
        "faster_whisper",
        "sentence_transformers",
        "ws_tunnel_agent",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MelinaBackend",
    icon=icon,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="backend",
)
