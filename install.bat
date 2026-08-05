@echo off
REM fusion-mcp one click installer for students.
REM Installs Python automatically when missing (via winget).
REM   Resolve 21        -> Python 3.14
REM   Resolve 18 to 19  -> Python 3.12 (change PYVER + WINGETID below)
set PYVER=3.14
set WINGETID=Python.Python.3.14

cd /d "%~dp0"
echo.
echo === fusion-mcp installer ===
echo.

py -%PYVER% -c "print('ok')" >nul 2>nul
if not errorlevel 1 goto :havepython

echo Python %PYVER% not found. Trying automatic install (winget)...
where winget >nul 2>nul
if errorlevel 1 (
    echo Automatic install unavailable on this computer.
    echo Please install Python %PYVER% from https://www.python.org/downloads/
    echo Keep all installer defaults, then run me again.
    pause
    exit /b 1
)
winget install --id %WINGETID% -e --silent --accept-package-agreements --accept-source-agreements
REM refresh PATH for this session by using the launcher's default location
py -%PYVER% -c "print('ok')" >nul 2>nul
if errorlevel 1 (
    echo Python was installed but is not visible yet.
    echo Close this window and run install.bat again.
    pause
    exit /b 1
)

:havepython
echo [1/3] Creating environment...
py -%PYVER% -m venv venv
if errorlevel 1 ( echo ERROR: venv creation failed & pause & exit /b 1 )

echo [2/3] Installing fusion-mcp (this takes a minute)...
venv\Scripts\python.exe -m pip install --quiet --upgrade pip
venv\Scripts\python.exe -m pip install --quiet -e .
if errorlevel 1 ( echo ERROR: install failed. Check your internet connection. & pause & exit /b 1 )

echo [3/3] Connecting to Claude Desktop...
venv\Scripts\python.exe scripts\install_config.py
if errorlevel 1 ( pause & exit /b 1 )

echo.
echo === Done! ===
echo 1. In Resolve: Preferences, System, General, External scripting = Local
echo 2. Restart Claude Desktop (quit from the tray icon, not just the window)
echo 3. Open a NEW chat and type: fusion status
echo.
pause
