# -*- coding: utf-8 -*-
"""Win32 原生壳窗口层级 / 鼠标穿透状态层（从 app.py 抽离）。

本模块只依赖 os / ctypes / time，不依赖 Flask 与数据层：
- 壳句柄 / 前台焦点 / 激活时间戳等可变状态封装在模块级；
- 穿透位、Z 序锚定（Progman 之上）、置顶/压底、可激活位、两个后台守护线程；
- app.py 导入对外函数，``/shell/*`` 路由与业务段按原名调用，行为保持不变。
"""
import os
import re
import json
import ctypes
import time
import threading
import subprocess
import tempfile

from paths import EXPLORER, APP_ROOT
from icon_extract import ensure_icon_ico

_SHELL_PID = None
_SHELL_HWND = None
_PREV_FG = None  # 抬层抢前台前记录的前台窗口，关闭面板后归还焦点用
_LAST_ACTIVATE_TS = 0.0  # 最近一次摘掉不可激活位的时间戳，看门狗据此豁免短暂键盘输入窗口
_user32 = None
if os.name == 'nt':
    try:
        _user32 = ctypes.windll.user32
        _user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        _user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        _user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        _user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        _user32.IsWindow.argtypes = [ctypes.c_void_p]
        _user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        _user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        _user32.GetForegroundWindow.restype = ctypes.c_void_p
        _user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        _user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
        _user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        _user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        _user32.GetCursorPos.argtypes = [ctypes.c_void_p]
    except Exception:
        _user32 = None


class _POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x20
# 不激活：点击/触碰窗口时不抢焦点、不被 Windows 提到前台（置底 overlay 关键，避免图标浮到其他窗口之上）
_WS_EX_NOACTIVATE = 0x08000000
# 工具窗：不进任务栏/Alt-Tab，按低层工具窗参与 Z 序排序，点击不易被顶到普通层前部
_WS_EX_TOOLWINDOW = 0x00000080
# 应用窗：需移除，避免被当作普通主窗抬到前台
_WS_EX_APPWINDOW = 0x00040000
# 置顶集合：面板/唤起置顶态标识，看门狗据此豁免，不打断驻留面板
_WS_EX_TOPMOST = 0x00000008
# Z 序置底：HWND_BOTTOM 压到普通窗口层最下方，不遮挡其他应用
_HWND_BOTTOM = 1
_HWND_TOP = 0
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOACTIVATE = 0x0010
_SWP_NOSENDCHANGING = 0x0400


def register_shell(pid):
    """壳进程注册：记录壳 PID 并清掉旧句柄缓存；返回解析后的 PID。"""
    global _SHELL_PID, _SHELL_HWND
    try:
        if pid:
            _SHELL_PID = int(pid)
    except Exception:
        pass
    _SHELL_HWND = None  # 进程/窗口可能重建，清掉旧句柄缓存
    return _SHELL_PID


def get_shell_pid():
    """返回当前壳 PID：优先取壳启动后 /shell/register 上报的最新值，其次回退启动环境变量。"""
    if _SHELL_PID:
        return _SHELL_PID
    pid_env = os.environ.get('SEVEN_STARS_SHELL_PID', '').strip()
    return int(pid_env) if pid_env.isdigit() else None


def pid_alive(pid):
    """按 PID 判断进程是否仍在运行；探测异常时保守视为存活，避免误杀后端。"""
    if not pid:
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not hproc:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(hproc, ctypes.byref(exit_code)):
                return True  # 查询失败保守存活
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(hproc)
    except Exception:
        return True


