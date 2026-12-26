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
import security
import shell_native
import translation
import web_utils
import core_utils
import paths
import software_scan
import assets
import icon_extract
# 纯计算工具（core_utils）：re-export 到本模块命名空间，调用处按原名引用。
from core_utils import (
    _safe_filename, _strip_html_text, _parse_version, _is_newer, _valid_image,
    _strip_media_ext, _collapse_dup_media_ext,
)
# 路径 / 目录层（paths）：环境根、目录常量、包根扫描、失效重定位、路径解析与落库规范化。
# 注册表定位经 paths 钩子注入，避免 paths ↔ scan 循环；下方 scan 段定义后注册钩子。
from paths import (
    SCRIPT_DIR, RESOURCE_DIR, APP_ROOT, BASE_DIR, EXPLORER,
    DATA_DIR, BACKUP_DIR, DATA_FILE, API_LOG_FILE, UPLOAD_DIR, WALLPAPER_DIR,
    WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR, COVER_DIR, COVER_APPS_DIR,
    AUDIO_DIR, SHOT_DIR, MUSIC_DIR, ICON_DIR, ICON_TYPE_DIR, ICON_LIBRARY_DIR,
    ANIM_DIR, ANIM_ICON_DIR, ANIM_COVER_DIR, ICO_HISTORY_DIR, ANIM_HISTORY_DIR,
    ANIM_HISTORY_VIDEO_DIR, ANIM_HISTORY_COVER_DIR, ICON_BACKUP_DIR, ANIM_EXT,
    PKG_ROOT, FFMPEG, REPKG, REPKG_GUI,
    _PKG_EXTRA_ROOTS, _LEGACY_ROOTS, _EXEC_EXTS, _RELO_NOISE,
    _existing_drives, _scan_pkg_roots, _existing_legacy_roots,
    _relo_cache_get, _relo_cache_put, _refresh_pkg_roots, _is_executable_path,
    _common_search_roots, _drive_parent_dirs, _drive_roots, _walk_limited,
    _in_pkg_root, _pick_relocatable, _relocate_executable, _resolve_path,
    _pkg_path_bases, _rel_if_pkg, _store_path, _relocate_store, _find_ffmpeg,
)
# 壳窗口层级 / 鼠标穿透层（shell_native）：对外函数 re-export 到本模块命名空间，
# 业务段与 /shell 路由按原名调用，调用处无需改动。
from shell_native import (
    _apply_pointer_through, _apply_bottom, _apply_top,
    _apply_activate, _apply_deactivate, _overlay_watchdog,
    _hotzone_passthrough_guard, _spawn_watch, _explorer_open,
    _focus_process, _is_process_alive,
    _list_explorer_handles, _center_explorer, _center_explorer_async, _explorer_select,
    _refresh_shortcut_icons, _sync_nexus_dock_icon,
)
# 注册表定位 / 软件分类判定层（software_scan）：对外原子函数 re-export 到本模块命名空间，
# 业务聚合段与重定位钩子按原名调用；内部枚举与关键词常量留在模块内。
from software_scan import (
    _reg_locate_by_name, _reg_uninstall_cached,
    _is_office_program, _is_netdisk_program,
    SOFT_TYPES, _type_from_path, _clean_soft_body,
)
# 素材文件系统 / 静态 URL 工具层（assets）：对外工具函数 re-export 到本模块命名空间；
# 兜底 md5 为模块私有，app 内壁纸去重段保留自己的直抛版 _file_md5。
from assets import (
    _url_to_local, _local_to_static_url, _safe_join, _rename_allowed_root,
    _app_cover_dir, _archive_app_cover, _find_dup_by_hash, _archive_copy,
    _unique_dst, ALLOWED_EXT,
    _subdir_for, _upload_kind, _scan_upload_files, _copy_suffix_rank,
)
# 图标抽取层（icon_extract）：exe/lnk 图标落 cover 目录；对外函数 re-export，调用处零改动。
from icon_extract import (
    _extract_exe_icon_url,
    write_ico_bmp as _write_ico_bmp, ensure_icon_ico as _ensure_icon_ico,
)
# 数据访问 / 引用改写层（datastore）：查询、素材 URL 收集/改写/清理、data.json 原子落盘；
# 加载/迁移/素材文件归档仍留 app。对外函数 re-export 到本模块命名空间，调用处零改动。
import datastore
from datastore import (
    load_data, save_data, find_app, find_group, find_music_group,
    _push_asset_history, _referenced_upload_urls, _rewrite_url_refs, _prune_url_refs,
)
# 文档扫描判定层（documents）：噪声目录/文件名排除、用户文档区识别、扫描根、类型标签；
# 注册表关联判定、文档外部唤起、深度扫描根仍留 app。对外符号 re-export，调用处零改动。
import documents
from documents import (
    _doc_is_noise, _doc_type_label, _doc_scan_roots, _DOC_SCAN_NOISE,
    _doc_openable, _open_document, DOC_EXT, _doc_deep_roots,
)
# 动画图标素材层（anim_assets）：封面截帧 / 底色判定 / 条目视图 / 缺封面回填；私有名 re-export，调用处零改动。
from anim_assets import (
    make_cover as _anim_make_cover, detect_bg as _anim_detect_bg,
    anim_item as _anim_item, backfill_covers as _anim_backfill_covers,
)
# 按域蓝图（路由处理器）；数据访问经 datastore 门面，不反向 import app。
import bp_notes
import bp_reminders
import bp_folders
import bp_clipboard
import bp_bookmarks
import bp_music
import bp_apps
import bp_system
import bp_shots
import bp_flags
import bp_status
import bp_apilog
import bp_translate
import bp_update
import bp_autostart
import bp_backup
import bp_shell
import bp_static
import bp_docs
import bp_fs
import bp_proxy
import bp_open
import bp_uploads
from bp_apilog import log_api_usage
from bp_update import VERSION
from bp_autostart import autostart_get, autostart_set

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

