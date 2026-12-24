# -*- mode: python ; coding: utf-8 -*-
"""Melina 服务器 exe。在仓库根目录执行: .venv\\Scripts\\pyinstaller.exe scripts\\melina_server.spec"""

import os

root = os.path.abspath(os.path.join(SPECPATH, ".."))
melina = os.path.join(root, "melina")
site = os.path.join(melina, "site")
shared = os.path.join(root, "shared")

datas = [(site, "site")]
progress = os.path.join(shared, "english_progress.py")
if os.path.isfile(progress):
    datas.append((progress, "shared"))

a = Analysis(
    [os.path.join(melina, "run.py")],
    pathex=[melina, shared],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "multipart",
        "python_multipart",
        "english_progress",
        "update_routes",
        "mobile_news",
        "sync_routes",
        "sync_mailbox",
        "release_routes",
        "release_repo",
        "english_progress_routes",
        "account_routes",
        "accounts",
        "security",
        "settings",
        "tunnel_hub",
        "tunnel_protocol",
        "menu_store",
        "product_access",
        "server_store",
        "version_store",
    ],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Melina",
    console=True,
    disable_windowed_traceback=False,
)
