# -*- coding: utf-8 -*-
"""收藏网页域蓝图：列表 / 新增 / 删除 / 改名 / 抓取标题 / 批量新增。

URL 规范化经 web_utils，文件名清洗经 core_utils，数据访问经 datastore 门面，不反向引用 app。
"""
import os
import re
import uuid
import urllib.request
import urllib.parse
from datetime import datetime

from flask import Blueprint, request, jsonify

import web_utils
from core_utils import _safe_filename
from datastore import load_data, save_data

bookmarks_bp = Blueprint('bookmarks', __name__)


def _safe_web_url(raw):
    """收藏只接受 http/https 网址（拒绝 javascript: / data: / file: 等危险协议）。"""
    url = web_utils._normalize_url(str(raw or ''))
    if not url:
        return ''
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return ''
    if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:
        return ''
    return url


@bookmarks_bp.route('/api/bookmarks', methods=['GET'])
def api_list_bookmarks():
    return jsonify(ok=True, bookmarks=load_data().get('bookmarks', []))


@bookmarks_bp.route('/api/bookmarks', methods=['POST'])
def api_add_bookmark():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, message='请求格式无效'), 400
    url = _safe_web_url(body.get('url'))
    if not url:
        return jsonify(ok=False, message='仅支持 http/https 网址')
    name = str(body.get('name') or '').strip() or os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '收藏网页'
    if not data.get('bookmarks'):
        data['bookmarks'] = []
    exist = next((b for b in data['bookmarks'] if b.get('url') == url), None)
    if exist:
        return jsonify(ok=True, bookmark=exist, reused=True)
    bm = {"id": uuid.uuid4().hex, "name": _safe_filename(name)[:60], "url": url,
          "created_at": datetime.now().isoformat(timespec='seconds')}
    data['bookmarks'].append(bm)
    save_data(data)
    return jsonify(ok=True, bookmark=bm)


@bookmarks_bp.route('/api/bookmarks/<bid>', methods=['DELETE'])
def api_delete_bookmark(bid):
    data = load_data()
    data['bookmarks'] = [b for b in data.get('bookmarks', []) if b.get('id') != bid]
    save_data(data)
    return jsonify(ok=True)


@bookmarks_bp.route('/api/bookmarks/<bid>', methods=['PUT'])
def api_rename_bookmark(bid):
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, message='请求格式无效'), 400
    name = str(body.get('name') or '').strip()
    if not name:
        return jsonify(ok=False, message='名称不能为空')
    for b in data.get('bookmarks', []):
        if b.get('id') == bid:
            b['name'] = _safe_filename(name)[:60]
            save_data(data)
            return jsonify(ok=True, bookmark=b)
    return jsonify(ok=False, message='收藏不存在')


@bookmarks_bp.route('/api/bookmarks/fetch-title', methods=['POST'])
def api_fetch_bookmark_title():
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, title=''), 400
    url = _safe_web_url(body.get('url'))
    if not url:
        return jsonify(ok=False, title='')
    title = ''
    try:
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = resp.read(300000)
            ctype = resp.headers.get('Content-Type', '')
        m = re.search(r'charset=([\w-]+)', ctype)
        enc = m.group(1) if m else 'utf-8'
        try:
            html = raw.decode(enc, errors='ignore')
        except LookupError:
            html = raw.decode('utf-8', errors='ignore')
        tm = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
        if tm:
            title = re.sub(r'<[^>]+>', '', tm.group(1))
            title = re.sub(r'\s+', ' ', title).strip()[:60]
    except Exception:
        title = ''
    if not title:
        title = urllib.parse.urlparse(url).netloc or '收藏网页'
    return jsonify(ok=True, title=title)


@bookmarks_bp.route('/api/bookmarks/batch', methods=['POST'])
def api_add_bookmarks_batch():
    data = load_data()
    if not data.get('bookmarks'):
        data['bookmarks'] = []
    body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict):
        return jsonify(ok=False, message='请求格式无效'), 400
    items = body.get('items') or []
    if isinstance(items, str):
        items = [{'url': x} for x in items.splitlines()]
    if not isinstance(items, list):
        items = []
    added, skipped = [], 0
    existing_urls = {b.get('url') for b in data['bookmarks']}
    for it in items:
        if not isinstance(it, dict):
            it = {'url': str(it)}
        url = _safe_web_url(it.get('url'))
        if not url:
            skipped += 1
            continue
        if url in existing_urls:
            skipped += 1
            continue
        name = str(it.get('name') or '').strip() or os.path.basename(urllib.parse.urlparse(url).path.rstrip('/')) or '收藏网页'
        bm = {"id": uuid.uuid4().hex, "name": _safe_filename(name)[:60], "url": url,
              "created_at": datetime.now().isoformat(timespec='seconds')}
        data['bookmarks'].append(bm)
        existing_urls.add(url)
        added.append(bm)
    save_data(data)
    return jsonify(ok=True, added=added, skipped=skipped, total=len(data['bookmarks']))