# 环境根 SCRIPT_DIR / RESOURCE_DIR / APP_ROOT / BASE_DIR / EXPLORER 由 paths 层提供（见顶部 re-export）。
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

# 本地版本号 VERSION 与更新清单地址已迁至 bp_update.py（update_bp），见顶部 re-export。

# 目录常量与建目录副作用由 paths 层提供（见顶部 re-export）。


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


def _normalize_dup_media_exts():
    """修复历史遗留的重复扩展名：素材目录里 a.mp4.mp4 → a.mp4，并同步改写 data.json 引用与显示名。
    幂等，启动时执行；目标已存在同名文件时用 _unique_dst 避让，不覆盖任何现存文件。"""
    data = load_data()
    changed = False
    for root in (UPLOAD_DIR, ICON_DIR, MUSIC_DIR):
        if not os.path.isdir(root):
            continue
        for dp, _dirs, fns in os.walk(root):
            for fn in list(fns):
                new_fn = _collapse_dup_media_ext(fn)
                if not new_fn or new_fn == fn:
                    continue
                src = os.path.join(dp, fn)
                dst = os.path.join(dp, new_fn)
                if os.path.normcase(src) == os.path.normcase(dst):
                    continue
                if os.path.exists(dst):
                    stem, ext = os.path.splitext(new_fn)
                    dst = _unique_dst(dp, stem, ext)
                try:
                    os.rename(src, dst)
                except Exception:
                    continue
                old_url = _local_to_static_url(src)
                new_url = _local_to_static_url(dst)
                if old_url and new_url:
                    _rewrite_url_refs(data, old_url, new_url)
                    changed = True
    for w in data.get('wallpapers', []) or []:
        nm = str(w.get('name') or '')
        nn = _collapse_dup_media_ext(nm)
        if nn != nm:
            w['name'] = nn
            changed = True
    ba = data.get('brand_anim')
    if isinstance(ba, dict):
        nm = str(ba.get('name') or '')
        nn = _collapse_dup_media_ext(nm)
        if nn != nm:
            ba['name'] = nn
            changed = True
    if changed:
        save_data(data)


# 文档扫描噪声目录/文件名常量、用户文档区判定、`_doc_is_noise`、`DOC_EXT` 已迁至 documents.py（见顶部 re-export）。

# 上传归类常量与 `_subdir_for` 已迁至 assets.py（见顶部 re-export）。

# 包根探测 / 盘符枚举 / 历史旧根由 paths 层提供（见顶部 re-export）。

