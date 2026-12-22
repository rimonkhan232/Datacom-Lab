@echo off
cd /d %~dp0
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --onefile --windowed --name DataCommStudio --add-data "dcs;dcs" main.py
echo.
echo Done. Your program is dist\DataCommStudio.exe
pause
