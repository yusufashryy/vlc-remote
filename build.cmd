@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || exit /b 1
.venv\Scripts\python -m pip install -r requirements.txt pyinstaller || exit /b 1
.venv\Scripts\python -m unittest || exit /b 1
.venv\Scripts\python -m PyInstaller --clean --onefile --name VLCRemote bot.py || exit /b 1
copy /Y config.example.json dist\
copy /Y README.md dist\
