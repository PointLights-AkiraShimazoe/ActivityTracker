# PyInstaller spec — exe ビルド設定
# 使い方: pyinstaller ActivityTracker.spec
# 生成物: dist/ActivityTracker.exe (単一exe・コンソール無し)

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=[
        'win32gui', 'win32process', 'win32api', 'win32event', 'winerror',
        'psutil', 'pystray._win32', 'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageTk',
        'matplotlib.backends.backend_tkagg',
        'matplotlib.backends.backend_pdf',
        # 遅延 import されるサブモジュールを明示的に同梱
        'tracker.config', 'tracker.database', 'tracker.monitor',
        'tracker.classifier', 'tracker.sync', 'tracker.team', 'tracker.report',
        'tracker.dashboard', 'tracker.popup', 'tracker.dialogs', 'tracker.theme',
        'tracker.icons', 'tracker.startup', 'tracker.util', 'tracker.app',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='ActivityTracker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    runtime_tmpdir=None,
    console=False,          # コンソール窓を出さない(バックグラウンド常駐)
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico',
)
