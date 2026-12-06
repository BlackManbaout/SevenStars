# -*- coding: utf-8 -*-
"""应用（快捷方式）域蓝图：按名解析路径 / 增删改 / 排序 / 存活检查 / 拉起。

路径规范化与扫描根经 paths，封面归档经 assets，进程拉起与压底经 shell_native，
数据访问经 datastore 门面，不反向引用 app。
"""
import os
import shutil
import uuid
import urllib.parse

from flask import Blueprint, request, jsonify

from paths import (
    PKG_ROOT, _store_path, _resolve_path, _walk_limited,
    _common_search_roots, _drive_roots, _relocate_store,
)
from assets import _app_cover_dir, _archive_app_cover
from shell_native import _apply_bottom, _spawn_watch
from datastore import load_data, save_data, find_app

apps_bp = Blueprint('apps', __name__)


def _is_launchable(path):
    """可直接从启动器拉起的目标：exe / bat / cmd"""
    return str(path or '').lower().endswith(('.exe', '.bat', '.cmd'))


@apps_bp.route('/api/apps/resolve-by-name', methods=['POST'])
def api_apps_resolve_by_name():
    body = request.get_json(force=True, silent=True) or {}
    raw = (body.get('name') or '').strip()
    if not raw: return jsonify(ok=False, message='缺少文件名')
    target = os.path.basename(raw).lower()
    exts = {'.exe', '.bat', '.cmd', '.lnk'}
    if os.path.splitext(target)[1].lower() not in exts:
        return jsonify(ok=False, message='仅支持 exe / bat / cmd / lnk 程序文件')
    exclude_words = ('uninstall', 'uninst', 'setup', 'install', 'installer', 'update', 'updater', 'upgrade', 'register', 'unregister', 'vc_redist', 'vcredist', 'msvcp', 'dotnet', 'runtime', 'ffmpeg', 'broker', 'helper', '卸载', '绿化', '注册')
    matches = []
    def scan(root, depth, tier):
        if not root or not os.path.isdir(root): return
        try:
            for dirpath, files in _walk_limited(root, depth):
                for fn in files:
                    if fn.lower() != target: continue
                    p = os.path.join(dirpath, fn)
                    penalized = any(w in fn.lower() for w in exclude_words)
                    matches.append({'path': p, 'name': os.path.splitext(fn)[0], 'penalized': penalized, 'tier': tier})
        except Exception:
            return
    # 分级：整合包内深扫 → 常见安装/用户目录浅层 → 盘根一级兜底
    scan(PKG_ROOT, 4, 0)
    for r in _common_search_roots(): scan(r, 3, 1)
    for r in _drive_roots(): scan(r, 1, 2)
    seen, uniq = set(), []
    for m in matches:
        if m['path'] not in seen:
            seen.add(m['path']); uniq.append(m)
    uniq.sort(key=lambda m: (m['penalized'], m['tier'], m['name'].lower()))
    good = [m for m in uniq if not m['penalized']]
    pool = good or uniq
    if len(pool) == 1:
        m = pool[0]
        return jsonify(ok=True, path=m['path'], name=m['name'], ambiguous=False)
    if len(pool) > 1:
        return jsonify(ok=False, ambiguous=True, candidates=[{'path': m['path'], 'name': m['name']} for m in pool[:10]])
    return jsonify(ok=False, message='在常见目录未找到该程序，请手动浏览选择路径')


@apps_bp.route('/api/apps', methods=['POST'])
def api_add_app():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    url = (body.get('url') or '').strip()
    path = _store_path(body.get('path') or '')
    if not path and not url: return jsonify(ok=False, message='缺少路径或网址')
    resolved = _resolve_path(path) if path else ''
    name = (body.get('name') or '').strip()
    if not name:
        name = urllib.parse.urlparse(url).netloc or '收藏网页' if url else os.path.splitext(os.path.basename(resolved or path))[0]
    app_obj = {"id": uuid.uuid4().hex, "name": name, "path": path, "cover": body.get('cover') or '', "category": (body.get('category') or '').strip(), "hub": (body.get('hub') or '').strip(), "zone": (body.get('zone') or '').strip(), "type": (body.get('type') or '').strip(), "url": url}
    app_obj['cover'] = _archive_app_cover(app_obj['id'], app_obj['cover'])
    data['apps'].append(app_obj)
    save_data(data)
    return jsonify(ok=True, id=app_obj['id'], exists=bool(resolved) and os.path.exists(resolved), is_exe=bool(resolved) and os.path.exists(resolved) and resolved.lower().endswith('.exe'))


@apps_bp.route('/api/apps/<app_id>', methods=['PUT'])
def api_update_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    body = request.get_json(force=True, silent=True) or {}
    for k in ('name', 'category', 'hub'):
        if k in body and body[k] is not None: a[k] = body[k]
    if 'cover' in body and body['cover'] is not None:
        a['cover'] = _archive_app_cover(app_id, body['cover'])
    if 'path' in body and body['path'] is not None:
        a['path'] = _store_path(body['path'])
    save_data(data)
    return jsonify(ok=True)


@apps_bp.route('/api/apps/<app_id>', methods=['DELETE'])
def api_delete_app(app_id):
    data = load_data()
    data['apps'] = [a for a in data['apps'] if a['id'] != app_id]
    save_data(data)
    # 删除该应用专属封面历史文件夹（内含用过的封面源图）
    shutil.rmtree(_app_cover_dir(app_id), ignore_errors=True)
    return jsonify(ok=True)


@apps_bp.route('/api/apps/reorder', methods=['POST'])
def api_reorder_apps():
    data = load_data()
    ids = (request.get_json(force=True, silent=True) or {}).get('ids', [])
    order = {aid: i for i, aid in enumerate(ids)}
    data['apps'].sort(key=lambda a: order.get(a['id'], 9999))
    save_data(data)
    return jsonify(ok=True)


@apps_bp.route('/api/apps/<app_id>/check')
def api_check_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='不存在', exists=False, is_exe=False)
    path, new_store, changed = _relocate_store(a.get('path', ''))
    if changed:
        a['path'] = new_store
        save_data(data)
    exists = bool(path) and os.path.exists(path)
    return jsonify(ok=True, exists=exists, is_exe=exists and path.lower().endswith('.exe'),
                   launchable=exists and _is_launchable(path), path=path)


@apps_bp.route('/api/apps/<app_id>/launch', methods=['POST'])
def api_launch_app(app_id):
    data = load_data()
    a = find_app(data, app_id)
    if not a: return jsonify(ok=False, message='应用不存在')
    raw = a.get('path', '')
    path = _resolve_path(raw)
    if not path or not os.path.exists(path): return jsonify(ok=False, message='未找到可执行文件')
    if not _is_launchable(path): return jsonify(ok=False, message='仅支持 .exe / .bat / .cmd 文件')
    # 重定位命中新位置时，回写规范化后的路径，下次直接命中
    new_store = _store_path(path)
    if os.path.normcase(new_store) != os.path.normcase(str(raw).strip()):
        a['path'] = new_store
        save_data(data)
    work_dir = os.path.dirname(path)
    script = path.lower().endswith(('.bat', '.cmd'))
    # 启动外部程序前先解除壳置顶，避免 TOPMOST 壳盖住程序窗口
    try: _apply_bottom()
    except Exception: pass
    ok, msg = _spawn_watch(path, work_dir, script=script)
    if not ok: return jsonify(ok=False, message=msg)
    return jsonify(ok=True, kind='script' if script else 'exe', message=msg)
