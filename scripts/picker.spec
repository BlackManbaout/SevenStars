# -*- mode: python -*-
# PyInstaller 文件选择器守护进程 spec：随后端主包同目录分发，无控制台
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
APP_ICON = os.path.join(ROOT, 'shell', 'icon.ico')

a = Analysis(
    [os.path.join(ROOT, 'py', 'picker_daemon.py')],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=['tkinter', 'tkinter.filedialog'],
    excludes=['numpy', 'pandas', 'matplotlib', 'PIL'],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='picker_daemon',
    icon=APP_ICON,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)
