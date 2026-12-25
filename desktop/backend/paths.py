# -*- coding: utf-8 -*-
"""路径与目录层（paths）：环境根探测、目录常量、整合包根扫描、失效路径重定位、
记录路径解析/落库规范化、FFmpeg/RePKG 定位。

依赖单向：本模块只依赖标准库（os / sys / time / shutil / string / re），
不 import Flask、不 import app、不 import 扫描层。

与 software_scan 的循环解耦：重定位第 0 优先级的注册表定位不在这里直接调用，
而是经由可注入钩子 ``_reg_locator``；扫描层（app.py / 后续 software_scan 模块）
初始化时通过 ``set_reg_locator`` 把注册表定位函数注册进来，保持依赖单向。
"""

import os
import sys
import time
import shutil
import string as _string
import re

# ===== 环境根探测（frozen 便携包 / 源码态两套根） =====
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

# ===== 目录常量 =====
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

os.makedirs(UPLOAD_DIR, exist_ok=True)
for _d in (WALLPAPER_DIR, WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR,
           COVER_DIR, AUDIO_DIR, SHOT_DIR):
    os.makedirs(_d, exist_ok=True)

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
# 未命中分两档：完整扫完仍没找到（长 TTL）/ 预算耗尽被提前截断（短 TTL，留重试余地）。
_RELO_HIT_TTL = 600
_RELO_MISS_TTL = 300
_RELO_TIMEOUT_MISS_TTL = 60
# 单次重定位深扫的时间预算（秒）：列表 / 状态接口不深扫；用户主动打开文档 / 启动程序时才走深扫，
# 且必须限时，避免个别已删除文件在整盘目录里逐个 walk 几秒，把整个请求线程卡死。
_RELOCATE_BUDGET_S = 1.2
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


def _relo_cache_put(p, result, complete=True):
    if result:
        ttl = _RELO_HIT_TTL
    else:
        ttl = _RELO_MISS_TTL if complete else _RELO_TIMEOUT_MISS_TTL
    _relo_cache[p] = (result, time.time() + ttl)


# 普通文件（媒体 / 文档等）重定位缓存，与可执行程序缓存分开，避免扩展名串命中
_relo_file_cache = {}


def _relo_file_cache_get(p):
    hit = _relo_file_cache.get(p)
    if hit is None:
        return None, False
    result, exp = hit
    if time.time() < exp:
        return result, True
    _relo_file_cache.pop(p, None)
    return None, False


def _relo_file_cache_put(p, result, complete=True):
    if result:
        ttl = _RELO_HIT_TTL
    else:
        ttl = _RELO_MISS_TTL if complete else _RELO_TIMEOUT_MISS_TTL
    _relo_file_cache[p] = (result, time.time() + ttl)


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


def _common_search_roots():
    """常见安装 / 用户目录作为挪盘搜索范围（不存在的跳过），不递归整盘。"""
    roots = []

    def add(d):
        if d and os.path.isdir(d):
            if os.path.normcase(d) not in [os.path.normcase(x) for x in roots]:
                roots.append(d)
    add(PKG_ROOT)
    add(BASE_DIR)
    for ext in _PKG_EXTRA_ROOTS:
        add(ext)
    for leg in _existing_legacy_roots():
        add(leg)
    up = os.environ.get('USERPROFILE')
    if up:
        # 先扫桌面 / 文档 / 下载这些最常放文档与便携程序的位置，再扫整个用户目录（体量大、命中率低）
        add(os.path.join(up, 'Desktop'))
        add(os.path.join(up, 'Documents'))
        add(os.path.join(up, 'Downloads'))
        add(up)
    add(os.environ.get('LOCALAPPDATA'))
    add(os.environ.get('APPDATA'))
    # 动态枚举本机存在的驱动器，不写死盘符；不存在的盘直接跳过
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
    if not parent:
        return out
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
    if len(root) == 2 and root[1] == ':':
        root += os.sep
    if not os.path.isdir(root):
        return
    noise = {n.lower() for n in (noise or [])}
    base = root.count(os.sep)
    n = 0
    for dirpath, dirs, files in os.walk(root):
        n += 1
        if n > cap:
            dirs[:] = []
            continue
        if noise:
            dirs[:] = [d for d in dirs if d.lower() not in noise and not os.path.islink(os.path.join(dirpath, d))]
        depth = dirpath.count(os.sep) - base
        if depth >= maxdepth:
            dirs[:] = []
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


