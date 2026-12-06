# -*- coding: utf-8 -*-
"""备份域蓝图：data.json + 上传素材子目录 + 音乐目录打包导出 / 还原导入。

仅依赖标准库 zipfile/shutil/tempfile/json/datetime 与 paths 目录常量；
还原前先在 backup 目录快照当前数据，路径穿越做规范化校验；不反向引用 app。
"""
import os
import json
import shutil
import zipfile
import tempfile
from datetime import datetime

from flask import Blueprint, request, jsonify, send_file

from paths import BACKUP_DIR, DATA_FILE, UPLOAD_DIR, MUSIC_DIR, BASE_DIR

backup_bp = Blueprint('backup', __name__)

# 随备份一并归档的上传素材子目录（头像/历史/封面/音频），音乐单独整目录打包
UPLOAD_BACKUP_SUBDIRS = ('avatar', 'avatar_history', 'cover', 'audio')


@backup_bp.route('/api/backup/export')
def api_backup_export():
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    zip_path = os.path.join(BACKUP_DIR, f'backup_{ts}.zip')
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
        if os.path.isfile(DATA_FILE):
            z.write(DATA_FILE, 'data/data.json')
        for sub in UPLOAD_BACKUP_SUBDIRS:
            base = os.path.join(UPLOAD_DIR, sub)
            if os.path.isdir(base):
                for root, _, fns in os.walk(base):
                    for fn in fns:
                        fp = os.path.join(root, fn)
                        rel = os.path.relpath(fp, BASE_DIR).replace('\\', '/')
                        z.write(fp, rel)
        if os.path.isdir(MUSIC_DIR):
            for root, _, fns in os.walk(MUSIC_DIR):
                for fn in fns:
                    fp = os.path.join(root, fn)
                    rel = os.path.relpath(fp, BASE_DIR).replace('\\', '/')
                    z.write(fp, rel)
    return send_file(zip_path, as_attachment=True, download_name=f'SevenStars_backup_{ts}.zip')


@backup_bp.route('/api/backup/import', methods=['POST'])
def api_backup_import():
    f = request.files.get('file')
    if not f: return jsonify(ok=False, message='没有收到备份文件')
    tmp = tempfile.mkdtemp(dir=BACKUP_DIR)
    try:
        with zipfile.ZipFile(f.stream) as z:
            for m in z.namelist():
                target = os.path.normpath(os.path.join(tmp, m))
                if not target.startswith(os.path.normpath(tmp)):
                    return jsonify(ok=False, message='备份包含非法路径')
            z.extractall(tmp)
        data_json = os.path.join(tmp, 'data', 'data.json')
        if not os.path.isfile(data_json):
            return jsonify(ok=False, message='备份包缺少 data/data.json')
        with open(data_json, 'r', encoding='utf-8') as fh:
            json.load(fh)
        snap = os.path.join(BACKUP_DIR, f'pre_import_{datetime.now().strftime("%Y%m%d_%H%M%S")}')
        os.makedirs(snap, exist_ok=True)
        if os.path.isfile(DATA_FILE):
            shutil.copy2(DATA_FILE, os.path.join(snap, 'data.json'))
        for sub in UPLOAD_BACKUP_SUBDIRS:
            base = os.path.join(UPLOAD_DIR, sub)
            if os.path.isdir(base):
                shutil.copytree(base, os.path.join(snap, f'uploads_{sub}'))
        if os.path.isdir(MUSIC_DIR):
            shutil.copytree(MUSIC_DIR, os.path.join(snap, 'music'))
        if os.path.isfile(data_json):
            shutil.copy2(data_json, DATA_FILE)
        for sub in UPLOAD_BACKUP_SUBDIRS:
            src = os.path.join(tmp, 'static', 'uploads', sub)
            if os.path.isdir(src):
                dst = os.path.join(UPLOAD_DIR, sub)
                if os.path.isdir(dst): shutil.rmtree(dst)
                shutil.copytree(src, dst)
        src_music = os.path.join(tmp, 'static', 'music')
        if os.path.isdir(src_music):
            if os.path.isdir(MUSIC_DIR): shutil.rmtree(MUSIC_DIR)
            shutil.copytree(src_music, MUSIC_DIR)
        return jsonify(ok=True, message='备份已还原')
    except zipfile.BadZipFile:
        return jsonify(ok=False, message='备份包不是有效的 zip 文件')
    except Exception as e:
        return jsonify(ok=False, message=f'还原失败：{e}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