def _find_shell_hwnd():
    global _SHELL_HWND
    if not _user32:
        return None
    # 复用缓存句柄；已销毁/隐藏再重新枚举，避免每次切穿透都全量遍历顶层窗口
    if _SHELL_HWND:
        try:
            if _user32.IsWindow(_SHELL_HWND) and _user32.IsWindowVisible(_SHELL_HWND):
                return _SHELL_HWND
        except Exception:
            pass
        _SHELL_HWND = None
    pid_env = os.environ.get('SEVEN_STARS_SHELL_PID', '').strip()
    target_pid = _SHELL_PID or (int(pid_env) if pid_env.isdigit() else None)
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            pid = ctypes.c_ulong(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            length = _user32.GetWindowTextLengthW(hwnd)
            title = ''
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value
            # 独立壁纸窗标题前缀“七星壁纸”，壳窗定位必须排除，否则同 PID 下会误取壁纸窗
            if '七星壁纸' in title:
                return True
            if target_pid and pid.value == target_pid:
                found.append(hwnd)
                return True
            if title and any(k in title for k in ('七星', '启动器', 'PS5')):
                found.append(hwnd)
        except Exception:
            pass
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if found:
        _SHELL_HWND = found[0]
        return _SHELL_HWND
    return None


def _ensure_overlay_exstyle(hwnd):
    """常驻固化 overlay 扩展样式：不可激活 + 工具窗，移除应用窗归属。
    TRANSPARENT 穿透位由 _apply_pointer_through 单独翻转，这里不碰；
    点控件需键盘时 _apply_activate/_apply_top 临时摘 NOACTIVATE，TOOLWINDOW 保持不动。"""
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    style = (style | _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    return style


def _apply_pointer_through(ignore):
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    # 穿透位随命中测试翻转；不可激活位只在穿透态补置（穿透=不可交互，不应被点击抬到普通层前部），
    # 可交互态不碰 NOACTIVATE，仍由 bottom/activate 端点统一管理，避免打断键盘消息路由。
    _ensure_overlay_exstyle(hwnd)
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)
    if ignore:
        style |= _WS_EX_TRANSPARENT | _WS_EX_NOACTIVATE
    else:
        style &= ~_WS_EX_TRANSPARENT
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    return True, style


# 底部任务栏热区高度（与前端 TASKBAR_HOTZONE 对齐）：原生兜底据此强制穿透底部条带
_TASKBAR_HOTZONE = 48
_hotzone_forced = False  # 兜底当前是否正把壳强制在穿透态（离开条带时据此撤销）


def _hotzone_passthrough_guard():
    """原生光标兜底：内嵌网页 iframe 的鼠标事件不冒泡到壳页面，前端命中测试在网页覆盖的
    底部条带收不到移动/按下消息，会停在不穿透态，点不到任务栏。这里高频读光标屏幕坐标，
    进入底部任务栏条带即强制壳窗穿透；离开条带仅撤销本兜底加的强制位，把穿透状态交回前端。"""
    time.sleep(2.0)
    global _hotzone_forced
    while True:
        try:
            time.sleep(0.15)
            if not _user32:
                continue
            hwnd = _find_shell_hwnd()
            if not hwnd or not _user32.IsWindowVisible(hwnd):
                if _hotzone_forced:
                    _hotzone_forced = False
                continue
            pt = _POINT()
            if not _user32.GetCursorPos(ctypes.byref(pt)):
                continue
            screen_h = int(_user32.GetSystemMetrics(1))  # SM_CYSCREEN 主屏高
            if screen_h <= 0:
                continue
            in_zone = pt.y >= screen_h - _TASKBAR_HOTZONE
            if in_zone:
                if not _hotzone_forced:
                    _apply_pointer_through(True)
                    _hotzone_forced = True
            elif _hotzone_forced:
                _apply_pointer_through(False)
                _hotzone_forced = False
        except Exception:
            pass


def _enum_top_zorder():
    """按 Z 序自顶向下枚举可见顶层窗口句柄列表。"""
    order = []
    if not _user32:
        return order
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        if _user32.IsWindowVisible(hwnd):
            order.append(hwnd)
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return order


def _place_above_progman(hwnd):
    """把壳窗 Z 序钉在 Progman 正上方一位（壁纸带/图标之上、普通应用之下）。

    对齐 DeskX / ws-desktop 挂件做法：保持顶层窗口、不 SetParent 进桌面树
    （Chromium 透明窗挂入 Progman/WorkerW 会切断 DComp 呈现，画面冻结且无法恢复），
    仅把层级锚定在桌面带之上，避免点空白/失焦后壳窗被 Windows 带到普通层前部，
    被壁纸引擎误判为覆盖应用而暂停外部壁纸。找不到 Progman 时回退绝对压底。
    """
    if not _user32:
        return False, 'no-user32'
    order = _enum_top_zorder()
    progman_idx = -1
    for i, h in enumerate(order):
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(h, cls, 64)
        if cls.value == 'Progman':
            progman_idx = i
            break
    flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOSENDCHANGING
    if progman_idx < 0:
        _user32.SetWindowPos(hwnd, _HWND_BOTTOM, 0, 0, 0, 0, flags)
        return True, 'bottom-fallback'
    anchor = order[progman_idx - 1] if progman_idx > 0 else _HWND_BOTTOM
    _user32.SetWindowPos(hwnd, anchor, 0, 0, 0, 0, flags)
    return True, 'above-progman'


def _apply_bottom(restore_fg=False):
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    # 压底前固化常驻 overlay 样式（不可激活 + 工具窗），避免被点击后抬到普通层最前
    _ensure_overlay_exstyle(hwnd)
    # 关键：先 HWND_NOTOPMOST 解除 TOPMOST 置顶位。仅传 HWND_BOTTOM 不会清除 WS_EX_TOPMOST，
    # 窗口会留在置顶集合底部，仍盖在普通层 Dock 之上（表现为关面板后壳“卡在上层”）。
    _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
                          _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_NOSENDCHANGING)
    # 层级锚定到 Progman 正上方一位，替代裸 HWND_BOTTOM（后者可能落到桌面带之下被壁纸遮住，
    # 或排序漂移到普通层前部）。
    ok, info = _place_above_progman(hwnd)
    # 仅面板关闭路径归还前台焦点；启动压底/失焦防抖不还，避免打断用户正在操作的其他窗口。
    if restore_fg:
        _restore_foreground()
    return ok, info


