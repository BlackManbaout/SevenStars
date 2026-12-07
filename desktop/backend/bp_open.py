# -*- coding: utf-8 -*-
"""外部唤起域蓝图：在资源管理器中定位/打开目录或文件、打开 WE 工坊目录、启动 REPKG GUI。

目录常量与路径解析经 paths；素材 URL 本地化经 assets；壳态压底/资源管理器定位经 shell_native；
WE 工坊目录经 fs_scan；不接触 data 层、不反向 import app。
"""
import os
import subprocess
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
from shell_native import (
    _apply_bottom, _list_explorer_handles, _explorer_select,
    _center_explorer_async, _explorer_open,
)
from fs_scan import _we_workshop_dir

open_bp = Blueprint('open', __name__)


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
