@echo off
rem Runs the editor from source with the local virtual environment. Pass a save path to open it.
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
.venv\Scripts\python -m oxedit %*
