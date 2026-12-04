import os
import ctypes
import threading
import sys
import time
import json
import uuid
import subprocess
import hashlib
import re
import shutil
import struct
import zipfile
import tempfile
import ssl
import urllib.request
import urllib.parse
import urllib.error
import socket
import webbrowser
from datetime import datetime
from flask import Flask, request, jsonify, render_template, Response, send_file

# 无控制台（windowed 打包）模式下 stdout/stderr 可能为 None，兜底到 devnull 避免写入崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')

if sys.stdout is not None and getattr(sys.stdout, 'encoding', None) != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        if sys.stderr is not None:
            sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

if getattr(sys, 'frozen', False):
    SCRIPT_DIR = os.path.dirname(sys.executable)
    RESOURCE_DIR = sys._MEIPASS  # 只读资源：templates / static / katex（解压临时区）
    # 可写数据落到便携目录（主程序同级根），整目录可拷贝迁移；只读介质再兜底 APPDATA
    _portable = os.environ.get('SEVEN_STARS_ROOT', '').strip()
    if not _portable or not os.path.isdir(_portable):
        # SCRIPT_DIR = <便携根>\resources\core，向上两级即便携根
        _portable = os.path.dirname(os.path.dirname(SCRIPT_DIR))
    try:
        os.makedirs(_portable, exist_ok=True)
        if not os.access(_portable, os.W_OK):
            raise OSError('portable root not writable')
        APP_ROOT = _portable
    except Exception:
        APP_ROOT = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'SevenStars')
        os.makedirs(APP_ROOT, exist_ok=True)
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_ROOT = os.path.dirname(SCRIPT_DIR)
    RESOURCE_DIR = SCRIPT_DIR
# 资源根：templates / static / data / backup 所在目录；BASE_DIR 作为既有资源路径基准别名
BASE_DIR = APP_ROOT
EXPLORER = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'explorer.exe')
# 本地后端端口：默认 5000，可用环境变量 SEVEN_STARS_PORT 覆盖，避免换机器端口冲突
try:
    PORT = int(os.environ.get('SEVEN_STARS_PORT', '5000') or '5000')
except (TypeError, ValueError):
    PORT = 5000
# 监听地址：默认仅本机回环（网页版只在本机浏览器使用）；可用环境变量 SEVEN_STARS_HOST 覆盖
HOST = os.environ.get('SEVEN_STARS_HOST', '127.0.0.1').strip() or '127.0.0.1'

def _pick_server_port(preferred):
    """bind 前探测端口是否可用；默认端口被占则顺延候选段，避免启动即端口冲突。"""
    import socket
    candidates = [preferred] + [p for p in range(5050, 5060) if p != preferred]
    for p in candidates:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((HOST, p)); s.close()
            return p
        except OSError:
            continue
    return preferred

# 本地版本号（语义版本 major.minor.patch）；更新清单地址可经环境变量覆盖，留空则不做远端检查
VERSION = "1.0.3"
UPDATE_MANIFEST_URL = os.environ.get('SEVEN_STARS_UPDATE_URL', '').strip()

DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)
BACKUP_DIR = os.path.join(BASE_DIR, 'backup')
os.makedirs(BACKUP_DIR, exist_ok=True)
DATA_FILE = os.path.join(DATA_DIR, 'data.json')
API_LOG_FILE = os.path.join(DATA_DIR, 'api_log.json')
# 兼容旧版本：根目录下若还有 data.json / api_log.json，自动迁移到 data 文件夹
for _legacy, _target in ((os.path.join(BASE_DIR, 'data.json'), DATA_FILE),
                         (os.path.join(BASE_DIR, 'api_log.json'), API_LOG_FILE)):
    if os.path.exists(_legacy) and not os.path.exists(_target):
        try:
            import shutil as _shutil
            _shutil.move(_legacy, _target)
        except Exception:
            pass
UPLOAD_DIR = os.path.join(BASE_DIR, 'static', 'uploads')
WALLPAPER_DIR = os.path.join(UPLOAD_DIR, 'wallpaper')
WALLPAPER_H264_DIR = os.path.join(UPLOAD_DIR, 'wallpaper_h264')
AVATAR_DIR = os.path.join(UPLOAD_DIR, 'avatar')
AVATAR_HISTORY_DIR = os.path.join(UPLOAD_DIR, 'avatar_history')
COVER_DIR = os.path.join(UPLOAD_DIR, 'cover')
# 每个应用独立的封面历史目录：cover/apps/<app_id>/，存放该应用挑选/裁剪过的封面
COVER_APPS_DIR = os.path.join(COVER_DIR, 'apps')
AUDIO_DIR = os.path.join(UPLOAD_DIR, 'audio')
SHOT_DIR = os.path.join(UPLOAD_DIR, 'screenshots')
MUSIC_DIR = os.path.join(BASE_DIR, 'static', 'music')
# 可替换启动器图标目录：icon.png / icon.ico 为当前生效产物，固定留在 ico 根目录；
# 类型文件夹 icon/ 内 files 放候选图片、history 放选用过的历史副本。
ICON_DIR = os.path.join(BASE_DIR, 'static', 'ico')
ICON_TYPE_DIR = os.path.join(ICON_DIR, 'icon')
# 图标候选库目录：用户放入 png/jpg/webp/bmp 图片，后端扫描列出供挑选裁剪
ICON_LIBRARY_DIR = os.path.join(ICON_TYPE_DIR, 'files')
# 品牌动画类型文件夹：files 存当前正片 mp4/webm/gif，cover 存截取的封面帧
ANIM_DIR = os.path.join(ICON_DIR, 'anim')
ANIM_ICON_DIR = os.path.join(ANIM_DIR, 'files')
ANIM_COVER_DIR = os.path.join(ANIM_DIR, 'cover')
# 图标 / 动画历史留痕目录：选用过的素材复制一份留档，候选库原文件保留不动
ICO_HISTORY_DIR = os.path.join(ICON_TYPE_DIR, 'history')
ANIM_HISTORY_DIR = os.path.join(ANIM_DIR, 'history')
# 历史库内部细分：files 存历史正片副本，cover 存历史封面副本，与当前库结构一一对应
ANIM_HISTORY_VIDEO_DIR = os.path.join(ANIM_HISTORY_DIR, 'files')
ANIM_HISTORY_COVER_DIR = os.path.join(ANIM_HISTORY_DIR, 'cover')
# 散落的 .bak 旧备份归档目录
ICON_BACKUP_DIR = os.path.join(ICON_DIR, 'backup')
ANIM_EXT = {'mp4', 'webm', 'gif'}
os.makedirs(MUSIC_DIR, exist_ok=True)
os.makedirs(ICON_DIR, exist_ok=True)
os.makedirs(ICON_TYPE_DIR, exist_ok=True)
os.makedirs(ICON_LIBRARY_DIR, exist_ok=True)
os.makedirs(ICO_HISTORY_DIR, exist_ok=True)
os.makedirs(ANIM_DIR, exist_ok=True)
os.makedirs(ANIM_ICON_DIR, exist_ok=True)
os.makedirs(ANIM_COVER_DIR, exist_ok=True)
os.makedirs(ANIM_HISTORY_DIR, exist_ok=True)
os.makedirs(ANIM_HISTORY_VIDEO_DIR, exist_ok=True)
os.makedirs(ANIM_HISTORY_COVER_DIR, exist_ok=True)
os.makedirs(ICON_BACKUP_DIR, exist_ok=True)
os.makedirs(COVER_APPS_DIR, exist_ok=True)


def _migrate_legacy_ico_layout():
    """把旧版平铺布局的素材搬到方案 A 新结构；目标已存在同名文件则跳过，不覆盖。"""
    import shutil as _shutil

    def _move_files(src, dst, exts=None):
        if not os.path.isdir(src):
            return
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
            return
        os.makedirs(dst, exist_ok=True)
        for fn in os.listdir(src):
            fp = os.path.join(src, fn)
            if not os.path.isfile(fp):
                continue
            if exts is not None and fn.rsplit('.', 1)[-1].lower() not in exts:
                continue
            target = os.path.join(dst, fn)
            if os.path.exists(target):
                continue
            try:
                _shutil.move(fp, target)
            except Exception:
                pass

    # 图标候选：旧 ico/library → icon/files
    _move_files(os.path.join(ICON_DIR, 'library'), ICON_LIBRARY_DIR)
    # 图标历史：旧 ico/history → icon/history
    _move_files(os.path.join(ICON_DIR, 'history'), ICO_HISTORY_DIR)
    # 动画历史正片：旧 anim/history/anim → anim/history/files
    _move_files(os.path.join(ANIM_HISTORY_DIR, 'anim'), ANIM_HISTORY_VIDEO_DIR)
    # 动画当前正片：旧 anim 根直属正片 → anim/files（封面/历史子目录为目录，不动）
    _move_files(ANIM_DIR, ANIM_ICON_DIR, exts=ANIM_EXT)
    # 散落的 .bak 旧备份 → backup
    if os.path.isdir(ICON_DIR):
        for fn in os.listdir(ICON_DIR):
            fp = os.path.join(ICON_DIR, fn)
            if os.path.isfile(fp) and '.bak' in fn:
                target = os.path.join(ICON_BACKUP_DIR, fn)
                if not os.path.exists(target):
                    try:
                        _shutil.move(fp, target)
                    except Exception:
                        pass


_migrate_legacy_ico_layout()

# 办公区文档白名单扩展名
DOC_EXT = {'.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.txt', '.md'}

# 文档扫描时直接下钻跳过的目录：依赖 / 缓存 / 通讯软件缓存 / 打包产物 / 素材库，避免许可证、缓存 readme 灌入办公区
_DOC_SCAN_NOISE = {
    '.venv', 'venv', 'env', 'node_modules', 'appdata', '.git', '__pycache__',
    'site-packages', 'onedrive', '.cache', '.vscode', '.idea', '$recycle.bin',
    'windows', 'system32', 'winsxs', '.mypy_cache', '.pytest_cache', 'dist-info',
    'dist', 'build_work', 'build', 'backup', 'obj', 'target', 'vendor', 'packages',
    'tencent files', 'wechat files', 'wxwork', 'gloss mod manager', 'rainmeter',
    'uploads', 'wallpaper', 'wallpaper_h264', 'avatar', 'avatar_history', 'cover',
    'audio', 'screenshots', 'music', 'data', 'logs', '.npm', '.next', '.gradle',
    'src', 'resources',
    'lang', 'langs', 'locale', 'locales', 'i18n', 'languages',
    'templates', 'template', 'help', 'helps', 'licenses', 'license', 'licence',
    'doc', 'docs', 'memory', 'manual', 'documentation',
    'public', 'assets', 'static', 'examples', 'example', 'samples', 'sample',
    'config', 'configs', 'web', 'webapp', 'frontend', 'dist', 'vendor',
    # 游戏 / 程序运行数据目录
    'streamingassets', 'plugins', 'plugin', 'qtsdatafolder', 'miscexport', 'export',
    'wxq_data', 'miniworld', 'my games', 'mingw32', 'mingw', 'runtime',
    'extensions', 'helpers', 'pfiles64', 'tableobfuscator',
}

# 文件名级无关文档：软件自带的说明 / 许可 / 示例 / 测试报告等，扫描时直接不收
_DOC_FILE_NOISE_FULL = {'robots.txt', 'copying', 'notice'}
_DOC_FILE_NOISE_PREFIX = (
    'readme', 'license', 'licence', 'changelog', 'changes', 'news', 'copyright',
    'authors', 'contributors', 'credits', 'thanks', 'install', 'installing',
    'faq', 'todo', 'release', 'notice', 'copying', 'requirements',
)
_DOC_FILE_NOISE_SUBSTR = ('测活', '致谢', '免责', '署名', '更新日志', '版本说明', '原作者', '贡献者')

def _user_doc_roots():
    """用户自建文档所在目录前缀：用户主目录、桌面、文档、下载。"""
    up = os.environ.get('USERPROFILE', '')
    roots = [up, os.path.join(up, 'Desktop'), os.path.join(up, 'Documents'), os.path.join(up, 'Downloads')]
    return [os.path.normcase(os.path.normpath(r)) for r in roots if r]

def _in_user_doc_dir(path):
    np = os.path.normcase(os.path.normpath(path or ''))
    return any(np == r or np.startswith(r + os.sep) for r in _user_doc_roots())

def _doc_is_noise(fp, fn):
    """判定扫描到的文档是否为软件自带无关文件：说明/许可/测试报告，或位于程序/软件目录而非用户文档区。"""
    low = (fn or '').lower()
    if low in _DOC_FILE_NOISE_FULL:
        return True
    stem = os.path.splitext(low)[0]
    if stem.startswith(_DOC_FILE_NOISE_PREFIX):
        return True
    if any(bad in stem for bad in _DOC_FILE_NOISE_SUBSTR):
        return True
    parts = [p.lower() for p in os.path.normpath(fp).split(os.sep)]
    if any(p in _DOC_SCAN_NOISE for p in parts):
        return True
    # 不在用户文档目录（桌面/文档/下载/主目录）下的，视为软件 / 游戏自带文件
    if not _in_user_doc_dir(fp):
        return True
    return False

ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'mp4', 'webm', 'mp3', 'flac', 'wav', 'm4a', 'ogg'}
os.makedirs(UPLOAD_DIR, exist_ok=True)
for _d in (WALLPAPER_DIR, WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR, COVER_DIR, AUDIO_DIR, SHOT_DIR):
    os.makedirs(_d, exist_ok=True)

_UPLOAD_SUBDIR = {'wallpaper': WALLPAPER_DIR, 'avatar': AVATAR_DIR, 'audio': AUDIO_DIR, 'shot': SHOT_DIR}
_VIDEO_EXT = {'.mp4', '.webm'}
_AUDIO_EXT = {'.mp3', '.flac', '.wav', '.m4a', '.ogg'}

def _subdir_for(kind, ext):
    """按调用类型优先，其次按扩展名兜底归类到子目录。"""
    if kind in _UPLOAD_SUBDIR:
        return _UPLOAD_SUBDIR[kind]
    if ext in _VIDEO_EXT:
        return WALLPAPER_DIR
    if ext in _AUDIO_EXT:
        return AUDIO_DIR
    return AVATAR_DIR

# ===== 可移植路径解析 =====
# 整合包标志性子目录；某目录下出现 ≥2 个 marker 才判定为整合包根，避免把单一软件安装目录误判。
_PKG_MARKERS = ('GitHub软件', 'ShareX', 'MusicFree', 'Kazumi', 'mpv', 'IDM',
                'qBittorrent', 'Honeyview', 'Pot', 'Paperlib', 'SumatraPDF',
                'YACReader', 'ThoriumReader', 'Upscayl', 'RePKG', 'RePKG-GUI',
                'MoonlightWeb', '7-Zip')

_drives_cache = {'ts': 0, 'val': []}

def _existing_drives():
    """动态枚举本机真实存在的盘符根目录（不存在的盘自动跳过）；30 秒短缓存避免一次寻路重复遍历。"""
    now = time.time()
    if now - _drives_cache['ts'] < 30 and _drives_cache['val']:
        return _drives_cache['val']
    import string as _string
    val = [d + ':\\' for d in _string.ascii_uppercase if os.path.isdir(d + ':\\')]
    _drives_cache['ts'] = now
    _drives_cache['val'] = val
    return val

# 系统安装/用户目录黑名单：这些目录下偶尔会装到一两个同名软件，不能当成整合包根。
_SYS_DIR_NAMES = {'program files', 'program files (x86)', 'windows', 'programdata',
                  'users', 'appdata', '$recycle.bin', 'common files', 'documents and settings'}
# 整合包标识文件：目录内出现任一即视为便携整合包，可放宽 marker 数量要求。
_PKG_MARKER_FILES = ('说明.txt', '整合包说明.md', '整理清单.md', '功能缺口与推荐清单.md', 'index.html')

def _scan_pkg_roots():
    """在各存在盘符浅层扫描含多个 marker 子目录的整合包根目录（只到盘根一级，不递归整盘）。"""
    scored = []
    def consider(full, hits):
        if os.path.basename(full).lower() in _SYS_DIR_NAMES:
            return
        has_marker_file = any(os.path.exists(os.path.join(full, f)) for f in _PKG_MARKER_FILES)
        if hits >= 3 or (hits >= 2 and has_marker_file):
            scored.append((hits, full))
    parent = os.path.dirname(BASE_DIR)
    try:
        ph = sum(os.path.isdir(os.path.join(parent, m)) for m in _PKG_MARKERS)
        consider(parent, ph)
    except Exception:
        pass
    for drv in _existing_drives():
        try:
            for name in os.listdir(drv):
                full = os.path.join(drv, name)
                if os.path.isdir(full) and not os.path.islink(full):
                    hits = sum(os.path.isdir(os.path.join(full, m)) for m in _PKG_MARKERS)
                    consider(full, hits)
        except Exception:
            continue
    scored.sort(key=lambda x: -x[0])
    roots = []
    for _, d in scored:
        if os.path.normcase(d) not in [os.path.normcase(x) for x in roots]:
            roots.append(d)
    return roots

# 全部候选整合包根（含主根），供路径解析 / 重定位 / 目录扫描兜底使用。
_PKG_EXTRA_ROOTS = _scan_pkg_roots()

def _detect_pkg_root():
    env = os.environ.get('SEVEN_STARS_ROOT', '').strip()
    if env and os.path.isdir(env):
        return env
    if _PKG_EXTRA_ROOTS:
        return _PKG_EXTRA_ROOTS[0]
    return BASE_DIR

PKG_ROOT = _detect_pkg_root()

# 历史旧包根（迁移 / 换机前曾放置整套便携软件的目录），用于兼容 data.json 里残留的旧绝对路径。
# 默认留空，不把旧机器盘符写进可移植包；如需兼容旧目录，可经环境变量 STARS_LEGACY_ROOTS 以分号分隔补充，
# 不存在的目录在 _existing_legacy_roots() 中会自动跳过。
_LEGACY_ROOTS = [p.strip() for p in os.environ.get('STARS_LEGACY_ROOTS', '').split(';') if p.strip()]


def _existing_legacy_roots():
    """规范化去重后，返回本机真实存在的历史包根目录（不含当前 PKG_ROOT / BASE_DIR）。"""
    out = []
    skip = {os.path.normcase(os.path.normpath(PKG_ROOT)), os.path.normcase(os.path.normpath(BASE_DIR))}
    for leg in _LEGACY_ROOTS:
        if not leg:
            continue
        norm = os.path.normcase(os.path.normpath(leg))
        if norm in skip:
            continue
        if os.path.isdir(leg) and norm not in [os.path.normcase(x) for x in out]:
            out.append(os.path.normpath(leg))
    return out

# 失效路径重定位缓存：原路径 -> (结果, 过期时间戳)。命中成功缓存长 TTL，未命中短 TTL 后重新扫描，
# 避免换盘后首轮未就绪被永久固化为 None（旧版未命中也永久缓存，是搬家后再也找不到的主因之一）。
_RELO_HIT_TTL = 600
_RELO_MISS_TTL = 60
_relo_cache = {}

def _relo_cache_get(p):
    hit = _relo_cache.get(p)
    if hit is None:
        return None, False
    result, exp = hit
    if time.time() < exp:
        return result, True
    _relo_cache.pop(p, None)
    return None, False

def _relo_cache_put(p, result):
    ttl = _RELO_HIT_TTL if result else _RELO_MISS_TTL
    _relo_cache[p] = (result, time.time() + ttl)

# 包根扫描时间戳：进程启动扫一次，重定位兜底前距上次超过 5 分钟才补扫一次（运行中挂载新盘/目录改名后可识别新根）
_pkg_roots_ts = time.time()

def _refresh_pkg_roots(force=False):
    global _PKG_EXTRA_ROOTS, _pkg_roots_ts
    now = time.time()
    if not force and now - _pkg_roots_ts < 300:
        return
    try:
        _PKG_EXTRA_ROOTS = _scan_pkg_roots()
    except Exception:
        pass
    _pkg_roots_ts = now

def _common_search_roots():
    """常见安装 / 用户目录作为挪盘搜索范围（不存在的跳过），不递归整盘。"""
    roots = []
    def add(d):
        if d and os.path.isdir(d):
            if os.path.normcase(d) not in [os.path.normcase(x) for x in roots]:
                roots.append(d)
    add(PKG_ROOT); add(BASE_DIR)
    for ext in _PKG_EXTRA_ROOTS:
        add(ext)
    for leg in _existing_legacy_roots():
        add(leg)
    up = os.environ.get('USERPROFILE')
    if up:
        add(up); add(os.path.join(up, 'Desktop')); add(os.path.join(up, 'Downloads'))
    add(os.environ.get('LOCALAPPDATA')); add(os.environ.get('APPDATA'))
    # 动态枚举本机存在的驱动器，不写死盘符；不存在的盘直接跳过
    import string as _string
    for d in _string.ascii_uppercase:
        base = d + ':\\'
        if not os.path.isdir(base):
            continue
        add(os.path.join(base, 'Program Files'))
        add(os.path.join(base, 'Program Files (x86)'))
        add(os.path.join(base, 'SteamLibrary', 'steamapps', 'common'))
        add(os.path.join(base, 'steam', 'steamapps', 'common'))
    return roots

def _drive_parent_dirs(parent):
    """盘根下与原上级目录同名的一层目录，覆盖整目录跨盘搬家；不递归整盘。"""
    out = []
    if not parent: return out
    for base in _existing_drives():
        try:
            for name in os.listdir(base):
                full = os.path.join(base, name)
                if os.path.isdir(full) and name.lower() == parent.lower():
                    out.append(full)
        except Exception:
            continue
    return out

def _drive_roots():
    """存在的盘符根，供盘根浅层改名兜底扫描；不递归整盘。"""
    return [d.rstrip(os.sep) + os.sep for d in _existing_drives()]

def _walk_limited(root, maxdepth, cap=3000, noise=None):
    root = root.rstrip(os.sep)
    if len(root) == 2 and root[1] == ':': root += os.sep
    if not os.path.isdir(root): return
    noise = {n.lower() for n in (noise or [])}
    base = root.count(os.sep); n = 0
    for dirpath, dirs, files in os.walk(root):
        n += 1
        if n > cap: dirs[:] = []; continue
        if noise:
            dirs[:] = [d for d in dirs if d.lower() not in noise and not os.path.islink(os.path.join(dirpath, d))]
        depth = dirpath.count(os.sep) - base
        if depth >= maxdepth: dirs[:] = []
        yield dirpath, files

def _in_pkg_root(path):
    """路径是否落在当前包根 / 启动器目录 / 其他候选包根内（包根内命中优先）。"""
    bases = [PKG_ROOT, BASE_DIR] + _PKG_EXTRA_ROOTS
    nc = os.path.normcase(path)
    return any(b and nc.startswith(os.path.normcase(b) + os.sep) for b in bases)

def _pick_relocatable(seen):
    """seen: {normcase路径: tier}；按 tier（同名上级目录优先）→ 是否包根内 → 路径更浅 排序取最优。"""
    if not seen:
        return None
    items = list(seen.items())
    def rank(item):
        cand, tier = item
        return (tier, 0 if _in_pkg_root(cand) else 1, cand.count(os.sep))
    items.sort(key=rank)
    return items[0][0]

# ===== 注册表定位源：App Paths / Uninstall 项（失效程序优先按注册表定位） =====
_OFFICE_KEYWORDS = (
    'word', 'excel', 'powerpoint', 'powerpnt', 'ppt', 'office', 'wps', 'wpp',
    'pdf', 'acrobat', 'reader', 'adobe', 'foxit', '福昕', '阅读器',
    '记事本', 'notepad', '写字板', 'wordpad', 'onenote', 'visio', 'project',
    'outlook', '邮件', 'mail', '钉钉', 'dingtalk', '企业微信', 'wecom', '飞书',
    'feishu', 'lark', '笔记', 'note', 'obsidian', 'notion', '有道', '词典',
    '翻译', 'translate', 'libreoffice', 'calc', 'impress', 'draw.io', '数图',
)
_OFFICE_EXCLUDE = ('uninstall', 'uninst', 'setup', 'install', 'installer', 'update', 'updater',
    'upgrade', 'register', 'unregister', 'vc_redist', 'vcredist', 'msvcp', 'dotnet', 'runtime',
    'ffmpeg', 'broker', 'helper', '卸载', '绿化', '注册', 'crash', 'report', 'feedback', 'crashpad',
    'clicktorun', 'setlang', 'officeclicktorun', '手册', 'manual', 'documentation', '文档', '笔记',
    'readme', 'redist', 'telemetry', 'crashhandler', 'leasdytile')
# 主流网盘 / 云盘客户端关键词（匹配显示名与可执行文件名，小写）
_NETDISK_KEYWORDS = (
    'baidunetdisk', 'baidu netdisk', 'baiduyun', '百度网盘', '百度云盘', '百度云',
    'alipan', 'aliyundrive', '阿里云盘', '阿里网盘',
    'quark', '夸克网盘', '夸克云盘',
    'thunder', 'xunlei', '迅雷', '迅雷网盘', '迅雷云盘', '雷电云盘',
    'weiyun', '微云',
    'ctyun', 'ecloud', '天翼云盘', '天翼云',
    '115网盘', '115云盘', 'u115', '115netdisk',
    'lanzou', 'lanzoucloud', '蓝奏云',
    'onedrive', 'one drive',
    'googledrive', 'google drive', 'drive file stream',
    'nutstore', 'jianguoyun', '坚果云',
    'andrive', '移动云盘',
)
# 网盘附属进程 / 启动器壳排除词（只看文件名与显示名，避免误杀安装目录）
_NETDISK_EXCLUDE = ('uninstall', 'uninst', 'setup', 'install', 'installer', 'update', 'updater',
    'upgrade', 'register', 'helper', 'broker', 'crash', 'report', 'feedback', 'crashpad',
    '.app.', 'start', 'launcher', 'shellext', 'telemetry', 'crashhandler', 'repair')
_EXEC_EXTS = {'.exe', '.bat', '.cmd'}
def _is_executable_path(p):
    return os.path.splitext(p or '')[1].lower() in _EXEC_EXTS
# 重定位寻路时排除的依赖 / 缓存 / 素材 / 自带语言目录，避免误中这些目录内的同名可执行文件；
# 注意不排除 resources / bin / lib / data 等可能存放主程序的目录。
_RELO_NOISE = {
    '.venv', 'venv', 'env', 'node_modules', 'site-packages', 'appdata', '.git',
    '__pycache__', '.mypy_cache', '.pytest_cache', '.cache', '.npm', '.next', '.gradle',
    'dist-info', 'obj', 'target', 'vendor', 'packages', 'redist', 'redistributable',
    'runtime', 'vcredist', 'vc_redist', 'crashpad', 'crash', 'crashhandler', 'logs',
    'lang', 'langs', 'locale', 'locales', 'i18n', 'languages', 'templates', 'template',
    'help', 'helps', 'licenses', 'license', 'licence', 'doc', 'docs', 'documentation',
    'manual', 'memory', 'uninstall', 'uninst', 'update', 'updater', 'upgrade',
    'wechat files', 'tencent files', 'wxwork', 'screenshots', 'avatar', 'uploads',
}
_reg_cache = {}
# exe 图标按规范化路径缓存：同一进程内重复扫描不重复生成封面 png
_exe_icon_cache = {}

def _split_display_icon(value):
    """从 DisplayIcon 值剥出可执行文件路径：支持 'C:\\a.exe,0'、带引号；dll/ico 降级返回空。"""
    if not value: return ''
    v = str(value).strip().strip('"').strip("'")
    v = re.sub(r',\s*\d+\s*$', '', v).strip().strip('"').strip("'")
    if not v: return ''
    if os.path.splitext(v)[1].lower() in ('.exe', '.bat', '.cmd', '.lnk'):
        return v
    return ''

def _reg_app_paths():
    """枚举 App Paths 注册表：{exe 小写名: 全路径}，仅保留存在的文件。"""
    out = {}
    try:
        import winreg
        sub = r'Software\Microsoft\Windows\CurrentVersion\App Paths'
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                root = winreg.OpenKey(hive, sub)
            except OSError:
                continue
            try:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        k = winreg.OpenKey(root, name)
                        try:
                            default, _ = winreg.QueryValueEx(k, None)
                        except OSError:
                            default = ''
                        winreg.CloseKey(k)
                        if default and os.path.exists(default):
                            out[name.lower()] = default
                    except OSError:
                        continue
            finally:
                winreg.CloseKey(root)
    except Exception:
        pass
    return out

