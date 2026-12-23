@echo off
rem No arguments: the desktop app. With arguments: the command line, e.g. run.bat <DCS URL>
set "PYTHONPATH=%~dp0"
if "%~1"=="" (
  "%~dp0.venv\Scripts\python.exe" -m gui.app
) else (
  "%~dp0.venv\Scripts\python.exe" -m service_notation_generator %*
)
