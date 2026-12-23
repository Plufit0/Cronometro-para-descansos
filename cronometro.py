#!/usr/bin/env python3
"""
Cronómetro de descanso — Always On Top
Requiere: pip install PySide6-Addons
"""
import getpass
import hashlib
import json
import math
import os
import platform
import random
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QLineEdit,
    QSystemTrayIcon, QMenu, QCheckBox, QRadioButton, QButtonGroup,
    QSizePolicy, QToolTip,
)
from PySide6.QtCore import Qt, QTimer, QEvent, QByteArray, QUrl, QPoint, QRect, QRectF
from PySide6.QtGui import (
    QFont, QFontMetrics, QIcon, QPixmap, QPainter, QColor, QPainterPath, QBrush, QPen,
    QPalette, QGuiApplication,
)
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer


# ─────────────────────────────────────────────────────────────────────────────
# Rutas de recursos (compatibles con PyInstaller --onefile)
# ─────────────────────────────────────────────────────────────────────────────
#
# - bundled_path(name): archivos EMBEBIDOS en el .exe (los WAVs). En desarrollo
#   apunta al lado del .py. En el .exe apunta a sys._MEIPASS (carpeta temporal
#   que PyInstaller crea al ejecutar).
# - external_path(): carpeta donde está el .exe (o el .py en dev). Acá vive el
#   branding personalizado del usuario, para que pueda cambiarlo sin recompilar.

def bundled_path(name: str) -> Path:
    base = getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent
    return Path(base) / name


def external_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

# ─────────────────────────────────────────────────────────────────────────────
# Configuración persistente
# ─────────────────────────────────────────────────────────────────────────────

CONFIG_PATH = Path.home() / ".cronometro_descanso.json"


MIN_MINUTES, MAX_MINUTES = 1, 240


def load_config(strict: bool = False) -> dict:
    """Lee la configuración guardada. Cualquier valor roto o de otro tipo vuelve
    a su default, así un archivo dañado nunca impide abrir la app. Con `strict`,
    si el archivo está pero no se pudo leer (OSError), avisa en vez de callarse."""
    cfg = {"max_minutes": 30, "mute": False, "mode": "clock", "pos": None}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return cfg
    except OSError:
        if strict:
            raise
        return cfg
    except Exception:
        return cfg
    if not isinstance(data, dict):
        return cfg
    minutes = data.get("max_minutes")
    if type(minutes) in (int, float) and MIN_MINUTES <= minutes <= MAX_MINUTES:
        cfg["max_minutes"] = int(minutes)
    cfg["mute"] = data.get("mute") is True
    if data.get("mode") == "compact":
        cfg["mode"] = "compact"
    pos = data.get("pos")
    if (isinstance(pos, list) and len(pos) == 2
            and all(type(v) is int and abs(v) < 100_000 for v in pos)):
        cfg["pos"] = pos
    return cfg


def save_config(**changes):
    """Guarda solo lo que cambió, sin pisar el resto. Si ahora no se puede leer lo
    que había, no guarda nada: escribir encima lo borraría."""
    try:
        cfg = {**load_config(strict=True), **changes}
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Tiempo
# ─────────────────────────────────────────────────────────────────────────────

def steady_now() -> float:
    """Segundos de un reloj que nunca salta y que sigue contando con la PC
    suspendida. En Windows time.monotonic() ya incluye la suspensión; en Linux
    hace falta CLOCK_BOOTTIME."""
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


def fmt(seconds: int) -> str:
    m, s = divmod(max(0, int(seconds)), 60)
    return f"{m:02d}:{s:02d}"


def return_time(seconds: int) -> str:
    """Hora de reloj a la que se cumplen `seconds` a partir de ahora."""
    return (datetime.now() + timedelta(seconds=seconds)).strftime("%H:%M")


# ─────────────────────────────────────────────────────────────────────────────
# Utilidades de color
# ─────────────────────────────────────────────────────────────────────────────

def lerp_rgb(c1: tuple, c2: tuple, t: float) -> tuple:
    t = max(0.0, min(1.0, t))
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def css_rgb(c: tuple) -> str:
    return f"rgb({c[0]},{c[1]},{c[2]})"


# Paleta de colores
# Cara del reloj: tinte sutil (oscuro → granate al final) para que se note el
# cambio de estado sin tapar el dibujo. Acentos (aro, marcas, aguja, dígitos)
# se mantienen un poco apagados (~5% menos opacidad efectiva) para no chillar.
BG_DARK   = (28,  33,  44 )   # cara — estado tranquilo
BG_AMBER  = (60,  44,  28 )   # cara — advertencia (tinte cálido suave)
BG_RED    = (78,  28,  32 )   # cara — peligro (granate apagado)

TX_CALM   = (150, 165, 188)   # acentos tranquilos
TX_AMBER  = (225, 170, 65 )   # acentos en advertencia
TX_RED    = (220, 85,  85 )   # acentos en peligro

# Aguja: color fijo cálido, distinto del timer (que sí transiciona).
# Esto da un punto focal estable mientras la paleta general cambia.
NEEDLE_BODY = (220, 210, 188)

# Relleno del botón del reloj (indica estado, independiente del tinte por tiempo)
BTN_PAUSED  = (70,  78,  92 )   # gris — pausado
BTN_RUNNING = (70,  165, 120)   # verde — corriendo

# Proporciones de transición (basadas en 20/30 y 25/30, escaladas al máximo)
P_YELLOW      = 2 / 3   # empieza a ponerse amarillo al 66% del tiempo
P_RED         = 5 / 6   # empieza a ponerse rojo al 83% del tiempo
BEEP_LEAD_SEC = 30       # segundos antes del fin que arranca el beep

WHITE = (255, 255, 255)

# Opacidad de la ventana fijada: discreta durante el descanso, bien visible
# cuando el tiempo ya se pasó (los clics la siguen atravesando igual).
PIN_OPACITY      = 0.40
PIN_OPACITY_OVER = 0.97

UNPIN_TIP = ("Para desfijar: click derecho en el ícono junto a la hora de Windows.\n"
             "Si no lo ves, tocá antes la flechita ^ que está ahí al lado.")


# ─────────────────────────────────────────────────────────────────────────────
# Reloj SVG (aplanado para QSvgRenderer — ver reloj.svg para la copia de referencia)
# ─────────────────────────────────────────────────────────────────────────────
#
# Tokens que se sustituyen en cada refresh:
#   {BG}  fill de la cara          {FG}  marcas
#   {BTN} relleno del botón        {RIM} aro apagado (el tramo ya transcurrido
#   {GLYPH} símbolo ▶ / ⏸                se pinta encima, en paintEvent)
#   {DEG} ángulo de la aguja (0 = arriba)
#
# La carcasa va rotada 45° para que el botón quede arriba a la derecha. La aguja
# es un SVG aparte para poder dibujar el logo entre la cara y la aguja.

