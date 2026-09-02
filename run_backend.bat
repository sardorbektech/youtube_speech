@echo off
title YouTube Uzbek Speaker - Backend Server
echo ====================================================
echo   YouTube Uzbek Speaker Backend Server ishga tushmoqda
echo   Manzil: http://127.0.0.1:8000
echo ====================================================
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000
pause
