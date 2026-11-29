@echo off
rem Look through the cameras 5 times and show the decision. Never locks.
"%~dp0..\.venv\Scripts\python.exe" -m presence_watchdog check --count 5 --every 3
pause
