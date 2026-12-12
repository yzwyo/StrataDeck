# -*- coding: utf-8 -*-
"""生成 Strata 相关桌面图标（圆角渐变 + 白色闪电），输出多尺寸 .ico。"""
from PIL import Image, ImageDraw

SIZE = 256
R = 56
BOLT = [(150, 34), (66, 150), (120, 150), (104, 222), (190, 90), (134, 90), (162, 34)]


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def make_icon(top, bottom, name):
    base = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    for y in range(SIZE):
        c = lerp(top, bottom, y / SIZE)
        d.line([(0, y), (SIZE, y)], fill=(*c, 255))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, SIZE, SIZE], radius=R, fill=255)
    base.putalpha(mask)

    bolt = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(bolt).polygon(BOLT, fill=(255, 255, 255, 255))

    out = Image.alpha_composite(base, bolt)
    out.save(f"{name}.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print(f"{name}.ico 已生成")


make_icon((91, 140, 255), (124, 92, 255), "icon_launcher")   # 蓝紫：管理器
make_icon((168, 85, 247), (236, 72, 153), "icon_ad")          # 紫粉：AD 版
make_icon((34, 211, 238), (59, 130, 246), "icon_ud")          # 青蓝：UD 版
