# -*- coding: utf-8 -*-
"""URL / 网页素材工具：链接规范化、媒体类型判定、OG 封面抓取。

只依赖标准库；不接触 Flask 上下文与数据层。路由层通过本模块调用。
"""
import re
import ssl
import urllib.request
import urllib.parse

_MEDIA_EXT = re.compile(r'\.(png|jpe?g|gif|webp|bmp|mp4|webm)(\?|#|$)', re.I)

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


def _normalize_url(raw):
    if not raw:
        return ''
    u = raw.strip()
    if not u:
        return ''
    if u.startswith(('/static/', '/uploads/', 'data:', 'about:')):
        return u
    if not urllib.parse.urlparse(u).scheme:
        if '.' in u.split('/')[0]:
            u = 'https://' + u
    return u


def _is_media_url(u):
    return bool(_MEDIA_EXT.search(u or ''))


def _fetch_og_image(url):
    """抓取网页封面：优先 og:image/twitter:image，缺失时降级取首图；失败返回空串。"""
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
            'Accept': 'text/html,*/*',
        })
        resp = urllib.request.urlopen(req, timeout=8, context=_SSL_CTX)
        ct = resp.headers.get('Content-Type', '')
        if 'text/html' not in ct:
            return ''
        body = resp.read(512 * 1024).decode('utf-8', errors='replace')
        resp.close()

        def _abs(img):
            img = urllib.parse.urljoin(url, (img or '').strip())
            return img if urllib.parse.urlparse(img).scheme in ('http', 'https') else ''

        m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]*content=["\']([^"\']+)["\']', body) \
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\'](?:og:image|twitter:image)["\']', body)
        if m:
            hit = _abs(m.group(1))
            if hit:
                return hit

        # 降级：取正文首图，跳过 data: 内嵌、logo/icon、1x1 占位
        for src in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', body, re.I):
            low = src.lower()
            if low.startswith('data:') or 'icon' in low or 'logo' in low or 'spacer' in low:
                continue
            hit = _abs(src)
            if hit:
                return hit
    except Exception:
        return ''
    return ''
