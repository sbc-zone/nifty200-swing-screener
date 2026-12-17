@echo off
title Nifty 200 Weekly Stock Screener
cd /d "%~dp0"

:: If already running on port 8501, just open the browser
netstat -ano | findstr ":8501 " | findstr "LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo Nifty 200 Stock Screener is already running at http://localhost:8501
    start "" "http://localhost:8501"
    exit /b 0
)

echo Starting Nifty 200 Weekly Stock Screener...
echo Keep this window open while using the app. Press Ctrl+C to stop.
echo.

python -m streamlit run streamlit_app.py --server.port 8501
if %errorlevel% neq 0 (
    echo.
    echo Failed to start Streamlit. Press any key to close.
    pause >nul
)