FACE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 470" fill="none">
  <!-- Botón PRIMERO: queda detrás de la esfera. El vástago entra al reloj y
       solo asoma la tapa por fuera. Rotado 45° para caer arriba a la derecha. -->
  <g id="boton" transform="rotate(45 200 250)">
    <rect x="186" y="40"  width="28" height="90"
          fill="{BTN}" stroke="#1c2029" stroke-width="2"/>
    <rect x="178" y="18"  width="44" height="28" rx="10"
          fill="{BTN}" stroke="#1c2029" stroke-width="2"/>
  </g>
  <!-- Esfera: tapa la base del vástago, dejando solo la tapa visible -->
  <circle cx="200" cy="250" r="175" fill="{BG}" stroke="{RIM}" stroke-width="8"/>
  {GLYPH}
  <!-- Marcas: NO rotan (van derechas, 12/3/6/9 cardinales) -->
  <g stroke="{FG}" stroke-linecap="round">
    <line x1="200" y1="87"  x2="200" y2="112" stroke-width="5"/>
    <line x1="313" y1="139.4" x2="304.3" y2="148.1" stroke-width="3"/>
    <line x1="363" y1="250" x2="338" y2="250" stroke-width="5"/>
    <line x1="313" y1="360.6" x2="304.3" y2="351.9" stroke-width="3"/>
    <line x1="200" y1="413" x2="200" y2="388" stroke-width="5"/>
    <line x1="87"  y1="360.6" x2="95.7" y2="351.9" stroke-width="3"/>
    <line x1="37"  y1="250" x2="62"  y2="250" stroke-width="5"/>
    <line x1="87"  y1="139.4" x2="95.7" y2="148.1" stroke-width="3"/>
    <!-- minoritas en horas no-cardinales -->
    <line x1="250.5" y1="98.5"  x2="246.1" y2="110.2" stroke-width="3"/>
    <line x1="349.5" y1="199.5" x2="337.8" y2="203.9" stroke-width="3"/>
    <line x1="349.5" y1="300.5" x2="337.8" y2="296.1" stroke-width="3"/>
    <line x1="250.5" y1="401.5" x2="246.1" y2="389.8" stroke-width="3"/>
    <line x1="149.5" y1="401.5" x2="153.9" y2="389.8" stroke-width="3"/>
    <line x1="50.5"  y1="300.5" x2="62.2"  y2="296.1" stroke-width="3"/>
    <line x1="50.5"  y1="199.5" x2="62.2"  y2="203.9" stroke-width="3"/>
    <line x1="149.5" y1="98.5"  x2="153.9" y2="110.2" stroke-width="3"/>
  </g>
</svg>"""

# Aguja: rota sola por tiempo. Color {NDL} fijo, no transiciona como el timer.
NEEDLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 470" fill="none">
  <g id="aguja" transform="rotate({DEG} 200 250)">
    <polygon points="200,90 205,280 201.5,284 198.5,284 195,280" fill="{NDL}"/>
    <polygon points="200,90 203,168 197,168" fill="#e0613c"/>
    <circle cx="200" cy="250" r="11" fill="#20242e" stroke="{NDL}" stroke-width="2"/>
    <circle cx="200" cy="250" r="3.5" fill="{NDL}"/>
  </g>
</svg>"""

# Símbolo del botón del reloj, centrado en la tapa (354, 96), sin rotar.
GLYPH_PLAY  = '<path d="M349.5 88 L361 96 L349.5 104 Z" fill="#eef1f6"/>'
GLYPH_PAUSE = ('<path d="M349.5 89 V103 M358.5 89 V103" stroke="#10131a" '
               'stroke-width="4" stroke-linecap="round"/>')

# Placa donde van los dígitos: mitad de abajo de la esfera, para que el eje de la
# aguja no tape los dos puntos. (x, y, ancho, alto) en coords SVG.
PLATE = (90.0, 288.0, 220.0, 90.0)

# Branding: imagen opcional como watermark DENTRO de la esfera del reloj.
# El nombre del archivo codifica la opacidad: branding_NN.jpg (NN = 0-100).
# Ejemplos:  branding_25.jpg  → 25%
#            branding_60.png  → 60%
#            branding.jpg     → 35% (default si no hay número)
# Si no hay archivo, no se dibuja nada (cara oscura sólida).
BRANDING_DEFAULT_OPACITY = 0.35
BRANDING_RE = re.compile(r"^branding(?:_(\d{1,3}))?\.(?:jpg|jpeg|png)$", re.IGNORECASE)


def find_branding(usable=lambda path: True) -> "tuple[Path | None, float]":
    """Busca branding*.jpg|png embebido en el .exe (o en la carpeta del script
    en desarrollo). Devuelve (path, opacidad 0-1) del primero que sea `usable`."""
    folder = bundled_path("")
    if not folder.exists():
        return None, BRANDING_DEFAULT_OPACITY
    for entry in sorted(folder.iterdir()):
        if not entry.is_file():
            continue
        m = BRANDING_RE.match(entry.name)
        if not m:
            continue
        opacity = BRANDING_DEFAULT_OPACITY
        if m.group(1) is not None:
            opacity = min(100, int(m.group(1))) / 100.0
        # branding_00 es el archivo de ejemplo: no tapa al real
        if opacity > 0 and usable(entry):
            return entry, opacity
    return None, BRANDING_DEFAULT_OPACITY

# Sonidos: WAVs en la misma carpeta del script (random al finalizar el descanso)
SOUND_FILES = [
    "Cancion_1.wav",
    "Cancion_2.wav",
]
SOUND_VOLUME    = 0.25   # 25%
SOUND_DURATION  = 5000   # ms — corta el clip a los 5s

# Geometría del SVG (coordenadas internas del viewBox)
SVG_W, SVG_H = 400, 470
# Centro de la TAPA del botón después de rotar 45° (para hit-testing).
# Tapa pre-rotación centrada en (200, 32) → rotar 45° alrededor de (200, 250):
#   nuevo = (200 + 218·sin45, 250 - 218·cos45) ≈ (354, 96)
BTN_CX, BTN_CY, BTN_R = 354.0, 96.0, 26.0


# ─────────────────────────────────────────────────────────────────────────────
# Ícono del tray
# ─────────────────────────────────────────────────────────────────────────────

def make_tray_icon(fg: tuple, ratio: float, size: int = 64) -> QIcon:
    """Disco que se va llenando con el descanso. Usa el color de acento y borde
    oscuro, para que se distinga en barras de tareas claras y oscuras."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(*BG_DARK))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.setPen(QPen(QColor(*fg), size * 0.11))
    m = size * 0.12
    p.drawEllipse(QRectF(m, m, size - 2 * m, size - 2 * m))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(*fg))
    m = size * 0.27
    p.drawPie(QRectF(m, m, size - 2 * m, size - 2 * m),
              90 * 16, -int(360 * 16 * max(0.0, min(1.0, ratio))))
    p.end()
    return QIcon(pix)


# ─────────────────────────────────────────────────────────────────────────────
# Íconos de botones y menú (trazo simple, mismo aspecto en cualquier Windows)
# ─────────────────────────────────────────────────────────────────────────────

ICONS = {
    "pin":   '<path d="M9 3h6l-1 6 3 3.5v1.5H7v-1.5L10 9z M12 14v7"/>',
    "gear":  '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="6.6"/>'
             '<path d="M12 2.6v2.6 M12 18.8v2.6 M2.6 12h2.6 M18.8 12h2.6 '
             'M5.4 5.4l1.8 1.8 M16.8 16.8l1.8 1.8 M5.4 18.6l1.8-1.8 M16.8 7.2l1.8-1.8"/>',
    "min":   '<path d="M6 12h12"/>',
    "reset": '<path d="M5.2 9.5A7.5 7.5 0 1 1 4.6 13.5 M4.6 4.5v5.2h5.2"/>',
    "play":  '<path d="M8 5.5v13l10.5-6.5z" fill="{C}"/>',
    "pause": '<path d="M9 6v12 M15 6v12" stroke-width="3"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.2 2"/>',
    "quit":  '<path d="M7 7l10 10 M17 7L7 17"/>',
}


def svg_pixmap(svg: str, size: int) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(p, QRectF(0, 0, size, size))
    p.end()
    return pix


def line_icon(name: str, rgb: tuple) -> QIcon:
    body = ICONS[name].replace("{C}", css_rgb(rgb))
    return QIcon(svg_pixmap(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{css_rgb(rgb)}" stroke-width="1.9" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>', 72))


# Ícono de la app: el mismo reloj, simplificado para que se lea a 16 px.
# cronometro.ico (el ícono del .exe) sale de este dibujo.
APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <g transform="rotate(45 32 35)">
    <rect x="28.5" y="4" width="7" height="8" fill="#46a578"/>
    <rect x="25" y="0.5" width="14" height="6.5" rx="2" fill="#46a578"/>
  </g>
  <circle cx="31" cy="36" r="24" fill="#1c212c" stroke="#96a5bc" stroke-width="5"/>
  <path d="M31 36 V20" stroke="#e0613c" stroke-width="4.5" stroke-linecap="round"/>
  <path d="M31 36 H41" stroke="#dcd2bc" stroke-width="4.5" stroke-linecap="round"/>
</svg>"""


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 256):
        icon.addPixmap(svg_pixmap(APP_ICON_SVG, size))
    return icon


