# -*- coding: utf-8 -*-
"""音乐域蓝图：曲目列表 / 上传 / 编辑 / 删除 / 排序 / 分组增改删 / 播放设置。

域内辅助（目录扫描、规范化、视图组装）随本模块下沉；目录常量经 paths，分组查询经 datastore，
数据访问经 datastore 门面，不反向引用 app。
"""
import os
import uuid
import hashlib

from flask import Blueprint, request, jsonify

from paths import MUSIC_DIR
from core_utils import _safe_filename
from datastore import load_data, save_data, find_music_group

# 与 app 侧上传归类 `_AUDIO_EXT` 同源；上传归类仍在 app，本模块内保留曲目判定副本。
_AUDIO_EXT = {'.mp3', '.flac', '.wav', '.m4a', '.ogg'}

music_bp = Blueprint('music', __name__)


def _music_dir_files():
    on_disk = set()
    if os.path.isdir(MUSIC_DIR):
        for fn in os.listdir(MUSIC_DIR):
            fp = os.path.join(MUSIC_DIR, fn)
            if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in _AUDIO_EXT:
                on_disk.add(fn)
    return on_disk


def _music_display_name(fn, title):
    return title or os.path.splitext(fn)[0]


def _music_track_norm(t):
    tr = dict(t or {})
    tr.setdefault('title', '')
    tr.setdefault('group_id', '')
    tr.setdefault('volume', 1.0)
    tr.setdefault('speed', 1.0)
    tr.setdefault('liked', False)
    tr.setdefault('starred', False)
    try: tr['volume'] = max(0.0, min(1.0, float(tr['volume'])))
    except (TypeError, ValueError): tr['volume'] = 1.0
    try: tr['speed'] = max(0.1, min(3.0, float(tr['speed'])))
    except (TypeError, ValueError): tr['speed'] = 1.0
    tr['liked'] = bool(tr['liked'])
    tr['starred'] = bool(tr['starred'])
    return tr


def _music_item(tr):
    return {"file": tr['file'], "name": _music_display_name(tr['file'], tr['title']),
            "title": tr['title'], "url": f'/static/music/{tr["file"]}',
            "group_id": tr['group_id'], "volume": tr['volume'], "speed": tr.get('speed', 1.0),
            "liked": tr['liked'], "starred": tr['starred']}


@music_bp.route('/api/music/list')
def api_list_music():
    data = load_data()
    tracks = data.get('music_tracks', [])
    on_disk = _music_dir_files()
    items, seen = [], set()
    for t in tracks:
        fn = t.get('file')
        if fn in on_disk:
            seen.add(fn)
            items.append(_music_item(_music_track_norm(t)))
    for fn in sorted(on_disk):
        if fn not in seen:
            items.append(_music_item({'file': fn, 'title': '', 'group_id': '', 'volume': 1.0, 'liked': False, 'starred': False}))
    settings = data.get('settings', {})
    return jsonify(ok=True, files=items, groups=data.get('music_groups', []),
                   settings={'music_mode': settings.get('music_mode', 'all'),
                             'active_music_group_id': settings.get('active_music_group_id', ''),
                             'music_play': settings.get('music_play', 'loop'),
                             'music_rate_all': float(settings.get('music_rate_all', 1.0) or 1.0),
                             'music_rate_group': float(settings.get('music_rate_group', 1.0) or 1.0)})


@music_bp.route('/api/music/upload', methods=['POST'])
def api_music_upload():
    f = request.files.get('file')
    if not f or not f.filename: return jsonify(ok=False, message='没有收到音乐文件')
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in _AUDIO_EXT: return jsonify(ok=False, message='仅支持音频：mp3/flac/wav/m4a/ogg')
    content = f.read()
    md5 = hashlib.md5(content).hexdigest()
    for fn in (os.listdir(MUSIC_DIR) if os.path.isdir(MUSIC_DIR) else []):
        fp = os.path.join(MUSIC_DIR, fn)
        if os.path.isfile(fp) and os.path.getsize(fp) == len(content):
            with open(fp, 'rb') as old:
                if hashlib.md5(old.read()).hexdigest() == md5:
                    return jsonify(ok=True, file=fn, reused=True)
    base = _safe_filename(os.path.splitext(f.filename)[0])
    name, idx = f"{base}{ext}", 1
    while os.path.exists(os.path.join(MUSIC_DIR, name)):
        name, idx = f"{base}_{idx}{ext}", idx + 1
    with open(os.path.join(MUSIC_DIR, name), 'wb') as out: out.write(content)
    data = load_data()
    tracks = data.setdefault('music_tracks', [])
    if not any(t.get('file') == name for t in tracks):
        def_gid = (data.get('music_groups') or [{}])[0].get('id', '')
        tracks.append({'file': name, 'title': '', 'group_id': def_gid, 'volume': 1.0, 'liked': False, 'starred': False})
        save_data(data)
    return jsonify(ok=True, file=name, reused=False)


