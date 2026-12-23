"""Saca capturas reales de la pantalla en cada estado del cronómetro.

    python tests/capturas.py CARPETA_DEL_PROGRAMA CARPETA_DE_SALIDA

No toca la configuración guardada. Sirve también con versiones anteriores, para
comparar antes y después.
"""
import sys
import tempfile
from pathlib import Path

program, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(program))
sys.dont_write_bytecode = True

import cronometro as c                                      # noqa: E402
from PySide6.QtTest import QTest                            # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget         # noqa: E402

c.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.json"
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
if hasattr(c, "apply_dark_theme"):
    c.apply_dark_theme(app)
    app.setWindowIcon(c.app_icon())

# Fondo claro parejo, como una planilla abierta detrás
back = QWidget()
back.setStyleSheet("background: #e9ecf1")
back.setGeometry(0, 0, 900, 620)
back.show()
QTest.qWait(300)


def grab(widget, name):
    QTest.qWaitForWindowExposed(widget)
    widget.raise_()
    QTest.qWait(300)
    g = widget.frameGeometry()
    app.primaryScreen().grabWindow(
        0, g.x() - 12, g.y() - 12, g.width() + 24, g.height() + 24
    ).save(str(out / f"{name}.png"))


dlg = c.SetupDialog(30)
dlg.move(100, 100)
dlg.show()
grab(dlg, "dialogo")
dlg.hide()
if hasattr(c, "apply_dark_theme"):
    dlg = c.SetupDialog(30, in_progress=True)
    dlg.move(100, 100)
    dlg.show()
    grab(dlg, "dialogo_en_curso")
    dlg.hide()
if hasattr(c.SetupDialog, "MAIN_CSS"):      # las versiones anteriores no lo tienen
    for name, minutes, over in (("dialogo_no_alcanza", 5, False), ("dialogo_pasado", 30, True)):
        dlg = c.SetupDialog(minutes, in_progress=True, over=over, used=lambda: 31 * 60)
        dlg.move(100, 100)
        dlg.show()
        grab(dlg, name)
        dlg.hide()

for mode in ("clock", "compact"):
    win = c.StopwatchWindow(30, True, mode)
    win.move(120, 120)
    win.show()
    for name, elapsed, running in (
        ("inicio", 0, False), ("medio", 13 * 60 + 5, True), ("pausa", 13 * 60 + 5, False),
        ("ambar", 25 * 60, True), ("fin", 30 * 60, False), ("pasado", 31 * 60 + 5, True),
    ):
        win.elapsed, win.running = elapsed, running
        win._refresh()
        grab(win, f"{mode}_{name}")
    win.running = False
    win._refresh()
    if hasattr(win, "menu"):
        win.menu.popup(win.geometry().center())
        grab(win.menu, f"{mode}_menu")
        win.menu.hide()
    win.hide()
print("Capturas en", out)
