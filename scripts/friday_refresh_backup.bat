@echo off
title Nifty 200 Friday Refresh & Backup
cd /d "%~dp0.."

if not exist "data\backups" mkdir "data\backups"

echo ============================================================ >> "data\backups\friday_refresh.log"
echo [%date% %time%] Starting Friday Nifty 200 Refresh ^& Backup >> "data\backups\friday_refresh.log"
python cli.py friday-refresh >> "data\backups\friday_refresh.log" 2>&1
echo [%date% %time%] Finished with exit code %errorlevel% >> "data\backups\friday_refresh.log"