def _force_foreground(hwnd):
    """附加到前台线程输入队列，绕过 SetForegroundWindow 的前台锁，把壳真正提到前台并给焦点。
    仅用于快捷键唤起 / 打开面板这类用户主动要把壳拉到前台的路径；普通点击不调用。"""
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        my_tid = k.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != my_tid:
            attached = bool(u.AttachThreadInput(fg_tid, my_tid, True))
        try:
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            u.SetFocus(hwnd)
        finally:
            if attached:
                u.AttachThreadInput(fg_tid, my_tid, False)
        return True
    except Exception:
        return False


def _apply_top():
    # 弹窗/面板/快捷键唤起时强抬：去掉不可激活位、TOPMOST 置顶，并真正抢到前台焦点。
    # 此路径由用户主动唤起/打开面板触发，允许打断当前前台；关闭弹窗后由 _apply_bottom 解除置顶、回到底层。
    global _PREV_FG, _LAST_ACTIVATE_TS
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    # 记录抢前台前的前台窗口（排除自身），供关闭面板时归还焦点，避免壳句柄残留为前台。
    fg = _user32.GetForegroundWindow()
    _PREV_FG = None if (not fg or fg == hwnd) else fg
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0) & ~_WS_EX_NOACTIVATE
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    _LAST_ACTIVATE_TS = time.time()
    _user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0,
                          _SWP_NOMOVE | _SWP_NOSIZE)
    _force_foreground(hwnd)
    return True, 'top'


def _find_desktop_hwnd():
    if not _user32:
        return None
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lp):
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in ('Progman', 'WorkerW', 'SHELLDLL_DefView'):
            found.append(hwnd)
        return True

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found[0] if found else None


def _restore_foreground():
    """面板关闭回到底层后，把前台焦点还给抬层前的窗口；原窗口失效则激活桌面层。
    否则壳窗口句柄残留为前台，壁纸引擎会持续判定“前台有应用”而暂停外部壁纸。"""
    global _PREV_FG
    if not _user32:
        return False, 'no-user32'
    try:
        u = _user32
        k = ctypes.windll.kernel32
        target = _PREV_FG
        if not (target and u.IsWindow(target) and u.IsWindowVisible(target)):
            target = _find_desktop_hwnd()
        if not target:
            return False, 'no-target'
        fg = u.GetForegroundWindow()
        fg_tid = u.GetWindowThreadProcessId(fg, None) if fg else 0
        my_tid = k.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != my_tid:
            attached = bool(u.AttachThreadInput(fg_tid, my_tid, True))
        try:
            u.BringWindowToTop(target)
            u.SetForegroundWindow(target)
        finally:
            if attached:
                u.AttachThreadInput(fg_tid, my_tid, False)
        _PREV_FG = None
        return True, 'restored'
    except Exception:
        return False, 'err'


