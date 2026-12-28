"""Draws Golden's OpenCore theme: python3 draw_theme.py BASE_THEME OUT_THEME

BASE_THEME is an OpenCanopy flavour folder. OUT_THEME gets its icons, with Golden's background, macOS 27 icons and
selection drawn here from shapes. Needs cairocffi.
"""
import io
import math
import random
import shutil
import struct
import sys
from pathlib import Path

import cairocffi as cairo

ORANGE, LIT, CABLE = (0xC8, 0x40, 0x2A), (0xF0, 0x68, 0x3A), (0xE0, 0x58, 0x3A)
SKY = ((0, (0x14, 0x0F, 0x33)), (.39, (0x3D, 0x1C, 0x56)), (.68, (0x8A, 0x2F, 0x5C)), (.89, (0xD9, 0x60, 0x3F)),
       (1, (0xF7, 0xA5, 0x52)))
HORIZON = .76


def rgb(c, a=1.0):
    return tuple(x / 255 for x in c) + (a,)


def canvas(w, h, scale):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
    c = cairo.Context(surface)
    c.scale(scale, scale)
    return surface, c


def gradient(x0, y0, x1, y1, stops):
    g = cairo.LinearGradient(x0, y0, x1, y1)
    for at, color in stops:
        g.add_color_stop_rgba(at, *rgb(color))
    return g


def glow(c, x, y, r, color, strength):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    for i in range(9):
        t = i / 8
        g.add_color_stop_rgba(t, *rgb(color, strength * (1 - t) ** 2))
    c.set_source(g)
    c.paint()


def rounded(c, x, y, w, h, r):
    c.new_sub_path()
    for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        c.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
    c.close_path()


def scenery(c, w, h):
    y = h * HORIZON
    c.rectangle(0, 0, w, y)
    c.set_source(gradient(0, 0, 0, y, SKY))
    c.fill()
    c.save()
    c.rectangle(0, 0, w, y)
    c.clip()
    glow(c, w / 2, y, w * .42, (0xFF, 0xDF, 0x9A), .75)
    stars = random.Random(27)
    for _ in range(int(w * .075)):
        x, top = stars.random() * w, stars.random() ** 1.6 * y * .72
        c.arc(x, top, stars.choice((.5, .6, .8, 1.1)), 0, 7)
        c.set_source_rgba(1, .95, .9, .85 * (1 - top / y) ** 1.3)
        c.fill()
    c.restore()
    for color, side, reach, rise in (((0x6D, 0x2F, 0x55), 0, .27, .10), ((0x6D, 0x2F, 0x55), 1, .33, .13),
                                     ((0x2A, 0x17, 0x40), 0, .13, .065), ((0x2A, 0x17, 0x40), 1, .15, .06)):
        x0, x1 = (0, w * reach) if side == 0 else (w, w - w * reach)
        c.move_to(x0, y)
        c.line_to(x0, y - h * rise)
        c.curve_to(x0 + (x1 - x0) * .45, y - h * rise, x0 + (x1 - x0) * .6, y, x1, y)
        c.close_path()
        c.set_source_rgba(*rgb(color))
        c.fill()
    c.rectangle(0, y, w, h - y)
    c.set_source(gradient(0, y, 0, h, ((0, (0x5A, 0x2A, 0x4C)), (1, (0x0F, 0x0C, 0x2A)))))
    c.fill()
    for i in range(26):
        t = i / 26
        half = w * (.05 + .2 * t)
        g = cairo.LinearGradient(w / 2 - half, 0, w / 2 + half, 0)
        for at, a in ((0, 0), (.5, .42 * (1 - t) ** 1.5), (1, 0)):
            g.add_color_stop_rgba(at, 1, .75, .5, a)
        c.set_source(g)
        c.rectangle(w / 2 - half, y + (h - y) * t + 2, half * 2, 1.4 + 2 * t)
        c.fill()