# ===== 注册表定位钩子（依赖注入，避免 paths → scan 循环） =====
# 扫描层把按 exe 名查注册表的函数注册到这里；未注册时重定位跳过注册表来源，直接走文件系统扫描。
_reg_locator = None


def set_reg_locator(fn):
    """注册注册表定位函数；签名 fn(exe_name) -> 命中的绝对路径 或 None。"""
    global _reg_locator
    _reg_locator = fn


def _relocate_search(p, executable_only, exts=None, budget=_RELOCATE_BUDGET_S):
    """通用寻路骨架：返回 (seen, complete)，不做缓存与择优。

    seen: {normcase 路径: tier} 候选；complete=False 表示时间预算耗尽被提前截断（未扫完，未命中不代表不存在）。
    executable_only=True 仅命中可执行文件（exe/bat/cmd，软件重定位用）；
    False 时按同名同扩展名命中普通文件（exts 为 None 表示不限扩展名），供媒体 / 文档找回。
    budget 为深扫时间上限（秒），None 表示不限时（仅供离线调用）。
    """
    if not p:
        return {}, True
    fn = os.path.basename(p)
    if not fn or fn in ('.', '..'):
        return {}, True
    _refresh_pkg_roots()
    # 注册表定位只对可执行程序有效（App Paths / 卸载项），普通文件不走注册表
    if executable_only and _reg_locator:
        reg_hit = _reg_locator(fn)
        if reg_hit:
            return {os.path.normcase(reg_hit): 0}, True
    parent = os.path.basename(os.path.dirname(p))
    fn_low = fn.lower()
    seen = {}
    deadline = (time.monotonic() + budget) if budget else None

    def expired():
        return deadline is not None and time.monotonic() > deadline

    def add(cand, tier):
        nc = os.path.normcase(cand)
        if nc not in seen or tier < seen[nc]:
            seen[nc] = tier

    def _match(f):
        if executable_only:
            return _is_executable_path(f)
        if exts is not None:
            return os.path.splitext(f)[1].lower() in exts
        return True

    # 第 0 轮：保留原盘符之后的完整多级目录结构，在各盘根 / 包根下直拼（整目录跨盘搬家，最准最快）
    _, rel = os.path.splitdrive(p)
    rel = rel.lstrip(os.sep)
    if rel:
        for drv in _existing_drives():
            cand = os.path.join(drv, rel)
            if os.path.isfile(cand) and _match(os.path.basename(cand)):
                add(cand, 0)
        for leg in _PKG_EXTRA_ROOTS + _existing_legacy_roots():
            cand = os.path.join(leg, rel)
            if os.path.isfile(cand) and _match(os.path.basename(cand)):
                add(cand, 0)

    def scan(root, depth, tier):
        """扫描单个 root；返回 True 表示预算耗尽提前中止。"""
        try:
            for dirpath, files in _walk_limited(root, depth, noise=_RELO_NOISE):
                if expired():
                    return True
                hit = next((f for f in files if f.lower() == fn_low and _match(f)), None)
                if hit:
                    cand = os.path.join(dirpath, hit)
                    t = tier if os.path.basename(dirpath).lower() == parent.lower() else tier + 1
                    add(cand, t)
        except Exception:
            return False
        return expired()

    # 第一轮：盘根下与原上级同名的目录（整目录搬家，最快且最准），下钻三层子目录
    for root in _drive_parent_dirs(parent):
        if scan(root, 3, 0):
            return seen, False
    # 第二轮：各盘根一级目录（上级目录改名后落到盘根新建/改名文件夹），不深入二级
    for root in _drive_roots():
        if scan(root, 1, 1):
            return seen, False
    # 第三轮：常见安装 / 用户目录扫描，下钻四层覆盖多层文件夹内的主程序 / 素材
    for root in _common_search_roots():
        if scan(root, 4, 1):
            return seen, False
    return seen, True