def _fg_allows_focus():
    """前台焦点门控：仅当当前前台是本壳、桌面层(Progman/WorkerW/DefView)或无前台时，
    才允许壳抢键盘焦点；普通应用占用前台时不打断、不抢焦点（转发让位，避免双键）。"""
    if not _user32:
        return True
    try:
        fg = _user32.GetForegroundWindow()
        if not fg:
            return True
        pid = ctypes.c_ulong(0)
        _user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if _SHELL_PID and pid.value == _SHELL_PID:
            return True
        cls = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(fg, cls, 64)
        if cls.value in ('Progman', 'WorkerW', 'SHELLDLL_DefView'):
            return True
        return False
    except Exception:
        return True


def _apply_activate():
    # 用户点击壳内控件：仅解除不可激活位以便后续可接收键盘消息。
    # 不 SetForegroundWindow、不前移 Z 序——点击抬层会把壳从底层带到普通层前部，盖住下层 Dock，
    # 并触发 DWM 重排。层级保持压底；只有打开面板/唤起才由 _apply_top 走 TOPMOST。
    global _LAST_ACTIVATE_TS
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0) & ~_WS_EX_NOACTIVATE
    _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, ctypes.c_void_p(style & 0xFFFFFFFFFFFFFFFF))
    _LAST_ACTIVATE_TS = time.time()
    return True, 'activate-passive'


def _apply_deactivate():
    # release-focus 对应（对齐 DeskX release-focus / rePin）：把壳窗恢复为不可激活并重新锚定层级。
    # 不前移 Z 序、不抢前台、不归还前台——仅补回 NOACTIVATE 与底层锚定，避免壳残留可激活态被
    # Windows 提前台，进而被壁纸引擎误判“其他应用成焦点”而暂停外部壁纸。
    if not _user32:
        return False, 'no-user32'
    hwnd = _find_shell_hwnd()
    if not hwnd:
        return False, 'no-window'
    _ensure_overlay_exstyle(hwnd)
    ok, info = _place_above_progman(hwnd)
    return ok, info


def _overlay_watchdog():
    # 原生兜底看门狗：不依赖 Electron blur/focus 事件，周期复检壳窗不可激活位。
    # 豁免：面板/唤起置顶态（TOPMOST）、刚摘位的短暂键盘输入窗口（1.5s）、壳自身正持有前台焦点。
    # 其余若 exstyle 缺 NOACTIVATE，则补回不可激活位并重新锚定到底层（rePin）。
    time.sleep(2.0)
    while True:
        try:
            time.sleep(3.0)
            if not _user32:
                continue
            hwnd = _find_shell_hwnd()
            if not hwnd or not _user32.IsWindowVisible(hwnd):
                continue
            style = int(_user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE) or 0)

            # 前台归属判定：壳自身（同 PID，含拉起的独立网页子窗）、桌面层(Progman/WorkerW/DefView)
            # 都不算外部应用；其余为普通外部窗口。
            fg = _user32.GetForegroundWindow()
            fg_pid = ctypes.c_ulong(0)
            if fg:
                _user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid))
            fg_is_shell = (fg == hwnd) or bool(_SHELL_PID and fg_pid.value == _SHELL_PID)
            fg_cls = ''
            if fg:
                _buf = ctypes.create_unicode_buffer(64)
                _user32.GetClassNameW(fg, _buf, 64)
                fg_cls = _buf.value
            fg_is_desktop = (not fg) or fg_cls in ('Progman', 'WorkerW', 'SHELLDLL_DefView')

            # 外部普通应用被切到前台时：即便网页面板/弹窗仍驻留（panelHeld），也解除壳的 TOPMOST
            # 并锚回桌面之上、普通应用之下，避免置顶壳一直盖住外部窗口；点回壳再由 top 链路抬回。
            # 刚唤起 1.5s 内豁免，避开唤起瞬间前台竞争；不归还前台焦点，不打断用户正在操作的外部窗。
            if not fg_is_shell and not fg_is_desktop:
                if (style & _WS_EX_TOPMOST) and time.time() - _LAST_ACTIVATE_TS >= 1.5:
                    _apply_bottom(restore_fg=False)
                continue

            if style & _WS_EX_TOPMOST:
                continue
            if style & _WS_EX_NOACTIVATE:
                continue
            if time.time() - _LAST_ACTIVATE_TS < 1.5:
                continue
            if fg == hwnd:
                continue
            _ensure_overlay_exstyle(hwnd)
            _place_above_progman(hwnd)
        except Exception:
            pass


