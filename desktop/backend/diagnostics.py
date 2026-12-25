# -*- coding: utf-8 -*-
"""七星启动器 · 离线诊断 / 体检模块（纯标准库，不依赖 Flask）。

既可被后端进程 import 复用，也可作为独立脚本直接运行：
    python diagnostics.py            # 扫描便携根并在 data 目录写出报告
    python diagnostics.py <目录>     # 指定便携根

检查分组：运行环境 / 目录可写 / 打包资源 / 数据文件完整性 / 本地路径有效性 /
素材目录 / 重定位上下文。每项产出 {module, status, message, detail}，status 取
ok / warn / fail；汇总计数与失效清单一并落盘。
"""

import os
import sys
import json
import time
import string
import platform
import tempfile
from datetime import datetime

# ---------------------------------------------------------------------------
# 路径推导（与后端 app.py 保持一致：frozen 取 exe 向上两级为便携根，非 frozen 取源码上级）
# ---------------------------------------------------------------------------

def detect_roots():
    """返回 dict: app_root, resource_dir, script_dir, portable_fallback。"""
    frozen = getattr(sys, 'frozen', False)
    if frozen:
        script_dir = os.path.dirname(sys.executable)
        resource_dir = getattr(sys, '_MEIPASS', script_dir)
        portable = os.environ.get('SEVEN_STARS_ROOT', '').strip()
        if not portable or not os.path.isdir(portable):
            portable = os.path.dirname(os.path.dirname(script_dir))
        try:
            os.makedirs(portable, exist_ok=True)
            if not os.access(portable, os.W_OK):
                raise OSError('portable root not writable')
            app_root = portable
        except Exception:
            app_root = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'SevenStars')
            os.makedirs(app_root, exist_ok=True)
    else:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        app_root = os.path.dirname(script_dir)
        resource_dir = app_root
    return {'app_root': app_root, 'resource_dir': resource_dir,
            'script_dir': script_dir, 'frozen': frozen}


def layout(root):
    """按便携根推导各数据 / 素材目录绝对路径。"""
    app_root = root['app_root']
    return {
        'app_root': app_root,
        'resource_dir': root['resource_dir'],
        'data_dir': os.path.join(app_root, 'data'),
        'data_file': os.path.join(app_root, 'data', 'data.json'),
        'backup_dir': os.path.join(app_root, 'backup'),
        'upload_dir': os.path.join(app_root, 'static', 'uploads'),
        'wallpaper_dir': os.path.join(app_root, 'static', 'uploads', 'wallpaper'),
        'avatar_dir': os.path.join(app_root, 'static', 'uploads', 'avatar'),
        'avatar_history_dir': os.path.join(app_root, 'static', 'uploads', 'avatar_history'),
        'cover_dir': os.path.join(app_root, 'static', 'uploads', 'cover'),
        'audio_dir': os.path.join(app_root, 'static', 'uploads', 'audio'),
        'shot_dir': os.path.join(app_root, 'static', 'uploads', 'screenshots'),
        'music_dir': os.path.join(app_root, 'static', 'music'),
    }


def _existing_drives():
    return [d + ':\\' for d in string.ascii_uppercase if os.path.isdir(d + ':\\')]


def _read_data(path):
    """读取 data.json；返回 (data, error)。data 为 dict 或 None。"""
    if not os.path.exists(path):
        return None, '数据文件不存在：' + path
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None, '数据文件根节点不是对象'
        return data, None
    except json.JSONDecodeError as e:
        return None, 'JSON 解析失败：' + str(e)
    except Exception as e:
        return None, '读取失败：' + str(e)


def _try_writable(dirpath):
    """试写临时文件验证目录可写；返回 (ok, message)。"""
    if not os.path.isdir(dirpath):
        return False, '目录不存在'
    try:
        fd, tmp = tempfile.mkstemp(dir=dirpath, prefix='.diag-', suffix='.tmp')
        try:
            os.write(fd, b'ok')
        finally:
            os.close(fd)
            os.remove(tmp)
        return True, '可写'
    except Exception as e:
        return False, '不可写：' + str(e)


def _is_web(url):
    return isinstance(url, str) and url.lower().startswith(('http://', 'https://'))


