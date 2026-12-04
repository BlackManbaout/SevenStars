# -*- coding: utf-8 -*-
"""从 shell/icon.png 生成多帧 Windows ico（内置白云七星缺省标）。

产出的 shell/icon.ico 同时供：
  - PyInstaller spec（后端 / picker）把图标嵌入 exe 资源段；
  - electron-builder 的 win.icon 把图标嵌入主程序 exe。

注意：exe 资源段图标只在打包/组装阶段写入一次；运行时更换的品牌图走外部 ico，
不会回写已生成的 exe。这里用 Pillow 标准 ICO 编码（PNG 压缩帧），兼容 Windows
资源管理器 / electron-builder / PyInstaller；第三方 dock 若只认 BMP 帧，可再按需补编码。
"""
import os

from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SRC = os.path.join(ROOT, 'shell', 'icon.png')
DST = os.path.join(ROOT, 'shell', 'icon.ico')
SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


if __name__ == '__main__':
    img = Image.open(SRC).convert('RGBA')
    img.save(DST, format='ICO', sizes=SIZES)
    print('ico saved', DST, img.size)
