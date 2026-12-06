# -*- coding: utf-8 -*-
"""动画图标素材服务层：封面截帧、底色采样判定、条目视图组装、缺封面回填。

只依赖标准库、paths 目录常量 / ffmpeg 与 PIL（函数内局部引入）；不接触 Flask 上下文与 data 层。
"""
import os
import subprocess

from paths import ANIM_ICON_DIR, ANIM_COVER_DIR, ANIM_EXT, FFMPEG


def make_cover(src, name):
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


def detect_bg(src, name):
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


def anim_item(name):
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    stem = os.path.splitext(name)[0]
    cover = os.path.join(ANIM_COVER_DIR, stem + '.png')
    src = os.path.join(ANIM_ICON_DIR, name)
    return {'name': name, 'url': f'/static/ico/anim/files/{name}',
            'cover': f'/static/ico/anim/cover/{stem}.png' if os.path.isfile(cover) else '',
            'kind': 'gif' if ext == 'gif' else 'video',
            'bg': detect_bg(src, name)}


def backfill_covers():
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
                make_cover(fp, fn)
    except Exception:
        pass