def set_style(widget: QWidget, css: str):
    """Cambia el estilo solo si es otro: reaplicar el mismo obliga a redibujar."""
    if widget.styleSheet() != css:
        widget.setStyleSheet(css)


def apply_dark_theme(app: QApplication):
    """Diálogo y menús con la misma paleta oscura del reloj."""
    app.setStyle("Fusion")
    pal = QPalette()
    role = QPalette.ColorRole
    for r, c in (
        (role.Window, BG_DARK), (role.WindowText, (214, 220, 230)),
        (role.Base, (20, 24, 32)), (role.AlternateBase, BG_DARK),
        (role.Text, (228, 232, 240)), (role.PlaceholderText, TX_CALM),
        (role.Button, (45, 52, 67)), (role.ButtonText, (228, 232, 240)),
        (role.Highlight, (62, 110, 98)), (role.HighlightedText, WHITE),
        (role.ToolTipBase, (45, 52, 67)), (role.ToolTipText, (228, 232, 240)),
    ):
        pal.setColor(r, QColor(*c))
    for r in (role.Text, role.ButtonText, role.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(120, 130, 148))
    app.setPalette(pal)


# ─────────────────────────────────────────────────────────────────────────────
# Click-through (Windows via ctypes, sin necesidad de re-show)
# ─────────────────────────────────────────────────────────────────────────────

def win_click_through(winid, enable: bool) -> bool:
    """Modifica el estilo extendido de la ventana en Windows."""
    try:
        import ctypes
        GWL_EXSTYLE      = -20
        WS_EX_LAYERED    = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        hwnd = int(winid)
        s = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enable:
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE, s | WS_EX_LAYERED | WS_EX_TRANSPARENT
            )
        else:
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE, s & ~WS_EX_TRANSPARENT
            )
        return True
    except Exception:
        return False


def win_silent_message(title: str, text: str, warning: bool) -> bool:
    """Cartel de la bandeja sin el sonido de Windows. Qt no sabe pedirlo, así que
    se le pide a Windows sobre el mismo ícono que ya puso Qt."""
    try:
        import ctypes
        from ctypes import wintypes

        class NotifyIconData(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_uint32 * 4),
                ("hBalloonIcon", wintypes.HICON),
            ]
        NIM_MODIFY, NIF_INFO, NIF_SHOWTIP = 0x1, 0x10, 0x80
        NIIF_INFO, NIIF_WARNING, NIIF_NOSOUND = 0x1, 0x2, 0x10
        user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(wintypes.HWND(hwnd), name, 256)
            if pid.value == os.getpid() and "TrayIconMessageWindow" in name.value:
                found.append(hwnd)
            return True
        user32.EnumWindows(each, 0)

        for hwnd in found:
            data = NotifyIconData(
                hWnd=hwnd, uID=0, uFlags=NIF_INFO | NIF_SHOWTIP,
                szInfo=text[:255], szInfoTitle=title[:63],
                dwInfoFlags=(NIIF_WARNING if warning else NIIF_INFO) | NIIF_NOSOUND)
            data.cbSize = ctypes.sizeof(data)
            if shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(data)):
                return True
    except Exception:
        pass
    return False


# ─────────────────────────────────────────────────────────────────────────────
# Diálogo inicial
# ─────────────────────────────────────────────────────────────────────────────

class SetupDialog(QDialog):
    MAIN_CSS = (
        "QPushButton { background: rgb(70,165,120); color: rgb(16,20,27);"
        " border: none; border-radius: 8px; }"
        "QPushButton:hover { background: rgb(84,182,135); }"
        "QPushButton:pressed { background: rgb(58,142,102); }"
    )
    SECOND_CSS = (
        "QPushButton { background: transparent; border: 1px solid rgb(86,96,114);"
        " border-radius: 8px; }"
        "QPushButton:hover { background: rgb(45,52,67); }"
        "QPushButton:focus { border-color: rgb(70,165,120); }"
        "QPushButton:pressed { background: rgb(20,24,32); }"
    )

    def __init__(self, last_val: int = 30, mute: bool = False, mode: str = "clock",
                 in_progress: bool = False, over: bool = False, used=lambda: 0.0,
                 running: bool = True):
        """`in_progress`: hay un descanso empezado, del que ya se usaron `used()`
        segundos; `over`: ya se pasó del tiempo; `running`: no está en pausa."""
        super().__init__()
        self._shown = {"max_minutes": last_val, "mute": mute, "mode": mode}
        # Lo que cuenta la pista: seguir con el que está en curso, o uno nuevo
        self._keeps = in_progress and not over
        self._used = used
        self._running = running
        self.max_minutes = last_val
        self.mute = mute
        self.mode = mode
        self.restart = True     # False = aplicar los cambios sin cortar el descanso
        self.setWindowTitle("Cronómetro de descanso")
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setFixedWidth(300)
        self._build(last_val, in_progress, over)

    def _build(self, val: int, in_progress: bool, over: bool):
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(24, 22, 24, 22)

        title = QLabel("Cronómetro de descanso")
        title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        lbl = QLabel("¿Cuántos minutos dura tu descanso?")
        lbl.setFont(QFont("Segoe UI", 10))
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)

        self.inp = QLineEdit(str(val))
        self.inp.setFont(QFont("Consolas", 32, QFont.Weight.Bold))
        self.inp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inp.setMaxLength(3)
        self.inp.setStyleSheet(
            "QLineEdit { border: 1px solid rgb(70,78,92); border-radius: 8px; padding: 4px; }"
            "QLineEdit:focus { border-color: rgb(70,165,120); }"
        )
        self.inp.textChanged.connect(self._update_hint)
        self.inp.selectAll()    # se escribe el número nuevo directo, sin borrar
        lay.addWidget(self.inp)

        # Debajo del número: a qué hora volvés, o el error si el número no sirve
        self.err = QLabel("")
        self.err.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.err)
        self._hint_timer = QTimer(self)
        self._hint_timer.timeout.connect(self._refresh_hint)
        self._hint_timer.start(5000)
        self._update_hint()

        # Modo de visualización (radio buttons)
        mode_box = QHBoxLayout()
        mode_box.setSpacing(16)
        self.mode_clock   = QRadioButton("Reloj")
        self.mode_compact = QRadioButton("Compacto")
        grp = QButtonGroup(self)
        grp.addButton(self.mode_clock)
        grp.addButton(self.mode_compact)
        (self.mode_compact if self.mode == "compact" else self.mode_clock).setChecked(True)
        mode_box.addStretch()
        mode_box.addWidget(self.mode_clock)
        mode_box.addWidget(self.mode_compact)
        mode_box.addStretch()
        lay.addLayout(mode_box)

        # El verde es el de Enter. Con un descanso en curso, es el que no lo corta;
        # si ya te pasaste, el que empieza otro.
        self.restart_btn = QPushButton(
            "Empezar otro" if over else "Empezar de cero" if in_progress else "Empezar")
        self.restart_btn.clicked.connect(lambda: self._ok())
        self.keep_btn = None
        buttons = [self.restart_btn]
        if in_progress:
            self.keep_btn = QPushButton("Aplicar sin perder la cuenta" if over
                                        else "Aplicar sin cortar el descanso")
            self.keep_btn.clicked.connect(lambda: self._ok(restart=False))
            buttons.insert(1 if over else 0, self.keep_btn)
        for btn in buttons:
            main = btn is buttons[0]
            btn.setFixedHeight(40 if main else 32)
            btn.setStyleSheet(self.MAIN_CSS if main else self.SECOND_CSS)
            if main:
                btn.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
                btn.setDefault(True)
            lay.addWidget(btn)

        self.mute_chk = QCheckBox("Silenciar todos los sonidos")
        self.mute_chk.setChecked(self.mute)
        lay.addWidget(self.mute_chk, alignment=Qt.AlignmentFlag.AlignCenter)

        # Fusion saca el borde de los casilleros del color de ventana: sobre fondo
        # oscuro no se veían. Con un color claro acá, el borde se distingue.
        for w in (self.mode_clock, self.mode_compact, self.mute_chk):
            pal = w.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(200, 212, 232))
            w.setPalette(pal)

    def _value(self) -> "int | None":
        try:
            val = int(self.inp.text().strip())
        except ValueError:
            return None
        return val if MIN_MINUTES <= val <= MAX_MINUTES else None

    def _update_hint(self, *_):
        val = self._value()
        self.err.setStyleSheet("color: rgb(150,165,188);")
        if not val:
            self.err.setText("")
        elif not self._keeps:
            self.err.setText(f"Si arrancás ahora, volvés a las {return_time(val * 60)}")
        else:
            used = int(self._used())
            left = val * 60 - used
            if left <= 0:
                self.err.setText(f"Ya usaste {fmt(used)}: es más que eso")
            elif self._running:
                self.err.setText(f"Volvés a las {return_time(left)}")
            else:
                self.err.setText(f"Si seguís ahora, volvés a las {return_time(left)}")

    def _refresh_hint(self):
        """La hora avanza sola; un error queda a la vista hasta que lo corrijan."""
        if self._value() is not None:
            self._update_hint()

    def _ok(self, *_, restart: bool = True):
        val = self._value()
        if val is None:
            self.err.setStyleSheet("color: rgb(240,120,115);")
            self.err.setText(f"Ingresá un número entre {MIN_MINUTES} y {MAX_MINUTES}")
            self.inp.selectAll()
            self.inp.setFocus()
            return
        self.max_minutes = val
        self.mute = self.mute_chk.isChecked()
        self.mode = "compact" if self.mode_compact.isChecked() else "clock"
        self.restart = restart
        # Solo lo que cambió: si al abrir no se pudo leer lo guardado, lo que se
        # muestra son los valores de fábrica y no hay que escribirlos encima
        chosen = {"max_minutes": val, "mute": self.mute, "mode": self.mode}
        changed = {k: v for k, v in chosen.items() if v != self._shown[k]}
        if changed:
            save_config(**changed)
        self.accept()


