"""Draws the BALANSE app icon from the sidebar logo (ui.BRAND_SVG): the balance scale on the navy sidebar colour.

    python scripts/make_icon.py

Writes assets/balanse.ico (Windows: the .exe, the installer, the window and taskbar) and assets/balanse.png
(the browser tab). Drawn with Pillow at 1024 px and scaled down, so no SVG library is needed. Strokes are a
little thicker than in the sidebar so the scale still reads at 16 px.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
NAVY, BEAM, PAN_FILL, BLUE = "#0F1B2D", "#D9D4C5", "#7FB2F5", "#2F6FE0"
SIZE = 1024

img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=int(SIZE * 0.2), fill=NAVY)

# the logo's 64 x 56 drawing area, centred with a margin
k = SIZE * 0.78 / 64
ox, oy = (SIZE - 64 * k) / 2, (SIZE - 56 * k) / 2 + SIZE * 0.01
P = lambda x, y: (ox + x * k, oy + y * k)   # noqa: E731
stroke = 2.4 * k * 1.45


def line(a, b, width=stroke, colour=BEAM):
    d.line([P(*a), P(*b)], fill=colour, width=round(width))
    for x, y in (a, b):   # round caps
        cx, cy = P(x, y)
        d.ellipse([cx - width / 2, cy - width / 2, cx + width / 2, cy + width / 2], fill=colour)


def curve(a, ctrl, b, steps=40):
    pts = [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * ctrl[0] + t * t * b[0],
            (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * ctrl[1] + t * t * b[1]) for t in (i / steps for i in range(steps + 1))]
    for p, q in zip(pts, pts[1:]):
        line(p, q)


for a, b in [((6, 14), (58, 14)), ((32, 8), (32, 50)), ((18, 51), (46, 51)),
             ((6, 14), (2, 33)), ((6, 14), (22, 33)), ((58, 14), (42, 33)), ((58, 14), (62, 33))]:
    line(a, b)
curve((2, 33), (12, 45), (22, 33))
curve((42, 33), (52, 45), (62, 33))
for x in (4, 13, 43, 52):
    x0, y0 = P(x, 24)
    x1, y1 = P(x + 8, 32)
    d.rounded_rectangle([x0, y0, x1, y1], radius=1.6 * k, fill=PAN_FILL, outline=BLUE, width=round(1.6 * k * 1.3))
cx, cy = P(32, 8)
d.ellipse([cx - 5 * k, cy - 5 * k, cx + 5 * k, cy + 5 * k], fill=BLUE)

out = ROOT / "assets"
out.mkdir(exist_ok=True)
img.save(out / "balanse.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((256, 256), Image.LANCZOS).save(out / "balanse.png")
print(f"written: {out / 'balanse.ico'} and {out / 'balanse.png'}")
