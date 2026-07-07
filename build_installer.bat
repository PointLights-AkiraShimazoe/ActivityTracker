@echo off
REM ActivityTracker インストーラーをローカルでビルド
REM 必要: Python 3.11+, Inno Setup 6 (https://jrsoftware.org/isdl.php)

echo === 依存インストール ===
py -m pip install -r requirements.txt
py -m pip install pyinstaller

echo === exe ビルド (PyInstaller) ===
py -m PyInstaller ActivityTracker.spec --noconfirm

echo === インストーラー ビルド (Inno Setup) ===
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" ActivityTracker.iss
if errorlevel 1 (
  echo.
  echo [!] ISCC.exe が見つかりません。Inno Setup 6 をインストールしてください:
  echo     https://jrsoftware.org/isdl.php
  pause
  exit /b 1
)

echo.
echo 完了: installer_output\ActivityTracker-Setup-0.1.1.exe
pause
