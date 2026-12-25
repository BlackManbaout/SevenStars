# -*- mode: python -*-
# PyInstaller 后端打包 spec：以 backend 基线底本收集前端与后端。
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
PKG = os.path.join(ROOT, 'backend')

# 只收集程序骨架与界面依赖；uploads(素材)、music(用户音乐) 为运行时可写数据，不打入包
datas = [
    (os.path.join(PKG, 'templates'), 'templates'),
    (os.path.join(PKG, 'static', 'app.js'), 'static'),
    (os.path.join(PKG, 'static', 'style.css'), 'static'),
    (os.path.join(PKG, 'static', 'theme'), os.path.join('static', 'theme')),
    (os.path.join(PKG, 'static', 'katex'), os.path.join('static', 'katex')),
    (os.path.join(PKG, 'static', 'fonts'), os.path.join('static', 'fonts')),
    (os.path.join(PKG, 'static', 'vendor'), os.path.join('static', 'vendor')),
]

hidden = [
    'flask', 'jinja2', 'jinja2.ext', 'jinja2.utils', 'werkzeug', 'markupsafe',
    'itsdangerous', 'click', 'blinker',
    'PIL', 'PIL.Image', 'PIL.ImageOps',
    'diagnostics', 'security', 'shell_native', 'translation', 'web_utils', 'core_utils', 'paths', 'software_scan', 'assets', 'datastore', 'documents', 'icon_extract', 'fs_scan', 'anim_assets', 'bp_notes', 'bp_reminders', 'bp_folders', 'bp_clipboard', 'bp_bookmarks', 'bp_music', 'bp_apps', 'bp_system', 'bp_shots', 'bp_flags', 'bp_status', 'bp_apilog', 'bp_translate', 'bp_update', 'bp_autostart', 'bp_backup', 'bp_shell', 'bp_static', 'bp_docs', 'bp_fs', 'bp_proxy', 'bp_open', 'bp_uploads',
]

# 主后端不使用 tkinter / 重型数据科学库，显式排除以瘦身（PIL 用于 exe 图标抽取，保留）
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

# onedir 模式：依赖随 exe 落到同目录，不再每次启动向 %TEMP% 解压并加载 python313.dll，
# 避免「Failed to load Python DLL ... python313.dll」弹窗与 _MEI 残留。
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SevenStarsBackend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,            # 关键：不弹出黑色 CMD 控制台
    disable_windowed_traceback=False,
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='SevenStarsBackend',
)
