# -*- coding: utf-8 -*-
"""文件夹域蓝图：收藏文件夹列表 / 新增 / 编辑 / 删除。

路径规范化经 paths，数据访问经 datastore 门面，不反向引用 app。
"""
import os
import uuid
from datetime import datetime

from flask import Blueprint, request, jsonify

from paths import _resolve_path, _store_path
from datastore import load_data, save_data

folders_bp = Blueprint('folders', __name__)


@folders_bp.route('/api/folders', methods=['GET'])
def api_folders_list():
    data = load_data()
    return jsonify(ok=True, folders=data.get('folders', []))


@folders_bp.route('/api/folders', methods=['POST'])
def api_folders_add():
    data = load_data(); body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict): return jsonify(ok=False, message='请求格式无效'), 400
    name = str(body.get('name') or '').strip(); path = _resolve_path(str(body.get('path') or '').strip())
    if not name or not path: return jsonify(ok=False, message='名称与路径必填')
    if not os.path.isdir(path): return jsonify(ok=False, message='文件夹不存在：' + path)
    item = {'id': uuid.uuid4().hex, 'name': name, 'path': _store_path(path), 'created_at': datetime.now().isoformat()}
    data.setdefault('folders', []).append(item); save_data(data)
    return jsonify(ok=True, folder=item)


@folders_bp.route('/api/folders/<fid>', methods=['PUT'])
def api_folders_update(fid):
    data = load_data(); body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict): return jsonify(ok=False, message='请求格式无效'), 400
    item = next((x for x in data.get('folders', []) if x['id'] == fid), None)
    if not item: return jsonify(ok=False, message='文件夹不存在')
    if body.get('name'): item['name'] = str(body['name']).strip()
    if body.get('path'):
        p = _resolve_path(str(body['path']).strip())
        if os.path.isdir(p): item['path'] = _store_path(p)
        else: return jsonify(ok=False, message='文件夹不存在：' + p)
    save_data(data)
    return jsonify(ok=True, folder=item)


@folders_bp.route('/api/folders/<fid>', methods=['DELETE'])
def api_folders_delete(fid):
    data = load_data()
    data['folders'] = [x for x in data.get('folders', []) if x['id'] != fid]
    save_data(data)
    return jsonify(ok=True)
