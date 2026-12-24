# -*- mode: python ; coding: utf-8 -*-
"""本地包启动器。与 MelinaBackend 放在同一层。"""

import os

root = os.path.abspath(os.path.join(SPECPATH, ".."))
icon = os.path.join(root, "local", "frontend", "assets", "melina.ico")

a = Analysis(
    [os.path.join(root, "scripts", "melina_local_launch.py")],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    excludes=["torch", "PySide2", "fastapi"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="MelinaLocal",
    icon=icon,
    console=True,
)