def _url_to_local(url, lay):
    """把 /static/... 素材 URL 映射到本地文件路径；非素材 URL 返回 None。"""
    if not isinstance(url, str) or not url:
        return None
    u = url.split('?')[0].split('#')[0]
    if u.startswith('/static/uploads/'):
        rel = u[len('/static/uploads/'):]
        return os.path.join(lay['upload_dir'], rel.replace('/', os.sep))
    if u.startswith('/static/music/'):
        rel = u[len('/static/music/'):]
        return os.path.join(lay['music_dir'], rel.replace('/', os.sep))
    if u.startswith('static/uploads/'):
        rel = u[len('static/uploads/'):]
        return os.path.join(lay['upload_dir'], rel.replace('/', os.sep))
    return None


def _resolve_local(raw, lay):
    """轻量路径解析：绝对路径存在即返回；相对路径拼便携根 / 资源根；失效原样返回。

    诊断只报告现状，不做跨盘重定位（重定位由后端寻路链路负责）。
    """
    if not raw:
        return ''
    p = str(raw).strip().strip('"').strip("'")
    if not p:
        return ''
    if os.path.isabs(p):
        return p if os.path.exists(p) else p
    for base in (lay['app_root'], lay['resource_dir']):
        cand = os.path.join(base, p)
        if os.path.exists(cand):
            return os.path.normpath(cand)
    return os.path.join(lay['app_root'], p)


def _stat_dir(dirpath):
    """返回 (文件数, 总字节)；目录不存在返回 (0, 0)。"""
    if not os.path.isdir(dirpath):
        return 0, 0
    count = 0
    total = 0
    try:
        for _, _, fns in os.walk(dirpath):
            for fn in fns:
                fp = os.path.join(dirpath, fn)
                try:
                    count += 1
                    total += os.path.getsize(fp)
                except Exception:
                    pass
    except Exception:
        pass
    return count, total


# ---------------------------------------------------------------------------
# 主诊断流程
# ---------------------------------------------------------------------------

