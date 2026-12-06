# -*- coding: utf-8 -*-
"""更新检查域蓝图：拉取远端更新清单，比对版本号判断是否有新版本。

版本号与清单地址为域内配置；版本比对经 core_utils，不反向引用 app。
"""
import os
import json
import ssl
import urllib.request

from flask import Blueprint, jsonify

from core_utils import _is_newer

update_bp = Blueprint('update', __name__)

VERSION = "1.0.5"
UPDATE_MANIFEST_URL = os.environ.get('SEVEN_STARS_UPDATE_URL', '').strip()


@update_bp.route('/api/update/check', methods=['GET', 'POST'])
def api_update_check():
    if not UPDATE_MANIFEST_URL:
        return jsonify(ok=True, update=False, configured=False, version=VERSION,
                       message='未配置更新地址')
    try:
        req = urllib.request.Request(UPDATE_MANIFEST_URL, headers={'User-Agent': 'SevenStars/' + VERSION})
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
            manifest = json.loads(resp.read().decode('utf-8', errors='replace'))
        remote = str(manifest.get('version') or '').strip()
        if not remote:
            return jsonify(ok=True, update=False, configured=True, version=VERSION,
                           message='更新清单缺少版本号')
        return jsonify(ok=True, update=_is_newer(remote, VERSION), configured=True,
                       version=VERSION, remote_version=remote,
                       url=manifest.get('url', ''), notes=manifest.get('notes', ''))
    except Exception as e:
        return jsonify(ok=False, update=False, configured=True, version=VERSION,
                       message='检查更新失败：' + str(e))
