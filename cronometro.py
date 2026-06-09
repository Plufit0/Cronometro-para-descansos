#!/usr/bin/env python3
"""
Cronómetro de descanso — Always On Top
Requiere: pip install PySide6
"""
import os
import re
import sys
import math
import json
import platform
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QDialog, QLineEdit,
    QSystemTrayIcon, QMenu, QCheckBox, QRadioButton, QButtonGroup,
    QSizePolicy, QMessageBox,
)
from PySide6.QtCore import Qt, QTimer, QEvent, QByteArray, QUrl
from PySide6.QtGui import (
    QFont, QIcon, QPixmap, QPainter, QColor, QAction, QPainterPath, QBrush,
)
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtSvg import QSvgRenderer
import random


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


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text())
    except Exception:
        return {"max_minutes": 30, "mute": False, "mode": "clock"}


def save_config(data: dict):
    try:
        CONFIG_PATH.write_text(json.dumps(data, indent=2))
    except Exception:
        pass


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


# ─────────────────────────────────────────────────────────────────────────────
# Reloj SVG (aplanado para QSvgRenderer — ver reloj.svg para la copia de referencia)
# ─────────────────────────────────────────────────────────────────────────────
#
# Tokens que se sustituyen en cada refresh:
#   {BG}  fill de la cara          {FG}  marcas / aguja / aro
#   {BTN} relleno del botón        {DEG} ángulo de la aguja (0 = arriba)
#
# La carcasa (esfera + marcas + botón) está rotada 45° para que el botón quede
# arriba a la derecha. La aguja va aparte y gira sola según el tiempo.

CLOCK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 470" fill="none">
  <!-- Botón PRIMERO: queda detrás de la esfera. El vástago entra al reloj y
       solo asoma la tapa por fuera. Rotado 45° para caer arriba a la derecha. -->
  <g id="boton" transform="rotate(45 200 250)">
    <rect x="186" y="40"  width="28" height="90"
          fill="{BTN}" stroke="#1c2029" stroke-width="2"/>
    <rect x="178" y="18"  width="44" height="28" rx="10"
          fill="{BTN}" stroke="#1c2029" stroke-width="2"/>
  </g>
  <!-- Esfera: tapa la base del vástago, dejando solo la tapa visible -->
  <circle cx="200" cy="250" r="175" fill="{BG}" stroke="{FG}" stroke-width="8"/>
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
  <!-- Aguja: rota sola por tiempo. Color {NDL} fijo, no transiciona como el timer -->
  <g id="aguja" transform="rotate({DEG} 200 250)">
    <polygon points="200,90 205,296 201.5,300 198.5,300 195,296" fill="{NDL}"/>
    <polygon points="200,90 203,168 197,168" fill="#e0613c"/>
    <circle cx="200" cy="250" r="11" fill="#20242e" stroke="{NDL}" stroke-width="2"/>
    <circle cx="200" cy="250" r="3.5" fill="{NDL}"/>
  </g>
