# -*- coding: utf-8 -*-
"""收藏/喜欢标记域蓝图：按域（web/app/wall）写回 liked/starred/名称/分类标记。

域到数据键的映射常量随本域走；URL 规范化经 web_utils，文件名清洗经 core_utils，
数据访问经 datastore 门面，不反向引用 app。
"""
from flask import Blueprint, request, jsonify

import web_utils
from core_utils import _safe_filename
from datastore import load_data, save_data

flags_bp = Blueprint('flags', __name__)

# 标记域 -> data.json 内对应字典键
FLAG_STORE = {'web': 'web_flags', 'app': 'app_flags', 'wall': 'wall_flags'}


@flags_bp.route('/api/flags', methods=['POST'])
def api_upsert_flag():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    domain = body.get('domain')
    if domain not in FLAG_STORE:
        return jsonify(ok=False, message='无效标记域')
    key = (body.get('key') or '').strip()
    if domain == 'web':
        key = web_utils._normalize_url(key)
    if not key:
        return jsonify(ok=False, message='缺少标识')
    store_key = FLAG_STORE[domain]
    if not isinstance(data.get(store_key), dict):
        data[store_key] = {}
    store = data[store_key]
    flag = dict(store.get(key) or {})
    if 'liked' in body:
        flag['liked'] = bool(body.get('liked'))
    if 'starred' in body:
        flag['starred'] = bool(body.get('starred'))
        if flag['starred']:
            flag['liked'] = True  # 收藏默认喜欢；喜欢不反向联动收藏
    if domain == 'web' and 'name' in body:
        nm = (body.get('name') or '').strip()
        if nm:
            flag['name'] = _safe_filename(nm)[:60]
        else:
            flag.pop('name', None)
    if domain == 'web' and 'category' in body:
        cat = (body.get('category') or '').strip()
        if cat:
            flag['category'] = cat[:20]
        else:
            flag.pop('category', None)
    if not flag.get('liked') and not flag.get('starred') and not flag.get('name') and not flag.get('category'):
        store.pop(key, None)
    else:
        store[key] = flag
    save_data(data)
    return jsonify(ok=True, flag=store.get(key, {}))