def _reg_uninstall_programs():
    """遍历卸载注册表项，返回 [{name, exe, location}]；exe 取自 DisplayIcon。"""
    out, seen = [], set()
    try:
        import winreg
        hives = [
            (winreg.HKEY_LOCAL_MACHINE, r'Software\Microsoft\Windows\CurrentVersion\Uninstall'),
            (winreg.HKEY_LOCAL_MACHINE, r'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
            (winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall'),
        ]
        for hive, sub in hives:
            try:
                root = winreg.OpenKey(hive, sub)
            except OSError:
                continue
            try:
                i = 0
                while True:
                    try:
                        kname = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        k = winreg.OpenKey(root, kname)
                        def _val(n):
                            try:
                                v, _ = winreg.QueryValueEx(k, n); return v or ''
                            except OSError:
                                return ''
                        name = _val('DisplayName'); icon = _val('DisplayIcon'); loc = _val('InstallLocation')
                        winreg.CloseKey(k)
                        if not name: continue
                        nc = os.path.normcase(name)
                        if nc in seen: continue
                        seen.add(nc)
                        out.append({'name': name, 'exe': _split_display_icon(icon), 'location': loc})
                    except OSError:
                        continue
            finally:
                winreg.CloseKey(root)
    except Exception:
        pass
    return out

def _reg_app_paths_cached():
    if 'ap' not in _reg_cache: _reg_cache['ap'] = _reg_app_paths()
    return _reg_cache['ap']

def _reg_uninstall_cached():
    if 'un' not in _reg_cache: _reg_cache['un'] = _reg_uninstall_programs()
    return _reg_cache['un']

def _reg_locate_by_name(fn):
    """按 exe 名优先查注册表定位可执行文件；未命中返回 None，交回文件系统扫描。"""
    if not fn: return None
    fn_low = fn.lower()
    hit = _reg_app_paths_cached().get(fn_low)
    if hit and os.path.exists(hit): return hit
    for prog in _reg_uninstall_cached():
        exe = prog.get('exe') or ''
        if exe and os.path.normcase(os.path.basename(exe).lower()) == fn_low and os.path.exists(exe):
            return exe
        loc = prog.get('location') or ''
        if loc and os.path.isdir(loc):
            cand = os.path.join(loc, fn)
            if os.path.isfile(cand) and _is_executable_path(cand): return cand
            # 主程序位于二级子目录（如 bin / app）或目录被重命名时，浅层递归补找同名可执行
            for dirpath, files in _walk_limited(loc, 2, noise=_RELO_NOISE):
                hit = next((f for f in files if f.lower() == fn_low and _is_executable_path(f)), None)
                if hit:
                    return os.path.join(dirpath, hit)
    return None

def _is_office_program(name, path):
    """按显示名/可执行文件名判定办公类程序；仅可执行文件。
    排除词只看文件名与显示名，避免误杀安装目录路径（如 ...\\Install\\xxx.exe）。"""
    if path and not _is_executable_path(path): return False
    base = os.path.basename(path or '').lower()
    name_l = (name or '').lower()
    if any(w in base or w in name_l for w in _OFFICE_EXCLUDE): return False
    hay = name_l + ' ' + base
    return any(k in hay for k in _OFFICE_KEYWORDS)

def _is_netdisk_program(name, path):
    """按显示名/可执行文件名判定网盘 / 云盘客户端；仅可执行文件，排除附属进程与启动器壳。"""
    if path and not _is_executable_path(path): return False
    base = os.path.basename(path or '').lower()
    name_l = (name or '').lower()
    if any(w in base or w in name_l for w in _NETDISK_EXCLUDE): return False
    hay = name_l + ' ' + base
    return any(k in hay for k in _NETDISK_KEYWORDS)

def _relocate_executable(p):
    """原路径失效时，按文件名（优先同上级目录名）在有限目录内重定位；多命中按规则自动取最优一条。"""
    if not p: return None
    fn = os.path.basename(p)
    if not fn or fn in ('.', '..'): return None
    cached, ok = _relo_cache_get(p)
    if ok:
        return cached
    _refresh_pkg_roots()
    # 优先注册表定位：App Paths / Uninstall DisplayIcon 命中即采用，未命中再回退文件系统扫描
    reg_hit = _reg_locate_by_name(fn)
    if reg_hit:
        _relo_cache_put(p, reg_hit)
        return reg_hit
    parent = os.path.basename(os.path.dirname(p))
    fn_low = fn.lower()
    seen = {}
    def add(cand, tier):
        nc = os.path.normcase(cand)
        if nc not in seen or tier < seen[nc]:
            seen[nc] = tier
    # 第 0 轮：保留原盘符之后的完整多级目录结构，在各盘根 / 包根下直拼（整目录跨盘搬家，最准最快）
    _, rel = os.path.splitdrive(p)
    rel = rel.lstrip(os.sep)
    if rel:
        for drv in _existing_drives():
            cand = os.path.join(drv, rel)
            if os.path.exists(cand):
                add(cand, 0)
        for leg in _PKG_EXTRA_ROOTS + _existing_legacy_roots():
            cand = os.path.join(leg, rel)
            if os.path.exists(cand):
                add(cand, 0)
    def scan(root, depth, tier):
        try:
            for dirpath, files in _walk_limited(root, depth, noise=_RELO_NOISE):
                hit = next((f for f in files if f.lower() == fn_low and _is_executable_path(f)), None)
                if hit:
                    cand = os.path.join(dirpath, hit)
                    t = tier if os.path.basename(dirpath).lower() == parent.lower() else tier + 1
                    add(cand, t)
        except Exception:
            return
    # 第一轮：盘根下与原上级同名的目录（整目录搬家，最快且最准），下钻两层子目录
    for root in _drive_parent_dirs(parent):
        scan(root, 3, 0)
    # 第二轮：各盘根一级目录（上级目录改名后落到盘根新建/改名文件夹），不深入二级
    for root in _drive_roots():
        scan(root, 1, 1)
    # 第三轮：常见安装 / 用户目录扫描，下钻四层覆盖多层文件夹内的主程序
    for root in _common_search_roots():
        scan(root, 4, 1)
    result = _pick_relocatable(seen)
    _relo_cache_put(p, result)
    return result

def _resolve_path(p):
    """把记录路径解析为当前机器上可用的绝对路径。
    - 绝对路径存在 → 原样返回；
    - 命中旧包根前缀 → 剥掉后在当前包根 / 旧包根下按相对路径重拼；
    - 绝对路径失效 → 在有限常见目录内按文件名搜索唯一命中；
    - 相对路径 → 依次按当前包根、程序目录、各历史旧包根拼接；
    - 全部不存在时返回按包根拼接的绝对路径（exists 判定为 False，不抛错）。"""
    if not p:
        return ''
    p = str(p).strip().strip('"').strip("'")
    roots = [PKG_ROOT, BASE_DIR] + _PKG_EXTRA_ROOTS + _existing_legacy_roots()
    if os.path.isabs(p):
        if os.path.exists(p):
            return p
        # 包根前缀搬家：剥掉旧根 / 候选整合包根 / 旧当前根后，在各候选根下重拼相对子路径
        prefix_roots = []
        for leg in _LEGACY_ROOTS + _PKG_EXTRA_ROOTS + [PKG_ROOT, BASE_DIR]:
            if leg and os.path.normcase(leg) not in [os.path.normcase(x) for x in prefix_roots]:
                prefix_roots.append(leg)
        for leg in prefix_roots:
            if p.lower() == leg.lower() or p.lower().startswith(leg.lower() + os.sep):
                rel = p[len(leg):].lstrip(os.sep)
                if rel:
                    for base in roots:
                        cand = os.path.join(base, rel)
                        if os.path.exists(cand):
                            return os.path.normpath(cand)
        relocated = _relocate_executable(p)
        if relocated:
            return relocated
        return p
    for base in roots:
        cand = os.path.join(base, p)
        if os.path.exists(cand):
            return os.path.normpath(cand)
    # 相对路径在各包根都拼不到（子目录改名 / 整目录挪走）：按文件名在有限目录内兜底重定位
    relocated = _relocate_executable(p)
    if relocated:
        return relocated
    return os.path.join(PKG_ROOT, p)

def _pkg_path_bases():
    """去重后的包内路径基准根：当前根 / 资源根 / 其他候选包根 / 历史旧包根。"""
    out = []
    for b in [PKG_ROOT, BASE_DIR] + _PKG_EXTRA_ROOTS + _existing_legacy_roots():
        if b and os.path.normcase(b) not in [os.path.normcase(x) for x in out]:
            out.append(os.path.normpath(b))
    return out

def _rel_if_pkg(rp):
    """若 rp 落在任一候选包根内，返回相对该根的相对路径；否则返回 None。"""
    if not rp or not os.path.isabs(rp):
        return None
    for base in _pkg_path_bases():
        if os.path.normcase(rp).startswith(os.path.normcase(base) + os.sep):
            return os.path.relpath(rp, base)
    return None

def _store_path(p):
    """落库前规范化：包内文件存相对路径（整合包可整体迁移），包外程序保留绝对路径。"""
    if not p:
        return ''
    raw = str(p).strip().strip('"').strip("'")
    rp = _resolve_path(raw)
    rel = _rel_if_pkg(rp)
    return rel if rel else raw

def _relocate_store(raw):
    """详情/列表解析：返回 (可用路径, 落库路径, 是否需要回写)。仅在解析到存在的新位置时标记回写。"""
    path = _resolve_path(raw)
    if path and os.path.isabs(path) and os.path.exists(path):
        new_store = _store_path(path)
        changed = bool(new_store) and os.path.normcase(new_store) != os.path.normcase(str(raw).strip())
        return path, new_store, changed
    return path, raw, False

def _find_ffmpeg():
    """探测可用 ffmpeg：包内 ShareX → PATH → 常见剪辑/IDE 自带目录；都未命中回退 PATH 名。"""
    cand = [_resolve_path(r"ShareX\ffmpeg.exe"), shutil.which('ffmpeg')]
    local = os.environ.get('LOCALAPPDATA', '')
    if local:
        jy = os.path.join(local, 'JianyingPro', 'Apps')
        if os.path.isdir(jy):
            try:
                for ver in os.listdir(jy):
                    cand.append(os.path.join(jy, ver, 'ffmpeg.exe'))
            except OSError:
                pass
        prog = os.path.join(local, 'Programs')
        if os.path.isdir(prog):
            try:
                for app in os.listdir(prog):
                    if app.upper().startswith('TRAE'):
                        cand.append(os.path.join(prog, app, 'resources', 'app', 'bin', 'ffmpeg.exe'))
            except OSError:
                pass
    for c in cand:
        if c and os.path.isfile(c):
            return c
    return 'ffmpeg'


FFMPEG = _find_ffmpeg()

REPKG = _resolve_path(r"RePKG\RePKG.exe")
if not os.path.exists(REPKG):
    REPKG = "RePKG.exe"

REPKG_GUI = _resolve_path(r"RePKG-GUI\RePKG-GUI.exe")
if not os.path.exists(REPKG_GUI):
    REPKG_GUI = ""

app = Flask(__name__, template_folder=os.path.join(RESOURCE_DIR, 'templates'), static_folder=os.path.join(RESOURCE_DIR, 'static'))
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True

RECOMMENDED = [
    {"id": "rec-bili",    "name": "哔哩哔哩网页版", "desc": "视频社区",       "url": "https://www.bilibili.com/"},
    {"id": "rec-netease", "name": "网易云音乐网页版", "desc": "音乐播放",     "url": "https://music.163.com/"},
    {"id": "rec-qqmusic", "name": "QQ音乐网页版",   "desc": "音乐播放",       "url": "https://y.qq.com/"},
    {"id": "rec-minesweeper", "name": "扫雷",       "desc": "Google 扫雷 · 免费嵌入", "url": "https://nite.games/embed/google-minesweeper"},
    {"id": "rec-spider",      "name": "蜘蛛纸牌",   "desc": "经典接龙 · 免费嵌入", "url": "https://www.cardgamenook.com/embed/spider-solitaire"},
    {"id": "rec-saltyleo",    "name": "SaltyLeo 书架", "desc": "电子书搜索 · 在线阅读", "url": "https://book.tstrs.me/"},
    {"id": "rec-doubao",      "name": "豆包", "desc": "AI 对话助手", "url": "https://www.doubao.com/chat/"},
    {"id": "rec-deepseek",    "name": "DeepSeek", "desc": "深度推理对话模型", "url": "https://chat.deepseek.com/"},
    {"id": "rec-qianwen",     "name": "通义千问", "desc": "阿里 AI 大模型", "url": "https://www.tongyi.com/qianwen/"},
    {"id": "rec-kimi",         "name": "Kimi", "desc": "长文本阅读与对话", "url": "https://kimi.moonshot.cn/"},
    {"id": "rec-workbuddy",    "name": "WorkBuddy", "desc": "腾讯 AI 办公工作台", "url": "https://www.workbuddy.cn/"},
    {"id": "rec-wolfram",      "name": "Wolfram Alpha", "desc": "符号计算·公式与单位转换", "url": "https://www.wolframalpha.com/"},
    {"id": "rec-symbolab",    "name": "Symbolab", "desc": "求导积分方程分步求解", "url": "https://www.symbolab.com/"},
    {"id": "rec-desmos",      "name": "Desmos", "desc": "函数绘图与表达式计算", "url": "https://www.desmos.com/"},
    {"id": "rec-youdao",      "name": "有道词典", "desc": "词典翻译", "url": "https://dict.youdao.com/"},
    {"id": "rec-iciba",       "name": "金山词霸", "desc": "词典翻译", "url": "https://www.iciba.com/"},
    {"id": "rec-fanyi",       "name": "百度翻译", "desc": "翻译工具", "url": "https://fanyi.baidu.com/"},
    {"id": "rec-zhihu",       "name": "知乎", "desc": "问答社区", "url": "https://www.zhihu.com/"},
    {"id": "rec-wanfang",     "name": "万方数据", "desc": "学术文献", "url": "https://www.wanfangdata.com.cn/"},
    {"id": "rec-cqvip",       "name": "维普期刊", "desc": "学术文献", "url": "https://qikan.cqvip.com/"},
    {"id": "rec-cnki",        "name": "中国知网", "desc": "学术文献", "url": "https://www.cnki.net/"},
    {"id": "rec-baike",       "name": "百度百科", "desc": "百科查询", "url": "https://baike.baidu.com/"},
    {"id": "rec-tieba",       "name": "百度贴吧", "desc": "社区论坛", "url": "https://tieba.baidu.com/"},
    {"id": "rec-kuaikan",     "name": "快看漫画", "desc": "漫画阅读", "url": "https://www.kuaikanmanhua.com/"},
    {"id": "rec-bilimanga",   "name": "哔哩漫画", "desc": "漫画阅读", "url": "https://manga.bilibili.com/"},
    {"id": "rec-dmzj",        "name": "动漫之家", "desc": "漫画阅读", "url": "https://www.dmzj.com/"},
    {"id": "rec-qqacg",       "name": "腾讯动漫", "desc": "漫画阅读", "url": "https://ac.qq.com/"},
    {"id": "rec-removebg",    "name": "remove.bg", "desc": "智能抠图去背景", "url": "https://www.remove.bg/zh"},
    {"id": "rec-canva",       "name": "Canva 可画", "desc": "在线设计作图", "url": "https://www.canva.cn/"},
    {"id": "rec-meitu",       "name": "美图秀秀网页版", "desc": "在线修图", "url": "https://xiuxiu.web.meitu.com/"},
    {"id": "rec-mailqq",      "name": "QQ邮箱", "desc": "网页邮箱", "url": "https://mail.qq.com/"},
    {"id": "rec-mail163",     "name": "网易邮箱", "desc": "网页邮箱", "url": "https://mail.163.com/"},
    {"id": "rec-mailgmail",    "name": "Gmail", "desc": "网页邮箱", "url": "https://mail.google.com/"},
    {"id": "rec-photopea",     "name": "Photopea", "desc": "在线图片编辑 · 类 PS", "url": "https://www.photopea.com/"}
]

SOFTWARE_LIST = [
    # 🎬 播放器
    {"id": "musicfree",    "name": "MusicFree",       "desc": "音乐播放器 · 已装 22 个插件",   "cat": "player",   "type": "exe",    "path": r"MusicFree\MusicFree.exe"},
    {"id": "kazumi",       "name": "Kazumi",          "desc": "番剧播放器 · 便携版",           "cat": "player",   "type": "exe",    "path": r"Kazumi\kazumi.exe"},
    {"id": "mpv",          "name": "mpv",             "desc": "本地万能播放器 · 内置 FFmpeg",   "cat": "player",   "type": "exe",    "path": r"mpv\mpv.exe"},
    {"id": "moonlightweb", "name": "MoonlightWeb",    "desc": "游戏串流客户端 0.4.3",          "cat": "player",   "type": "exe",    "path": r"MoonlightWeb\MoonlightWeb.exe"},
    # 🌐 影视服务
    {"id": "libretv",      "name": "LibreTV",         "desc": "影视聚合搜索 · 本地端口 18080", "cat": "service",  "type": "bat",    "path": r"GitHub软件\LibreTV\libretv\启动.bat",    "url": "http://127.0.0.1:18080"},
    {"id": "sourceapi",    "name": "LibreTV 源 API",  "desc": "本地源订阅服务 · 端口 18081",   "cat": "service",  "type": "bat",    "path": r"GitHub软件\LibreTV\源API\启动源API.bat", "url": "http://127.0.0.1:18081"},
    # ⬇️ 下载
    {"id": "idm",          "name": "IDM",             "desc": "Internet Download Manager",     "cat": "download", "type": "exe",    "path": r"IDM\IDMan.exe"},
    {"id": "qbittorrent",  "name": "qBittorrent",     "desc": "BT / 磁力下载 5.3.0",          "cat": "download", "type": "exe",    "path": r"qBittorrent\app\qbittorrent.exe"},
    # 🛠 开发 / 运行时
    {"id": "nodejs",       "name": "Nodejs",          "desc": "Node 运行时 v26.13.1",          "cat": "dev",      "type": "exe",    "path": r"Nodejs\node.exe"},
    {"id": "runtime",      "name": "VC++ Redist",     "desc": "VC++ 运行库备份 x64",           "cat": "dev",      "type": "exe",    "path": r"GitHub软件\Runtime\vc_redist.x64.exe"},
    {"id": "scrapling",    "name": "Scrapling",       "desc": "超级爬虫库 v0.5.1",              "cat": "dev",      "type": "folder", "path": r"GitHub软件\Scrapling"},
    {"id": "videolingo",   "name": "VideoLingo",      "desc": "视频翻译配音 v3.2.0 · 源码引导", "cat": "dev",      "type": "bat",    "path": r"GitHub软件\VideoLingo\VideoLingo-3.2.0\OneKeyStart.bat"},
    # 📦 其他工具
    {"id": "upscayl",      "name": "Upscayl",        "desc": "AI 图片放大 v2.15.0",           "cat": "tool",     "type": "exe",    "path": r"GitHub软件\Upscayl\upscayl-2.15.0-win.exe"},
    {"id": "pdf2zh",       "name": "PDFMathTranslate","desc": "PDF 双语翻译 v2.10.2",          "cat": "tool",     "type": "exe",    "path": r"GitHub软件\PDFMathTranslate\pdf2zh\pdf2zh.exe"},
    {"id": "photosuite",   "name": "PhotoSuite",      "desc": "照片拼图 v0.9.27",              "cat": "tool",     "type": "exe",    "path": r"GitHub软件\PhotoSuite\app\PFiles64\PhotoSplice\photosplice.exe"},
    {"id": "paperlib",     "name": "Paperlib",        "desc": "文献管理 3.1.12",                "cat": "tool",     "type": "exe",    "path": r"GitHub软件\Paperlib\Paperlib_3.1.12.exe"},
    {"id": "handy",        "name": "Handy",           "desc": "离线语音输入 v0.10.1",          "cat": "tool",     "type": "exe",    "path": r"GitHub软件\Handy\app\handy.exe"},
    {"id": "dogsc",        "name": "DogSC-Pro",       "desc": "二创录屏工具 v44.7.0",          "cat": "tool",     "type": "exe",    "path": r"GitHub软件\DogSC-Pro\app\DogSC.exe"},
    {"id": "sharex",       "name": "ShareX",          "desc": "截图 / 录屏 v22.4.0 · 便携",     "cat": "tool",     "type": "exe",    "path": r"ShareX\ShareX.exe"},
    {"id": "thorium",      "name": "Thorium Reader",  "desc": "电子书阅读 v3.4.0",           "cat": "tool",     "type": "exe",    "path": r"ThoriumReader\app\Thorium.exe"},
    {"id": "yacreader",    "name": "YACReader",       "desc": "漫画阅读 v10.5.1",             "cat": "tool",     "type": "exe",    "path": r"YACReader\app\YACReader.exe"},
    {"id": "sevenzip",     "name": "7-Zip",          "desc": "压缩解压 26.06",               "cat": "tool",     "type": "exe",    "path": r"7-Zip\app\7zFM.exe"},
    {"id": "honeyview",    "name": "Honeyview",       "desc": "图片查看 v5.53 · 便携",          "cat": "tool",     "type": "exe",    "path": r"Honeyview\Honeyview32.exe"},
    {"id": "sumatra",      "name": "SumatraPDF",      "desc": "PDF 阅读 3.6.1 · 便携",          "cat": "tool",     "type": "exe",    "path": r"SumatraPDF\SumatraPDF-3.6.1-64.exe"},
    {"id": "pot",          "name": "Pot",             "desc": "实时翻译 3.0.7",                "cat": "tool",     "type": "exe",    "path": r"Pot\app\pot.exe"},
    {"id": "optimizerduck","name": "optimizerDuck",   "desc": "系统优化 v2.29.0 · 便携",        "cat": "tool",     "type": "exe",    "path": r"GitHub软件\optimizerDuck\optimizerDuck-Windows-x64-2.29.0.exe"},
    # 🌐 网页版
    {"id": "opencut",      "name": "OpenCut",         "desc": "在线视频剪辑 · 浏览器打开",       "cat": "tool",     "type": "url",     "url": "https://opencut.app"},
]

BUILTIN_CATS = [
    {"id": "player",    "name": "🎬 播放器"},
    {"id": "service",   "name": "🌐 影视服务"},
    {"id": "download",  "name": "⬇️ 下载"},
    {"id": "dev",       "name": "🛠 开发"},
    {"id": "plugin",    "name": "🔌 插件"},
    {"id": "tool",      "name": "📦 其他"},
]

def _find_software(sid, data):
    s = next((x for x in SOFTWARE_LIST if x['id'] == sid), None)
    if s: return dict(s), True
    s = next((x for x in data.get('custom_software', []) if x['id'] == sid), None)
    if s: return dict(s), False
    return None, False

def _readme_one_liner(folder):
    for rn in ('README.md', 'README.txt', 'README', 'readme.md', 'readme.txt'):
        rp = os.path.join(folder, rn)
        if os.path.isfile(rp):
            try:
                with open(rp, 'r', encoding='utf-8', errors='ignore') as f:
                    for line in f:
                        t = line.strip().lstrip('#').strip()
                        if t and not t.startswith('!') and not t.startswith('http'):
                            return t[:80]
            except Exception:
                pass
    return ''

def _spawn_watch(path, work_dir, script=False):
    """拉起进程并短暂观察是否早期崩溃/提权被拒，返回 (ok, message)。"""
    try:
        if script:
            p = subprocess.Popen(['cmd', '/c', path], cwd=work_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            p = subprocess.Popen([path], cwd=work_dir)
    except OSError as e:
        # WinError 740：程序清单要求管理员提升。Popen 无法直接提权，
        # 回退 ShellExecute（os.startfile）由系统弹出 UAC 授权框。
        if getattr(e, 'winerror', None) == 740 and not script:
            try:
                os.startfile(path)
                return True, '已启动，如弹出 UAC 请确认授权'
            except Exception as e2:
                return False, f'启动失败：{e2}'
        return False, f'启动失败：{e}'
    try:
        rc = p.wait(timeout=1.5)
        if rc != 0:
            return False, f'程序已退出（退出码 {rc}），可能需要管理员权限或缺少运行环境'
    except subprocess.TimeoutExpired:
        pass
    return True, '已启动'

def _launch_software(item):
    # 唤起外部程序/目录/网址前，先解除壳置顶并压回底层，避免 TOPMOST 壳盖住外部窗口
    try: _apply_bottom()
    except Exception: pass
    typ  = (item.get("type") or "exe").lower()
    path = _resolve_path(item.get("path") or "")
    url  = item.get("url") or ""
    stream_url = item.get("stream_url") or ""

    if typ == "stream":
        if not stream_url: return False, "没有配置串流地址", None
        return True, "已返回串流地址", stream_url
    if typ == "url":
        if not url: return False, "没有配置可打开的地址", None
        webbrowser.open(url)
        return True, "已在浏览器打开", None
    if typ == "folder":
        if not os.path.exists(path): return False, f"路径不存在：{path}", None
        if os.path.isdir(path): _explorer_open(path)
        else: _explorer_select(path)
        return True, "已打开", None
    if typ == "lnk" or path.lower().endswith('.lnk'):
        try:
            os.startfile(path)
            return True, "已启动", None
        except Exception as e: return False, f"启动失败：{e}", None
    if not os.path.exists(path): return False, f"路径不存在：{path}", None
    cwd = os.path.dirname(path) or None
    if typ in ("bat", "cmd"):
        ok, msg = _spawn_watch(path, cwd, script=True)
        if not ok: return False, msg, None
        return True, "已在后台启动，等 3~5 秒后再点「打开网页」", None
    # 普通 exe：显式把工作目录设为 exe 所在目录，避免程序按错误目录找引擎/资源
    ok, msg = _spawn_watch(path, cwd)
    if not ok: return False, msg, None
    if stream_url: return True, "已启动本地安装包，可点击「网页串流」打开画面", stream_url
    return True, msg or "已启动", None

# 文本 / 代码 / 配置类扩展名：系统默认关联损坏或缺失时，可用记事本兜底打开
_TEXT_DOC_EXT = {
    '.txt', '.md', '.markdown', '.log', '.ini', '.cfg', '.conf', '.config',
    '.json', '.xml', '.yaml', '.yml', '.toml', '.csv', '.tsv',
    '.html', '.htm', '.css', '.js', '.mjs', '.cjs', '.py', '.sh',
    '.bat', '.cmd', '.gitignore', '.env', '.properties', '.xml',
}

def _notepad_path():
    np = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'system32', 'notepad.exe')
    return np if os.path.exists(np) else 'notepad.exe'

def _assoc_progid(ext):
    """读注册表 HKCR\\.ext 的默认 ProgID；无关联返回 None。"""
    if not ext:
        return None
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ext)
        try:
            val, _ = winreg.QueryValueEx(k, '')
            return val or None
        finally:
            winreg.CloseKey(k)
    except OSError:
        return None

def _progid_has_open_command(progid):
    if not progid:
        return False
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r'\shell\open\command')
        try:
            val, _ = winreg.QueryValueEx(k, '')
            return bool(val and val.strip())
        finally:
            winreg.CloseKey(k)
    except OSError:
        return False

def _doc_openable(path):
    """判断文档条目能否被打开：路径存在；文本类可记事本兜底；其他类型需系统已注册可用关联。"""
    if not path or not os.path.exists(path):
        return False
    ext = os.path.splitext(path)[1].lower()
    if ext in _TEXT_DOC_EXT:
        return True
    return _progid_has_open_command(_assoc_progid(ext))

def _open_document(path):
    """打开本地文档：先走系统默认关联；关联缺失/损坏时按扩展名回退记事本。返回 (ok, message)。"""
    # 唤起外部文档窗口前先解除壳置顶，避免被 TOPMOST 壳盖住
    try: _apply_bottom()
    except Exception: pass
    if not path or not os.path.exists(path):
        return False, '文档不存在或已移动'
    try:
        os.startfile(path)
        return True, '已打开'
    except OSError as e:
        ext = os.path.splitext(path)[1].lower()
        if ext in _TEXT_DOC_EXT:
            try:
                subprocess.Popen([_notepad_path(), path], close_fds=True)
                return True, '已用记事本打开（系统默认关联缺失，已自动回退）'
            except Exception as e2:
                return False, f'打开失败：{e2}'
        return False, f'打开失败：{e}'
    except Exception as e:
        return False, f'打开失败：{e}'

