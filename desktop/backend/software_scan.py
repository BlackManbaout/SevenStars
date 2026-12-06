"""注册表定位与软件分类判定层（software_scan）。

只依赖标准库与 paths 层：注册表 App Paths / Uninstall 枚举、按 exe 名定位、
办公 / 网盘客户端关键词判定。依赖单向 scan -> paths，不反向引用 app。
注册表定位钩子由 app 启动时通过 ``paths.set_reg_locator`` 注册回 paths。
"""

import os
import re

import paths
from paths import _is_executable_path, _walk_limited, _RELO_NOISE, _store_path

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

_reg_cache = {}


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


# 软件条目合法类型集合
SOFT_TYPES = ('exe', 'bat', 'cmd', 'folder', 'url')


def _type_from_path(typ, path):
    """按扩展名纠正类型：.cmd→cmd，.bat→bat，.exe→exe；目录/网址不纠正"""
    low = str(path or '').lower()
    if low.endswith('.cmd'): return 'cmd'
    if low.endswith('.bat'): return 'bat'
    if low.endswith('.exe'): return 'exe'
    return typ


def _clean_soft_body(body):
    """规范化自定义软件提交正文：类型兜底、路径落库规范化、按扩展名纠正类型。"""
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