def tower(c, x, top, deck, foot, w):
    leg = w * .26
    for i, (y0, y1, extra) in enumerate(((top, top + (deck - top) * .3, 0), (top + (deck - top) * .3, deck * .62 + top * .38, w * .02),
                                         (deck * .62 + top * .38, foot, w * .05))):
        for side in (-1, 1):
            at = x + side * (w / 2 - leg / 2) - leg / 2 - extra / 2
            c.rectangle(at, y0, leg + extra, y1 - y0)
            c.set_source_rgba(*rgb(ORANGE))
            c.fill()
            c.rectangle(at, y0, leg * .28, y1 - y0)
            c.set_source_rgba(*rgb(LIT))
            c.fill()
    for t in (.03, .28, .52, .76):
        y = top + (deck - top) * t
        c.rectangle(x - w / 2, y, w, w * .24)
        c.set_source_rgba(*rgb(ORANGE))
        c.fill()
        c.rectangle(x - w / 2, y, w, w * .06)
        c.set_source_rgba(*rgb(LIT))
        c.fill()
    c.rectangle(x - w * .72, foot, w * 1.44, w * .22)
    c.set_source_rgba(*rgb((0x2A, 0x17, 0x40)))
    c.fill()


def bridge(c, w, h):
    deck, top, foot = h * .715, h * .165, h * .78
    left, right, tw = w * .12, w * .88, w * .021
    low, mid = deck - h * .03, w / 2

    def cable(x):
        if left <= x <= right:
            return top + (low - top) * (1 - ((x - mid) / (mid - left)) ** 2)
        d = (left - x) if x < left else (x - right)
        return top + (deck - top) * min(1, d / (w * .17))
    c.set_line_width(1.3)
    c.set_source_rgba(*rgb((0xB0, 0x48, 0x2F), .8))
    x = 7.5
    while x < w:
        if cable(x) < deck:
            c.move_to(x, cable(x))
            c.line_to(x, deck)
        x += 15 * 1.6
    c.stroke()
    for width, color in ((5, ORANGE), (1.6, LIT)):
        c.set_line_width(width)
        c.set_source_rgba(*rgb(color))
        c.move_to(0, cable(0))
        for i in range(1, 481):
            c.line_to(w * i / 480, cable(w * i / 480))
        c.stroke()
    c.set_source_rgba(*rgb(ORANGE))
    c.rectangle(0, deck, w, 5)
    c.rectangle(0, deck + 14, w, 2)
    c.fill()
    c.set_line_width(1.2)
    x = 0
    while x < w:
        c.move_to(x, deck + 14)
        c.line_to(x + 7, deck + 4)
        c.line_to(x + 14, deck + 14)
        x += 14
    c.stroke()
    for x in (left, right):
        tower(c, x, top, deck, foot, tw)


def title(c, w, h, text='GOLDEN'):
    """GOLDEN in plain drawn letters, so that the picture needs no font."""
    size, gap, y = h * .034, h * .03, h * .075
    wide = {'G': .8, 'O': .84, 'L': .6, 'D': .8, 'E': .62, 'N': .8}
    total = sum(wide[t] * size for t in text) + gap * (len(text) - 1)
    x = (w - total) / 2
    c.set_line_width(size * .11)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_source_rgba(1, .87, .72, 1)
    for t in text:
        u, s = wide[t] * size, size
        if t in 'GO':
            c.save()
            c.translate(x + u / 2, y + s / 2)
            c.scale(u / 2, s / 2)
            c.new_sub_path()
            c.arc(0, 0, 1, *((0, 2 * math.pi) if t == 'O' else (0, math.radians(310))))
            c.restore()
            if t == 'G':
                c.move_to(x + u, y + s / 2)
                c.line_to(x + u * .58, y + s / 2)
        elif t == 'L':
            c.move_to(x, y)
            c.line_to(x, y + s)
            c.line_to(x + u, y + s)
        elif t == 'D':
            c.move_to(x, y)
            c.line_to(x, y + s)
            c.line_to(x + u * .4, y + s)
            c.curve_to(x + u * 1.2, y + s, x + u * 1.2, y, x + u * .4, y)
            c.close_path()
        elif t == 'E':
            c.move_to(x + u, y)
            c.line_to(x, y)
            c.line_to(x, y + s)
            c.line_to(x + u, y + s)
            c.move_to(x, y + s / 2)
            c.line_to(x + u * .85, y + s / 2)
        elif t == 'N':
            c.move_to(x, y + s)
            c.line_to(x, y)
            c.line_to(x + u, y + s)
            c.line_to(x + u, y)
        c.stroke()
        x += u + gap


