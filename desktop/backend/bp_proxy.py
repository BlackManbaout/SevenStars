# -*- coding: utf-8 -*-
"""远程代理域蓝图：远端媒体流代理（透传 Range）与网页反向代理（剥离禁内嵌头 + 注入 base）。

只依赖标准库、web_utils 上下文与 Flask 局部对象；不接触 data 层、不反向 import app。
"""
import re
import urllib.error
import urllib.parse
import urllib.request

from flask import Blueprint, request, jsonify, Response

import web_utils

proxy_bp = Blueprint('proxy', __name__)


@proxy_bp.route('/api/media-proxy')
def api_media_proxy():
    """代理远程图片/视频，规避防盗链与 Referer 限制，透传 Range 以支持视频拖动。"""
    target = request.args.get('url', '')
    target = web_utils._normalize_url(target)
    if not target or not urllib.parse.urlparse(target).scheme in ('http', 'https'):
        return jsonify(ok=False, message='无效的远程地址'), 400
    parsed = urllib.parse.urlparse(target)
    origin = f'{parsed.scheme}://{parsed.netloc}'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
        'Referer': origin + '/',
        'Accept': '*/*',
    }
    rng = request.headers.get('Range')
    if rng:
        headers['Range'] = rng
    req = urllib.request.Request(target, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=20, context=web_utils._SSL_CTX)
    except urllib.error.HTTPError as e:
        return jsonify(ok=False, message=f'远端返回 {e.code}'), e.code
    except Exception as e:
        return jsonify(ok=False, message=f'获取失败: {e}'), 502
    ct = resp.headers.get('Content-Type', 'application/octet-stream')
    cl = resp.headers.get('Content-Length')
    cr = resp.headers.get('Content-Range')

    def stream():
        try:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            try:
                resp.close()
            except Exception:
                pass
    out_headers = {'Content-Type': ct, 'Cache-Control': 'public, max-age=3600'}
    if cl:
        out_headers['Content-Length'] = cl
    if cr:
        out_headers['Content-Range'] = cr
    return Response(stream(), status=resp.status, headers=out_headers)


@proxy_bp.route('/api/web-proxy')
def api_web_proxy():
    """反向代理网页：剥离 X-Frame-Options / CSP 等禁止内嵌的响应头，并改写绝对资源地址。"""
    target = request.args.get('url', '')
    target = web_utils._normalize_url(target)
    if not target or not urllib.parse.urlparse(target).scheme in ('http', 'https'):
        return jsonify(ok=False, message='无效的网页地址'), 400
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    }
    req = urllib.request.Request(target, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=20, context=web_utils._SSL_CTX)
        body = resp.read(2 * 1024 * 1024)
        ct = resp.headers.get('Content-Type', 'text/html')
    except urllib.error.HTTPError as e:
        return jsonify(ok=False, message=f'远端返回 {e.code}'), e.code
    except Exception as e:
        return jsonify(ok=False, message=f'获取失败: {e}'), 502
    # 跟随重定向后以最终落地 URL 为准，避免 base 指向原始域导致资源二次跳转
    final_url = resp.geturl() or target
    fparsed = urllib.parse.urlparse(final_url)
    origin = f'{fparsed.scheme}://{fparsed.netloc}'
    base_path = fparsed.path.rsplit('/', 1)[0] + '/' if '/' in fparsed.path else '/'
    base_href = origin + base_path
    if 'text/html' in ct:
        try:
            text = body.decode('utf-8', errors='replace')
        except Exception:
            text = body.decode('latin-1', errors='replace')
        # 剥离顶层框架破坏脚本（if(top!=self)top.location=self.location），避免内嵌时把父页面带偏或反复卡死
        text = re.sub(r'<script>\s*if\s*\(\s*top\s*!=\s*self\s*\)\s*top\.location\s*=\s*self\.location\s*;?\s*</script>', '', text, flags=re.I)
        text = re.sub(r'if\s*\(\s*top\s*!=\s*self\s*\)\s*top\.location\s*=\s*self\.location\s*;?', '', text, flags=re.I)
        # 注入 <base>，让相对资源走落地站；脚本/样式/图片链接保持原域以避免改写破坏
        base_tag = f'<base href="{base_href}">'
        if '<head>' in text.lower():
            text = text.replace('<head>', '<head>' + base_tag, 1).replace('<HEAD>', '<HEAD>' + base_tag, 1)
        elif '<html' in text.lower():
            text = text.replace('<html', base_tag + '<html', 1)
        else:
            text = base_tag + text
        body = text.encode('utf-8')
    return Response(body, status=resp.status, headers={'Content-Type': ct, 'X-Frame-Options': 'ALLOWALL'})