def _spawn_watch(path, work_dir, script=False):
    """拉起进程并短暂观察是否早期崩溃/提权被拒，返回 (ok, message)。"""
    try:
        if script:
            p = subprocess.Popen(['cmd', '/c', path], cwd=work_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)
        else:
            p = subprocess.Popen([path], cwd=work_dir)
    except OSError as e:
        # WinError 740：程序清单要求管理员提升。Popen 无法直接提权，
        # 回退 ShellExecute（os.startfile）由系统弹出 UAC 授权框。
        if getattr(e, 'winerror', None) == 740 and not script:
            try:
                os.startfile(path)
                return True, '已启动，如弹出 UAC 请确认授权'
            except Exception as e2:
                return False, f'启动失败：{e2}'
        return False, f'启动失败：{e}'
    try:
        rc = p.wait(timeout=1.5)
        if rc != 0:
            return False, f'程序已退出（退出码 {rc}），可能需要管理员权限或缺少运行环境'
    except subprocess.TimeoutExpired:
        pass
    return True, '已启动'


def _explorer_open(path):
    """在资源管理器中打开指定目录。"""
    subprocess.Popen([EXPLORER, path])


def _focus_process(exe_path):
    """按可执行文件路径匹配已运行进程，并把其可见窗口前置到前台。"""
    try:
        target = os.path.normpath(exe_path).casefold()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        SW_RESTORE = 9
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum(hwnd, lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return True
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not hproc:
                return True
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = ctypes.c_ulong(1024)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    img = os.path.normpath(buf.value).casefold()
                    if img == target and user32.IsWindowVisible(hwnd):
                        found.append(hwnd)
            finally:
                kernel32.CloseHandle(hproc)
            return True

        user32.EnumWindows(_enum, 0)
        if not found:
            return False, '未检测到该程序的前台窗口'
        hwnd = found[0]
        SW_RESTORE = 9
        # 附加到前台线程输入队列，绕过 SetForegroundWindow 的前台锁限制
        fg = user32.GetForegroundWindow()
        fg_thread = user32.GetWindowThreadProcessId(fg, None)
        my_thread = kernel32.GetCurrentThreadId()
        attached = False
        if fg_thread:
            attached = bool(user32.AttachThreadInput(fg_thread, my_thread, True))
        try:
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(fg_thread, my_thread, False)
        return True, '已切回该程序窗口'
    except Exception as e:
        return False, f'聚焦失败：{e}'


def _is_process_alive(exe_path):
    """按可执行文件路径判断是否仍有可见窗口在运行（只检测，不前置）。"""
    try:
        target = os.path.normpath(exe_path).casefold()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum(hwnd, lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == 0:
                return True
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not hproc:
                return True
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = ctypes.c_ulong(1024)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    img = os.path.normpath(buf.value).casefold()
                    if img == target and user32.IsWindowVisible(hwnd):
                        found.append(hwnd)
            finally:
                kernel32.CloseHandle(hproc)
            return True

        user32.EnumWindows(_enum, 0)
        return len(found) > 0
    except Exception:
        return False


def _list_explorer_handles():
    """枚举当前所有可见资源管理器顶层窗口句柄。"""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hs = set()
        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, lp):
            if not user32.IsWindowVisible(hwnd): return True
            cls = ctypes.create_unicode_buffer(256); user32.GetClassNameW(hwnd, cls, 256)
            if cls.value == 'CabinetWClass': hs.add(int(hwnd))
            return True
        user32.EnumWindows(EnumProc(_cb), 0)
        return hs
    except Exception:
        return set()


def _center_explorer(target, before, delay=0.25):
    """打开资源管理器后，把窗口还原、居中并前置（尽力而为，失败不影响主流程）。"""
    try:
        import ctypes, time, traceback
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        def _all_cabinet():
            res = {}
            EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
            def _cb(hwnd, lp):
                if not user32.IsWindowVisible(hwnd): return True
                cls = ctypes.create_unicode_buffer(256); user32.GetClassNameW(hwnd, cls, 256)
                if cls.value != 'CabinetWClass': return True
                buf = ctypes.create_unicode_buffer(512); user32.GetWindowTextW(hwnd, buf, 512)
                res[int(hwnd)] = buf.value
                return True
            user32.EnumWindows(EnumProc(_cb), 0)
            return res

        time.sleep(delay)
        tail = target.rstrip('\\/')
        keys = [k for k in (os.path.basename(tail), os.path.basename(os.path.dirname(tail))) if k]

        # 1) 优先定位本次新增的资源管理器窗口
        new_hwnd = None
        for _ in range(12):
            now = _all_cabinet()
            diff = [h for h in now if h not in before]
            if diff:
                new_hwnd = diff[0]; break
            time.sleep(0.08)
        # 2) 回退：按标题关键字匹配（复用旧窗口）
        if not new_hwnd:
            now = _all_cabinet()
            for h, title in now.items():
                if any(k and k in title for k in keys):
                    new_hwnd = h; break
        # 3) 兜底：取当前可见的资源管理器窗口，避免窗口被漏掉
        if not new_hwnd:
            now = _all_cabinet()
            if now: new_hwnd = list(now)[-1]
        if not new_hwnd:
            print(f"[center] no explorer window: {target}", flush=True); return

        hwnd = new_hwnd
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.1)
        SW = user32.GetSystemMetrics(0); SH = user32.GetSystemMetrics(1)
        W = min(1000, SW - 80); H = min(700, SH - 80)
        x, y = max(0, (SW - W) // 2), max(0, (SH - H) // 2)
        SWP_FRAMECHANGED = 0x0020; SWP_NOZORDER = 0x0004; SWP_NOACTIVATE = 0x0010
        # 居中：一次移动 + 一次位置确认，不反复拉扯
        user32.MoveWindow(hwnd, x, y, W, H, True)
        user32.SetWindowPos(hwnd, 0, x, y, W, H, SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE)
        # 前置：Alt 解锁后台抢焦点，再附加前台线程队列提到最前
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 0x0002, 0)
        user32.ShowWindow(hwnd, 5)  # SW_SHOW
        fore = user32.GetForegroundWindow()
        fore_tid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(fore, ctypes.byref(fore_tid))
        cur_tid = kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(cur_tid, fore_tid, True)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(cur_tid, fore_tid, False)
        rc = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(rc))
        print(f"[center] hwnd={hwnd} final=({rc.left},{rc.top},{rc.right},{rc.bottom}) target=({x},{y},{W},{H})", flush=True)
    except Exception:
        traceback.print_exc()