def _focus_process(exe_path):
    """按可执行文件路径匹配已运行进程，并把其可见窗口前置到前台。"""
    try:
        target = os.path.normpath(exe_path).casefold()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        SW_RESTORE = 9
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum(hwnd, lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return True
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not hproc:
                return True
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = ctypes.c_ulong(1024)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    img = os.path.normpath(buf.value).casefold()
                    if img == target and user32.IsWindowVisible(hwnd):
                        found.append(hwnd)
            finally:
                kernel32.CloseHandle(hproc)
            return True

        user32.EnumWindows(_enum, 0)
        if not found:
            return False, '未检测到该程序的前台窗口'
        hwnd = found[0]
        SW_RESTORE = 9
        # 附加到前台线程输入队列，绕过 SetForegroundWindow 的前台锁限制
        fg = user32.GetForegroundWindow()
        fg_thread = user32.GetWindowThreadProcessId(fg, None)
        my_thread = kernel32.GetCurrentThreadId()
        attached = False
        if fg_thread:
            attached = bool(user32.AttachThreadInput(fg_thread, my_thread, True))
        try:
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(fg_thread, my_thread, False)
        return True, '已切回该程序窗口'
    except Exception as e:
        return False, f'聚焦失败：{e}'

def _is_process_alive(exe_path):
    """按可执行文件路径判断是否仍有可见窗口在运行（只检测，不前置）。"""
    try:
        target = os.path.normpath(exe_path).casefold()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum(hwnd, lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return True
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not hproc:
                return True
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = ctypes.c_ulong(1024)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    img = os.path.normpath(buf.value).casefold()
                    if img == target and user32.IsWindowVisible(hwnd):
                        found.append(hwnd)
            finally:
                kernel32.CloseHandle(hproc)
            return True

        user32.EnumWindows(_enum, 0)
        return len(found) > 0
    except Exception:
        return False

DEFAULT_DATA = {
    "apps": [],
    "recommended": RECOMMENDED,
    "wallpapers": [],
    "wallpaper_groups": [{"id": "default", "name": "默认分组", "interval": 30}],
    "profile": {"nickname": "玩家", "avatar": "", "birthday": "", "signature": "", "age": ""},
    "settings": {"default_wallpaper": "", "wallpaper_interval": 30, "wallpaper_mode": "single", "active_group_id": "default", "music_mode": "all", "active_music_group_id": "default", "music_play": "loop", "music_rate_all": 1.0, "music_rate_group": 1.0, "autostart": False, "shell_bg_mode": "independent", "widgets": {"status": True, "clock": True}},
    "notes": [],
    "bookmarks": [],
    "music_tracks": [],
    "music_groups": [{"id": "default", "name": "默认分组", "interval": 30}],
    "web_flags": {},
    "app_flags": {},
    "wall_flags": {},
    "custom_software": [],
    "software_categories": [],
    "hidden_software": [],
    "folders": [],
    "clipboard": [],
    "reminders": [],
    "docs": []
}

def _push_asset_history(data, kind, url):
    """把用过的头像/封面记入历史空间（去重、最新在前、最多 60 条）。"""
    if not url or not isinstance(url, str): return
    if not (url.startswith('/static/uploads/') or url.startswith('http')): return
    hist = data.setdefault('asset_history', {})
    if not isinstance(hist, dict): hist = data['asset_history'] = {}
    lst = hist.setdefault(kind, [])
    if not isinstance(lst, list): lst = hist[kind] = []
    if url in lst: lst.remove(url)
    lst.insert(0, url)
    del lst[60:]

def _archive_avatar(data, old_url):
    """把不再使用的头像从 avatar/ 移入独立的 avatar_history/ 文件夹，并改写 data 中的所有引用。"""
    if not old_url or not isinstance(old_url, str): return old_url
    if old_url.startswith('/static/uploads/avatar_history/'): return old_url
    prefix = '/static/uploads/avatar/'
    if not old_url.startswith(prefix): return old_url
    rel = old_url[len(prefix):]
    if (not rel) or ('/' in rel) or ('\\' in rel): return old_url
    src = os.path.join(AVATAR_DIR, rel)
    if not os.path.isfile(src): return old_url
    target_rel = rel
    dst = os.path.join(AVATAR_HISTORY_DIR, target_rel)
    try:
        if os.path.exists(dst):
            stem, ext = os.path.splitext(rel)
            target_rel = f"{stem}_{uuid.uuid4().hex[:4]}{ext}"
            dst = os.path.join(AVATAR_HISTORY_DIR, target_rel)
        os.rename(src, dst)
    except Exception:
        # 跨设备时退回复制
        try:
            import shutil as _sh
            _sh.copy2(src, dst); os.remove(src)
        except Exception:
            return old_url
    new_url = f'/static/uploads/avatar_history/{target_rel}'
    def _fix(obj, depth=0):
        if depth > 6: return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str):
                    if v == old_url: obj[k] = new_url
                else: _fix(v, depth + 1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                if isinstance(v, str):
                    if v == old_url: obj[i] = new_url
                else: _fix(v, depth + 1)
    _fix(data)
    return new_url

def migrate(data):
    changed = False
    data.setdefault('apps', [])
    data.setdefault('asset_history', {'avatar': [], 'cover': []})
    hist = data['asset_history']
    if not isinstance(hist, dict): hist = data['asset_history'] = {'avatar': [], 'cover': []}
    hist.setdefault('avatar', [])
    hist.setdefault('cover', [])
    data.setdefault('wallpapers', [])
    data.setdefault('notes', [])
    data.setdefault('bookmarks', [])
    data.setdefault('music_tracks', [])
    data.setdefault('music_groups', [{"id": "default", "name": "默认分组", "interval": 30}])
    if not isinstance(data['music_groups'], list) or not data['music_groups']:
        data['music_groups'] = [{"id": "default", "name": "默认分组", "interval": 30}]
    data.setdefault('settings', {})
    data['settings'].setdefault('music_mode', 'all')
    data['settings'].setdefault('active_music_group_id', data['music_groups'][0]['id'])
    data['settings'].setdefault('music_play', 'loop')
    data['settings'].setdefault('music_rate_all', 1.0)
    data['settings'].setdefault('music_rate_group', 1.0)
    _def_gid = data['music_groups'][0]['id']
    for _t in data.get('music_tracks', []):
        if not _t.get('group_id'):
            _t['group_id'] = _def_gid
    data.setdefault('web_flags', {})
    data.setdefault('brand_anim', {"active": False, "name": "", "url": "", "cover": "", "kind": "", "bg": "", "crop": {"x": 0, "y": 0, "w": 1, "h": 1}})
    data.setdefault('app_flags', {})
    data.setdefault('wall_flags', {})
    data.setdefault('custom_software', [])
    data.setdefault('software_categories', [])
    data.setdefault('hidden_software', [])
    data.setdefault('folders', [])
    data.setdefault('clipboard', [])
    data.setdefault('reminders', [])
    data.setdefault('docs', [])
    _ws = data.setdefault('settings', {})
    _ws.setdefault('autostart', False)
    _ws.setdefault('shell_bg_mode', 'independent')
    if not isinstance(_ws.get('widgets'), dict): _ws['widgets'] = {"status": True, "clock": True}
    _ws['widgets'].setdefault('status', True)
    _ws['widgets'].setdefault('clock', True)
    p = data.setdefault('profile', {"nickname": "玩家", "avatar": "", "birthday": "", "signature": ""})
    p.setdefault('age', '')
    existing_rec = data.get('recommended')
    if not isinstance(existing_rec, list): existing_rec = []
    rec_have = {x.get('id') for x in existing_rec if isinstance(x, dict)}
    for item in RECOMMENDED:
        if item.get('id') not in rec_have:
            existing_rec.append(item); changed = True
    data['recommended'] = existing_rec
    groups = data.get('wallpaper_groups')
    if not groups:
        groups = [{"id": "default", "name": "默认分组", "interval": 30}]
        data['wallpaper_groups'] = groups
    s = data.setdefault('settings', {})
    s.setdefault('default_wallpaper', '')
    s.setdefault('wallpaper_interval', 30)
    s.setdefault('wallpaper_mode', 'single')
    if not s.get('active_group_id') or not any(g['id'] == s.get('active_group_id') for g in groups):
        s['active_group_id'] = groups[0]['id']
    for w in data['wallpapers']:
        w.setdefault('group_id', '')
        if not isinstance(w.get('group_ids'), list):
            _g = (w.get('group_id') or '').strip()
            w['group_ids'] = [_g] if _g else []
    for a in data['apps']:
        a.setdefault('category', '')
    # 历史空间回填：当前头像、所有应用封面、avatar_history 目录里已有的图片都属于「用过的」
    _push_asset_history(data, 'avatar', p.get('avatar', ''))
    try:
        if os.path.isdir(AVATAR_HISTORY_DIR):
            imgs = [f for f in os.listdir(AVATAR_HISTORY_DIR)
                    if os.path.splitext(f)[1].lower() in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp')]
            imgs.sort(key=lambda f: os.path.getmtime(os.path.join(AVATAR_HISTORY_DIR, f)), reverse=True)
            for f in imgs:
                _push_asset_history(data, 'avatar', f'/static/uploads/avatar_history/{f}')
    except Exception:
        pass
    # 包内路径规范化为相对路径，便于整合包整体迁移到别的机器 / 盘符；包外路径保留绝对
    def _rel_if_inside(p):
        if not p: return p, False
        rp = _resolve_path(p)
        rel = _rel_if_pkg(rp)
        if rel:
            return rel, rel != p
        return p, False
    for n in data['notes']:
        if 'created_at' not in n:
            n['created_at'] = n.get('updated_at') or ''; changed = True
    for a in data.get('apps', []):
        if a.get('path'):
            a['path'], ch = _rel_if_inside(a['path']); changed = changed or ch
    for sw in data.get('custom_software', []):
        if sw.get('path'):
            sw['path'], ch = _rel_if_inside(sw['path']); changed = changed or ch
    if changed:
        try: save_data(data)
        except Exception: pass
    return data

def load_data():
    if not os.path.exists(DATA_FILE):
        save_data(json.loads(json.dumps(DEFAULT_DATA)))
        return json.loads(json.dumps(DEFAULT_DATA))
    with open(DATA_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    data = migrate(data)
    before = json.dumps(data.get('asset_history'), ensure_ascii=False)
    _prune_asset_history(data)
    moved = _migrate_app_covers(data)
    if json.dumps(data.get('asset_history'), ensure_ascii=False) != before or moved:
        save_data(data)
    return data

_data_lock = threading.Lock()

def save_data(data):
    tmp = DATA_FILE + '.' + uuid.uuid4().hex + '.tmp'
    with _data_lock:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, DATA_FILE)

def find_app(data, app_id): return next((a for a in data['apps'] if a['id'] == app_id), None)

def _migrate_app_covers(data):
    """存量应用封面归档进各自专属封面目录；返回是否有引用改写。"""
    changed = False
    for a in data.get('apps', []):
        aid = a.get('id')
        c = a.get('cover') or ''
        if not aid or not c:
            continue
        new = _archive_app_cover(aid, c)
        if new and new != c:
            a['cover'] = new; changed = True
    return changed
def find_group(data, gid): return next((g for g in data['wallpaper_groups'] if g['id'] == gid), None)

def _wall_group_ids(w):
    """壁纸归属分组 id 列表；兼容旧版单值 group_id。"""
    ids = w.get('group_ids')
    if isinstance(ids, list):
        return [str(x).strip() for x in ids if str(x).strip()]
    gid = str(w.get('group_id') or '').strip()
    return [gid] if gid else []

def _set_wall_groups(w, gids):
    """写入分组多对多字段，并同步冗余单值 group_id（取首个）。"""
    seen = []
    for g in gids or []:
        g = str(g or '').strip()
        if g and g not in seen:
            seen.append(g)
    w['group_ids'] = seen
    w['group_id'] = seen[0] if seen else ''

def _wall_has_group(w, gid):
    return str(gid) in _wall_group_ids(w)

def log_api_usage(source, text_len, success=True):
    logs = []
    if os.path.exists(API_LOG_FILE):
        try:
            with open(API_LOG_FILE, 'r', encoding='utf-8') as f: logs = json.load(f)
        except Exception: logs = []
    logs.insert(0, {"time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'), "source": source, "text_len": text_len, "success": success})
    logs = logs[:100]
    try:
        with open(API_LOG_FILE, 'w', encoding='utf-8') as f: json.dump(logs, f, ensure_ascii=False, indent=2)
    except Exception: pass

@app.route('/api/api-logs')
def get_api_logs():
    logs = []
    if os.path.exists(API_LOG_FILE):
        try:
            with open(API_LOG_FILE, 'r', encoding='utf-8') as f: logs = json.load(f)
        except Exception: pass
    return jsonify(ok=True, logs=logs)

@app.route('/api/ip')
def get_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception: ip = '127.0.0.1'
    finally: s.close()
    return jsonify(ok=True, ip=ip)

# ---------- 原生鼠标穿透（B 方案 overlay）：ctypes 直写 WS_EX_TRANSPARENT ----------
# Electron setIgnoreMouseEvents 在本窗口未把穿透样式落到句柄上，这里由常驻后端用
# 标准库 ctypes 调 user32 直接改扩展样式，无需编译任何原生插件。
_SHELL_PID = None
_SHELL_HWND = None
_PREV_FG = None  # 抬层抢前台前记录的前台窗口，关闭面板后归还焦点用
_LAST_ACTIVATE_TS = 0.0  # 最近一次摘掉不可激活位的时间戳，看门狗据此豁免短暂键盘输入窗口
_user32 = None
if os.name == 'nt':
    try:
        _user32 = ctypes.windll.user32
        _user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        _user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        _user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        _user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        _user32.IsWindow.argtypes = [ctypes.c_void_p]
        _user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        _user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        _user32.GetForegroundWindow.restype = ctypes.c_void_p
        _user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        _user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
        _user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        _user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    except Exception:
        _user32 = None

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x20
# 不激活：点击/触碰窗口时不抢焦点、不被 Windows 提到前台（置底 overlay 关键，避免图标浮到其他窗口之上）
_WS_EX_NOACTIVATE = 0x08000000
# 工具窗：不进任务栏/Alt-Tab，按低层工具窗参与 Z 序排序，点击不易被顶到普通层前部
_WS_EX_TOOLWINDOW = 0x00000080
# 应用窗：需移除，避免被当作普通主窗抬到前台
_WS_EX_APPWINDOW = 0x00040000
# 置顶集合：面板/唤起置顶态标识，看门狗据此豁免，不打断驻留面板
_WS_EX_TOPMOST = 0x00000008
# Z 序置底：HWND_BOTTOM 压到普通窗口层最下方，不遮挡其他应用
_HWND_BOTTOM = 1
_HWND_TOP = 0
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOACTIVATE = 0x0010
_SWP_NOSENDCHANGING = 0x0400


def _find_shell_hwnd():
    global _SHELL_HWND
    if not _user32:
        return None
    # 复用缓存句柄；已销毁/隐藏再重新枚举，避免每次切穿透都全量遍历顶层窗口
    if _SHELL_HWND:
        try:
            if _user32.IsWindow(_SHELL_HWND) and _user32.IsWindowVisible(_SHELL_HWND):
                return _SHELL_HWND
        except Exception:
            pass
        _SHELL_HWND = None
    pid_env = os.environ.get('SEVEN_STARS_SHELL_PID', '').strip()
    target_pid = _SHELL_PID or (int(pid_env) if pid_env.isdigit() else None)
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            pid = ctypes.c_ulong(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            length = _user32.GetWindowTextLengthW(hwnd)
            title = ''
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
            # 独立壁纸窗标题前缀“七星壁纸”，壳窗定位必须排除，否则同 PID 下会误取壁纸窗
            if '七星壁纸' in title:
                return True
            if target_pid and pid.value == target_pid:
                found.append(hwnd)
                return True
            if title and any(k in title for k in ('七星', '启动器', 'PS5')):
                found.append(hwnd)
        except Exception:
            pass
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if found:
        _SHELL_HWND = found[0]
        return _SHELL_HWND
    return None


def _ensure_overlay_exstyle(hwnd):
    """常驻固化 overlay 扩展样式：不可激活 + 工具窗，移除应用窗归属。
    TRANSPARENT 穿透位由 _apply_pointer_through 单独翻转，这里不碰；
    点控件需键盘时 _apply_activate/_apply_top 临时摘 NOACTIVATE，TOOLWINDOW 保持不动。"""
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    style = (style | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    return style


def _apply_pointer_through(ignore):
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    # 穿透位随命中测试翻转；不可激活位只在穿透态补置（穿透=不可交互，不应被点击抬到普通层前部），
    # 可交互态不碰 NOACTIVATE，仍由 bottom/activate 端点统一管理，避免打断键盘消息路由。
    _ensure_overlay_exstyle(hwnd)
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    if ignore:
        style |= _WS_EX_TRANSPARENT | _WS_EX_NOACTIVATE
    else:
        style &= ~_WS_EX_TRANSPARENT
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    return True, style


def _enum_top_zorder():
    """按 Z 序自顶向下枚举可见顶层窗口句柄列表。"""
    order = []
    if not _user32:
        return order
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        if _user32.IsWindowVisible(hwnd):
            order.append(hwnd)
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return order


def _place_above_progman(hwnd):
    """把壳窗 Z 序钉在 Progman 正上方一位（壁纸带/图标之上、普通应用之下）。

    对齐 DeskX / ws-desktop 挂件做法：保持顶层窗口、不 SetParent 进桌面树
    （Chromium 透明窗挂入 Progman/WorkerW 会切断 DComp 呈现，画面冻结且无法恢复），
    仅把层级锚定在桌面带之上，避免点空白/失焦后壳窗被 Windows 带到普通层前部，
    被壁纸引擎误判为覆盖应用而暂停外部壁纸。找不到 Progman 时回退绝对压底。
    """
    if not _user32:
        return False, 'no-user32'
    order = _enum_top_zorder()
    progman_idx = -1
    for i, h in enumerate(order):
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(h, cls, 64)
        if cls.value == 'Progman':
            progman_idx = i
            break
    flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOSENDCHANGING
    if progman_idx < 0:
        _user32.SetWindowPos(hwnd, _HWND_BOTTOM, 0, 0, 0, 0, flags)
        return True, 'bottom-fallback'
    anchor = order[progman_idx - 1] if progman_idx > 0 else _HWND_BOTTOM
    _user32.SetWindowPos(hwnd, anchor, 0, 0, 0, 0, flags)
    return True, 'above-progman'


def _apply_bottom(restore_fg=False):
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    # 压底前固化常驻 overlay 样式（不可激活 + 工具窗），避免被点击后抬到普通层最前
    _ensure_overlay_exstyle(hwnd)
    # 关键：先 HWND_NOTOPMOST 解除 TOPMOST 置顶位。仅传 HWND_BOTTOM 不会清除 WS_EX_TOPMOST，
    # 窗口会留在置顶集合底部，仍盖在普通层 Dock 之上（表现为关面板后壳“卡在上层”）。
    _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
                          _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOSENDCHANGING)
    # 层级锚定到 Progman 正上方一位，替代裸 HWND_BOTTOM（后者可能落到桌面带之下被壁纸遮住，
    # 或排序漂移到普通层前部）。
    ok, info = _place_above_progman(hwnd)
    # 仅面板关闭路径归还前台焦点；启动压底/失焦防抖不还，避免打断用户正在操作的其他窗口。
    if restore_fg:
        _restore_foreground()
    return ok, info


def _force_foreground(hwnd):
    """附加到前台线程输入队列，绕过 SetForegroundWindow 的前台锁，把壳真正提到前台并给焦点。
    仅用于快捷键唤起 / 打开面板这类用户主动要把壳拉到前台的路径；普通点击不调用。"""
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        my_tid = k.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != my_tid:
            attached = bool(u.AttachThreadInput(fg_tid, my_tid, True))
        try:
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.SetFocus(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(fg_tid, my_tid, False)
        return True
    except Exception:
        return False


def _apply_top():
    # 弹窗/面板/快捷键唤起时强抬：去掉不可激活位、TOPMOST 置顶，并真正抢到前台焦点。
    # 此路径由用户主动唤起/打开面板触发，允许打断当前前台；关闭弹窗后由 _apply_bottom 解除置顶、回到底层。
    global _PREV_FG, _LAST_ACTIVATE_TS
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    # 记录抢前台前的前台窗口（排除自身），供关闭面板时归还焦点，避免壳句柄残留为前台。
    fg = _user32.GetForegroundWindow()
    _PREV_FG = None if (not fg or fg == hwnd) else fg
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0) & ~_WS_EX_NOACTIVATE
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    _LAST_ACTIVATE_TS = time.time()
    _user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0,
                          _SWP_NOMOVE | _SWP_NOSIZE)
    _force_foreground(hwnd)
    return True, 'top'


def _find_desktop_hwnd():
    if not _user32:
        return None
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in ('Progman', 'WorkerW', 'SHELLDLL_DefView'):
            found.append(hwnd)
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found[0] if found else None


def _restore_foreground():
    """面板关闭回到底层后，把前台焦点还给抬层前的窗口；原窗口失效则激活桌面层。
    否则壳窗口句柄残留为前台，壁纸引擎会持续判定“前台有应用”而暂停外部壁纸。"""
    global _PREV_FG
    if not _user32:
        return False, 'no-user32'
    try:
        u = _user32
        k = ctypes.windll.kernel32
        target = _PREV_FG
        if not (target and u.IsWindow(target) and u.IsWindowVisible(target)):
            target = _find_desktop_hwnd()
        if not target:
            return False, 'no-target'
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        my_tid = k.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != my_tid:
            attached = bool(u.AttachThreadInput(fg_tid, my_tid, True))
        try:
            u.BringWindowToTop(target)
            u.SetForegroundWindow(target)
        finally:
            if attached:
                u.AttachThreadInput(fg_tid, my_tid, False)
        _PREV_FG = None
        return True, 'restored'
    except Exception:
        return False, 'err'


def _fg_allows_focus():
    """前台焦点门控：仅当当前前台是本壳、桌面层(Progman/WorkerW/DefView)或无前台时，
    才允许壳抢键盘焦点；普通应用占用前台时不打断、不抢焦点（转发让位，避免双键）。"""
    if not _user32:
        return True
    try:
        fg = _user32.GetForegroundWindow()
        if not fg:
            return True
        pid = ctypes.c_ulong(0)
        _user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if _SHELL_PID and pid.value == _SHELL_PID:
            return True
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(fg, cls, 64)
        if cls.value in ('Progman', 'WorkerW', 'SHELLDLL_DefView'):
            return True
        return False
    except Exception:
        return True


def _apply_activate():
    # 用户点击壳内控件：仅解除不可激活位以便后续可接收键盘消息。
    # 不 SetForegroundWindow、不前移 Z 序——点击抬层会把壳从底层带到普通层前部，盖住下层 Dock，
    # 并触发 DWM 重排。层级保持压底；只有打开面板/唤起才由 _apply_top 走 TOPMOST。
    global _LAST_ACTIVATE_TS
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0) & ~_WS_EX_NOACTIVATE
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    _LAST_ACTIVATE_TS = time.time()
    return True, 'activate-passive'


def _apply_deactivate():
    # release-focus 对应（对齐 DeskX release-focus / rePin）：把壳窗恢复为不可激活并重新锚定层级。
    # 不前移 Z 序、不抢前台、不归还前台——仅补回 NOACTIVATE 与底层锚定，避免壳残留可激活态被
    # Windows 提前台，进而被壁纸引擎误判“其他应用成焦点”而暂停外部壁纸。
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    _ensure_overlay_exstyle(hwnd)
    ok, info = _place_above_progman(hwnd)
    return ok, info


def _overlay_watchdog():
    # 原生兜底看门狗：不依赖 Electron blur/focus 事件，周期复检壳窗不可激活位。
    # 豁免：面板/唤起置顶态（TOPMOST）、刚摘位的短暂键盘输入窗口（1.5s）、壳自身正持有前台焦点。
    # 其余若 exstyle 缺 NOACTIVATE，则补回不可激活位并重新锚定到底层（rePin）。
    time.sleep(2.0)
    while True:
        try:
            time.sleep(3.0)
            if not _user32:
                continue
            hwnd = _find_shell_hwnd()
            if not hwnd or not _user32.IsWindowVisible(hwnd):
                continue
            style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
            if style & _WS_EX_TOPMOST:
                continue
            if style & _WS_EX_NOACTIVATE:
                continue
            if time.time() - _LAST_ACTIVATE_TS < 1.5:
                continue
            fg = _user32.GetForegroundWindow()
            if fg == hwnd:
                continue
            _ensure_overlay_exstyle(hwnd)
            _place_above_progman(hwnd)
        except Exception:
            pass


@app.route('/shell/register', methods=['POST'])
def shell_register():
    global _SHELL_PID, _SHELL_HWND
    data = request.get_json(silent=True) or {}
    pid = data.get('pid')
    try:
        if pid:
            _SHELL_PID = int(pid)
    except Exception:
        pass
    _SHELL_HWND = None  # 进程/窗口可能重建，清掉旧句柄缓存
    return jsonify(ok=True, pid=_SHELL_PID)


@app.route('/shell/pointer', methods=['POST', 'GET'])
def shell_pointer():
    raw = request.args.get('ignore')
    if raw is None and request.is_json:
        raw = (request.get_json(silent=True) or {}).get('ignore')
    ignore = str(raw).lower() in ('1', 'true', 'yes', 'on')
    ok, info = _apply_pointer_through(ignore)
    return jsonify(ok=ok, ignore=ignore, info=info)


@app.route('/shell/bottom', methods=['POST', 'GET'])
def shell_bottom():
    restore = False
    if request.is_json:
        restore = bool((request.get_json(silent=True) or {}).get('restoreFg'))
    else:
        restore = str(request.args.get('restoreFg', '')).lower() in ('1', 'true', 'yes', 'on')
    ok, info = _apply_bottom(restore_fg=restore)
    return jsonify(ok=ok, info=info)


@app.route('/shell/top', methods=['POST', 'GET'])
def shell_top():
    ok, info = _apply_top()
    return jsonify(ok=ok, info=info)


@app.route('/shell/activate', methods=['POST', 'GET'])
def shell_activate():
    ok, info = _apply_activate()
    return jsonify(ok=ok, info=info)


@app.route('/shell/deactivate', methods=['POST', 'GET'])
def shell_deactivate():
    ok, info = _apply_deactivate()
    return jsonify(ok=ok, info=info)


@app.route('/')
def index(): return render_template('index.html')

@app.after_request
def _no_cache_for_ui(resp):
    """HTML 与前端静态文件禁用浏览器缓存，避免改了代码后页面仍用旧版本。"""
    try:
        p = request.path or ''
        if p == '/' or p.startswith('/static/') and p.lower().endswith(('.js', '.css', '.html')):
            resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            resp.headers['Pragma'] = 'no-cache'
            resp.headers['Expires'] = '0'
    except Exception:
        pass
    return resp

@app.route('/api/state')
def api_state():
    data = load_data()
    repkg_gui = bool(REPKG_GUI and os.path.exists(REPKG_GUI))
    return jsonify({"ok": True, "pkg_root": PKG_ROOT, "repkg_gui": repkg_gui, **data})

def _url_to_local(u):
    """把前端上传/素材 URL（/static/uploads/... /static/ico/... /static/music/...）映射回本地文件路径。"""
    if not u: return ''
    u = str(u).split('?')[0]
    if u.startswith('/static/uploads/'):
        rel = u[len('/static/uploads/'):].replace('/', os.sep)
        fp = os.path.join(UPLOAD_DIR, rel)
        if os.path.isfile(fp):
            return fp
        # 重定位兜底：目录改名、或文件在 wallpaper / wallpaper_h264 之间挪动时，按文件名在素材目录找回
        base = os.path.basename(rel)
        if base:
            for sub in ('wallpaper', 'wallpaper_h264', 'avatar', 'avatar_history', 'cover', 'audio', 'screenshots'):
                cand = os.path.join(UPLOAD_DIR, sub, base)
                if os.path.isfile(cand):
                    return cand
        return fp
    if u.startswith('/static/ico/'):
        rel = u[len('/static/ico/'):].replace('/', os.sep)
        fp = os.path.join(ICON_DIR, rel)
        return fp if os.path.isfile(fp) else fp
    if u.startswith('/static/music/'):
        return os.path.join(MUSIC_DIR, u[len('/static/music/'):].replace('/', os.sep))
    return ''

def _app_cover_dir(app_id):
    """某应用专属封面历史目录（按应用 id 隔离，改名不影响）。"""
    d = os.path.join(COVER_APPS_DIR, str(app_id))
    os.makedirs(d, exist_ok=True)
    return d

def _archive_app_cover(app_id, cover_url):
    """把用户挑选/裁剪过的本地封面复制进该应用专属封面目录（md5 去重），返回应使用的静态 URL。
    外链、data: 内联、或已在专属目录内的封面原样返回。"""
    if not cover_url:
        return cover_url
    u = str(cover_url).split('?')[0]
    if not u.startswith('/static/uploads/'):
        return cover_url
    src = _url_to_local(u)
    if not src or not os.path.isfile(src):
        return cover_url
    dst_dir = _app_cover_dir(app_id)
    if os.path.normcase(os.path.dirname(src)) == os.path.normcase(dst_dir):
        return cover_url
    ext = os.path.splitext(src)[1].lower()
    try:
        with open(src, 'rb') as f:
            content = f.read()
        md5 = hashlib.md5(content).hexdigest()
        for fn in os.listdir(dst_dir):
            fp = os.path.join(dst_dir, fn)
            if os.path.isfile(fp):
                with open(fp, 'rb') as old_f:
                    if hashlib.md5(old_f.read()).hexdigest() == md5:
                        return _local_to_static_url(fp)
        dst = os.path.join(dst_dir, f"{uuid.uuid4().hex}{ext}")
        with open(dst, 'wb') as f:
            f.write(content)
        return _local_to_static_url(dst)
    except Exception:
        return cover_url

def _rename_allowed_root(fp):
    """校验改名目标文件位于允许的素材根目录内，返回所属根目录；越权返回 None。"""
    np = os.path.normcase(os.path.normpath(fp))
    for root in (UPLOAD_DIR, ICON_DIR, MUSIC_DIR):
        rp = os.path.normcase(os.path.normpath(root))
        if np == rp or np.startswith(rp + os.sep):
            return root
    return None

def _local_to_static_url(fp):
    """本地素材绝对路径 → 前端静态 URL；不在允许根内返回空串。"""
    np = os.path.normpath(fp)
    pairs = ((UPLOAD_DIR, '/static/uploads/'), (ICON_DIR, '/static/ico/'), (MUSIC_DIR, '/static/music/'))
    for root, prefix in pairs:
        rp = os.path.normpath(root)
        if np == rp or np.startswith(rp + os.sep):
            return prefix + os.path.relpath(np, rp).replace(os.sep, '/')
    return ''

def _safe_join(base, rel):
    rel = (rel or '').replace('/', os.sep)
    fp = os.path.normpath(os.path.join(base, rel))
    base_n = os.path.normcase(os.path.normpath(base) + os.sep)
    if not os.path.normcase(fp).startswith(base_n):
        return None
    return fp

def _file_md5(fp):
    try:
        h = hashlib.md5()
        with open(fp, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ''

def _find_dup_by_hash(directory, src_fp):
    """在 directory 内按大小 + md5 找内容相同的已有文件，返回文件名；无则空串。"""
    if not os.path.isdir(directory):
        return ''
    try:
        size = os.path.getsize(src_fp)
        md5 = _file_md5(src_fp)
        if not md5:
            return ''
        for fn in os.listdir(directory):
            fp = os.path.join(directory, fn)
            if os.path.isfile(fp) and os.path.getsize(fp) == size and _file_md5(fp) == md5:
                return fn
    except Exception:
        pass
    return ''

def _archive_copy(src_fp, hist_dir):
    """把 src_fp 复制到历史目录留痕；内容已存在则复用已有文件。返回历史文件名或空串。"""
    if not src_fp or not os.path.isfile(src_fp):
        return ''
    dup = _find_dup_by_hash(hist_dir, src_fp)
    if dup:
        return dup
    os.makedirs(hist_dir, exist_ok=True)
    name = os.path.basename(src_fp)
    dst = os.path.join(hist_dir, name)
    if os.path.exists(dst):
        stem, ext = os.path.splitext(name)
        dst = _unique_dst(hist_dir, stem, ext)
    try:
        shutil.copy2(src_fp, dst)
        return os.path.basename(dst)
    except Exception:
        return ''

# 素材目录在可写便携根（不在打包只读区），需自定义路由提供文件，避免默认 static 命中临时解压区 404
@app.route('/static/uploads/<path:f>')
def _serve_upload(f):
    fp = _safe_join(UPLOAD_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)

@app.route('/static/music/<path:f>')
def _serve_music(f):
    fp = _safe_join(MUSIC_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)

@app.route('/static/ico/<path:f>')
def _serve_icon(f):
    fp = _safe_join(ICON_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)


def _write_ico_bmp(path, base_img, sizes=(16, 32, 48, 64, 128, 256)):
    """用标准 32bpp BMP(DIB) 帧编码多尺寸 ico。PIL 默认对 RGBA 出 PNG 压缩帧，Nexus/部分旧 Shell 图标解析器
    只认 BMP 帧，这里手写 DIB 帧以保证第三方 dock 与系统快捷方式都能解析。"""
    from PIL import Image
    frames = []
    for s in sizes:
        im = base_img.convert('RGBA').resize((s, s), Image.LANCZOS)
        px = im.load()
        rows = []
        for y in range(s - 1, -1, -1):
            row = bytearray()
            for x in range(s):
                r, g, b, a = px[x, y]
                row += bytes((b, g, r, a))
            rows.append(bytes(row))
        xor = b''.join(rows)
        mask_row_len = ((s + 31) // 32) * 4
        andmask = b'\x00' * (mask_row_len * s)
        hdr = struct.pack('<IiiHHIIiiII', 40, s, 2 * s, 1, 32, 0,
                          len(xor) + len(andmask), 0, 0, 0, 0)
        frames.append((s, hdr + xor + andmask))
    n = len(frames)
    header = struct.pack('<HHH', 0, 1, n)
    entries, data = [], b''
    off = 6 + 16 * n
    for s, blob in frames:
        wb = 0 if s == 256 else s
        entries.append(struct.pack('<BBBBHHII', wb, wb, 0, 0, 1, 32, len(blob), off))
        data += blob
        off += len(blob)
    with open(path, 'wb') as f:
        f.write(header + b''.join(entries) + data)


def _ensure_icon_ico():
    """图标目录内有 png/jpg/jpeg 时转成多尺寸 ico；已有 ico 直接返回。返回 ico 绝对路径或 None。"""
    ico = os.path.join(ICON_DIR, 'icon.ico')
    if os.path.isfile(ico):
        return ico
    for ext in ('png', 'jpg', 'jpeg'):
        src = os.path.join(ICON_DIR, f'icon.{ext}')
        if os.path.isfile(src):
            try:
                from PIL import Image
                _write_ico_bmp(ico, Image.open(src).convert('RGBA'))
                return ico
            except Exception:
                return None
    return None


def _shortcut_dirs():
    """需要同步图标的快捷方式位置：桌面（含子目录）、任务栏固定、开始菜单、最近使用。"""
    up = os.environ.get('USERPROFILE', '')
    pub = os.environ.get('PUBLIC', '')
    appdata = os.environ.get('APPDATA', '')
    dirs = [
        os.path.join(up, 'Desktop'),
        os.path.join(pub, 'Desktop'),
        os.path.join(appdata, 'Microsoft', 'Internet Explorer', 'Quick Launch', 'User Pinned', 'TaskBar'),
        os.path.join(appdata, 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        os.path.join(os.environ.get('ProgramData', ''), 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        os.path.join(appdata, 'Microsoft', 'Windows', 'Recent'),
    ]
    return [d for d in dirs if d and os.path.isdir(d)]


def _resolve_exe_icon():
    """回退用的 exe 内嵌图标：优先主程序 exe，其次内嵌后端 exe。"""
    for cand in (os.path.join(APP_ROOT, '七星启动器.exe'),
                 os.path.join(APP_ROOT, 'resources', 'core', 'SevenStarsBackend.exe')):
        if os.path.isfile(cand):
            return cand
    return os.path.join(APP_ROOT, '七星启动器.exe')


def _resolve_main_exe():
    """桌面主程序快捷方式应指向的主程序 exe（打包态便携根下）。"""
    return os.path.join(APP_ROOT, '七星启动器.exe')


def _resolve_web_cmd():
    """网页版快捷方式应指向的启动脚本（打包态便携根下）。"""
    return os.path.join(APP_ROOT, '网页版.cmd')


def _refresh_shortcut_icons():
    """把桌面 / 任务栏固定 / 开始菜单 / 最近项里指向本启动器的 .lnk 图标指向当前 ico；
    无 ico 时回退 exe 内嵌图标。顺带校正迁移后失效的目标路径与工作目录；只改快捷方式，
    不动 exe。返回 (ok, message)。"""
    try:
        ico = _ensure_icon_ico()
        exe = _resolve_exe_icon()
        main_exe = _resolve_main_exe()
        web_cmd = _resolve_web_cmd()
        icon_loc = f'{ico},0' if ico and os.path.isfile(ico) else f'{exe},0'
        dirs = _shortcut_dirs()
        if not dirs:
            return False, '未找到可刷新的快捷方式目录'
        # 路径/图标位置走临时 JSON 传入，避免中文与空格拼进命令行
        tmp = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'root': APP_ROOT, 'exe': main_exe, 'cmd': web_cmd, 'icon': icon_loc, 'dirs': dirs},
                  tmp, ensure_ascii=False)
        tmp.close()
        tmp_q = tmp.name.replace("'", "''")
        ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "$j = Get-Content -Raw -Encoding UTF8 '" + tmp_q + "' | ConvertFrom-Json; "
              "$w = New-Object -ComObject WScript.Shell; $ok=0; $fail=@(); "
              "$root=$j.root.TrimEnd('\\').ToLower(); "
              "Add-Type -Name SS -Namespace Win32 -MemberDefinition '[DllImport(\"shell32.dll\")] public static extern void SHChangeNotify(int e, int f, IntPtr a, IntPtr b);'; "
              "foreach($d in $j.dirs){ if(-not (Test-Path $d)){continue}; "
              "Get-ChildItem -Path $d -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object { "
              "try{ $sc=$w.CreateShortcut($_.FullName); $t=($sc.TargetPath -replace '/','\\').TrimEnd('\\'); "
              "$belongs = ($t -and $t.ToLower().StartsWith($root)) -or ($_.Name -match '七星'); "
              "if($belongs){ "
              "$want = if($_.Name -match '网页版'){ $j.cmd } else { $j.exe }; "
              "$oldOk = $t -and (Test-Path $t) -and $t.ToLower().StartsWith($root); "
              "if(-not $oldOk){ $sc.TargetPath=$want; $sc.WorkingDirectory=$j.root }; "
              "$sc.IconLocation=$j.icon; $sc.Save(); $ok++ } } "
              "catch{ $fail += $_.FullName } } }; "
              "try{ [Win32.SS]::SHChangeNotify(0x08000000,0,[IntPtr]::Zero,[IntPtr]::Zero) }catch{}; "
              "([pscustomobject]@{ ok=$ok; fail=$fail }) | ConvertTo-Json -Compress")
        ps_exe = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'),
                              'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
        if not os.path.isfile(ps_exe):
            ps_exe = 'powershell'
        r = subprocess.run([ps_exe, '-NoProfile', '-Command', ps], capture_output=True,
                           timeout=30, creationflags=0x08000000)
        try:
            os.remove(tmp.name)
        except OSError:
            pass
        out = (r.stdout or b'').decode('utf-8', errors='replace').strip()
        if r.returncode != 0:
            return False, '刷新脚本失败：' + ((r.stderr or b'').decode('utf-8', errors='replace')[:200])
        return True, out
    except Exception as e:
        return False, str(e)


@app.route('/api/shortcut/refresh-icon', methods=['POST'])
def api_refresh_shortcut_icon():
    ok, msg = _refresh_shortcut_icons()
    return jsonify(ok=ok, message=msg, icon=_ensure_icon_ico())


_NEXUS_REG_SUB = r'Software\WinSTEP2000\NeXuS\Docks'

def _nexus_exe_path():
    """定位 Nexus.exe：注册表自启项优先，其次常见安装目录。返回路径或 None。"""
    try:
        import winreg
        run = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                              r'Software\Microsoft\Windows\CurrentVersion\Run')
        try:
            v, _ = winreg.QueryValueEx(run, 'Nexus')
            winreg.CloseKey(run)
            exe = (v or '').strip().split(' ')[0].strip('"')
            if exe and os.path.isfile(exe):
                return exe
        except OSError:
            winreg.CloseKey(run)
    except OSError:
        pass
    for cand in (os.path.join(APP_ROOT, '..', 'Winstep', 'Nexus.exe'),
                 r'C:\Program Files\Winstep\Nexus.exe',
                 r'C:\Program Files (x86)\Winstep\Nexus.exe'):
        if cand and os.path.isfile(cand):
            return cand
    return None


def _nexus_installed():
    """检测本机是否安装 Winstep Nexus：注册表 dock 配置项、安装目录任一命中即视为已装。"""
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NEXUS_REG_SUB).Close()
        return True
    except OSError:
        pass
    return _nexus_exe_path() is not None


def _powershell_exe():
    ps_exe = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'),
                          'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    return ps_exe if os.path.isfile(ps_exe) else 'powershell'


def _nexus_running():
    try:
        r = subprocess.run([_powershell_exe(), '-NoProfile', '-Command',
                            "(Get-Process Nexus -ErrorAction SilentlyContinue | Measure-Object).Count"],
                           capture_output=True, timeout=10, creationflags=0x08000000)
        return int((r.stdout or b'').decode('utf-8', errors='replace').strip() or '0') > 0
    except Exception:
        return False


def _restart_nexus():
    """重启正在运行的 Nexus，使其重读注册表并重解析 dock 图标；未在运行则不主动拉起。返回 (ok, message)。"""
    exe = _nexus_exe_path()
    if not exe:
        return False, '未找到 Nexus.exe'
    if not _nexus_running():
        return True, 'Nexus 未在运行，无需重启'
    try:
        subprocess.run([_powershell_exe(), '-NoProfile', '-Command',
                        "Get-Process Nexus -ErrorAction SilentlyContinue | Stop-Process -Force; "
                        "Start-Sleep -Milliseconds 500"],
                       capture_output=True, timeout=15, creationflags=0x08000000)
        subprocess.Popen([exe, 'autostart'], cwd=os.path.dirname(exe),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return True, 'Nexus dock 已重启重载'
    except Exception as e:
        return False, f'重启 Nexus 失败：{e}'

def _sync_nexus_dock_icon():
    """若已安装 Nexus，把七星启动器当前图标同步到 Nexus dock 上的七星条目；未安装则不触发。返回 (ok, message)。"""
    if not _nexus_installed():
        return False, '未安装 Nexus，跳过图标同步'
    ico = _ensure_icon_ico()
    exe = os.path.join(APP_ROOT, '七星启动器.exe')
    # 独立 .ico 文件按路径直接加载，不能带 ',0' 索引后缀（Nexus 会把后缀当成文件名一部分而解析失败）；
    # 只有回退到 exe 内嵌图标时才用 'exe,0' 取索引 0。
    if ico and os.path.isfile(ico):
        icon_loc = ico
    elif os.path.isfile(exe):
        icon_loc = f'{exe},0'
    else:
        icon_loc = ''
    if not icon_loc:
        return False, '无可用七星图标'
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NEXUS_REG_SUB, 0,
                           winreg.KEY_READ | winreg.KEY_SET_VALUE)
        # 枚举所有条目值，按前缀( dock 编号 )+序号归组
        entries = {}
        i = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(k, i)
            except OSError:
                break
            i += 1
            m = re.match(r'^(\d+)(Label|Path|IconPath|StartPath)(\d+)$', name)
            if not m:
                continue
            prefix, field, idx = m.group(1), m.group(2), int(m.group(3))
            bucket = entries.setdefault((prefix, idx), {})
            bucket[field] = str(value or '')
        synced = 0
        for (prefix, idx), e in entries.items():
            label = e.get('Label', '')
            path = e.get('Path', '')
            start = e.get('StartPath', '')
            is_qixing = ('七星' in label) or ('Seven Stars' in path) or ('Seven Stars' in start) or ('七星' in path)
            if not is_qixing:
                continue
            winreg.SetValueEx(k, f'{prefix}IconPath{idx}', 0, winreg.REG_SZ, icon_loc)
            synced += 1
        winreg.CloseKey(k)
        if not synced:
            return False, 'Nexus dock 未找到七星条目'
        ok, msg = _restart_nexus()
        return True, f'已同步 Nexus dock 上 {synced} 个七星条目图标；{msg}'
    except OSError as e:
        return False, f'Nexus 图标同步失败：{e}'


@app.route('/api/icon/apply', methods=['POST'])
def api_icon_apply():
    """应用启动器图标：上传图片或选库内候选，按裁剪框裁正方形，生成 icon.ico + icon.png 并刷新桌面快捷方式。"""
    from PIL import Image
    body = request.get_json(silent=True) or {}
    crop = body.get('crop') or {}
    try:
        cx = float(crop.get('x', 0)); cy = float(crop.get('y', 0))
        cw = float(crop.get('w', 1)); ch = float(crop.get('h', 1))
    except (TypeError, ValueError):
        return jsonify(ok=False, message='裁剪框参数无效')
    # 来源：上传文件优先，否则库内候选文件名
    src = None
    lib_src = None
    f = request.files.get('file')
    if f and f.filename:
        src = Image.open(f.stream).convert('RGBA')
    else:
        name = (body.get('source') or request.form.get('source') or '').strip()
        for base in (ICON_LIBRARY_DIR, ICO_HISTORY_DIR):
            cand = _safe_join(base, name)
            if cand and os.path.isfile(cand):
                src = Image.open(cand).convert('RGBA'); lib_src = cand
                break
    if src is None:
        return jsonify(ok=False, message='未收到有效图片')
    W, H = src.size
    x0 = max(0.0, min(1.0, cx)) * W
    y0 = max(0.0, min(1.0, cy)) * H
    w = max(1.0, min(1.0, cw)) * W
    h = max(1.0, min(1.0, ch)) * H
    box = (int(x0), int(y0), int(min(W, x0 + w)), int(min(H, y0 + h)))
    cropped = src.crop(box)
    cw2, ch2 = cropped.size
    side = min(cw2, ch2)
    left = (cw2 - side) // 2; top = (ch2 - side) // 2
    cropped = cropped.crop((left, top, left + side, top + side)).resize((256, 256), Image.LANCZOS)
    # 圆形遮罩：四角透明，使窗口/托盘/快捷方式/标签上的图标呈圆形（壳内品牌键本就圆形裁剪）。
    from PIL import ImageDraw
    _mask = Image.new('L', cropped.size, 0)
    ImageDraw.Draw(_mask).ellipse((2, 2, cropped.size[0] - 3, cropped.size[1] - 3), fill=255)
    cropped.putalpha(_mask)
    png = os.path.join(ICON_DIR, 'icon.png')
    ico = os.path.join(ICON_DIR, 'icon.ico')
    cropped.save(png, 'PNG')
    _write_ico_bmp(ico, cropped)
    if lib_src:
        _archive_copy(lib_src, ICO_HISTORY_DIR)
    sc_ok, sc_msg = _refresh_shortcut_icons()
    nx_ok, nx_msg = _sync_nexus_dock_icon()
    msg = sc_msg if not sc_ok else ''
    if not nx_ok:
        msg = (msg + '；' + nx_msg).strip('；')
    return jsonify(ok=True, icon=ico, shortcut=sc_ok, nexus=nx_ok, message=msg)


@app.route('/api/icon/current')
def api_icon_current():
    return jsonify(ok=True,
                   ico=os.path.isfile(os.path.join(ICON_DIR, 'icon.ico')),
                   png=os.path.isfile(os.path.join(ICON_DIR, 'icon.png')))


@app.route('/api/icon/reset', methods=['POST'])
def api_icon_reset():
    """恢复默认启动器图标：删除自定义 icon.png/icon.ico，顶栏回退内置七星线标，桌面快捷方式回退 exe 内嵌图标。"""
    removed = []
    for fn in ('icon.png', 'icon.ico'):
        fp = os.path.join(ICON_DIR, fn)
        if os.path.isfile(fp):
            try:
                os.remove(fp)
                removed.append(fn)
            except Exception:
                pass
    sc_ok, sc_msg = _refresh_shortcut_icons()
    nx_ok, nx_msg = _sync_nexus_dock_icon()
    msg = sc_msg if not sc_ok else ''
    if not nx_ok:
        msg = (msg + '；' + nx_msg).strip('；')
    return jsonify(ok=True, removed=removed, shortcut=sc_ok, nexus=nx_ok, message=msg)


def _anim_make_cover(src, name):
    """从 mp4/webm 截首帧、gif 取首帧，存为封面 PNG；返回封面路径或 None。"""
    stem = os.path.splitext(name)[0]
    cover = os.path.join(ANIM_COVER_DIR, stem + '.png')
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    try:
        if ext == 'gif':
            from PIL import Image
            im = Image.open(src); im.seek(0); im.convert('RGBA').save(cover, 'PNG')
        elif FFMPEG and os.path.isfile(src):
            subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-i', src,
                            '-vframes', '1', '-y', cover], capture_output=True, timeout=60)
        if os.path.isfile(cover) and os.path.getsize(cover) > 0:
            return cover
    except Exception:
        pass
    return None


def _anim_detect_bg(src, name):
    """采样首帧角点/边点，判定素材底色：white / black / transparent / none。

    纯前端显示层融合用：white -> multiply 去白底，black -> screen 去黑底，
    transparent / none -> 正常叠加。mp4/webm 无 ffmpeg 时退读封面帧，封面缺失记 none。
    """
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    target = src
    if ext in ('mp4', 'webm'):
        stem = os.path.splitext(name)[0]
        cover = os.path.join(ANIM_COVER_DIR, stem + '.png')
        target = cover if os.path.isfile(cover) else None
        if not target:
            return 'none'
    try:
        from PIL import Image
        im = Image.open(target)
        if hasattr(im, 'seek'):
            im.seek(0)
        im = im.convert('RGBA')
        w, h = im.size
        if w < 2 or h < 2:
            return 'none'
        pts = [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3),
               (w // 2, 2), (w // 2, h - 3), (2, h // 2), (w - 3, h // 2)]
        rgb, alpha = [], []
        for x, y in pts:
            r, g, b, a = im.getpixel((max(0, min(w - 1, x)), max(0, min(h - 1, y))))
            rgb.append((r, g, b)); alpha.append(a)
        if min(alpha) < 128:
            return 'transparent'
        bright = [(r * 299 + g * 587 + b * 114) // 1000 for r, g, b in rgb]
        white = sum(1 for v in bright if v > 235)
        black = sum(1 for v in bright if v < 20)
        if white >= len(bright) * 0.6:
            return 'white'
        if black >= len(bright) * 0.6:
            return 'black'
        return 'none'
    except Exception:
        return 'none'


def _anim_item(name):
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    stem = os.path.splitext(name)[0]
    cover = os.path.join(ANIM_COVER_DIR, stem + '.png')
    src = os.path.join(ANIM_ICON_DIR, name)
    return {'name': name, 'url': f'/static/ico/anim/files/{name}',
            'cover': f'/static/ico/anim/cover/{stem}.png' if os.path.isfile(cover) else '',
            'kind': 'gif' if ext == 'gif' else 'video',
            'bg': _anim_detect_bg(src, name)}


def _anim_backfill_covers():
    """扫描当前动画库，为缺封面的正片补截首帧；ffmpeg 缺失或失败时静默跳过。"""
    try:
        if not os.path.isdir(ANIM_ICON_DIR):
            return
        for fn in os.listdir(ANIM_ICON_DIR):
            fp = os.path.join(ANIM_ICON_DIR, fn)
            if not os.path.isfile(fp):
                continue
            ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
            if ext not in ANIM_EXT:
                continue
            stem = os.path.splitext(fn)[0]
            if not os.path.isfile(os.path.join(ANIM_COVER_DIR, stem + '.png')):
                _anim_make_cover(fp, fn)
    except Exception:
        pass


@app.route('/api/anim-icon/upload', methods=['POST'])
def api_anim_upload():
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify(ok=False, message='未收到文件')
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ANIM_EXT:
        return jsonify(ok=False, message='仅支持 mp4 / webm / gif')
    content = f.read()
    md5 = hashlib.md5(content).hexdigest()
    dup_name = ''
    if os.path.isdir(ANIM_ICON_DIR):
        for fn in os.listdir(ANIM_ICON_DIR):
            fp = os.path.join(ANIM_ICON_DIR, fn)
            if os.path.isfile(fp) and os.path.getsize(fp) == len(content) and _file_md5(fp) == md5:
                dup_name = fn; break
    if dup_name:
        return jsonify(ok=True, item=_anim_item(dup_name), reused=True)
    stem = _safe_filename(os.path.splitext(os.path.basename(f.filename))[0]) or '动画图标'
    dst = _unique_dst(ANIM_ICON_DIR, stem, '.' + ext)
    with open(dst, 'wb') as fo:
        fo.write(content)
    _anim_make_cover(dst, os.path.basename(dst))
    return jsonify(ok=True, item=_anim_item(os.path.basename(dst)), reused=False)


@app.route('/api/anim-icon/apply', methods=['POST'])
def api_anim_apply():
    body = request.get_json(silent=True) or {}
    name = (body.get('name') or '').strip()
    crop = body.get('crop') or {}
    cand = _safe_join(ANIM_ICON_DIR, name)
    if not cand or not os.path.isfile(cand):
        # 历史留痕目录回退：正片副本在 history/anim、封面副本在 history/cover，还原回动画库再应用
        hsrc = _safe_join(ANIM_HISTORY_VIDEO_DIR, name)
        if hsrc and os.path.isfile(hsrc):
            dup = _find_dup_by_hash(ANIM_ICON_DIR, hsrc)
            if dup:
                cand = _safe_join(ANIM_ICON_DIR, dup); name = dup
            else:
                ext = name.rsplit('.', 1)[-1].lower()
                dst = _unique_dst(ANIM_ICON_DIR, os.path.splitext(name)[0], '.' + ext)
                shutil.copy2(hsrc, dst)
                hcov = os.path.join(ANIM_HISTORY_COVER_DIR, os.path.splitext(name)[0] + '.png')
                if os.path.isfile(hcov):
                    shutil.copy2(hcov, os.path.join(ANIM_COVER_DIR, os.path.splitext(os.path.basename(dst))[0] + '.png'))
                else:
                    _anim_make_cover(dst, os.path.basename(dst))
                cand = dst; name = os.path.basename(dst)
        else:
            return jsonify(ok=False, message='素材不存在')
    data = load_data()
    data['brand_anim'] = {"active": True, "name": name, **_anim_item(name),
                          "crop": {"x": crop.get('x', 0), "y": crop.get('y', 0),
                                   "w": crop.get('w', 1), "h": crop.get('h', 1)}}
    save_data(data)
    _archive_copy(cand, ANIM_HISTORY_VIDEO_DIR)
    stem = os.path.splitext(name)[0]
    cov = os.path.join(ANIM_COVER_DIR, stem + '.png')
    if os.path.isfile(cov):
        _archive_copy(cov, ANIM_HISTORY_COVER_DIR)
    return jsonify(ok=True)


@app.route('/api/anim-icon/current')
def api_anim_current():
    data = load_data()
    ba = data.get('brand_anim') or {}
    active = bool(ba.get('active') and ba.get('url'))
    bg = ba.get('bg') or ''
    cover = ba.get('cover', '')
    if active:
        name = ba.get('name', '')
        cand = _safe_join(ANIM_ICON_DIR, name)
        if not cand or not os.path.isfile(cand):
            active = False
        else:
            if not bg:
                bg = _anim_detect_bg(cand, name)
            if not cover:
                cover = _anim_item(name).get('cover', '')
            # 落库可能仍是旧平铺路径，按当前正片目录重拼 url
            url = f'/static/ico/anim/files/{name}'
    else:
        url = ba.get('url', '')
    return jsonify(ok=True, active=active, name=ba.get('name', ''), url=url,
                   cover=cover, kind=ba.get('kind', ''), bg=bg or 'none',
                   crop=ba.get('crop') or {"x": 0, "y": 0, "w": 1, "h": 1})


@app.route('/api/anim-icon/reset', methods=['POST'])
def api_anim_reset():
    data = load_data()
    data['brand_anim'] = {"active": False, "name": "", "url": "", "cover": "", "kind": "", "bg": "",
                          "crop": {"x": 0, "y": 0, "w": 1, "h": 1}}
    save_data(data)
    return jsonify(ok=True)


def _list_explorer_handles():
    """枚举当前所有可见资源管理器顶层窗口句柄。"""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hs = set()
        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, lp):
            if not user32.IsWindowVisible(hwnd): return True
            cls = ctypes.create_unicode_buffer(256); user32.GetClassNameW(hwnd, cls, 256)
            if cls.value == 'CabinetWClass': hs.add(int(hwnd))
            return True
        user32.EnumWindows(EnumProc(_cb), 0)
        return hs
    except Exception:
        return set()

def _center_explorer(target, before, delay=0.25):
    """打开资源管理器后，把窗口还原、居中并前置（尽力而为，失败不影响主流程）。"""
    try:
        import ctypes, time, traceback
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        def _all_cabinet():
            res = {}
            EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
            def _cb(hwnd, lp):
                if not user32.IsWindowVisible(hwnd): return True
                cls = ctypes.create_unicode_buffer(256); user32.GetClassNameW(hwnd, cls, 256)
                if cls.value != 'CabinetWClass': return True
                buf = ctypes.create_unicode_buffer(512); user32.GetWindowTextW(hwnd, buf, 512)
                res[int(hwnd)] = buf.value
                return True
            user32.EnumWindows(EnumProc(_cb), 0)
            return res

        time.sleep(delay)
        tail = target.rstrip('\\/')
        keys = [k for k in (os.path.basename(tail), os.path.basename(os.path.dirname(tail))) if k]

        # 1) 优先定位本次新增的资源管理器窗口
        new_hwnd = None
        for _ in range(12):
            now = _all_cabinet()
            diff = [h for h in now if h not in before]
            if diff:
                new_hwnd = diff[0]; break
            time.sleep(0.08)
        # 2) 回退：按标题关键字匹配（复用旧窗口）
        if not new_hwnd:
            now = _all_cabinet()
            for h, title in now.items():
                if any(k and k in title for k in keys):
                    new_hwnd = h; break
        # 3) 兜底：取当前可见的资源管理器窗口，避免窗口被漏掉
        if not new_hwnd:
            now = _all_cabinet()
            if now: new_hwnd = list(now)[-1]
        if not new_hwnd:
            print(f"[center] no explorer window: {target}", flush=True); return

        hwnd = new_hwnd
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.1)
        SW = user32.GetSystemMetrics(0); SH = user32.GetSystemMetrics(1)
        W = min(1000, SW - 80); H = min(700, SH - 80)
        x, y = max(0, (SW - W) // 2), max(0, (SH - H) // 2)
        SWP_FRAMECHANGED = 0x0020; SWP_NOZORDER = 0x0004; SWP_NOACTIVATE = 0x0010
        # 居中：一次移动 + 一次位置确认，不反复拉扯
        user32.MoveWindow(hwnd, x, y, W, H, True)
        user32.SetWindowPos(hwnd, 0, x, y, W, H, SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE)
        # 前置：Alt 解锁后台抢焦点，再附加前台线程队列提到最前
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 0x0002, 0)
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        fore = user32.GetForegroundWindow()
        fore_tid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(fore, ctypes.byref(fore_tid))
        cur_tid = kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(cur_tid, fore_tid, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(cur_tid, fore_tid, False)
        rc = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(rc))
        print(f"[center] hwnd={hwnd} final=({rc.left},{rc.top},{rc.right},{rc.bottom}) target=({x},{y},{W},{H})", flush=True)
    except Exception:
        traceback.print_exc()

def _center_explorer_async(target, before):
    threading.Thread(target=_center_explorer, args=(target, before), daemon=True).start()

def _explorer_select(target):
    """在资源管理器中打开 target 所在目录并选中该文件（参数列表直传，避免 shell 中文/空格解析失效）。"""
    subprocess.Popen([EXPLORER, '/select,', target])

def _explorer_open(path):
    """在资源管理器中打开指定目录。"""
    subprocess.Popen([EXPLORER, path])

# ===== exe / lnk 图标自动抽取（shell32 + GDI GetDIBits + Pillow，不引新依赖） =====
class _SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", ctypes.c_void_p), ("iIcon", ctypes.c_int),
                ("dwAttributes", ctypes.c_ulong),
                ("szDisplayName", ctypes.c_wchar * 260),
                ("szTypeName", ctypes.c_wchar * 80)]

