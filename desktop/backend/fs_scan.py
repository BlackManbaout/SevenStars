# -*- coding: utf-8 -*-
"""文件浏览 / 本地素材导入服务层（fs_scan）。

目录枚举、WE 工坊定位与分组、本地文件复制入库、受保护目录判定等纯服务逻辑；
数据读取经 datastore，素材归档/命名经 assets，路径常量与 ffmpeg 经 paths，文件名清洗经 core_utils。
依赖单向 fs_scan -> datastore/assets/paths/core_utils，不反向引用 app，不接触 Flask 上下文。
"""
import os
import re
import shutil
import subprocess

from paths import (
    FFMPEG, DATA_DIR, BACKUP_DIR, UPLOAD_DIR, WALLPAPER_DIR, WALLPAPER_H264_DIR,
    AVATAR_DIR, AVATAR_HISTORY_DIR, COVER_DIR, COVER_APPS_DIR, AUDIO_DIR, SHOT_DIR,
    MUSIC_DIR, ICON_DIR, ICON_TYPE_DIR, ICON_LIBRARY_DIR, ICO_HISTORY_DIR, ANIM_DIR,
    ANIM_ICON_DIR, ANIM_COVER_DIR, ANIM_HISTORY_DIR, ANIM_HISTORY_VIDEO_DIR,
    ANIM_HISTORY_COVER_DIR, ICON_BACKUP_DIR,
)
from assets import _local_to_static_url, _unique_dst, ALLOWED_EXT
from core_utils import _safe_filename
from datastore import load_data

# 文件浏览可识别的图片 / 素材扩展名
FS_IMG_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'}
FS_MEDIA_EXT = FS_IMG_EXT | {'mp4', 'webm', 'mp3', 'wav', 'flac', 'm4a', 'ogg'}

# 文件浏览下钻时跳过的噪声子目录（依赖/缓存/版本控制），避免把依赖目录里的同名素材误列进来
_FS_SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', '.cache', '.next',
                  # 各素材类型的内部归档/封面/候选库子目录：由对应独立入口管理，不混进直属候选列表
                  'cover', 'history', 'library', 'avatar_history', 'anim_history',
                  'audio', 'screenshots', 'apps'}

_WE_VIDEO_EXT = {'mp4', 'webm'}
_WE_PREVIEW_PREFIX = 'preview'
_WE_PREVIEW_ORDER = ('png', 'jpg', 'jpeg', 'webp', 'gif')

# 整目录导入时按工程文件夹分组挑选：每组优先取视频，无视频取首个预览图，避免视频与预览图重复入库
_PICK_VIDEO_EXT = {'mp4', 'webm'}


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
        from core_utils import _strip_media_ext
        orig_stem, _orig_ext = os.path.splitext(orig)
        orig_stem = _strip_media_ext(orig_stem)
        want = ''
        if names and idx < len(names):
            raw = str(names[idx] or '').strip()
            want = _safe_filename(_strip_media_ext(raw)) if raw else ''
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


def _pick_per_dir(paths):
    by_dir = {}
    for p in paths or []:
        by_dir.setdefault(os.path.dirname(p), []).append(p)
    picked = []
    for items in by_dir.values():
        vids = [p for p in items if p.rsplit('.', 1)[-1].lower() in _PICK_VIDEO_EXT]
        picked.append(vids[0] if vids else items[0])
    return picked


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