def run_diagnostics(data=None, root=None):
    """执行全部检查。data 可由后端传入已加载数据；否则从 data.json 读取。"""
    root = root or detect_roots()
    lay = layout(root)
    checks = []
    broken = []

    def add(module, status, message, detail=''):
        checks.append({'module': module, 'status': status, 'message': message, 'detail': detail})

    # 1. 运行环境 ----------------------------------------------------------------
    add('环境', 'ok', 'Python %s · %s' % (platform.python_version(), platform.platform()),
        'frozen=%s' % root['frozen'])
    for mod_name in ('flask', 'PIL'):
        try:
            __import__(mod_name)
            add('环境', 'ok', '依赖可用：' + mod_name)
        except ImportError:
            add('环境', 'warn', '依赖缺失：' + mod_name,
                '离线脚本独立运行时可忽略；后端打包环境需内置该依赖')
        except Exception as e:
            add('环境', 'warn', '依赖 %s 检查异常：%s' % (mod_name, e))

    # 2. 目录存在性与可写 ---------------------------------------------------------
    writable_dirs = ['app_root', 'data_dir', 'backup_dir', 'upload_dir', 'music_dir']
    for key in writable_dirs:
        ok, msg = _try_writable(lay[key])
        add('目录', 'ok' if ok else 'fail', '%s：%s' % (os.path.basename(lay[key]) or lay[key], msg), lay[key])
    for key in ('wallpaper_dir', 'avatar_dir', 'avatar_history_dir', 'cover_dir', 'audio_dir', 'shot_dir'):
        exists = os.path.isdir(lay[key])
        add('目录', 'ok' if exists else 'warn', '%s：%s' % (os.path.basename(lay[key]), '存在' if exists else '缺失（运行时会自动创建）'), lay[key])

    # 3. 打包资源完整性 ----------------------------------------------------------
    # 资源可能位于 _MEIPASS（frozen）、源码目录（非 frozen）或便携根，任一命中即视为存在。
    res_candidates = [root['resource_dir'], root['script_dir'], lay['app_root']]
    resources = [
        ('templates/index.html', os.path.join('templates', 'index.html')),
        ('static/app.js', os.path.join('static', 'app.js')),
        ('static/style.css', os.path.join('static', 'style.css')),
        ('static/katex', os.path.join('static', 'katex')),
        ('static/vendor', os.path.join('static', 'vendor')),
    ]
    for label, rel in resources:
        hits = [os.path.join(c, rel) for c in res_candidates if os.path.exists(os.path.join(c, rel))]
        ok = bool(hits)
        add('资源', 'ok' if ok else 'fail', '%s：%s' % (label, '存在' if ok else '缺失'),
            hits[0] if hits else '；'.join(os.path.join(c, rel) for c in res_candidates))

    # 4. 数据文件完整性 -----------------------------------------------------------
    data_stats = {}
    if data is None:
        data, err = _read_data(lay['data_file'])
        if err:
            add('数据', 'fail', err)
            data = {}
        else:
            add('数据', 'ok', 'data.json 解析成功', lay['data_file'])
    else:
        add('数据', 'ok', '使用后端已加载数据')

    list_segments = ['apps', 'custom_software', 'wallpapers', 'notes', 'bookmarks',
                     'music_tracks', 'music_groups', 'folders', 'clipboard', 'reminders',
                     'docs', 'recommended', 'hidden_software', 'software_categories']
    dict_segments = ['asset_history', 'profile', 'settings', 'web_flags', 'app_flags', 'wall_flags']
    for seg in list_segments:
        val = data.get(seg)
        if val is None:
            data_stats[seg] = 0
            add('数据', 'warn', '段缺失：%s（将在迁移时回填）' % seg)
        elif isinstance(val, list):
            data_stats[seg] = len(val)
        else:
            data_stats[seg] = '类型异常'
            add('数据', 'fail', '段 %s 不是列表' % seg, type(val).__name__)
    for seg in dict_segments:
        val = data.get(seg)
        if val is None:
            add('数据', 'warn', '段缺失：%s' % seg)
        elif not isinstance(val, dict):
            add('数据', 'fail', '段 %s 不是对象' % seg, type(val).__name__)

    # 5. 本地路径有效性 -----------------------------------------------------------
    def check_local(kind, item, path_field='path'):
        raw = item.get(path_field, '')
        name = item.get('name') or os.path.basename(str(raw)) or '?'
        if _is_web(raw):
            return
        resolved = _resolve_local(raw, lay)
        ok = bool(resolved) and os.path.exists(resolved)
        if not ok:
            broken.append({'kind': kind, 'id': item.get('id', ''), 'name': name,
                           'raw': raw, 'resolved': resolved})
            add('路径', 'fail', '[%s] %s 路径失效' % (kind, name), raw or '（无路径）')

    for it in data.get('apps', []) or []:
        check_local('应用', it)
    for it in data.get('custom_software', []) or []:
        check_local('自定义软件', it)
    for it in data.get('docs', []) or []:
        check_local('文档', it)
    for it in data.get('folders', []) or []:
        check_local('文件夹', it)

    # 音乐曲目：file 为 music 目录下文件名
    for t in data.get('music_tracks', []) or []:
        fn = t.get('file')
        if not fn:
            continue
        fp = os.path.join(lay['music_dir'], fn)
        if not os.path.exists(fp):
            broken.append({'kind': '音乐', 'id': t.get('file', ''), 'name': t.get('title') or fn,
                           'raw': fn, 'resolved': fp})
            add('路径', 'fail', '[音乐] %s 文件缺失' % (t.get('title') or fn), fp)

    # 素材引用：壁纸 / 封面 / 头像 / 历史
    def check_asset(kind, url, name=''):
        if not url or _is_web(url):
            return
        local = _url_to_local(url, lay)
        if local is None:
            return
        if not os.path.exists(local):
            broken.append({'kind': kind, 'id': '', 'name': name or url, 'raw': url, 'resolved': local})
            add('素材', 'warn', '[%s] 素材缺失：%s' % (kind, name or url), local)

    for w in data.get('wallpapers', []) or []:
        check_asset('壁纸', w.get('url') or w.get('cover'), w.get('name', ''))
    prof = data.get('profile') or {}
    check_asset('头像', prof.get('avatar'), '当前头像')
    hist = data.get('asset_history') or {}
    for u in hist.get('avatar', []) or []:
        check_asset('头像历史', u)
    for u in hist.get('cover', []) or []:
        check_asset('封面历史', u)
    for it in data.get('apps', []) or []:
        check_asset('应用封面', it.get('cover'), it.get('name', ''))
    for it in data.get('custom_software', []) or []:
        check_asset('软件封面', it.get('cover'), it.get('name', ''))

    # 6. 素材目录体积 -------------------------------------------------------------
    asset_summary = {}
    for key in ('wallpaper_dir', 'avatar_dir', 'avatar_history_dir', 'cover_dir',
                'audio_dir', 'shot_dir', 'music_dir'):
        cnt, size = _stat_dir(lay[key])
        asset_summary[os.path.basename(lay[key])] = {'files': cnt, 'bytes': size}
    add('素材', 'ok', '素材目录扫描完成', json.dumps(asset_summary, ensure_ascii=False))

    # 7. 重定位上下文（仅信息） ---------------------------------------------------
    add('寻路', 'ok', '存在盘符：%s' % ', '.join(_existing_drives()) or '无')
    add('寻路', 'ok', '便携根：' + lay['app_root'])

    summary = {'ok': 0, 'warn': 0, 'fail': 0}
    for c in checks:
        summary[c['status']] = summary.get(c['status'], 0) + 1

    return {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'environment': {
            'python': platform.python_version(),
            'platform': platform.platform(),
            'frozen': root['frozen'],
            'app_root': lay['app_root'],
            'resource_dir': lay['resource_dir'],
        },
        'data_stats': data_stats,
        'asset_summary': asset_summary,
        'checks': checks,
        'broken': broken,
        'summary': summary,
    }