class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", ctypes.c_int), ("xHotspot", ctypes.c_uint),
                ("yHotspot", ctypes.c_uint), ("hbmMask", ctypes.c_void_p),
                ("hbmColor", ctypes.c_void_p)]

class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                ("bmPlanes", ctypes.c_ushort), ("bmBitsPixel", ctypes.c_ushort),
                ("bmBits", ctypes.c_void_p)]

class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_ulong), ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long), ("biPlanes", ctypes.c_ushort),
                ("biBitCount", ctypes.c_ushort), ("biCompression", ctypes.c_ulong),
                ("biSizeImage", ctypes.c_ulong), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", ctypes.c_ulong),
                ("biClrImportant", ctypes.c_ulong)]

def _hicon_to_image(hicon):
    """把 HICON 的彩色位图读成 32bpp BGRA，交给 Pillow 转 RGBA Image。"""
    from PIL import Image
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    ii = _ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
        raise RuntimeError("GetIconInfo failed")
    # GDI 句柄必须规范成 c_void_p；直接传 Python int 在 64 位下会按 32 位转换而溢出
    hb_color = ctypes.c_void_p(ii.hbmColor) if ii.hbmColor else None
    hb_mask = ctypes.c_void_p(ii.hbmMask) if ii.hbmMask else None
    try:
        if not hb_color:
            raise RuntimeError("no color bitmap (mask-only icon)")
        bmp = _BITMAP()
        gdi32.GetObjectW(hb_color, ctypes.sizeof(_BITMAP), ctypes.byref(bmp))
        w, h = bmp.bmWidth, bmp.bmHeight
        hdc = gdi32.CreateCompatibleDC(None)
        old = gdi32.SelectObject(hdc, hb_color)
        bi = _BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight = w, -h
        bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
        buf = (ctypes.c_ubyte * (w * h * 4))()
        gdi32.GetDIBits(hdc, hb_color, 0, h, buf, ctypes.byref(bi), 0)
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteDC(hdc)
        return Image.frombuffer("RGBA", (w, h), bytes(buf), "raw", "BGRA", 0, 1)
    finally:
        for hb in (hb_mask, hb_color):
            if hb:
                try: gdi32.DeleteObject(hb)
                except Exception: pass

def _extract_exe_icon_url(exe_path, size=64):
    """抽取 exe/lnk 图标存到 cover 目录，返回 /static/uploads/cover/... 相对 url；失败返回 ''。"""
    from PIL import Image
    if not exe_path or not os.path.exists(exe_path):
        return ''
    try:
        shell32 = ctypes.windll.shell32
        user32 = ctypes.windll.user32
        SHGFI_ICON, SHGFI_LARGEICON = 0x000000100, 0x000000000
        info = _SHFILEINFOW()
        res = shell32.SHGetFileInfoW(exe_path, 0, ctypes.byref(info), ctypes.sizeof(_SHFILEINFOW),
                                     SHGFI_ICON | SHGFI_LARGEICON)
        if not res or not info.hIcon:
            return ''
        try:
            img = _hicon_to_image(info.hIcon).convert("RGBA").resize((size, size), Image.LANCZOS)
            name = uuid.uuid4().hex + '.png'
            fp = os.path.join(COVER_DIR, name)
            img.save(fp, "PNG")
            return f'/static/uploads/cover/{name}'
        finally:
            user32.DestroyIcon(info.hIcon)
    except Exception:
        return ''

@app.route('/api/open-folder', methods=['POST'])
def api_open_folder():
    body = request.get_json(silent=True) or {}
    dir_map = {'wallpaper': WALLPAPER_DIR, 'wallpaper_h264': WALLPAPER_H264_DIR, 'avatar': AVATAR_DIR, 'avatar_history': AVATAR_HISTORY_DIR,
               'cover': COVER_DIR, 'audio': AUDIO_DIR, 'music': MUSIC_DIR,
               'uploads': UPLOAD_DIR, 'backup': BACKUP_DIR, 'data': DATA_DIR,
               'icon_library': ICON_LIBRARY_DIR, 'anim': ANIM_ICON_DIR,
               'icon_history': ICO_HISTORY_DIR, 'anim_history': ANIM_HISTORY_VIDEO_DIR}
    key = (request.args.get('dir') or body.get('dir') or '').lower()
    raw = (body.get('path') or '').strip()
    file_url = (body.get('file') or '').strip()
    # 优先按上传/素材 URL 定位具体文件（壁纸、音乐等条目）
    if file_url:
        if file_url.startswith('/api/fs/preview?path='):
            target = urllib.parse.unquote(file_url.split('path=', 1)[1])
        else:
            target = _url_to_local(file_url)
        if not target or not os.path.exists(target):
            return jsonify(ok=False, path=target or file_url, message='文件或文件夹不存在：' + (target or file_url))
        try:
            # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器
            try: _apply_bottom()
            except Exception: pass
            before = _list_explorer_handles()
            _explorer_select(target)
            _center_explorer_async(target, before)
            return jsonify(ok=True, path=target, selected=True)
        except Exception as e:
            return jsonify(ok=False, path=target, message=str(e))
    # 其次按传入的具体文件 / 目录定位（路径由后端重新解析，跟随当前机器）
    if raw:
        target = _resolve_path(raw)
        if not os.path.exists(target):
            return jsonify(ok=False, path=target, message='文件或文件夹不存在：' + target)
        try:
            # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器
            try: _apply_bottom()
            except Exception: pass
            before = _list_explorer_handles()
            if os.path.isfile(target):
                _explorer_select(target)
            else:
                _explorer_open(target)
            _center_explorer_async(target, before)
            return jsonify(ok=True, path=target, selected=os.path.isfile(target))
        except Exception as e:
            return jsonify(ok=False, path=target, message=str(e))
    path = dir_map.get(key, UPLOAD_DIR)
    if not os.path.exists(path): os.makedirs(path, exist_ok=True)
    try:
        count = len([f for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))])
    except Exception:
        count = 0
    try:
        # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器
        try: _apply_bottom()
        except Exception: pass
        before = _list_explorer_handles()
        _explorer_open(path)
        _center_explorer_async(path, before)
        return jsonify(ok=True, path=path, count=count)
    except Exception as e: return jsonify(ok=False, path=path, count=count, message=str(e))

@app.route('/api/open/we-workshop', methods=['POST'])
def api_open_we_workshop():
    """用系统资源管理器打开 WE 工坊订阅目录（不进入应用内置浏览面板）。"""
    we = _we_workshop_dir()
    if not we or not os.path.isdir(we):
        return jsonify(ok=False, message='未找到 WE 工坊目录')
    try:
        # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器、无法点选/拖拽视频
        try: _apply_bottom()
        except Exception: pass
        before = _list_explorer_handles()
        _explorer_open(we)
        _center_explorer_async(we, before)
        return jsonify(ok=True, path=we)
    except Exception as e:
        return jsonify(ok=False, message=str(e))

@app.route('/api/open-repkg-gui', methods=['POST'])
def api_open_repkg_gui():
    """启动内置的 REPKG 图形解包工具（GUI 套壳，调用同目录核心）。"""
    if not REPKG_GUI or not os.path.exists(REPKG_GUI):
        return jsonify(ok=False, message='未找到 REPKG GUI 程序'), 404
    try:
        try: _apply_bottom()
        except Exception: pass
        subprocess.Popen([REPKG_GUI], cwd=os.path.dirname(REPKG_GUI))
        return jsonify(ok=True, path=REPKG_GUI)
    except Exception as e:
        return jsonify(ok=False, message=str(e))

_PICKER = {'proc': None, 'lock': threading.Lock()}


def _picker_ensure():
    """复用常驻选择器进程；首次启动时等待其 ready 行。"""
    p = _PICKER['proc']
    if p is not None and p.poll() is None:
        return p
    try:
        if getattr(sys, 'frozen', False):
            picker_argv = [os.path.join(SCRIPT_DIR, 'picker_daemon.exe')]
        else:
            daemon_py = os.path.join(SCRIPT_DIR, 'picker_daemon.py')
            if not os.path.isfile(daemon_py):
                alt = os.path.join(SCRIPT_DIR, '..', '..', 'py', 'picker_daemon.py')
                if os.path.isfile(alt):
                    daemon_py = alt
            picker_argv = [sys.executable, daemon_py]
        p = subprocess.Popen(picker_argv,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             text=True, encoding='utf-8', bufsize=1,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        ready = p.stdout.readline()
        if not ready.strip():
            _PICKER['proc'] = None
            return None
    except Exception:
        _PICKER['proc'] = None
        return None
    _PICKER['proc'] = p
    return p


def _picker_pick(mode, init, timeout=300):
    """弹一次原生选择框，返回 (paths, error)。"""
    with _PICKER['lock']:
        p = _picker_ensure()
        if p is None:
            return None, '本机选择框启动失败'
        try:
            p.stdin.write(json.dumps({'mode': mode, 'dir': init}) + '\n')
            p.stdin.flush()
        except Exception as e:
            _PICKER['proc'] = None
            return None, f'选择框通信失败：{e}'
        box = {}

        def _rd():
            try:
                box['line'] = p.stdout.readline()
            except Exception:
                box['line'] = ''

        t = threading.Thread(target=_rd, daemon=True)
        t.start()
        t.join(timeout)
        line = box.get('line')
        if line is None:
            try:
                p.kill()
            except Exception:
                pass
            _PICKER['proc'] = None
            return None, '等待选择超时'
        if not line.strip():
            _PICKER['proc'] = None
            return None, '选择框已退出，请重试'
        try:
            res = json.loads(line)
        except Exception:
            return None, '选择框返回异常'
        if res.get('error'):
            return None, res['error']
        return res.get('paths') or [], None


@app.route('/api/pick-local', methods=['POST'])
def api_pick_local():
    """常驻选择器：可指定初始目录，选中后复制进对应素材目录并返回 URL。"""
    body = request.get_json(silent=True) or {}
    kind = (body.get('kind') or '').lower()
    mode = (body.get('mode') or 'files').lower()
    targets = {'avatar': (AVATAR_DIR, 'avatar'), 'cover': (COVER_DIR, 'cover'),
               'wallpaper': (WALLPAPER_DIR, 'wallpaper'), 'audio': (AUDIO_DIR, 'audio')}
    if kind not in targets:
        return jsonify(ok=False, message='未知的素材类型')
    target, sub = targets[kind]
    init = body.get('dir') or target
    if not os.path.isdir(init): init = target
    paths, err = _picker_pick(mode, init)
    if err:
        return jsonify(ok=False, message=err)
    if not paths:
        return jsonify(ok=True, urls=[], count=0, cancelled=True)
    urls = []
    for src in paths:
        ext = src.rsplit('.', 1)[-1].lower() if '.' in src else ''
        if ext not in ALLOWED_EXT: continue
        name = _safe_filename(os.path.basename(src))
        stem, suffix = os.path.splitext(name)
        dst = os.path.join(target, name)
        if os.path.exists(dst):
            dst = os.path.join(target, f'{stem}_{uuid.uuid4().hex[:4]}{suffix}')
        try:
            shutil.copy2(src, dst)
        except Exception:
            continue
        urls.append(f'/static/uploads/{sub}/{os.path.basename(dst)}')
    return jsonify(ok=True, urls=urls, count=len(urls))


FS_IMG_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'}
FS_MEDIA_EXT = FS_IMG_EXT | {'mp4', 'webm', 'mp3', 'wav', 'flac', 'm4a', 'ogg'}

# 文件浏览下钻时跳过的噪声子目录（依赖/缓存/版本控制），避免把依赖目录里的同名素材误列进来
_FS_SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', '.cache', '.next',
                  # 各素材类型的内部归档/封面/候选库子目录：由对应独立入口管理，不混进直属候选列表
                  'cover', 'history', 'library', 'avatar_history', 'anim_history',
                  'audio', 'screenshots', 'apps'}


# Wallpaper Engine 工坊订阅目录（AppID 431960）：应用路径反推 + Steam 多库清单(vdf)解析 + 常见盘符兜底，目录迁移后仍可重新定位
def _steam_roots():
    """汇总本机所有 Steam 库根目录（steamapps 的上级），去重保序。"""
    roots = []
    # 1. 从已登记的 WE 应用 exe 路径反推库根：...\steamapps\common\<app>\launcher.exe
    try:
        for a in load_data().get('apps', []):
            exe = a.get('path') or a.get('exe') or ''
            name = (a.get('name') or '').lower()
            if exe and ('wallpaper_engine' in exe.lower() or 'wallpaper' in name):
                roots.append(os.path.dirname(os.path.dirname(os.path.dirname(exe))))
    except Exception:
        pass
    # 2. 常见盘符常见安装位置
    for drive in 'CDEFGH':
        for rel in ('steam', 'SteamLibrary', 'Program Files (x86)\\Steam'):
            roots.append(f'{drive}:\\{rel}')
    # 3. 解析各候选根下的 libraryfolders.vdf，补登已登记的其余库
    for root in list(roots):
        vdf = os.path.join(root, 'steamapps', 'libraryfolders.vdf')
        if not os.path.isfile(vdf):
            continue
        try:
            with open(vdf, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
            for m in re.finditer(r'"path"\s*"([^"]+)"', text):
                roots.append(m.group(1).replace('\\\\', os.sep).replace('/', os.sep))
        except Exception:
            pass
    seen, uniq = set(), []
    for r in roots:
        rp = os.path.abspath(r)
        if rp not in seen:
            seen.add(rp)
            uniq.append(rp)
    return uniq


def _we_workshop_dir():
    # 优先按 Steam 库根拼标准工坊路径（覆盖多库、目录改名/迁移场景）
    for root in _steam_roots():
        cand = os.path.join(root, 'steamapps', 'workshop', 'content', '431960')
        if os.path.isdir(cand):
            return cand
    # 兜底：库根结构未知时，按常见 steamapps 相对位置直接扫描各盘符
    for drive in 'CDEFGH':
        for rel in ('steam\\steamapps\\workshop\\content\\431960',
                    'SteamLibrary\\steamapps\\workshop\\content\\431960',
                    'Program Files (x86)\\Steam\\steamapps\\workshop\\content\\431960'):
            cand = f'{drive}:\\{rel}'
            if os.path.isdir(cand):
                return cand
    return None


def _collect_fs_entries(scan_dirs, exts, depth):
    """受限递归收集目录下的素材文件与子文件夹；depth=1 仅直属，>1 下钻指定层数。"""
    dirs, files = [], []
    seen_dirs, seen_files = set(), set()
    for sd in scan_dirs:
        for root, subdirs, fnames in os.walk(sd):
            rel = os.path.relpath(root, sd)
            cur_depth = 0 if rel == '.' else rel.count(os.sep) + 1
            subdirs[:] = [s for s in subdirs if s not in _FS_SKIP_DIRS and not s.startswith('.')]
            if cur_depth >= depth:
                # 超出下钻深度：不再继续深入，也不收集该层文件，避免封面/历史等子目录素材混入直属候选
                subdirs[:] = []
                continue
            for s in subdirs:
                if s not in seen_dirs:
                    seen_dirs.add(s); dirs.append({'name': s, 'dir': os.path.join(root, s)})
            for fn in fnames:
                if fn.startswith('.'):
                    continue
                ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
                fp = os.path.join(root, fn)
                key = fn
                if ext in exts and os.path.isfile(fp) and key not in seen_files:
                    seen_files.add(key)
                    files.append({'name': fn, 'path': fp, 'url': _local_to_static_url(fp),
                                  'mtime': os.path.getmtime(fp), 'ext': ext, 'image': ext in FS_IMG_EXT})
    dirs.sort(key=lambda x: x['name'].lower())
    files.sort(key=lambda x: x['mtime'], reverse=True)
    return dirs, files


_WE_VIDEO_EXT = {'mp4', 'webm'}
_WE_PREVIEW_PREFIX = 'preview'
_WE_PREVIEW_ORDER = ('png', 'jpg', 'jpeg', 'webp', 'gif')


def _collect_we_entries(we_dir):
    """WE 工坊按工程目录分组：每组取一个视频作为入库素材，同目录预览图仅作封面缩略图；无视频的工程跳过。"""
    entries, seen = [], set()
    if not we_dir or not os.path.isdir(we_dir):
        return entries
    for root, subdirs, fnames in os.walk(we_dir):
        subdirs[:] = [s for s in subdirs if s not in _FS_SKIP_DIRS and not s.startswith('.')]
        vids, previews = [], {}
        for fn in fnames:
            if fn.startswith('.'):
                continue
            ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
            fp = os.path.join(root, fn)
            if ext in _WE_VIDEO_EXT:
                vids.append(fp)
            elif ext in FS_IMG_EXT and fn.lower().startswith(_WE_PREVIEW_PREFIX):
                previews.setdefault(ext, fp)
        if not vids:
            continue
        vids.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        vid = vids[0]
        key = (os.path.basename(vid), os.path.getmtime(vid))
        if key in seen:
            continue
        seen.add(key)
        cover = ''
        for pe in _WE_PREVIEW_ORDER:
            if pe in previews:
                cover = previews[pe]
                break
        entries.append({'name': os.path.basename(vid), 'path': vid,
                        'mtime': os.path.getmtime(vid),
                        'ext': vid.rsplit('.', 1)[-1].lower(), 'image': False, 'cover': cover})
    entries.sort(key=lambda x: x['mtime'], reverse=True)
    return entries


def _unique_dst(target, stem, ext):
    """在 target 目录里避让重名，返回可用完整路径；重名依次加 (2)(3)…"""
    stem = _safe_filename(stem) or '未命名'
    dst = os.path.join(target, stem + ext)
    if not os.path.exists(dst):
        return dst
    n = 2
    while True:
        dst = os.path.join(target, f'{stem} ({n}){ext}')
        if not os.path.exists(dst):
            return dst
        n += 1


def _video_first_frame_url(src, target, sub, stem):
    """用 ffmpeg 截取视频首帧存为 jpg 入素材目录，返回 /static/uploads/<sub>/... URL；失败返回 None。"""
    if not FFMPEG or not os.path.isfile(src):
        return None
    dst = _unique_dst(target, stem or 'WE素材', '.jpg')
    try:
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-i', src,
                        '-vframes', '1', '-q:v', '2', '-y', dst],
                       capture_output=True, timeout=60)
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            return f'/static/uploads/{sub}/{os.path.basename(dst)}'
    except Exception:
        pass
    return None


def _import_local_paths(paths, target, sub, names=None, frame_video=False):
    """把本机文件复制进素材目录，返回 /static/uploads/<sub>/... 形式的 URL 列表。
    names 可选：与 paths 等长，非空项作为目标文件名（不含扩展名时沿用原图扩展）；
    frame_video=True 时视频截取首帧存为图片入库，不复制视频本体。"""
    urls = []
    video_ext = {'mp4', 'webm'}
    for idx, src in enumerate(paths or []):
        if not src or not os.path.isfile(src):
            continue
        ext = src.rsplit('.', 1)[-1].lower() if '.' in src else ''
        if ext not in ALLOWED_EXT:
            continue
        orig = _safe_filename(os.path.basename(src))
        orig_stem, _orig_ext = os.path.splitext(orig)
        want = ''
        if names and idx < len(names):
            raw = str(names[idx] or '').strip()
            want = _safe_filename(raw) if raw else ''
        stem = (want or orig_stem or '素材')
        if frame_video and ext in video_ext:
            url = _video_first_frame_url(src, target, sub, stem)
            if url:
                urls.append(url)
            continue
        suffix = _orig_ext or ('.' + ext)
        dst = _unique_dst(target, stem, suffix)
        try:
            shutil.copy2(src, dst)
        except Exception:
            continue
        urls.append(f'/static/uploads/{sub}/{os.path.basename(dst)}')
    return urls


# 整目录导入时按工程文件夹分组挑选：每组优先取视频，无视频取首个预览图，避免视频与预览图重复入库
_PICK_VIDEO_EXT = {'mp4', 'webm'}


def _pick_per_dir(paths):
    by_dir = {}
    for p in paths or []:
        by_dir.setdefault(os.path.dirname(p), []).append(p)
    picked = []
    for items in by_dir.values():
        vids = [p for p in items if p.rsplit('.', 1)[-1].lower() in _PICK_VIDEO_EXT]
        picked.append(vids[0] if vids else items[0])
    return picked


@app.route('/api/fs/list')
def api_fs_list():
    """应用内文件浏览器：列出目录下的子目录与可用素材文件。"""
    kind = (request.args.get('kind') or '').lower()
    types = (request.args.get('types') or 'media').lower()
    exts = FS_IMG_EXT if types == 'image' else FS_MEDIA_EXT
    raw_dir = request.args.get('dir') or ''
    we_dir = _we_workshop_dir()
    is_we = raw_dir == '__we__' or (bool(we_dir) and raw_dir and
                                    os.path.normcase(raw_dir).startswith(os.path.normcase(we_dir)))
    # 壁纸素材分散在旧 wallpaper 与转码 wallpaper_h264 两个目录；头像候选合并 avatar 与
    # avatar_history 两目录并去重；未显式进入子目录时一并扫描，显式传 dir 时按单目录解析。
    if raw_dir == '__we__' and we_dir:
        path = we_dir
        scan_dirs = [we_dir]
    elif kind == 'wallpaper' and not raw_dir:
        scan_dirs = [d for d in (WALLPAPER_DIR, WALLPAPER_H264_DIR) if os.path.isdir(d)]
        path = WALLPAPER_DIR if os.path.isdir(WALLPAPER_DIR) else (scan_dirs[0] if scan_dirs else '')
    elif kind == 'avatar' and not raw_dir:
        scan_dirs = [d for d in (AVATAR_DIR, AVATAR_HISTORY_DIR) if os.path.isdir(d)]
        path = AVATAR_DIR if os.path.isdir(AVATAR_DIR) else (scan_dirs[0] if scan_dirs else '')
    elif kind == 'cover_app':
        app_id = request.args.get('app_id') or ''
        path = _app_cover_dir(app_id)
        scan_dirs = [path]
    else:
        kind_root = {'avatar': AVATAR_DIR, 'avatar_history': AVATAR_HISTORY_DIR, 'cover': COVER_DIR,
                     'wallpaper': WALLPAPER_DIR, 'audio': AUDIO_DIR, 'music': MUSIC_DIR,
                     'icon_library': ICON_LIBRARY_DIR, 'anim': ANIM_ICON_DIR,
                     'icon_history': ICO_HISTORY_DIR, 'anim_history': ANIM_HISTORY_VIDEO_DIR,
                     'uploads': UPLOAD_DIR, 'backup': BACKUP_DIR, 'data': DATA_DIR}
        default_dir = kind_root.get(kind, AVATAR_DIR)
        path = os.path.abspath(raw_dir or default_dir)
        scan_dirs = [path]
    if not path or not os.path.isdir(path):
        return jsonify(ok=False, message='目录不存在：' + path)
    if is_we:
        # WE 工坊：按工程分组，视频本体入库，预览图仅作封面；无视频的工程不列。
        files = _collect_we_entries(we_dir)
        _, dirs = _collect_fs_entries(scan_dirs, FS_MEDIA_EXT, 1)
    else:
        depth = 2 if (kind == 'wallpaper' and not raw_dir) else 1
        # 品牌动画候选只收视频/gif；封面图存于 cover 子目录，不列入可选动画素材
        use_exts = ANIM_EXT if kind in ('anim', 'anim_history') else exts
        dirs, files = _collect_fs_entries(scan_dirs, use_exts, depth)
    files = files[:400]
    parent = os.path.dirname(path)
    drives = [f'{d}:\\' for d in 'CDEFGH' if os.path.isdir(f'{d}:\\')]
    # 常用目录按素材类型分组：壁纸只留七星 wallpaper 与 WE 工坊；头像/封面保留各自入口，其余类型不预置。
    quick_map = {
        'wallpaper': [{'label': '壁纸 wallpaper', 'dir': WALLPAPER_DIR}],
        'avatar': [{'label': '头像 avatar', 'dir': AVATAR_DIR},
                   {'label': '历史头像 avatar_history', 'dir': AVATAR_HISTORY_DIR}],
        'cover': [{'label': '封面 cover', 'dir': COVER_DIR}],
        'icon_library': [{'label': '图标库 icon_library', 'dir': ICON_LIBRARY_DIR}],
        'anim': [{'label': '品牌动画 anim', 'dir': ANIM_ICON_DIR}],
        'music': [{'label': '音乐 music', 'dir': MUSIC_DIR}],
    }
    quick = [q for q in quick_map.get(kind, []) if os.path.isdir(q['dir'])]
    if kind == 'wallpaper' and we_dir:
        quick.append({'label': 'WE 工坊 wallpaper', 'dir': we_dir})
    _root_map = {'avatar': AVATAR_DIR, 'avatar_history': AVATAR_HISTORY_DIR, 'cover': COVER_DIR,
                 'wallpaper': WALLPAPER_DIR, 'audio': AUDIO_DIR, 'music': MUSIC_DIR,
                 'icon_library': ICON_LIBRARY_DIR, 'anim': ANIM_ICON_DIR,
                 'icon_history': ICO_HISTORY_DIR, 'anim_history': ANIM_HISTORY_VIDEO_DIR,
                 'uploads': UPLOAD_DIR, 'backup': BACKUP_DIR, 'data': DATA_DIR}
    root_dir = path if kind == 'cover_app' else (we_dir if is_we else _root_map.get(kind, path))
    for _d in dirs:
        _d['protected'] = _is_protected_dir(_d['dir'])
    return jsonify(ok=True, dir=path, parent=parent, root=root_dir, dirs=dirs, files=files,
                   drives=drives, quick=quick, types=types)


@app.route('/api/fs/preview')
def api_fs_preview():
    """本地素材缩略预览：图片直接返回，视频供 <video> 元素取首帧。"""
    path = request.args.get('path') or ''
    if not path or not os.path.isfile(path):
        return ('', 404)
    ext = path.rsplit('.', 1)[-1].lower() if '.' in path else ''
    if ext not in FS_IMG_EXT and ext not in {'mp4', 'webm'}:
        return ('', 404)
    return send_file(path, max_age=3600)


@app.route('/api/fs/import', methods=['POST'])
def api_fs_import():
    """把浏览器里选中的本地文件复制进对应素材目录。"""
    body = request.get_json(silent=True) or {}
    kind = (body.get('kind') or '').lower()
    targets = {'avatar': (AVATAR_DIR, 'avatar'), 'cover': (COVER_DIR, 'cover'),
               'wallpaper': (WALLPAPER_DIR, 'wallpaper'), 'audio': (AUDIO_DIR, 'audio')}
    if kind == 'cover_app':
        target = _app_cover_dir(body.get('app_id') or '')
        sub = 'cover'
    else:
        if kind not in targets:
            return jsonify(ok=False, message='未知的素材类型')
        target, sub = targets[kind]
    src = body.get('paths') or []
    from_we = bool(body.get('from_we'))
    # WE 工坊素材：只登记对源文件的引用，不复制进本地目录、不改磁盘文件名；
    # 仅当用户手动走本地导入/上传时才落本地副本。
    if from_we:
        urls = [f'/api/fs/preview?path={urllib.parse.quote(p, safe="")}' for p in src if p and os.path.isfile(p)]
        return jsonify(ok=True, urls=urls, count=len(urls), source='we')
    # 整目录导入时按工程文件夹分组：每组优先取视频，无视频取首个预览图，避免视频与预览图重复入库
    if body.get('group_pick'):
        src = _pick_per_dir(src)
    # 本地条目即对应 mp4/webm 视频本体，复制入库作为可播放壁纸。
    urls = _import_local_paths(src, target, sub, body.get('names') or None, frame_video=False)
    return jsonify(ok=True, urls=urls, count=len(urls))


