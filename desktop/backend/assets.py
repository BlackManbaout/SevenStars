"""素材文件系统与静态 URL 工具层（assets）。

只依赖标准库、paths 目录常量与 core_utils 纯函数：本地路径 ↔ 静态 URL 互转、
目录越权校验、路径安全拼接、应用专属封面归档、按 md5 去重复制、重名避让。
不碰内存 data dict、不反向引用 app；碰 data 的历史改写函数仍留 app。
"""

import os
import re
import shutil
import hashlib
import uuid

import paths
from paths import (UPLOAD_DIR, ICON_DIR, MUSIC_DIR, COVER_APPS_DIR,
                   WALLPAPER_DIR, AVATAR_DIR, AUDIO_DIR, SHOT_DIR)
from core_utils import _safe_filename, _strip_media_ext

# 素材/上传允许的扩展名白名单（无点小写），文件清单、上传归类、去重段共用单一来源。
ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'mp4', 'webm', 'mp3', 'flac', 'wav', 'm4a', 'ogg'}

# 上传类型 → 落盘子目录；视频/音频扩展名兜底归类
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


def _upload_kind(rel):
    """按相对路径首段判断素材类型：壁纸 / 头像 / 封面 / 音频 / 其他。"""
    top = rel.split('/')[0]
    return {'wallpaper': 'wallpaper', 'wallpaper_h264': 'wallpaper',
            'avatar': 'avatar', 'avatar_history': 'avatar',
            'cover': 'cover', 'audio': 'audio'}.get(top, 'other')


def _copy_suffix_rank(rel):
    """带 (2)、(2) (2) 这类重复副本后缀的排后；原始文件名优先保留。"""
    base = os.path.basename(rel or '')
    return 1 if re.search(r'\(\d+\)', base) else 0


def _scan_upload_files():
    """扫描上传目录，返回带 md5 / 大小 / 相对路径 / 类型的条目（md5 留空，按需再算）。"""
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
    """兜底分块 md5：异常返回空串。与 app 内壁纸去重段的直抛版实现不同，本轮不合并。"""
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


def _unique_dst(target, stem, ext):
    """在 target 目录里避让重名，返回可用完整路径；重名依次加 (2)(3)…
    主干若已带媒体扩展名（如名字里手打了 .mp4）先剥掉，保证落盘只有一个扩展名。"""
    stem = _safe_filename(_strip_media_ext(stem)) or '未命名'
    dst = os.path.join(target, stem + ext)
    if not os.path.exists(dst):
        return dst
    n = 2
    while True:
        dst = os.path.join(target, f'{stem} ({n}){ext}')
        if not os.path.exists(dst):
            return dst
        n += 1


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
