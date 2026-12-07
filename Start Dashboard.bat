@echo off
setlocal
rem SAM Runway launcher: double-click me. Starts the local server and opens the dashboard in your browser.
cd /d "%~dp0"
title SAM Runway
echo.
echo   Starting SAM Runway ...
echo.

rem 1) A virtual environment in the app folder
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" "%~dp0server\app.py" serve %*
    goto done
)

rem 2) The Python launcher "py"
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0server\app.py" serve %*
    goto done
)

rem 3) "python" on PATH
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    python "%~dp0server\app.py" serve %*
    goto done
)

echo   ============================================================
echo    Python 3.10 or newer was not found.
echo    Install it from https://www.python.org/downloads/ and tick
echo    "Add python.exe to PATH", then double-click this file again.
echo    The dashboard also needs: pip install openpyxl
echo   ============================================================
echo.
pause
goto end

:done
echo.
echo   The dashboard server has stopped. Press any key to close this window.
pause >nul

:end
endlocal