@app.route('/api/fs/move', methods=['POST'])
def api_fs_move():
    """把素材文件移动到同允许根下的目标子目录，并同步改写 data.json 中的旧地址引用。"""
    body = request.get_json(silent=True) or {}
    paths = body.get('paths') or []
    target = os.path.abspath(str(body.get('target_dir') or ''))
    if not paths:
        return jsonify(ok=False, message='缺少要移动的文件')
    if not os.path.isdir(target) or not _rename_allowed_root(target):
        return jsonify(ok=False, message='目标目录不在可管理素材范围内')
    data = load_data()
    moved, skipped = [], 0
    for raw in paths:
        src = os.path.abspath(str(raw or ''))
        if not os.path.isfile(src) or not _rename_allowed_root(src):
            skipped += 1
            continue
        if os.path.normcase(os.path.dirname(src)) == os.path.normcase(target):
            continue
        ext = os.path.splitext(src)[1]
        stem = _safe_filename(os.path.splitext(os.path.basename(src))[0]) or '素材'
        dst = _unique_dst(target, stem, ext)
        old_url = _local_to_static_url(src)
        try:
            shutil.move(src, dst)
        except Exception:
            skipped += 1
            continue
        _rewrite_url_refs(data, old_url, _local_to_static_url(dst))
        moved.append(_local_to_static_url(dst))
    save_data(data)
    return jsonify(ok=True, moved=moved, count=len(moved), skipped=skipped)


@app.route('/api/fs/upload', methods=['POST'])
def api_fs_upload():
    """浏览器拖拽文件落盘到指定素材子目录；目标目录须在允许根内。"""
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify(ok=False, message='没有收到文件')
    target = os.path.abspath(str(request.form.get('target_dir') or ''))
    if not os.path.isdir(target) or not _rename_allowed_root(target):
        return jsonify(ok=False, message='目标目录不在可管理素材范围内')
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED_EXT:
        return jsonify(ok=False, message='不支持的文件格式')
    content = f.read()
    stem = _safe_filename(os.path.splitext(os.path.basename(f.filename))[0]) or '素材'
    dst = _unique_dst(target, stem, '.' + ext)
    try:
        with open(dst, 'wb') as fo:
            fo.write(content)
    except Exception as e:
        return jsonify(ok=False, message=f'保存失败：{e}')
    return jsonify(ok=True, url=_local_to_static_url(dst), path=dst, name=os.path.basename(dst))


def _protected_dirs():
    """系统固定结构目录：不可在文件浏览器里删除，避免破坏素材归类与产物引用。"""
    return {
        DATA_DIR, BACKUP_DIR,
        UPLOAD_DIR, WALLPAPER_DIR, WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR,
        COVER_DIR, COVER_APPS_DIR, AUDIO_DIR, SHOT_DIR, MUSIC_DIR,
        ICON_DIR, ICON_TYPE_DIR, ICON_LIBRARY_DIR, ICO_HISTORY_DIR,
        ANIM_DIR, ANIM_ICON_DIR, ANIM_COVER_DIR, ANIM_HISTORY_DIR,
        ANIM_HISTORY_VIDEO_DIR, ANIM_HISTORY_COVER_DIR, ICON_BACKUP_DIR,
    }


def _is_protected_dir(path):
    np = os.path.normcase(os.path.normpath(path))
    for d in _protected_dirs():
        if np == os.path.normcase(os.path.normpath(d)):
            return True
    return False


def _prune_url_refs(data, dead_urls, dead_names):
    """目录被删后，清除 data.json 中指向被删文件的引用。"""
    for app in data.get('apps', []):
        if app.get('cover') in dead_urls:
            app['cover'] = ''
    prof = data.get('profile', {})
    if isinstance(prof, dict) and prof.get('avatar') in dead_urls:
        prof['avatar'] = ''
    kept = []
    for w in data.get('wallpapers', []):
        if w.get('url') in dead_urls:
            continue
        if w.get('cover') in dead_urls:
            w.pop('cover', None)
        kept.append(w)
    data['wallpapers'] = kept
    hist = data.get('asset_history')
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                lst[:] = [v for v in lst if v not in dead_urls]
    ba = data.get('brand_anim')
    if isinstance(ba, dict) and (ba.get('url') in dead_urls or ba.get('cover') in dead_urls):
        ba.update({"active": False, "name": "", "url": "", "cover": "",
                   "kind": "", "bg": "none", "crop": {"x": 0, "y": 0, "w": 1, "h": 1}})
    data['music_tracks'] = [t for t in data.get('music_tracks', []) if t.get('file') not in dead_names]


@app.route('/api/fs/delete-dir', methods=['POST'])
def api_fs_delete_dir():
    """删除允许根内的用户自建子目录（连同内容），WE 工坊与系统固定目录除外。"""
    body = request.get_json(silent=True) or {}
    target = os.path.abspath(str(body.get('path') or ''))
    if not os.path.isdir(target):
        return jsonify(ok=False, message='目录不存在')
    if not _rename_allowed_root(target):
        return jsonify(ok=False, message='该目录不在可管理素材范围内（WE 工坊目录禁止删除）')
    if _is_protected_dir(target):
        return jsonify(ok=False, message='系统固定目录不可删除')
    we_dir = _we_workshop_dir()
    if we_dir and os.path.normcase(target).startswith(os.path.normcase(we_dir) + os.sep):
        return jsonify(ok=False, message='WE 工坊目录禁止删除')
    dead_urls, dead_names = set(), set()
    for root, _, fnames in os.walk(target):
        for fn in fnames:
            fp = os.path.join(root, fn)
            u = _local_to_static_url(fp)
            if u:
                dead_urls.add(u)
            dead_names.add(fn)
    data = load_data()
    try:
        shutil.rmtree(target)
    except Exception as e:
        return jsonify(ok=False, message=f'删除失败：{e}')
    _prune_url_refs(data, dead_urls, dead_names)
    save_data(data)
    return jsonify(ok=True, removed=len(dead_names))


@app.route('/api/software/list')
def api_software_list():
    data = load_data()
    hidden = set(data.get('hidden_software', []))
    pool = []
    for s in SOFTWARE_LIST:
        d = dict(s)
        d["builtin"] = True
        d["path"] = _resolve_path(s.get("path", ""))
        d["exists"] = os.path.exists(d["path"])
        pool.append(d)
    dirty = False
    for s in data.get('custom_software', []):
        d = dict(s)
        d["builtin"] = False
        path, new_store, changed = _relocate_store(s.get("path", ""))
        if changed:
            s['path'] = new_store; dirty = True
        d["path"] = path
        d["exists"] = os.path.exists(path)
        pool.append(d)
    if dirty:
        try: save_data(data)
        except Exception: pass
    items = [d for d in pool if d['id'] not in hidden]
    hidden_items = [{'id': d['id'], 'name': d['name'], 'type': d.get('type', ''), 'cat': d.get('cat', ''), 'builtin': d['builtin']} for d in pool if d['id'] in hidden]
    cats = [{**c, "builtin": True} for c in BUILTIN_CATS] + data.get('software_categories', [])
    return jsonify(ok=True, items=items, cats=cats, hidden=hidden_items)

@app.route('/api/software/hide', methods=['POST'])
def api_software_hide():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get('id', '')
    if not sid: return jsonify(ok=False, message='缺少 ID')
    if sid not in data.setdefault('hidden_software', []):
        data['hidden_software'].append(sid)
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/software/hide/<sid>', methods=['DELETE'])
def api_software_restore(sid):
    data = load_data()
    data['hidden_software'] = [x for x in data.get('hidden_software', []) if x != sid]
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/software/launch', methods=['POST'])
def api_software_launch():
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get('id', '')
    data = load_data()
    item, _builtin = _find_software(sid, data)
    if not item:
        item = next((x for x in data.get('apps', []) if x['id'] == sid), None)
    if not item: return jsonify(ok=False, message=f'未知软件 ID：{sid}')
    ok, msg, stream_url = _launch_software(item)
    return jsonify(ok=ok, message=msg, stream_url=stream_url)

@app.route('/api/software/focus', methods=['POST'])
def api_software_focus():
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get('id', '')
    data = load_data()
    item, _builtin = _find_software(sid, data)
    if not item:
        item = next((x for x in data.get('apps', []) if x['id'] == sid), None)
    if not item: return jsonify(ok=False, message=f'未知软件 ID：{sid}')
    if (item.get('type') or 'exe').lower() == 'folder':
        return jsonify(ok=False, message='文件夹窗口请在任务栏或按 Alt+Tab 切换')
    path = _resolve_path(item.get('path', ''))
    if not path: return jsonify(ok=False, message='该程序没有本地路径')
    ok, msg = _focus_process(path)
    return jsonify(ok=ok, message=msg)

@app.route('/api/software/health', methods=['POST'])
def api_software_health():
    """批量判断右栏本地条目是否仍在运行；网页/文件夹/串流不检测，默认保留。"""
    body = request.get_json(force=True, silent=True) or {}
    ids = body.get('ids') or []
    data = load_data()
    alive = {}
    for sid in ids:
        item, _ = _find_software(sid, data)
        if not item:
            alive[sid] = True
            continue
        typ = (item.get('type') or 'exe').lower()
        if typ in ('url', 'folder', 'stream', 'bat', 'cmd'):
            alive[sid] = True
            continue
        path = _resolve_path(item.get('path', ''))
        if not path or not os.path.exists(path):
            alive[sid] = True
            continue
        alive[sid] = bool(_is_process_alive(path))
    return jsonify(ok=True, alive=alive)

SOFT_TYPES = ('exe', 'bat', 'cmd', 'folder', 'url')

def _type_from_path(typ, path):
    """按扩展名纠正类型：.cmd→cmd，.bat→bat，.exe→exe；目录/网址不纠正"""
    low = str(path or '').lower()
    if low.endswith('.cmd'): return 'cmd'
    if low.endswith('.bat'): return 'bat'
    if low.endswith('.exe'): return 'exe'
    return typ

def _clean_soft_body(body):
    def g(k): return (body.get(k) or '').strip()
    typ = g('type').lower()
    if typ not in SOFT_TYPES: typ = 'exe'
    path = _store_path(g('path').strip('"').strip("'"))
    if path and typ not in ('folder', 'url'):
        typ = _type_from_path(typ, path)
    return {
        "name": g('name'),
        "desc": g('desc'),
        "cat": g('cat') or 'tool',
        "type": typ,
        "path": path,
        "url": g('url'),
        "icon": g('icon'),
    }

@app.route('/api/software/custom', methods=['POST'])
def api_software_add_custom():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    item = _clean_soft_body(body)
    if not item['name']: return jsonify(ok=False, message='请填写软件名称')
    if item['type'] in ('exe', 'bat', 'folder') and not item['path']:
        return jsonify(ok=False, message='请填写本地路径')
    if item['type'] == 'url' and not item['url']:
        return jsonify(ok=False, message='请填写网址')
    item['id'] = uuid.uuid4().hex
    data.setdefault('custom_software', []).append(item)
    save_data(data)
    return jsonify(ok=True, id=item['id'], exists=os.path.exists(_resolve_path(item['path'])))

@app.route('/api/software/custom/<sid>', methods=['PUT'])
def api_software_update_custom(sid):
    data = load_data()
    item = next((x for x in data.get('custom_software', []) if x['id'] == sid), None)
    if not item: return jsonify(ok=False, message='条目不存在或为内置软件，不可编辑')
    body = request.get_json(force=True, silent=True) or {}
    upd = _clean_soft_body(body)
    if not upd['name']: return jsonify(ok=False, message='请填写软件名称')
    item.update(upd)
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/software/custom/<sid>', methods=['DELETE'])
def api_software_delete_custom(sid):
    data = load_data()
    before = len(data.get('custom_software', []))
    data['custom_software'] = [x for x in data.get('custom_software', []) if x['id'] != sid]
    if len(data['custom_software']) == before:
        return jsonify(ok=False, message='条目不存在或为内置软件，不可删除')
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/software/cats', methods=['POST'])
def api_software_add_cat():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip()
    if not name: return jsonify(ok=False, message='请填写分类名称')
    cats = data.setdefault('software_categories', [])
    if any(c['name'] == name for c in cats):
        return jsonify(ok=False, message='分类已存在')
    cat = {"id": uuid.uuid4().hex[:8], "name": name}
    cats.append(cat)
    save_data(data)
    return jsonify(ok=True, cat=cat)

@app.route('/api/software/cats/<cid>', methods=['DELETE'])
def api_software_delete_cat(cid):
    data = load_data()
    if any(c['id'] == cid for c in BUILTIN_CATS):
        return jsonify(ok=False, message='内置分类不可删除')
    before = len(data.get('software_categories', []))
    data['software_categories'] = [c for c in data.get('software_categories', []) if c['id'] != cid]
    if len(data['software_categories']) == before:
        return jsonify(ok=False, message='分类不存在')
    for item in data.get('custom_software', []):
        if item.get('cat') == cid:
            item['cat'] = 'tool'
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/software/scan-dir', methods=['POST'])
def api_software_scan_dir():
    body = request.get_json(force=True, silent=True) or {}
    folder = (body.get('dir') or '').strip().strip('"').strip("'")
    if not folder:
        folder = PKG_ROOT
    folder = _resolve_path(folder)
    if not folder or not os.path.isdir(folder):
        return jsonify(ok=False, message='目录不存在，请检查路径')
    exts = {'.exe': 'exe', '.bat': 'bat', '.cmd': 'cmd', '.lnk': 'exe'}
    # 明确的附属 / 安装卸载 / 更新注册 / 崩溃上报 / 运行库 / 后台宿主，直接排除
    exclude_words = (
        'uninstall', 'uninst', 'unins', 'uninstaller',
        'setup', 'install', 'installer', 'installshield',
        'update', 'updater', 'upgrade', 'autoupdate',
        'register', 'registration', 'unregister', 'regsvr',
        'createdump', 'crash', 'dump', 'reporter', 'report', 'errorreport', 'crashpad', 'telemetry',
        'vc_redist', 'vcredist', 'msvcp', 'dotnet', 'runtime', 'ffmpeg',
        'broker', 'helper', 'messaginghost', 'nativemessaging', 'integrator', 'elevate',
        'grhlp', 'msghost', 'monitor', 'server', 'winx64', 'win64',
        '卸载', '绿化', '注册',
    )
    cands, seen = [], set()
    noise = {'.venv', 'venv', 'node_modules', 'appdata', '.git', '__pycache__',
             'site-packages', 'onedrive', '.cache', '.vscode', '.idea', '$recycle.bin',
             'windows', 'system32', 'winsxs', '.mypy_cache', '.pytest_cache', 'dist-info'}
    folder_base = os.path.splitext(os.path.basename(folder.rstrip('\\/')))[0].lower()
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in noise and not os.path.islink(os.path.join(root, d))]
        rel = os.path.relpath(root, folder)
        if rel.count(os.sep) >= 4:
            dirs[:] = []
            continue
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in exts: continue
            low = fn.lower()
            penalized = any(w in low for w in exclude_words)
            p = os.path.join(root, fn)
            if p in seen: continue
            seen.add(p)
            stem = os.path.splitext(fn)[0]
            # 主程序打分：与文件夹同名 > 根目录 > 体积较大
            score = 0
            stem_low = stem.lower()
            if stem_low == folder_base: score += 100
            elif folder_base and (stem_low in folder_base or folder_base in stem_low): score += 40
            depth = rel.count(os.sep)
            score += 30 if depth == 0 else (10 if depth == 1 else 0)
            try:
                score += min(20, os.path.getsize(p) / 500000)
            except OSError:
                pass
            # 附属/安装卸载/更新类不再直接丢弃，而是降权，避免误杀同名的真实主程序
            if penalized: score -= 60
            cands.append({
                "name": stem,
                "path": p,
                "type": exts[ext],
                "dir": root,
                "desc": _readme_one_liner(root),
                "main": (depth == 0 and not penalized) or (score >= 40 and not penalized),
                "penalized": penalized,
                "score": round(score, 1),
            })
    cands.sort(key=lambda x: (x['penalized'], not x['main'], -x['score'], x['name'].lower()))
    total = len(cands)
    return jsonify(ok=True, items=cands[:250], total=total)

@app.route('/api/software/browse', methods=['POST'])
def api_software_browse():
    body = request.get_json(force=True, silent=True) or {}
    folder = (body.get('dir') or '').strip().strip('"').strip("'")
    if not folder:
        folder = PKG_ROOT
    folder = _resolve_path(folder)
    if not os.path.isdir(folder):
        return jsonify(ok=False, message='目录不存在', dir=folder)
    subs = []
    try:
        entries = os.listdir(folder)
    except Exception as e:
        return jsonify(ok=False, message=f'无法读取目录：{e}')
    for d in entries:
        if d.startswith('.'): continue
        full = os.path.join(folder, d)
        try:
            if os.path.isdir(full) and not os.path.islink(full):
                subs.append(d)
        except OSError:
            continue
    subs.sort()
    parent = os.path.dirname(folder.rstrip('\\/'))
    if parent == folder.rstrip('\\/'): parent = ''
    home = os.path.expanduser('~')
    quick = [
        {'label': '📦 整合包', 'dir': PKG_ROOT},
        {'label': '🖥 桌面', 'dir': os.path.join(home, 'Desktop')},
        {'label': '⬇ 下载', 'dir': os.path.join(home, 'Downloads')},
        {'label': '🏠 主目录', 'dir': home},
    ]
    quick = [q for q in quick if os.path.isdir(q['dir'])]
    drives = []
    for letter in 'CDEFGH':
        drv = letter + ':\\'
        if os.path.isdir(drv):
            drives.append({'label': f'💽 {letter}:', 'dir': drv})
    return jsonify(ok=True, dir=folder, parent=parent, dirs=subs, quick=quick, drives=drives)

@app.route('/api/upload', methods=['POST'])
def api_upload():
    f = request.files.get('file')
    if not f or not f.filename: return jsonify(ok=False, message='没有收到文件')
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED_EXT: return jsonify(ok=False, message='不支持的文件格式')
    kind = (request.form.get('type') or '').strip().lower()
    subdir = _subdir_for(kind, '.' + ext)
    content = f.read()
    md5 = hashlib.md5(content).hexdigest()
    for fn in os.listdir(subdir):
        fp = os.path.join(subdir, fn)
        if os.path.isfile(fp) and os.path.getsize(fp) == len(content):
            with open(fp, 'rb') as old_f:
                if hashlib.md5(old_f.read()).hexdigest() == md5:
                    rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
                    return jsonify(ok=True, url=f'/static/uploads/{rel}', reused=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(subdir, name), 'wb') as f_out: f_out.write(content)
    rel = os.path.relpath(os.path.join(subdir, name), UPLOAD_DIR).replace('\\', '/')
    return jsonify(ok=True, url=f'/static/uploads/{rel}', reused=False)

@app.route('/api/uploads')
def api_list_uploads():
    files = []
    if os.path.isdir(UPLOAD_DIR):
        for root, _, fns in os.walk(UPLOAD_DIR):
            for fn in fns:
                fp = os.path.join(root, fn)
                if not os.path.isfile(fp): continue
                ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
                if ext not in ALLOWED_EXT: continue
                rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
                files.append({"name": fn, "url": f'/static/uploads/{rel}', "size": os.path.getsize(fp), "mtime": os.path.getmtime(fp)})
    files.sort(key=lambda x: x["mtime"], reverse=True)
    return jsonify(ok=True, files=files)

def _safe_filename(name):
    bad = '<>:"/\\|?*'
    for ch in bad: name = name.replace(ch, '_')
    return name.strip().strip('.') or '未命名'

@app.route('/api/uploads/organize', methods=['POST'])
def api_organize_uploads():
    data = load_data()
    def _rel_of(url):
        return url.split('/static/uploads/')[-1] if '/static/uploads/' in url else ''
    url_to_name = {}
    for app in data.get('apps', []):
        cover = app.get('cover', '')
        if cover and '/static/uploads/' in cover:
            url_to_name[_rel_of(cover)] = _safe_filename(app.get('name', '应用'))
    profile = data.get('profile', {})
    avatar = profile.get('avatar', '')
    if avatar and '/static/uploads/' in avatar:
        url_to_name[_rel_of(avatar)] = _safe_filename(profile.get('nickname', '头像'))

    entries = []
    for root, _, fns in os.walk(UPLOAD_DIR):
        for fn in fns:
            fp = os.path.join(root, fn)
            if not os.path.isfile(fp): continue
            ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
            if ext not in ALLOWED_EXT: continue
            rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
            with open(fp, 'rb') as f: md5 = hashlib.md5(f.read()).hexdigest()
            entries.append({"rel": rel, "fn": fn, "fp": fp, "ext": ext, "md5": md5})

    seen, to_delete = {}, []
    for e in entries:
        if e['md5'] in seen: to_delete.append(e)
        else: seen[e['md5']] = e
    deleted = 0
    for e in to_delete:
        try: os.remove(e['fp']); deleted += 1
        except Exception: pass

    renamed = 0
    for e in seen.values():
        target = url_to_name.get(e['rel'])
        if not target: continue
        new_fn = f"{target}.{e['ext']}"
        if new_fn == e['fn']: continue
        new_fp = os.path.join(os.path.dirname(e['fp']), new_fn)
        if os.path.exists(new_fp):
            base, ext = os.path.splitext(new_fn)
            idx = 1
            while os.path.exists(os.path.join(os.path.dirname(e['fp']), f"{base}_{idx}{ext}")): idx += 1
            new_fn = f"{base}_{idx}{ext}"
            new_fp = os.path.join(os.path.dirname(e['fp']), new_fn)
        try:
            os.rename(e['fp'], new_fp)
            old_url = f"/static/uploads/{e['rel']}"
            new_url = f"/static/uploads/{os.path.relpath(new_fp, UPLOAD_DIR).replace(chr(92), '/')}"
            for app in data.get('apps', []):
                if app.get('cover') == old_url: app['cover'] = new_url
            if data.get('profile', {}).get('avatar') == old_url: data['profile']['avatar'] = new_url
            renamed += 1
        except Exception: pass

    if deleted or renamed: save_data(data)
    return jsonify(ok=True, deleted=deleted, renamed=renamed)

def _upload_kind(rel):
    """按相对路径首段判断素材类型：壁纸 / 头像 / 封面 / 音频 / 其他。"""
    top = rel.split('/')[0]
    return {'wallpaper': 'wallpaper', 'wallpaper_h264': 'wallpaper',
            'avatar': 'avatar', 'avatar_history': 'avatar',
            'cover': 'cover', 'audio': 'audio'}.get(top, 'other')

def _scan_upload_files():
    """扫描上传目录，返回带 md5 / 大小 / 相对路径 / 类型的条目。"""
    entries = []
    if not os.path.isdir(UPLOAD_DIR):
        return entries
    for root, _, fns in os.walk(UPLOAD_DIR):
        for fn in fns:
            fp = os.path.join(root, fn)
            if not os.path.isfile(fp): continue
            ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
            if ext not in ALLOWED_EXT: continue
            rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
            entries.append({"rel": rel, "url": f"/static/uploads/{rel}", "fp": fp,
                            "size": os.path.getsize(fp), "md5": None,
                            "kind": _upload_kind(rel),
                            "mtime": os.path.getmtime(fp)})
    return entries

def _prune_asset_history(data):
    """清理历史记录：剔除指向本地缺失文件的条目，相同 URL 去重保序。"""
    hist = data.get('asset_history')
    if not isinstance(hist, dict): return
    for kind, lst in hist.items():
        if not isinstance(lst, list): continue
        seen, kept = set(), []
        for u in lst:
            if not isinstance(u, str) or not u: continue
            if u in seen: continue
            if u.startswith('/static/uploads/') and not os.path.isfile(_url_to_local(u)):
                continue
            seen.add(u); kept.append(u)
        hist[kind] = kept

def _referenced_upload_urls(data):
    """收集 data.json 中被引用的上传文件 URL。"""
    refs = set()
    for a in data.get('apps', []):
        c = a.get('cover') or ''
        if c.startswith('/static/'): refs.add(c)
    p = data.get('profile', {}) or {}
    if (p.get('avatar') or '').startswith('/static/'): refs.add(p['avatar'])
    for w in data.get('wallpapers', []):
        for k in ('url', 'cover'):
            u = w.get(k) or ''
            if u.startswith('/static/'): refs.add(u)
    hist = data.get('asset_history') or {}
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                for u in lst:
                    if isinstance(u, str) and u.startswith('/static/'): refs.add(u)
    return refs

def _copy_suffix_rank(rel):
    """带 (2)、(2) (2) 这类重复副本后缀的排后；原始文件名优先保留。"""
    base = os.path.basename(rel or '')
    return 1 if re.search(r'\(\d+\)', base) else 0

def _build_dup_groups(data, kind=None):
    """按 md5 分组，产出重复组；保留优先被引用、其次最早创建的文件。kind 可只看壁纸/头像等类型。"""
    refs = _referenced_upload_urls(data)
    # 先按文件大小分桶：尺寸不同不可能是字节级副本，避免对大视频全量读哈希
    by_size = {}
    for e in _scan_upload_files():
        if kind and e['kind'] != kind:
            continue
        by_size.setdefault(e['size'], []).append(e)
    groups = []
    for items in by_size.values():
        if len(items) < 2: continue
        by_md5 = {}
        for i in items:
            i['md5'] = _file_md5(i['fp'])
            by_md5.setdefault(i['md5'], []).append(i)
        for md5, mi in by_md5.items():
            if len(mi) < 2: continue
            mi_sorted = sorted(mi, key=lambda x: (
                _copy_suffix_rank(x['rel']),
                0 if x['url'] in refs else 1,
                x['mtime']))
            keep = mi_sorted[0]
            dups = [x for x in mi if x['rel'] != keep['rel']]
            groups.append({
                "md5": md5,
                "kind": keep['kind'],
                "size": keep['size'],
                "keep": keep['url'],
                "keep_name": keep['rel'],
                "keep_referenced": keep['url'] in refs,
                "dups": [{"url": x['url'], "rel": x['rel'], "size": x['size'],
                          "referenced": x['url'] in refs} for x in dups],
                "waste": sum(x['size'] for x in dups),
            })
    groups.sort(key=lambda g: -g['waste'])
    return groups

@app.route('/api/uploads/duplicates', methods=['POST'])
def api_upload_duplicates():
    body = request.get_json(silent=True) or {}
    kind = (body.get('kind') or request.args.get('kind') or '').strip() or None
    data = load_data()
    groups = _build_dup_groups(data, kind)
    return jsonify(ok=True, groups=groups,
                   total_waste=sum(g['waste'] for g in groups),
                   dup_count=sum(len(g['dups']) for g in groups))

@app.route('/api/uploads/dedup', methods=['POST'])
def api_upload_dedup():
    """删除重复图片/视频：不直接销毁，移入 backup/duplicates/<时间戳>/，并修正 data.json 引用。"""
    body = request.get_json(force=True, silent=True) or {}
    kind = (body.get('kind') or '').strip() or None
    data = load_data()
    groups = _build_dup_groups(data, kind)
    if not groups:
        return jsonify(ok=True, moved=0, fixed=0, saved=0, dest='', message='没有发现重复文件')
    # 只扫一次磁盘并建 url→entry 映射，避免逐冗余文件重复 walk、重复计算 md5
    entries = {e['url']: e for e in _scan_upload_files()}
    dest = os.path.join(BACKUP_DIR, 'duplicates', datetime.now().strftime('%Y%m%d_%H%M%S'))
    os.makedirs(dest, exist_ok=True)

    # 活跃引用位置（不含历史记录）：这些位置上的冗余引用改指向保留文件
    active_refs = set()
    p = data.get('profile') or {}
    if isinstance(p.get('avatar'), str): active_refs.add(p['avatar'])
    for a in data.get('apps', []):
        c = a.get('cover')
        if isinstance(c, str): active_refs.add(c)
    for w in data.get('wallpapers', []):
        for k in ('url', 'cover'):
            u = w.get(k)
            if isinstance(u, str): active_refs.add(u)

    fixed = 0
    def _rewrite_active(obj, old, new, depth=0):
        nonlocal fixed
        if depth > 6: return
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v == old:
                    obj[k] = new; fixed += 1
                else: _rewrite_active(v, old, new, depth + 1)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                if isinstance(v, str) and v == old:
                    obj[i] = new; fixed += 1
                else: _rewrite_active(v, old, new, depth + 1)

    moved, saved = 0, 0
    hist = data.get('asset_history') if isinstance(data.get('asset_history'), dict) else {}
    for g in groups:
        keep = g['keep']
        for d in g['dups']:
            dup_url = d['url']
            entry = entries.get(dup_url)
            if entry:
                target = os.path.join(dest, os.path.basename(entry['fp']))
                if os.path.exists(target):
                    stem, ext = os.path.splitext(os.path.basename(entry['fp']))
                    target = os.path.join(dest, f"{stem}_{uuid.uuid4().hex[:6]}{ext}")
                try:
                    os.rename(entry['fp'], target)
                    moved += 1; saved += d['size']
                except Exception:
                    entry = None
            # 活跃引用改指向保留文件；历史记录里的冗余条目直接移除，避免列表残留重复项
            if dup_url in active_refs:
                _rewrite_active(data, dup_url, keep)
            for hk, lst in hist.items():
                if not isinstance(lst, list): continue
                if dup_url in lst:
                    lst.remove(dup_url)
                # 保留文件原本被使用/入史才补回历史，未用过的磁盘残留不进历史
                if g['keep_referenced'] and keep not in lst and g['kind'] == hk:
                    lst.insert(0, keep)
    _prune_asset_history(data)
    save_data(data)
    return jsonify(ok=True, moved=moved, fixed=fixed, saved=saved, dest=dest)

@app.route('/api/download')
def api_download():
    """下载头像 / 封面原图：同源走文件，远程走代理下载。"""
    url = (request.args.get('url') or '').strip()
    name = os.path.basename((request.args.get('name') or '').replace('\\', '/')).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name)
    if not url:
        return jsonify(ok=False, message='缺少文件地址'), 400
    if url.startswith('/static/'):
        fp = os.path.join(BASE_DIR, url.lstrip('/').replace('/', os.sep))
        if not os.path.isfile(fp):
            return jsonify(ok=False, message='文件不存在'), 404
        if not name:
            name = os.path.basename(fp)
        ext = os.path.splitext(fp)[1]
        if not os.path.splitext(name)[1]: name += ext
        return send_file(fp, as_attachment=True, download_name=name)
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        return jsonify(ok=False, message='无效地址'), 400
    if not name:
        name = os.path.basename(parsed.path) or 'download'
    if not os.path.splitext(name)[1]:
        name += '.png'
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
            'Referer': f'{parsed.scheme}://{parsed.netloc}/'})
        resp = urllib.request.urlopen(req, timeout=20, context=_SSL_CTX)
        blob = resp.read()
        ct = resp.headers.get('Content-Type', 'application/octet-stream')
    except Exception as e:
        return jsonify(ok=False, message=f'下载失败：{e}'), 502
    disp = f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"
    return Response(blob, headers={'Content-Type': ct, 'Content-Disposition': disp})

@app.route('/api/apps/resolve-by-name', methods=['POST'])
def api_apps_resolve_by_name():
    body = request.get_json(force=True, silent=True) or {}
    raw = (body.get('name') or '').strip()
    if not raw: return jsonify(ok=False, message='缺少文件名')
    target = os.path.basename(raw).lower()
    exts = {'.exe', '.bat', '.cmd', '.lnk'}
    if os.path.splitext(target)[1].lower() not in exts:
        return jsonify(ok=False, message='仅支持 exe / bat / cmd / lnk 程序文件')
    exclude_words = ('uninstall', 'uninst', 'setup', 'install', 'installer', 'update', 'updater', 'upgrade', 'register', 'unregister', 'vc_redist', 'vcredist', 'msvcp', 'dotnet', 'runtime', 'ffmpeg', 'broker', 'helper', '卸载', '绿化', '注册')
    matches = []
    def scan(root, depth, tier):
        if not root or not os.path.isdir(root): return
        try:
            for dirpath, files in _walk_limited(root, depth):
                for fn in files:
                    if fn.lower() != target: continue
                    p = os.path.join(dirpath, fn)
                    penalized = any(w in fn.lower() for w in exclude_words)
                    matches.append({'path': p, 'name': os.path.splitext(fn)[0], 'penalized': penalized, 'tier': tier})
        except Exception:
            return
    # 分级：整合包内深扫 → 常见安装/用户目录浅层 → 盘根一级兜底
    scan(PKG_ROOT, 4, 0)
    for r in _common_search_roots(): scan(r, 3, 1)
    for r in _drive_roots(): scan(r, 1, 2)
    seen, uniq = set(), []
    for m in matches:
        if m['path'] not in seen:
            seen.add(m['path']); uniq.append(m)
    uniq.sort(key=lambda m: (m['penalized'], m['tier'], m['name'].lower()))
    good = [m for m in uniq if not m['penalized']]
    pool = good or uniq
    if len(pool) == 1:
        m = pool[0]
        return jsonify(ok=True, path=m['path'], name=m['name'], ambiguous=False)
    if len(pool) > 1:
        return jsonify(ok=False, ambiguous=True, candidates=[{'path': m['path'], 'name': m['name']} for m in pool[:10]])
    return jsonify(ok=False, message='在常见目录未找到该程序，请手动浏览选择路径')

@app.route('/api/apps', methods=['POST'])
def api_add_app():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    url = (body.get('url') or '').strip()
    path = _store_path(body.get('path') or '')
    if not path and not url: return jsonify(ok=False, message='缺少路径或网址')
    resolved = _resolve_path(path) if path else ''
    name = (body.get('name') or '').strip()
    if not name:
        name = urllib.parse.urlparse(url).netloc or '收藏网页' if url else os.path.splitext(os.path.basename(resolved or path))[0]
    app_obj = {"id": uuid.uuid4().hex, "name": name, "path": path, "cover": body.get('cover') or '', "category": (body.get('category') or '').strip(), "hub": (body.get('hub') or '').strip(), "zone": (body.get('zone') or '').strip(), "type": (body.get('type') or '').strip(), "url": url}
    app_obj['cover'] = _archive_app_cover(app_obj['id'], app_obj['cover'])
    data['apps'].append(app_obj)
    save_data(data)
    return jsonify(ok=True, id=app_obj['id'], exists=bool(resolved) and os.path.exists(resolved), is_exe=bool(resolved) and os.path.exists(resolved) and resolved.lower().endswith('.exe'))

@app.route('/api/apps/<app_id>', methods=['PUT'])
def api_update_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    body = request.get_json(force=True, silent=True) or {}
    for k in ('name', 'category', 'hub'):
        if k in body and body[k] is not None: a[k] = body[k]
    if 'cover' in body and body['cover'] is not None:
        a['cover'] = _archive_app_cover(app_id, body['cover'])
    if 'path' in body and body['path'] is not None:
        a['path'] = _store_path(body['path'])
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/apps/<app_id>', methods=['DELETE'])
def api_delete_app(app_id):
    data = load_data()
    data['apps'] = [a for a in data['apps'] if a['id'] != app_id]
    save_data(data)
    # 删除该应用专属封面历史文件夹（内含用过的封面源图）
    shutil.rmtree(_app_cover_dir(app_id), ignore_errors=True)
    return jsonify(ok=True)

@app.route('/api/apps/reorder', methods=['POST'])
def api_reorder_apps():
    data = load_data()
    ids = (request.get_json(force=True, silent=True) or {}).get('ids', [])
    order = {aid: i for i, aid in enumerate(ids)}
    data['apps'].sort(key=lambda a: order.get(a['id'], 9999))
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/apps/<app_id>/check')
def api_check_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='不存在', exists=False, is_exe=False)
    path, new_store, changed = _relocate_store(a.get('path', ''))
    if changed:
        a['path'] = new_store
        save_data(data)
    exists = bool(path) and os.path.exists(path)
    return jsonify(ok=True, exists=exists, is_exe=exists and path.lower().endswith('.exe'),
                   launchable=exists and _is_launchable(path), path=path)

def _is_launchable(path):
    """可直接从启动器拉起的目标：exe / bat / cmd"""
    return str(path or '').lower().endswith(('.exe', '.bat', '.cmd'))

@app.route('/api/apps/<app_id>/launch', methods=['POST'])
def api_launch_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    raw = a.get('path', '')
    path = _resolve_path(raw)
    if not path or not os.path.exists(path): return jsonify(ok=False, message='未找到可执行文件')
    if not _is_launchable(path): return jsonify(ok=False, message='仅支持 .exe / .bat / .cmd 文件')
    # 重定位命中新位置时，回写规范化后的路径，下次直接命中
    new_store = _store_path(path)
    if os.path.normcase(new_store) != os.path.normcase(str(raw).strip()):
        a['path'] = new_store
        save_data(data)
    work_dir = os.path.dirname(path)
    script = path.lower().endswith(('.bat', '.cmd'))
    # 启动外部程序前先解除壳置顶，避免 TOPMOST 壳盖住程序窗口
    try: _apply_bottom()
    except Exception: pass
    ok, msg = _spawn_watch(path, work_dir, script=script)
    if not ok: return jsonify(ok=False, message=msg)
    return jsonify(ok=True, kind='script' if script else 'exe', message=msg)

