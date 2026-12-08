"""Draw packaging/netscreen.ico (the logo mark from assets/logo-mark.svg) with Pillow.

    .venv\\Scripts\\python.exe packaging\\make_icon.py

Pillow cannot read SVG, so the same shapes are drawn here: the two arcs and the dot
share the centre (50, 88), the bars are the fixed "random" lengths of the logo.
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

GREEN = (0, 255, 65, 255)
BARS = [  # (x1, y1, x2, y2) from assets/logo-mark.svg
    (26.12, 65.73, 16.10, 56.39), (28.34, 59.87, 23.46, 53.54), (35.09, 60.19, 27.58, 46.18),
    (38.56, 54.39, 35.98, 46.82), (44.32, 53.72, 42.77, 44.34), (50, 55.65, 50, 41.35),
    (55.80, 52.98, 57.10, 45.08), (61.44, 54.39, 64.02, 46.82), (64.98, 60.06, 72.35, 46.31),
    (71.66, 59.87, 76.54, 53.54), (74.39, 65.26, 83.39, 56.87),
]
CX, CY = 50, 88
BOX = (-4, 4, 104, 112)  # square around the mark's 108 x 88 box
S = 10  # drawing scale: 1 logo unit = 10 px, so the master is 1080 px


def px(x, y):
    return (x - BOX[0]) * S, (y - BOX[1]) * S


def cap(d, x, y, w):
    cx, cy = px(x, y)
    r = w * S / 2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GREEN)


def arc(d, r, w):
    outer = r + w / 2
    x0, y0 = px(CX - outer, CY - outer)
    x1, y1 = px(CX + outer, CY + outer)
    d.arc((x0, y0, x1, y1), 220, 320, fill=GREEN, width=round(w * S))
    for a in (220, 320):
        cap(d, CX + r * math.cos(math.radians(a)), CY + r * math.sin(math.radians(a)), w)


def mark():
    size = (BOX[2] - BOX[0]) * S
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    arc(d, 21, 7)
    arc(d, 60, 7)
    for x1, y1, x2, y2 in BARS:
        d.line((*px(x1, y1), *px(x2, y2)), fill=GREEN, width=round(6.5 * S))
        cap(d, x1, y1, 6.5)
        cap(d, x2, y2, 6.5)
    cap(d, CX, CY, 16)
    return img


def main():
    shapes = mark()
    size = shapes.width
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(tile).rounded_rectangle((0, 0, size - 1, size - 1), radius=18 * S, fill=(0, 0, 0, 255))
    glow = shapes.filter(ImageFilter.GaussianBlur(4 * S))
    tile.alpha_composite(glow)
    tile.alpha_composite(shapes)
    out = Path(__file__).resolve().parent / "netscreen.ico"
    tile.resize((256, 256), Image.LANCZOS).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    tile.resize((256, 256), Image.LANCZOS).save(out.with_suffix(".png"))
    print(out)


if __name__ == "__main__":
    main()
