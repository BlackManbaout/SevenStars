# -*- coding: utf-8 -*-
"""提醒事项域蓝图：列表 / 到期 / 新增 / 编辑 / 删除。

数据访问经 datastore 门面（load_data/save_data），不反向引用 app。
"""
import uuid
from datetime import datetime

from flask import Blueprint, request, jsonify

from datastore import load_data, save_data

reminders_bp = Blueprint('reminders', __name__)


@reminders_bp.route('/api/reminders', methods=['GET'])
def api_reminders_list():
    data = load_data()
    return jsonify(ok=True, reminders=data.get('reminders', []))


@reminders_bp.route('/api/reminders/due')
def api_reminders_due():
    data = load_data(); now = datetime.now()
    due = []
    for r in data.get('reminders', []):
        if r.get('done') or r.get('notified'): continue
        try:
            if datetime.fromisoformat(str(r.get('time', ''))) <= now: due.append(r)
        except Exception:
            continue
    return jsonify(ok=True, due=due)


@reminders_bp.route('/api/reminders', methods=['POST'])
def api_reminders_add():
    data = load_data(); body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict): return jsonify(ok=False, message='请求格式无效'), 400
    title = str(body.get('title') or '').strip(); t = str(body.get('time') or '').strip()
    if not title or not t: return jsonify(ok=False, message='标题与时间必填')
    try: datetime.fromisoformat(t)
    except Exception: return jsonify(ok=False, message='时间格式无效')
    item = {'id': uuid.uuid4().hex, 'kind': body.get('kind') or 'note', 'target_id': body.get('target_id') or '',
            'title': title, 'note': str(body.get('note') or '').strip(), 'time': t,
            'done': False, 'notified': False, 'created_at': datetime.now().isoformat()}
    data.setdefault('reminders', []).append(item); save_data(data)
    return jsonify(ok=True, reminder=item)


@reminders_bp.route('/api/reminders/<rid>', methods=['PUT'])
def api_reminders_update(rid):
    data = load_data(); body = request.get_json(force=True, silent=True) or {}
    if not isinstance(body, dict): return jsonify(ok=False, message='请求格式无效'), 400
    item = next((x for x in data.get('reminders', []) if x['id'] == rid), None)
    if not item: return jsonify(ok=False, message='提醒不存在')
    for k in ('title', 'note', 'time', 'kind', 'target_id'):
        if k in body: item[k] = body[k]
    if 'done' in body: item['done'] = bool(body['done'])
    if 'notified' in body: item['notified'] = bool(body['notified'])
    save_data(data)
    return jsonify(ok=True, reminder=item)


@reminders_bp.route('/api/reminders/<rid>', methods=['DELETE'])
def api_reminders_delete(rid):
    data = load_data()
    data['reminders'] = [x for x in data.get('reminders', []) if x['id'] != rid]
    save_data(data)
    return jsonify(ok=True)