def _relocate_executable(p):
    """原路径失效时，按文件名（优先同上级目录名）在有限目录内重定位可执行程序；多命中按规则取最优一条。"""
    cached, ok = _relo_cache_get(p)
    if ok:
        return cached
    seen, complete = _relocate_search(p, True)
    result = _pick_relocatable(seen)
    _relo_cache_put(p, result, complete)
    return result


# 普通素材 / 文档扩展名：文件重定位时按同名同后缀找回，避免误中其他类型同名文件
_RELO_MEDIA_EXTS = {'.mp4', '.webm', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp',
                    '.mp3', '.flac', '.wav', '.m4a', '.ogg'}
_RELO_DOC_EXTS = {'.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls',
                  '.txt', '.md', '.markdown', '.rtf', '.wps', '.et', '.dps', '.csv'}


def _relocate_file(p, exts=None):
    """原路径失效时，按文件名 + 扩展名在有限目录内找回普通文件（视频 / 图片 / 文档等）。"""
    cached, ok = _relo_file_cache_get(p)
    if ok:
        return cached
    seen, complete = _relocate_search(p, False, exts)
    result = _pick_relocatable(seen)
    _relo_file_cache_put(p, result, complete)
    return result


def _relocate_for(p):
    """按原文件扩展名选择重定位通道：可执行程序走程序定位，媒体 / 文档按同后缀找回，其余不限扩展名。"""
    ext = os.path.splitext(p or '')[1].lower()
    if _is_executable_path(p):
        return _relocate_executable(p)
    if ext in _RELO_MEDIA_EXTS:
        return _relocate_file(p, _RELO_MEDIA_EXTS)
    if ext in _RELO_DOC_EXTS:
        return _relocate_file(p, _RELO_DOC_EXTS)
    return _relocate_file(p)


def _resolve_path(p, deep=True):
    """把记录路径解析为当前机器上可用的绝对路径。
    - 绝对路径存在 → 原样返回；
    - 命中旧包根前缀 → 剥掉后在当前包根 / 旧包根下按相对路径重拼；
    - 绝对路径失效 → deep=True 时在有限常见目录内按文件名限时搜索唯一命中（deep=False 直接返回原路径）；
    - 相对路径 → 依次按当前包根、程序目录、各历史旧包根拼接；
    - deep=True 且各包根都拼不到时，按文件名限时重定位兜底；
    - 全部不存在时返回按包根拼接的绝对路径（exists 判定为 False，不抛错）。

    deep=False 供列表 / 状态 / 数据迁移这类高频路径使用：只做存在性检查与包根前缀重拼（纯 os.path.exists，毫秒级），
    不做全盘同名搜索，避免几十条失效记录在同一请求里逐个深扫把接口拖到几十秒。"""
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
        relocated = _relocate_for(p) if deep else None
        if relocated:
            return relocated
        return p
    for base in roots:
        cand = os.path.join(base, p)
        if os.path.exists(cand):
            return os.path.normpath(cand)
    # 相对路径在各包根都拼不到（子目录改名 / 整目录挪走）：按文件名在有限目录内兜底重定位
    relocated = _relocate_for(p) if deep else None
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


def _relocate_store(raw, deep=True):
    """详情/列表解析：返回 (可用路径, 落库路径, 是否需要回写)。仅在解析到存在的新位置时标记回写。"""
    path = _resolve_path(raw, deep=deep)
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
