# -*- coding: utf-8 -*-
"""剪贴板历史域蓝图：列表 / 新增 / 单条删除 / 清空。

数据访问经 datastore 门面，不反向引用 app。
"""
import uuid
from datetime import datetime

from flask import Blueprint, request, jsonify

from datastore import load_data, save_data

clipboard_bp = Blueprint('clipboard', __name__)


@clipboard_bp.route('/api/clipboard', methods=['GET'])
def api_clipboard_list():
    data = load_data()
    return jsonify(ok=True, items=data.get('clipboard', []))


@clipboard_bp.route('/api/clipboard', methods=['POST'])
def api_clipboard_add():
    data = load_data(); body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict): body = {}
    text = str(body.get('text') or '').strip()
    if not text: return jsonify(ok=True, items=data.get('clipboard', []))
    items = data.setdefault('clipboard', [])
    items = [x for x in items if x.get('text') != text]
    items.insert(0, {'id': uuid.uuid4().hex, 'text': text[:2000], 'ts': datetime.now().isoformat()})
    del items[50:]
    data['clipboard'] = items; save_data(data)
    return jsonify(ok=True, items=items)


@clipboard_bp.route('/api/clipboard/<cid>', methods=['DELETE'])
def api_clipboard_delete(cid):
    data = load_data()
    data['clipboard'] = [x for x in data.get('clipboard', []) if x['id'] != cid]
    save_data(data)
    return jsonify(ok=True)


@clipboard_bp.route('/api/clipboard', methods=['DELETE'])
def api_clipboard_clear():
    data = load_data(); data['clipboard'] = []; save_data(data)
    return jsonify(ok=True)
