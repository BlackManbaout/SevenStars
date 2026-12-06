# -*- coding: utf-8 -*-
"""文件浏览 / 本地素材导入域蓝图：目录列举、预览、导入、移动、拖拽上传、删除子目录。

目录枚举与 WE 工坊分组经 fs_scan 服务层；素材归档/命名经 assets；路径常量经 paths；
数据访问与引用改写经 datastore；文件名清洗经 core_utils。不反向引用 app。
"""
import os
import shutil
import urllib.parse

from flask import Blueprint, request, jsonify, send_file

from paths import (
    WALLPAPER_DIR, WALLPAPER_H264_DIR, AVATAR_DIR, AVATAR_HISTORY_DIR, COVER_DIR,
    AUDIO_DIR, MUSIC_DIR, ICON_LIBRARY_DIR, ANIM_ICON_DIR, ICO_HISTORY_DIR,
    ANIM_HISTORY_VIDEO_DIR, UPLOAD_DIR, BACKUP_DIR, DATA_DIR, ANIM_EXT,
)
from assets import (
    _app_cover_dir, _rename_allowed_root, _unique_dst, _local_to_static_url, ALLOWED_EXT,
)
from core_utils import _safe_filename
from datastore import load_data, save_data, _rewrite_url_refs, _prune_url_refs
from fs_scan import (
    FS_IMG_EXT, FS_MEDIA_EXT, _we_workshop_dir, _collect_fs_entries, _collect_we_entries,
    _import_local_paths, _pick_per_dir, _is_protected_dir,
)

fs_bp = Blueprint('fs', __name__)


@fs_bp.route('/api/fs/list')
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


@fs_bp.route('/api/fs/preview')
def api_fs_preview():
    """本地素材缩略预览：图片直接返回，视频供 <video> 元素取首帧。"""
    path = request.args.get('path') or ''
    if not path or not os.path.isfile(path):
        return ('', 404)
    ext = path.rsplit('.', 1)[-1].lower() if '.' in path else ''
    if ext not in FS_IMG_EXT and ext not in {'mp4', 'webm'}:
        return ('', 404)
    return send_file(path, max_age=3600)


@fs_bp.route('/api/fs/import', methods=['POST'])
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


@fs_bp.route('/api/fs/move', methods=['POST'])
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


@fs_bp.route('/api/fs/upload', methods=['POST'])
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


@fs_bp.route('/api/fs/delete-dir', methods=['POST'])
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
