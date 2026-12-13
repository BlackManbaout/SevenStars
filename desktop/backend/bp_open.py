# -*- coding: utf-8 -*-
"""外部唤起域蓝图：在资源管理器中定位/打开目录或文件、打开 WE 工坊目录、启动 REPKG GUI。

目录常量与路径解析经 paths；素材 URL 本地化经 assets；壳态压底/资源管理器定位经 shell_native；
WE 工坊目录经 fs_scan；不接触 data 层、不反向 import app。
"""
import os
import subprocess
import time
import urllib.parse
import webbrowser

from flask import Blueprint, request, jsonify

from paths import (
    WALLPAPER_DIR, WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR,
    COVER_DIR, AUDIO_DIR, MUSIC_DIR, UPLOAD_DIR, BACKUP_DIR, DATA_DIR,
    ICON_LIBRARY_DIR, ANIM_ICON_DIR, ICO_HISTORY_DIR, ANIM_HISTORY_VIDEO_DIR,
    REPKG_GUI, _resolve_path,
)
from assets import _url_to_local
from security import is_loopback
from shell_native import (
    _apply_bottom, _list_explorer_handles, _explorer_select,
    _center_explorer_async, _explorer_open,
)
from fs_scan import _we_workshop_dir

open_bp = Blueprint('open', __name__)


def _edge_candidate():
    """本机 Microsoft Edge 可执行路径；未安装返回 None。"""
    for env in ('ProgramFiles(x86)', 'ProgramFiles'):
        cand = os.path.join(os.environ.get(env, ''), 'Microsoft', 'Edge',
                             'Application', 'msedge.exe')
        if cand and os.path.isfile(cand):
            return cand
    return None


def _open_in_edge_or_default(url):
    """优先用 Edge 独立新窗口打开；Edge 缺失或拉起失败时回退系统默认浏览器新窗口。"""
    edge = _edge_candidate()
    if edge:
        try:
            subprocess.Popen([edge, '--new-window', url], close_fds=True)
            return
        except Exception:
            pass
    webbrowser.open(url, new=1)


@open_bp.route('/api/open-folder', methods=['POST'])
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
    # 优先按上传/素材 URL 定位具体文件（壁纸、音乐等条目）；失效时交路径层按同名同后缀重定位找回
    if file_url:
        if file_url.startswith('/api/fs/preview?path='):
            raw_target = urllib.parse.unquote(file_url.split('path=', 1)[1])
            target = _resolve_path(raw_target)
        else:
            local = _url_to_local(file_url)
            if local and os.path.exists(local):
                target = local
            else:
                target = _resolve_path(local) if local else ''
        if not target or not os.path.exists(target):
            return jsonify(ok=False, path=target or file_url, message='文件或文件夹不存在：' + (target or file_url))
        try:
            # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器
            try:
                _apply_bottom()
            except Exception:
                pass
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
            try:
                _apply_bottom()
            except Exception:
                pass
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
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)
    try:
        count = len([f for f in os.listdir(path) if os.path.isfile(os.path.join(path, f))])
    except Exception:
        count = 0
    try:
        # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器
        try:
            _apply_bottom()
        except Exception:
            pass
        before = _list_explorer_handles()
        _explorer_open(path)
        _center_explorer_async(path, before)
        return jsonify(ok=True, path=path, count=count)
    except Exception as e:
        return jsonify(ok=False, path=path, count=count, message=str(e))


@open_bp.route('/api/open/we-workshop', methods=['POST'])
def api_open_we_workshop():
    """用系统资源管理器打开 WE 工坊订阅目录（不进入应用内置浏览面板）。"""
    we = _we_workshop_dir()
    if not we or not os.path.isdir(we):
        return jsonify(ok=False, message='未找到 WE 工坊目录')
    try:
        # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住资源管理器、无法点选/拖拽视频
        try:
            _apply_bottom()
        except Exception:
            pass
        before = _list_explorer_handles()
        _explorer_open(we)
        _center_explorer_async(we, before)
        return jsonify(ok=True, path=we)
    except Exception as e:
        return jsonify(ok=False, message=str(e))


@open_bp.route('/api/open-repkg-gui', methods=['POST'])
def api_open_repkg_gui():
    """启动内置的 REPKG 图形解包工具（GUI 套壳，调用同目录核心）。"""
    if not REPKG_GUI or not os.path.exists(REPKG_GUI):
        return jsonify(ok=False, message='未找到 REPKG GUI 程序'), 404
    try:
        try:
            _apply_bottom()
        except Exception:
            pass
        subprocess.Popen([REPKG_GUI], cwd=os.path.dirname(REPKG_GUI))
        return jsonify(ok=True, path=REPKG_GUI)
    except Exception as e:
        return jsonify(ok=False, message=str(e))


@open_bp.route('/api/open-external', methods=['POST'])
def api_open_external():
    """用系统默认浏览器打开远程网址（站点禁止内嵌，不再进内嵌 iframe）。"""
    body = request.get_json(silent=True) or {}
    url = (body.get('url') or request.args.get('url') or '').strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return jsonify(ok=False, message='无效的网址'), 400
    try:
        # 先解除壳置顶并压回底层，避免 TOPMOST 壳盖住系统浏览器窗口
        try:
            _apply_bottom()
        except Exception:
            pass
        webbrowser.open(url)
        return jsonify(ok=True, url=url)
    except Exception as e:
        return jsonify(ok=False, message=str(e))


@open_bp.route('/api/open-webapp', methods=['POST'])
def api_open_webapp():
    """在系统浏览器（Edge 优先）打开本机网页版页面。

    前端回传当前页面 origin（含实际端口，兼容端口顺延）；只允许回环地址，
    避免被诱导打开任意外链。缺省回退本机 5000 端口。
    """
    body = request.get_json(silent=True) or {}
    url = (body.get('url') or request.args.get('url') or '').strip()
    if not url:
        url = 'http://127.0.0.1:5000/'
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ('http', 'https') or not is_loopback(parsed.hostname or ''):
        return jsonify(ok=False, message='仅可打开本机网页版'), 400
    try:
        try:
            _apply_bottom()
        except Exception:
            pass
        _open_in_edge_or_default(url)
        # 浏览器窗口浮现需要一点时间；起来后再复核压底一次，确保壳留在桌面层、不盖住浏览器
        time.sleep(0.6)
        try:
            _apply_bottom()
        except Exception:
            pass
        return jsonify(ok=True, url=url)
    except Exception as e:
        return jsonify(ok=False, message=str(e))