# 重定位缓存 / 寻路辅助 / 有限深度遍历由 paths 层提供（见顶部 re-export）。

# exe 图标按规范化路径缓存：同一进程内重复扫描不重复生成封面 png。
# 有上限的简易 LRU：命中即挪到末尾，超阈值淘汰最旧，避免长时间运行内存只增不减。
_EXE_ICON_CACHE_MAX = 200
_exe_icon_cache = {}


def _icon_cache_get(key):
    if key in _exe_icon_cache:
        val = _exe_icon_cache.pop(key)
        _exe_icon_cache[key] = val  # 命中后置为最近使用
        return val
    return None


def _icon_cache_put(key, url):
    if not url:
        return
    if key in _exe_icon_cache:
        _exe_icon_cache.pop(key)
    _exe_icon_cache[key] = url
    while len(_exe_icon_cache) > _EXE_ICON_CACHE_MAX:
        _exe_icon_cache.pop(next(iter(_exe_icon_cache)), None)


def clear_exe_icon_cache():
    """清空进程内 exe 图标内存缓存（磁盘上已落盘的封面文件不受影响）。"""
    _exe_icon_cache.clear()


# 把注册表定位函数注入 paths 层：paths 重定位经此钩子回查注册表，依赖仍单向 scan → paths，无循环。
paths.set_reg_locator(_reg_locate_by_name)

# 重定位 / 路径解析 / 落库规范化 / FFmpeg·RePKG 定位由 paths 层提供（见顶部 re-export）。

app = Flask(__name__, template_folder=os.path.join(RESOURCE_DIR, 'templates'), static_folder=os.path.join(RESOURCE_DIR, 'static'))
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True

# 注册按域蓝图（路由处理器自独立模块挂载到本 app 实例）
app.register_blueprint(bp_notes.notes_bp)
app.register_blueprint(bp_reminders.reminders_bp)
app.register_blueprint(bp_folders.folders_bp)
app.register_blueprint(bp_clipboard.clipboard_bp)
app.register_blueprint(bp_bookmarks.bookmarks_bp)
app.register_blueprint(bp_music.music_bp)
app.register_blueprint(bp_apps.apps_bp)
app.register_blueprint(bp_system.system_bp)
app.register_blueprint(bp_shots.shots_bp)
app.register_blueprint(bp_flags.flags_bp)
app.register_blueprint(bp_status.status_bp)
app.register_blueprint(bp_apilog.apilog_bp)
app.register_blueprint(bp_translate.translate_bp)
app.register_blueprint(bp_update.update_bp)
app.register_blueprint(bp_autostart.autostart_bp)
app.register_blueprint(bp_backup.backup_bp)
app.register_blueprint(bp_shell.shell_bp)
app.register_blueprint(bp_static.static_bp)
app.register_blueprint(bp_docs.docs_bp)
app.register_blueprint(bp_fs.fs_bp)
app.register_blueprint(bp_proxy.proxy_bp)
app.register_blueprint(bp_open.open_bp)
app.register_blueprint(bp_uploads.uploads_bp)


@app.before_request
def _enforce_loopback():
    """只允许本机回环来源；拒绝非回环远程地址与非回环跨源 Origin。"""
    ok, status, msg = security.check_request(request)
    if not ok:
        return jsonify(ok=False, message=msg), status
    return None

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

# 文档关联判定 / 可打开性 / 记事本兜底唤起簇（`_TEXT_DOC_EXT/_notepad_path/_assoc_progid/`
# `_progid_has_open_command/_doc_openable/_open_document`）已迁至 documents.py，见顶部 re-export。


# 进程窗口聚焦 / 存活检测簇（`_focus_process/_is_process_alive`）已迁至 shell_native.py，见顶部 re-export。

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
    # 注意：load_data 每次请求都会跑这里，必须用 deep=False 快路径（只查存在性 + 包根前缀重拼），
    # 不能为个别失效条目做全盘同名深扫，否则每个接口都会被拖慢数秒。
    def _rel_if_inside(p):
        if not p: return p, False
        rp = _resolve_path(p, deep=False)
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

# `load_data` 已迁至 datastore.py（经回调注入默认数据/迁移/历史修剪/封面归档，见顶部 re-export）。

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

