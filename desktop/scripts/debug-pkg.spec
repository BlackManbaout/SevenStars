# -*- mode: python -*-
# 临时调试包：console=True 保留控制台，用于抓取后端启动 traceback。
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
PKG = os.path.join(ROOT, 'backend')

datas = [
    (os.path.join(PKG, 'templates'), 'templates'),
    (os.path.join(PKG, 'static', 'app.js'), 'static'),
    (os.path.join(PKG, 'static', 'style.css'), 'static'),
    (os.path.join(PKG, 'static', 'katex'), os.path.join('static', 'katex')),
    (os.path.join(PKG, 'static', 'vendor'), os.path.join('static', 'vendor')),
]

hidden = [
    'flask', 'jinja2', 'jinja2.ext', 'jinja2.utils', 'werkzeug', 'markupsafe',
    'itsdangerous', 'click', 'blinker',
    'PIL', 'PIL.Image', 'PIL.ImageOps',
    'diagnostics',
]

excludes = ['tkinter', 'numpy', 'pandas', 'matplotlib', 'PyInstaller', 'setuptools']

a = Analysis(
    [os.path.join(PKG, 'app.py')],
    pathex=[ROOT, PKG],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='SevenStarsBackendDebug',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    target_arch=None,
)