def _center_explorer_async(target, before):
    threading.Thread(target=_center_explorer, args=(target, before), daemon=True).start()


def _explorer_select(target):
    """在资源管理器中打开 target 所在目录并选中该文件（参数列表直传，避免 shell 中文/空格解析失效）。"""
    subprocess.Popen([EXPLORER, '/select,', target])


# ===== 快捷方式图标刷新 / Nexus dock 图标同步（注册表 + PowerShell + 子进程） =====

def _shortcut_dirs():
    """需要同步图标的快捷方式位置：桌面（含子目录）、任务栏固定、开始菜单、最近使用。"""
    up = os.environ.get('USERPROFILE', '')
    pub = os.environ.get('PUBLIC', '')
    appdata = os.environ.get('APPDATA', '')
    dirs = [
        os.path.join(up, 'Desktop'),
        os.path.join(pub, 'Desktop'),
        os.path.join(appdata, 'Microsoft', 'Internet Explorer', 'Quick Launch', 'User Pinned', 'TaskBar'),
        os.path.join(appdata, 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        os.path.join(os.environ.get('ProgramData', ''), 'Microsoft', 'Windows', 'Start Menu', 'Programs'),
        os.path.join(appdata, 'Microsoft', 'Windows', 'Recent'),
    ]
    return [d for d in dirs if d and os.path.isdir(d)]


def _resolve_exe_icon():
    """回退用的 exe 内嵌图标：优先主程序 exe，其次内嵌后端 exe。"""
    for cand in (os.path.join(APP_ROOT, '七星启动器.exe'),
                 os.path.join(APP_ROOT, 'resources', 'core', 'SevenStarsBackend.exe')):
        if os.path.isfile(cand):
            return cand
    return os.path.join(APP_ROOT, '七星启动器.exe')


def _resolve_main_exe():
    """桌面主程序快捷方式应指向的主程序 exe（打包态便携根下）。"""
    return os.path.join(APP_ROOT, '七星启动器.exe')


def _resolve_web_cmd():
    """网页版快捷方式应指向的启动脚本（打包态便携根下）。"""
    return os.path.join(APP_ROOT, '网页版.cmd')


def _refresh_shortcut_icons():
    """把桌面 / 任务栏固定 / 开始菜单 / 最近项里指向本启动器的 .lnk 图标指向当前 ico；
    无 ico 时回退 exe 内嵌图标。顺带校正迁移后失效的目标路径与工作目录；只改快捷方式，
    不动 exe。返回 (ok, message)。"""
    try:
        ico = ensure_icon_ico()
        exe = _resolve_exe_icon()
        main_exe = _resolve_main_exe()
        web_cmd = _resolve_web_cmd()
        icon_loc = f'{ico},0' if ico and os.path.isfile(ico) else f'{exe},0'
        dirs = _shortcut_dirs()
        if not dirs:
            return False, '未找到可刷新的快捷方式目录'
        # 路径/图标位置走临时 JSON 传入，避免中文与空格拼进命令行
        tmp = tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'root': APP_ROOT, 'exe': main_exe, 'cmd': web_cmd, 'icon': icon_loc, 'dirs': dirs},
                  tmp, ensure_ascii=False)
        tmp.close()
        tmp_q = tmp.name.replace("'", "''")
        ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "$j = Get-Content -Raw -Encoding UTF8 '" + tmp_q + "' | ConvertFrom-Json; "
              "$w = New-Object -ComObject WScript.Shell; $ok=0; $fail=@(); "
              "$root=$j.root.TrimEnd('\\').ToLower(); "
              "Add-Type -Name SS -Namespace Win32 -MemberDefinition '[DllImport(\"shell32.dll\")] public static extern void SHChangeNotify(int e, int f, IntPtr a, IntPtr b);'; "
              "foreach($d in $j.dirs){ if(-not (Test-Path $d)){continue}; "
              "Get-ChildItem -Path $d -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object { "
              "try{ $sc=$w.CreateShortcut($_.FullName); $t=($sc.TargetPath -replace '/','\\').TrimEnd('\\'); "
              "$belongs = ($t -and $t.ToLower().StartsWith($root)) -or ($_.Name -match '七星'); "
              "if($belongs){ "
              "$want = if($_.Name -match '网页版'){ $j.cmd } else { $j.exe }; "
              "$oldOk = $t -and (Test-Path $t) -and $t.ToLower().StartsWith($root); "
              "if(-not $oldOk){ $sc.TargetPath=$want; $sc.WorkingDirectory=$j.root }; "
              "$sc.IconLocation=$j.icon; $sc.Save(); $ok++ } } "
              "catch{ $fail += $_.FullName } } }; "
              "try{ [Win32.SS]::SHChangeNotify(0x08000000,0,[IntPtr]::Zero,[IntPtr]::Zero) }catch{}; "
              "([pscustomobject]@{ ok=$ok; fail=$fail }) | ConvertTo-Json -Compress")
        ps_exe = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'),
                              'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
        if not os.path.isfile(ps_exe):
            ps_exe = 'powershell'
        r = subprocess.run([ps_exe, '-NoProfile', '-Command', ps], capture_output=True,
                           timeout=30, creationflags=0x08000000)
        try:
            os.remove(tmp.name)
        except OSError:
            pass
        out = (r.stdout or b'').decode('utf-8', errors='replace').strip()
        if r.returncode != 0:
            return False, '刷新脚本失败：' + ((r.stderr or b'').decode('utf-8', errors='replace')[:200])
        return True, out
    except Exception as e:
        return False, str(e)


