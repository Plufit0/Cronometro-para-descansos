# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller. La usa build.bat; no hace falta tocarla para cambiar el
# logo o los sonidos: junta sola las canciones y los branding*.jpg|png que haya.
import re
from pathlib import Path

EMBED = re.compile(
    r'^(branding(_\d{1,3})?\.(jpg|jpeg|png)|Cancion_[12]\.wav)$', re.IGNORECASE)
datas = [(str(f), '.') for f in sorted(Path(SPECPATH).iterdir())
         if f.is_file() and EMBED.match(f.name)]


a = Analysis(
    ['cronometro.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Cronometro',
    icon='cronometro.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
