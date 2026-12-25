@echo off
title TURBO Q - Laptop Server & UNO Q Bridge
cd /d "%~dp0"
echo Starting TURBO Q Server on http://localhost:8000 ...
start "" "http://localhost:8000"
python -u laptop_bridge.py
pause
