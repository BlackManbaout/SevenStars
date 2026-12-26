# -*- coding: utf-8 -*-
"""纯计算工具：文件名清洗、HTML 去标签、语义版本比对、图片可解码校验。

只依赖标准库与按需导入的 PIL；不接触 Flask 上下文、目录常量与数据层。
"""
import re


def _safe_filename(name):
    bad = '<>:"/\\|?*'
    for ch in bad: name = name.replace(ch, '_')
    return name.strip().strip('.') or '未命名'


# 素材类扩展名：重命名 / 导入时用它们识别并收敛重复叠加的后缀（a.mp4.mp4 → a.mp4）
_MEDIA_EXTS = ('mp4', 'webm', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'svg')
_MEDIA_EXT_RE = re.compile(r'\.(?:' + '|'.join(_MEDIA_EXTS) + r')$', re.I)


def _strip_media_ext(name):
    """循环剥掉末尾所有媒体扩展名，只留主干：'a.mp4.mp4' → 'a'，'b.png' → 'b'。"""
    s = str(name or '').strip()
    while True:
        m = _MEDIA_EXT_RE.search(s)
        if not m:
            break
        s = s[:m.start()]
    return s


def _collapse_dup_media_ext(filename):
    """把重复叠加的媒体扩展名收敛成最后一个扩展名：'a.mp4.mp4' → 'a.mp4'。无扩展名原样返回。"""
    s = str(filename or '').strip()
    m = _MEDIA_EXT_RE.search(s)
    if not m:
        return s
    ext = m.group(0).lower()
    stem = _strip_media_ext(s)
    return (stem or '未命名') + ext


def _strip_html_text(t):
    t = re.sub(r'<[^>]+>', ' ', t or '')
    for ent, ch in (('&nbsp;', ' '), ('&amp;', '&'), ('&lt;', '<'), ('&gt;', '>'), ('&quot;', '"'), ('&#39;', "'")):
        t = t.replace(ent, ch)
    return t.strip()


def _parse_version(v):
    """把版本串拆成 (major, minor, patch, pre)；无法解析按 0.0.0 处理。"""
    s = str(v or '').strip().lower()
    m = re.match(r'^(\d+)(?:\.(\d+))?(?:\.(\d+))?', s)
    if not m:
        return (0, 0, 0, s)
    pre = s[m.end():].lstrip('.+-')
    return (int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0), pre)


def _is_newer(remote, local):
    """语义版本三段数值比对；预发布标记仅作后缀参考，不参与主版本升降判定。"""
    r = _parse_version(remote)
    l = _parse_version(local)
    return r[:3] > l[:3]


def _valid_image(path, min_side=160, max_side=4096):
    """PIL 校验图片可解码且边长在合理范围，返回 (w,h) 或 None。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            if w < min_side or h < min_side or w > max_side or h > max_side:
                return None
            return (w, h)
    except Exception:
        return None