def background(scale):
    surface, c = canvas(1920, 1080, scale)
    scenery(c, 1920, 1080)
    bridge(c, 1920, 1080)
    title(c, 1920, 1080)
    return surface


def app_icon(scale, external=False):
    """The bridge's tower at dusk, in macOS's rounded shape."""
    surface, c = canvas(128, 128, scale)
    rounded(c, 14, 14, 100, 100, 24)
    c.clip_preserve()
    c.set_source(gradient(0, 14, 0, 114, SKY))
    c.fill()
    glow(c, 64, 92, 62, (0xFF, 0xDF, 0x9A), .8)
    c.rectangle(0, 92, 128, 40)
    c.set_source(gradient(0, 92, 0, 114, ((0, (0x5A, 0x2A, 0x4C)), (1, (0x0F, 0x0C, 0x2A)))))
    c.fill()
    for width, color in ((2.6, ORANGE), (.9, LIT)):
        c.set_line_width(width)
        c.set_source_rgba(*rgb(color))
        for side in (-1, 1):
            c.move_to(64 + side * 9, 27)
            c.curve_to(64 + side * 18, 56, 64 + side * 34, 76, 64 + side * 56, 82)
            c.stroke()
    c.set_line_width(.8)
    c.set_source_rgba(*rgb((0xB0, 0x48, 0x2F), .9))
    for side in (-1, 1):
        for d, y in ((16, 45), (23, 58), (30, 67), (37, 74), (44, 78)):
            c.move_to(64 + side * d, y)
            c.line_to(64 + side * d, 86)
    c.stroke()
    c.rectangle(0, 85, 128, 3.4)
    c.set_source_rgba(*rgb(ORANGE))
    c.fill()
    tower(c, 64, 23, 86, 98, 21)
    c.reset_clip()
    rounded(c, 14.5, 14.5, 99, 99, 23.5)
    c.set_line_width(1)
    c.set_source_rgba(1, .85, .7, .45)
    c.stroke()
    if external:
        rounded(c, 80, 86, 28, 18, 5)
        c.set_source_rgba(.08, .06, .2, .92)
        c.fill_preserve()
        c.set_line_width(1.4)
        c.set_source_rgba(*rgb(LIT))
        c.stroke()
        c.arc(101, 95, 1.8, 0, 7)
        c.fill()
    return surface


def selected(scale):
    surface, c = canvas(144, 144, scale)
    for i in range(14, 0, -1):
        rounded(c, 18 - i, 18 - i, 108 + 2 * i, 108 + 2 * i, 27 + i)
        c.set_source_rgba(*rgb(LIT, .035))
        c.fill()
    rounded(c, 18, 18, 108, 108, 27)
    c.set_source_rgba(.13, .07, .2, .8)
    c.fill_preserve()
    c.set_line_width(2)
    c.set_source_rgba(*rgb(LIT))
    c.stroke()
    return surface


def selector(scale):
    surface, c = canvas(40, 40, scale)
    c.arc(20, 20, 15, 0, 7)
    c.set_source_rgba(.13, .07, .2, .85)
    c.fill_preserve()
    c.set_line_width(2)
    c.set_source_rgba(*rgb(LIT))
    c.stroke()
    c.set_line_width(2.6)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.move_to(20, 27)
    c.line_to(20, 13.5)
    c.move_to(14, 19)
    c.line_to(20, 13)
    c.line_to(26, 19)
    c.stroke()
    return surface


def png(surface):
    out = io.BytesIO()
    surface.write_to_png(out)
    return out.getvalue()


def icns(path, draw):
    body = b''
    for kind, scale in ((b'ic07', 1), (b'ic13', 2)):
        data = png(draw(scale))
        body += kind + struct.pack('>I', len(data) + 8) + data
    path.write_bytes(b'icns' + struct.pack('>I', len(body) + 8) + body)


def main():
    base, out = map(Path, sys.argv[1:3])
    shutil.copytree(base, out)
    icns(out / 'Background.icns', background)
    icns(out / 'Apple27.icns', app_icon)
    icns(out / 'ExtApple27.icns', lambda s: app_icon(s, True))
    icns(out / 'Selected.icns', selected)
    icns(out / 'Selector.icns', selector)


if __name__ == '__main__':
    main()
