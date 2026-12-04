"""本机文件/文件夹选择器：由 Flask 以子进程方式调用，可指定初始目录。
用法: python pick_local.py <files|dir> <初始目录>
输出: 一行 JSON {"paths": [...]}
"""
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog

EXT_TYPES = [('图片/视频', '*.png *.jpg *.jpeg *.gif *.webp *.bmp *.mp4 *.webm *.mp3 *.wav *.flac *.m4a *.ogg'),
             ('全部文件', '*.*')]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'files'
    init = sys.argv[2] if len(sys.argv) > 2 else ''
    if init and not os.path.isdir(init):
        init = ''
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes('-topmost', True)
    except Exception:
        pass
    paths = []
    try:
        if mode == 'dir':
            p = filedialog.askdirectory(parent=root, initialdir=init or None, title='选择文件夹', mustexist=True)
            if p:
                for fn in sorted(os.listdir(p)):
                    fp = os.path.join(p, fn)
                    if os.path.isfile(fp) and fn.rsplit('.', 1)[-1].lower() in {
                            'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'mp4', 'webm', 'mp3', 'wav', 'flac', 'm4a', 'ogg'}:
                        paths.append(fp)
        else:
            sel = filedialog.askopenfilenames(parent=root, initialdir=init or None,
                                              title='选择文件（可 Ctrl 多选）', filetypes=EXT_TYPES)
            paths = [p for p in (sel or []) if os.path.isfile(p)]
    finally:
        try:
            root.destroy()
        except Exception:
            pass
    sys.stdout.write(json.dumps({'paths': paths}, ensure_ascii=True))
    sys.stdout.flush()


if __name__ == '__main__':
    main()
