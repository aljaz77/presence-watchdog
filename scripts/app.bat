@echo off
rem Open the Presence Watchdog app window.
start "" "%~dp0..\.venv\Scripts\pythonw.exe" -m presence_watchdog gui
