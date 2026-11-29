@echo off
rem Full watchdog that NEVER locks; shows what it would do. Quit from the tray icon.
"%~dp0..\.venv\Scripts\python.exe" -m presence_watchdog run --dry-run --verbose
pause