</svg>"""

# Branding: imagen opcional como watermark DENTRO de la esfera del reloj.
# El nombre del archivo codifica la opacidad: branding_NN.jpg (NN = 0-100).
# Ejemplos:  branding_25.jpg  → 25%
#            branding_60.png  → 60%
#            branding.jpg     → 35% (default si no hay número)
# Si no hay archivo, no se dibuja nada (cara oscura sólida).
BRANDING_DEFAULT_OPACITY = 0.35
BRANDING_RE = re.compile(r"^branding(?:_(\d{1,3}))?\.(?:jpg|jpeg|png)$", re.IGNORECASE)


def find_branding() -> "tuple[Path | None, float]":
    """Busca branding*.jpg|png embebido en el .exe (o en la carpeta del script
    en desarrollo). Devuelve (path, opacidad 0-1)."""
    folder = bundled_path("")
    if not folder.exists():
        return None, BRANDING_DEFAULT_OPACITY
    for entry in sorted(folder.iterdir()):
        if not entry.is_file():
            continue
        m = BRANDING_RE.match(entry.name)
        if not m:
            continue
        if m.group(1) is None:
            return entry, BRANDING_DEFAULT_OPACITY
        n = max(0, min(100, int(m.group(1))))
        return entry, n / 100.0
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

def make_dot_icon(rgb: tuple, size: int = 64) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(*rgb))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(4, 4, size - 8, size - 8)
    p.end()
    return QIcon(pix)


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


# ─────────────────────────────────────────────────────────────────────────────
# Diálogo inicial
# ─────────────────────────────────────────────────────────────────────────────

class SetupDialog(QDialog):
    def __init__(self, last_val: int = 30, mute: bool = False, mode: str = "clock"):
        super().__init__()
        self.max_minutes = last_val
        self.mute = mute
        self.mode = mode
        self.setWindowTitle("Cronómetro de descanso")
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setFixedWidth(300)
        self._build(last_val)

    def _build(self, val: int):
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(24, 24, 24, 24)

        title = QLabel("⏱ Cronómetro de descanso")
        title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)

        lbl = QLabel("¿Cuántos minutos dura tu descanso?")
        lbl.setFont(QFont("Segoe UI", 10))
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        self.inp = QLineEdit(str(val))
        self.inp.setFont(QFont("Consolas", 32, QFont.Weight.Bold))
        self.inp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inp.setMaxLength(3)
        self.inp.returnPressed.connect(self._ok)
        lay.addWidget(self.inp)

        self.err = QLabel("")
        self.err.setStyleSheet("color: #E53935; font-size: 10px;")
        self.err.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.err)

        # Modo de visualización (radio buttons)
        mode_box = QHBoxLayout()
        mode_box.setSpacing(16)
        self.mode_clock   = QRadioButton("🕓 Reloj")
        self.mode_compact = QRadioButton("⏱ Compacto")
        grp = QButtonGroup(self)
        grp.addButton(self.mode_clock)
        grp.addButton(self.mode_compact)
        (self.mode_compact if self.mode == "compact" else self.mode_clock).setChecked(True)
        mode_box.addStretch()
        mode_box.addWidget(self.mode_clock)
        mode_box.addWidget(self.mode_compact)
        mode_box.addStretch()
        lay.addLayout(mode_box)

        btn = QPushButton("▶  Empezar")
        btn.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        btn.setFixedHeight(40)
        btn.setDefault(True)
        btn.clicked.connect(self._ok)
        lay.addWidget(btn)

        self.mute_chk = QCheckBox("Silenciar sonido al finalizar")
        self.mute_chk.setChecked(self.mute)
        lay.addWidget(self.mute_chk, alignment=Qt.AlignmentFlag.AlignCenter)

    def _ok(self):
        try:
            val = int(self.inp.text().strip())
            if not (1 <= val <= 240):
                raise ValueError
            self.max_minutes = val
            self.mute = self.mute_chk.isChecked()
            self.mode = "compact" if self.mode_compact.isChecked() else "clock"
            save_config({"max_minutes": val, "mute": self.mute, "mode": self.mode})
            self.accept()
        except ValueError:
            self.err.setText("Ingresá un número entre 1 y 240")
            self.inp.selectAll()
            self.inp.setFocus()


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
        self._branding_opacity = 0.35
        self._radius = 14

    def set_bg_color(self, rgb_tuple):
        self._bg_color = QColor(*rgb_tuple)
        self.update()

    def set_branding(self, pix: QPixmap, opacity: float):
        self._branding_pix = pix if pix and not pix.isNull() else None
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
            scaled = self._branding_pix.scaled(
                side, side,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width()  - side) // 2
            y = (self.height() - side) // 2
            p.drawPixmap(x, y, scaled)
        p.end()


# ─────────────────────────────────────────────────────────────────────────────
# Ventana principal del cronómetro
# ─────────────────────────────────────────────────────────────────────────────

class StopwatchWindow(QWidget):
    def __init__(self, max_minutes: int, mute: bool = False, mode: str = "clock"):
        super().__init__()
        self.max_sec = max_minutes * 60
        self.elapsed = 0
        self.running = False
        self.pinned  = False
        self.mute    = mute
        self.mode    = mode if mode in ("clock", "compact") else "clock"
        self._dp     = None          # posición de drag
        self._tray_blink_state = True

        # El branding se carga siempre — ambos modos lo usan (reloj: dentro del
        # círculo; compacto: detrás del tiempo).
        self._branding_pix = self._load_branding()
        self._setup_window()
        self._build_ui()
        self._build_timers()
        self._build_tray()
        self._build_sounds()
        self._refresh()

    def _load_branding(self) -> "QPixmap | None":
        """Carga la imagen de branding si existe. Setea self._branding_opacity.
        El pixmap se devuelve tal cual (se estira a cuadrado al pintarse)."""
        path, opacity = find_branding()
        self._branding_opacity = opacity
        if path is None:
            return None
        pix = QPixmap(str(path))
        return pix if not pix.isNull() else None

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
        eff = random.choice(self.sounds)
        eff.play()
        self._sound_cut.start(SOUND_DURATION)

    def _stop_all_sounds(self):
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
        if self.mode == "compact":
            self.setMinimumSize(220, 130)
            self.resize(240, 140)
        else:
            self.setMinimumSize(200, 235)
            self.resize(260, 305)          # proporción ~ viewBox 400×470
        self.setWindowTitle("Cronómetro")

    # ── Construcción de UI ───────────────────────────────────────────────────

    def _build_ui(self):
        if self.mode == "compact":
            self._build_ui_compact()
        else:
            self._build_ui_clock()

    def _build_ui_clock(self):
        # El reloj se pinta en paintEvent (SVG + branding pixmap superpuestos)
        self._renderer = QSvgRenderer(self)

        # Readout MM:SS centrado, transparente, por encima del reloj
        self.time_lbl = QLabel("00:00", self)
        self.time_lbl.setFont(QFont("Consolas", 30, QFont.Weight.Bold))
        self.time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.time_lbl.setStyleSheet("background: transparent;")

        # Pin flotando arriba a la izquierda del reloj
        self.pin_btn = QPushButton("📌", self)
        self.pin_btn.setFixedSize(26, 26)
        self.pin_btn.setCheckable(True)
        self.pin_btn.setToolTip(
            "Fijar el reloj (click-through)\n"
            "Para desfijar → click derecho sobre el reloj o en el tray"
        )
        # El pin no cambia de color al estar activo: solo el comportamiento
        # de la ventana cambia (opacidad + click-through). El estado "pinneado"
        # se nota porque toda la ventana baja a 40% de opacidad.
        self.pin_btn.setStyleSheet("""
            QPushButton {
                background: rgba(0,0,0,0.35);
                border: 1px solid rgba(255,255,255,0.12);
                border-radius: 13px;
            }
            QPushButton:hover { background: rgba(255,255,255,0.15); }
        """)
        self.pin_btn.toggled.connect(self._apply_pin)

    def _build_ui_compact(self):
        """UI minimalista: tarjeta digital con MM:SS grande y barra de progreso.
        Alternativa más pequeña al reloj analógico — útil para quien quiere
        ocupar menos pantalla."""
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.card = BrandingCard()
        self.card.setObjectName("card")
        self.card.set_branding(self._branding_pix, self._branding_opacity)
        root.addWidget(self.card)

        v = QVBoxLayout(self.card)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(2)

        topbar = QHBoxLayout()
        topbar.setSpacing(4)

        self.pin_btn = QPushButton("📌", self.card)
        self.pin_btn.setFixedSize(24, 24)
        self.pin_btn.setCheckable(True)
        self.pin_btn.setToolTip(
            "Fijar la ventana (click-through)\n"
            "Para desfijar → click derecho sobre la ventana o en el tray"
        )
        self.pin_btn.toggled.connect(self._apply_pin)
        topbar.addWidget(self.pin_btn)

        topbar.addStretch()

        self.cfg_btn = QPushButton("⚙", self.card)
        self.cfg_btn.setFixedSize(24, 24)
        self.cfg_btn.setToolTip("Reconfigurar")
        self.cfg_btn.clicked.connect(self._reconfigure)
        topbar.addWidget(self.cfg_btn)

        min_btn = QPushButton("–", self.card)
        min_btn.setFixedSize(24, 24)
        min_btn.setToolTip("Minimizar al tray")
        min_btn.clicked.connect(self.showMinimized)
        topbar.addWidget(min_btn)

        v.addLayout(topbar)

        self.time_lbl = QLabel("00:00", self.card)
        self.time_lbl.setFont(QFont("Consolas", 42, QFont.Weight.Bold))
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

        self.play_btn = QPushButton("▶  Iniciar", self.card)
        self.play_btn.setFixedHeight(28)
        self.play_btn.clicked.connect(self._toggle)
        ctrl.addWidget(self.play_btn)

        v.addLayout(ctrl)

    def _layout_overlays(self):
        """Reposiciona readout y pin sobre el reloj (solo en modo reloj)."""
        if self.mode != "clock":
            return
        # Centro del reloj en coords-widget (el SVG mantiene aspect ratio)
        scale = min(self.width() / SVG_W, self.height() / SVG_H)
        off_x = (self.width()  - SVG_W * scale) / 2
        off_y = (self.height() - SVG_H * scale) / 2
        cx = off_x + 200 * scale
        cy = off_y + 250 * scale
        self.time_lbl.adjustSize()
        self.time_lbl.move(int(cx - self.time_lbl.width() / 2),
                           int(cy - self.time_lbl.height() / 2))
        self.time_lbl.raise_()
        # Pin pegado al borde sup-izq del reloj (espejo del botón sup-derecho).
        # Coords SVG ≈ (46, 96), centrado en ese punto.
        pin_sx, pin_sy = 46.0, 96.0
        pw, ph = self.pin_btn.width(), self.pin_btn.height()
        self.pin_btn.move(int(off_x + pin_sx * scale - pw / 2),
                          int(off_y + pin_sy * scale - ph / 2))
        self.pin_btn.raise_()

    def resizeEvent(self, e):
        self._layout_overlays()
        super().resizeEvent(e)

    def paintEvent(self, _):
        """Pinta el SVG y, encima, el branding clippeado al círculo (translúcido).
        En modo compacto la UI son widgets normales: no hace falta paintEvent."""
        if self.mode != "clock":
            return
        scale = min(self.width() / SVG_W, self.height() / SVG_H)
        if scale <= 0:
            return
        off_x = (self.width()  - SVG_W * scale) / 2
        off_y = (self.height() - SVG_H * scale) / 2
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 1) Reloj completo (SVG)
        self._renderer.render(p, self.rect())

        # 2) Branding (si hay) ENCIMA: ESTIRADO a cuadrado INSCRITO en el
        #    círculo (las 4 puntas tocan el círculo pero no se recortan).
        #    IgnoreAspectRatio fuerza imágenes rectangulares a cuadrado.
        if self._branding_pix is not None:
            cx = off_x + 200 * scale
            cy = off_y + 250 * scale
            r  = 171 * scale
            target = int(2 * r / math.sqrt(2))   # lado del cuadrado inscrito
            p.save()
            p.setOpacity(self._branding_opacity)
            scaled = self._branding_pix.scaled(
                target, target,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(int(cx - target / 2),
                         int(cy - target / 2), scaled)
            p.restore()
        p.end()

    # ── Timers ───────────────────────────────────────────────────────────────

    def _build_timers(self):
        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(1000)
        self.tick_timer.timeout.connect(self._tick)

        self.beep_timer = QTimer(self)
        self.beep_timer.setInterval(2000)
        self.beep_timer.timeout.connect(self._do_beep)

        self.blink_timer = QTimer(self)
        self.blink_timer.setInterval(700)
        self.blink_timer.timeout.connect(self._blink_tray)

    # ── Tray icon ────────────────────────────────────────────────────────────

    def _build_menu(self) -> QMenu:
        """Menú compartido por el tray y el click derecho sobre el reloj."""
        menu = QMenu(self)
        menu.addAction("⏱  Mostrar reloj").triggered.connect(self._restore)
        menu.addAction("⚙  Reconfigurar tiempo").triggered.connect(self._reconfigure)
        menu.addAction("–  Minimizar al tray").triggered.connect(self.showMinimized)
        menu.addAction("📌  Desfijar ventana").triggered.connect(
            lambda: self.pin_btn.setChecked(False)
        )
        menu.addSeparator()
        menu.addAction("✕  Salir").triggered.connect(QApplication.quit)
        return menu

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return

        self.tray = QSystemTrayIcon(make_dot_icon(BG_DARK), self)
        self.tray.setToolTip("Cronómetro — 00:00")
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(
            lambda r: self._restore()
            if r == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.show()

    def contextMenuEvent(self, e):
        self._build_menu().exec(e.globalPos())

    # ── Lógica del cronómetro ─────────────────────────────────────────────────

    def _toggle(self):
        (self._stop if self.running else self._start)()

    def _start(self):
        self.running = True
        self.tick_timer.start()
        self._sync_beep()
        self._refresh()

    def _stop(self):
        self.running = False
        self.tick_timer.stop()
        self.beep_timer.stop()
        self._refresh()

    def _reconfigure(self):
        """Reabre el diálogo para cambiar tiempo / mute / modo.
        Si cambia el modo, la app se reinicia (la UI se construye en __init__)."""
        self._stop()
        self.blink_timer.stop()
        dlg = SetupDialog(self.max_sec // 60, self.mute, self.mode)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            mode_changed = dlg.mode != self.mode
            if mode_changed:
                # Reiniciar la app con los mismos argumentos. Funciona en .py
                # y en .exe de PyInstaller (sys.executable apunta al exe).
                if self.tray:
                    self.tray.hide()
                try:
                    os.execv(sys.executable, [sys.executable] + sys.argv)
                except Exception:
                    QMessageBox.information(
                        self, "Cambio de modo",
                        "Cerrá y reabrí la app para aplicar el cambio de modo."
                    )
                    QApplication.quit()
                return
            self.max_sec = dlg.max_minutes * 60
            self.mute    = dlg.mute
            self.elapsed = 0
            self._refresh()
        self._restore()

    def _tick(self):
        self.elapsed = min(self.elapsed + 1, self.max_sec)
        if self.elapsed >= self.max_sec:
            self._stop()
            self._on_end()
        self._sync_beep()
        self._refresh()

    def _on_end(self):
        """Acciones al llegar al tiempo máximo: clip random + notificación."""
        self._play_random_clip()
        if self.tray:
            self.tray.showMessage(
                "⏱ ¡Tiempo agotado!",
                "Tu descanso llegó al límite.",
                QSystemTrayIcon.MessageIcon.Warning,
                6000,
            )

    def _sync_beep(self):
        """Activa/desactiva el timer de beep según la zona actual."""
        in_zone = (
            self.running
            and self.elapsed >= self.max_sec - BEEP_LEAD_SEC
            and self.elapsed < self.max_sec
        )
        if in_zone and not self.beep_timer.isActive():
            self.beep_timer.start()
        elif not in_zone and self.beep_timer.isActive():
            self.beep_timer.stop()

    def _do_beep(self):
        """Emite un beep. Usa winsound en Windows para frecuencia específica."""
        if platform.system() == "Windows":
            try:
                import winsound
                winsound.Beep(880, 180)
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

    def _refresh(self):
        m, s = divmod(self.elapsed, 60)
        bg, tx = self._state_colors()

        if self.mode == "compact":
            self._refresh_compact(m, s, bg, tx)
        else:
            self._refresh_clock(m, s, bg, tx)

        # Actualizar tray solo si no está en animación de blink
        if self.tray and not self.blink_timer.isActive():
            self.tray.setIcon(make_dot_icon(bg))
            self.tray.setToolTip(f"Cronómetro — {m:02d}:{s:02d}")

    def _refresh_clock(self, m, s, bg, tx):
        # Aguja: una vuelta completa = descanso completo
        deg = 360.0 * self._ratio()
        btn = BTN_RUNNING if self.running else BTN_PAUSED

        svg = (CLOCK_SVG
               .replace("{BG}",  css_rgb(bg))
               .replace("{FG}",  css_rgb(tx))
               .replace("{NDL}", css_rgb(NEEDLE_BODY))
               .replace("{BTN}", css_rgb(btn))
               .replace("{DEG}", f"{deg:.2f}"))
        self._renderer.load(QByteArray(svg.encode("utf-8")))
        self.update()  # dispara paintEvent

        self.time_lbl.setText(f"{m:02d}:{s:02d}")
        self.time_lbl.setStyleSheet(f"color: {css_rgb(tx)}; background: transparent;")
        self._layout_overlays()

    def _refresh_compact(self, m, s, bg, tx):
        self.time_lbl.setText(f"{m:02d}:{s:02d}")
        self.play_btn.setText("⏸  Pausar" if self.running else "▶  Iniciar")

        bg_s = css_rgb(bg)
        tx_s = css_rgb(tx)
        r    = self._ratio()
        if r <= 0:
            prog_style = "background: transparent;"
        elif r >= 1.0:
            prog_style = f"background: {tx_s}; border-radius: 2px;"
        else:
            p0 = r
            p1 = min(r + 0.002, 0.999)
            prog_style = (
                f"background: qlineargradient("
                f"x1:0,y1:0,x2:1,y2:0,"
                f"stop:0 {tx_s},"
                f"stop:{p0:.4f} {tx_s},"
                f"stop:{p1:.4f} transparent,"
                f"stop:1 transparent);"
                f"border-radius: 2px;"
            )
        # Fondo y branding del card se pintan en BrandingCard.paintEvent;
        # acá solo seteamos el color dinámico y el styling de los hijos.
        self.card.set_bg_color(bg)
        self.card.setStyleSheet(f"""
            QLabel {{ color: {tx_s}; background: transparent; }}
            QPushButton {{
                color: {tx_s};
                background: rgba(0,0,0,0.18);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 7px;
            }}
            QPushButton:hover  {{ background: rgba(255,255,255,0.12); }}
            QPushButton:pressed{{ background: rgba(0,0,0,0.30); }}
            #prog {{ {prog_style} }}
        """)

    def _hit_button(self, pos) -> bool:
        """True si el click (coords-widget) cae sobre el botón del reloj."""
        scale = min(self.width() / SVG_W, self.height() / SVG_H)
        if scale <= 0:
            return False
        off_x = (self.width()  - SVG_W * scale) / 2
        off_y = (self.height() - SVG_H * scale) / 2
        sx = (pos.x() - off_x) / scale          # widget → coords SVG
        sy = (pos.y() - off_y) / scale
        return (sx - BTN_CX) ** 2 + (sy - BTN_CY) ** 2 <= BTN_R ** 2

    # ── Pin / Click-through ──────────────────────────────────────────────────

    def _apply_pin(self, checked: bool):
        self.pinned = checked

        if checked:
            self.setWindowOpacity(0.40)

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
            if self.tray:
                self.tray.showMessage(
                    "📌 Ventana fijada",
                    "Click-through activo.\n"
                    "Para desfijar: click derecho en el ícono del tray → Desfijar ventana.",
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
        else:
            self.setWindowOpacity(1.0)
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
        bg, _ = self._state_colors()
        self.tray.setIcon(
            make_dot_icon(bg if self._tray_blink_state else (55, 55, 60))
        )

    def _restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.blink_timer.stop()
        if self.tray:
            bg, _ = self._state_colors()
            self.tray.setIcon(make_dot_icon(bg))

    def changeEvent(self, e: QEvent):
        if e.type() == QEvent.Type.WindowStateChange:
            if self.isMinimized():
                if self.running and self.tray:
                    self.blink_timer.start()
                    self.tray.showMessage(
                        "⏱ Cronómetro activo",
                        "El tiempo sigue corriendo. Click aquí para volver.",
                        QSystemTrayIcon.MessageIcon.Information,
                        4000,
                    )
            else:
                self.blink_timer.stop()
                if self.tray:
                    bg, _ = self._state_colors()
                    self.tray.setIcon(make_dot_icon(bg))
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

    def mouseMoveEvent(self, e):
        if self._dp and not self.pinned and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._dp)

    def mouseReleaseEvent(self, e):
        self._dp = None

    # ── Cierre ───────────────────────────────────────────────────────────────

    def closeEvent(self, e):
        if self.tray:
            self.tray.hide()
        super().closeEvent(e)


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    app = QApplication(sys.argv)
    # No cerrar la app cuando se minimiza/oculta la ventana
    app.setQuitOnLastWindowClosed(False)

    cfg = load_config()
    dlg = SetupDialog(
        cfg.get("max_minutes", 30),
        cfg.get("mute", False),
        cfg.get("mode", "clock"),
    )
    if dlg.exec() != QDialog.DialogCode.Accepted:
        sys.exit(0)

    win = StopwatchWindow(dlg.max_minutes, dlg.mute, dlg.mode)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()