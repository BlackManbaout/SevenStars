"""常驻的本机文件/文件夹选择器（单进程复用，避免每次冷启动）。
协议: stdin 每行一个 JSON 命令 {"mode":"files|dir","dir":"初始目录"}；stdout 每行一个 JSON 结果 {"paths":[...]}
"""
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog

MEDIA_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'mp4', 'webm',
             'mp3', 'wav', 'flac', 'm4a', 'ogg'}
EXT_TYPES = [('图片/视频', '*.png *.jpg *.jpeg *.gif *.webp *.bmp *.mp4 *.webm *.mp3 *.wav *.flac *.m4a *.ogg'),
             ('全部文件', '*.*')]

_cmds = queue.Queue()


def _emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes('-topmost', True)
    except Exception:
        pass

    def handle(cmd):
        init = cmd.get('dir') or ''
        if init and not os.path.isdir(init):
            init = ''
        paths = []
        try:
            if (cmd.get('mode') or 'files') == 'dir':
                p = filedialog.askdirectory(parent=root, initialdir=init or None,
                                           title='选择文件夹', mustexist=True)
                if p:
                    for fn in sorted(os.listdir(p)):
                        fp = os.path.join(p, fn)
                        if os.path.isfile(fp) and fn.rsplit('.', 1)[-1].lower() in MEDIA_EXT:
                            paths.append(fp)
            else:
                sel = filedialog.askopenfilenames(parent=root, initialdir=init or None,
                                                  title='选择文件（可按住 Ctrl 多选）', filetypes=EXT_TYPES)
                paths = [p for p in (sel or []) if os.path.isfile(p)]
        except Exception as e:
            _emit({'error': str(e)})
            return
        _emit({'paths': paths})

    def pump():
        try:
            while True:
                cmd = _cmds.get_nowait()
                if cmd.get('quit'):
                    root.destroy()
                    return
                handle(cmd)
        except queue.Empty:
            pass
        root.after(50, pump)

    def reader():
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                _cmds.put(json.loads(line))
            except Exception:
                pass
        _cmds.put({'quit': True})  # 父进程关闭 stdin 时自动退出，不留残影

    threading.Thread(target=reader, daemon=True).start()
    root.after(50, pump)
    _emit({'ready': True})
    root.mainloop()


if __name__ == '__main__':
    main()
