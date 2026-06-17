@echo off
title UrbanFlow (with public ngrok tunnel)
cd /d "%~dp0"

echo ============================================
echo   Starting UrbanFlow + ngrok tunnel
echo ============================================
echo.
echo run.py starts the dashboard AND ngrok together.
echo The public mobile/remote URL will be printed
echo below once ngrok connects (a few seconds)...
echo.

venv\Scripts\python.exe run.py

pause
