@echo off
rem Builds dist\OXEdit.exe (one self-contained file). Run from this folder.
rem What goes in (and what is left out to keep it small) is set in OXEdit.spec.
cd /d "%~dp0"
.venv\Scripts\python -m pip install -q -r requirements.txt pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean --workpath build OXEdit.spec
