# 一次性：把现有 icon.png 套圆形遮罩并重生多尺寸 icon.ico（四角透明）。
import os
from PIL import Image, ImageDraw

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'static', 'ico')
png = os.path.join(BASE, 'icon.png')
ico = os.path.join(BASE, 'icon.ico')

im = Image.open(png).convert('RGBA').resize((256, 256), Image.LANCZOS)
mask = Image.new('L', im.size, 0)
ImageDraw.Draw(mask).ellipse((2, 2, im.size[0] - 3, im.size[1] - 3), fill=255)
im.putalpha(mask)
im.save(png, 'PNG')
im.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print('circled', os.path.getsize(png), os.path.getsize(ico))
