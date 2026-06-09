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

La imagen se fuerza a cuadrado y se ubica detrás del reloj/dígitos. Formatos aceptados: `.jpg`, `.jpeg`, `.png`. Sin imagen, el reloj queda limpio. Para cambiar el logo después de compilar, reemplazá el archivo y volvé a correr `build.bat`.

## Personalizar los sonidos

Los sonidos también van **embebidos en el .exe**. Para cambiarlos:

1. Reemplazá `Cancion_1.wav` y/o `Cancion_2.wav` en la carpeta del proyecto. Conservá los nombres.
2. Ejecutá `build.bat` de nuevo.

Solo se admite formato `.wav`. Cada vez que termina el descanso, la app elige una de las dos al azar y reproduce **solo los primeros 5 segundos** — el corte está pensado para que un fragmento melódico avise sin invadir.

## Cómo se usa

1. Doble click al `.exe`. Configurás cuántos minutos dura tu descanso y arranca.
2. Mientras corre, el reloj se va tiñendo gradualmente: calmo → ámbar → rojo.
3. Cuando se acaba el tiempo, suena el fragmento de música.
4. Click derecho sobre el reloj abre el menú (reconfigurar, minimizar, salir).
5. El botón 📌 fija la ventana en modo translúcido con click-through: queda flotando sin estorbar.

## Dos modos de visualización

- **Reloj** *(default)*: la cara analógica con aguja que gira completando una vuelta al terminar el descanso.
- **Compacto**: tarjeta digital chica, para quien prefiere ocupar menos pantalla.

Se elige al iniciar la app o desde el menú "Reconfigurar".

## Licencia

[MIT](LICENSE). Usalo, modificalo y distribuilo libremente.
