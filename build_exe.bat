@echo off
REM ActivityTracker exe ビルド用バッチ
REM 事前に: py -m pip install -r requirements.txt pyinstaller

echo === ActivityTracker EXE ビルド ===
py -m pip install -r requirements.txt
py -m pip install pyinstaller
py -m PyInstaller ActivityTracker.spec --noconfirm
echo.
echo 完了: dist\ActivityTracker.exe
pause
