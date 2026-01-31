# -*- mode: python ; coding: utf-8 -*-

"""PyInstaller spec for the Baseliner agent.

We default to **onedir** output for reliability (faster startup and avoids
onefile temp-extract edge cases).
"""

from pathlib import Path

import certifi
import win32
from PyInstaller.building.build_main import Analysis, PYZ, EXE, COLLECT

block_cipher = None

certifi_cacert = Path(certifi.where())
win32_lib = Path(list(win32.__path__)[0]) / "lib"

a = Analysis(
    ["entrypoint.py"],
    pathex=[".", str(win32_lib)],
    binaries=[],
    datas=[(str(certifi_cacert), "certifi")],
    hiddenimports=[
        'win32service',
        'win32serviceutil',
        'win32event',
        'win32evtlog',
        'win32evtlogutil',
        'servicemanager',
        'pywintypes',
        'pythoncom',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="baseliner-agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    name="baseliner-agent",
)
