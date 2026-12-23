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

    def during_dialog(self, w, action):
        """Abre Reconfigurar y hace `action` con el diálogo a la vista."""
        failed = []

        def run():
            try:
                action(w._dlg)
            except Exception as error:      # si no, el diálogo quedaría abierto
                failed.append(error)
                w._dlg.reject()
        QTimer.singleShot(0, run)
        w._reconfigure()
        if failed:
            raise failed[0]

    def double_click(self, widget, pos):
        """Los cuatro avisos que manda Windows en un doble click."""
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        pos = QPointF(pos)
        for kind, buttons in ((QEvent.Type.MouseButtonPress, left),
                              (QEvent.Type.MouseButtonRelease, none),
                              (QEvent.Type.MouseButtonDblClick, left),
                              (QEvent.Type.MouseButtonRelease, none)):
            app.sendEvent(widget, QMouseEvent(
                kind, pos, QPointF(widget.mapToGlobal(pos.toPoint())), left, buttons,
                Qt.KeyboardModifier.NoModifier))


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

    def test_el_error_no_se_borra_solo(self):
        dlg = c.SetupDialog(30)
        dlg.inp.setText("999")
        dlg._ok()
        dlg._hint_timer.timeout.emit()      # pasaron 5 segundos
        self.assertIn("entre 1 y 240", dlg.err.text())
        dlg.inp.setText("20")               # al corregirlo, sí
        self.assertIn("volvés a las", dlg.err.text())

    def test_enter_en_curso_no_corta_el_descanso(self):
        for running in (True, False):
            with self.subTest(running=running):
                w = self.window()
                w._start()
                self.advance(w, 600)
                if not running:
                    w._stop()

                def enter(dlg):
                    self.assertTrue(dlg.keep_btn.isDefault())
                    dlg.inp.setText("45")
                    QTest.keyClick(dlg.inp, Qt.Key.Key_Return)
                self.during_dialog(w, enter)
                self.assertEqual((w.elapsed, w.running, w.max_sec), (600, running, 45 * 60))

    def test_enter_recien_arrancado_tampoco_corta(self):
        w = self.window()
        w._start()                          # todavía marca 00:00
        self.during_dialog(w, lambda dlg: (self.assertTrue(dlg.keep_btn.isDefault()),
                                           dlg.reject()))

    def test_empezar_de_cero_con_el_teclado(self):
        w = self.window()
        w._start()
        self.advance(w, 600)

        def go(dlg):
            dlg.activateWindow()
            QTest.qWaitForWindowActive(dlg)
            dlg.restart_btn.setFocus()
            QTest.keyClick(dlg.restart_btn, Qt.Key.Key_Return)
        self.during_dialog(w, go)
        self.assertEqual((w.elapsed, w.running), (0, True))

    def test_la_pista_descuenta_lo_ya_usado(self):
        w = self.window()
        w._start()
        self.advance(w, 600)

        def look(dlg):
            with mock.patch.object(c, "return_time", lambda s: f"<{s}>"):
                dlg.inp.setText("45")
                self.assertEqual(dlg.err.text(), "Volvés a las <2100>")
                self.now += 60              # sigue corriendo con el diálogo abierto
                dlg._hint_timer.timeout.emit()
                self.assertEqual(dlg.err.text(), "Volvés a las <2040>")
                dlg.inp.setText("5")
                self.assertIn("11:00", dlg.err.text())
                self.assertNotIn("<", dlg.err.text())
            dlg.reject()
        self.during_dialog(w, look)

    def test_pasado_el_tiempo_se_cambia_algo_sin_perder_la_cuenta(self):
        w = self.window(1)
        w._start()
        self.advance(w, 90)

        def apply(dlg):
            self.assertTrue(dlg.restart_btn.isDefault())    # acá Enter empieza otro
            dlg.mode_compact.setChecked(True)
            dlg.mute_chk.setChecked(True)
            dlg.keep_btn.click()
        self.during_dialog(w, apply)
        self.assertEqual((w.mode, w.mute, w.time_lbl.text(), w.running),
                         ("compact", True, "+00:30", True))
        self.advance(w, 5)
        self.assertEqual(len(self.clips), 1)                # no vuelve a avisar

    def test_los_textos_entran(self):
        for minutes, state in ((30, {}), (240, {"in_progress": True}),
                               (240, {"in_progress": True, "running": False}),
                               (5, {"in_progress": True, "used": lambda: 239 * 60}),
                               (30, {"in_progress": True, "over": True})):
            dlg = c.SetupDialog(minutes, **state)
            dlg.show()
            self.addCleanup(dlg.hide)
            for w, margin in ((dlg.restart_btn, 12), (dlg.keep_btn, 12), (dlg.err, 0)):
                if w is not None:
                    need = w.fontMetrics().horizontalAdvance(w.text()) + margin
                    self.assertLessEqual(need, w.width(), w.text())

    def test_sin_descanso_en_curso_hay_un_solo_boton(self):
        w = self.window()
        self.during_dialog(w, lambda dlg: (self.assertIsNone(dlg.keep_btn), dlg.reject()))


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

    def test_al_terminar_minimizada_vuelve_a_una_pantalla_que_exista(self):
        w = self.window(1)
        w._start()
        w._minimize()
        w.move(9000, -4000)                 # estaba en un monitor que se desenchufó
        self.advance(w, 60)
        self.assertTrue(app.primaryScreen().availableGeometry().contains(w.geometry()))

    def test_la_bandeja_titila_solo_si_corre_escondida(self):
        w = self.window()
        w._start()
        w._minimize()
        w._toggle()                         # Pausar, desde el menú de la bandeja
        self.assertFalse(w.blink_timer.isActive())
        w._toggle()                         # Seguir
        self.assertTrue(w.blink_timer.isActive())
        w._toggle()
        w._restore()
        w._minimize()                       # minimizada en pausa
        self.assertFalse(w.blink_timer.isActive())
        w._toggle()
        self.assertTrue(w.blink_timer.isActive())
        w._restore()
        self.assertFalse(w.blink_timer.isActive())

    def test_cancelar_reconfigurar_no_saca_de_la_bandeja(self):
        w = self.window()
        w._start()
        w._minimize()
        self.during_dialog(w, lambda dlg: dlg.reject())
        self.assertFalse(w.isVisible())
        self.assertTrue(w.blink_timer.isActive())
        self.during_dialog(w, lambda dlg: dlg.keep_btn.click())
        self.assertTrue(w.isVisible())
        self.assertFalse(w.blink_timer.isActive())

    def test_de_compacto_a_reloj_entra_entero(self):
        area = app.primaryScreen().availableGeometry()
        w = self.window(mode="compact")
        w.move(area.right() - 239, area.bottom() - 180)
        w._set_mode("clock")
        self.assertTrue(area.contains(w.geometry()), w.geometry())

    def test_restaurar_respeta_donde_la_dejaste(self):
        area = app.primaryScreen().availableGeometry()
        w = self.window()
        spot = QPoint(area.left() - 60, 100)        # asomada a propósito
        w.move(spot)
        w._restore()
        self.assertEqual(w.pos(), spot)

    def test_abrir_como_reloj_donde_quedo_el_compacto(self):
        screen = app.primaryScreen().geometry()
        w = self.window(pos=[100, screen.bottom() - 160])   # números fuera de la pantalla
        self.assertTrue(screen.contains(w.geometry()), w.geometry())

    def test_doble_click_al_volver_no_borra_cuanto_te_pasaste(self):
        for mode in ("clock", "compact"):
            with self.subTest(mode):
                w = self.window(1, mode=mode)
                w._start()
                self.advance(w, 90)
                if mode == "clock":
                    scale, ox, oy = w._geometry()
                    self.double_click(w, QPoint(int(ox + c.BTN_CX * scale),
                                                int(oy + c.BTN_CY * scale)))
                else:
                    self.double_click(w.play_btn, w.play_btn.rect().center())
                self.assertEqual((w.running, w.time_lbl.text()), (False, "+00:30"))

    def test_volver_a_cero_del_menu_solo_en_pausa(self):
        w = self.window()
        self.assertFalse(w.act_reset.isEnabled())
        w._start()
        self.advance(w, 100)
        self.assertFalse(w.act_reset.isEnabled())
        w._toggle()
        self.assertTrue(w.act_reset.isEnabled())

    def test_carteles_de_ayuda(self):
        w = self.window()
        self.assertTrue(w.testAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips))
        self.assertEqual(w.toolTip(), "Click derecho: más opciones")
        w._start()
        self.assertRegex(w.toolTip(), r"^Volvés a las \d\d:\d\d\nClick derecho: más opciones$")
        self.assertIn("flechita", w.pin_btn.toolTip())
        w._set_mode("compact")
        self.assertNotIn("Click derecho", w.toolTip())
        self.assertIn("flechita", w.pin_btn.toolTip())

    def test_silenciada_los_avisos_no_suenan(self):
        with mock.patch.object(c.platform, "system", return_value="Windows"), \
                mock.patch.object(c, "win_silent_message", create=True) as silent:
            for mute in (False, True):
                w = self.window(1, mute=mute)
                w._start()
                self.advance(w, 60)
                self.assertEqual(len(w.tray.messages), 0 if mute else 1)
                self.assertEqual(silent.call_count, 1 if mute else 0)

    @unittest.skipUnless(sys.platform == "win32", "solo Windows")
    def test_aviso_silencioso_en_windows(self):
        tray = c.QSystemTrayIcon(c.app_icon())
        tray.show()
        self.addCleanup(tray.hide)
        QTest.qWait(500)
        self.assertTrue(c.win_silent_message("Prueba", "Sin sonido", False))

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


    def test_si_no_se_pudo_leer_no_se_guarda_encima(self):
        saved = '{"max_minutes": 12, "mute": true, "mode": "compact", "pos": [5, 6]}'
        self.cfg.write_text(saved)
        with mock.patch.object(Path, "read_text", side_effect=PermissionError):
            cfg = c.load_config()                   # el antivirus la tenía tomada
            c.save_config(pos=[1, 2])
        self.assertEqual(self.cfg.read_text(), saved)
        dlg = c.SetupDialog(cfg["max_minutes"], cfg["mute"], cfg["mode"])
        dlg.inp.setText("20")                       # solo se guarda lo que se eligió
        dlg._ok()
        self.assertEqual(json.loads(self.cfg.read_text()),
                         {"max_minutes": 20, "mute": True, "mode": "compact", "pos": [5, 6]})

    def test_un_archivo_roto_se_repara_al_guardar(self):
        self.cfg.write_text("{")
        c.save_config(pos=[1, 2])
        self.assertEqual(c.load_config()["pos"], [1, 2])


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


    def test_un_logo_danado_deja_pasar_al_siguiente(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(c, "bundled_path", lambda n: Path(d) / n):
            (Path(d) / "branding_25.jpg").write_bytes(b"esto no es una imagen")
            w = c.StopwatchWindow(30)
            self.addCleanup(w.deleteLater)
            self.assertIsNone(w._branding_pix)
            pix = c.QPixmap(8, 8)
            pix.fill(Qt.GlobalColor.red)
            pix.save(str(Path(d) / "branding_60.png"))
            w = c.StopwatchWindow(30)
            self.addCleanup(w.deleteLater)
            self.assertIsNotNone(w._branding_pix)
            self.assertEqual(w._branding_opacity, 0.6)


class Canciones(unittest.TestCase):
    def song(self, status):
        return mock.Mock(**{"status.return_value": status})

    def test_solo_se_sortea_entre_las_que_cargaron(self):
        Status = c.QSoundEffect.Status
        w = c.StopwatchWindow(30)
        self.addCleanup(w.deleteLater)
        good, bad = self.song(Status.Ready), self.song(Status.Error)
        w.sounds = [bad, good]
        for _ in range(30):
            w._play_random_clip()
        self.assertEqual((good.play.call_count, bad.play.call_count), (30, 0))
        # Sin auriculares al abrir, ninguna figura cargada: se prueba igual
        w.sounds = [bad]
        w._play_random_clip()
        bad.play.assert_called_once()


class Armado(unittest.TestCase):
    """Lo que build.bat dice que quedó adentro del .exe."""

    def report(self, **files):
        import incluidos
        with tempfile.TemporaryDirectory() as d:
            for name, data in files.items():
                (Path(d) / name).write_bytes(data)
            return ([f.name for f in incluidos.included(Path(d))],
                    "\n".join(incluidos.report(Path(d))))

    WAV = b"RIFF\0\0\0\0WAVEfmt "
    SONGS = {"Cancion_1.wav": WAV, "Cancion_2.wav": WAV}

    def test_todo_en_orden(self):
        names, text = self.report(**self.SONGS, **{"branding_60.png": b"x",
                                                   "branding_00.jpg": b"x"})
        self.assertEqual(names, ["branding_00.jpg", "branding_60.png",
                                 "Cancion_1.wav", "Cancion_2.wav"])
        self.assertIn("branding_60.png", text)
        self.assertIn("60%", text)
        self.assertNotIn("AVISO", text)

    def test_avisa_lo_que_falta(self):
        names, text = self.report(**{"branding_00.jpg": b"x", "Cancion_1.wav": self.WAV})
        self.assertIn("AVISO: falta Cancion_2.wav", text)
        self.assertNotIn("falta Cancion_1.wav", text)
        self.assertIn("AVISO: sin logo", text)

    def test_avisa_los_nombres_parecidos_que_no_entran(self):
        names, text = self.report(**{
            "branding_60.jpg.png": b"x", "Cancion_1.wav.wav": self.WAV,
            "Cancion_2.mp3": b"x", "branding 25.jpg": b"x"})
        self.assertEqual(names, [])
        self.assertIn('"branding_60.jpg.png" no entra: renombralo a "branding_60.png"', text)
        self.assertIn('"Cancion_1.wav.wav" no entra: renombralo a "Cancion_1.wav"', text)
        self.assertIn('"Cancion_2.mp3" no entra', text)
        self.assertIn('"branding 25.jpg" no entra', text)

    def test_avisa_un_mp3_con_nombre_de_wav(self):
        _, text = self.report(**{**self.SONGS, "Cancion_1.wav": b"ID3" + bytes(50)})
        self.assertIn('AVISO: "Cancion_1.wav" no es un WAV', text)

    def test_avisa_si_hay_mas_de_un_logo(self):
        _, text = self.report(**self.SONGS, **{"branding_25.jpg": b"x", "branding_60.png": b"x"})
        self.assertIn("AVISO: hay mas de un logo", text)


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
