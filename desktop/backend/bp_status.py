# -*- coding: utf-8 -*-
"""状态与体检域蓝图：本机 IP、失效条目体检、系统诊断报告。

只读扫描/报告；路径解析经 paths，数据访问经 datastore，诊断经 diagnostics 模块，
不反向引用 app。
"""
import os
import socket
import sys

from flask import Blueprint, jsonify

from paths import APP_ROOT, RESOURCE_DIR, SCRIPT_DIR, _resolve_path
from datastore import load_data

status_bp = Blueprint('status', __name__)


@status_bp.route('/api/ip')
def get_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception: ip = '127.0.0.1'
    finally: s.close()
    return jsonify(ok=True, ip=ip)


# ---- 失效条目体检 ----
@status_bp.route('/api/health-check', methods=['POST'])
def api_health_check():
    data = load_data(); out = []
    local_types = ('exe', 'bat', 'cmd', 'folder', 'lnk')
    def scan(kind, items):
        for it in items:
            typ = (it.get('type') or 'exe').lower()
            if typ in ('url', 'stream'): continue
            raw = it.get('path', '')
            # 健康检查要遍历全部条目，用快路径（deep=False），避免个别失效路径触发深扫拖慢诊断
            path = _resolve_path(raw, deep=False)
            exists = bool(path) and os.path.exists(path)
            out.append({'id': it.get('id'), 'kind': kind, 'name': it.get('name') or '?',
                        'type': typ, 'path': path, 'exists': exists, 'category': it.get('cat') or it.get('category') or ''})
    scan('app', data.get('apps', []))
    scan('custom', data.get('custom_software', []))
    return jsonify(ok=True, items=out, broken=[x for x in out if not x['exists']])


@status_bp.route('/api/diag/report', methods=['POST'])
def api_diag_report():
    try:
        import diagnostics
        root = {'app_root': APP_ROOT, 'resource_dir': RESOURCE_DIR,
                'script_dir': SCRIPT_DIR, 'frozen': bool(getattr(sys, 'frozen', False))}
        report = diagnostics.run_diagnostics(data=load_data(), root=root)
        txt, js = diagnostics.write_report(report)
        return jsonify(ok=True, report=report, txt=txt, json=js)
    except Exception as e:
        return jsonify(ok=False, message='诊断失败：' + str(e))
