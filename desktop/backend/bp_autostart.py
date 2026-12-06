# -*- coding: utf-8 -*-
"""开机自启域蓝图：读/写当前用户注册表 Run 项，指向主程序 exe。

注册表操作封装在域内辅助；主程序路径经 paths.APP_ROOT 判定打包/开发态；
设置回写经 datastore 门面，不反向引用 app。settings 批量同步段经 app re-export 复用 get/set。
"""
import os
import sys

from flask import Blueprint, request, jsonify

from paths import APP_ROOT
from datastore import load_data, save_data

autostart_bp = Blueprint('autostart', __name__)


def _shell_exe_path():
    """主程序 exe 路径（开机自启要拉起的对象）。打包态在便携根；开发态兜底后端目录。"""
    if getattr(sys, 'frozen', False):
        cand = os.path.join(APP_ROOT, '七星启动器.exe')
        if os.path.isfile(cand): return cand
    return sys.executable


def _autostart_reg():
    import winreg
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                          winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)


def autostart_get():
    """读当前开机自启状态：注册表存在且指向本主程序视为已开启。"""
    try:
        import winreg
        key = _autostart_reg()
        try:
            v, _ = winreg.QueryValueEx(key, 'SevenStarsLauncher')
            winreg.CloseKey(key)
            return bool(v) and os.path.normcase(str(v).strip('"')) == os.path.normcase(_shell_exe_path())
        except OSError:
            winreg.CloseKey(key)
            return False
    except Exception:
        return False


def autostart_set(on):
    import winreg
    exe = _shell_exe_path()
    key = _autostart_reg()
    try:
        if on:
            winreg.SetValueEx(key, 'SevenStarsLauncher', 0, winreg.REG_SZ, f'"{exe}"')
        else:
            try: winreg.DeleteValue(key, 'SevenStarsLauncher')
            except OSError: pass
    finally:
        winreg.CloseKey(key)
    return autostart_get()


@autostart_bp.route('/api/autostart', methods=['GET'])
def api_autostart_get():
    return jsonify(ok=True, enabled=autostart_get())


@autostart_bp.route('/api/autostart', methods=['POST'])
def api_autostart_set():
    body = request.get_json(silent=True) or {}
    on = bool(body.get('enabled'))
    ok = autostart_set(on)
    data = load_data(); data.setdefault('settings', {})['autostart'] = ok; save_data(data)
    return jsonify(ok=True, enabled=ok)
