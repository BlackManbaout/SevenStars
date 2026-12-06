# -*- coding: utf-8 -*-
"""内置系统快捷入口域蓝图：列出系统入口 / 唤起对应系统窗口。

入口常量随本域走；唤起前解除壳置顶经 shell_native，不反向引用 app。
"""
import os
import subprocess
import webbrowser

from flask import Blueprint, request, jsonify

from shell_native import _apply_bottom, _explorer_open

system_bp = Blueprint('system', __name__)

# ---- 内置系统快捷入口 ----
SYSTEM_ENTRIES = [
    {'id': 'desktop',   'name': '桌面',       'icon': '🖥️', 'kind': 'folder', 'target': 'shell:Desktop'},
    {'id': 'personal',   'name': '用户目录',   'icon': '📁', 'kind': 'folder', 'target': os.environ.get('USERPROFILE', '')},
    {'id': 'downloads',  'name': '下载',       'icon': '⬇️', 'kind': 'folder', 'target': os.path.join(os.environ.get('USERPROFILE', ''), 'Downloads')},
    {'id': 'documents',  'name': '文档',       'icon': '📄', 'kind': 'folder', 'target': os.path.join(os.environ.get('USERPROFILE', ''), 'Documents')},
    {'id': 'recycle',    'name': '回收站',     'icon': '🗑️', 'kind': 'folder', 'target': 'shell:RecycleBinFolder'},
    {'id': 'explorer',   'name': '文件资源管理器', 'icon': '📂', 'kind': 'command', 'target': 'explorer.exe'},
    {'id': 'control',    'name': '控制面板',   'icon': '⚙️', 'kind': 'command', 'target': 'control.exe'},
    {'id': 'settings',   'name': '系统设置',   'icon': '🪟', 'kind': 'command', 'target': 'ms-settings:'},
    {'id': 'taskmgr',    'name': '任务管理器', 'icon': '📋', 'kind': 'command', 'target': 'taskmgr.exe'},
    {'id': 'lock',       'name': '锁屏',       'icon': '🔒', 'kind': 'command', 'target': 'rundll32.exe user32.dll,LockWorkStation'},
]


@system_bp.route('/api/system/entries')
def api_system_entries():
    return jsonify(ok=True, entries=SYSTEM_ENTRIES)


@system_bp.route('/api/system/open', methods=['POST'])
def api_system_open():
    body = request.get_json(silent=True) or {}
    entry = next((e for e in SYSTEM_ENTRIES if e['id'] == body.get('id')), None)
    if not entry: return jsonify(ok=False, message='入口不存在')
    try:
        # 唤起系统窗口前先解除壳置顶，避免被 TOPMOST 壳盖住
        try: _apply_bottom()
        except Exception: pass
        if entry['kind'] == 'folder':
            if entry['target'].startswith('shell:'):
                subprocess.Popen(['explorer.exe', entry['target']])
            elif os.path.isdir(entry['target']):
                _explorer_open(entry['target'])
            else:
                return jsonify(ok=False, message='目录不存在')
        else:
            target = entry['target']
            if target.startswith('ms-settings:'):
                webbrowser.open(target)
            else:
                parts = target.split(' ')
                subprocess.Popen(parts, creationflags=0x08000000)
        return jsonify(ok=True)
    except Exception as e:
        return jsonify(ok=False, message=str(e))
