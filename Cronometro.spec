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

# El .exe se desempaca entero cada vez que se abre. Esto PySide6 lo suma solo y el
# cronómetro no lo usa: 3D, PDF, teclado en pantalla, conexiones seguras de red y
# traducciones. Afuera, abre antes y pesa menos.
UNUSED = re.compile(
    r'^(PySide6/(opengl32sw|Qt6(Quick|Qml|Pdf|VirtualKeyboard|OpenGL)\w*)\.dll'
    r'|PySide6/plugins/(platforminputcontexts|tls)/.*'
    r'|PySide6/plugins/(imageformats/qpdf|platforms/qdirect2d)\.dll'
    r'|PySide6/translations/.*'
    r'|(PySide6/)?lib(crypto|ssl)-3-x64\.dll)$', re.IGNORECASE)
a.binaries = [f for f in a.binaries if not UNUSED.match(f[0].replace('\\', '/'))]
a.datas = [f for f in a.datas if not UNUSED.match(f[0].replace('\\', '/'))]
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
