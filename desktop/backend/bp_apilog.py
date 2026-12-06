# -*- coding: utf-8 -*-
"""API 用量日志域蓝图：读取最近 API 调用日志；`log_api_usage` 供翻译等链路回写。

日志文件路径经 paths，仅依赖标准库，不碰 data.json、不反向引用 app。
"""
import os
import json
from datetime import datetime

from flask import Blueprint, jsonify

from paths import API_LOG_FILE

apilog_bp = Blueprint('apilog', __name__)


def log_api_usage(source, text_len, success=True):
    logs = []
    if os.path.exists(API_LOG_FILE):
        try:
            with open(API_LOG_FILE, 'r', encoding='utf-8') as f: logs = json.load(f)
        except Exception: logs = []
    logs.insert(0, {"time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'), "source": source, "text_len": text_len, "success": success})
    logs = logs[:100]
    try:
        with open(API_LOG_FILE, 'w', encoding='utf-8') as f: json.dump(logs, f, ensure_ascii=False, indent=2)
    except Exception: pass


@apilog_bp.route('/api/api-logs')
def get_api_logs():
    logs = []
    if os.path.exists(API_LOG_FILE):
        try:
            with open(API_LOG_FILE, 'r', encoding='utf-8') as f: logs = json.load(f)
        except Exception: pass
    return jsonify(ok=True, logs=logs)
