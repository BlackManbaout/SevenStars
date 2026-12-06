# -*- coding: utf-8 -*-
"""静态素材托管域蓝图：uploads / music / ico 三类本地文件按安全拼接落盘后 send_file。

仅依赖 paths 目录常量、assets 安全拼接与 Flask send_file，不接触 data dict、不反向引用 app。
"""
import os

from flask import Blueprint, send_file

from assets import _safe_join
from paths import UPLOAD_DIR, MUSIC_DIR, ICON_DIR

static_bp = Blueprint('static', __name__)


@static_bp.route('/static/uploads/<path:f>')
def _serve_upload(f):
    fp = _safe_join(UPLOAD_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)


@static_bp.route('/static/music/<path:f>')
def _serve_music(f):
    fp = _safe_join(MUSIC_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)


@static_bp.route('/static/ico/<path:f>')
def _serve_icon(f):
    fp = _safe_join(ICON_DIR, f)
    if not fp or not os.path.isfile(fp):
        return ('', 404)
    return send_file(fp, max_age=3600)
