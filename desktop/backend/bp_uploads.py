# -*- coding: utf-8 -*-
"""上传 / 素材列表 / 原图下载域蓝图：通用文件落库（md5 去重）、上传目录列举、原图下载（同源文件 / 远程代理）。

目录与扩展名常量经 paths/assets；不接触 data 层、不反向 import app。
"""
import hashlib
import os
import re
import urllib.parse
import urllib.request
import uuid

from flask import Blueprint, request, jsonify, send_file, Response

import web_utils
from paths import UPLOAD_DIR, BASE_DIR
from assets import ALLOWED_EXT, _subdir_for

uploads_bp = Blueprint('uploads', __name__)


@uploads_bp.route('/api/upload', methods=['POST'])
def api_upload():
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify(ok=False, message='没有收到文件')
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in ALLOWED_EXT:
        return jsonify(ok=False, message='不支持的文件格式')
    kind = (request.form.get('type') or '').strip().lower()
    subdir = _subdir_for(kind, '.' + ext)
    content = f.read()
    md5 = hashlib.md5(content).hexdigest()
    for fn in os.listdir(subdir):
        fp = os.path.join(subdir, fn)
        if os.path.isfile(fp) and os.path.getsize(fp) == len(content):
            with open(fp, 'rb') as old_f:
                if hashlib.md5(old_f.read()).hexdigest() == md5:
                    rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
                    return jsonify(ok=True, url=f'/static/uploads/{rel}', reused=True)
    name = f"{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(subdir, name), 'wb') as f_out:
        f_out.write(content)
    rel = os.path.relpath(os.path.join(subdir, name), UPLOAD_DIR).replace('\\', '/')
    return jsonify(ok=True, url=f'/static/uploads/{rel}', reused=False)


@uploads_bp.route('/api/uploads')
def api_list_uploads():
    files = []
    if os.path.isdir(UPLOAD_DIR):
        for root, _, fns in os.walk(UPLOAD_DIR):
            for fn in fns:
                fp = os.path.join(root, fn)
                if not os.path.isfile(fp):
                    continue
                ext = fn.rsplit('.', 1)[-1].lower() if '.' in fn else ''
                if ext not in ALLOWED_EXT:
                    continue
                rel = os.path.relpath(fp, UPLOAD_DIR).replace('\\', '/')
                files.append({"name": fn, "url": f'/static/uploads/{rel}', "size": os.path.getsize(fp), "mtime": os.path.getmtime(fp)})
    files.sort(key=lambda x: x["mtime"], reverse=True)
    return jsonify(ok=True, files=files)


@uploads_bp.route('/api/download')
def api_download():
    """下载头像 / 封面原图：同源走文件，远程走代理下载。"""
    url = (request.args.get('url') or '').strip()
    name = os.path.basename((request.args.get('name') or '').replace('\\', '/')).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name)
    if not url:
        return jsonify(ok=False, message='缺少文件地址'), 400
    if url.startswith('/static/'):
        fp = os.path.join(BASE_DIR, url.lstrip('/').replace('/', os.sep))
        if not os.path.isfile(fp):
            return jsonify(ok=False, message='文件不存在'), 404
        if not name:
            name = os.path.basename(fp)
        ext = os.path.splitext(fp)[1]
        if not os.path.splitext(name)[1]:
            name += ext
        return send_file(fp, as_attachment=True, download_name=name)
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        return jsonify(ok=False, message='无效地址'), 400
    if not name:
        name = os.path.basename(parsed.path) or 'download'
    if not os.path.splitext(name)[1]:
        name += '.png'
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0 Safari/537.36',
            'Referer': f'{parsed.scheme}://{parsed.netloc}/'})
        resp = urllib.request.urlopen(req, timeout=20, context=web_utils._SSL_CTX)
        blob = resp.read()
        ct = resp.headers.get('Content-Type', 'application/octet-stream')
    except Exception as e:
        return jsonify(ok=False, message=f'下载失败：{e}'), 502
    disp = f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"
    return Response(blob, headers={'Content-Type': ct, 'Content-Disposition': disp})