# API 用量日志写入辅助 `log_api_usage` 与 `/api/api-logs` 路由已迁至 bp_apilog.py（apilog_bp），见蓝图注册段。

# `/api/ip` 已迁至 bp_status.py（status_bp），见蓝图注册段。

# 壳态控制 6 端点（register/pointer/bottom/top/activate/deactivate）已迁至 bp_shell.py。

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


# 素材目录在可写便携根（不在打包只读区），需自定义路由提供文件，避免默认 static 命中临时解压区 404。
# 素材文件系统 / 静态 URL 工具（_url_to_local/_local_to_static_url/_safe_join/_rename_allowed_root/_app_cover_dir/_archive_app_cover/_find_dup_by_hash/_archive_copy/_unique_dst）已迁至 assets.py（见顶部 re-export）。
# /static/uploads、/static/music、/static/ico 三类托管端点已迁至 bp_static.py。


# 多尺寸 ico BMP 帧编码与图标目录转 ico 已迁至 icon_extract.py，见顶部 re-export。


# 快捷方式图标刷新与 Nexus dock 图标同步辅助已迁至 shell_native.py，见顶部 re-export。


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


# 动画图标封面截帧 / 底色判定 / 条目视图 / 缺封面回填已迁至 anim_assets.py，见顶部 re-export。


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


# 资源管理器窗口枚举 / 居中前置 / 异步居中 / 选中定位簇（`_list_explorer_handles/`
# `_center_explorer/_center_explorer_async/_explorer_select`）已迁至 shell_native.py，见顶部 re-export。

# exe/lnk 图标抽取簇（`_SHFILEINFOW/_ICONINFO/_BITMAP/_BITMAPINFOHEADER/_hicon_to_image/`
# `_extract_exe_icon_url`）已迁至 icon_extract.py，见顶部 re-export。

# 外部唤起（open-folder / open/we-workshop / open-repkg-gui）已迁至 bp_open.py（open_bp），见蓝图注册段。


# 文件浏览 / WE 工坊 / 本地素材导入辅助与 6 端点（list/preview/import/move/upload/delete-dir）已迁至 fs_scan.py 与 bp_fs.py（见顶部 re-export）。


@app.route('/api/software/list')
def api_software_list():
    data = load_data()
    hidden = set(data.get('hidden_software', []))
    pool = []
    for s in SOFTWARE_LIST:
        d = dict(s)
        d["builtin"] = True
        # 列表只做快速存在性检查；真正启动（_launch_software）时再限时深扫重定位
        d["path"] = _resolve_path(s.get("path", ""), deep=False)
        d["exists"] = os.path.exists(d["path"])
        pool.append(d)
    dirty = False
    for s in data.get('custom_software', []):
        d = dict(s)
        d["builtin"] = False
        path, new_store, changed = _relocate_store(s.get("path", ""), deep=False)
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
        path = _resolve_path(item.get('path', ''), deep=False)
        if not path or not os.path.exists(path):
            alive[sid] = True
            continue
        alive[sid] = bool(_is_process_alive(path))
    return jsonify(ok=True, alive=alive)

# 软件条目类型集合 / 路径正文规范化簇（`SOFT_TYPES/_type_from_path/_clean_soft_body`）已迁至 software_scan.py，见顶部 re-export。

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

# 通用文件落库（md5 去重）与上传目录列举已迁至 bp_uploads.py（uploads_bp），见蓝图注册段。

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

# `_upload_kind/_scan_upload_files` 已迁至 assets.py（见顶部 re-export）。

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

# `_copy_suffix_rank` 已迁至 assets.py（见顶部 re-export）。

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

# 原图下载（同源文件 / 远程代理）已迁至 bp_uploads.py（uploads_bp），见蓝图注册段。

# 应用域路由（含路径解析/增删改/排序/存活检查/拉起）与 _is_launchable 已迁至 bp_apps.py（apps_bp），见蓝图注册段。