# ─────────────────────────────────────────────────────────────────────────────
# Branding helpers
# ─────────────────────────────────────────────────────────────────────────────

class BrandingCard(QWidget):
    """Card del modo compacto. Pinta fondo redondeado + branding cuadrado centrado,
    detrás de los widgets hijos (tiempo, barra, botones).

    La imagen se ESTIRA al cuadrado (deformándola si era rectangular) — así
    cualquier imagen aprovecha al máximo el área visible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bg_color = QColor(28, 33, 44)
        self._branding_pix = None
        self._scaled = None         # el logo ya achicado al tamaño de la tarjeta
        self._branding_opacity = 0.35
        self._radius = 14

    def set_bg_color(self, rgb_tuple):
        color = QColor(*rgb_tuple)
        if color != self._bg_color:
            self._bg_color = color
            self.update()

    def set_branding(self, pix: QPixmap, opacity: float):
        self._branding_pix = pix if pix and not pix.isNull() else None
        self._scaled = None
        self._branding_opacity = opacity
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # Fondo redondeado del color de estado actual
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(),
                            self._radius, self._radius)
        p.fillPath(path, QBrush(self._bg_color))

        # Branding ESTIRADO a cuadrado, lado = min(w,h) del card, centrado.
        # IgnoreAspectRatio fuerza la imagen rectangular a entrar como cuadrado.
        if self._branding_pix is not None:
            p.setClipPath(path)
            p.setOpacity(self._branding_opacity)
            side = min(self.width(), self.height())
            if self._scaled is None or self._scaled.width() != side:
                self._scaled = self._branding_pix.scaled(
                    side, side,
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            x = (self.width()  - side) // 2
            y = (self.height() - side) // 2
            p.drawPixmap(x, y, self._scaled)
        p.end()


class PlayButton(QPushButton):
    """El botón del compacto. Un doble click cuenta como uno solo: si no, al volver
    el segundo empezaría otro descanso y borraría cuánto te pasaste."""

    def mouseDoubleClickEvent(self, e):
        e.accept()


# ─────────────────────────────────────────────────────────────────────────────
# Ventana principal del cronómetro
# ─────────────────────────────────────────────────────────────────────────────

class StopwatchWindow(QWidget):
    def __init__(self, max_minutes: int, mute: bool = False, mode: str = "clock",
                 pos: "list | None" = None):
        super().__init__()
        self.max_sec = max_minutes * 60
        self.elapsed = 0             # segundos enteros en pantalla (puede pasar max_sec)
        self._base   = 0.0           # tiempo acumulado antes de la última pausa
        self._t0     = 0.0           # steady_now() de cuando arrancó o siguió
        self._ended  = False         # el aviso de fin ya se dio
        self.running = False
        self.pinned  = False
        self.mute    = mute
        self.mode    = mode if mode in ("clock", "compact") else "clock"
        self._dp     = None          # posición de drag
        self._dlg    = None          # diálogo de reconfigurar, si está abierto
        self._tray_blink_state = True
        self._act_icon  = None       # íconos ya puestos: rehacerlos en cada segundo
        self._play_icon = None       # llena la memoria de copias iguales

        # El branding se carga siempre — ambos modos lo usan (reloj: dentro del
        # círculo; compacto: detrás del tiempo).
        self._branding_pix = self._load_branding()
        self._setup_window()
        self._build_ui()
        self._build_timers()
        self._build_menu()
        self._build_tray()
        self._build_sounds()
        self._refresh()
        if pos:
            self.move(*pos)
            self._ensure_on_screen()
            if not self._digits_on_screen():    # la guardó el compacto, más bajo
                self._fit_on_screen(self.geometry().center())

    def _load_branding(self) -> "QPixmap | None":
        """Carga la imagen de branding si existe. Setea self._branding_opacity.
        El pixmap se devuelve tal cual (se estira a cuadrado al pintarse)."""
        pix = QPixmap()         # una imagen dañada no carga: se prueba la siguiente
        path, self._branding_opacity = find_branding(lambda p: pix.load(str(p)))
        return pix if path else None

    # ── Sonidos ──────────────────────────────────────────────────────────────

    def _build_sounds(self):
        """Carga los WAVs como QSoundEffect (latencia baja, sin codecs).
        Los WAVs están embebidos en el .exe — se leen desde bundled_path()."""
        self.sounds = []
        for fn in SOUND_FILES:
            path = bundled_path(fn)
            if not path.exists():
                continue
            eff = QSoundEffect(self)
            eff.setSource(QUrl.fromLocalFile(str(path)))
            eff.setVolume(SOUND_VOLUME)
            self.sounds.append(eff)
        # Timer para cortar el clip a los 5 segundos
        self._sound_cut = QTimer(self)
        self._sound_cut.setSingleShot(True)
        self._sound_cut.timeout.connect(self._stop_all_sounds)

    def _play_random_clip(self):
        if self.mute or not self.sounds:
            return
        self._stop_all_sounds()
        # Solo entre las que cargaron: una dañada dejaría el final sin música. Sin
        # parlantes al abrir ninguna figura cargada, y ahí se prueba con cualquiera.
        ready = [e for e in self.sounds if e.status() == QSoundEffect.Status.Ready]
        eff = random.choice(ready or self.sounds)
        # Si enchufaron o cambiaron los auriculares, que suene donde corresponde
        eff.setAudioDevice(QMediaDevices.defaultAudioOutput())
        eff.play()
        self._sound_cut.start(SOUND_DURATION)

    def _stop_all_sounds(self):
        self._sound_cut.stop()
        for eff in getattr(self, "sounds", []):
            eff.stop()

    # ── Setup de ventana ─────────────────────────────────────────────────────

    def _setup_window(self):
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.FramelessWindowHint  |
            Qt.WindowType.Tool                 # no aparece en la taskbar (sí el tray)
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Cronómetro")
        # Que los carteles de ayuda salgan aunque estés trabajando en otra ventana
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
        self.setMouseTracking(True)            # cursor de mano sobre el botón
        self._apply_mode_size()

    def _apply_mode_size(self):
        if self.mode == "compact":
            self.setMinimumSize(220, 130)
            self.resize(240, 140)
        else:
            self.setMinimumSize(200, 235)
            self.resize(260, 305)          # proporción ~ viewBox 400×470

    def _ensure_on_screen(self):
        """Si la ventana quedó fuera de todo monitor (se desconectó uno, cambió la
        resolución), la trae a la pantalla más cercana."""
        rect = QRect(self.pos(), self.size())
        if QGuiApplication.screenAt(rect.center()):
            return
        self._fit_on_screen(rect.center())

    def _fit_on_screen(self, near: QPoint):
        """Mete la ventana entera en la pantalla que está en `near` (o la más
        cercana), moviéndola lo menos posible."""
        screen = QGuiApplication.screenAt(near)
        area = screen.availableGeometry() if screen else min(
            (s.availableGeometry() for s in QGuiApplication.screens()),
            key=lambda a: (a.center() - near).manhattanLength())
        self.move(max(area.left(), min(self.x(), area.right() + 1 - self.width())),
                  max(area.top(), min(self.y(), area.bottom() + 1 - self.height())))

    def _digits_on_screen(self) -> bool:
        """True si los números se ven enteros. En compacto están en el centro, que
        ya lo cuida _ensure_on_screen."""
        if self.mode != "clock":
            return True
        scale, off_x, off_y = self._geometry()
        x, y, w, h = (v * scale for v in PLATE)
        plate = QRectF(off_x + x, off_y + y, w, h).toRect().translated(self.pos())
        return all(QGuiApplication.screenAt(corner)
                   for corner in (plate.topLeft(), plate.bottomRight()))

    # ── Construcción de UI ───────────────────────────────────────────────────

    def _build_ui(self):
        if self.mode == "compact":
            self._build_ui_compact()
        else:
            self._build_ui_clock()

    def _set_mode(self, mode: str):
        """Cambia entre reloj y compacto en el momento, sin reiniciar la app ni
        perder el descanso en curso."""
        if mode == self.mode:
            return
        parts = ([self.card] if self.mode == "compact" else
                 [self.time_lbl, self.sub_lbl, self.pin_btn, self.reset_btn])
        for w in parts:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        near = self.geometry().center()     # la pantalla donde está ahora
        self.mode = mode
        self.unsetCursor()
        self._build_ui()
        self._apply_mode_size()
        for w in self.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if w is not self.menu:
                w.show()
        if self.pinned:
            self.pin_btn.blockSignals(True)
            self.pin_btn.setChecked(True)
            self.pin_btn.blockSignals(False)
        self._layout_overlays()
        # El reloj es más alto que el compacto: contra un borde quedaría cortado
        self._fit_on_screen(near)
        self._refresh()

    def _icon_button(self, icon: str, tip: str, size: int, parent) -> QPushButton:
        """Botón chico con ícono. No toma el foco del teclado: si no, la barra
        espaciadora apretaría el primero (fijar) sin querer."""
        btn = QPushButton(parent)
        btn.setFixedSize(size, size)
        btn.setIcon(line_icon(icon, (214, 220, 230)))
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tip)
        btn.setAccessibleName(tip.split("\n")[0])
        return btn

    def _build_ui_clock(self):
        # El reloj se pinta en paintEvent (cara, logo, aguja y placa)
        self._face   = QSvgRenderer(self)
        self._needle = QSvgRenderer(self)

        # Readout MM:SS y, debajo, cuánto falta. Transparentes, sobre la placa
        self.time_lbl = QLabel("00:00", self)
        self.sub_lbl  = QLabel("", self)
        self.sub_lbl.setFont(QFont("Segoe UI", 10))
        for lbl in (self.time_lbl, self.sub_lbl):
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        # Pin flotando arriba a la izquierda del reloj
        self.pin_btn = self._icon_button(
            "pin",
            "Fijar el reloj (los clics lo atraviesan)\n"
            + UNPIN_TIP,
            26, self)
        self.pin_btn.setCheckable(True)
        # El pin no cambia de color al estar activo: solo el comportamiento
        # de la ventana cambia (opacidad + click-through). El estado "pinneado"
        # se nota porque toda la ventana baja a 40% de opacidad.
        self.pin_btn.toggled.connect(self._apply_pin)

        # Volver a cero: abajo a la derecha, solo en pausa (así no se toca sin querer)
        self.reset_btn = self._icon_button("reset", "Volver a cero", 26, self)
        self.reset_btn.clicked.connect(self._reset)
        for btn in (self.pin_btn, self.reset_btn):
            btn.setStyleSheet("""
                QPushButton {
                    background: rgba(28,33,44,0.88);
                    border: 1px solid rgba(255,255,255,0.16);
                    border-radius: 13px;
                }
                QPushButton:hover { background: rgb(62,72,92); }
            """)

    def _build_ui_compact(self):
        """UI minimalista: tarjeta digital con MM:SS grande y barra de progreso.
        Alternativa más pequeña al reloj analógico — útil para quien quiere
        ocupar menos pantalla."""
        self.card = BrandingCard(self)
        self.card.setObjectName("card")
        self.card.set_branding(self._branding_pix, self._branding_opacity)
        self.card.setGeometry(self.rect())

        v = QVBoxLayout(self.card)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(2)

        topbar = QHBoxLayout()
        topbar.setSpacing(4)

        self.pin_btn = self._icon_button(
            "pin",
            "Fijar la ventana (los clics la atraviesan)\n"
            + UNPIN_TIP,
            24, self.card)
        self.pin_btn.setCheckable(True)
        self.pin_btn.toggled.connect(self._apply_pin)
        topbar.addWidget(self.pin_btn)

        self.sub_lbl = QLabel("", self.card)
        self.sub_lbl.setFont(QFont("Segoe UI", 9))
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        topbar.addWidget(self.sub_lbl, 1)

        self.cfg_btn = self._icon_button("gear", "Reconfigurar", 24, self.card)
        self.cfg_btn.clicked.connect(self._reconfigure)
        topbar.addWidget(self.cfg_btn)

        min_btn = self._icon_button("min", "Minimizar a la bandeja", 24, self.card)
        min_btn.clicked.connect(self._minimize)
        topbar.addWidget(min_btn)

        v.addLayout(topbar)

        self.time_lbl = QLabel("00:00", self.card)
        self.time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        v.addWidget(self.time_lbl)

        self.prog = QLabel(self.card)
        self.prog.setObjectName("prog")
        self.prog.setFixedHeight(4)
        v.addWidget(self.prog)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(6)

        self.play_btn = PlayButton(self.card)
        self._play_icon = None
        self.play_btn.setFixedHeight(28)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._toggle)
        ctrl.addWidget(self.play_btn)

        self.reset_btn = self._icon_button("reset", "Volver a cero", 28, self.card)
        self.reset_btn.clicked.connect(self._reset)
        ctrl.addWidget(self.reset_btn)

        v.addLayout(ctrl)

    def _layout_overlays(self):
        """Reposiciona readout y botones sobre el reloj; en compacto la tarjeta
        ocupa toda la ventana."""
        if self.mode != "clock":
            self.card.setGeometry(self.rect())
            return
        # Centro del reloj en coords-widget (el SVG mantiene aspect ratio)
        scale, off_x, off_y = self._geometry()
        x, y, w, h = (v * scale for v in PLATE)
        self.time_lbl.setGeometry(int(off_x + x - w * 0.15), int(off_y + y),
                                  int(w * 1.3), int(h * 0.67))
        self.sub_lbl.setGeometry(int(off_x + x), int(off_y + y + h * 0.64),
                                 int(w), int(h * 0.34))
        # Pin pegado al borde sup-izq del reloj (espejo del botón sup-derecho) y
        # "volver a cero" abajo a la derecha. Coords SVG del centro de cada uno.
        for btn, sx, sy in ((self.pin_btn, 46.0, 96.0), (self.reset_btn, 354.0, 404.0)):
            btn.move(int(off_x + sx * scale - btn.width() / 2),
                     int(off_y + sy * scale - btn.height() / 2))
            btn.raise_()

    def _geometry(self) -> tuple:
        """(escala, margen x, margen y) para pasar de coords SVG a la ventana."""
        scale = min(self.width() / SVG_W, self.height() / SVG_H)
        return (scale, (self.width() - SVG_W * scale) / 2,
                (self.height() - SVG_H * scale) / 2)

    def resizeEvent(self, e):
        self._layout_overlays()
        super().resizeEvent(e)

    def paintEvent(self, _):
        """Pinta el reloj por capas: cara, avance, logo, aguja y placa.
        En modo compacto la UI son widgets normales: no hace falta paintEvent."""
        if self.mode != "clock":
            return
        scale, off_x, off_y = self._geometry()
        if scale <= 0:
            return
        bg, tx = self._state_colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(off_x, off_y, SVG_W * scale, SVG_H * scale)

        # 1) Cara (botón, esfera, marcas)
        self._face.render(p, area)

        # 2) Avance: el aro se va encendiendo desde las 12
        cx, cy, r = off_x + 200 * scale, off_y + 250 * scale, 175 * scale
        p.setPen(QPen(QColor(*tx), 8 * scale, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.FlatCap))
        p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r),
                  90 * 16, -round(360 * 16 * self._ratio()))

        # 3) Branding (si hay): ESTIRADO a cuadrado INSCRITO en el círculo (las 4
        #    puntas tocan el círculo pero no se recortan). IgnoreAspectRatio
        #    fuerza imágenes rectangulares a cuadrado. Va debajo de la aguja y de
        #    los dígitos, para que un logo muy opaco no los tape.
        if self._branding_pix is not None:
            target = int(2 * 171 * scale / math.sqrt(2))   # lado del cuadrado inscrito
            p.save()
            p.setOpacity(self._branding_opacity)
            p.drawPixmap(QRectF(cx - target / 2, cy - target / 2, target, target),
                         self._branding_pix, QRectF(self._branding_pix.rect()))
            p.restore()

        # 4) Aguja, sin pisar la placa de los dígitos
        x, y, w, h = PLATE
        plate = QPainterPath()
        plate.addRoundedRect(QRectF(off_x + x * scale, off_y + y * scale,
                                    w * scale, h * scale), 12 * scale, 12 * scale)
        rest = QPainterPath()
        rest.addRect(QRectF(self.rect()))
        p.save()
        p.setClipPath(rest.subtracted(plate))
        self._needle.render(p, area)
        p.restore()

        # 5) Con logo, la placa lo oscurece un poco: se sigue viendo y los
        #    dígitos se leen igual. Sin logo no hace falta pintarla.
        if self._branding_pix is not None:
            p.fillPath(plate, QColor(*bg, 150))
        p.end()

    # ── Timers ───────────────────────────────────────────────────────────────

    def _build_timers(self):
        self.tick_timer = QTimer(self)
        # Solo decide cada cuánto mirar la hora; el tiempo sale de steady_now()
        self.tick_timer.setInterval(200)
        self.tick_timer.timeout.connect(self._tick)

        self.beep_timer = QTimer(self)
        self.beep_timer.setInterval(2000)
        self.beep_timer.timeout.connect(self._do_beep)

        self.blink_timer = QTimer(self)
        self.blink_timer.setInterval(700)
        self.blink_timer.timeout.connect(self._blink_tray)

    # ── Tray icon ────────────────────────────────────────────────────────────

    def _build_menu(self):
        """Menú compartido por el tray y el click derecho sobre el reloj."""
        menu = self.menu = QMenu(self)

        def add(icon, text, slot):
            act = menu.addAction(line_icon(icon, TX_CALM), text)
            act.triggered.connect(lambda *_: slot())
            return act

        add("clock", "Mostrar reloj", self._restore)
        self.act_toggle = add("play", "Iniciar", self._toggle)
        self.act_reset  = add("reset", "Volver a cero", self._reset)
        add("gear", "Reconfigurar tiempo", self._reconfigure)
        add("min", "Minimizar a la bandeja", self._minimize)
        self.act_pin = add("pin", "Fijar ventana",
                           lambda: self.pin_btn.setChecked(not self.pinned))
        menu.addSeparator()
        add("quit", "Salir", QApplication.quit)

    def _build_tray(self):
        self._tray_key = None
        self._tray_icons = {}
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return

        self.tray = QSystemTrayIcon(make_tray_icon(TX_CALM, 0.0), self)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda r: self._restore()
            if r == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.messageClicked.connect(self._restore)
        self.tray.show()

    def contextMenuEvent(self, e):
        self.menu.popup(e.globalPos())

    # ── Lógica del cronómetro ─────────────────────────────────────────────────

    def _toggle(self):
        (self._stop if self.running else self._start)()

    def _start(self):
        if self._is_over():         # el anterior ya terminó: este es uno nuevo
            self._reset()
        self._t0 = steady_now()
        self.running = True
        self.tick_timer.start()
        self._sync_beep()
        self._refresh()

    def _stop(self):
        if self.running:
            self._base = self._current()
            self.elapsed = int(self._base)
        self.running = False
        self.tick_timer.stop()
        self.beep_timer.stop()
        self._stop_all_sounds()
        self._refresh()

    def _reset(self):
        """Vuelve a 00:00 y queda listo para el próximo descanso."""
        self._stop()
        self._base = 0.0
        self.elapsed = 0
        self._ended = False
        self._refresh()

    def _current(self) -> float:
        return self._base + (steady_now() - self._t0 if self.running else 0.0)

    def _reconfigure(self):
        """Reabre el diálogo para cambiar tiempo / mute / modo. El descanso en
        curso sigue contando mientras tanto, y si se cancela no cambia nada."""
        if self._dlg is not None:
            self._dlg.raise_()
            self._dlg.activateWindow()
            return
        self._dlg = SetupDialog(self.max_sec // 60, self.mute, self.mode,
                                in_progress=self.running or self.elapsed > 0,
                                over=self._is_over(), used=self._current,
                                running=self.running)
        accepted = self._dlg.exec() == QDialog.DialogCode.Accepted
        dlg, self._dlg = self._dlg, None
        dlg.deleteLater()
        if accepted:
            self.max_sec = dlg.max_minutes * 60
            self.mute    = dlg.mute
            self._ended  = self._ended and self.elapsed >= self.max_sec
            if self.mute:
                self._stop_all_sounds()
            self._set_mode(dlg.mode)
            if dlg.restart:
                self._reset()
                self._start()
            self._sync_beep()
            self._refresh()
        if accepted or self.isVisible():    # cancelar no la saca de la bandeja
            self._restore()

    def _tick(self):
        now = int(self._current())
        if now == self.elapsed:
            return
        self.elapsed = now
        if now >= self.max_sec and not self._ended:
            self._ended = True
            self._on_end()
        self._sync_beep()
        self._refresh()

    def _on_end(self):
        """Acciones al llegar al tiempo máximo: clip random + notificación. La
        cuenta sigue, para que se vea cuánto te pasaste."""
        self._play_random_clip()
        if not self.isVisible():    # minimizada: vuelve sola, sin robar el foco
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.showNormal()
            self._ensure_on_screen()    # puede que su monitor ya no esté
            self.raise_()
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self._notify("¡Tiempo agotado!", "Tu descanso llegó al límite.", 6000,
                     warning=True)

    def _notify(self, title: str, text: str, ms: int, warning: bool = False):
        """Cartel junto a la hora. Con todo silenciado sale sin el sonido de Windows."""
        if not self.tray:
            return
        if self.mute and platform.system() == "Windows":
            win_silent_message(title, text, warning)
            return
        icon = QSystemTrayIcon.MessageIcon
        self.tray.showMessage(title, text, icon.Warning if warning else icon.Information, ms)

    def _sync_beep(self):
        """Activa/desactiva el timer de beep según la zona actual."""
        in_zone = (
            self.running
            and not self.mute
            and self.elapsed >= self.max_sec - BEEP_LEAD_SEC
            and self.elapsed < self.max_sec
        )
        if in_zone and not self.beep_timer.isActive():
            self.beep_timer.start()
        elif not in_zone and self.beep_timer.isActive():
            self.beep_timer.stop()

    def _do_beep(self):
        """Emite un beep. Usa winsound en Windows para frecuencia específica, en
        otro hilo porque Beep() bloquea hasta que termina de sonar."""
        if platform.system() == "Windows":
            try:
                import winsound
                threading.Thread(target=winsound.Beep, args=(880, 180),
                                 daemon=True).start()
                return
            except Exception:
                pass
        QApplication.beep()

    # ── Colores ───────────────────────────────────────────────────────────────

    def _ratio(self) -> float:
        return min(self.elapsed / self.max_sec, 1.0) if self.max_sec else 0.0

    def _state_colors(self) -> tuple[tuple, tuple]:
        """Devuelve (bg, fg). Ambos transicionan; bg con tinte suave, fg notorio."""
        r = self._ratio()
        if r < P_YELLOW:
            bg, fg = BG_DARK, TX_CALM
        elif r < P_RED:
            t = (r - P_YELLOW) / (P_RED - P_YELLOW)
            bg = lerp_rgb(BG_DARK,  BG_AMBER, t)
            fg = lerp_rgb(TX_CALM,  TX_AMBER, t)
        else:
            t = (r - P_RED) / (1.0 - P_RED)
            bg = lerp_rgb(BG_AMBER, BG_RED, t)
            fg = lerp_rgb(TX_AMBER, TX_RED, t)
        return bg, fg

    # ── Render ────────────────────────────────────────────────────────────────

    def _is_over(self) -> bool:
        return self.elapsed >= self.max_sec

    def _texts(self) -> tuple:
        """(dígitos, línea chica, texto del botón) para el estado actual."""
        over = self.elapsed - self.max_sec
        if over >= 0:
            digits = f"+{fmt(over)}" if over else fmt(self.elapsed)
            sub = "te pasaste" if over else "se terminó"
            return digits, sub, "Ya volví" if self.running else "Empezar otro"
        digits = fmt(self.elapsed)
        if self.running:
            return digits, f"quedan {fmt(-over)}", "Pausar"
        if self.elapsed:
            return digits, "en pausa", "Seguir"
        return digits, f"de {self.max_sec // 60} min", "Iniciar"

    def _refresh(self):
        bg, tx = self._state_colors()
        digits, sub, action = self._texts()
        text = lerp_rgb(tx, WHITE, 0.25)     # un poco más claro que las marcas

        can_reset = not self.running and self.elapsed > 0
        self.reset_btn.setVisible(can_reset)
        self.act_reset.setEnabled(can_reset)
        self.act_toggle.setText(action)
        icon = "pause" if self.running else "play"
        if icon != self._act_icon:
            self._act_icon = icon
            self.act_toggle.setIcon(line_icon(icon, TX_CALM))
        self.act_pin.setText("Desfijar ventana" if self.pinned else "Fijar ventana")

        # Dígitos: el tamaño baja solo si no entran (+100:00 en adelante)
        if self.mode == "compact":
            size, room = 42, self.width() - 24
        else:
            size, room = 30, PLATE[2] * 1.1 * self._geometry()[0]
        font = QFont("Consolas", size, QFont.Weight.Bold)
        need = QFontMetrics(font).horizontalAdvance(digits)
        if need > room:
            font.setPointSizeF(size * room / need * 0.98)
        self.time_lbl.setFont(font)
        self.time_lbl.setText(digits)
        self.sub_lbl.setText(sub)

        if self.mode == "compact":
            self._refresh_compact(bg, tx, text, action, icon)
        else:
            self._refresh_clock(bg, tx, text)

        running_ok = self.running and not self._is_over()
        back = f"Volvés a las {return_time(self.max_sec - self.elapsed)}" if running_ok else ""
        self.setToolTip("\n".join(filter(None, (
            back, "Click derecho: más opciones" if self.mode == "clock" else ""))))
        self._sync_opacity()

        if self.tray:
            self.tray.setToolTip(f"Cronómetro — {digits}, {sub}" + (f"\n{back}" if back else ""))
            # Titila solo mientras corre escondida; de eso se encarga _blink_tray
            if self.running and not self.isVisible():
                if not self.blink_timer.isActive():
                    self.blink_timer.start()
            else:
                self.blink_timer.stop()
                self._paint_tray(tx)

    def _paint_tray(self, color: tuple):
        """Redibuja el ícono de la bandeja solo si cambió algo que se vea."""
        key = (color, round(self._ratio() * 60))
        if key != self._tray_key:
            self._tray_key = key
            if key not in self._tray_icons:
                if len(self._tray_icons) >= 2:      # al titilar alterna entre dos
                    self._tray_icons.clear()
                self._tray_icons[key] = make_tray_icon(color, self._ratio())
            self.tray.setIcon(self._tray_icons[key])

    def _refresh_clock(self, bg, tx, text):
        # Aguja: una vuelta completa = descanso completo
        deg = 360.0 * self._ratio()
        face = (FACE_SVG
                .replace("{BG}",  css_rgb(bg))
                .replace("{FG}",  css_rgb(tx))
                .replace("{RIM}", css_rgb(lerp_rgb(bg, tx, 0.38)))
                .replace("{BTN}", css_rgb(BTN_RUNNING if self.running else BTN_PAUSED))
                .replace("{GLYPH}", GLYPH_PAUSE if self.running else GLYPH_PLAY))
        needle = (NEEDLE_SVG
                  .replace("{NDL}", css_rgb(NEEDLE_BODY))
                  .replace("{DEG}", f"{deg:.2f}"))
        self._face.load(QByteArray(face.encode("utf-8")))
        self._needle.load(QByteArray(needle.encode("utf-8")))
        self.update()  # dispara paintEvent

        for lbl in (self.time_lbl, self.sub_lbl):
            set_style(lbl, f"color: {css_rgb(text)}; background: transparent;")

    def _refresh_compact(self, bg, tx, text, action, icon):
        self.play_btn.setText(f" {action}")
        if (icon, text) != self._play_icon:
            self._play_icon = (icon, text)
            self.play_btn.setIcon(line_icon(icon, text))

        tx_s = css_rgb(tx)
        r    = self._ratio()
        track = "rgba(255,255,255,0.10)"     # el tramo que falta, apenas visible
        if r <= 0:
            prog_style = f"background: {track}; border-radius: 2px;"
        elif r >= 1.0:
            prog_style = f"background: {tx_s}; border-radius: 2px;"
        else:
            p0 = min(r, 0.998)
            p1 = min(r + 0.002, 0.999)
            prog_style = (
                f"background: qlineargradient("
                f"x1:0,y1:0,x2:1,y2:0,"
                f"stop:0 {tx_s},"
                f"stop:{p0:.4f} {tx_s},"
                f"stop:{p1:.4f} {track},"
                f"stop:1 {track});"
                f"border-radius: 2px;"
            )
        # Fondo y branding del card se pintan en BrandingCard.paintEvent;
        # acá solo seteamos el color dinámico y el styling de los hijos.
        self.card.set_bg_color(bg)
        # La barra, que avanza cada segundo, lleva su propio estilo: así no se
        # redibuja toda la tarjeta con ella.
        set_style(self.card, f"""
            QLabel {{ color: {css_rgb(text)}; background: transparent; }}
            QPushButton {{
                color: {css_rgb(text)};
                background: rgba(0,0,0,0.18);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 7px;
            }}
            QPushButton:hover  {{ background: rgba(255,255,255,0.12); }}
            QPushButton:pressed{{ background: rgba(0,0,0,0.30); }}
        """)
        set_style(self.prog, f"#prog {{ {prog_style} }}")

    def _hit_button(self, pos) -> bool:
        """True si el click (coords-widget) cae sobre el botón del reloj."""
        scale, off_x, off_y = self._geometry()
        if self.mode != "clock" or scale <= 0:
            return False
        sx = (pos.x() - off_x) / scale          # widget → coords SVG
        sy = (pos.y() - off_y) / scale
        return (sx - BTN_CX) ** 2 + (sy - BTN_CY) ** 2 <= BTN_R ** 2

    def event(self, e: QEvent) -> bool:
        # El botón del reloj es parte del dibujo: su tooltip se muestra a mano
        if e.type() == QEvent.Type.ToolTip and self._hit_button(e.pos()):
            QToolTip.showText(e.globalPos(), self._texts()[2], self)
            return True
        return super().event(e)

    # ── Pin / Click-through ──────────────────────────────────────────────────

    def _sync_opacity(self):
        """Fijada va translúcida, salvo cuando el tiempo ya se pasó."""
        if not self.pinned:
            target = 1.0
        elif self.running and self._is_over():
            target = PIN_OPACITY_OVER
        else:
            target = PIN_OPACITY
        if abs(self.windowOpacity() - target) > 0.01:
            self.setWindowOpacity(target)

    def _apply_pin(self, checked: bool):
        self.pinned = checked
        self._refresh()

        # Sin bandeja no habría desde dónde desfijarla: solo baja la opacidad
        if self.tray is None:
            return

        if checked:
            # Intentar click-through según plataforma
            if platform.system() == "Windows":
                ok = win_click_through(self.winId(), True)
            else:
                # macOS / Linux: usar Qt flag (requiere re-show)
                ok = False

            if not ok:
                flags = self.windowFlags() | Qt.WindowType.WindowTransparentForInput
                self.setWindowFlags(flags)
                self.show()

            # Notificar cómo desfijar
            self._notify(
                "Ventana fijada",
                "Los clics la atraviesan. Para desfijarla: click derecho en el "
                "ícono junto a la hora → Desfijar ventana. Si no ves el ícono, "
                "tocá antes la flechita ^.", 5000)
        else:
            if platform.system() == "Windows":
                win_click_through(self.winId(), False)
            else:
                flags = self.windowFlags() & ~Qt.WindowType.WindowTransparentForInput
                self.setWindowFlags(flags)
                self.show()

    # ── Tray / Minimizar ─────────────────────────────────────────────────────

    def _blink_tray(self):
        """Alterna el ícono del tray entre el color actual y gris, indicando actividad."""
        if not self.tray:
            return
        self._tray_blink_state = not self._tray_blink_state
        self._paint_tray(self._state_colors()[1] if self._tray_blink_state else (95, 100, 112))

    def _minimize(self):
        """Esconde la ventana en la bandeja. (Minimizarla de verdad dejaba una
        barrita suelta abajo a la izquierda, porque no figura en la taskbar.)"""
        if not self.tray:
            self.showMinimized()
            return
        self.hide()
        self._refresh()             # el ícono empieza a titilar si está corriendo
        if self.running:
            self._notify("Cronómetro activo",
                         "El tiempo sigue corriendo. Click acá para volver.", 4000)

    def _restore(self):
        self.showNormal()
        self._ensure_on_screen()
        self.raise_()
        self.activateWindow()
        self._refresh()

    def changeEvent(self, e: QEvent):
        # Si la minimiza el sistema (no nuestro botón), va igual a la bandeja
        if (e.type() == QEvent.Type.WindowStateChange and self.isMinimized()
                and self.tray):
            QTimer.singleShot(0, self._minimize)
        super().changeEvent(e)

    # ── Drag ─────────────────────────────────────────────────────────────────

    def mousePressEvent(self, e):
        if self.pinned or e.button() != Qt.MouseButton.LeftButton:
            return
        # En modo reloj: click sobre el botón del reloj → play/pause; si no, drag.
        # En modo compacto: el play/pause es un QPushButton; acá solo drag.
        if self.mode == "clock" and self._hit_button(e.position().toPoint()):
            self._dp = None
            self._toggle()
        else:
            self._dp = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseDoubleClickEvent(self, e):
        """El segundo click de un doble click no vale en el botón del reloj: al
        volver, empezaría otro descanso y borraría cuánto te pasaste."""
        if not self._hit_button(e.position().toPoint()):
            super().mouseDoubleClickEvent(e)

    def mouseMoveEvent(self, e):
        if (self._dp is not None and not self.pinned
                and e.buttons() & Qt.MouseButton.LeftButton):
            self.move(e.globalPosition().toPoint() - self._dp)
        elif self._hit_button(e.position().toPoint()):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, e):
        if self._dp is not None:
            save_config(pos=[self.x(), self.y()])
        self._dp = None

    # ── Cierre ───────────────────────────────────────────────────────────────

    def closeEvent(self, e):
        """Cerrar (Alt+F4) termina la app: sin esto quedaba viva y sin ventana."""
        if self.tray:
            self.tray.hide()
        super().closeEvent(e)
        QApplication.quit()


# ─────────────────────────────────────────────────────────────────────────────
# Una sola instancia
# ─────────────────────────────────────────────────────────────────────────────

class SingleInstance(QLocalServer):
    """Abrir la app de nuevo trae la que ya está abierta, en vez de sumar un
    segundo reloj en cero."""

    def __init__(self):
        super().__init__()
        self.on_activate = lambda: None
        # Nombre propio de cada usuario: en un servidor compartido (Citrix,
        # Escritorio remoto) no hay que toparse con el cronómetro de otro.
        try:
            user = getpass.getuser()
        except Exception:
            user = ""
        ident = f"{user}|{Path.home()}".encode("utf-8", "replace")
        self._name = "cronometro-descanso-" + hashlib.sha256(ident).hexdigest()[:16]

    def acquire(self) -> bool:
        """False si ya hay una abierta (y le avisa que se muestre)."""
        sock = QLocalSocket()
        sock.connectToServer(self._name)
        if sock.waitForConnected(400):
            sock.disconnectFromServer()
            return False
        self.removeServer(self._name)       # resto de un cierre forzado
        self.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.newConnection.connect(self._hello)
        self.listen(self._name)
        return True

    def _hello(self):
        while self.hasPendingConnections():
            self.nextPendingConnection().deleteLater()
        self.on_activate()


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    app = QApplication(sys.argv)
    # No cerrar la app cuando se minimiza/oculta la ventana
    app.setQuitOnLastWindowClosed(False)
    apply_dark_theme(app)
    app.setWindowIcon(app_icon())

    instance = SingleInstance()
    if not instance.acquire():
        sys.exit(0)

    cfg = load_config()
    dlg = SetupDialog(cfg["max_minutes"], cfg["mute"], cfg["mode"])
    instance.on_activate = lambda: (dlg.raise_(), dlg.activateWindow())
    if dlg.exec() != QDialog.DialogCode.Accepted:
        sys.exit(0)

    win = StopwatchWindow(dlg.max_minutes, dlg.mute, dlg.mode, cfg["pos"])
    instance.on_activate = win._restore
    win.show()
    win._start()        # "Empezar" empieza: el descanso ya está corriendo
    sys.exit(app.exec())


if __name__ == "__main__":
    main()