@app.route('/api/wallpapers', methods=['POST'])
def api_add_wallpaper():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    url = _normalize_url(body.get('url') or '')
    if not url: return jsonify(ok=False, message='缺少壁纸地址')
    raw_name = (body.get('name') or '').strip()
    if not raw_name:
        raw_name = os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '壁纸'
    name = _safe_filename(raw_name)[:60]
    if isinstance(body.get('group_ids'), list):
        gids = [str(x).strip() for x in body['group_ids'] if str(x).strip()]
    else:
        _g = (body.get('group_id') or '').strip()
        gids = [_g] if _g else []
    for _g in gids:
        if not find_group(data, _g): return jsonify(ok=False, message='指定的分组不存在')
    exist = next((w for w in data['wallpapers'] if w.get('url') == url), None)
    if exist:
        _set_wall_groups(exist, _wall_group_ids(exist) + gids)
        save_data(data)
        return jsonify(ok=True, id=exist['id'], reused=True)
    item = {"id": uuid.uuid4().hex, "name": name, "url": url, "rate": 1}
    if body.get('source'): item['source'] = str(body['source'])
    if gids: _set_wall_groups(item, gids)
    # 网页型链接：尝试抓取 og:image 作为封面，避免背景破图；媒体直链直接用自身
    has_cover = True
    if url.startswith(('http://', 'https://')) and not _is_media_url(url):
        cover = _fetch_og_image(url)
        if cover:
            item["cover"] = cover
        else:
            has_cover = False
    data['wallpapers'].append(item)
    save_data(data)
    return jsonify(ok=True, id=item['id'], has_cover=has_cover)

@app.route('/api/wallpapers/batch', methods=['POST'])
def api_add_wallpapers_batch():
    """一次请求批量添加壁纸（本机已复制好的素材），避免逐个请求造成的卡顿。"""
    data = load_data()
    body = request.get_json(silent=True) or {}
    urls = body.get('urls') or []
    if isinstance(body.get('group_ids'), list):
        gids = [str(x).strip() for x in body['group_ids'] if str(x).strip()]
    else:
        _g = (body.get('group_id') or '').strip()
        gids = [_g] if _g else []
    for _g in gids:
        if not find_group(data, _g):
            return jsonify(ok=False, message='指定的分组不存在')
    added = reused = 0
    for raw in urls:
        url = _normalize_url(raw)
        if not url: continue
        exist = next((w for w in data['wallpapers'] if w.get('url') == url), None)
        if exist:
            _set_wall_groups(exist, _wall_group_ids(exist) + gids)
            reused += 1
            continue
        name = _safe_filename(os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '壁纸')[:60]
        item = {"id": uuid.uuid4().hex, "name": name, "url": url, "rate": 1}
        if gids: _set_wall_groups(item, gids)
        data['wallpapers'].append(item)
        added += 1
    save_data(data)
    return jsonify(ok=True, added=added, reused=reused, total=len(urls))


@app.route('/api/wallpapers/<wid>', methods=['DELETE'])
def api_delete_wallpaper(wid):
    data = load_data()
    data['wallpapers'] = [w for w in data['wallpapers'] if w['id'] != wid]
    if data['settings'].get('default_wallpaper') == wid: data['settings']['default_wallpaper'] = ''
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/wallpapers/<wid>', methods=['PUT'])
def api_update_wallpaper(wid):
    data = load_data()
    item = next((w for w in data['wallpapers'] if w['id'] == wid), None)
    if not item:
        return jsonify(ok=False, message='壁纸不存在')
    body = request.get_json(force=True, silent=True) or {}
    if 'name' in body and str(body['name']).strip():
        item['name'] = _safe_filename(str(body['name']).strip())[:60]
    if 'cover' in body:
        cover = str(body['cover'] or '').strip()
        if cover:
            item['cover'] = cover
        else:
            item.pop('cover', None)
    if 'group_ids' in body:
        gids = [str(x).strip() for x in (body.get('group_ids') or []) if str(x).strip()]
        for _g in gids:
            if not find_group(data, _g):
                return jsonify(ok=False, message='分组不存在')
        _set_wall_groups(item, gids)
    elif 'group_id' in body:
        gid = str(body.get('group_id') or '').strip()
        if gid and not find_group(data, gid):
            return jsonify(ok=False, message='分组不存在')
        _set_wall_groups(item, [gid] if gid else [])
    for _rk in ('rate', 'rate_single', 'rate_group'):
        if _rk in body:
            try:
                _rv = float(body[_rk])
                if 0.1 <= _rv <= 3: item[_rk] = _rv
            except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)

def _rewrite_url_refs(data, old_url, new_url):
    """物理改名后，把 data.json 中所有指向旧地址的引用改写为新地址。"""
    if not old_url or old_url == new_url: return
    for app in data.get('apps', []):
        if app.get('cover') == old_url: app['cover'] = new_url
    prof = data.get('profile', {})
    if isinstance(prof, dict) and prof.get('avatar') == old_url: prof['avatar'] = new_url
    for w in data.get('wallpapers', []):
        if w.get('url') == old_url: w['url'] = new_url
        if w.get('cover') == old_url: w['cover'] = new_url
    hist = data.get('asset_history')
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                for i, v in enumerate(lst):
                    if v == old_url: lst[i] = new_url
    ba = data.get('brand_anim')
    if isinstance(ba, dict):
        if ba.get('url') == old_url:
            ba['url'] = new_url
            ba['name'] = os.path.basename(new_url)
        if ba.get('cover') == old_url:
            ba['cover'] = new_url

@app.route('/api/uploads/rename', methods=['POST'])
def api_rename_upload():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    raw_url = str(body.get('url') or '')
    name = _safe_filename(str(body.get('name') or '').strip())[:60]
    kind = str(body.get('kind') or '')
    if not raw_url or not name: return jsonify(ok=False, message='缺少名称或地址')
    new_url = raw_url
    local = _url_to_local(raw_url)
    if local and os.path.isfile(local):
        ext = os.path.splitext(local)[1]
        directory = os.path.dirname(local)
        new_fn = name + ext
        idx = 1
        while os.path.exists(os.path.join(directory, new_fn)):
            new_fn = f"{name}_{idx}{ext}"; idx += 1
        new_fp = os.path.join(directory, new_fn)
        try:
            os.rename(local, new_fp)
        except Exception as e:
            return jsonify(ok=False, message=f'重命名失败：{e}')
        new_url = f"/static/uploads/{os.path.relpath(new_fp, UPLOAD_DIR).replace(chr(92), '/')}"
        _rewrite_url_refs(data, raw_url.split('?')[0], new_url)
    if kind == 'wallpaper':
        wid = str(body.get('id') or '')
        for w in data.get('wallpapers', []):
            if w['id'] == wid or w.get('url') == raw_url: w['name'] = name
    save_data(data)
    return jsonify(ok=True, new_url=new_url, name=name)

@app.route('/api/assets/rename', methods=['POST'])
def api_asset_rename():
    """通用素材磁盘改名：只改文件名主干（前缀），保留原扩展名。

    入参（二选一）：path=磁盘绝对路径（fs 浏览条目用），或 url=/static/... 引用；
    name=新前缀；kind=wallpaper/avatar/icon/anim 等；id=壁纸条目 id（可选）。
    改名后同步改写 data.json 中所有指向旧地址的引用。
    """
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    raw_path = str(body.get('path') or '').strip()
    raw_url = str(body.get('url') or '').strip().split('?')[0]
    name = _safe_filename(str(body.get('name') or '').strip())[:60]
    kind = str(body.get('kind') or '')
    if not name:
        return jsonify(ok=False, message='缺少新名称')
    local = raw_path if raw_path and os.path.isfile(raw_path) else _url_to_local(raw_url)
    if not local or not os.path.isfile(local):
        return jsonify(ok=False, message='文件不存在或已被移动')
    if not _rename_allowed_root(local):
        return jsonify(ok=False, message='该文件不在可管理素材目录内')
    ext = os.path.splitext(local)[1]  # 含点的原扩展名，原样保留（.png/.mp4 等）
    directory = os.path.dirname(local)
    new_fn = name + ext
    idx = 1
    while os.path.exists(os.path.join(directory, new_fn)):
        new_fn = f"{name}_{idx}{ext}"; idx += 1
    new_fp = os.path.join(directory, new_fn)
    old_url = raw_url or _local_to_static_url(local)
    try:
        os.rename(local, new_fp)
    except Exception as e:
        return jsonify(ok=False, message=f'重命名失败：{e}')
    new_url = _local_to_static_url(new_fp)
    _rewrite_url_refs(data, old_url, new_url)
    if kind == 'wallpaper':
        wid = str(body.get('id') or '')
        for w in data.get('wallpapers', []):
            if w['id'] == wid or w.get('url') == old_url: w['name'] = name
    save_data(data)
    return jsonify(ok=True, new_url=new_url, new_path=new_fp, name=name)

@app.route('/api/wallpapers/reorder', methods=['POST'])
def api_reorder_wallpapers():
    data = load_data()
    ids = (request.get_json(force=True, silent=True) or {}).get('ids', [])
    order = {wid: i for i, wid in enumerate(ids)}
    data['wallpapers'].sort(key=lambda w: order.get(w['id'], 9999))
    save_data(data)
    return jsonify(ok=True)

# ---------- 目录扫描导入：普通视频复制 + 内嵌 scene 解包 ----------
_MP4_BOX_WHITELIST = {b"ftyp", b"uuid", b"mdat", b"moov", b"free", b"wide", b"skip", b"udta", b"meta", b"stbl", b"stsd", b"avc1", b"hev1", b"hvc1", b"mp4v"}

def _file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def _probe_has_video(path):
    """用 ffmpeg 探测文件是否含可解码视频流。"""
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-i", path],
                            capture_output=True, text=True, timeout=30)
        return "Video:" in (r.stderr or "")
    except Exception:
        return False

def _copy_to_uploads(src, ext):
    """按 md5 去重复制到 wallpaper 子目录，返回 (url, reused)。"""
    md5 = _file_md5(src)
    for fn in os.listdir(WALLPAPER_DIR):
        fp = os.path.join(WALLPAPER_DIR, fn)
        if os.path.isfile(fp) and os.path.getsize(fp) == os.path.getsize(src):
            try:
                if _file_md5(fp) == md5:
                    return f"/static/uploads/wallpaper/{fn}", True
            except OSError:
                pass
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(src, "rb") as f_in, open(os.path.join(WALLPAPER_DIR, name), "wb") as f_out:
        f_out.write(f_in.read())
    return f"/static/uploads/wallpaper/{name}", False

def _register_wallpaper(data, url, name, group_id):
    """按 URL 全局去重登记壁纸；多对多分组：已存在则把目标分组并入，不覆盖其他分组。返回 (item, status)。"""
    exist = next((w for w in data['wallpapers'] if w.get('url') == url), None)
    if exist:
        if group_id:
            merged = _wall_group_ids(exist)
            if group_id not in merged:
                merged.append(group_id)
                _set_wall_groups(exist, merged)
        return exist, "reused"
    item = {"id": uuid.uuid4().hex, "name": _safe_filename(name)[:60], "url": url, "rate": 1}
    if group_id:
        _set_wall_groups(item, [group_id])
    data['wallpapers'].append(item)
    return item, "added"

def _extract_pkg_via_repkg(pkg_path, label):
    """调用内置 RePKG CLI 解包 scene.pkg，取主视频/最大图落 uploads，返回 url 或 None。"""
    if not REPKG or not pkg_path or not os.path.exists(pkg_path):
        return None
    outdir = os.path.join(os.environ.get("TEMP", UPLOAD_DIR), f"_repkg_{label}")
    shutil.rmtree(outdir, ignore_errors=True)
    os.makedirs(outdir, exist_ok=True)
    try:
        cmd = [REPKG, "extract", pkg_path, "-o", outdir,
               "-e", "mp4,webm,jpg,jpeg,png,webp", "-s", "--overwrite"]
        subprocess.run(cmd, capture_output=True, timeout=90)
        vids, imgs = [], []
        for root, _, fns in os.walk(outdir):
            for fn in fns:
                ext = os.path.splitext(fn)[1].lower()
                fp = os.path.join(root, fn)
                try: size = os.path.getsize(fp)
                except OSError: continue
                if ext in (".mp4", ".webm"):
                    vids.append((size, fp))
                elif ext in (".jpg", ".jpeg", ".png", ".webp"):
                    imgs.append((size, fp))
        vids.sort(reverse=True); imgs.sort(reverse=True)
        for _, vp in vids[:3]:
            if _probe_has_video(vp):
                url, _ = _copy_to_uploads(vp, os.path.splitext(vp)[1].lstrip("."))
                return url
        for _, ip in imgs[:3]:
            if _valid_image(ip):
                url, _ = _copy_to_uploads(ip, os.path.splitext(ip)[1].lstrip("."))
                return url
        return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        shutil.rmtree(outdir, ignore_errors=True)

def _extract_pkg_video(pkg_path, label):
    """从 scene.pkg 内嵌的 mp4 box 链抽取片段，校验含视频流后落 uploads，返回 url 或 None。"""
    try:
        data = open(pkg_path, "rb").read()
    except OSError:
        return None
    starts = [m.start() - 4 for m in re.finditer(rb"ftyp", data)]
    starts = [s for s in starts if s >= 0]
    for i, st in enumerate(starts):
        off, end = st, len(data)
        while off + 8 <= end:
            size = struct.unpack(">I", data[off:off+4])[0]
            typ = data[off+4:off+8]
            if size == 1:
                size = struct.unpack(">Q", data[off+8:off+16])[0]
            if size < 8 or typ not in _MP4_BOX_WHITELIST:
                break
            off += size
        blob = data[st:off]
        if len(blob) < 64 * 1024:
            continue
        tmp = os.path.join(os.environ.get("TEMP", UPLOAD_DIR), f"_pkg_{label}_{i}.mp4")
        try:
            with open(tmp, "wb") as f:
                f.write(blob)
            if not _probe_has_video(tmp):
                continue
            url, reused = _copy_to_uploads(tmp, "mp4")
            try: os.remove(tmp)
            except OSError: pass
            return url
        except OSError:
            continue
    return None

