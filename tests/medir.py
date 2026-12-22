"""Mide cuánto gasta el cronómetro (Windows). No es una prueba: informa números.

    python tests/medir.py CARPETA_DEL_PROGRAMA            procesador, redibujos, memoria y hora
    python tests/medir.py --exe dist/Cronometro.exe       cuánto tarda en abrir el .exe

Sirve con versiones anteriores, para comparar antes y después en la misma máquina.
No suena y no toca la configuración guardada.
"""
import collections
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

sys.dont_write_bytecode = True
k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
k32.GetCurrentProcess.restype = wintypes.HANDLE
k32.GetTickCount64.restype = ctypes.c_uint64
ME = wintypes.HANDLE(k32.GetCurrentProcess())


def say(name, value):
    print(f"MEDIDA | {name} | {value}", flush=True)


# ── Apertura del .exe ────────────────────────────────────────────────────────

def measure_exe(exe: Path, times=8):
    home = tempfile.mkdtemp()
    env = {**os.environ, "USERPROFILE": home}
    took = []
    for _ in range(times):
        t = time.perf_counter()
        app = subprocess.Popen([str(exe)], env=env)
        while not u32.FindWindowW(None, "Cronómetro de descanso"):
            time.sleep(0.01)
            if time.perf_counter() - t > 120:
                sys.exit("no abrió")
        took.append(time.perf_counter() - t)
        time.sleep(1)
        subprocess.run(["taskkill", "/f", "/t", "/im", exe.name], capture_output=True)
        app.wait()
        time.sleep(1.5)
    say("exe: tamaño (MB)", round(exe.stat().st_size / 1e6, 1))
    say("exe: primera apertura (s)", round(took[0], 2))
    say("exe: siguientes, mediana (s)", round(sorted(took[1:])[(times - 1) // 2], 2))


if sys.argv[1] == "--exe":
    measure_exe(Path(sys.argv[2]).resolve())
    sys.exit()


# ── Programa en marcha ───────────────────────────────────────────────────────

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
t = time.perf_counter()
import cronometro as c                                      # noqa: E402
say("cargar el programa (s)", round(time.perf_counter() - t, 2))
from PySide6.QtCore import QEvent, QEventLoop, QObject, QTimer    # noqa: E402
from PySide6.QtWidgets import QApplication                  # noqa: E402

c.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.json"
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
c.apply_dark_theme(app)


def cycles():
    n = ctypes.c_uint64()
    k32.QueryProcessCycleTime(ME, ctypes.byref(n))
    return n.value


def calibrate():
    """Ciclos por segundo de un núcleo ocupado del todo."""
    t, n = time.perf_counter(), cycles()
    while time.perf_counter() - t < 1:
        pass
    return (cycles() - n) / (time.perf_counter() - t)


class Memory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d",
                                       "pagefile", "peak_pagefile", "private")]


def memory():
    m = Memory()
    m.cb = ctypes.sizeof(m)
    k32.K32GetProcessMemoryInfo(ME, ctypes.byref(m), m.cb)
    return (round(m.private / 2**20, 1), u32.GetGuiResources(ME, 0), u32.GetGuiResources(ME, 1))


def spin(seconds):
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


class Paints(QObject):
    """Cuenta redibujos por tipo de pieza."""
    def __init__(self):
        super().__init__()
        self.n = collections.Counter()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Paint:
            self.n[obj.objectName() or type(obj).__name__] += 1
        return False


def window(mode, state):
    w = c.StopwatchWindow(1 if state == "pasado" else 240, True, mode)
    w.show()
    if state != "sin empezar":
        w._start()
    if state == "pasado":
        w._base = 100.0
    if state == "en pausa":
        w._base = 65.0
        w._stop()
    if state.startswith("minimizado"):
        w._minimize()
    if state == "minimizado en pausa":
        w._toggle()
    if state == "fijado":
        w.pin_btn.setChecked(True)
    return w


def close(w):
    w._stop()
    w.blink_timer.stop()
    w.hide()
    if w.tray:
        w.tray.hide()
    w.deleteLater()
    spin(0.3)


HZ = calibrate()
CASES = [(m, s) for m in ("clock", "compact") for s in
         ("en pausa", "contando", "minimizado", "minimizado en pausa", "fijado", "pasado")]

dlg = c.SetupDialog(30)
dlg.show()
spin(2)
n = cycles()
spin(20)
say("procesador, ventana de inicio (% de un núcleo)", round((cycles() - n) / HZ / 20 * 100, 3))
dlg.close()

for mode, state in CASES:
    t = time.perf_counter()
    w = window(mode, state)
    opened = time.perf_counter() - t
    spin(3)
    if (mode, state) == ("clock", "en pausa"):
        say("bandeja", bool(w.tray))
        say("armar el reloj (s)", round(opened, 3))
    n, t = cycles(), time.perf_counter()
    spin(20)
    say(f"procesador, {mode} {state} (% de un núcleo)",
        round((cycles() - n) / HZ / (time.perf_counter() - t) * 100, 3))
    icons = collections.Counter()
    if w.tray:
        original = w._paint_tray

        def spy(color, original=original, w=w):
            before = w._tray_key
            original(color)
            icons["n"] += before != w._tray_key
        w._paint_tray = spy
    refreshes = collections.Counter()
    refresh = w._refresh

    def count(refresh=refresh):
        refreshes["n"] += 1
        refresh()
    w._refresh = count
    paints = Paints()
    app.installEventFilter(paints)
    spin(10)
    app.removeEventFilter(paints)
    say(f"redibujos en 10 s, {mode} {state}",
        f"{sum(paints.n.values())} {dict(paints.n)} · refrescos {refreshes['n']} "
        f"· ícono bandeja {icons['n']}")
    close(w)

# ── La hora: atraso en pantalla, congelamiento y relojes del sistema ─────────

say("reloj de Python", time.get_clock_info("monotonic").implementation)
w = window("clock", "contando")
spin(1)
wall, mono, tick, t0 = time.time(), c.steady_now(), k32.GetTickCount64(), w._t0
lags, last = [], [w.elapsed]


def look():
    if w.elapsed != last[0]:
        lags.append(c.steady_now() - t0 - w.elapsed)
        last[0] = w.elapsed


probe = QTimer()
probe.timeout.connect(look)
probe.start(5)
spin(90)
say("atraso del número en pantalla (ms, mediana y peor)",
    f"{sorted(lags)[len(lags) // 2] * 1000:.0f} y {max(lags) * 1000:.0f}")
say("segundos salteados en 90 s", 90 - len(lags) if len(lags) < 89 else 0)
# Otro proceso congela a este 20 s, como una PC trabada o dormida
helper = subprocess.Popen([sys.executable, "-c", (
    "import ctypes, sys, time\n"
    "k = ctypes.windll.kernel32; k.OpenProcess.restype = ctypes.c_void_p\n"
    "h = ctypes.c_void_p(k.OpenProcess(0x1F0FFF, False, int(sys.argv[1])))\n"
    "time.sleep(1); ctypes.windll.ntdll.NtSuspendProcess(h)\n"
    "time.sleep(20); ctypes.windll.ntdll.NtResumeProcess(h)\n"), str(os.getpid())])
probe.stop()
seen, gaps = [time.perf_counter()], []


def beat():
    now = time.perf_counter()
    gaps.append((now - seen[0], c.steady_now() - t0 - w.elapsed))
    seen[0] = now


probe.timeout.disconnect()
probe.timeout.connect(beat)
probe.start(10)
spin(25)
probe.stop()
helper.wait()
say("congelado (s)", round(max(gaps)[0], 1))
say("diferencia tras el congelamiento (s, menos de 1 es exacto)",
    round(c.steady_now() - t0 - w.elapsed, 2))
total = c.steady_now() - mono
say("corrimiento contra la hora de Windows (ms)", round((time.time() - wall - total) * 1000, 1))
say("corrimiento contra el contador de encendido (ms)",
    round((k32.GetTickCount64() - tick) - total * 1000, 1))
close(w)

# ── Muchas horas en minutos ──────────────────────────────────────────────────

HOURS = 10
for mode, state in (("clock", "contando"), ("compact", "contando"), ("clock", "minimizado")):
    clock, real = [0.0], c.steady_now
    c.steady_now = lambda: clock[0]
    w = window(mode, state)
    w._ended = True                     # sin el aviso de fin, que muestra carteles
    w.tick_timer.stop()
    w.blink_timer.setInterval(10**8)    # el parpadeo también se hace a mano
    samples = []
    busy = 0
    for second in range(1, HOURS * 3600 + 1):
        clock[0] = float(second)
        n = cycles()
        w._tick()
        if state == "minimizado":
            w._blink_tray()
        app.processEvents()
        busy += cycles() - n
        if second in (60, 3600) or second % 7200 == 0:
            samples.append(memory())
    say(f"{HOURS} h simuladas, {mode} {state}: (MB, dibujos, ventanas) al minuto y cada 1-2 h",
        samples)
    say(f"{HOURS} h simuladas, {mode} {state}: trabajo por segundo contado (ms)",
        round(busy / HZ / HOURS / 3600 * 1000, 2))
    assert w.elapsed == HOURS * 3600
    c.steady_now = real
    close(w)