@music_bp.route('/api/music/<path:file>', methods=['PUT'])
def api_music_update(file):
    body = request.get_json(force=True, silent=True) or {}
    data = load_data()
    tracks = data.setdefault('music_tracks', [])
    tr = next((x for x in tracks if x.get('file') == file), None)
    if tr is None:
        tr = {'file': file}
        tracks.append(tr)
    tr = _music_track_norm(tr)
    if 'title' in body: tr['title'] = str(body.get('title') or '').strip()
    if 'group_id' in body:
        gid = str(body.get('group_id') or '')
        tr['group_id'] = gid if (not gid or find_music_group(data, gid)) else ''
    if 'volume' in body:
        try: tr['volume'] = max(0.0, min(1.0, float(body.get('volume'))))
        except (TypeError, ValueError): pass
    if 'speed' in body:
        try: tr['speed'] = max(0.1, min(3.0, float(body.get('speed'))))
        except (TypeError, ValueError): pass
    if 'liked' in body: tr['liked'] = bool(body.get('liked'))
    if 'starred' in body:
        tr['starred'] = bool(body.get('starred'))
        if tr['starred']: tr['liked'] = True
    # 回写原条目
    for i, x in enumerate(tracks):
        if x.get('file') == file: tracks[i] = tr
    save_data(data)
    return jsonify(ok=True, track=_music_item(tr))


@music_bp.route('/api/music/<path:file>', methods=['DELETE'])
def api_music_delete(file):
    data = load_data()
    before = len(data.get('music_tracks', []))
    data['music_tracks'] = [t for t in data.get('music_tracks', []) if t.get('file') != file]
    if len(data['music_tracks']) == before:
        return jsonify(ok=False, message='曲目不存在')
    save_data(data)
    return jsonify(ok=True)


@music_bp.route('/api/music/reorder', methods=['POST'])
def api_music_reorder():
    body = request.get_json(force=True, silent=True) or {}
    files = body.get('files') or []
    data = load_data()
    old = {t.get('file'): _music_track_norm(t) for t in data.get('music_tracks', [])}
    on_disk = _music_dir_files()
    tracks = [old[fn] for fn in files if fn in on_disk and fn in old]
    for fn in sorted(on_disk):
        if fn not in files:
            tracks.append(old.get(fn, {'file': fn, 'title': '', 'group_id': '', 'volume': 1.0, 'liked': False, 'starred': False}))
    data['music_tracks'] = tracks
    save_data(data)
    return jsonify(ok=True)


@music_bp.route('/api/music/groups', methods=['POST'])
def api_music_group_add():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get('name') or '').strip() or '新分组'
    interval = int(body.get('interval', 30) or 0)
    g = {"id": uuid.uuid4().hex, "name": name, "interval": interval}
    data.setdefault('music_groups', []).append(g)
    save_data(data)
    return jsonify(ok=True, id=g['id'])


@music_bp.route('/api/music/groups/<gid>', methods=['PUT'])
def api_music_group_update(gid):
    data = load_data()
    g = find_music_group(data, gid)
    if not g: return jsonify(ok=False, message='分组不存在')
    body = request.get_json(force=True, silent=True) or {}
    if 'name' in body and body['name'] is not None: g['name'] = str(body['name']).strip() or g['name']
    if 'interval' in body and body['interval'] is not None:
        try: g['interval'] = int(body['interval'])
        except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)


@music_bp.route('/api/music/groups/<gid>', methods=['DELETE'])
def api_music_group_delete(gid):
    data = load_data()
    if not find_music_group(data, gid): return jsonify(ok=False, message='不存在')
    if len(data.get('music_groups', [])) <= 1: return jsonify(ok=False, message='至少保留一个分组')
    data['music_groups'] = [g for g in data['music_groups'] if g['id'] != gid]
    for t in data.get('music_tracks', []):
        if t.get('group_id') == gid: t['group_id'] = ''
    if data.get('settings', {}).get('active_music_group_id') == gid:
        data['settings']['active_music_group_id'] = data['music_groups'][0]['id']
    save_data(data)
    return jsonify(ok=True)


@music_bp.route('/api/music/settings', methods=['POST'])
def api_music_settings():
    data = load_data()
    body = request.get_json(force=True, silent=True) or {}
    s = data.setdefault('settings', {})
    if 'music_mode' in body and body['music_mode'] in ('all', 'group'):
        s['music_mode'] = body['music_mode']
    if 'active_music_group_id' in body:
        gid = body['active_music_group_id']
        if not gid or find_music_group(data, gid):
            s['active_music_group_id'] = gid or (data['music_groups'][0]['id'] if data.get('music_groups') else '')
    if 'music_play' in body and body['music_play'] in ('loop', 'carousel'):
        s['music_play'] = body['music_play']
    for _rk in ('music_rate_all', 'music_rate_group'):
        if _rk in body:
            try: s[_rk] = max(0.1, min(3.0, float(body[_rk])))
            except (TypeError, ValueError): pass
    save_data(data)
    return jsonify(ok=True)