def _valid_image(path, min_side=160, max_side=4096):
    """PIL 校验图片可解码且边长在合理范围，返回 (w,h) 或 None。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            if w < min_side or h < min_side or w > max_side or h > max_side:
                return None
            return (w, h)
    except Exception:
        return None

def _extract_pkg_image(pkg_path, label):
    """从 scene.pkg 内按魔数切出可解码的裸 JPEG/PNG 原图，取面积最大者落 uploads。"""
    try:
        data = open(pkg_path, "rb").read()
    except OSError:
        return None
    cands = []
    for m in re.finditer(rb"\xff\xd8\xff", data):
        s = m.start(); e = data.find(b"\xff\xd9", s + 3)
        if e > s: cands.append((s, e + 2, "jpg"))
    for m in re.finditer(rb"\x89PNG\r\n\x1a\n", data):
        s = m.start(); iend = data.find(b"IEND", s)
        if iend > s: cands.append((s, iend + 12, "png"))
    best = None; best_ext = "jpg"; best_area = 0
    tmpdir = os.environ.get("TEMP", UPLOAD_DIR)
    for i, (s, e, ext) in enumerate(cands):
        blob = data[s:e]
        if len(blob) < 10 * 1024 or len(blob) > 15 * 1024 * 1024:
            continue
        tmp = os.path.join(tmpdir, f"_pkgimg_{label}_{i}.{ext}")
        try:
            with open(tmp, "wb") as f:
                f.write(blob)
            wh = _valid_image(tmp)
            if wh:
                area = wh[0] * wh[1]
                if area > best_area:
                    best, best_ext, best_area = tmp, ext, area
        except OSError:
            continue
    if not best:
        return None
    try:
        url, _ = _copy_to_uploads(best, best_ext)
        return url
    except OSError:
        return None
    finally:
        try:
            if best: os.remove(best)
        except OSError:
            pass

def _read_mpkg_title(zf):
    """从 mpkg(zip) 内的 project.json 读取标题。"""
    try:
        for name in zf.namelist():
            if name.lower().endswith("project.json"):
                pj = json.loads(zf.read(name).decode("utf-8", errors="replace"))
                if pj.get("title"):
                    return str(pj["title"])
    except Exception:
        pass
    return ""

def _extract_mpkg(mpkg_path, label):
    """解包 .mpkg（本质 zip）：提取主视频或最大静态图到 uploads/wallpaper。
    返回 (url, title)；提取不到素材时 url 为 None。纯 Python，不依赖外部 REPKG。"""
    import zipfile
    try:
        zf = zipfile.ZipFile(mpkg_path)
    except Exception:
        return None, ""
    title = _read_mpkg_title(zf)
    VID = (".mp4", ".webm"); IMG = (".jpg", ".jpeg", ".png", ".webp")
    vids, imgs = [], []
    tmpdir = os.environ.get("TEMP", UPLOAD_DIR)
    try:
        for info in zf.infolist():
            if info.is_dir():
                continue
            low = info.filename.lower()
            if re.search(r"preview|cover|poster|封面", low):
                continue
            ext = os.path.splitext(low)[1]
            if ext in VID:
                vids.append((info.file_size, info.filename))
            elif ext in IMG:
                imgs.append((info.file_size, info.filename))
        vids.sort(reverse=True); imgs.sort(reverse=True)
        # 优先主视频
        for _, name in vids[:3]:
            try:
                blob = zf.read(name)
                if len(blob) < 64 * 1024:
                    continue
                tmp = os.path.join(tmpdir, f"_mpkg_{label}_{os.path.basename(name)}")
                with open(tmp, "wb") as f:
                    f.write(blob)
                if not _probe_has_video(tmp):
                    continue
                url, _ = _copy_to_uploads(tmp, os.path.splitext(name)[1].lstrip("."))
                try: os.remove(tmp)
                except OSError: pass
                return url, title
            except OSError:
                continue
        # 回退最大静态图
        for _, name in imgs[:3]:
            try:
                blob = zf.read(name)
                if len(blob) < 10 * 1024:
                    continue
                tmp = os.path.join(tmpdir, f"_mpkgimg_{label}_{os.path.basename(name)}")
                with open(tmp, "wb") as f:
                    f.write(blob)
                if not _valid_image(tmp):
                    continue
                url, _ = _copy_to_uploads(tmp, os.path.splitext(name)[1].lstrip("."))
                try: os.remove(tmp)
                except OSError: pass
                return url, title
            except OSError:
                continue
    finally:
        try: zf.close()
        except Exception: pass
    return None, title

def _find_dir_image(proj_dir, min_size=20 * 1024):
    """在工程目录找最大的可解码静态图（预览图/原图），排除小图标。"""
    best = None; best_area = 0
    for root, _, fns in os.walk(proj_dir):
        for fn in fns:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            fp = os.path.join(root, fn)
            try:
                if os.path.getsize(fp) < min_size:
                    continue
                wh = _valid_image(fp)
                if wh:
                    area = wh[0] * wh[1]
                    if area > best_area:
                        best, best_area = fp, area
            except OSError:
                continue
    return best

def _read_pkg_title(pkg_dir):
    proj = os.path.join(pkg_dir, "project.json")
    if os.path.exists(proj):
        try:
            pj = json.load(open(proj, encoding="utf-8", errors="replace"))
            if pj.get("title"):
                return str(pj["title"])
        except Exception:
            pass
    return ""

@app.route('/api/wallpapers/scan-dir', methods=['POST'])
def api_wallpaper_scan_dir():
    body = request.get_json(force=True, silent=True) or {}
    folder = (body.get('dir') or '').strip().strip('"').strip("'")
    if not folder:
        folder = WALLPAPER_DIR
    folder = _resolve_path(folder)
    group_id = (body.get('group_id') or '').strip()
    if not folder or not os.path.isdir(folder):
        return jsonify(ok=False, message='目录不存在，请检查路径')
    if group_id and not find_group(load_data(), group_id):
        return jsonify(ok=False, message='指定的分组不存在')

    data = load_data()
    added, reused, skipped = [], [], []

    def is_preview(fn):
        return bool(re.search(r"preview|cover|poster|封面", fn, re.I))

    # 平铺目录：folder 直属就是散视频（如已整理好的壁纸素材文件夹），逐个登记
    flat_vids = []
    flat_mpkgs = []
    flat_pkgs = []
    for fn in os.listdir(folder):
        fp = os.path.join(folder, fn)
        if not os.path.isfile(fp): continue
        ext = os.path.splitext(fn)[1].lower()
        if ext in (".mp4", ".webm") and not is_preview(fn):
            flat_vids.append(fp)
        elif ext == ".mpkg":
            flat_mpkgs.append(fp)
        elif ext == ".pkg":
            flat_pkgs.append(fp)

    for src in flat_vids:
        title = os.path.splitext(os.path.basename(src))[0]
        try:
            url, _ = _copy_to_uploads(src, os.path.splitext(src)[1].lstrip("."))
            item, status = _register_wallpaper(data, url, title, group_id)
            (added if status == "added" else reused).append({"name": item["name"], "url": url})
        except OSError as e:
            skipped.append({"name": title, "reason": f"视频复制失败: {e}"})
    for mpkg in flat_mpkgs:
        label = re.sub(r"\W", "", os.path.splitext(os.path.basename(mpkg))[0])[:12]
        url, mtitle = _extract_mpkg(mpkg, label)
        title = mtitle or os.path.splitext(os.path.basename(mpkg))[0]
        if url:
            item, status = _register_wallpaper(data, url, title, group_id)
            (added if status == "added" else reused).append({"name": item["name"], "url": url})
        else:
            skipped.append({"name": title, "reason": "mpkg 内未提取到可用视频/图片"})
    for pkg in flat_pkgs:
        label = re.sub(r"\W", "", os.path.splitext(os.path.basename(pkg))[0])[:12]
        title = os.path.splitext(os.path.basename(pkg))[0]
        url = _extract_pkg_via_repkg(pkg, label)
        if not url:
            url = _extract_pkg_video(pkg, label)
        if not url:
            url = _extract_pkg_image(pkg, label)
        if url:
            item, status = _register_wallpaper(data, url, title, group_id)
            (added if status == "added" else reused).append({"name": item["name"], "url": url})
        else:
            skipped.append({"name": title, "reason": "pkg 内未提取到可用视频/图片（纯实时演算需录屏）"})
    if flat_vids or flat_mpkgs or flat_pkgs:
        save_data(data)
        return jsonify(ok=True, added=added, reused=reused, skipped=skipped)

    # 工程父目录：每个子目录是一个 WE 工程；若当前目录本身就是工程（含 project.json / scene.pkg），直接处理它
    def _looks_like_project(d):
        if os.path.exists(os.path.join(d, "project.json")):
            return True
        try:
            for f in os.listdir(d):
                if f.lower() == "scene.pkg":
                    return True
        except OSError:
            pass
        return False

    if _looks_like_project(folder):
        entries = [folder]
    else:
        entries = [os.path.join(folder, d) for d in os.listdir(folder)
                   if os.path.isdir(os.path.join(folder, d))]
        if not entries:
            entries = [folder]

    for proj_dir in entries:
        title = _read_pkg_title(proj_dir) or os.path.basename(proj_dir)
        # 1) 目录内自带视频文件（排除预览图）
        vids = []
        for root, _, fns in os.walk(proj_dir):
            for fn in fns:
                ext = os.path.splitext(fn)[1].lower()
                if ext in (".mp4", ".webm") and not is_preview(fn):
                    vids.append(os.path.join(root, fn))
        if vids:
            # 取体积最大的主视频
            vids.sort(key=lambda p: os.path.getsize(p), reverse=True)
            src = vids[0]
            try:
                url, _ = _copy_to_uploads(src, os.path.splitext(src)[1].lstrip("."))
                item, status = _register_wallpaper(data, url, title, group_id)
                (added if status == "added" else reused).append({"name": item["name"], "url": url})
                continue
            except OSError as e:
                skipped.append({"name": title, "reason": f"视频复制失败: {e}"})
                continue
        # 2) mpkg(zip) 直解 → scene.pkg 内嵌视频解包
        pkgs = [os.path.join(root, f) for root, _, fns in os.walk(proj_dir)
                for f in fns if f.lower() == "scene.pkg"]
        mpkgs = [os.path.join(root, f) for root, _, fns in os.walk(proj_dir)
                 for f in fns if f.lower().endswith(".mpkg")]
        label = re.sub(r"\W", "", os.path.basename(proj_dir))[:12]
        url = None
        if mpkgs:
            url, mtitle = _extract_mpkg(mpkgs[0], label)
            if mtitle:
                title = mtitle
        if not url and pkgs:
            url = _extract_pkg_via_repkg(pkgs[0], label)
            if not url:
                url = _extract_pkg_video(pkgs[0], label)
        # 3) 静态原图回退：目录预览/原图 → pkg 内裸 JPEG/PNG
        if not url:
            img = _find_dir_image(proj_dir)
            if img:
                try:
                    url, _ = _copy_to_uploads(img, os.path.splitext(img)[1].lstrip("."))
                except OSError:
                    url = None
        if not url and pkgs:
            url = _extract_pkg_image(pkgs[0], label)
        if url:
            item, status = _register_wallpaper(data, url, title, group_id)
            (added if status == "added" else reused).append({"name": item["name"], "url": url})
        else:
            skipped.append({"name": title, "reason": "纯实时演算且未提取到可用图片，需录屏"})
        continue

    save_data(data)
    return jsonify(ok=True, added=added, reused=reused, skipped=skipped)

@app.route('/api/wallpapers/import-pkg', methods=['POST'])
def api_wallpaper_import_pkg():
    """接收前端拖入/选择的 .pkg 场景包，调用 REPKG CLI（含裸切回退）提取主视频或图片入库。"""
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify(ok=False, message='没有收到 pkg 文件')
    if not f.filename.lower().endswith('.pkg'):
        return jsonify(ok=False, message='仅支持 .pkg 场景包')
    group_id = (request.form.get('group_id') or '').strip()
    data = load_data()
    if group_id and not find_group(data, group_id):
        return jsonify(ok=False, message='指定的分组不存在')
    blob = f.read()
    if len(blob) < 1024:
        return jsonify(ok=False, message='pkg 文件过小，可能已损坏')
    label = re.sub(r'\W', '', os.path.splitext(os.path.basename(f.filename))[0])[:12] or 'pkg'
    tmp = os.path.join(os.environ.get('TEMP', UPLOAD_DIR), f'_upload_pkg_{uuid.uuid4().hex}.pkg')
    try:
        with open(tmp, 'wb') as out:
            out.write(blob)
        url = _extract_pkg_via_repkg(tmp, label)
        if not url:
            url = _extract_pkg_video(tmp, label)
        if not url:
            url = _extract_pkg_image(tmp, label)
    except OSError as e:
        return jsonify(ok=False, message=f'读取失败: {e}')
    finally:
        try: os.remove(tmp)
        except OSError: pass
    if not url:
        return jsonify(ok=False, message='pkg 内未提取到可用视频或图片（纯实时演算需录屏）')
    title = os.path.splitext(os.path.basename(f.filename))[0]
    item, status = _register_wallpaper(data, url, title, group_id)
    save_data(data)
    return jsonify(ok=True, status=status, name=item['name'], url=url)

@app.route('/api/media-proxy')
def api_media_proxy():
    """代理远程图片/视频，规避防盗链与 Referer 限制，透传 Range 以支持视频拖动。"""
    target = request.args.get('url', '')
    target = _normalize_url(target)
    if not target or not urllib.parse.urlparse(target).scheme in ('http', 'https'):
        return jsonify(ok=False, message='无效的远程地址'), 400
    parsed = urllib.parse.urlparse(target)
    origin = f'{parsed.scheme}://{parsed.netloc}'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
        'Referer': origin + '/',
        'Accept': '*/*',
    }
    rng = request.headers.get('Range')
    if rng:
        headers['Range'] = rng
    req = urllib.request.Request(target, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=20, context=_SSL_CTX)
    except urllib.error.HTTPError as e:
        return jsonify(ok=False, message=f'远端返回 {e.code}'), e.code
    except Exception as e:
        return jsonify(ok=False, message=f'获取失败: {e}'), 502
    ct = resp.headers.get('Content-Type', 'application/octet-stream')
    cl = resp.headers.get('Content-Length')
    cr = resp.headers.get('Content-Range')
    def stream():
        try:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            try: resp.close()
            except Exception: pass
    out_headers = {'Content-Type': ct, 'Cache-Control': 'public, max-age=3600'}
    if cl: out_headers['Content-Length'] = cl
    if cr: out_headers['Content-Range'] = cr
    return Response(stream(), status=resp.status, headers=out_headers)

@app.route('/api/web-proxy')
def api_web_proxy():
    """反向代理网页：剥离 X-Frame-Options / CSP 等禁止内嵌的响应头，并改写绝对资源地址。"""
    target = request.args.get('url', '')
    target = _normalize_url(target)
    if not target or not urllib.parse.urlparse(target).scheme in ('http', 'https'):
        return jsonify(ok=False, message='无效的网页地址'), 400
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    }
    req = urllib.request.Request(target, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=20, context=_SSL_CTX)
        body = resp.read(2 * 1024 * 1024)
        ct = resp.headers.get('Content-Type', 'text/html')
    except urllib.error.HTTPError as e:
        return jsonify(ok=False, message=f'远端返回 {e.code}'), e.code
    except Exception as e:
        return jsonify(ok=False, message=f'获取失败: {e}'), 502
    # 跟随重定向后以最终落地 URL 为准，避免 base 指向原始域导致资源二次跳转
    final_url = resp.geturl() or target
    fparsed = urllib.parse.urlparse(final_url)
    origin = f'{fparsed.scheme}://{fparsed.netloc}'
    base_path = fparsed.path.rsplit('/', 1)[0] + '/' if '/' in fparsed.path else '/'
    base_href = origin + base_path
    if 'text/html' in ct:
        try:
            text = body.decode('utf-8', errors='replace')
        except Exception:
            text = body.decode('latin-1', errors='replace')
        # 剥离顶层框架破坏脚本（if(top!=self)top.location=self.location），避免内嵌时把父页面带偏或反复卡死
        text = re.sub(r'<script>\s*if\s*\(\s*top\s*!=\s*self\s*\)\s*top\.location\s*=\s*self\.location\s*;?\s*</script>', '', text, flags=re.I)
        text = re.sub(r'if\s*\(\s*top\s*!=\s*self\s*\)\s*top\.location\s*=\s*self\.location\s*;?', '', text, flags=re.I)
        # 注入 <base>，让相对资源走落地站；脚本/样式/图片链接保持原域以避免改写破坏
        base_tag = f'<base href="{base_href}">'
        if '<head>' in text.lower():
            text = text.replace('<head>', '<head>' + base_tag, 1).replace('<HEAD>', '<HEAD>' + base_tag, 1)
        elif '<html' in text.lower():
            text = text.replace('<html', base_tag + '<html', 1)
        else:
            text = base_tag + text
        body = text.encode('utf-8')
    return Response(body, status=resp.status, headers={'Content-Type': ct, 'X-Frame-Options': 'ALLOWALL'})

@app.route('/api/wallpaper-groups', methods=['POST'])
def api_add_group():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip() or '新分组'
    interval = int(body.get('interval', 30) or 0)
    g = {"id": uuid.uuid4().hex, "name": name, "interval": interval}
    data['wallpaper_groups'].append(g)
    save_data(data)
    return jsonify(ok=True, id=g['id'])

@app.route('/api/wallpaper-groups/<gid>', methods=['PUT'])
def api_update_group(gid):
    data = load_data()
    g = find_group(data, gid)
    if not g: return jsonify(ok=False, message='分组不存在')
    body = request.get_json(force=True, silent=True) or {}
    if 'name' in body and body['name'] is not None: g['name'] = str(body['name']).strip() or g['name']
    if 'interval' in body and body['interval'] is not None:
        try: g['interval'] = int(body['interval'])
        except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/wallpaper-groups/<gid>', methods=['DELETE'])
def api_delete_group(gid):
    data = load_data()
    if not find_group(data, gid): return jsonify(ok=False, message='不存在')
    if len(data['wallpaper_groups']) <= 1: return jsonify(ok=False, message='至少保留一个分组')
    data['wallpaper_groups'] = [g for g in data['wallpaper_groups'] if g['id'] != gid]
    for w in data['wallpapers']:
        _set_wall_groups(w, [x for x in _wall_group_ids(w) if x != gid])
    if data['settings'].get('active_group_id') == gid: data['settings']['active_group_id'] = data['wallpaper_groups'][0]['id']
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/profile', methods=['POST'])
def api_profile():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    old_av = (data.get('profile') or {}).get('avatar', '')
    new_av = body.get('avatar')
    # 换头像时：旧头像移入独立的 avatar_history 文件夹（不复制、不重复占空间），并改写引用
    if new_av and new_av != old_av:
        _archive_avatar(data, old_av)
    for k in ('nickname', 'avatar', 'birthday', 'signature'):
        if k in body: data['profile'][k] = body[k]
    if 'avatar' in body:
        _push_asset_history(data, 'avatar', data['profile'].get('avatar', ''))
    bday_str = data['profile'].get('birthday', '')
    if bday_str:
        try:
            bday = datetime.strptime(bday_str, '%Y-%m-%d')
            today = datetime.today()
            age = today.year - bday.year - ((today.month, today.day) < (bday.month, bday.day))
            data['profile']['age'] = str(age) if age >= 0 else ''
        except Exception: data['profile']['age'] = ''
    else: data['profile']['age'] = ''
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/settings', methods=['POST'])
def api_settings():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    if 'default_wallpaper' in body: data['settings']['default_wallpaper'] = body['default_wallpaper'] or ''
    if 'wallpaper_interval' in body:
        try: data['settings']['wallpaper_interval'] = int(body['wallpaper_interval'])
        except (TypeError, ValueError): pass
    if 'wallpaper_mode' in body:
        mode = body['wallpaper_mode']
        if mode in ('single', 'group'): data['settings']['wallpaper_mode'] = mode
    if 'active_group_id' in body:
        gid = body['active_group_id']
        if not gid or find_group(data, gid): data['settings']['active_group_id'] = gid or (data['wallpaper_groups'][0]['id'] if data['wallpaper_groups'] else '')
    if 'widgets' in body and isinstance(body['widgets'], dict):
        w = data['settings'].setdefault('widgets', {})
        for k in ('status', 'clock'):
            if k in body['widgets']: w[k] = bool(body['widgets'][k])
    if 'shell_bg_mode' in body:
        mode = body['shell_bg_mode']
        if mode in ('independent', 'blend', 'transparent'): data['settings']['shell_bg_mode'] = mode
    if 'autostart' in body:
        want = bool(body['autostart'])
        autostart_set(want)
        data['settings']['autostart'] = autostart_get()
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/notes', methods=['GET'])
def api_list_notes(): return jsonify(ok=True, notes=load_data().get('notes', []))

@app.route('/api/notes', methods=['POST'])
def api_add_note():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip() or '新笔记'
    content = body.get('content') or ''
    note = {"id": uuid.uuid4().hex, "name": name, "content": content, "anchors": body.get('anchors') or [], "pinned": False, "created_at": datetime.now().isoformat(timespec='seconds'), "updated_at": datetime.now().isoformat(timespec='seconds')}
    data.setdefault('notes', []).append(note)
    save_data(data)
    return jsonify(ok=True, note=note)

@app.route('/api/notes/<nid>', methods=['PUT'])
def api_update_note(nid):
    data = load_data()
    note = next((n for n in data.get('notes', []) if n['id'] == nid), None)
    if not note: return jsonify(ok=False, message='笔记不存在')
    body = request.get_json(force=True, silent=True) or {}
    touched = False
    if 'name' in body and body['name'] is not None: note['name'] = str(body['name']).strip() or note['name']; touched = True
    if 'content' in body and body['content'] is not None: note['content'] = str(body['content']); touched = True
    if 'pinned' in body: note['pinned'] = bool(body['pinned'])
    if 'anchors' in body and body['anchors'] is not None: note['anchors'] = body['anchors']
    if touched: note['updated_at'] = datetime.now().isoformat(timespec='seconds')
    save_data(data)
    return jsonify(ok=True, note=note)

@app.route('/api/notes/<nid>', methods=['DELETE'])
def api_delete_note(nid):
    data = load_data()
    data['notes'] = [n for n in data.get('notes', []) if n['id'] != nid]
    save_data(data)
    return jsonify(ok=True)

def _strip_html_text(t):
    t = re.sub(r'<[^>]+>', ' ', t or '')
    for ent, ch in (('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'")):
        t = t.replace(ent, ch)
    return t.strip()

@app.route('/api/cleanup/scan', methods=['POST'])
def api_cleanup_scan():
    """扫描三类无效条目：空内容备忘录、本地文件缺失的壁纸、路径对应不上的软件。仅返回清单，不删除。"""
    data = load_data()
    invalid_notes = []
    for n in data.get('notes', []):
        if not _strip_html_text(n.get('content', '')):
            invalid_notes.append({'id': n['id'], 'name': n.get('name') or '未命名'})
    invalid_walls = []
    for w in data.get('wallpapers', []):
        u = w.get('url', '') or ''
        if u.startswith('/static/uploads/'):
            if not os.path.exists(_url_to_local(u)):
                invalid_walls.append({'id': w['id'], 'name': w.get('name') or '壁纸'})
    invalid_soft = []
    hidden = set(data.get('hidden_software', []))
    def _scan_soft(s, builtin):
        sid = s.get('id')
        if not sid or sid in hidden:
            return
        if (s.get('type') or 'exe').lower() == 'url':
            return
        rp = _resolve_path(s.get('path', ''))
        if rp and not os.path.exists(rp):
            invalid_soft.append({'id': sid, 'name': s.get('name') or '未命名', 'builtin': builtin, 'type': s.get('type') or 'exe'})
    for s in SOFTWARE_LIST:
        _scan_soft(dict(s), True)
    for s in data.get('custom_software', []):
        _scan_soft(s, False)
    # 办公区文档：路径缺失 / 打不开 / 软件自带无关文档（仅自动扫描来源）
    invalid_docs = []
    for d in data.get('docs', []):
        dp = _resolve_path(d.get('path', ''))
        if not _doc_openable(dp):
            reason = 'missing' if (not dp or not os.path.exists(dp)) else 'unopenable'
            invalid_docs.append({'id': d['id'], 'name': d.get('name') or os.path.basename(d.get('path', '')) or '文档', 'reason': reason})
            continue
        if d.get('source') != 'manual' and dp and _doc_is_noise(dp, os.path.basename(dp)):
            invalid_docs.append({'id': d['id'], 'name': d.get('name') or os.path.basename(d.get('path', '')) or '文档', 'reason': 'noise'})
    # 办公区软件：apps 中 zone=office 且路径对应不上的条目
    invalid_office = []
    for a in data.get('apps', []):
        if a.get('zone') != 'office':
            continue
        ap = _resolve_path(a.get('path', ''))
        if ap and not os.path.exists(ap):
            invalid_office.append({'id': a['id'], 'name': a.get('name') or '办公软件'})
    return jsonify(ok=True, notes=invalid_notes, wallpapers=invalid_walls, software=invalid_soft,
                   docs=invalid_docs, office_apps=invalid_office)

def _normalize_url(raw):
    if not raw:
        return ''
    u = raw.strip()
    if not u:
        return ''
    if u.startswith(('/static/', '/uploads/', 'data:', 'about:')):
        return u
    if not urllib.parse.urlparse(u).scheme:
        if '.' in u.split('/')[0]:
            u = 'https://' + u
    return u

_MEDIA_EXT = re.compile(r'\.(png|jpe?g|gif|webp|bmp|mp4|webm)(\?|#|$)', re.I)

def _is_media_url(u):
    return bool(_MEDIA_EXT.search(u or ''))

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

def _fetch_og_image(url):
    """抓取网页封面：优先 og:image/twitter:image，缺失时降级取首图；失败返回空串。"""
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
            'Accept': 'text/html,*/*',
        })
        resp = urllib.request.urlopen(req, timeout=8, context=_SSL_CTX)
        ct = resp.headers.get('Content-Type', '')
        if 'text/html' not in ct:
            return ''
        body = resp.read(512 * 1024).decode('utf-8', errors='replace')
        resp.close()

        def _abs(img):
            img = urllib.parse.urljoin(url, (img or '').strip())
            return img if urllib.parse.urlparse(img).scheme in ('http', 'https') else ''

        m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]*content=["\']([^"\']+)["\']', body) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)["\']', body)
        if m:
            hit = _abs(m.group(1))
            if hit:
                return hit

        # 降级：取正文首图，跳过 data: 内嵌、logo/icon、1x1 占位
        for src in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', body, re.I):
            low = src.lower()
            if low.startswith('data:') or 'icon' in low or 'logo' in low or 'spacer' in low:
                continue
            hit = _abs(src)
            if hit:
                return hit
    except Exception:
        return ''
    return ''

@app.route('/api/bookmarks', methods=['GET'])
def api_list_bookmarks():
    return jsonify(ok=True, bookmarks=load_data().get('bookmarks', []))

@app.route('/api/bookmarks', methods=['POST'])
def api_add_bookmark():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    url = _normalize_url(body.get('url') or '')
    if not url:
        return jsonify(ok=False, message='缺少网址')
    name = (body.get('name') or '').strip() or os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '收藏网页'
    if not data.get('bookmarks'):
        data['bookmarks'] = []
    exist = next((b for b in data['bookmarks'] if b.get('url') == url), None)
    if exist:
        return jsonify(ok=True, bookmark=exist, reused=True)
    bm = {"id": uuid.uuid4().hex, "name": _safe_filename(name)[:60], "url": url,
          "created_at": datetime.now().isoformat(timespec='seconds')}
    data['bookmarks'].append(bm)
    save_data(data)
    return jsonify(ok=True, bookmark=bm)

@app.route('/api/bookmarks/<bid>', methods=['DELETE'])
def api_delete_bookmark(bid):
    data = load_data()
    data['bookmarks'] = [b for b in data.get('bookmarks', []) if b.get('id') != bid]
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/bookmarks/<bid>', methods=['PUT'])
def api_rename_bookmark(bid):
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip()
    if not name:
        return jsonify(ok=False, message='名称不能为空')
    for b in data.get('bookmarks', []):
        if b.get('id') == bid:
            b['name'] = _safe_filename(name)[:60]
            save_data(data)
            return jsonify(ok=True, bookmark=b)
    return jsonify(ok=False, message='收藏不存在')

@app.route('/api/bookmarks/fetch-title', methods=['POST'])
def api_fetch_bookmark_title():
    body = request.get_json(force=True, silent=True) or {}
    url = _normalize_url(body.get('url') or '')
    if not url.startswith('http'):
        return jsonify(ok=False, title='')
    title = ''
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = resp.read(300000)
            ctype = resp.headers.get('Content-Type', '')
        m = re.search(r'charset=([\w-]+)', ctype)
        enc = m.group(1) if m else 'utf-8'
        try:
            html = raw.decode(enc, errors='ignore')
        except LookupError:
            html = raw.decode('utf-8', errors='ignore')
        tm = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
        if tm:
            title = re.sub(r'<[^>]+>', '', tm.group(1))
            title = re.sub(r'\s+', ' ', title).strip()[:60]
    except Exception:
        title = ''
    if not title:
        title = urllib.parse.urlparse(url).netloc or '收藏网页'
    return jsonify(ok=True, title=title)

@app.route('/api/bookmarks/batch', methods=['POST'])
def api_add_bookmarks_batch():
    data = load_data()
    if not data.get('bookmarks'):
        data['bookmarks'] = []
    body = request.get_json(force=True, silent=True) or {}
    items = body.get('items') or []
    if isinstance(items, str):
        items = [{'url': x} for x in items.splitlines()]
    added, skipped = [], 0
    existing_urls = {b.get('url') for b in data['bookmarks']}
    for it in items:
        if not isinstance(it, dict):
            it = {'url': str(it)}
        url = _normalize_url(it.get('url') or '')
        if not url:
            skipped += 1
            continue
        if url in existing_urls:
            skipped += 1
            continue
        name = (it.get('name') or '').strip() or os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '收藏网页'
        bm = {"id": uuid.uuid4().hex, "name": _safe_filename(name)[:60], "url": url,
              "created_at": datetime.now().isoformat(timespec='seconds')}
        data['bookmarks'].append(bm)
        existing_urls.add(url)
        added.append(bm)
    save_data(data)
    return jsonify(ok=True, added=added, skipped=skipped, total=len(data['bookmarks']))

FLAG_STORE = {'web': 'web_flags', 'app': 'app_flags', 'wall': 'wall_flags'}

@app.route('/api/flags', methods=['POST'])
def api_upsert_flag():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    domain = body.get('domain')
    if domain not in FLAG_STORE:
        return jsonify(ok=False, message='无效标记域')
    key = (body.get('key') or '').strip()
    if domain == 'web':
        key = _normalize_url(key)
    if not key:
        return jsonify(ok=False, message='缺少标识')
    store_key = FLAG_STORE[domain]
    if not isinstance(data.get(store_key), dict):
        data[store_key] = {}
    store = data[store_key]
    flag = dict(store.get(key) or {})
    if 'liked' in body:
        flag['liked'] = bool(body.get('liked'))
    if 'starred' in body:
        flag['starred'] = bool(body.get('starred'))
        if flag['starred']:
            flag['liked'] = True  # 收藏默认喜欢；喜欢不反向联动收藏
    if domain == 'web' and 'name' in body:
        nm = (body.get('name') or '').strip()
        if nm:
            flag['name'] = _safe_filename(nm)[:60]
        else:
            flag.pop('name', None)
    if domain == 'web' and 'category' in body:
        cat = (body.get('category') or '').strip()
        if cat:
            flag['category'] = cat[:20]
        else:
            flag.pop('category', None)
    if not flag.get('liked') and not flag.get('starred') and not flag.get('name') and not flag.get('category'):
        store.pop(key, None)
    else:
        store[key] = flag
    save_data(data)
    return jsonify(ok=True, flag=store.get(key, {}))

SILICONFLOW_API_URL = "https://api.siliconflow.cn/v1/chat/completions"
SILICONFLOW_MODEL = "tencent/Hunyuan-MT-7B"
LANG_NAMES = {'zh-CN': '中文', 'en': '英文', 'ja': '日文', 'ko': '韩文', 'ru': '俄文', 'fr': '法文', 'de': '德文'}

# 翻译结果内存缓存：逐行批量翻译时重复短句直接命中，减少外网请求与失败概率
_TR_CACHE = {}
_TR_CACHE_MAX = 500

def _mm_lang(code):
    """归一到 MyMemory/Google 使用的短语言码。"""
    c = (code or '').split('-')[0].lower()
    return 'zh-CN' if c == 'zh' else c

def _http_json(url, data=None, headers=None, timeout=10, retries=1):
    h = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    if headers: h.update(headers)
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        h["Content-Type"] = "application/json"
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.4)
    raise last_err

def _dict_youdao(word):
    url = ("https://dict.youdao.com/suggest?num=3&ver=3.0&doctype=json&cache=false&le=en&q=" + urllib.parse.quote(word))
    try: data = _http_json(url, timeout=5)
    except Exception: return ""
    entries = ((data.get("data") or {}).get("entries") or [])
    return "\n".join([(e.get("explain") or "").strip() for e in entries[:3] if e.get("explain")])

def _tr_hunyuan(text, target_lang, api_key):
    if not api_key: raise RuntimeError("未配置 SILICONFLOW_API_KEY")
    lang_name = LANG_NAMES.get(target_lang, '中文')
    prompt = f"把下面的文本翻译成{lang_name}，只输出译文，不要额外解释。\n\n{text}"
    data = {"model": SILICONFLOW_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0.1, "max_tokens": 4000, "stream": False}
    headers = {"Authorization": "Bearer " + api_key}
    resp = _http_json(SILICONFLOW_API_URL, data=data, headers=headers, timeout=25)
    choices = resp.get("choices") or []
    if not choices: raise RuntimeError("SiliconFlow 返回为空")
    return (((choices[0] or {}).get("message") or {}).get("content") or "").strip()

def _tr_google(text, target_lang):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=" + urllib.parse.quote(target_lang) + "&dt=t&q=" + urllib.parse.quote(text))
    data = _http_json(url, timeout=2)
    return "".join(seg[0] for seg in (data[0] or []) if seg and seg[0])

_DEEPL_LANG = {'zh': 'ZH', 'en': 'EN', 'ja': 'JA', 'ko': 'KO', 'ru': 'RU',
                'fr': 'FR', 'de': 'DE', 'es': 'ES'}

def _deepl_lang(code):
    c = (code or '').split('-')[0].lower()
    return _DEEPL_LANG.get(c, 'EN' if c == 'en' else 'ZH')

def _tr_deepl(text, target_lang):
    """DeepL 匿名 oneshot 兜底源；匿名额度对部分方向会回原文，回原文按失败处理，不冒充译文。"""
    data = {"text": [text], "target_lang": _deepl_lang(target_lang)}
    resp = _http_json("https://oneshot-free.www.deepl.com/v1/translate",
                      data=data, timeout=6)
    tr = resp.get("translations") or []
    if not tr:
        return ""
    out = (tr[0].get("text") or "").strip()
    if not out or out.strip().lower() == text.strip().lower():
        return ""
    return out

def _tr_mymemory(text, target_lang):
    to = _mm_lang(target_lang)
    has_zh = any('\u4e00' <= ch <= '\u9fa5' for ch in text)
    # 按原文是否含中文判定源语言，避免 langpair 方向写死导致译反
    if has_zh:
        pair = f"zh-CN|{to}"
    else:
        src = 'en' if to.startswith('zh') else 'auto'
        pair = f"{src}|{to}"
    url = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text) + "&langpair=" + urllib.parse.quote(pair))
    data = _http_json(url, timeout=6)
    txt = (data.get("responseData") or {}).get("translatedText", "")
    up = txt.upper()
    if "INVALID SOURCE" in up or "LANGPAIR" in up or "EXAMPLE:" in up:
        return ""
    return txt

@app.route('/api/translate', methods=['POST'])
def api_translate():
    body = request.get_json(force=True, silent=True) or {}
    text = (body.get('text') or '').strip()
    api_key = (body.get('apiKey') or '').strip()
    target_lang = (body.get('targetLang') or 'auto').strip()
    if not text: return jsonify(ok=False, message='文本为空')
    if len(text) > 5000: text = text[:5000]

    if target_lang == 'auto':
        zh_count = sum(1 for ch in text if '\u4e00' <= ch <= '\u9fa5')
        total = len(text.replace(' ', '')) or 1
        to_en = (zh_count / total) > 0.15
        target_lang = 'en' if to_en else 'zh-CN'
        if not to_en and len(text) <= 24 and text.replace(' ', '').isalpha():
            try:
                d = _dict_youdao(text)
                if d:
                    log_api_usage('dict', len(text), True)
                    return jsonify(ok=True, to=target_lang, source='dict', text=d)
            except Exception: pass

    ck = (text, target_lang)
    if ck in _TR_CACHE:
        return jsonify(ok=True, to=target_lang, source='cache', text=_TR_CACHE[ck])

    def _cache_put(out):
        if not out or not out.strip(): return
        if len(_TR_CACHE) >= _TR_CACHE_MAX: _TR_CACHE.pop(next(iter(_TR_CACHE)))
        _TR_CACHE[ck] = out.strip()

    if api_key:
        try:
            out = _tr_hunyuan(text, target_lang, api_key)
            if out:
                _cache_put(out)
                log_api_usage('hunyuan', len(text), True)
                return jsonify(ok=True, to=target_lang, source='hunyuan', text=out)
        except Exception as e: app.logger.warning(f"Hunyuan 失败: {e}")

    try:
        out = _tr_google(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('google', len(text), True)
            return jsonify(ok=True, to=target_lang, source='google', text=out.strip())
    except Exception as e: app.logger.warning(f"Google 失败: {e}")

    try:
        out = _tr_mymemory(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('mymemory', len(text), True)
            return jsonify(ok=True, to=target_lang, source='mymemory', text=out.strip())
    except Exception as e: app.logger.warning(f"MyMemory 失败: {e}")

    try:
        out = _tr_deepl(text, target_lang)
        if out and out.strip():
            _cache_put(out)
            log_api_usage('deepl', len(text), True)
            return jsonify(ok=True, to=target_lang, source='deepl', text=out.strip())
    except Exception as e: app.logger.warning(f"DeepL 失败: {e}")

    log_api_usage('all_failed', len(text), False)
    return jsonify(ok=False, message='所有翻译服务均不可用')

def open_browser():
    import webbrowser, time, socket, subprocess
    # 等待本地后端端口真正就绪后再打开浏览器，避免启动瞬间“拒绝连接”
    for _ in range(60):  # 最多等待约 6 秒
        try:
            with socket.create_connection(('127.0.0.1', PORT), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    url = f'http://127.0.0.1:{PORT}'
    # 网页版优先用 Microsoft Edge 打开；未安装 Edge 时回退系统默认浏览器
    edge = None
    for env in ('ProgramFiles(x86)', 'ProgramFiles'):
        cand = os.path.join(os.environ.get(env, ''), 'Microsoft', 'Edge', 'Application', 'msedge.exe')
        if cand and os.path.isfile(cand):
            edge = cand
            break
    if edge:
        try:
            subprocess.Popen([edge, url], close_fds=True)
            return
        except Exception:
            pass
    webbrowser.open(url)

def _music_dir_files():
    on_disk = set()
    if os.path.isdir(MUSIC_DIR):
        for fn in os.listdir(MUSIC_DIR):
            fp = os.path.join(MUSIC_DIR, fn)
            if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in _AUDIO_EXT:
                on_disk.add(fn)
    return on_disk

def _music_display_name(fn, title):
    return title or os.path.splitext(fn)[0]

def _music_track_norm(t):
    tr = dict(t or {})
    tr.setdefault('title', '')
    tr.setdefault('group_id', '')
    tr.setdefault('volume', 1.0)
    tr.setdefault('speed', 1.0)
    tr.setdefault('liked', False)
    tr.setdefault('starred', False)
    try: tr['volume'] = max(0.0, min(1.0, float(tr['volume'])))
    except (TypeError, ValueError): tr['volume'] = 1.0
    try: tr['speed'] = max(0.1, min(3.0, float(tr['speed'])))
    except (TypeError, ValueError): tr['speed'] = 1.0
    tr['liked'] = bool(tr['liked'])
    tr['starred'] = bool(tr['starred'])
    return tr

def _music_item(tr):
    return {"file": tr['file'], "name": _music_display_name(tr['file'], tr['title']),
            "title": tr['title'], "url": f'/static/music/{tr["file"]}',
            "group_id": tr['group_id'], "volume": tr['volume'], "speed": tr.get('speed', 1.0),
            "liked": tr['liked'], "starred": tr['starred']}

def find_music_group(data, gid):
    return next((g for g in data.get('music_groups', []) if g.get('id') == gid), None)

@app.route('/api/music/list')
def api_list_music():
    data = load_data()
    tracks = data.get('music_tracks', [])
    on_disk = _music_dir_files()
    items, seen = [], set()
    for t in tracks:
        fn = t.get('file')
        if fn in on_disk:
            seen.add(fn)
            items.append(_music_item(_music_track_norm(t)))
    for fn in sorted(on_disk):
        if fn not in seen:
            items.append(_music_item({'file': fn, 'title': '', 'group_id': '', 'volume': 1.0, 'liked': False, 'starred': False}))
    settings = data.get('settings', {})
    return jsonify(ok=True, files=items, groups=data.get('music_groups', []),
                   settings={'music_mode': settings.get('music_mode', 'all'),
                             'active_music_group_id': settings.get('active_music_group_id', ''),
                             'music_play': settings.get('music_play', 'loop'),
                             'music_rate_all': float(settings.get('music_rate_all', 1.0) or 1.0),
                             'music_rate_group': float(settings.get('music_rate_group', 1.0) or 1.0)})

@app.route('/api/music/upload', methods=['POST'])
def api_music_upload():
    f = request.files.get('file')
    if not f or not f.filename: return jsonify(ok=False, message='没有收到音乐文件')
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in _AUDIO_EXT: return jsonify(ok=False, message='仅支持音频：mp3/flac/wav/m4a/ogg')
    content = f.read()
    md5 = hashlib.md5(content).hexdigest()
    for fn in (os.listdir(MUSIC_DIR) if os.path.isdir(MUSIC_DIR) else []):
        fp = os.path.join(MUSIC_DIR, fn)
        if os.path.isfile(fp) and os.path.getsize(fp) == len(content):
            with open(fp, 'rb') as old:
                if hashlib.md5(old.read()).hexdigest() == md5:
                    return jsonify(ok=True, file=fn, reused=True)
    base = _safe_filename(os.path.splitext(f.filename)[0])
    name, idx = f"{base}{ext}", 1
    while os.path.exists(os.path.join(MUSIC_DIR, name)):
        name, idx = f"{base}_{idx}{ext}", idx + 1
    with open(os.path.join(MUSIC_DIR, name), 'wb') as out: out.write(content)
    data = load_data()
    tracks = data.setdefault('music_tracks', [])
    if not any(t.get('file') == name for t in tracks):
        def_gid = (data.get('music_groups') or [{}])[0].get('id', '')
        tracks.append({'file': name, 'title': '', 'group_id': def_gid, 'volume': 1.0, 'liked': False, 'starred': False})
        save_data(data)
    return jsonify(ok=True, file=name, reused=False)

@app.route('/api/music/<path:file>', methods=['PUT'])
def api_music_update(file):
    body = request.get_json(force=True, silent=True) or {}
    data = load_data()
    tracks = data.setdefault('music_tracks', [])
    tr = next((x for x in tracks if x.get('file') == file), None)
    if tr is None:
        tr = {'file': file}
        tracks.append(tr)
    tr = _music_track_norm(tr)
    if 'title' in body: tr['title'] = str(body.get('title') or '').strip()
    if 'group_id' in body:
        gid = str(body.get('group_id') or '')
        tr['group_id'] = gid if (not gid or find_music_group(data, gid)) else ''
    if 'volume' in body:
        try: tr['volume'] = max(0.0, min(1.0, float(body.get('volume'))))
        except (TypeError, ValueError): pass
    if 'speed' in body:
        try: tr['speed'] = max(0.1, min(3.0, float(body.get('speed'))))
        except (TypeError, ValueError): pass
    if 'liked' in body: tr['liked'] = bool(body.get('liked'))
    if 'starred' in body:
        tr['starred'] = bool(body.get('starred'))
        if tr['starred']: tr['liked'] = True
    # 回写原条目
    for i, x in enumerate(tracks):
        if x.get('file') == file: tracks[i] = tr
    save_data(data)
    return jsonify(ok=True, track=_music_item(tr))

@app.route('/api/music/<path:file>', methods=['DELETE'])
def api_music_delete(file):
    data = load_data()
    before = len(data.get('music_tracks', []))
    data['music_tracks'] = [t for t in data.get('music_tracks', []) if t.get('file') != file]
    if len(data['music_tracks']) == before:
        return jsonify(ok=False, message='曲目不存在')
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/music/reorder', methods=['POST'])
def api_music_reorder():
    body = request.get_json(force=True, silent=True) or {}
    files = body.get('files') or []
    data = load_data()
    old = {t.get('file'): _music_track_norm(t) for t in data.get('music_tracks', [])}
    on_disk = _music_dir_files()
    tracks = [old[fn] for fn in files if fn in on_disk and fn in old]
    for fn in sorted(on_disk):
        if fn not in files:
            tracks.append(old.get(fn, {'file': fn, 'title': '', 'group_id': '', 'volume': 1.0, 'liked': False, 'starred': False}))
    data['music_tracks'] = tracks
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/music/groups', methods=['POST'])
def api_music_group_add():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip() or '新分组'
    interval = int(body.get('interval', 30) or 0)
    g = {"id": uuid.uuid4().hex, "name": name, "interval": interval}
    data.setdefault('music_groups', []).append(g)
    save_data(data)
    return jsonify(ok=True, id=g['id'])

@app.route('/api/music/groups/<gid>', methods=['PUT'])
def api_music_group_update(gid):
    data = load_data()
    g = find_music_group(data, gid)
    if not g: return jsonify(ok=False, message='分组不存在')
    body = request.get_json(force=True, silent=True) or {}
    if 'name' in body and body['name'] is not None: g['name'] = str(body['name']).strip() or g['name']
    if 'interval' in body and body['interval'] is not None:
        try: g['interval'] = int(body['interval'])
        except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/music/groups/<gid>', methods=['DELETE'])
def api_music_group_delete(gid):
    data = load_data()
    if not find_music_group(data, gid): return jsonify(ok=False, message='不存在')
    if len(data.get('music_groups', [])) <= 1: return jsonify(ok=False, message='至少保留一个分组')
    data['music_groups'] = [g for g in data['music_groups'] if g['id'] != gid]
    for t in data.get('music_tracks', []):
        if t.get('group_id') == gid: t['group_id'] = ''
    if data.get('settings', {}).get('active_music_group_id') == gid:
        data['settings']['active_music_group_id'] = data['music_groups'][0]['id']
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/music/settings', methods=['POST'])
def api_music_settings():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    s = data.setdefault('settings', {})
    if 'music_mode' in body and body['music_mode'] in ('all', 'group'):
        s['music_mode'] = body['music_mode']
    if 'active_music_group_id' in body:
        gid = body['active_music_group_id']
        if not gid or find_music_group(data, gid):
            s['active_music_group_id'] = gid or (data['music_groups'][0]['id'] if data.get('music_groups') else '')
    if 'music_play' in body and body['music_play'] in ('loop', 'carousel'):
        s['music_play'] = body['music_play']
    for _rk in ('music_rate_all', 'music_rate_group'):
        if _rk in body:
            try: s[_rk] = max(0.1, min(3.0, float(body[_rk])))
            except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)

# 备份随包带走的 uploads 子目录（不含 wallpaper 大视频）
UPLOAD_BACKUP_SUBDIRS = ('avatar', 'avatar_history', 'cover', 'audio')

@app.route('/api/backup/export')
def api_backup_export():
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    zip_path = os.path.join(BACKUP_DIR, f'backup_{ts}.zip')
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        if os.path.isfile(DATA_FILE):
            z.write(DATA_FILE, 'data/data.json')
        for sub in UPLOAD_BACKUP_SUBDIRS:
            base = os.path.join(UPLOAD_DIR, sub)
            if os.path.isdir(base):
                for root, _, fns in os.walk(base):
                    for fn in fns:
                        fp = os.path.join(root, fn)
                        rel = os.path.relpath(fp, BASE_DIR).replace('\\', '/')
                        z.write(fp, rel)
        if os.path.isdir(MUSIC_DIR):
            for root, _, fns in os.walk(MUSIC_DIR):
                for fn in fns:
                    fp = os.path.join(root, fn)
                    rel = os.path.relpath(fp, BASE_DIR).replace('\\', '/')
                    z.write(fp, rel)
    return send_file(zip_path, as_attachment=True, download_name=f'SevenStars_backup_{ts}.zip')

@app.route('/api/backup/import', methods=['POST'])
def api_backup_import():
    f = request.files.get('file')
    if not f: return jsonify(ok=False, message='没有收到备份文件')
    tmp = tempfile.mkdtemp(dir=BACKUP_DIR)
    try:
        with zipfile.ZipFile(f.stream) as z:
            for m in z.namelist():
                target = os.path.normpath(os.path.join(tmp, m))
                if not target.startswith(os.path.normpath(tmp)):
                    return jsonify(ok=False, message='备份包含非法路径')
            z.extractall(tmp)
        data_json = os.path.join(tmp, 'data', 'data.json')
        if not os.path.isfile(data_json):
            return jsonify(ok=False, message='备份包缺少 data/data.json')
        with open(data_json, 'r', encoding='utf-8') as fh:
            json.load(fh)
        snap = os.path.join(BACKUP_DIR, f'pre_import_{datetime.now().strftime("%Y%m%d_%H%M%S")}')
        os.makedirs(snap, exist_ok=True)
        if os.path.isfile(DATA_FILE):
            shutil.copy2(DATA_FILE, os.path.join(snap, 'data.json'))
        for sub in UPLOAD_BACKUP_SUBDIRS:
            base = os.path.join(UPLOAD_DIR, sub)
            if os.path.isdir(base):
                shutil.copytree(base, os.path.join(snap, f'uploads_{sub}'))
        if os.path.isdir(MUSIC_DIR):
            shutil.copytree(MUSIC_DIR, os.path.join(snap, 'music'))
        if os.path.isfile(data_json):
            shutil.copy2(data_json, DATA_FILE)
        for sub in UPLOAD_BACKUP_SUBDIRS:
            src = os.path.join(tmp, 'static', 'uploads', sub)
            if os.path.isdir(src):
                dst = os.path.join(UPLOAD_DIR, sub)
                if os.path.isdir(dst): shutil.rmtree(dst)
                shutil.copytree(src, dst)
        src_music = os.path.join(tmp, 'static', 'music')
        if os.path.isdir(src_music):
            if os.path.isdir(MUSIC_DIR): shutil.rmtree(MUSIC_DIR)
            shutil.copytree(src_music, MUSIC_DIR)
        return jsonify(ok=True, message='备份已还原')
    except zipfile.BadZipFile:
        return jsonify(ok=False, message='备份包不是有效的 zip 文件')
    except Exception as e:
        return jsonify(ok=False, message=f'还原失败：{e}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ===== 第二桌面扩展：自启 / 系统状态 / 寻路候选 / lnk 解析 =====

def _shell_exe_path():
    """主程序 exe 路径（开机自启要拉起的对象）。打包态在便携根；开发态兜底后端目录。"""
    if getattr(sys, 'frozen', False):
        cand = os.path.join(APP_ROOT, '七星启动器.exe')
        if os.path.isfile(cand): return cand
    return sys.executable


def _autostart_reg():
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                          winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)


def autostart_get():
    """读当前开机自启状态：注册表存在且指向本主程序视为已开启。"""
    try:
        import winreg
        key = _autostart_reg()
        try:
            v, _ = winreg.QueryValueEx(key, 'SevenStarsLauncher')
            winreg.CloseKey(key)
            return bool(v) and os.path.normcase(str(v).strip('"')) == os.path.normcase(_shell_exe_path())
        except OSError:
            winreg.CloseKey(key)
            return False
    except Exception:
        return False


def autostart_set(on):
    import winreg
    exe = _shell_exe_path()
    key = _autostart_reg()
    try:
        if on:
            winreg.SetValueEx(key, 'SevenStarsLauncher', 0, winreg.REG_SZ, f'"{exe}"')
        else:
            try: winreg.DeleteValue(key, 'SevenStarsLauncher')
            except OSError: pass
    finally:
        winreg.CloseKey(key)
    return autostart_get()


# ---- 系统状态采集（ctypes 原生，不引入 psutil 依赖） ----
_cpu_last = None

def _system_status():
    global _cpu_last
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    # CPU：两次 GetSystemTimes 差值占比
    idle = wintypes.FILETIME(); kern = wintypes.FILETIME(); user = wintypes.FILETIME()
    cpu_pct = None
    try:
        k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
        def _ft(ft): return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
        cur = (_ft(idle), _ft(kern), _ft(user))
        if _cpu_last is not None:
            d_idle = cur[0] - _cpu_last[0]
            d_total = (cur[1] - _cpu_last[1]) + (cur[2] - _cpu_last[2])
            if d_total > 0:
                cpu_pct = round(max(0, min(100, (1 - d_idle / d_total) * 100)), 1)
        _cpu_last = cur
    except Exception:
        _cpu_last = None
    # 内存：GlobalMemoryStatusEx
    mem = {'total': 0, 'avail': 0, 'percent': 0}
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [('dwLength', wintypes.DWORD), ('dwMemoryLoad', wintypes.DWORD),
                        ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                        ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                        ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                        ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
        ms = MEMORYSTATUSEX(); ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        k32.GlobalMemoryStatusEx(ctypes.byref(ms))
        mem = {'total': ms.ullTotalPhys, 'avail': ms.ullAvailPhys, 'percent': ms.dwMemoryLoad}
    except Exception:
        pass
    # 磁盘：各存在盘符根
    disks = []
    try:
        for base in _existing_drives():
            try:
                du = shutil.disk_usage(base)
                disks.append({'drive': base[:2], 'total': du.total, 'used': du.used, 'free': du.free,
                              'percent': round(du.used / du.total * 100, 1) if du.total else 0})
            except Exception:
                continue
    except Exception:
        pass
    # 电池：GetSystemPowerStatus
    bat = {'ac': None, 'percent': None, 'charging': None}
    try:
        class POWERSTATUS(ctypes.Structure):
            _fields_ = [('ACLineStatus', wintypes.BYTE), ('BatteryFlag', wintypes.BYTE),
                        ('BatteryLifePercent', wintypes.BYTE), ('Reserved1', wintypes.BYTE),
                        ('BatteryLifeTime', wintypes.DWORD), ('BatteryFullLifeTime', wintypes.DWORD)]
        ps = POWERSTATUS(); k32.GetSystemPowerStatus(ctypes.byref(ps))
        bat['ac'] = (ps.ACLineStatus == 1)
        bat['charging'] = (ps.BatteryFlag == 4)
        if ps.BatteryLifePercent <= 100: bat['percent'] = ps.BatteryLifePercent
    except Exception:
        pass
    return {'cpu': cpu_pct, 'mem': mem, 'disks': disks, 'battery': bat}


def _relocate_candidates(p, limit=8):
    """原路径失效时，返回排序后的候选路径列表（多命中供前端选择），不写入重定位缓存。"""
    if not p: return []
    fn = os.path.basename(p)
    if not fn or fn in ('.', '..'): return []
    _refresh_pkg_roots()
    parent = os.path.basename(os.path.dirname(p))
    fn_low = fn.lower()
    seen = {}
    deadline = time.time() + 4.0  # 整体寻路时限，超时即返回已命中候选，避免阻塞前端
    def add(cand, tier):
        nc = os.path.normcase(cand)
        if nc not in seen or tier < seen[nc]: seen[nc] = tier
    reg_hit = _reg_locate_by_name(fn)
    if reg_hit: add(reg_hit, 0)
    _, rel = os.path.splitdrive(p); rel = rel.lstrip(os.sep)
    if rel:
        for drv in _existing_drives():
            cand = os.path.join(drv, rel)
            if os.path.exists(cand): add(cand, 0)
        for leg in _PKG_EXTRA_ROOTS + _existing_legacy_roots():
            cand = os.path.join(leg, rel)
            if os.path.exists(cand): add(cand, 0)
    def scan(root, depth, tier, cap=1200):
        try:
            for dirpath, files in _walk_limited(root, depth, cap=cap, noise=_RELO_NOISE):
                if time.time() > deadline: return
                hit = next((f for f in files if f.lower() == fn_low and _is_executable_path(f)), None)
                if hit:
                    cand = os.path.join(dirpath, hit)
                    t = tier if os.path.basename(dirpath).lower() == parent.lower() else tier + 1
                    add(cand, t)
        except Exception:
            return
    # 庞大用户目录深扫收益低且极易超时，寻路深扫时跳过，仅保留程序安装/游戏库/包根
    _HEAVY = ('users', 'appdata', 'roaming', 'local', 'programdata', 'desktop',
              'downloads', 'documents', 'music', 'pictures', 'videos', 'tencent files', 'wechat files')
    def _light(root):
        low = os.path.normcase(root).replace('/', '\\').rstrip('\\')
        parts = low.split('\\')
        return not any(part in _HEAVY for part in parts)
    for root in _drive_parent_dirs(parent): scan(root, 3, 0)
    if time.time() <= deadline:
        for root in _drive_roots(): scan(root, 1, 1)
    if time.time() <= deadline:
        for root in _common_search_roots():
            if _light(root): scan(root, 3, 1)
            if time.time() > deadline: break
    items = sorted(seen.items(), key=lambda kv: (kv[1], 0 if _in_pkg_root(kv[0]) else 1, kv[0].count(os.sep)))
    return [c for c, _ in items[:limit]]


def _parse_lnk_batch(paths):
    """一次 PowerShell 进程批量解析多个 .lnk，返回 {lnk: {target,workdir,args}}；失败返回空 dict。"""
    paths = [p for p in paths if p]
    if not paths: return {}
    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(paths, tmp, ensure_ascii=False); tmp.close()
        tmp_q = tmp.name.replace("'", "''")
        ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "$paths = Get-Content -Raw -Encoding UTF8 '" + tmp_q + "' | ConvertFrom-Json; "
              "$s = New-Object -ComObject WScript.Shell; $o = @(); "
              "foreach ($p in $paths) { try { $sc = $s.CreateShortcut($p); "
              "$o += [pscustomobject]@{ lnk = $p; target = $sc.TargetPath; workdir = $sc.WorkingDirectory; args = $sc.Arguments } } catch {} }; "
              "($o | ConvertTo-Json -Compress)")
        r = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True,
                           timeout=30, creationflags=0x08000000)
        out_txt = (r.stdout or b'').decode('utf-8', errors='replace').strip()
        if r.returncode != 0 or not out_txt: return {}
        data = json.loads(out_txt)
        if isinstance(data, dict): data = [data]
        out = {}
        for it in data:
            if isinstance(it, dict) and it.get('lnk'):
                out[it['lnk']] = {'target': it.get('target') or '', 'workdir': it.get('workdir') or '', 'args': it.get('args') or ''}
        return out
    except Exception:
        return {}
    finally:
        if tmp:
            try: os.remove(tmp.name)
            except Exception: pass


def _lnk_scan_dirs():
    dirs = []
    def add(d):
        if d and os.path.isdir(d) and os.path.normcase(d) not in [os.path.normcase(x) for x in dirs]:
            dirs.append(d)
    add(os.path.join(os.environ.get('USERPROFILE', ''), 'Desktop'))
    add(os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs'))
    add(os.path.join(os.environ.get('ProgramData', ''), r'Microsoft\Windows\Start Menu\Programs'))
    pub = os.environ.get('PUBLIC') or os.path.join(os.environ.get('SystemDrive', 'C:') + '\\Users', 'Public')
    add(os.path.join(pub, 'Desktop'))
    return dirs


# ---- 开机自启 ----
@app.route('/api/autostart', methods=['GET'])
def api_autostart_get():
    return jsonify(ok=True, enabled=autostart_get())

@app.route('/api/autostart', methods=['POST'])
def api_autostart_set():
    body = request.get_json(silent=True) or {}
    on = bool(body.get('enabled'))
    ok = autostart_set(on)
    data = load_data(); data.setdefault('settings', {})['autostart'] = ok; save_data(data)
    return jsonify(ok=True, enabled=ok)


# ---- 系统状态挂件 ----
@app.route('/api/system/status')
def api_system_status():
    return jsonify(ok=True, status=_system_status())


# ---- 内置系统快捷入口 ----
SYSTEM_ENTRIES = [
    {'id': 'desktop',   'name': '桌面',       'icon': '🖥️', 'kind': 'folder', 'target': 'shell:Desktop'},
    {'id': 'personal',   'name': '用户目录',   'icon': '📁', 'kind': 'folder', 'target': os.environ.get('USERPROFILE', '')},
    {'id': 'downloads',  'name': '下载',       'icon': '⬇️', 'kind': 'folder', 'target': os.path.join(os.environ.get('USERPROFILE', ''), 'Downloads')},
    {'id': 'documents',  'name': '文档',       'icon': '📄', 'kind': 'folder', 'target': os.path.join(os.environ.get('USERPROFILE', ''), 'Documents')},
    {'id': 'recycle',    'name': '回收站',     'icon': '🗑️', 'kind': 'folder', 'target': 'shell:RecycleBinFolder'},
    {'id': 'explorer',   'name': '文件资源管理器', 'icon': '📂', 'kind': 'command', 'target': 'explorer.exe'},
    {'id': 'control',    'name': '控制面板',   'icon': '⚙️', 'kind': 'command', 'target': 'control.exe'},
    {'id': 'settings',   'name': '系统设置',   'icon': '🪟', 'kind': 'command', 'target': 'ms-settings:'},
    {'id': 'taskmgr',    'name': '任务管理器', 'icon': '📋', 'kind': 'command', 'target': 'taskmgr.exe'},
    {'id': 'lock',       'name': '锁屏',       'icon': '🔒', 'kind': 'command', 'target': 'rundll32.exe user32.dll,LockWorkStation'},
]

@app.route('/api/system/entries')
def api_system_entries():
    return jsonify(ok=True, entries=SYSTEM_ENTRIES)

@app.route('/api/system/open', methods=['POST'])
def api_system_open():
    body = request.get_json(silent=True) or {}
    entry = next((e for e in SYSTEM_ENTRIES if e['id'] == body.get('id')), None)
    if not entry: return jsonify(ok=False, message='入口不存在')
    try:
        # 唤起系统窗口前先解除壳置顶，避免被 TOPMOST 壳盖住
        try: _apply_bottom()
        except Exception: pass
        if entry['kind'] == 'folder':
            if entry['target'].startswith('shell:'):
                subprocess.Popen(['explorer.exe', entry['target']])
            elif os.path.isdir(entry['target']):
                _explorer_open(entry['target'])
            else:
                return jsonify(ok=False, message='目录不存在')
        else:
            target = entry['target']
            if target.startswith('ms-settings:'):
                webbrowser.open(target)
            else:
                parts = target.split(' ')
                subprocess.Popen(parts, creationflags=0x08000000)
        return jsonify(ok=True)
    except Exception as e:
        return jsonify(ok=False, message=str(e))


# ---- 常用文件夹 ----
@app.route('/api/folders', methods=['GET'])
def api_folders_list():
    data = load_data()
    return jsonify(ok=True, folders=data.get('folders', []))

@app.route('/api/folders', methods=['POST'])
def api_folders_add():
    data = load_data(); body = request.get_json(silent=True) or {}
    name = (body.get('name') or '').strip(); path = _resolve_path((body.get('path') or '').strip())
    if not name or not path: return jsonify(ok=False, message='名称与路径必填')
    if not os.path.isdir(path): return jsonify(ok=False, message='文件夹不存在：' + path)
    item = {'id': uuid.uuid4().hex, 'name': name, 'path': _store_path(path), 'created_at': datetime.now().isoformat()}
    data.setdefault('folders', []).append(item); save_data(data)
    return jsonify(ok=True, folder=item)

@app.route('/api/folders/<fid>', methods=['PUT'])
def api_folders_update(fid):
    data = load_data(); body = request.get_json(silent=True) or {}
    item = next((x for x in data.get('folders', []) if x['id'] == fid), None)
    if not item: return jsonify(ok=False, message='文件夹不存在')
    if body.get('name'): item['name'] = body['name'].strip()
    if body.get('path'):
        p = _resolve_path(body['path'].strip())
        if os.path.isdir(p): item['path'] = _store_path(p)
        else: return jsonify(ok=False, message='文件夹不存在：' + p)
    save_data(data)
    return jsonify(ok=True, folder=item)

@app.route('/api/folders/<fid>', methods=['DELETE'])
def api_folders_delete(fid):
    data = load_data()
    data['folders'] = [x for x in data.get('folders', []) if x['id'] != fid]
    save_data(data)
    return jsonify(ok=True)


# ---- 剪贴板历史 ----
@app.route('/api/clipboard', methods=['GET'])
def api_clipboard_list():
    data = load_data()
    return jsonify(ok=True, items=data.get('clipboard', []))

@app.route('/api/clipboard', methods=['POST'])
def api_clipboard_add():
    data = load_data(); body = request.get_json(silent=True) or {}
    text = (body.get('text') or '').strip()
    if not text: return jsonify(ok=True, items=data.get('clipboard', []))
    items = data.setdefault('clipboard', [])
    items = [x for x in items if x.get('text') != text]
    items.insert(0, {'id': uuid.uuid4().hex, 'text': text[:2000], 'ts': datetime.now().isoformat()})
    del items[50:]
    data['clipboard'] = items; save_data(data)
    return jsonify(ok=True, items=items)

@app.route('/api/clipboard/<cid>', methods=['DELETE'])
def api_clipboard_delete(cid):
    data = load_data()
    data['clipboard'] = [x for x in data.get('clipboard', []) if x['id'] != cid]
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/clipboard', methods=['DELETE'])
def api_clipboard_clear():
    data = load_data(); data['clipboard'] = []; save_data(data)
    return jsonify(ok=True)


# ---- 定时提醒 ----
@app.route('/api/reminders', methods=['GET'])
def api_reminders_list():
    data = load_data()
    return jsonify(ok=True, reminders=data.get('reminders', []))

@app.route('/api/reminders/due')
def api_reminders_due():
    data = load_data(); now = datetime.now()
    due = []
    for r in data.get('reminders', []):
        if r.get('done') or r.get('notified'): continue
        try:
            if datetime.fromisoformat(str(r.get('time', ''))) <= now: due.append(r)
        except Exception:
            continue
    return jsonify(ok=True, due=due)

@app.route('/api/reminders', methods=['POST'])
def api_reminders_add():
    data = load_data(); body = request.get_json(silent=True) or {}
    title = (body.get('title') or '').strip(); t = (body.get('time') or '').strip()
    if not title or not t: return jsonify(ok=False, message='标题与时间必填')
    try: datetime.fromisoformat(t)
    except Exception: return jsonify(ok=False, message='时间格式无效')
    item = {'id': uuid.uuid4().hex, 'kind': body.get('kind') or 'note', 'target_id': body.get('target_id') or '',
            'title': title, 'note': (body.get('note') or '').strip(), 'time': t,
            'done': False, 'notified': False, 'created_at': datetime.now().isoformat()}
    data.setdefault('reminders', []).append(item); save_data(data)
    return jsonify(ok=True, reminder=item)

@app.route('/api/reminders/<rid>', methods=['PUT'])
def api_reminders_update(rid):
    data = load_data(); body = request.get_json(silent=True) or {}
    item = next((x for x in data.get('reminders', []) if x['id'] == rid), None)
    if not item: return jsonify(ok=False, message='提醒不存在')
    for k in ('title', 'note', 'time', 'kind', 'target_id'):
        if k in body: item[k] = body[k]
    if 'done' in body: item['done'] = bool(body['done'])
    if 'notified' in body: item['notified'] = bool(body['notified'])
    save_data(data)
    return jsonify(ok=True, reminder=item)

@app.route('/api/reminders/<rid>', methods=['DELETE'])
def api_reminders_delete(rid):
    data = load_data()
    data['reminders'] = [x for x in data.get('reminders', []) if x['id'] != rid]
    save_data(data)
    return jsonify(ok=True)


# ---- 办公区：文档 ----
def _doc_type_label(ext):
    e = (ext or '').lower()
    if e == '.pdf': return 'PDF'
    if e in ('.docx', '.doc'): return '文档'
    if e in ('.pptx', '.ppt'): return '演示'
    if e in ('.xlsx', '.xls'): return '表格'
    return '文本'

def _doc_scan_roots():
    # 自动扫描仅覆盖用户个人文档目录；整合包根 / 便携软件目录不做自动深扫，
    # 避免把软件自带的语言包、许可证、代码模板收录进文档区；包内 / 其他盘文件夹走手动选目录扫描。
    up = os.environ.get('USERPROFILE', '')
    roots = [os.path.join(up, 'Desktop'), os.path.join(up, 'Documents'), os.path.join(up, 'Downloads')]
    return [r for r in roots if os.path.isdir(r)]

def _doc_deep_roots():
    """深度扫描根：用户目录 + 整合包根 / 旧包根 + 各存在盘符根浅层。
    仍由 _DOC_SCAN_NOISE 排除依赖、素材、缓存与软件自带目录；深度档范围大，前端需提示可能涌入大量文件。"""
    roots = (_doc_scan_roots() + [PKG_ROOT, BASE_DIR] + _PKG_EXTRA_ROOTS
             + _existing_legacy_roots() + _drive_roots())
    seen, out = set(), []
    for r in roots:
        if not r or not os.path.isdir(r): continue
        nc = os.path.normcase(os.path.normpath(r))
        if nc not in seen:
            seen.add(nc); out.append(r)
    return out

@app.route('/api/docs', methods=['GET'])
def api_docs_list():
    data = load_data()
    docs = []
    for d in data.get('docs', []):
        path = _resolve_path(d.get('path', ''))
        exists = bool(path) and os.path.exists(path)
        openable = _doc_openable(path) if exists else False
        ext = os.path.splitext(path)[1].lower() if exists else (d.get('ext') or '')
        # 每次读取按当前后缀重算类别，文件改名 / 换后缀后类别自动更新
        docs.append({**d, 'exists': exists, 'openable': openable, 'path': path, 'ext': ext,
                     'kind': _doc_type_label(ext)})
    return jsonify(ok=True, docs=docs)

@app.route('/api/docs/scan', methods=['POST'])
def api_docs_scan():
    data = load_data()
    body = request.get_json(silent=True) or {}
    manual_dir = (body.get('dir') or '').strip().strip('"').strip("'")
    mode = (body.get('mode') or 'simple').strip().lower()
    if manual_dir:
        manual_dir = _resolve_path(manual_dir)
        if not manual_dir or not os.path.isdir(manual_dir):
            return jsonify(ok=False, message='目录不存在，请检查路径')
        roots = [manual_dir]
    elif mode == 'deep':
        roots = _doc_deep_roots()
    else:
        roots = _doc_scan_roots()
    existing = {os.path.normcase(_resolve_path(x.get('path', ''))) for x in data.get('docs', [])}
    added = []
    for root in roots:
        for dirpath, fns in _walk_limited(root, 5, noise=_DOC_SCAN_NOISE):
            for fn in fns:
                if fn.startswith('~$'): continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in DOC_EXT: continue
                fp = os.path.join(dirpath, fn)
                if _doc_is_noise(fp, fn): continue
                if os.path.normcase(fp) in existing: continue
                existing.add(os.path.normcase(fp))
                item = {'id': uuid.uuid4().hex, 'name': os.path.splitext(fn)[0],
                        'path': _store_path(fp), 'ext': ext, 'source': 'scan',
                        'kind': _doc_type_label(ext), 'mtime': os.path.getmtime(fp)}
                data.setdefault('docs', []).append(item); added.append(item)
    save_data(data)
    return jsonify(ok=True, mode=mode, added=added, docs=data.get('docs', []))

@app.route('/api/docs', methods=['POST'])
def api_docs_add():
    data = load_data(); body = request.get_json(silent=True) or {}
    raw = (body.get('path') or '').strip()
    path = _resolve_path(raw)
    if not path or not os.path.exists(path): return jsonify(ok=False, message='文件不存在：' + raw)
    ext = os.path.splitext(path)[1].lower()
    if ext not in DOC_EXT: return jsonify(ok=False, message='仅支持文档格式：' + ' '.join(sorted(DOC_EXT)))
    for d in data.get('docs', []):
        if os.path.normcase(_resolve_path(d.get('path', ''))) == os.path.normcase(path):
            return jsonify(ok=False, message='该文档已在办公区')
    name = (body.get('name') or '').strip() or os.path.splitext(os.path.basename(path))[0]
    item = {'id': uuid.uuid4().hex, 'name': name, 'path': _store_path(path), 'ext': ext,
            'source': 'manual', 'kind': _doc_type_label(ext), 'mtime': os.path.getmtime(path)}
    data.setdefault('docs', []).append(item); save_data(data)
    return jsonify(ok=True, doc=item)

@app.route('/api/docs/batch-delete', methods=['POST'])
def api_docs_batch_delete():
    """批量移除文档条目：一次读取、一次落盘，避免逐条请求造成的卡顿。只删条目记录，不动磁盘文件。"""
    body = request.get_json(silent=True) or {}
    ids = set(str(i) for i in (body.get('ids') or []))
    if not ids:
        return jsonify(ok=True, removed=0)
    data = load_data()
    before = len(data.get('docs', []))
    data['docs'] = [x for x in data.get('docs', []) if str(x.get('id')) not in ids]
    removed = before - len(data['docs'])
    if removed:
        save_data(data)
    return jsonify(ok=True, removed=removed)

@app.route('/api/docs/<did>', methods=['DELETE'])
def api_docs_delete(did):
    data = load_data()
    data['docs'] = [x for x in data.get('docs', []) if x['id'] != did]
    save_data(data)
    return jsonify(ok=True)

@app.route('/api/docs/open', methods=['POST'])
def api_docs_open():
    data = load_data(); body = request.get_json(silent=True) or {}
    item = next((x for x in data.get('docs', []) if x['id'] == body.get('id')), None)
    path = _resolve_path(item['path'] if item else (body.get('path') or ''))
    ok, msg = _open_document(path)
    return jsonify(ok=ok, message=msg)


# ---- 办公区：软件归集（办公类程序扫描 / 列表 / 移除；打开复用 /api/software/launch） ----
def _collect_installed_candidates(match_fn):
    """从开始菜单/桌面快捷方式与注册表卸载项收集本机已装可执行程序；match_fn(name, path) 命中即收录。"""
    candidates = []
    lnk_paths = []
    for d in _lnk_scan_dirs():
        try:
            for dirpath, _, fns in os.walk(d):
                for fn in fns:
                    if fn.lower().endswith('.lnk'):
                        lnk_paths.append(os.path.join(dirpath, fn))
        except Exception:
            continue
    infos = _parse_lnk_batch(lnk_paths)
    for lnk in lnk_paths:
        info = infos.get(lnk)
        if not info or not info.get('target'): continue
        tgt = info['target']
        if not os.path.exists(tgt): continue
        name = os.path.splitext(os.path.basename(lnk))[0]
        if match_fn(name, tgt):
            candidates.append({'name': name, 'path': tgt})
    for prog in _reg_uninstall_cached():
        exe = prog.get('exe') or ''
        name = prog.get('name') or ''
        if exe and os.path.exists(exe) and match_fn(name, exe):
            candidates.append({'name': name, 'path': exe})
    return candidates

def _netdisk_family(path):
    """以安装目录归一同一网盘产品（主程序 / 附属 exe 常共处同一目录）。"""
    parts = os.path.normcase(path or '').split(os.sep)
    return parts[-2] if len(parts) >= 2 else os.path.basename(path or '').lower()

def _dedupe_netdisk_candidates(cands):
    """同一安装目录（产品族）只保留最优主程序；附属启动壳 / App 进程优先落选。"""
    groups = {}
    for c in cands:
        groups.setdefault(_netdisk_family(c['path']), []).append(c)
    out = []
    for items in groups.values():
        items.sort(key=lambda c: sum(w in os.path.basename(c['path']).lower() for w in ('start', '.app.', 'helper', 'broker', 'launcher')))
        out.append(items[0])
    return out

def _office_apps_list(data):
    out = []
    for a in data.get('apps', []):
        if a.get('zone') != 'office': continue
        path = _resolve_path(a.get('path', ''))
        out.append({**a, 'path': path, 'exists': bool(path) and os.path.exists(path)})
    return out

@app.route('/api/office-apps', methods=['GET'])
def api_office_apps_list():
    return jsonify(ok=True, apps=_office_apps_list(load_data()))

@app.route('/api/office-apps/scan', methods=['POST'])
def api_office_apps_scan():
    data = load_data()
    seen_paths = {os.path.normcase(_resolve_path(x.get('path', ''))) for x in data.get('apps', [])}
    candidates = []
    # 1) 开始菜单 / 桌面快捷方式解析
    lnk_paths = []
    for d in _lnk_scan_dirs():
        try:
            for dirpath, _, fns in os.walk(d):
                for fn in fns:
                    if fn.lower().endswith('.lnk'):
                        lnk_paths.append(os.path.join(dirpath, fn))
        except Exception:
            continue
    infos = _parse_lnk_batch(lnk_paths)
    for lnk in lnk_paths:
        info = infos.get(lnk)
        if not info or not info.get('target'): continue
        tgt = info['target']
        if not os.path.exists(tgt): continue
        name = os.path.splitext(os.path.basename(lnk))[0]
        if _is_office_program(name, tgt):
            candidates.append({'name': name, 'path': tgt})
    # 2) 注册表卸载项 DisplayIcon
    for prog in _reg_uninstall_cached():
        exe = prog.get('exe') or ''
        name = prog.get('name') or ''
        if exe and os.path.exists(exe) and _is_office_program(name, exe):
            candidates.append({'name': name, 'path': exe})
    added = []
    for c in candidates:
        nc = os.path.normcase(c['path'])
        if nc in seen_paths: continue
        seen_paths.add(nc)
        item = {'id': uuid.uuid4().hex, 'name': c['name'], 'path': _store_path(c['path']),
                'cover': '', 'category': '', 'hub': '', 'type': 'exe', 'url': '',
                'zone': 'office', 'source': 'office-scan'}
        data['apps'].append(item); added.append(item)
    # 补抽 exe/lnk 图标：办公软件条目按路径缓存复用，缺失封面时自动抽取
    for item in data['apps']:
        if item.get('zone') != 'office' or item.get('cover'): continue
        if (item.get('type') or 'exe').lower() not in ('exe', 'lnk'): continue
        p = _resolve_path(item.get('path', ''))
        if not p or not os.path.exists(p): continue
        key = os.path.normcase(p)
        url = _exe_icon_cache.get(key)
        if url is None:
            url = _extract_exe_icon_url(p)
            _exe_icon_cache[key] = url
        if url:
            item['cover'] = url
    save_data(data)
    return jsonify(ok=True, added=added, apps=_office_apps_list(data))

@app.route('/api/office-apps/batch-delete', methods=['POST'])
def api_office_apps_batch_delete():
    """批量移除办公软件条目：一次读取、一次落盘。"""
    body = request.get_json(silent=True) or {}
    ids = set(str(i) for i in (body.get('ids') or []))
    if not ids:
        return jsonify(ok=True, removed=0)
    data = load_data()
    before = len(data['apps'])
    data['apps'] = [a for a in data['apps'] if not (a.get('zone') == 'office' and str(a['id']) in ids)]
    removed = before - len(data['apps'])
    if removed:
        save_data(data)
    return jsonify(ok=True, removed=removed)

@app.route('/api/office-apps/<app_id>', methods=['DELETE'])
def api_office_apps_remove(app_id):
    data = load_data()
    before = len(data['apps'])
    data['apps'] = [a for a in data['apps'] if not (a.get('zone') == 'office' and a['id'] == app_id)]
    if len(data['apps']) < before: save_data(data)
    return jsonify(ok=True)

@app.route('/api/netdisk/scan', methods=['POST'])
def api_netdisk_scan():
    """扫描本机已装主流网盘 / 云盘客户端，自动归入网盘分区（hub=netdisk）。"""
    data = load_data()
    seen_paths = {os.path.normcase(_resolve_path(x.get('path', ''))) for x in data.get('apps', [])}
    candidates = _dedupe_netdisk_candidates(_collect_installed_candidates(_is_netdisk_program))
    added = []
    for c in candidates:
        nc = os.path.normcase(c['path'])
        if nc in seen_paths: continue
        seen_paths.add(nc)
        item = {'id': uuid.uuid4().hex, 'name': c['name'], 'path': _store_path(c['path']),
                'cover': '', 'category': '', 'hub': 'netdisk', 'type': 'exe', 'url': '',
                'zone': '', 'source': 'netdisk-scan'}
        data['apps'].append(item); added.append(item)
    # 补抽 exe 图标：网盘条目按路径缓存复用，缺失封面时自动抽取
    for item in data['apps']:
        if item.get('hub') != 'netdisk' or item.get('cover'): continue
        if (item.get('type') or 'exe').lower() not in ('exe', 'lnk'): continue
        p = _resolve_path(item.get('path', ''))
        if not p or not os.path.exists(p): continue
        key = os.path.normcase(p)
        url = _exe_icon_cache.get(key)
        if url is None:
            url = _extract_exe_icon_url(p)
            _exe_icon_cache[key] = url
        if url:
            item['cover'] = url
    save_data(data)
    netdisk = []
    for a in data['apps']:
        if a.get('hub') != 'netdisk': continue
        rp = _resolve_path(a.get('path', ''))
        netdisk.append({**a, 'path': rp, 'exists': bool(rp) and os.path.exists(rp)})
    return jsonify(ok=True, added=added, apps=netdisk)


# ---- 办公区：截图临时暂存（手动删除，不自动清理） ----
@app.route('/api/shots', methods=['GET'])
def api_shots_list():
    shots = []
    if os.path.isdir(SHOT_DIR):
        for fn in os.listdir(SHOT_DIR):
            fp = os.path.join(SHOT_DIR, fn)
            if not os.path.isfile(fp): continue
            if os.path.splitext(fn)[1].lower().lstrip('.') not in ALLOWED_EXT: continue
            shots.append({'name': fn, 'url': f'/static/uploads/screenshots/{fn}',
                          'size': os.path.getsize(fp), 'mtime': os.path.getmtime(fp)})
    shots.sort(key=lambda x: x['mtime'], reverse=True)
    return jsonify(ok=True, shots=shots)

@app.route('/api/shots/<name>', methods=['DELETE'])
def api_shots_delete(name):
    fp = _safe_join(SHOT_DIR, name)
    if fp and os.path.isfile(fp):
        try: os.remove(fp)
        except Exception as e: return jsonify(ok=False, message=f'删除失败：{e}')
    return jsonify(ok=True)


# ---- 应用自动寻路 + 抽取图标 ----
@app.route('/api/apps/<app_id>/auto-icon', methods=['POST'])
def api_apps_auto_icon(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    web_url = (a.get('url') or '').strip()
    if web_url:
        fav = _fetch_og_image(web_url)
        if fav:
            a['cover'] = fav; save_data(data)
            return jsonify(ok=True, cover=fav, kind='web')
        return jsonify(ok=False, message='未取到站点封面')
    target = (a.get('path') or '').strip()
    path, new_store, changed = _relocate_store(target)
    if not path or not os.path.exists(path):
        return jsonify(ok=False, message='未找到启动文件，可在详情页自动寻路')
    url = _extract_exe_icon_url(path)
    if not url:
        return jsonify(ok=False, message='未从启动文件抽到图标')
    a['cover'] = url
    if changed: a['path'] = new_store
    save_data(data)
    return jsonify(ok=True, cover=url, kind='exe')


# ---- 版本更新检查（只检测并提示，不自动下载替换；清单地址留空则跳过远端） ----
def _parse_version(v):
    """把版本串拆成 (major, minor, patch, pre)；无法解析按 0.0.0 处理。"""
    s = str(v or '').strip().lower()
    m = re.match(r'^(\d+)(?:\.(\d+))?(?:\.(\d+))?', s)
    if not m:
        return (0, 0, 0, s)
    pre = s[m.end():].lstrip('.+-')
    return (int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0), pre)


def _is_newer(remote, local):
    """语义版本三段数值比对；预发布标记仅作后缀参考，不参与主版本升降判定。"""
    r = _parse_version(remote)
    l = _parse_version(local)
    return r[:3] > l[:3]


@app.route('/api/update/check', methods=['GET', 'POST'])
def api_update_check():
    if not UPDATE_MANIFEST_URL:
        return jsonify(ok=True, update=False, configured=False, version=VERSION,
                       message='未配置更新地址')
    try:
        req = urllib.request.Request(UPDATE_MANIFEST_URL, headers={'User-Agent': 'SevenStars/' + VERSION})
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
            manifest = json.loads(resp.read().decode('utf-8', errors='replace'))
        remote = str(manifest.get('version') or '').strip()
        if not remote:
            return jsonify(ok=True, update=False, configured=True, version=VERSION,
                           message='更新清单缺少版本号')
        return jsonify(ok=True, update=_is_newer(remote, VERSION), configured=True,
                       version=VERSION, remote_version=remote,
                       url=manifest.get('url', ''), notes=manifest.get('notes', ''))
    except Exception as e:
        return jsonify(ok=False, update=False, configured=True, version=VERSION,
                       message='检查更新失败：' + str(e))


# ---- 离线诊断 / 体检报告（调用 diagnostics 模块，落盘 txt + json） ----
@app.route('/api/diag/report', methods=['POST'])
def api_diag_report():
    try:
        import diagnostics
        root = {'app_root': APP_ROOT, 'resource_dir': RESOURCE_DIR,
                'script_dir': SCRIPT_DIR, 'frozen': bool(getattr(sys, 'frozen', False))}
        report = diagnostics.run_diagnostics(data=load_data(), root=root)
        txt, js = diagnostics.write_report(report)
        return jsonify(ok=True, report=report, txt=txt, json=js)
    except Exception as e:
        return jsonify(ok=False, message='诊断失败：' + str(e))


# ---- 失效条目体检 ----
@app.route('/api/health-check', methods=['POST'])
def api_health_check():
    data = load_data(); out = []
    local_types = ('exe', 'bat', 'cmd', 'folder', 'lnk')
    def scan(kind, items):
        for it in items:
            typ = (it.get('type') or 'exe').lower()
            if typ in ('url', 'stream'): continue
            raw = it.get('path', '')
            path = _resolve_path(raw)
            exists = bool(path) and os.path.exists(path)
            out.append({'id': it.get('id'), 'kind': kind, 'name': it.get('name') or '?',
                        'type': typ, 'path': path, 'exists': exists, 'category': it.get('cat') or it.get('category') or ''})
    scan('app', data.get('apps', []))
    scan('custom', data.get('custom_software', []))
    return jsonify(ok=True, items=out, broken=[x for x in out if not x['exists']])


# ---- 寻路候选（启动失败/体检时返回多命中供选择） ----
@app.route('/api/apps/<app_id>/resolve', methods=['POST'])
def api_apps_resolve(app_id):
    data = load_data(); a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    cands = _relocate_candidates(a.get('path', ''), limit=8)
    return jsonify(ok=True, candidates=cands, current=_resolve_path(a.get('path', '')))

@app.route('/api/lnk/scan', methods=['POST'])
def api_lnk_scan():
    found = []
    seen = set()
    lnk_paths = []
    for d in _lnk_scan_dirs():
        try:
            for dirpath, _, fns in os.walk(d):
                for fn in fns:
                    if not fn.lower().endswith('.lnk'): continue
                    lnk = os.path.join(dirpath, fn)
                    if os.path.normcase(lnk) in seen: continue
                    seen.add(os.path.normcase(lnk))
                    lnk_paths.append(lnk)
                    if len(lnk_paths) >= 200: break
                if len(lnk_paths) >= 200: break
        except Exception:
            continue
    infos = _parse_lnk_batch(lnk_paths)
    for lnk in lnk_paths:
        info = infos.get(lnk)
        if not info or not info['target']: continue
        if not os.path.exists(info['target']): continue
        found.append({'name': os.path.splitext(os.path.basename(lnk))[0], 'path': info['target'],
                      'workdir': info['workdir'], 'args': info['args'], 'lnk': lnk})
    found.sort(key=lambda x: x['name'].lower())
    return jsonify(ok=True, items=found[:200])


# ===== Wallpaper Engine 规则自动保障：启动时探测 WE 安装目录，缺七星放行规则则补写（去重不覆盖，写前备份） =====
WE_RULE_EXE = "七星启动器.exe"

def _we_steam_library_dirs():
    """从注册表 SteamPath + 各库 libraryfolders.vdf 解析 Steam 库目录；返回存在的目录列表。"""
    libs = []
    def add(d):
        if d and os.path.isdir(d) and os.path.normcase(d) not in [os.path.normcase(x) for x in libs]:
            libs.append(d)
    # 注册表 SteamPath（HKCU/HKLM）
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                k = winreg.OpenKey(hive, r"Software\Valve\Steam")
                v, _ = winreg.QueryValueEx(k, "SteamPath")
                winreg.CloseKey(k)
                if v: add(v)
            except OSError:
                pass
    except Exception:
        pass
    # 兜底常见盘符库目录
    import string as _string
    for d in _string.ascii_uppercase:
        base = d + ":\\"
        if not os.path.isdir(base):
            continue
        add(os.path.join(base, "steam"))
        add(os.path.join(base, "SteamLibrary"))
    # 解析每个库的 libraryfolders.vdf，纳入额外挂载库
    for lib in list(libs):
        vdf = os.path.join(lib, "steamapps", "libraryfolders.vdf")
        if not os.path.isfile(vdf):
            continue
        try:
            with open(vdf, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
            for m in re.finditer(r'"path"\s*"([^"]+)"', text):
                p = m.group(1).replace("\\\\", "\\")
                add(p)
        except Exception:
            continue
    return libs

def _find_we_dir():
    """在各 Steam 库 common 下定位 wallpaper_engine 目录（须含 wallpaper32.exe）。"""
    for lib in _we_steam_library_dirs():
        cand = os.path.join(lib, "steamapps", "common", "wallpaper_engine")
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "wallpaper32.exe")):
            return cand
    return None

def _ensure_we_rule():
    """启动自检：WE 配置中缺七星 running→run 放行规则则补写；已有则不覆盖；任何异常静默不阻塞启动。"""
    try:
        time.sleep(3)  # 延后执行，避开启动初期与 WE 进程的文件竞态
        we_dir = _find_we_dir()
        if not we_dir:
            return  # 未安装 WE 或探测不到，静默跳过
        cfg_path = os.path.join(we_dir, "config.json")
        if not os.path.isfile(cfg_path):
            return
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        # 定位用户段 apprules（兼容 <username>.general.user 与旧版 <username>.user 两种层级）
        rules = None
        for _uname, uval in cfg.items():
            if not isinstance(uval, dict):
                continue
            node = ((uval.get("general") or {}).get("user")) or uval.get("user") or {}
            if isinstance(node, dict) and "apprules" in node:
                rules = node.setdefault("apprules", [])
                break
        if rules is None:
            # 尚无规则段：在第一个字典用户段的 general.user 下创建
            for _uname, uval in cfg.items():
                if isinstance(uval, dict):
                    node = uval.setdefault("general", {}).setdefault("user", {})
                    rules = node.setdefault("apprules", [])
                    break
        if rules is None:
            return
        # 去重：已有同名 exe 规则（忽略大小写）则不覆盖
        exists = any(isinstance(r, dict) and str(r.get("executable", "")).lower() == WE_RULE_EXE.lower()
                     for r in rules)
        if exists:
            return
        rules.append({"executable": WE_RULE_EXE, "condition": "running", "action": "run"})
        try:
            shutil.copy2(cfg_path, cfg_path + ".bak-ag34")
        except Exception:
            pass
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=4)
    except Exception as e:
        try:
            app.logger.warning(f"WE 规则保障跳过: {e}")
        except Exception:
            pass


def _kill_old_instances():
    """启动自检：结束命令行运行本脚本的旧 Python 实例，保证当前（最新）进程唯一。"""
    if getattr(sys, 'frozen', False):
        return  # 打包后进程名不再是 python.exe，且由 Electron 单实例锁保证唯一
    import time
    me = os.getpid()
    script = os.path.basename(os.path.abspath(__file__))
    try:
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
            f"Where-Object {{ $_.CommandLine -like '*{script}*' -and $_.ProcessId -ne {me} }} | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
        )
        subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, timeout=10)
        time.sleep(1.2)
    except Exception:
        pass


if __name__ == '__main__':
    # 离线诊断模式：SevenStarsBackend.exe --diag 直接生成报告并退出，不启动服务、不依赖系统 Python
    if '--diag' in sys.argv:
        try:
            import diagnostics
            root = {'app_root': APP_ROOT, 'resource_dir': RESOURCE_DIR,
                    'script_dir': SCRIPT_DIR, 'frozen': bool(getattr(sys, 'frozen', False))}
            report = diagnostics.run_diagnostics(data=load_data(), root=root)
            txt, js = diagnostics.write_report(report)
            sys.stdout.write(diagnostics.format_text(report) + '\n\n报告已保存：' + txt + '\n')
            sys.exit(0 if report['summary'].get('fail', 0) == 0 else 2)
        except Exception as e:
            sys.stderr.write('诊断失败：' + str(e) + '\n')
            sys.exit(1)
    try:
        PORT = _pick_server_port(PORT)
        _kill_old_instances()
        threading.Thread(target=_ensure_we_rule, daemon=True).start()
        threading.Thread(target=_overlay_watchdog, daemon=True).start()
        threading.Thread(target=_refresh_shortcut_icons, daemon=True).start()
        threading.Thread(target=_sync_nexus_dock_icon, daemon=True).start()
        threading.Thread(target=_anim_backfill_covers, daemon=True).start()
        # 网页版独立启动：--web 参数或 SEVEN_STARS_OPEN_BROWSER=1 时，打包态启动后也自动唤起浏览器；
        # 壳拉起不带该标识，保持不弹浏览器。
        web_open = ('--web' in sys.argv) or os.environ.get('SEVEN_STARS_OPEN_BROWSER', '').strip() == '1'
        if (not getattr(sys, 'frozen', False)) or web_open:
            threading.Thread(target=open_browser, daemon=True).start()
        app.run(host=HOST, port=PORT, debug=False, threaded=True)
    except BaseException:
        import traceback as _tb
        try:
            with open(os.path.join(APP_ROOT, 'backend_error.log'), 'a', encoding='utf-8') as _f:
                _f.write('=== startup crash ===\n' + ''.join(_tb.format_exc()))
        except Exception:
            pass
        raise