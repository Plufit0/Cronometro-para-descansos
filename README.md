# Cronómetro de descanso

![Licencia: MIT](https://img.shields.io/badge/Licencia-MIT-blue.svg)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)
![Plataforma](https://img.shields.io/badge/Plataforma-Windows-lightgrey.svg)

App de escritorio always-on-top para controlar el tiempo de descanso en el trabajo. Pensada para call centers y entornos similares, donde un descanso que se estira de más es un problema concreto.

| Sin imagen de marca | Con imagen de marca |
|:-------------------:|:-------------------:|
| ![demo](demo.gif)   | ![demo con marca](demo1.gif) |

> Es mi diseño y lo programé 100% con Claude Code, basándome en una fricción que detecté trabajando en distintos call centers: la gente vuelve tarde al puesto porque no tiene un recordatorio visible y discreto del tiempo que le queda.

## Cómo armar tu propia versión

El repo no incluye un `.exe` precompilado: cada usuario arma el suyo, con su propio logo y (si quiere) sus propios sonidos. Es a propósito — así no andan circulando ejecutables con la marca de otro.

**Requisitos:** Windows + [Python 3.10 o superior](https://www.python.org/downloads/) instalado y agregado al PATH.

1. Descargá este repositorio (botón verde **Code** → **Download ZIP**) y descomprimilo.
2. *(Opcional)* Reemplazá los archivos de personalización (ver secciones de abajo).
3. Doble click en `build.bat`. Instala las dependencias y compila el ejecutable.
4. El resultado queda en `dist\Cronometro.exe`. Copialo a donde quieras y abrilo con doble click.

El `.exe` queda totalmente standalone: incluye las dos canciones embebidas adentro. No necesita Python ni nada más para correr.

## Personalizar el logo

La imagen va **embebida adentro del .exe**: armás tu versión con tu logo y la distribuís como un único archivo, sin dependencias.

Poné una imagen llamada `branding_NN.jpg` (o `.png`) en la carpeta del proyecto **antes de compilar**, donde `NN` es la opacidad de 0 a 100.

| Archivo            | Opacidad |
|--------------------|----------|
| `branding_25.jpg`  | 25 %     |
| `branding_60.png`  | 60 %     |
| `branding.jpg`     | 35 % (default si no ponés número) |

La imagen se fuerza a cuadrado y se ubica detrás de la aguja y de los dígitos, así nunca los tapa. El `branding_00.jpg` que viene en la carpeta es un ejemplo vacío: podés borrarlo o dejarlo, no interfiere con tu logo. Formatos aceptados: `.jpg`, `.jpeg`, `.png`. Sin imagen, el reloj queda limpio. Para cambiar el logo después de compilar, reemplazá el archivo y volvé a correr `build.bat`.

## Personalizar los sonidos

Los sonidos también van **embebidos en el .exe**. Para cambiarlos:

1. Reemplazá `Cancion_1.wav` y/o `Cancion_2.wav` en la carpeta del proyecto. Conservá los nombres.
2. Ejecutá `build.bat` de nuevo.

Solo se admite formato `.wav`. Cada vez que termina el descanso, la app elige una de las dos al azar y reproduce **solo los primeros 5 segundos** — el corte está pensado para que un fragmento melódico avise sin invadir.

## Cómo se usa

1. Doble click al `.exe`. Escribís cuántos minutos dura tu descanso (ahí mismo ves a qué hora volvés), apretás **Empezar** y ya está corriendo.
2. Mientras corre, los dígitos muestran el tiempo transcurrido y abajo cuánto te queda. El reloj se va tiñendo gradualmente: calmo → ámbar → rojo.
3. En los últimos 30 segundos hay un beep corto cada 2 segundos. Cuando se acaba el tiempo, suena el fragmento de música y la cuenta sigue en rojo (`+01:05`) para que sepas cuánto te pasaste.
4. Al volver, apretás el botón del reloj (arriba a la derecha). Si lo apretás de nuevo después de un descanso terminado, arranca otro de cero.
5. Si volviste antes, pausás y aparece el botón ↺ para volver a cero.

Otras cosas útiles:

- **Click derecho** sobre el reloj abre el menú: pausar, volver a cero, reconfigurar, minimizar, fijar, salir.
- **Reconfigurar** no frena el descanso en curso. *Aplicar sin cortar el descanso* cambia los minutos, el sonido o la vista sin perder la cuenta.
- **Fijar** (el pin de arriba a la izquierda) deja la ventana translúcida y los clics la atraviesan: queda flotando sin estorbar. Si te pasás del tiempo se vuelve bien visible. Para desfijarla: click derecho en el ícono junto a la hora de Windows → *Desfijar ventana*.
- **Minimizar** la esconde en el ícono junto a la hora, que se va llenando con el descanso. Un click ahí la trae de vuelta, y al terminar el tiempo vuelve sola.
- **Silenciar todos los sonidos** apaga la música y los beeps.
- El reloj se arrastra a donde quieras y se acuerda del lugar. También sigue contando bien si la PC se suspende.

## Dos modos de visualización

- **Reloj** *(default)*: la cara analógica con aguja que gira completando una vuelta al terminar el descanso.
- **Compacto**: tarjeta digital chica, para quien prefiere ocupar menos pantalla.

Se elige al iniciar la app o desde el menú "Reconfigurar", y cambia en el momento.

## Para quien toque el código

```
pip install PySide6
python cronometro.py
python -m unittest discover -s tests
```

En cada cambio, GitHub Actions corre las pruebas en Windows, compila con `build.bat` y usa el `.exe` resultante. No publica ningún ejecutable: solo guarda las capturas.

## Licencia

[MIT](LICENSE). Usalo, modificalo y distribuilo libremente.