@app.route('/api/wallpapers', methods=['POST'])
def api_add_wallpaper():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    url = web_utils._normalize_url(body.get('url') or '')
    if not url: return jsonify(ok=False, message='缺少壁纸地址')
    raw_name = (body.get('name') or '').strip()
    if not raw_name:
        raw_name = os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '壁纸'
    name = _safe_filename(_collapse_dup_media_ext(raw_name))[:60]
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
    if url.startswith(('http://', 'https://')) and not web_utils._is_media_url(url):
        cover = web_utils._fetch_og_image(url)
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
        url = web_utils._normalize_url(raw)
        if not url: continue
        exist = next((w for w in data['wallpapers'] if w.get('url') == url), None)
        if exist:
            _set_wall_groups(exist, _wall_group_ids(exist) + gids)
            reused += 1
            continue
        name = _safe_filename(_collapse_dup_media_ext(os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '壁纸'))[:60]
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
        item['name'] = _safe_filename(_collapse_dup_media_ext(str(body['name']).strip()))[:60]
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

@app.route('/api/uploads/rename', methods=['POST'])
def api_rename_upload():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    raw_url = str(body.get('url') or '')
    # 名字里自带的媒体扩展名统一剥掉（a.mp4 / a.mp4.mp4 都当主干 a），扩展名只由原文件带一次
    name = _safe_filename(_strip_media_ext(str(body.get('name') or '').strip()))[:60]
    kind = str(body.get('kind') or '')
    if not raw_url or not name: return jsonify(ok=False, message='缺少名称或地址')
    new_url = raw_url
    local = _url_to_local(raw_url)
    if local and os.path.isfile(local):
        ext = os.path.splitext(local)[1]
        directory = os.path.dirname(local)
        new_fp = os.path.join(directory, name + ext)
        if os.path.normcase(os.path.abspath(new_fp)) != os.path.normcase(os.path.abspath(local)):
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
    # 用户输入里若带了 .mp4 / .png / 甚至 .mp4.mp4，统一剥成主干；扩展名只按磁盘原文件补一次
    name = _safe_filename(_strip_media_ext(str(body.get('name') or '').strip()))[:60]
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
    new_fp = os.path.join(directory, name + ext)
    old_url = raw_url or _local_to_static_url(local)
    # 目标路径与源文件相同（只改显示名 / 大小写差异）：不做磁盘改名，避免重名避让生成 *_1.mp4
    if os.path.normcase(os.path.abspath(new_fp)) != os.path.normcase(os.path.abspath(local)):
        new_fn = name + ext
        idx = 1
        while os.path.exists(os.path.join(directory, new_fn)):
            new_fn = f"{name}_{idx}{ext}"; idx += 1
        new_fp = os.path.join(directory, new_fn)
        try:
            os.rename(local, new_fp)
        except Exception as e:
            return jsonify(ok=False, message=f'重命名失败：{e}')
    new_url = _local_to_static_url(new_fp) or old_url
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

# 远程媒体流 / 网页反向代理两段已迁至 bp_proxy.py（proxy_bp），见蓝图注册段。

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

# 备忘录笔记域路由已迁至 bp_notes.py（notes_bp，见蓝图注册段）。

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
        # 清理扫描要遍历全部文档，用快路径（deep=False）；失效文档判定为 missing 交给用户确认清理
        dp = _resolve_path(d.get('path', ''), deep=False)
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
        ap = _resolve_path(a.get('path', ''), deep=False)
        if ap and not os.path.exists(ap):
            invalid_office.append({'id': a['id'], 'name': a.get('name') or '办公软件'})
    return jsonify(ok=True, notes=invalid_notes, wallpapers=invalid_walls, software=invalid_soft,
                   docs=invalid_docs, office_apps=invalid_office)


# ===== 缓存 / 内存清理 =====
def _orphan_cover_files(data):
    """cover 根目录下未被任何条目引用的 exe 抽取图标；apps/<app_id>/ 专属归档目录不在清理范围。"""
    refs = _referenced_upload_urls(data)
    orphans = []
    if os.path.isdir(COVER_DIR):
        for fn in os.listdir(COVER_DIR):
            fp = os.path.join(COVER_DIR, fn)
            if not os.path.isfile(fp):
                continue
            url = f'/static/uploads/cover/{fn}'
            if url not in refs:
                orphans.append({'name': fn, 'url': url, 'size': os.path.getsize(fp), 'fp': fp})
    return orphans