_NEXUS_REG_SUB = r'Software\WinSTEP2000\NeXuS\Docks'


def _nexus_exe_path():
    """定位 Nexus.exe：注册表自启项优先，其次常见安装目录。返回路径或 None。"""
    try:
        import winreg
        run = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                              r'Software\Microsoft\Windows\CurrentVersion\Run')
        try:
            v, _ = winreg.QueryValueEx(run, 'Nexus')
            winreg.CloseKey(run)
            exe = (v or '').strip().split(' ')[0].strip('"')
            if exe and os.path.isfile(exe):
                return exe
        except OSError:
            winreg.CloseKey(run)
    except OSError:
        pass
    for cand in (os.path.join(APP_ROOT, '..', 'Winstep', 'Nexus.exe'),
                 r'C:\Program Files\Winstep\Nexus.exe',
                 r'C:\Program Files (x86)\Winstep\Nexus.exe'):
        if cand and os.path.isfile(cand):
            return cand
    return None


def _nexus_installed():
    """检测本机是否安装 Winstep Nexus：注册表 dock 配置项、安装目录任一命中即视为已装。"""
    try:
        import winreg
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NEXUS_REG_SUB).Close()
        return True
    except OSError:
        pass
    return _nexus_exe_path() is not None


def _powershell_exe():
    ps_exe = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'),
                          'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    return ps_exe if os.path.isfile(ps_exe) else 'powershell'


