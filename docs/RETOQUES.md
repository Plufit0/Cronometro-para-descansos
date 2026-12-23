# Retoques del cronómetro

Cada error se repitió con una prueba que fallaba, y después se arregló. Las pruebas están en `tests/test_cronometro.py`.

## Errores arreglados

| # | Qué pasaba | Cómo quedó | Dónde |
|---|---|---|---|
| 1 | Un doble click al volver borraba cuánto te pasaste | El segundo click no cuenta, en las dos vistas | `StopwatchWindow.mouseDoubleClickEvent`, `PlayButton` |
| 2 | En Reconfigurar, Enter reiniciaba el descanso | Enter y el botón verde aplican sin cortar; la hora de vuelta descuenta lo usado | `SetupDialog` |
| 3 | El armado decía que estaba todo aunque faltara algo | Lista lo que entró y avisa lo que falta o tiene mal el nombre | `incluidos.py`, `Cronometro.spec`, `build.bat` |
| 4 | Pasado el tiempo no se podía cambiar nada sin perder la cuenta | Nuevo botón *Aplicar sin perder la cuenta*; ahí el verde es *Empezar otro* | `SetupDialog`, `_reconfigure` |
| 5 | De Compacto a Reloj, los números quedaban fuera de la pantalla | Entra entero al cambiar de vista, y también al abrir como Reloj donde estaba el Compacto | `_set_mode`, `_fit_on_screen`, `_digits_on_screen` |
| 6 | El error de número inválido se borraba solo | Queda hasta que se corrige | `_refresh_hint` |
| 7 | La bandeja titilaba en pausa, o no titilaba al seguir | Titila solo si corre escondido; cancelar Reconfigurar no lo saca de la bandeja | `_refresh`, `_reconfigure` |
| 8 | Al terminar minimizado volvía a un monitor que ya no está | Vuelve a una pantalla que exista | `_on_end` |
| 9 | Con una canción dañada, la mitad de los finales sin música | Sortea solo entre las que cargaron | `_play_random_clip` |
| 10 | Un logo dañado tapaba al bueno | Se saltea | `find_branding`, `_load_branding` |
| 11 | Si fallaba la lectura de la configuración, se guardaba encima | No guarda; y el diálogo escribe solo lo que se cambió | `load_config(strict)`, `save_config`, `_ok` |

## Mejoras de uso

- Los carteles dicen cómo desfijar con la flechita `^` y salen aunque haya otra ventana al frente.
- La vista Reloj avisa "Click derecho: más opciones".
- "Volver a cero" del menú, solo en pausa.
- Con todo silenciado, los avisos de Windows se ven pero no suenan (`win_silent_message`).
- `PySide6-Addons` en vez de `PySide6`: unos 135 MB menos de descarga al armar.
- La licencia de Qt (LGPL v3) figura en el README y en la guía.

## Qué conviene llevar a `planilla-breaks`

Esa copia no se tocó. No se comparó con esta: antes de llevar algo, mirar si allá el código sigue igual.

1. **Primero, los que hacen perder datos: 1, 2, 4 y 11.** El 1 y el 11 se copian tal cual. El 2 y el 4 van juntos: `SetupDialog` completo y la llamada en `_reconfigure`. Si allá el fin o el reinicio de un descanso se registra en la planilla, revisar que *Aplicar sin cortar* no registre nada.
2. **Después, los de ventana y bandeja: 5, 6, 7 y 8.** Son métodos sueltos y se copian tal cual. El 7 necesita que nadie más prenda ni apague `blink_timer`.
3. **Si allá también se cambian el logo y las canciones: 3, 9 y 10.** El 3 depende de cómo se arme esa versión.
4. **De las mejoras:** `UNPIN_TIP`, `WA_AlwaysShowToolTips` y `_notify` con `win_silent_message`.

Con cada uno conviene llevar también su prueba, y correrla allá antes del arreglo para confirmar que el error existe.

ESTADO: TERMINADA
