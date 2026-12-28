@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3 not found. Please install Python 3 and check "Add Python to PATH".
    pause
    exit /b 1
)
python -c "import numpy, tkinter" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Missing numpy or tkinter. Please run: pip install numpy
    pause
    exit /b 1
)
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0tools\gf10_lut_studio.py"
) else (
    python "%~dp0tools\gf10_lut_studio.py"
    if errorlevel 1 pause
)
