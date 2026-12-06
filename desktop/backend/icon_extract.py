# -*- coding: utf-8 -*-
"""exe / lnk 图标自动抽取层（shell32 + GDI GetDIBits + Pillow，不引新依赖）。

只读可执行文件/快捷方式图标，缩放后落 cover 目录，返回静态相对 url；
失败返回 ''。仅依赖标准库 os/uuid、ctypes、PIL 与 paths.COVER_DIR，不接触 Flask 与 data dict。
"""
import os
import struct
import uuid
import ctypes

from paths import COVER_DIR, ICON_DIR


class _SHFILEINFOW(ctypes.Structure):
    _fields_ = [("hIcon", ctypes.c_void_p), ("iIcon", ctypes.c_int),
                ("dwAttributes", ctypes.c_ulong),
                ("szDisplayName", ctypes.c_wchar * 260),
                ("szTypeName", ctypes.c_wchar * 80)]


class _ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", ctypes.c_int), ("xHotspot", ctypes.c_uint),
                ("yHotspot", ctypes.c_uint), ("hbmMask", ctypes.c_void_p),
                ("hbmColor", ctypes.c_void_p)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                ("bmPlanes", ctypes.c_ushort), ("bmBitsPixel", ctypes.c_ushort),
                ("bmBits", ctypes.c_void_p)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_ulong), ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long), ("biPlanes", ctypes.c_ushort),
                ("biBitCount", ctypes.c_ushort), ("biCompression", ctypes.c_ulong),
                ("biSizeImage", ctypes.c_ulong), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", ctypes.c_ulong),
                ("biClrImportant", ctypes.c_ulong)]


def _hicon_to_image(hicon):
    """把 HICON 的彩色位图读成 32bpp BGRA，交给 Pillow 转 RGBA Image。"""
    from PIL import Image
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    ii = _ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
        raise RuntimeError("GetIconInfo failed")
    # GDI 句柄必须规范成 c_void_p；直接传 Python int 在 64 位下会按 32 位转换而溢出
    hb_color = ctypes.c_void_p(ii.hbmColor) if ii.hbmColor else None
    hb_mask = ctypes.c_void_p(ii.hbmMask) if ii.hbmMask else None
    try:
        if not hb_color:
            raise RuntimeError("no color bitmap (mask-only icon)")
        bmp = _BITMAP()
        gdi32.GetObjectW(hb_color, ctypes.sizeof(_BITMAP), ctypes.byref(bmp))
        w, h = bmp.bmWidth, bmp.bmHeight
        hdc = gdi32.CreateCompatibleDC(None)
        old = gdi32.SelectObject(hdc, hb_color)
        bi = _BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight = w, -h
        bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
        buf = (ctypes.c_ubyte * (w * h * 4))()
        gdi32.GetDIBits(hdc, hb_color, 0, h, buf, ctypes.byref(bi), 0)
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteDC(hdc)
        return Image.frombuffer("RGBA", (w, h), bytes(buf), "raw", "BGRA", 0, 1)
    finally:
        for hb in (hb_mask, hb_color):
            if hb:
                try: gdi32.DeleteObject(hb)
                except Exception: pass


def _extract_exe_icon_url(exe_path, size=64):
    """抽取 exe/lnk 图标存到 cover 目录，返回 /static/uploads/cover/... 相对 url；失败返回 ''。"""
    from PIL import Image
    if not exe_path or not os.path.exists(exe_path):
        return ''
    try:
        shell32 = ctypes.windll.shell32
        user32 = ctypes.windll.user32
        SHGFI_ICON, SHGFI_LARGEICON = 0x000000100, 0x000000000
        info = _SHFILEINFOW()
        res = shell32.SHGetFileInfoW(exe_path, 0, ctypes.byref(info), ctypes.sizeof(_SHFILEINFOW),
                                     SHGFI_ICON | SHGFI_LARGEICON)
        if not res or not info.hIcon:
            return ''
        try:
            img = _hicon_to_image(info.hIcon).convert("RGBA").resize((size, size), Image.LANCZOS)
            name = uuid.uuid4().hex + '.png'
            fp = os.path.join(COVER_DIR, name)
            img.save(fp, "PNG")
            return f'/static/uploads/cover/{name}'
        finally:
            user32.DestroyIcon(info.hIcon)
    except Exception:
        return ''


def write_ico_bmp(path, base_img, sizes=(16, 32, 48, 64, 128, 256)):
    """用标准 32bpp BMP(DIB) 帧编码多尺寸 ico。PIL 默认对 RGBA 出 PNG 压缩帧，Nexus/部分旧 Shell 图标解析器
    只认 BMP 帧，这里手写 DIB 帧以保证第三方 dock 与系统快捷方式都能解析。"""
    from PIL import Image
    frames = []
    for s in sizes:
        im = base_img.convert('RGBA').resize((s, s), Image.LANCZOS)
        px = im.load()
        rows = []
        for y in range(s - 1, -1, -1):
            row = bytearray()
            for x in range(s):
                r, g, b, a = px[x, y]
                row += bytes((b, g, r, a))
            rows.append(bytes(row))
        xor = b''.join(rows)
        mask_row_len = ((s + 31) // 32) * 4
        andmask = b'\x00' * (mask_row_len * s)
        hdr = struct.pack('<IiiHHIIiiII', 40, s, 2 * s, 1, 32, 0,
                          len(xor) + len(andmask), 0, 0, 0, 0)
        frames.append((s, hdr + xor + andmask))
    n = len(frames)
    header = struct.pack('<HHH', 0, 1, n)
    entries, data = [], b''
    off = 6 + 16 * n
    for s, blob in frames:
        wb = 0 if s == 256 else s
        entries.append(struct.pack('<BBBBHHII', wb, wb, 0, 0, 1, 32, len(blob), off))
        data += blob
        off += len(blob)
    with open(path, 'wb') as f:
        f.write(header + b''.join(entries) + data)


def ensure_icon_ico():
    """图标目录内有 png/jpg/jpeg 时转成多尺寸 ico；已有 ico 直接返回。返回 ico 绝对路径或 None。"""
    ico = os.path.join(ICON_DIR, 'icon.ico')
    if os.path.isfile(ico):
        return ico
    for ext in ('png', 'jpg', 'jpeg'):
        src = os.path.join(ICON_DIR, f'icon.{ext}')
        if os.path.isfile(src):
            try:
                from PIL import Image
                write_ico_bmp(ico, Image.open(src).convert('RGBA'))
                return ico
            except Exception:
                return None
    return None
