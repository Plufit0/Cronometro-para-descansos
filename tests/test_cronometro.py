"""Pruebas del cronómetro:  python -m unittest discover -s tests

No suenan y no tocan la configuración guardada. En Windows abren ventanas por un
instante; en Linux no usan la pantalla.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if sys.platform != "win32":     # en Windows se prueba con ventanas de verdad
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cronometro as c                                      # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer    # noqa: E402
from PySide6.QtGui import QMouseEvent                       # noqa: E402
from PySide6.QtTest import QTest                            # noqa: E402
from PySide6.QtWidgets import QApplication                  # noqa: E402

app = QApplication.instance() or QApplication([])
app.setQuitOnLastWindowClosed(False)


class FakeTray:
    """Bandeja de mentira: guarda lo que la app le manda."""
    def __init__(self):
        self.messages = []

    def showMessage(self, title, *_):
        self.messages.append(title)

    def setIcon(self, *_): pass
    def setToolTip(self, text): self.tip = text
    def hide(self): pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = Path(self.tmp.name) / "config.json"
        self.now = 1000.0
        self.clips = []
        for target, name, value in (
            (c, "CONFIG_PATH", self.cfg),
            (c, "steady_now", lambda: self.now),
            (c.StopwatchWindow, "_play_random_clip", lambda w: self.clips.append(w.mute)),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def window(self, minutes=30, mute=False, mode="clock", **kw):
        w = c.StopwatchWindow(minutes, mute, mode, **kw)
        w.tray = FakeTray()
        w.show()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.hide)
        return w

    def advance(self, w, seconds):
        self.now += seconds
        w._tick()


class Tiempo(Base):
    def test_un_salto_de_la_pc_no_atrasa_la_cuenta(self):
        w = self.window()
        w._start()
        self.advance(w, 10 * 60)            # la PC estuvo suspendida 10 minutos
        self.assertEqual(w.time_lbl.text(), "10:00")
        self.assertEqual(w.sub_lbl.text(), "quedan 20:00")

    def test_la_pausa_no_suma(self):
        w = self.window()
        w._start()
        self.advance(w, 60.6)
        w._stop()
        self.now += 500
        w._start()
        self.advance(w, 0.5)
        self.assertEqual(w.elapsed, 61)     # tampoco se pierden las fracciones

    def test_fin_avisa_una_vez_y_sigue_contando(self):
        for mode in ("clock", "compact"):
            with self.subTest(mode):
                self.clips.clear()
                w = self.window(1, mode=mode)
                w._start()
                self.advance(w, 60)
                self.assertEqual(w.time_lbl.text(), "01:00")
                self.advance(w, 65)
                self.assertEqual(w.time_lbl.text(), "+01:05")
                self.assertEqual(w.sub_lbl.text(), "te pasaste")
                self.assertEqual(len(self.clips), 1)
                self.assertEqual(w.tray.messages, ["¡Tiempo agotado!"])

    def test_despues_del_fin_iniciar_arranca_uno_nuevo(self):
        w = self.window(1)
        w._start()
        self.advance(w, 90)
        w._toggle()                         # "Ya volví"
        self.assertFalse(w.running)
        self.assertEqual(w.time_lbl.text(), "+00:30")
        w._toggle()                         # "Empezar otro"
        self.assertTrue(w.running)
        self.assertEqual(w.time_lbl.text(), "00:00")
        self.advance(w, 60)
        self.assertEqual(len(self.clips), 2)

    def test_volver_a_cero(self):
        w = self.window()
        self.assertTrue(w.reset_btn.isHidden())
        w._start()
        self.advance(w, 100)
        self.assertTrue(w.reset_btn.isHidden())
        w._toggle()
        self.assertFalse(w.reset_btn.isHidden())
        w.reset_btn.click()
        self.assertEqual((w.elapsed, w.running), (0, False))
        self.assertEqual(w.sub_lbl.text(), "de 30 min")

    def test_beep_solo_en_los_ultimos_30_segundos_y_sin_silenciar(self):
        for mute in (False, True):
            with self.subTest(mute=mute):
                w = self.window(1, mute=mute)
                w._start()
                self.advance(w, 29)
                self.assertFalse(w.beep_timer.isActive())
                self.advance(w, 1)
                self.assertEqual(w.beep_timer.isActive(), not mute)
                self.advance(w, 30)
                self.assertFalse(w.beep_timer.isActive())

    def test_numeros_largos_entran(self):
        for mode in ("clock", "compact"):
            w = self.window(240, mode=mode)
            w._start()
            for total in (239 * 60, 240 * 60 + 100 * 60):
                w._base, w._t0 = float(total), self.now
                w._tick()
                need = w.time_lbl.fontMetrics().horizontalAdvance(w.time_lbl.text())
                self.assertLessEqual(need, w.width(), (mode, w.time_lbl.text()))


class Reconfigurar(Base):
    def during_dialog(self, w, action):
        QTimer.singleShot(0, lambda: action(w._dlg))
        w._reconfigure()

    def test_cancelar_no_frena_el_descanso(self):
        w = self.window()
        w._start()
        self.advance(w, 100)

        def cancel(dlg):
            self.advance(w, 50)
            dlg.reject()
        self.during_dialog(w, cancel)
        self.assertTrue(w.running)
        self.assertEqual(w.elapsed, 150)

    def test_cambiar_de_vista_sin_cortar(self):
        w = self.window()
        w._start()
        self.advance(w, 100)

        def apply(dlg):
            dlg.mode_compact.setChecked(True)
            dlg.inp.setText("45")
            dlg.keep_btn.click()
        self.during_dialog(w, apply)
        self.assertEqual((w.mode, w.max_sec, w.elapsed, w.running),
                         ("compact", 45 * 60, 100, True))
        self.assertEqual(w.time_lbl.text(), "01:40")
        self.assertTrue(w.play_btn.isVisible())
        w._set_mode("clock")
        self.assertEqual(w.time_lbl.text(), "01:40")
        self.assertTrue(w.pin_btn.isVisible())
        self.assertEqual(w.size().width(), 260)

    def test_achicar_el_tiempo_en_pausa_por_debajo_de_lo_usado(self):
        w = self.window()
        w._start()
        self.advance(w, 600)
        w._stop()
        self.during_dialog(w, lambda dlg: (dlg.inp.setText("5"), dlg.keep_btn.click()))
        self.assertEqual((w.time_lbl.text(), w.running), ("+05:00", False))
        w._toggle()                         # dice "Empezar otro"
        self.assertEqual((w.time_lbl.text(), w.running), ("00:00", True))

    def test_empezar_arranca_de_cero(self):
        w = self.window()
        w._start()
        self.advance(w, 100)
        self.during_dialog(w, lambda dlg: (dlg.inp.setText("15"), dlg._ok()))
        self.assertEqual((w.elapsed, w.running, w.max_sec), (0, True, 900))

    def test_numero_invalido_no_cierra(self):
        dlg = c.SetupDialog(30)
        for bad in ("", "0", "241", "-5", "abc", "²"):
            dlg.inp.setText(bad)
            dlg._ok()
            self.assertIn("entre 1 y 240", dlg.err.text())
            self.assertEqual(dlg.result(), 0)
        self.assertFalse(self.cfg.exists())


class Ventana(Base):
    def test_minimizar_esconde_y_al_terminar_vuelve_sola(self):
        w = self.window(1)
        w._start()
        w._minimize()
        self.assertFalse(w.isVisible())
        self.assertTrue(w.blink_timer.isActive())
        self.advance(w, 60)
        self.assertTrue(w.isVisible())
        self.assertFalse(w.blink_timer.isActive())

    def test_fijada_se_vuelve_visible_cuando_te_pasas(self):
        w = self.window(1)
        w._start()
        with mock.patch.object(c, "win_click_through", return_value=True):
            w.pin_btn.setChecked(True)
            self.assertAlmostEqual(w.windowOpacity(), 0.40, 1)
            self.advance(w, 61)
            self.assertAlmostEqual(w.windowOpacity(), c.PIN_OPACITY_OVER, 1)
            w.act_pin.trigger()
            self.assertFalse(w.pinned)
            self.assertAlmostEqual(w.windowOpacity(), 1.0, 1)

    def test_sin_bandeja_se_puede_desfijar(self):
        w = self.window()
        w.tray = None
        w.pin_btn.click()
        self.assertTrue(w.pinned)
        self.assertFalse(w.windowFlags() & Qt.WindowType.WindowTransparentForInput)
        w.pin_btn.click()
        self.assertFalse(w.pinned)

    def test_click_en_el_boton_del_reloj(self):
        w = self.window()
        scale, ox, oy = w._geometry()
        pos = QPoint(int(ox + c.BTN_CX * scale), int(oy + c.BTN_CY * scale))
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=pos)
        self.assertTrue(w.running)
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=pos)
        self.assertFalse(w.running)

    def test_arrastrar_guarda_la_posicion_sin_pisar_lo_demas(self):
        self.cfg.write_text('{"max_minutes": 12, "mute": true, "mode": "compact"}')
        w = self.window(mode="compact")
        w.move(50, 60)

        def mouse(kind, x, y, button, buttons):
            w_pos = QPointF(x, y)
            app.sendEvent(w, QMouseEvent(kind, w_pos, w_pos + QPointF(w.pos()), button,
                                         buttons, Qt.KeyboardModifier.NoModifier))
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        mouse(QEvent.Type.MouseButtonPress, 5, 5, left, left)
        mouse(QEvent.Type.MouseMove, 105, 45, none, left)
        mouse(QEvent.Type.MouseButtonRelease, 5, 5, left, none)
        self.assertEqual(json.loads(self.cfg.read_text()),
                         {"max_minutes": 12, "mute": True, "mode": "compact",
                          "pos": [150, 100]})
        again = self.window(mode="compact", pos=c.load_config()["pos"])
        self.assertEqual((again.x(), again.y()), (150, 100))

    def test_posicion_de_un_monitor_que_ya_no_esta(self):
        w = self.window(pos=[9000, -4000])
        self.assertTrue(app.primaryScreen().availableGeometry().contains(w.geometry()))

    def test_cerrar_termina_la_app(self):
        w = self.window()
        with mock.patch.object(c.QApplication, "quit") as quit_:
            w.close()
        quit_.assert_called_once()


class Configuracion(Base):
    def test_archivo_de_la_version_anterior(self):
        self.cfg.write_text('{\n  "max_minutes": 20,\n  "mute": true,\n  "mode": "compact"\n}')
        self.assertEqual(c.load_config(),
                         {"max_minutes": 20, "mute": True, "mode": "compact", "pos": None})

    def test_archivos_rotos_no_impiden_abrir(self):
        default = {"max_minutes": 30, "mute": False, "mode": "clock", "pos": None}
        self.assertEqual(c.load_config(), default)
        for text in ("", "{", "[]", "null", '{"max_minutes": "x", "mode": 3, "pos": [1]}',
                     '{"max_minutes": 999}', '{"max_minutes": true, "pos": ["a", 2]}',
                     '{"max_minutes": NaN, "pos": [1e999, 2]}'):
            self.cfg.write_text(text)
            self.assertEqual(c.load_config(), default, text)


class Rendimiento(Base):
    """Queda abierto todo el día: en cada segundo solo se rehace lo que cambió."""

    def test_no_rehace_iconos_ni_estilos_iguales(self):
        for mode in ("clock", "compact"):
            with self.subTest(mode):
                w = self.window(mode=mode)
                w._start()
                self.advance(w, 1)
                still = w.card if mode == "compact" else w.time_lbl
                with mock.patch.object(c, "line_icon", wraps=c.line_icon) as icons, \
                        mock.patch.object(still, "setStyleSheet") as style:
                    for _ in range(60):
                        self.advance(w, 1)
                    icons.assert_not_called()
                    style.assert_not_called()
                self.assertEqual(w.time_lbl.text(), "01:01")
                with mock.patch.object(c, "line_icon", wraps=c.line_icon) as icons:
                    w._toggle()
                    self.assertTrue(icons.called)       # al pausar sí cambian

    def test_la_bandeja_titila_sin_hacer_copias(self):
        w = self.window()
        w._start()
        w._minimize()
        with mock.patch.object(c, "make_tray_icon", wraps=c.make_tray_icon) as icons, \
                mock.patch.object(w.tray, "setIcon", create=True) as shown:
            for _ in range(20):
                w._blink_tray()
        self.assertEqual(shown.call_count, 20)
        self.assertLessEqual(icons.call_count, 2)

    def test_el_logo_se_achica_una_sola_vez(self):
        w = self.window(mode="compact")
        pix = c.QPixmap(900, 600)
        pix.fill(Qt.GlobalColor.red)
        w.card.set_branding(pix, 0.5)
        w.card.grab()
        first = w.card._scaled
        w.card.grab()
        self.assertIs(w.card._scaled, first)
        w.resize(300, 200)
        w.card.grab()
        self.assertEqual(w.card._scaled.width(), 200)


class Logo(unittest.TestCase):
    def test_el_archivo_de_ejemplo_no_tapa_al_logo(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(c, "bundled_path", lambda n: Path(d) / n):
            (Path(d) / "branding_00.jpg").touch()
            self.assertIsNone(c.find_branding()[0])
            (Path(d) / "branding_60.png").touch()
            path, opacity = c.find_branding()
            self.assertEqual((path.name, opacity), ("branding_60.png", 0.6))


class Instancia(unittest.TestCase):
    def test_la_segunda_avisa_a_la_primera(self):
        calls = []
        first = c.SingleInstance()
        first._name += f"-prueba-{os.getpid()}"
        self.assertTrue(first.acquire())
        self.addCleanup(first.close)
        first.on_activate = lambda: calls.append(1)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import cronometro as c;"
                "from PySide6.QtCore import QCoreApplication; a = QCoreApplication([]);"
                "s = c.SingleInstance(); s._name = sys.argv[2]; sys.exit(3 if s.acquire() else 0)")
        p = subprocess.Popen([sys.executable, "-c", code, str(ROOT), first._name])
        self.addCleanup(p.wait)
        for _ in range(200):
            if calls and p.poll() is not None:
                break
            QTest.qWait(50)
        self.assertEqual((p.poll(), calls), (0, [1]))


if __name__ == "__main__":
    unittest.main()