def format_text(report):
    """把报告渲染为人读纯文本。"""
    lines = []
    env = report['environment']
    lines.append('=' * 60)
    lines.append('七星启动器 · 诊断报告')
    lines.append('生成时间：%s' % report['generated_at'])
    lines.append('Python：%s ｜ 平台：%s ｜ 打包态：%s' % (env['python'], env['platform'], env['frozen']))
    lines.append('便携根：%s' % env['app_root'])
    lines.append('=' * 60)

    order = ['环境', '目录', '资源', '数据', '路径', '素材', '寻路']
    status_icon = {'ok': '✅', 'warn': '⚠️ ', 'fail': '❌'}
    for mod in order:
        items = [c for c in report['checks'] if c['module'] == mod]
        if not items:
            continue
        lines.append('')
        lines.append('【%s】' % mod)
        for c in items:
            lines.append('  %s %s%s' % (status_icon.get(c['status'], '·'), c['message'],
                                        ('  —— ' + c['detail']) if c['detail'] else ''))

    lines.append('')
    lines.append('-' * 60)
    ds = report.get('data_stats', {})
    lines.append('数据条目：' + ' · '.join('%s=%s' % (k, v) for k, v in ds.items()))
    bs = report.get('broken', [])
    lines.append('失效 / 缺失条目：%d' % len(bs))
    for b in bs:
        lines.append('  · [%s] %s  原始：%s' % (b['kind'], b['name'], b['raw'] or '（无）'))
    sm = report['summary']
    lines.append('-' * 60)
    lines.append('汇总：✅ %d ｜ ⚠️ %d ｜ ❌ %d' % (sm.get('ok', 0), sm.get('warn', 0), sm.get('fail', 0)))
    return '\n'.join(lines)


def write_report(report, out_dir=None):
    """落盘纯文本 + JSON 两份报告；返回 (txt_path, json_path)。"""
    app_root = (report.get('environment') or {}).get('app_root')
    if not out_dir:
        out_dir = os.path.join(app_root, 'data') if app_root else layout(detect_roots())['data_dir']
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    txt_path = os.path.join(out_dir, 'diag_report_%s.txt' % stamp)
    json_path = os.path.join(out_dir, 'diag_report_%s.json' % stamp)
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write(format_text(report))
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return txt_path, json_path


def _main():
    target = sys.argv[1] if len(sys.argv) > 1 else None
    root = detect_roots()
    if target:
        root['app_root'] = os.path.abspath(target)
    report = run_diagnostics(root=root)
    txt, js = write_report(report)
    print(format_text(report))
    print('')
    print('报告已写出：')
    print('  ' + txt)
    print('  ' + js)
    return 1 if report['summary'].get('fail', 0) else 0


if __name__ == '__main__':
    sys.exit(_main())
