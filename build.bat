@echo off
REM ============================================================
REM  Compilador one-click del Cronometro de descanso
REM  Requiere: Python 3.10+ instalado en el sistema.
REM  Doble click y listo: el .exe queda en dist\Cronometro.exe
REM ============================================================
setlocal
cd /d "%~dp0"

REM Python del PATH; si no esta, el lanzador "py" que trae el instalador.
set "PY="
set "CHECK=import sys; sys.exit(sys.version_info < (3, 10))"
python -c "%CHECK%" >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto :python_ok
py -3 -c "%CHECK%" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto :python_ok
echo.
echo ERROR: no se encontro Python 3.10 o superior.
echo Instalalo desde https://www.python.org/downloads/ tildando
echo "Add Python to PATH", y volve a abrir este archivo.
pause
exit /b 1

:python_ok
echo [1/2] Instalando dependencias (PySide6 + PyInstaller)...
%PY% -m pip install --quiet --upgrade pyinstaller PySide6
if errorlevel 1 (
    echo.
    echo ERROR: no se pudieron instalar las dependencias.
    echo Verifica que tengas internet y volve a probar.
    pause
    exit /b 1
)

REM Que va adentro del .exe (canciones, logo, icono) esta en Cronometro.spec
echo [2/2] Compilando el ejecutable...
%PY% -m PyInstaller --noconfirm Cronometro.spec
if errorlevel 1 (
    echo.
    echo ERROR al compilar. Revisa los mensajes de arriba.
    echo Si el cronometro esta abierto, cerralo y volve a probar.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Listo! El ejecutable esta en: dist\Cronometro.exe
echo.
echo  El .exe ya tiene embebido todo:
echo   - Las dos canciones (Cancion_1.wav, Cancion_2.wav)
echo   - La imagen de marca (branding_NN.jpg o .png de esta carpeta)
echo.
echo  Para cambiar logo o sonidos: reemplazalos aca y volve a compilar.
echo ============================================================
pause