@app.route('/api/cache/scan', methods=['POST'])
def api_cache_scan():
    """扫描可安全清理的缓存：孤儿封面图标 + 进程内图标内存缓存；浏览器会话缓存由壳回收。"""
    data = load_data()
    orphans = _orphan_cover_files(data)
    waste = sum(o['size'] for o in orphans)
    return jsonify(ok=True,
                   orphan_covers={'count': len(orphans), 'bytes': waste,
                                  'items': [{'name': o['name'], 'size': o['size']} for o in orphans]},
                   memory_cache={'count': len(_exe_icon_cache)},
                   browser_cache={'available': True,
                                  'note': '内嵌网页 HTTP 缓存，清理时由壳会话回收，不含登录态 Cookie'})


@app.route('/api/cache/clean', methods=['POST'])
def api_cache_clean():
    body = request.get_json(silent=True) or {}
    data = load_data()
    removed, freed = 0, 0
    if body.get('covers'):
        refs = _referenced_upload_urls(data)
        for o in _orphan_cover_files(data):
            if o['url'] in refs:
                continue  # 二次兜底：扫描到确认引用关系变化的条目一律保留
            try:
                os.remove(o['fp'])
                removed += 1
                freed += o['size']
            except OSError:
                pass
    memory_cleared = False
    if body.get('memory'):
        clear_exe_icon_cache()
        memory_cleared = True
    return jsonify(ok=True, removed_covers=removed, freed_bytes=freed,
                   memory_cleared=memory_cleared, memory_cache_count=len(_exe_icon_cache))

# 收藏网页域路由已迁至 bp_bookmarks.py（bookmarks_bp），见蓝图注册段。

# 收藏/喜欢标记域（FLAG_STORE 映射与 `/api/flags` 路由）已迁至 bp_flags.py（flags_bp），见蓝图注册段。

# 翻译域路由已迁至 bp_translate.py（translate_bp），见蓝图注册段。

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

# 音乐域辅助（目录扫描/规范化/视图组装）随路由迁至 bp_music.py（music_bp）。

# 音乐域路由已迁至 bp_music.py（music_bp），见蓝图注册段。

# 备份随包带走的 uploads 子目录（不含 wallpaper 大视频）
# 备份导出/导入域与 `UPLOAD_BACKUP_SUBDIRS` 常量已迁至 bp_backup.py（backup_bp），见蓝图注册段。

# ===== 第二桌面扩展：自启 / 系统状态 / 寻路候选 / lnk 解析 =====

# 开机自启辅助 `_shell_exe_path/_autostart_reg/autostart_get/autostart_set` 已迁至 bp_autostart.py，见顶部 re-export。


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
# `/api/autostart` GET/POST 已迁至 bp_autostart.py（autostart_bp），见蓝图注册段。


# ---- 系统状态挂件 ----

# ---- 内置系统快捷入口 ----
# 系统入口常量与 /api/system 两路由已迁至 bp_system.py（system_bp），见蓝图注册段。


# ---- 常用文件夹 ----
# 文件夹域路由已迁至 bp_folders.py（folders_bp）；剪贴板历史域已迁至 bp_clipboard.py（clipboard_bp），见蓝图注册段。


# ---- 定时提醒 ----
# 提醒事项域路由已迁至 bp_reminders.py（reminders_bp，见蓝图注册段）。


# ---- 办公区：文档 ----
# `_doc_type_label` / `_doc_scan_roots` / `_doc_deep_roots` 已迁至 documents.py（见顶部 re-export）。

# 办公区文档 5 端点（list/scan/add/delete/open）已迁至 bp_docs.py。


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
        path = _resolve_path(a.get('path', ''), deep=False)
        out.append({**a, 'path': path, 'exists': bool(path) and os.path.exists(path)})
    return out

@app.route('/api/office-apps', methods=['GET'])
def api_office_apps_list():
    return jsonify(ok=True, apps=_office_apps_list(load_data()))

