"""Usa el .exe compilado como lo haría una persona, con teclado y mouse (Windows).

    python tests/usar_exe.py dist/Cronometro.exe CARPETA_DE_CAPTURAS

Hace un descanso real de 1 minuto con una carpeta de usuario temporal.
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

exe, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
u32 = ctypes.windll.user32
TOPMOST, CLICK_THROUGH = 0x8, 0x20
ENTER, TAB, RIGHT, DOWN = 0x0D, 0x09, 0x27, 0x28
DIALOG, CLOCK = "Cronómetro de descanso", "Cronómetro"


def windows(title):
    """Ventanas visibles con ese título exacto."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        buf = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(hwnd, buf, 200)
        if buf.value == title and u32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    u32.EnumWindows(each, 0)
    return found


def wait_for(what, check, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if result := check():
            print("ok ", what, flush=True)
            return result
        time.sleep(0.2)
    shot("fallo")
    sys.exit(f"FALLO: {what}")


def shot(name):
    ImageGrab.grab().save(out / f"{name}.png")


def key(*codes):
    for code in codes:
        u32.keybd_event(code, 0, 0, 0)
        u32.keybd_event(code, 0, 2, 0)
        time.sleep(0.25)


def click(hwnd, x, y, right=False):
    """Click en (x, y) contados desde la esquina de la ventana."""
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    u32.SetCursorPos(r.left + x, r.top + y)
    time.sleep(0.2)
    down, up = (0x8, 0x10) if right else (0x2, 0x4)
    u32.mouse_event(down, 0, 0, 0, 0)
    u32.mouse_event(up, 0, 0, 0, 0)
    time.sleep(0.5)


def style(hwnd):
    return u32.GetWindowLongW(hwnd, -20)


def launch():
    return subprocess.Popen([str(exe)], env=env)


home = Path(tempfile.mkdtemp())
env = {**os.environ, "USERPROFILE": str(home)}
config = home / ".cronometro_descanso.json"
# Archivo tal cual lo dejaba la versión anterior
config.write_text('{\n  "max_minutes": 1,\n  "mute": false,\n  "mode": "clock"\n}')

app = launch()
wait_for("abre el diálogo", lambda: windows(DIALOG), 90)
time.sleep(1)
shot("1_dialogo")
key(ENTER)
start = time.time()
clock = wait_for("Enter arranca el reloj", lambda: windows(CLOCK))[0]
assert style(clock) & TOPMOST, "no quedó siempre visible"
time.sleep(3)
shot("2_reloj")

second = launch()
wait_for("la segunda se cierra sola", lambda: second.poll() is not None)
assert len(windows(CLOCK)) == 1, "quedaron dos relojes"

click(clock, 30, 62)                                # botón de fijar
wait_for("fijada: los clics la atraviesan", lambda: style(clock) & CLICK_THROUGH, 5)
shot("3_fijada")
time.sleep(max(0, start + 64 - time.time()))
shot("4_pasado")                                    # minuto real cumplido
assert app.poll() is None and windows(CLOCK), "se cayó al terminar"
app.kill()
subprocess.run(["taskkill", "/f", "/im", exe.name], capture_output=True)
wait_for("se cierra a la fuerza", lambda: not windows(CLOCK), 10)

app = launch()                                      # abre bien tras un cierre forzado
wait_for("vuelve a abrir", lambda: windows(DIALOG), 90)
time.sleep(1)
key(ENTER)
start = time.time()
clock = wait_for("arranca otra vez", lambda: windows(CLOCK))[0]
time.sleep(1)
click(clock, 130, 160, right=True)
shot("5_menu")
key(DOWN, DOWN, DOWN, ENTER)    # Reconfigurar tiempo ("Volver a cero" se saltea: corre)
wait_for("abre reconfigurar", lambda: windows(DIALOG), 10)
time.sleep(0.5)
shot("6_reconfigurar")
key(TAB, RIGHT, ENTER)                              # Compacto, Aplicar sin cortar
wait_for("se cierra el diálogo", lambda: not windows(DIALOG), 10)
time.sleep(1.5)
shot("7_compacto")
saved = json.loads(config.read_text())
assert (saved["mode"], saved["max_minutes"]) == ("compact", 1), saved
compact = wait_for("cambió de vista en el momento", lambda: windows(CLOCK), 10)[0]
r = wintypes.RECT()
u32.GetWindowRect(compact, ctypes.byref(r))
assert r.right - r.left < 260, "la ventana no se achicó"
time.sleep(max(0, start + 64 - time.time()))
shot("8_pasado_sin_cortar")     # la cuenta siguió: a los 64 s ya se pasó (+00:0N)

u32.PostMessageW(compact, 0x10, 0, 0)               # WM_CLOSE, lo mismo que Alt+F4
wait_for("al cerrar termina el proceso", lambda: app.poll() is not None, 20)
print("Todo bien")
