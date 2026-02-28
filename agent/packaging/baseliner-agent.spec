# -*- mode: python ; coding: utf-8 -*-

"""PyInstaller spec for the Baseliner agent.

We default to **onedir** output for reliability (faster startup and avoids
onefile temp-extract edge cases).
"""

from pathlib import Path

import certifi
import win32
from PyInstaller.building.build_main import COLLECT, EXE, PYZ, Analysis

block_cipher = None

repo_root = Path.cwd().resolve()
certifi_cacert = Path(certifi.where())
win32_lib = Path(list(win32.__path__)[0]) / "lib"
tray_logo = repo_root / "src" / "baseliner_agent" / "assets" / "tray_logo.png"

a = Analysis(
    ["entrypoint.py"],
    pathex=[".", str(win32_lib)],
    binaries=[],
    datas=[
        (str(certifi_cacert), "certifi"),
        (str(tray_logo), "baseliner_assets"),
    ],
    hiddenimports=[
        'win32service',
        'win32serviceutil',
        'win32event',
        'win32file',
        'win32pipe',
        'win32security',
        'win32api',
        'win32con',
        'win32process',
        'win32profile',
        'win32ts',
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
