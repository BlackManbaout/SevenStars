"""数据访问与素材 URL 引用改写层（datastore）。

只做内存 data dict 的查询、素材 URL 的收集 / 改写 / 清理，以及 data.json 原子落盘；
不碰 Flask 请求上下文、不反向引用 app。加载 / 迁移 / 素材文件归档（含文件 IO 与后向引用）仍留 app。
"""

import os
import json
import time
import shutil
import uuid
import threading

from paths import DATA_FILE

_data_lock = threading.Lock()

# ---- 回调注入：加载链上仍依赖 app 侧常量/文件归档的环节，由 app 初始化时注册，避免 datastore 反向引用 app ----
_default_provider = None   # () -> dict  深拷贝默认数据
_migrator = None           # (data) -> data  旧数据结构迁移
_history_pruner = None     # (data) -> None   剔除指向缺失文件的历史条目
_cover_migrator = None     # (data) -> bool  存量应用封面归档，返回是否有引用改写


def set_default_provider(fn): global _default_provider; _default_provider = fn
def set_migrator(fn): global _migrator; _migrator = fn
def set_history_pruner(fn): global _history_pruner; _history_pruner = fn
def set_cover_migrator(fn): global _cover_migrator; _cover_migrator = fn


def _default_data():
    return _default_provider() if _default_provider is not None else {}


def load_data():
    """读取 data.json；损坏留档后回退默认；经注册钩子跑迁移 / 历史修剪 / 封面归档。"""
    if not os.path.exists(DATA_FILE):
        data = _default_data()
        save_data(json.loads(json.dumps(data)))
        return data
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError('data.json root is not an object')
    except Exception:
        # 数据文件损坏 / 非对象：先把坏文件留档备份，再回退默认数据，避免所有接口连带 500
        try:
            backup = DATA_FILE + '.corrupt-' + time.strftime('%Y%m%d-%H%M%S')
            shutil.copy2(DATA_FILE, backup)
        except Exception:
            pass
        data = _default_data()
        save_data(data)
        return data
    if _migrator is not None:
        data = _migrator(data)
    before = json.dumps(data.get('asset_history'), ensure_ascii=False)
    if _history_pruner is not None:
        _history_pruner(data)
    moved = False
    if _cover_migrator is not None:
        moved = _cover_migrator(data)
    if json.dumps(data.get('asset_history'), ensure_ascii=False) != before or moved:
        save_data(data)
    return data


def save_data(data):
    tmp = DATA_FILE + '.' + uuid.uuid4().hex + '.tmp'
    with _data_lock:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, DATA_FILE)


def find_app(data, app_id): return next((a for a in data['apps'] if a['id'] == app_id), None)


def find_group(data, gid): return next((g for g in data['wallpaper_groups'] if g['id'] == gid), None)


def find_music_group(data, gid):
    return next((g for g in data.get('music_groups', []) if g.get('id') == gid), None)


def _push_asset_history(data, kind, url):
    """把用过的头像/封面记入历史空间（去重、最新在前、最多 60 条）。"""
    if not url or not isinstance(url, str): return
    if not (url.startswith('/static/uploads/') or url.startswith('http')): return
    hist = data.setdefault('asset_history', {})
    if not isinstance(hist, dict): hist = data['asset_history'] = {}
    lst = hist.setdefault(kind, [])
    if not isinstance(lst, list): lst = hist[kind] = []
    if url in lst: lst.remove(url)
    lst.insert(0, url)
    del lst[60:]


def _referenced_upload_urls(data):
    """收集 data.json 中被引用的上传文件 URL。"""
    refs = set()
    for a in data.get('apps', []):
        c = a.get('cover') or ''
        if c.startswith('/static/'): refs.add(c)
    p = data.get('profile', {}) or {}
    if (p.get('avatar') or '').startswith('/static/'): refs.add(p['avatar'])
    for w in data.get('wallpapers', []):
        for k in ('url', 'cover'):
            u = w.get(k) or ''
            if u.startswith('/static/'): refs.add(u)
    hist = data.get('asset_history') or {}
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                for u in lst:
                    if isinstance(u, str) and u.startswith('/static/'): refs.add(u)
    return refs


def _rewrite_url_refs(data, old_url, new_url):
    """物理改名后，把 data.json 中所有指向旧地址的引用改写为新地址。"""
    if not old_url or old_url == new_url: return
    for app in data.get('apps', []):
        if app.get('cover') == old_url: app['cover'] = new_url
    prof = data.get('profile', {})
    if isinstance(prof, dict) and prof.get('avatar') == old_url: prof['avatar'] = new_url
    for w in data.get('wallpapers', []):
        if w.get('url') == old_url: w['url'] = new_url
        if w.get('cover') == old_url: w['cover'] = new_url
    hist = data.get('asset_history')
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                for i, v in enumerate(lst):
                    if v == old_url: lst[i] = new_url
    ba = data.get('brand_anim')
    if isinstance(ba, dict):
        if ba.get('url') == old_url:
            ba['url'] = new_url
            ba['name'] = os.path.basename(new_url)
        if ba.get('cover') == old_url:
            ba['cover'] = new_url


def _prune_url_refs(data, dead_urls, dead_names):
    """目录被删后，清除 data.json 中指向被删文件的引用。"""
    for app in data.get('apps', []):
        if app.get('cover') in dead_urls:
            app['cover'] = ''
    prof = data.get('profile', {})
    if isinstance(prof, dict) and prof.get('avatar') in dead_urls:
        prof['avatar'] = ''
    kept = []
    for w in data.get('wallpapers', []):
        if w.get('url') in dead_urls:
            continue
        if w.get('cover') in dead_urls:
            w.pop('cover', None)
        kept.append(w)
    data['wallpapers'] = kept
    hist = data.get('asset_history')
    if isinstance(hist, dict):
        for lst in hist.values():
            if isinstance(lst, list):
                lst[:] = [v for v in lst if v not in dead_urls]
    ba = data.get('brand_anim')
    if isinstance(ba, dict) and (ba.get('url') in dead_urls or ba.get('cover') in dead_urls):
        ba.update({"active": False, "name": "", "url": "", "cover": "",
                   "kind": "", "bg": "none", "crop": {"x": 0, "y": 0, "w": 1, "h": 1}})
    data['music_tracks'] = [t for t in data.get('music_tracks', []) if t.get('file') not in dead_names]
