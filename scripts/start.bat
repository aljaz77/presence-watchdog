@echo off
rem Start protection in the background (tray icon, no window).
start "" "%~dp0..\.venv\Scripts\pythonw.exe" -m presence_watchdog run
