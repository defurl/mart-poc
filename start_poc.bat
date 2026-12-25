@echo off
REM Z-Mart Demo POC launcher (cmd). Double-click or run: start_poc.bat
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PORT=8795

if not exist "data\store.db" (
  echo data\store.db not found - seeding synthetic data...
  python seed_data.py || (echo Seeding failed. & exit /b 1)
)

echo.
echo   Z-Mart Demo POC dashboard -^> http://127.0.0.1:%PORT%/#overview
echo   Press Ctrl+C in this window to stop the server.
echo.

start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:%PORT%/#overview"
python web_server.py --port %PORT%
endlocal
