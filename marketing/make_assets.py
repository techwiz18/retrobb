#!/usr/bin/env python3
"""Render RetroBB advertising graphics (forum signatures + directory banner)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent
SHOT = ROOT / "site/assets/shots/classic-light-index.png"
REG = Path.home() / ".fonts/Verdana.ttf"
BOLD = Path.home() / ".fonts/Verdana Bold.ttf"

NAVY = (36, 58, 94)
GOLD = (255, 233, 168)
BLUE_A = (61, 99, 155)
BLUE_B = (111, 151, 200)
BORDER = (91, 127, 180)
LIGHT = (244, 246, 250)
MUTED = (201, 210, 228)
DARK = (26, 36, 56)


def f(size, bold=False):
    return ImageFont.truetype(str(BOLD if bold else REG), size)


def mix(a, b, t):
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def gradient(w, h, c1, c2, horizontal=True):
    g = Image.new("RGB", (w, h))
    px = g.load()
    n = max(1, (w if horizontal else h) - 1)
    for y in range(h):
        for x in range(w):
            t = (x if horizontal else y) / n
            px[x, y] = mix(c1, c2, t)
    return g


def label(draw, xy, s, font, fill, shadow=None, anchor=None, kw=None):
    kw = kw or {}
    if shadow:
        draw.text((xy[0] + 1, xy[1] + 1), s, font=font, fill=shadow, anchor=anchor, **kw)
    draw.text(xy, s, font=font, fill=fill, anchor=anchor, **kw)


def dots(img, color, step=10):
    d = ImageDraw.Draw(img)
    w, h = img.size
    for y in range(0, h, step):
        for x in range(0, w, step):
            d.point((x, y), fill=color)


def frame(img, box, fill=None):
    """1px retro bevel: light top/left, dark bottom/right, plus outline."""
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    if fill:
        d.rectangle(box, fill=fill)
    d.line((x0, y0, x1 - 1, y0), fill=mix(fill or NAVY, (255, 255, 255), 0.5))
    d.line((x0, y0, x0, y1 - 1), fill=mix(fill or NAVY, (255, 255, 255), 0.5))
    d.line((x0, y1 - 1, x1 - 1, y1 - 1), fill=mix(fill or NAVY, (0, 0, 0), 0.55))
    d.line((x1 - 1, y0, x1 - 1, y1 - 1), fill=mix(fill or NAVY, (0, 0, 0), 0.55))


def button(draw, box, text, font, bg=GOLD, fg=NAVY, pad_y=5):
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=bg)
    draw.line((x0, y0, x1 - 1, y0), fill=mix(bg, (255, 255, 255), 0.6))
    draw.line((x0, y0, x0, y1 - 1), fill=mix(bg, (255, 255, 255), 0.6))
    draw.line((x0, y1 - 1, x1 - 1, y1 - 1), fill=mix(bg, (0, 0, 0), 0.4))
    draw.line((x1 - 1, y0, x1 - 1, y1 - 1), fill=mix(bg, (0, 0, 0), 0.4))
    draw.rectangle((x0 - 1, y0 - 1, x1, y1), outline=mix(bg, (0, 0, 0), 0.45))
    draw.text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font, fill=fg, anchor="mm")


def floppy(img, x, y, size):
    d = ImageDraw.Draw(img)
    s = size / 32

    def r(a, b, c, e, **kw):
        d.rectangle((x + a * s, y + b * s, x + c * s - 1, y + e * s - 1), **kw)

    d.rectangle((x + 3 * s, y + 4 * s, x + 29 * s - 1, y + 29 * s - 1), fill="#3A6EA5")
    r(9, 4, 23, 13, fill="#c9d2e4")
    r(19, 4, 23, 13, fill="#232c40")
    d.rounded_rectangle(
        (x + 6 * s, y + 17 * s, x + 26 * s - 1, y + 26 * s - 1),
        radius=max(1, int(s)),
        fill="#f4f6fb",
    )
    r(9, 20, 23, 22, fill="#98a5b3")


def bg(w, h):
    img = Image.new("RGB", (w, h), NAVY)
    dots(img, mix(NAVY, BLUE_B, 0.35), step=8)
    # outer frame
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w - 1, h - 1), outline=BLUE_B)
    d.line((1, 1, w - 2, 1), fill=mix(BLUE_B, (255, 255, 255), 0.4))
    d.line((1, h - 2, w - 2, h - 2), fill=mix(NAVY, (0, 0, 0), 0.55))
    return img


def title_bar(img, x, y, w, h, text, size=9, right=None):
    bar = gradient(w, h, BLUE_A, BLUE_B, horizontal=True)
    img.paste(bar, (x, y))
    d = ImageDraw.Draw(img)
    d.line((x, y, x + w - 1, y), fill=mix(BLUE_B, (255, 255, 255), 0.45))
    d.line((x, y + h - 1, x + w - 1, y + h - 1), fill=mix(BLUE_A, (0, 0, 0), 0.45))
    d.rectangle((x, y, x + w - 1, y + h - 1), outline=mix(BLUE_A, (0, 0, 0), 0.25))
    ft = f(size, True)
    label(d, (x + 6, y + h / 2), text, ft, LIGHT, shadow=mix(BLUE_A, (0, 0, 0), 0.4), anchor="lm")
    if right:
        label(d, (x + w - 6, y + h / 2), right, ft, GOLD, shadow=mix(BLUE_A, (0, 0, 0), 0.4), anchor="rm")


def shot_window(img, box, title, title_h, title_size=9, right=None, source=SHOT):
    x, y, w, h = box
    d = ImageDraw.Draw(img)
    # hard drop shadow
    d.rectangle((x + 4, y + 4, x + w + 3, y + h + 3), fill=mix(NAVY, (0, 0, 0), 0.45))
    img.paste(gradient(w, h, (58, 74, 102), (34, 44, 62), horizontal=False), (x, y))
    d.rectangle((x, y, x + w - 1, y + h - 1), outline=BORDER)
    title_bar(img, x + 1, y + 1, w - 2, title_h, title, title_size, right)
    cx, cy, cw, ch = x + 2, y + title_h + 1, w - 4, h - title_h - 3
    shot = Image.open(source).convert("RGB")
    sw, sh = shot.size
    scale = max(cw / sw, ch / sh)
    nw, nh = round(sw * scale), round(sh * scale)
    shot = shot.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - cw) // 2, 0
    img.paste(shot.crop((left, top, left + cw, top + ch)), (cx, cy))
    d.rectangle((cx - 1, cy - 1, cx + cw, cy + ch), outline=mix(BORDER, (0, 0, 0), 0.3))


def badge(draw, x, y, text, font, bg=GOLD, fg=NAVY, outline=None):
    x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=font)
    w, h = x1 - x0 + 12, y1 - y0 + 7
    box = (x, y, x + w, y + h)
    draw.rectangle(box, fill=bg)
    if outline:
        draw.rectangle(box, outline=outline)
    draw.text((x + w / 2, y + h / 2), text, font=font, fill=fg, anchor="mm")
    return x + w


def signature_728():
    img = bg(728, 90)
    d = ImageDraw.Draw(img)
    floppy(img, 16, 21, 46)
    label(d, (74, 11), "RetroBB", f(32, True), GOLD, shadow=DARK)
    label(d, (76, 51), "The old-school forum, reborn.", f(12), LIGHT)
    x = 76
    x = badge(d, x, 68, "FREE · OPEN SOURCE · MIT", f(9, True)) + 6
    badge(d, x, 68, "PHP 8.1+ · MYSQL 8+", f(9, True), bg=NAVY, fg=LIGHT, outline=BLUE_B)
    shot_window(img, (452, 8, 264, 74), "Board index", 14, 8, "retrobb.com")
    img.save(OUT / "signature-728x90.png")


def signature_468():
    img = bg(468, 60)
    d = ImageDraw.Draw(img)
    floppy(img, 11, 15, 32)
    label(d, (51, 7), "RetroBB", f(22, True), GOLD, shadow=DARK)
    label(d, (52, 35), "The old-school forum, reborn.", f(9), LIGHT)
    button(d, (360, 14, 455, 32), "FREE · MIT", f(9, True))
    label(d, (408, 42), "retrobb.com", f(8, True), MUTED, anchor="ma")
    img.save(OUT / "signature-468x60.png")


def signature_300():
    img = bg(300, 250)
    # window chrome
    title_bar(img, 5, 5, 290, 22, "RetroBB — forum software", 10)
    d = ImageDraw.Draw(img)
    d.rectangle((5, 5, 294, 244), outline=BORDER)
    floppy(img, 62, 42, 42)
    label(d, (114, 41), "RetroBB", f(31, True), GOLD, shadow=DARK)
    label(d, (150, 96), "The old-school forum, reborn.", f(11), LIGHT, anchor="ma")
    d.line((36, 122, 264, 122), fill=BLUE_B)
    d.line((36, 123, 264, 123), fill=mix(NAVY, (0, 0, 0), 0.5))
    items = ["Free & open source · MIT", "Pure PHP + MySQL, no framework", "3 retro skins · Light / Dark"]
    y = 137
    for it in items:
        d.rectangle((48, y + 4, 53, y + 9), fill=GOLD, outline=mix(GOLD, (0, 0, 0), 0.45))
        label(d, (62, y), it, f(10, True), LIGHT)
        y += 24
    button(d, (60, 204, 240, 232), "retrobb.com", f(11, True))
    img.save(OUT / "signature-300x250.png")


def banner_1200():
    img = bg(1200, 400)
    d = ImageDraw.Draw(img)
    # outer window-style border
    d.rectangle((0, 0, 1199, 399), outline=BORDER)
    floppy(img, 56, 52, 64)
    label(d, (138, 37), "RetroBB", f(68, True), GOLD, shadow=DARK)
    label(d, (58, 132), "The old-school forum, reborn.", f(23, True), LIGHT)
    label(
        d,
        (58, 174),
        "Free, open-source forum software with the soul of the early-2000s internet.",
        f(13),
        MUTED,
    )
    label(d, (58, 196), "Pure PHP. No framework. No tracking. No ads.", f(13), MUTED)
    x = 58
    x = badge(d, x, 232, "MIT LICENSED", f(11, True)) + 8
    x = badge(d, x, 232, "PHP 8.1+ · MYSQL 8+", f(11, True), bg=NAVY, fg=LIGHT, outline=BLUE_B) + 8
    badge(d, x, 232, "V1.0", f(11, True), bg=NAVY, fg=GOLD, outline=BLUE_B)
    button(d, (58, 280, 302, 326), "retrobb.com", f(15, True))
    label(d, (320, 303), "github.com/techwiz18/retrobb", f(12), MUTED)
    shot_window(img, (620, 38, 530, 324), "RetroBB · Board index", 26, 12, "Classic skin")
    img.save(OUT / "directory-banner-1200x400.png")


if __name__ == "__main__":
    signature_728()
    signature_468()
    signature_300()
    banner_1200()
    print("wrote:", *(p.name for p in sorted(OUT.glob("*.png"))))
