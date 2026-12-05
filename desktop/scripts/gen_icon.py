"""生成 256x256 七星启动器图标（透明底，金色圆底 + 七颗星点）。"""
from PIL import Image, ImageDraw
import math, os

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 金色圆底（径向近似：多层同心圆由内到外）
cx = cy = S / 2
R = int(S / 2 - 10)
for i in range(R, 0, -1):
    t = i / R
    r = int(245 - t * 40)
    g = int(181 - t * 60)
    b = int(60 - t * 20)
    d.ellipse([cx - i, cy - i, cx + i, cy + i], fill=(r, g, b, 255))

# 外圈细金边
d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 226, 150, 230), width=4)

# 七星坐标（viewBox 24 网格 → 256）
stars = [
    (6, 9, 3.6), (10, 8, 2.6), (11, 12, 2.6), (7, 13, 2.6),
    (13, 11, 2.6), (16, 9, 2.6), (18, 6, 2.6),
]
M = 30  # 网格边距
scale = (S - 2 * M) / 24
for x, y, rr in stars:
    px = M + x * scale
    py = M + y * scale
    pr = rr * scale * 0.9
    # 光晕
    d.ellipse([px - pr * 1.7, py - pr * 1.7, px + pr * 1.7, py + pr * 1.7],
              fill=(255, 235, 180, 90))
    d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 248, 225, 255))

_out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icon.png')
img.save(_out)
print("icon saved", img.size, "->", _out)
