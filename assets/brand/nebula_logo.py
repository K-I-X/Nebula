"""Nebula's logo: a two-arm spiral galaxy with a bright core and one star, drawn as a single-colour line mark.

Writes every file the app and README use:
  app/src/assets/brand/nebula-mark.svg, nebula-mark-dark.svg   sidebar mark (#111 / white)
  assets/brand/png/tray-{light,dark}-{16,20,24,32,48}.png       tray and taskbar icons (brand.rs)
  assets/brand/png/nebula-{light,dark}-128.png                  README
  app/src-tauri/icons/*                                         installer and exe icons (white mark on a #111 tile)

Run from the repo root: python assets/brand/nebula_logo.py   (needs Pillow)
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

INK, PAPER = "#111111", "#ffffff"
ROOT = Path(__file__).resolve().parents[2]


def arms(n=60):
    """Two spiral arms as point lists in a -1..1 box (y down)."""
    out = []
    for k in (0, math.pi):
        pts = []
        for i in range(n + 1):
            t = 0.35 * math.pi + i / n * 1.55 * math.pi
            r = 0.13 + 0.62 * (t - 0.35 * math.pi) / (1.55 * math.pi)
            a = t + k
            pts.append((math.cos(a) * r, math.sin(a) * r * 0.86))
        out.append(pts)
    return out


STAR = (0.66, -0.62)  # the lone star, top right (the mark's "dot", like Reach's pointing hand had)


def svg(color):
    s = lambda p: f"{12 + p[0] * 10:.2f} {12 + p[1] * 10:.2f}"
    paths = "".join(f'<path d="M{s(a[0])}' + "".join(f" L{s(p)}" for p in a[1:]) + '"/>' for a in arms())
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{paths}'
            f'<circle cx="12" cy="12" r="1.6" fill="{color}" stroke="none"/>'
            f'<circle cx="{12 + STAR[0] * 10:.2f}" cy="{12 + STAR[1] * 10:.2f}" r="1.25" fill="{color}" stroke="none"/></svg>\n')


def png(size, color, tile=None, star=True):
    """The mark at `size` px, drawn 4x and scaled down. With `tile`, on a rounded square of that colour."""
    k = 4
    n = size * k
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = 0.0
    if tile:
        d.rounded_rectangle((0, 0, n - 1, n - 1), round(n * 0.22), fill=tile)
        pad = 0.2
    half = n / 2 * (1 - pad)
    p = lambda q: (n / 2 + q[0] * half, n / 2 + q[1] * half)
    w = max(k, round(n * (0.085 if size <= 24 else 0.07) * (1 - pad)))
    for a in arms():
        d.line([p(q) for q in a], fill=color, width=w, joint="curve")
        for q in (a[0], a[-1]):  # round caps
            x, y = p(q)
            d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=color)
    c = n * 0.075 * (1 - pad) * (1.25 if size <= 24 else 1)
    d.ellipse((n / 2 - c, n / 2 - c, n / 2 + c, n / 2 + c), fill=color)
    if star:
        x, y = p(STAR)
        r = n * 0.06 * (1 - pad)
        d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    return img.resize((size, size), Image.LANCZOS)


def main():
    brand = ROOT / "app/src/assets/brand"
    (brand / "nebula-mark.svg").write_text(svg(INK))
    (brand / "nebula-mark-dark.svg").write_text(svg(PAPER))
    out = ROOT / "assets/brand/png"
    for size in (16, 20, 24, 32, 48):
        png(size, INK, star=size > 16).save(out / f"tray-light-{size}.png")
        png(size, PAPER, star=size > 16).save(out / f"tray-dark-{size}.png")
    png(128, INK).save(out / "nebula-light-128.png")
    png(128, PAPER).save(out / "nebula-dark-128.png")
    icons = ROOT / "app/src-tauri/icons"
    tile = lambda s: png(s, PAPER, tile=INK, star=s > 16)
    tile(32).save(icons / "32x32.png")
    tile(128).save(icons / "128x128.png")
    tile(256).save(icons / "128x128@2x.png")
    tile(512).save(icons / "icon.png")
    tile(256).save(icons / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    main()
