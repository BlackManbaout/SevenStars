# -*- coding: utf-8 -*-
"""办公区文档域蓝图：文档列表 / 扫描收录 / 手动添加 / 移除 / 唤起。

扫描根、噪声排除、类型标签、可打开性与唤起经 documents 层；路径规范化经 paths；
数据访问经 datastore 门面；不接触 app、不反向 import。
"""
import os
import uuid

from flask import Blueprint, request, jsonify

from paths import _resolve_path, _store_path, _walk_limited
from datastore import load_data, save_data
from documents import (
    DOC_EXT, _DOC_SCAN_NOISE,
    _doc_is_noise, _doc_type_label, _doc_scan_roots, _doc_deep_roots,
    _doc_openable, _open_document,
)

docs_bp = Blueprint('docs', __name__)


@docs_bp.route('/api/docs', methods=['GET'])
def api_docs_list():
    data = load_data()
    docs = []
    for d in data.get('docs', []):
        # 列表只做快速存在性检查（deep=False）：不为每条失效文档全盘深扫，避免打开办公区要等几十秒
        path = _resolve_path(d.get('path', ''), deep=False)
        exists = bool(path) and os.path.exists(path)
        openable = _doc_openable(path) if exists else False
        ext = os.path.splitext(path)[1].lower() if exists else (d.get('ext') or '')
        # 每次读取按当前后缀重算类别，文件改名 / 换后缀后类别自动更新
        docs.append({**d, 'exists': exists, 'openable': openable, 'path': path, 'ext': ext,
                     'kind': _doc_type_label(ext)})
    return jsonify(ok=True, docs=docs)


@docs_bp.route('/api/docs/scan', methods=['POST'])
def api_docs_scan():
    data = load_data()
    body = request.get_json(silent=True) or {}
    manual_dir = (body.get('dir') or '').strip().strip('"').strip("'")
    mode = (body.get('mode') or 'simple').strip().lower()
    if manual_dir:
        manual_dir = _resolve_path(manual_dir, deep=False)
        if not manual_dir or not os.path.isdir(manual_dir):
            return jsonify(ok=False, message='目录不存在，请检查路径')
        roots = [manual_dir]
        # 手动选中的目录不套用"非用户区即噪声"判定；依赖/素材目录名黑名单仍生效
        enforce_zone = False
    elif mode == 'deep':
        roots = _doc_deep_roots()
        enforce_zone = False
    else:
        roots = _doc_scan_roots()
        enforce_zone = True
    existing = {os.path.normcase(_resolve_path(x.get('path', ''), deep=False)) for x in data.get('docs', [])}
    added = []
    for root in roots:
        for dirpath, fns in _walk_limited(root, 5, noise=_DOC_SCAN_NOISE):
            for fn in fns:
                low = fn.lower()
                if fn.startswith('~$') or low in ('thumbs.db', 'desktop.ini') or low.endswith('.tmp'):
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in DOC_EXT:
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    if not os.path.isfile(fp):
                        continue
                    mtime = os.path.getmtime(fp)
                except OSError:
                    continue
                if _doc_is_noise(fp, fn, enforce_zone=enforce_zone):
                    continue
                if os.path.normcase(fp) in existing:
                    continue
                existing.add(os.path.normcase(fp))
                item = {'id': uuid.uuid4().hex, 'name': os.path.splitext(fn)[0],
                        'path': _store_path(fp), 'ext': ext, 'source': 'scan',
                        'kind': _doc_type_label(ext), 'mtime': mtime}
                data.setdefault('docs', []).append(item); added.append(item)
    save_data(data)
    return jsonify(ok=True, mode=mode, added=added, docs=data.get('docs', []))


@docs_bp.route('/api/docs', methods=['POST'])
def api_docs_add():
    data = load_data(); body = request.get_json(silent=True) or {}
    raw = (body.get('path') or '').strip()
    path = _resolve_path(raw)
    if not path or not os.path.exists(path): return jsonify(ok=False, message='文件不存在：' + raw)
    ext = os.path.splitext(path)[1].lower()
    if ext not in DOC_EXT: return jsonify(ok=False, message='仅支持文档格式：' + ' '.join(sorted(DOC_EXT)))
    for d in data.get('docs', []):
        if os.path.normcase(_resolve_path(d.get('path', ''), deep=False)) == os.path.normcase(path):
            return jsonify(ok=False, message='该文档已在办公区')
    name = (body.get('name') or '').strip() or os.path.splitext(os.path.basename(path))[0]
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0
    item = {'id': uuid.uuid4().hex, 'name': name, 'path': _store_path(path), 'ext': ext,
            'source': 'manual', 'kind': _doc_type_label(ext), 'mtime': mtime}
    data.setdefault('docs', []).append(item); save_data(data)
    return jsonify(ok=True, doc=item)


@docs_bp.route('/api/docs/<did>', methods=['DELETE'])
def api_docs_delete(did):
    data = load_data()
    data['docs'] = [x for x in data.get('docs', []) if x['id'] != did]
    save_data(data)
    return jsonify(ok=True)


@docs_bp.route('/api/docs/open', methods=['POST'])
def api_docs_open():
    data = load_data(); body = request.get_json(silent=True) or {}
    item = next((x for x in data.get('docs', []) if x['id'] == body.get('id')), None)
    path = _resolve_path(item['path'] if item else (body.get('path') or ''))
    ok, msg = _open_document(path)
    return jsonify(ok=ok, message=msg)
