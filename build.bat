@echo off
REM ============================================================
REM  Compilador one-click del Cronómetro de descanso
REM  Requiere: Python 3.10+ instalado en el sistema.
REM  Doble click y listo: el .exe queda en dist\Cronometro.exe
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo [1/2] Instalando dependencias (PySide6 + PyInstaller)...
python -m pip install --quiet --upgrade pyinstaller PySide6
if errorlevel 1 (
    echo.
    echo ERROR: no se pudieron instalar las dependencias.
    echo Verifica que Python este instalado y en el PATH.
    pause
    exit /b 1
)

REM Detectar automaticamente cualquier branding*.jpg|png en la carpeta y
REM agregarlos al --add-data para que queden embebidos en el .exe.
set BRANDING_ARGS=
for %%F in (branding*.jpg branding*.jpeg branding*.png) do (
    if exist "%%F" set BRANDING_ARGS=!BRANDING_ARGS! --add-data "%%F;."
)

echo [2/2] Compilando el ejecutable...
python -m PyInstaller --onefile --windowed --noconfirm ^
  --name "Cronometro" ^
  --add-data "Cancion_1.wav;." ^
  --add-data "Cancion_2.wav;." ^
  !BRANDING_ARGS! ^
  cronometro.py

if errorlevel 1 (
    echo.
    echo ERROR al compilar. Revisa los mensajes de arriba.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  Listo! El ejecutable esta en: dist\Cronometro.exe
echo.
echo  El .exe ya tiene embebido todo:
echo   - Las dos canciones (Cancion_1.wav, Cancion_2.wav)
echo   - La imagen de marca (cualquier branding*.jpg|png de esta carpeta)
echo.
echo  Para cambiar logo o sonidos: reemplazalos aca y volve a compilar.
echo ============================================================
pause