def _nexus_running():
    try:
        r = subprocess.run([_powershell_exe(), '-NoProfile', '-Command',
                            "(Get-Process Nexus -ErrorAction SilentlyContinue | Measure-Object).Count"],
                           capture_output=True, timeout=10, creationflags=0x08000000)
        return int((r.stdout or b'').decode('utf-8', errors='replace').strip() or '0') > 0
    except Exception:
        return False


def _restart_nexus():
    """重启正在运行的 Nexus，使其重读注册表并重解析 dock 图标；未在运行则不主动拉起。返回 (ok, message)。"""
    exe = _nexus_exe_path()
    if not exe:
        return False, '未找到 Nexus.exe'
    if not _nexus_running():
        return True, 'Nexus 未在运行，无需重启'
    try:
        subprocess.run([_powershell_exe(), '-NoProfile', '-Command',
                        "Get-Process Nexus -ErrorAction SilentlyContinue | Stop-Process -Force; "
                        "Start-Sleep -Milliseconds 500"],
                       capture_output=True, timeout=15, creationflags=0x08000000)
        subprocess.Popen([exe, 'autostart'], cwd=os.path.dirname(exe),
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return True, 'Nexus dock 已重启重载'
    except Exception as e:
        return False, f'重启 Nexus 失败：{e}'


def _sync_nexus_dock_icon():
    """若已安装 Nexus，把七星启动器当前图标同步到 Nexus dock 上的七星条目；未安装则不触发。返回 (ok, message)。"""
    if not _nexus_installed():
        return False, '未安装 Nexus，跳过图标同步'
    ico = ensure_icon_ico()
    exe = os.path.join(APP_ROOT, '七星启动器.exe')
    # 独立 .ico 文件按路径直接加载，不能带 ',0' 索引后缀（Nexus 会把后缀当成文件名一部分而解析失败）；
    # 只有回退到 exe 内嵌图标时才用 'exe,0' 取索引 0。
    if ico and os.path.isfile(ico):
        icon_loc = ico
    elif os.path.isfile(exe):
        icon_loc = f'{exe},0'
    else:
        icon_loc = ''
    if not icon_loc:
        return False, '无可用七星图标'
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NEXUS_REG_SUB, 0,
                           winreg.KEY_READ | winreg.KEY_SET_VALUE)
        # 枚举所有条目值，按前缀( dock 编号 )+序号归组
        entries = {}
        i = 0
        while True:
            try:
                name, value, _ = winreg.EnumValue(k, i)
            except OSError:
                break
            i += 1
            m = re.match(r'^(\d+)(Label|Path|IconPath|StartPath)(\d+)$', name)
            if not m:
                continue
            prefix, field, idx = m.group(1), m.group(2), int(m.group(3))
            bucket = entries.setdefault((prefix, idx), {})
            bucket[field] = str(value or '')
        synced = 0
        for (prefix, idx), e in entries.items():
            label = e.get('Label', '')
            path = e.get('Path', '')
            start = e.get('StartPath', '')
            is_qixing = ('七星' in label) or ('Seven Stars' in path) or ('Seven Stars' in start) or ('七星' in path)
            if not is_qixing:
                continue
            winreg.SetValueEx(k, f'{prefix}IconPath{idx}', 0, winreg.REG_SZ, icon_loc)
            synced += 1
        winreg.CloseKey(k)
        if not synced:
            return False, 'Nexus dock 未找到七星条目'
        ok, msg = _restart_nexus()
        return True, f'已同步 Nexus dock 上 {synced} 个七星条目图标；{msg}'
    except OSError as e:
        return False, f'Nexus 图标同步失败：{e}'
