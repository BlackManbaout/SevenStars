# -*- coding: utf-8 -*-
"""文档扫描判定 + 系统关联 / 外部唤起层：噪声目录排除、用户文档区识别、扫描根、类型标签，
以及注册表关联判定、文档可打开性与记事本兜底唤起。

依赖：标准库 os/subprocess + winreg（函数内导入）；唤起前解除壳置顶经 shell_native，单向无环
（shell_native 不反向引用本模块）。不接触 Flask 上下文、内存 data dict。
"""
import os
import subprocess

from shell_native import _apply_bottom
from paths import (
    BASE_DIR, PKG_ROOT, _PKG_EXTRA_ROOTS, _existing_legacy_roots, _drive_roots,
)

# 扫描时直接排除的目录名（依赖、素材、缓存、软件自带目录、语言包等）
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


# 办公区收录的文档扩展名集合
DOC_EXT = {'.docx', '.doc', '.pdf', '.pptx', '.ppt', '.xlsx', '.xls', '.txt', '.md'}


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