@app.route('/api/office-apps/scan', methods=['POST'])
def api_office_apps_scan():
    data = load_data()
    seen_paths = {os.path.normcase(_resolve_path(x.get('path', ''), deep=False)) for x in data.get('apps', [])}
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
        p = _resolve_path(item.get('path', ''), deep=False)
        if not p or not os.path.exists(p): continue
        key = os.path.normcase(p)
        url = _icon_cache_get(key)
        if url is None:
            url = _extract_exe_icon_url(p)
            _icon_cache_put(key, url)
        if url:
            item['cover'] = url
    save_data(data)
    return jsonify(ok=True, added=added, apps=_office_apps_list(data))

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
    seen_paths = {os.path.normcase(_resolve_path(x.get('path', ''), deep=False)) for x in data.get('apps', [])}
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
        p = _resolve_path(item.get('path', ''), deep=False)
        if not p or not os.path.exists(p): continue
        key = os.path.normcase(p)
        url = _icon_cache_get(key)
        if url is None:
            url = _extract_exe_icon_url(p)
            _icon_cache_put(key, url)
        if url:
            item['cover'] = url
    save_data(data)
    netdisk = []
    for a in data['apps']:
        if a.get('hub') != 'netdisk': continue
        rp = _resolve_path(a.get('path', ''), deep=False)
        netdisk.append({**a, 'path': rp, 'exists': bool(rp) and os.path.exists(rp)})
    return jsonify(ok=True, added=added, apps=netdisk)


# ---- 办公区：截图临时暂存（手动删除，不自动清理） ----
# 截图列表/删除两路由已迁至 bp_shots.py（shots_bp），见蓝图注册段。


# ---- 应用自动寻路 + 抽取图标 ----
@app.route('/api/apps/<app_id>/auto-icon', methods=['POST'])
def api_apps_auto_icon(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    web_url = (a.get('url') or '').strip()
    if web_url:
        fav = web_utils._fetch_og_image(web_url)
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




# 更新检查 `/api/update/check` 已迁至 bp_update.py（update_bp），见蓝图注册段。


# ---- 离线诊断 / 体检报告（调用 diagnostics 模块，落盘 txt + json） ----
# 系统诊断 `/api/diag/report` 与失效体检 `/api/health-check` 已迁至 bp_status.py（status_bp），见蓝图注册段。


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


def _shell_watchdog():
    """壳进程看门狗。

    打包态下后端由壳拉起，但后端自身不监测父进程；壳被任务管理器强杀 / 崩溃时，
    正常退出钩子来不及执行，后端会残留监听端口。这里轮询壳 PID，连续多次确认壳
    已退出后自行结束进程兜底。开发态、独立 --web 模式、拿不到壳 PID 时不启用。
    """
    if not getattr(sys, 'frozen', False):
        return
    if '--web' in sys.argv or os.environ.get('SEVEN_STARS_OPEN_BROWSER', '').strip() == '1':
        return
    miss = 0
    while True:
        time.sleep(2)
        pid = shell_native.get_shell_pid()
        if not pid:
            continue  # 尚未注册壳 PID（如热实例等待新壳上报），不急于退出
        if shell_native.pid_alive(pid):
            miss = 0
            continue
        miss += 1
        if miss >= 3:  # 连续约 6 秒确认壳不在，避免壳重启 / 短暂失活误杀
            try:
                sys.stderr.write('[watchdog] shell pid %s exited, backend self-terminate\n' % pid)
            except Exception:
                pass
            os._exit(0)


# 注册 datastore 加载链回调：默认数据 / 迁移 / 历史修剪 / 封面归档仍留本模块，
# datastore 经钩子调用，不反向 import app（依赖单向 app → datastore）。
datastore.set_default_provider(lambda: json.loads(json.dumps(DEFAULT_DATA)))
datastore.set_migrator(migrate)
datastore.set_history_pruner(_prune_asset_history)
datastore.set_cover_migrator(_migrate_app_covers)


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
        try:
            _normalize_dup_media_exts()
        except Exception:
            pass
        threading.Thread(target=_ensure_we_rule, daemon=True).start()
        threading.Thread(target=_overlay_watchdog, daemon=True).start()
        threading.Thread(target=_hotzone_passthrough_guard, daemon=True).start()
        threading.Thread(target=_refresh_shortcut_icons, daemon=True).start()
        threading.Thread(target=_sync_nexus_dock_icon, daemon=True).start()
        threading.Thread(target=_anim_backfill_covers, daemon=True).start()
        threading.Thread(target=_shell_watchdog, daemon=True).start()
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
