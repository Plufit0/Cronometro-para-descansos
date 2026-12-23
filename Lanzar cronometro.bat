@echo off
cd /d "%~dp0"
python -c "import PySide6" >nul 2>&1
if errorlevel 1 (
    echo Preparando el cronometro por unica vez, puede tardar unos minutos...
    python -m pip install --quiet PySide6-Addons
)
if errorlevel 1 (
    echo.
    echo ERROR: hace falta Python 3.10 o superior e internet la primera vez.
    pause
    exit /b 1
)
start "" pythonw cronometro.py
