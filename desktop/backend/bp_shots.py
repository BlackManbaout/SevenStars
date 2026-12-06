# -*- coding: utf-8 -*-
"""截图临时暂存域蓝图：列出截图 / 删除指定截图（手动删除，不自动清理）。

目录常量经 paths，路径安全拼接与扩展名白名单经 assets，不反向引用 app。
"""
import os

from flask import Blueprint, jsonify

from paths import SHOT_DIR
from assets import _safe_join, ALLOWED_EXT

shots_bp = Blueprint('shots', __name__)


@shots_bp.route('/api/shots', methods=['GET'])
def api_shots_list():
    shots = []
    if os.path.isdir(SHOT_DIR):
        for fn in os.listdir(SHOT_DIR):
            fp = os.path.join(SHOT_DIR, fn)
            if not os.path.isfile(fp): continue
            if os.path.splitext(fn)[1].lower().lstrip('.') not in ALLOWED_EXT: continue
            shots.append({'name': fn, 'url': f'/static/uploads/screenshots/{fn}',
                          'size': os.path.getsize(fp), 'mtime': os.path.getmtime(fp)})
    shots.sort(key=lambda x: x['mtime'], reverse=True)
    return jsonify(ok=True, shots=shots)


@shots_bp.route('/api/shots/<name>', methods=['DELETE'])
def api_shots_delete(name):
    fp = _safe_join(SHOT_DIR, name)
    if fp and os.path.isfile(fp):
        try: os.remove(fp)
        except Exception as e: return jsonify(ok=False, message=f'删除失败：{e}')
    return jsonify(ok=True)
