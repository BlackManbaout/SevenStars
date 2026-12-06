# -*- coding: utf-8 -*-
"""备忘录笔记域蓝图：笔记列表 / 新增 / 编辑 / 删除。

数据访问经 datastore 门面（load_data/save_data），不反向引用 app。
"""
import uuid
from datetime import datetime

from flask import Blueprint, request, jsonify

import security
from datastore import load_data, save_data

notes_bp = Blueprint('notes', __name__)


@notes_bp.route('/api/notes', methods=['GET'])
def api_list_notes(): return jsonify(ok=True, notes=load_data().get('notes', []))


@notes_bp.route('/api/notes', methods=['POST'])
def api_add_note():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip() or '新笔记'
    content = security.sanitize_html(body.get('content') or '')
    note = {"id": uuid.uuid4().hex, "name": name, "content": content, "anchors": body.get('anchors') or [], "pinned": False, "created_at": datetime.now().isoformat(timespec='seconds'), "updated_at": datetime.now().isoformat(timespec='seconds')}
    data.setdefault('notes', []).append(note)
    save_data(data)
    return jsonify(ok=True, note=note)


@notes_bp.route('/api/notes/<nid>', methods=['PUT'])
def api_update_note(nid):
    data = load_data()
    note = next((n for n in data.get('notes', []) if n['id'] == nid), None)
    if not note: return jsonify(ok=False, message='笔记不存在')
    body = request.get_json(force=True, silent=True) or {}
    touched = False
    if 'name' in body and body['name'] is not None: note['name'] = str(body['name']).strip() or note['name']; touched = True
    if 'content' in body and body['content'] is not None: note['content'] = security.sanitize_html(body['content']); touched = True
    if 'pinned' in body: note['pinned'] = bool(body['pinned'])
    if 'anchors' in body and body['anchors'] is not None: note['anchors'] = body['anchors']
    if touched: note['updated_at'] = datetime.now().isoformat(timespec='seconds')
    save_data(data)
    return jsonify(ok=True, note=note)


@notes_bp.route('/api/notes/<nid>', methods=['DELETE'])
def api_delete_note(nid):
    data = load_data()
    data['notes'] = [n for n in data.get('notes', []) if n['id'] != nid]
    save_data(data)
    return jsonify(ok=True)
