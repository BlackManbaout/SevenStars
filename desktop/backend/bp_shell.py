# -*- coding: utf-8 -*-
"""壳态控制域蓝图：注册壳进程 / 穿透指针 / 置顶与前置状态切换。

Win32 状态操作全部经 shell_native 单向引用，蓝图不接触 data dict，不反向引用 app。
"""
from flask import Blueprint, request, jsonify

from shell_native import (
    register_shell,
    _apply_pointer_through,
    _apply_bottom,
    _apply_top,
    _apply_activate,
    _apply_deactivate,
)

shell_bp = Blueprint('shell', __name__)


@shell_bp.route('/shell/register', methods=['POST'])
def shell_register():
    data = request.get_json(silent=True) or {}
    pid = register_shell(data.get('pid'))
    return jsonify(ok=True, pid=pid)


@shell_bp.route('/shell/pointer', methods=['POST', 'GET'])
def shell_pointer():
    raw = request.args.get('ignore')
    if raw is None and request.is_json:
        raw = (request.get_json(silent=True) or {}).get('ignore')
    ignore = str(raw).lower() in ('1', 'true', 'yes', 'on')
    ok, info = _apply_pointer_through(ignore)
    return jsonify(ok=ok, ignore=ignore, info=info)


@shell_bp.route('/shell/bottom', methods=['POST', 'GET'])
def shell_bottom():
    restore = False
    if request.is_json:
        restore = bool((request.get_json(silent=True) or {}).get('restoreFg'))
    else:
        restore = str(request.args.get('restoreFg', '')).lower() in ('1', 'true', 'yes', 'on')
    ok, info = _apply_bottom(restore_fg=restore)
    return jsonify(ok=ok, info=info)


@shell_bp.route('/shell/top', methods=['POST', 'GET'])
def shell_top():
    ok, info = _apply_top()
    return jsonify(ok=ok, info=info)


@shell_bp.route('/shell/activate', methods=['POST', 'GET'])
def shell_activate():
    ok, info = _apply_activate()
    return jsonify(ok=ok, info=info)


@shell_bp.route('/shell/deactivate', methods=['POST', 'GET'])
def shell_deactivate():
    ok, info = _apply_deactivate()
    return jsonify(ok=ok, info=info)
