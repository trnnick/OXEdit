@echo off
rem Runs the test suite (needs the sample saves and the Game\ and Mods\ folders, see README).
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
.venv\Scripts\python -m oxedit.tests.test_core
