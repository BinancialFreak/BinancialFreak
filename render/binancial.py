#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Binancial-Times-Renderer: TikTok-Videos (1080x1920, 30 fps) im Stil der Referenzvideos
(dunkles Grid, Neon-Schrift, Münz-Hook, Karten-Grafiken, Karaoke-Untertitel in Cyan).

Eingabe:
  --stimme   mp3 der Stimme          --woerter  json mit Wortzeiten (edge-tts WordBoundary)
  --speed    Tempo-Faktor der Stimme (atempo, z. B. 1.12)
  --story    json mit den Szenen (siehe story_bitcoin.json)
  --daten    json mit Kursdaten ("prices": [[ts, preis], ...])
Aufruf:
  python binancial.py --story story.json --stimme x.mp3 --woerter x.json --daten d.json --aus out.mp4
  python binancial.py ... --still 3.5,10,20     (nur Standbilder zur Kontrolle)
"""
import argparse, json, math, os, re, subprocess, sys, tempfile  # Renderer v2 (08.12.2026)
from multiprocessing import Pool
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1080, 1920
S = 0.75
RW, RH = int(W * S), int(H * S)
FD = "/usr/share/fonts/opentype/inter/"
FPS = 30

CY = (25, 211, 243); RED = (255, 77, 109); GRN = (45, 229, 138); ORG = (247, 147, 26)
YEL = (255, 201, 77); MAG = (193, 59, 255); WHT = (255, 255, 255); GRY = (143, 163, 200)
DARK = (11, 18, 44); BLUE = (60, 140, 255)
FARBEN = {"cyan": CY, "rot": RED, "gruen": GRN, "orange": ORG, "gelb": YEL, "magenta": MAG,
          "weiss": WHT, "grau": GRY, "blau": BLUE}


def farbe(x):
    return FARBEN.get(x, x) if isinstance(x, str) else tuple(x)


# ------------------------------------------------------------------ Hilfen
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def eo(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def back(x):
    x = clamp(x)
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def prog(t, t0, d):
    return clamp((t - t0) / d)


def lerp(a, b, x):
    return a + (b - a) * x


_FN = {}


def fnt(size, w="Black"):
    k = (round(size * S), w)
    if k not in _FN:
        _FN[k] = ImageFont.truetype(f"{FD}Inter-{w}.otf", max(6, int(size * S)))
    return _FN[k]


def fmt_zahl(x, nk=0):
    s = f"{x:,.{nk}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


# ------------------------------------------------------------------ Hintergrund
def make_bg():
    y = np.linspace(0, 1, RH)[:, None, None]
    top = np.array([6, 10, 28], float)
    bot = np.array([15, 24, 58], float)
    arr = np.repeat(top + (bot - top) * y, RW, axis=1)
    img = Image.fromarray(arr.astype("uint8"), "RGB").convert("RGBA")
    ov = Image.new("RGBA", (RW, RH), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    g = int(54 * S)
    for x in range(0, RW, g):
        d.line([(x, 0), (x, RH)], fill=(40, 70, 160, 55), width=1)
    for yy in range(0, RH, g):
        d.line([(0, yy), (RW, yy)], fill=(40, 70, 160, 55), width=1)
    rng = np.random.default_rng(7)
    for _ in range(90):
        x, yy = rng.integers(0, RW), rng.integers(0, RH)
        r = rng.choice([1, 1, 2])
        d.ellipse([x - r, yy - r, x + r, yy + r], fill=(120, 170, 255, int(rng.integers(40, 120))))
    img.alpha_composite(ov)
    return img


# ------------------------------------------------------------------ Sprites (Text)
_T = {}


def tspr(txt, size, col, w="Black", glow=0, sp=0):
    key = (txt, size, tuple(col), w, glow, sp)
    if key in _T:
        return _T[key]
    f = fnt(size, w)
    if sp:
        width = sum(f.getlength(c) for c in txt) + sp * S * (len(txt) - 1)
    else:
        width = f.getlength(txt)
    asc, desc = f.getmetrics()
    pad = int(glow * S * 3) + 6
    wd, hd = int(width) + 2 * pad, asc + desc + 2 * pad
    mask = Image.new("L", (wd, hd), 0)
    d = ImageDraw.Draw(mask)
    if sp:
        x = pad
        for c in txt:
            d.text((x, pad), c, font=f, fill=255)
            x += f.getlength(c) + sp * S
    else:
        d.text((pad, pad), txt, font=f, fill=255)
    out = Image.new("RGBA", (wd, hd), tuple(col) + (0,))
    if glow:
        gm = mask.filter(ImageFilter.GaussianBlur(glow * S)).point(lambda v: min(255, int(v * 1.0)))
        gl = Image.new("RGBA", (wd, hd), tuple(col) + (255,))
        gl.putalpha(gm)
        out = gl
    sh = Image.new("RGBA", (wd, hd), tuple(col) + (255,))
    sh.putalpha(mask)
    out.alpha_composite(sh)
    res = (out, wd / 2, pad + asc - 0.36 * f.size)
    _T[key] = res
    return res


def tbreite(txt, size, w="Black", sp=0):
    f = fnt(size, w)
    if sp:
        return (sum(f.getlength(c) for c in txt) + sp * S * (len(txt) - 1)) / S
    return f.getlength(txt) / S


# ------------------------------------------------------------------ Zeichenfläche
class Lay:
    """Teilebene für Formen (Koordinaten in 1080x1920), optional mit Glow."""

    def __init__(s, F, bbox, pad=50):
        x0, y0, x1, y1 = bbox
        s.F = F
        s.ox, s.oy = int((x0 - pad) * S), int((y0 - pad) * S)
        s.w, s.h = int((x1 - x0 + 2 * pad) * S) + 2, int((y1 - y0 + 2 * pad) * S) + 2
        s.im = Image.new("RGBA", (s.w, s.h), (0, 0, 0, 0))
        s.d = ImageDraw.Draw(s.im)

    def P(s, x, y):
        return (x * S - s.ox, y * S - s.oy)

    def line(s, pts, col, w=4, a=255):
        s.d.line([s.P(*p) for p in pts], fill=tuple(col) + (int(a),), width=max(1, int(w * S)), joint="curve")

    def dash(s, p0, p1, col, w=3, on=16, off=12, a=255):
        L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n = max(1, int(L // (on + off)))
        for i in range(n + 1):
            a0 = i * (on + off) / L
            b0 = min(1, (i * (on + off) + on) / L)
            if a0 >= 1:
                break
            s.line([(lerp(p0[0], p1[0], a0), lerp(p0[1], p1[1], a0)),
                    (lerp(p0[0], p1[0], b0), lerp(p0[1], p1[1], b0))], col, w, a)

    def poly(s, pts, fill, a=255):
        s.d.polygon([s.P(*p) for p in pts], fill=tuple(fill) + (int(a),))

    def ell(s, x, y, r, fill=None, outline=None, w=3, a=255):
        x0, y0 = s.P(x - r, y - r)
        x1, y1 = s.P(x + r, y + r)
        s.d.ellipse([x0, y0, x1, y1], fill=None if fill is None else tuple(fill) + (int(a),),
                    outline=None if outline is None else tuple(outline) + (int(a),), width=max(1, int(w * S)))

    def rr(s, x0, y0, x1, y1, r, fill=None, outline=None, w=3, a=255):
        p0, p1 = s.P(x0, y0), s.P(x1, y1)
        s.d.rounded_rectangle([p0[0], p0[1], p1[0], p1[1]], radius=r * S,
                              fill=None if fill is None else tuple(fill) + (int(a),),
                              outline=None if outline is None else tuple(outline) + (int(a),),
                              width=max(1, int(w * S)))

    def arc(s, x, y, r, a0, a1, col, w=10, a=255):
        x0, y0 = s.P(x - r, y - r)
        x1, y1 = s.P(x + r, y + r)
        s.d.arc([x0, y0, x1, y1], a0, a1, fill=tuple(col) + (int(a),), width=max(1, int(w * S)))

    def done(s, glow=0, ga=1.0, alpha=1.0):
        im = s.im
        if alpha < 1:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
        if glow:
            g = im.filter(ImageFilter.GaussianBlur(glow * S))
            g.putalpha(g.getchannel("A").point(lambda v: min(255, int(v * 1.0 * ga))))
            s.F.im.paste(g, (s.ox, s.oy), g)
        s.F.im.paste(im, (s.ox, s.oy), im)


class F:
    def __init__(s, bg):
        s.im = bg.copy()

    def lay(s, bbox, pad=50):
        return Lay(s, bbox, pad)

    def spr(s, sp, cx, cy, a=1.0, sc=1.0):
        im, ox, oy = sp
        if sc != 1.0:
            im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BICUBIC)
            ox, oy = ox * sc, oy * sc
        if a < 1.0:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
        s.im.paste(im, (int(cx * S - ox), int(cy * S - oy)), im)

    def text(s, txt, x, y, size, col, w="Black", glow=0, a=1.0, sc=1.0, sp=0, anchor="c"):
        if a <= 0.01:
            return
        spr = tspr(txt, size, col, w, glow, sp)
        if anchor != "c":
            wd = tbreite(txt, size, w, sp)
            x = x + wd / 2 if anchor == "l" else x - wd / 2
        s.spr(spr, x, y, a, sc)

    def pill(s, txt, x, y, col, size=30, a=1.0, sc=1.0):
        if a <= 0.01:
            return
        wd = tbreite(txt, size, "ExtraBold", 1.5) + 64
        ht = size * 1.9
        if sc != 1.0:
            pass
        L = s.lay((x - wd / 2, y - ht / 2, x + wd / 2, y + ht / 2), 30)
        L.rr(x - wd / 2, y - ht / 2, x + wd / 2, y + ht / 2, ht / 2, fill=DARK, outline=col, w=3)
        L.done(glow=10, ga=0.8, alpha=a)
        s.text(txt, x, y, size, col, "ExtraBold", glow=0, a=a, sp=1.5)


def header(f, t):
    f.text("BINANCIAL TIMES", 540, 182, 24, (150, 172, 216), "Bold", sp=2.5, a=0.9)


# ------------------------------------------------------------------ Maskottchen / Münze
_M = {}


def blob_sprite(r):
    if "b" in _M:
        return _M["b"]
    n = int(2.4 * r * S)
    yy, xx = np.mgrid[0:n, 0:n]
    cx = cy = n / 2
    rad = r * S
    dist = np.hypot(xx - cx, yy - cy) / rad
    mask = np.clip((1.0 - dist) * rad, 0, 1)
    light = np.hypot(xx - (cx - 0.35 * rad), yy - (cy - 0.4 * rad)) / rad
    t = np.clip(light / 1.5, 0, 1)
    c0, c1 = np.array([120, 215, 255]), np.array([22, 80, 230])
    rgb = c0 + (c1 - c0) * t[..., None]
    im = Image.fromarray(np.dstack([rgb, mask * 255]).astype("uint8"), "RGBA")
    d = ImageDraw.Draw(im)
    # Flecken
    d.ellipse([cx - 0.5 * rad, cy - 0.75 * rad, cx - 0.05 * rad, cy - 0.45 * rad], fill=(70, 90, 140, 200))
    # Augen
    for ex in (-0.32, 0.12):
        d.ellipse([cx + ex * rad - 0.07 * rad, cy - 0.12 * rad, cx + ex * rad + 0.07 * rad, cy + 0.22 * rad],
                  fill=(8, 22, 70, 255))
        d.ellipse([cx + ex * rad - 0.03 * rad, cy - 0.06 * rad, cx + ex * rad + 0.02 * rad, cy + 0.02 * rad],
                  fill=(255, 255, 255, 230))
    # Lupe
    lx, ly, lr = cx + 0.62 * rad, cy + 0.5 * rad, 0.4 * rad
    d.line([lx + 0.7 * lr, ly + 0.7 * lr, lx + 1.25 * lr, ly + 1.25 * lr], fill=CY + (255,), width=int(0.13 * rad))
    d.ellipse([lx - lr, ly - lr, lx + lr, ly + lr], fill=(30, 60, 140, 90), outline=CY + (255,), width=int(0.1 * rad))
    g = im.filter(ImageFilter.GaussianBlur(8 * S))
    g.putalpha(g.getchannel("A").point(lambda v: int(v * 0.5)))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(g)
    out.alpha_composite(im)
    _M["b"] = (out, n / 2, n / 2)
    return _M["b"]


def coin_sprite(sym, col, r=148):
    k = ("c", sym, col)
    if k in _M:
        return _M[k]
    n = int(2.2 * r * S)
    yy, xx = np.mgrid[0:n, 0:n]
    cx = cy = n / 2
    rad = r * S
    dist = np.hypot(xx - cx, yy - cy) / rad
    mask = np.clip((1.0 - dist) * rad, 0, 1)
    c0, c1 = np.array([255, 230, 150]) if col == ORG else np.array([220, 255, 150]), np.array(col) * 0.75
    t = np.clip(dist, 0, 1) ** 1.6
    rgb = c0 + (c1 - c0) * t[..., None]
    im = Image.fromarray(np.dstack([rgb, mask * 255]).astype("uint8"), "RGBA")
    d = ImageDraw.Draw(im)
    d.ellipse([cx - 0.82 * rad, cy - 0.82 * rad, cx + 0.82 * rad, cy + 0.82 * rad], outline=(255, 255, 255, 70), width=max(2, int(4 * S)))
    f = fnt(r * 1.1, "Black")
    b = f.getbbox(sym)
    d.text((cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2), sym, font=f, fill=(255, 255, 255, 255))
    g = im.filter(ImageFilter.GaussianBlur(18 * S))
    g.putalpha(g.getchannel("A").point(lambda v: int(v * 0.6)))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(g)
    out.alpha_composite(im)
    _M[k] = (out, n / 2, n / 2)
    return _M[k]


# ------------------------------------------------------------------ Szenen
def sc_hook(f, t, d, sp, ctx):
    col = farbe(sp.get("farbe", "orange"))
    p = back(prog(t, 0.0, 0.5))
    # Ringe
    L = f.lay((540 - 300, 520 - 300, 540 + 300, 520 + 300), 20)
    for i, r in enumerate((200, 270)):
        pulse = 1 + 0.02 * math.sin(t * 3 + i)
        L.ell(540, 520, r * pulse * clamp(p, 0.2, 1), outline=col, w=2, a=110 - i * 45)
    L.done()
    f.spr(coin_sprite(sp.get("symbol", "B"), col), 540, 520, a=clamp(p), sc=0.6 + 0.4 * p)
    f.text(sp["name"].upper(), 540, 790, 128, WHT, "Black", glow=14, a=eo(prog(t, 0.15, 0.3)), sc=0.9 + 0.1 * eo(prog(t, 0.15, 0.3)))
    if sp.get("sub"):
        f.text(sp["sub"], 540, 928, sp.get("sub_size", 62), farbe(sp.get("sub_farbe", "rot")), "Black", glow=14,
               a=eo(prog(t, 0.45, 0.3)), sc=0.92 + 0.08 * eo(prog(t, 0.45, 0.3)))
    if "p0" in sp:
        x = eo(prog(t, 0.7, min(2.2, d * 0.7)))
        v = lerp(sp["p0"], sp["p1"], x)
        nk = sp.get("nk", 0)
        txt = fmt_zahl(v, nk) + " " + sp.get("einheit", "$")
        a = eo(prog(t, 0.6, 0.3))
        down = sp["p1"] < sp["p0"]
        c = RED if down else GRN
        wd = tbreite(txt, 104)
        f.text(txt, 540 + 30, 1100, 104, WHT, "Black", glow=12, a=a)
        L = f.lay((540 + 30 - wd / 2 - 80, 1060, 540 + 30 - wd / 2 - 10, 1140), 20)
        pts = [(540 + 30 - wd / 2 - 70, 1080), (540 + 30 - wd / 2 - 20, 1080), (540 + 30 - wd / 2 - 45, 1120)] if down else \
              [(540 + 30 - wd / 2 - 70, 1120), (540 + 30 - wd / 2 - 20, 1120), (540 + 30 - wd / 2 - 45, 1080)]
        L.poly(pts, c)
        L.done(glow=8, alpha=a)


def sc_mascot(f, t, d, sp, ctx):
    p = back(prog(t, 0, 0.5))
    bob = 8 * math.sin(t * 3)
    f.spr(blob_sprite(170), 540, 640 + bob, a=clamp(p), sc=0.7 + 0.3 * p)
    a1 = eo(prog(t, 0.25, 0.3))
    f.text(sp["z1"], 540, 1000, sp.get("size1", 80), WHT, "Black", glow=12, a=a1, sc=0.92 + 0.08 * a1)
    a2 = eo(prog(t, 0.5, 0.3))
    f.text(sp["z2"], 540, 1130, sp.get("size2", 92), farbe(sp.get("farbe", "cyan")), "Black", glow=16, a=a2, sc=0.92 + 0.08 * a2)


def sc_save(f, t, d, sp, ctx):
    p = back(prog(t, 0, 0.45))
    L = f.lay((420, 380, 660, 700), 30)
    pts = [(450, 400), (630, 400), (630, 650), (540, 585), (450, 650)]
    L.poly(pts, CY)
    L.done(glow=16, alpha=clamp(p))
    f.text(sp.get("z1", "VIDEO SPEICHERN!"), 540, 800, 78, WHT, "Black", glow=10, a=eo(prog(t, 0.25, 0.3)))
    a = eo(prog(t, 0.55, 0.3))
    wd = 640
    L = f.lay((540 - wd / 2, 880, 540 + wd / 2, 980), 30)
    L.rr(540 - wd / 2, 890, 540 + wd / 2, 970, 10, fill=(60, 10, 30), outline=RED, w=4)
    L.done(glow=10, alpha=a)
    f.text(sp.get("z2", "KEINE ANLAGEBERATUNG"), 540, 930, 40, RED, "ExtraBold", glow=6, a=a, sp=1.5)


def spark_pts(vals, x0, x1, y0, y1, lo=None, hi=None):
    lo = min(vals) if lo is None else lo
    hi = max(vals) if hi is None else hi
    n = len(vals)
    return [(lerp(x0, x1, i / (n - 1)), lerp(y1, y0, (v - lo) / (hi - lo + 1e-9))) for i, v in enumerate(vals)]


def draw_progress(L, pts, x, col, w=6):
    n = len(pts)
    k = x * (n - 1)
    i = int(k)
    seg = pts[: i + 1]
    if i < n - 1:
        fr = k - i
        seg = seg + [(lerp(pts[i][0], pts[i + 1][0], fr), lerp(pts[i][1], pts[i + 1][1], fr))]
    if len(seg) > 1:
        L.line(seg, col, w)
    return seg[-1]


def sc_bigpct(f, t, d, sp, ctx):
    col = farbe(sp.get("farbe", "rot"))
    f.pill(sp["pill"], 540, 330, farbe(sp.get("pill_farbe", "cyan")), 28, a=eo(prog(t, 0, 0.3)))
    a = back(prog(t, 0.15, 0.5))
    # Zähler
    x = eo(prog(t, 0.2, 0.9))
    v = lerp(0, sp["wert"], x)
    txt = ("−" if sp["wert"] < 0 else "+") + fmt_zahl(abs(v), 1) + " %"
    f.text(txt, 540, 600, sp.get("size", 230), col, "Black", glow=22, a=clamp(a), sc=0.8 + 0.2 * clamp(a))
    vals = ctx.serie(sp.get("serie", "tage7"))
    pts = spark_pts(vals, 230, 850, 760, 980)
    L = f.lay((200, 730, 880, 1010), 30)
    pe = draw_progress(L, pts, eo(prog(t, 0.5, 1.4)), col, 7)
    L.done(glow=10)
    L = f.lay((pe[0] - 20, pe[1] - 20, pe[0] + 20, pe[1] + 20), 20)
    L.ell(pe[0], pe[1], 11, fill=WHT, outline=col, w=4)
    L.done(glow=10)
    if sp.get("label"):
        f.text(sp["label"], 270, 1040, 24, GRY, "Bold", sp=1.5, a=0.9)


def sc_line(f, t, d, sp, ctx):
    f.text(sp.get("titel", "90 TAGE"), 220, 330, 34, (225, 232, 250), "ExtraBold", sp=1.5, a=eo(prog(t, 0, 0.3)))
    if sp.get("pill"):
        f.pill(sp["pill"], 840, 330, farbe(sp.get("pill_farbe", "rot")), 30, a=eo(prog(t, 0.1, 0.3)))
    vals = ctx.serie(sp.get("serie", "tage90"))
    lo, hi = min(vals), max(vals)
    X0, X1, Y0, Y1 = 150, 940, 470, 1080
    pts = spark_pts(vals, X0, X1, Y0, Y1, lo * 0.985, hi * 1.01)
    # Gitter
    L = f.lay((X0, Y0, X1, Y1), 30)
    for i in range(5):
        yy = lerp(Y0, Y1, i / 4)
        L.line([(X0, yy), (X1, yy)], (80, 110, 190), 1, 70)
    L.done(alpha=eo(prog(t, 0, 0.4)))
    x = eo(prog(t, 0.2, min(2.6, d * 0.75)))
    L = f.lay((X0, Y0, X1, Y1), 40)
    pe = draw_progress(L, pts, x, farbe(sp.get("farbe", "orange")), 6)
    L.done(glow=10)
    # Fläche
    n = len(pts)
    k = int(x * (n - 1))
    if k > 1:
        A = f.lay((X0, Y0, X1, Y1), 10)
        poly = pts[: k + 1] + [pts[k][0], Y1], [pts[0][0], Y1]
        A.poly(pts[: k + 1] + [(pts[k][0], Y1), (pts[0][0], Y1)], farbe(sp.get("farbe", "orange")), 38)
        A.done()
    # Marker Hoch
    if sp.get("hoch"):
        ih = int(np.argmax(vals))
        if x * (n - 1) >= ih:
            a = eo(prog(t, 0.2 + 2.6 * 0.75 * ih / (n - 1) * 0.0 + 1.2, 0.3))
            hx, hy = pts[ih]
            f.text(sp["hoch"], hx, hy - 34, 30, WHT, "ExtraBold", glow=6, a=a)
    L = f.lay((pe[0] - 20, pe[1] - 20, pe[0] + 20, pe[1] + 20), 20)
    L.ell(pe[0], pe[1], 12, fill=WHT, outline=farbe(sp.get("farbe", "orange")), w=4)
    L.done(glow=10)
    if sp.get("jetzt") and x > 0.97:
        a = eo(prog(t, 2.2, 0.3))
        f.text(sp["jetzt"], pe[0] - 20, pe[1] + 56, 38, RED if sp.get("rot", True) else GRN, "Black", glow=8, a=a, anchor="r")
    for i, tx in enumerate(sp.get("achse", [])):
        f.text(tx, lerp(X0 + 40, X1 - 40, i / max(1, len(sp["achse"]) - 1)), Y1 + 50, 24, GRY, "SemiBold", a=0.8)


def sc_rsi(f, t, d, sp, ctx):
    f.pill(sp.get("pill", "RSI (14)"), 540, 330, CY, 28, a=eo(prog(t, 0, 0.3)))
    v = sp["wert"]
    x = eo(prog(t, 0.15, 1.1))
    f.text(str(int(round(lerp(50, v, x)))), 540, 600, 270, WHT, "Black", glow=20, a=eo(prog(t, 0.1, 0.3)))
    # Skala
    X0, X1, Y = 150, 930, 860
    L = f.lay((X0, Y - 20, X1, Y + 20), 30)
    wd = X1 - X0
    segs = [(0, 0.3, CY), (0.3, 0.7, (46, 62, 120)), (0.7, 1.0, MAG)]
    for a0, a1, c in segs:
        L.rr(X0 + wd * a0 + 4, Y - 12, X0 + wd * a1 - 4, Y + 12, 12, fill=c)
    L.done(glow=8, alpha=eo(prog(t, 0.2, 0.4)))
    mx = X0 + wd * (lerp(50, v, x) / 100)
    L = f.lay((mx - 30, Y - 90, mx + 30, Y - 20), 20)
    L.poly([(mx - 20, Y - 60), (mx + 20, Y - 60), (mx, Y - 30)], WHT)
    L.done(glow=6)
    for val, tx in ((0, "0"), (30, "30"), (70, "70"), (100, "100")):
        f.text(tx, X0 + wd * val / 100, Y + 50, 22, GRY, "SemiBold", a=0.8)
    f.text("ÜBERVERKAUFT", X0 + 70, Y + 90, 20, CY, "Bold", sp=1, a=0.9)
    f.text("ÜBERKAUFT", X1 - 60, Y + 90, 20, MAG, "Bold", sp=1, a=0.9)


def sc_elliott(f, t, d, sp, ctx):
    f.text("ELLIOTT-WELLEN", 540, 330, 36, (200, 212, 245), "ExtraBold", sp=2, a=eo(prog(t, 0, 0.3)))
    pts = [tuple(p) for p in sp["punkte"]]
    L = f.lay((120, 400, 960, 1120), 40)
    if sp.get("zone"):
        z0, z1 = sp["zone"]["y"]
        a = eo(prog(t, 0.4, 0.4))
        L.rr(150, z0, 930, z1, 6, fill=(247, 147, 26), a=60 * a)
    L.done()
    seg = []
    n = len(pts)
    x = eo(prog(t, 0.2, min(2.4, d * 0.8)))
    k = x * (n - 1)
    for i in range(n - 1):
        fr = clamp(k - i)
        if fr <= 0:
            break
        a0, b0 = pts[i], pts[i + 1]
        c = GRN if b0[1] < a0[1] else RED
        L2 = f.lay((min(a0[0], b0[0]), min(a0[1], b0[1]), max(a0[0], b0[0]), max(a0[1], b0[1])), 40)
        L2.line([a0, (lerp(a0[0], b0[0], fr), lerp(a0[1], b0[1], fr))], c, 8)
        L2.done(glow=10)
    for i, p in enumerate(pts):
        if k >= i - 0.05:
            L3 = f.lay((p[0] - 20, p[1] - 20, p[0] + 20, p[1] + 20), 20)
            L3.ell(p[0], p[1], 11, fill=WHT, outline=GRN, w=3)
            L3.done(glow=8)
    for lab in sp.get("labels", []):
        a = eo(prog(t, lab.get("t", 1.0), 0.3))
        f.text(lab["text"], lab["x"], lab["y"], 36, farbe(lab.get("farbe", "gruen")), "ExtraBold", glow=6, a=a)
    if sp.get("zone"):
        f.text(sp["zone"]["text"], 540, sp["zone"]["y"][0] - 26, 22, ORG, "Bold", sp=1, a=eo(prog(t, 0.5, 0.3)))


def ring_pct(f, x, y, r, pct, col, a=1.0, x_anim=1.0):
    L = f.lay((x - r, y - r, x + r, y + r), 30)
    L.ell(x, y, r, outline=(40, 55, 110), w=14)
    ang = -90 + 360 * pct / 100 * x_anim
    L.arc(x, y, r, -90, ang, col, 14)
    L.done(glow=8, alpha=a)
    f.text(f"{int(round(pct * x_anim))} %", x, y, 50, WHT, "Black", a=a)


def sc_szenario(f, t, d, sp, ctx):
    col = farbe(sp["farbe"])
    a = eo(prog(t, 0, 0.35))
    X0, X1, Y0, Y1 = 130, 950, 480, 900
    L = f.lay((X0, Y0, X1, Y1), 40)
    L.rr(X0, Y0, X1, Y1, 28, fill=(10, 20, 55), outline=col, w=4)
    L.done(glow=14, alpha=a)
    f.pill(sp["pill"], 540, Y0, col, 26, a=a)
    ring_pct(f, 290, 650, 85, sp["prozent"], col, a=a, x_anim=eo(prog(t, 0.2, 0.9)))
    f.text(sp["z1"], 640, 625, 40, WHT, "Black", a=eo(prog(t, 0.3, 0.3)), glow=4)
    f.text(sp["z2"], 640, 680, 40, col, "Black", a=eo(prog(t, 0.45, 0.3)), glow=8)
    f.text(sp["fuss"], 540, 820, 28, (190, 205, 240), "SemiBold", a=eo(prog(t, 0.7, 0.3)))


def sc_ziele(f, t, d, sp, ctx):
    col = GRN if sp.get("richtung", "hoch") == "hoch" else RED
    f.pill(sp.get("pill", "ERSTE ZIELE"), 540, 330, farbe(sp.get("pill_farbe", "gruen" if col == GRN else "rot")), 28, a=eo(prog(t, 0, 0.3)))
    x = eo(prog(t, 0.1, 0.9))
    top, bot = 450, 1100
    ax = 260
    L = f.lay((ax - 60, top, ax + 60, bot), 40)
    if col == GRN:
        yh = lerp(bot, top, x)
        L.line([(ax, bot), (ax, yh + 40)], col, 22)
        L.poly([(ax - 46, yh + 60), (ax + 46, yh + 60), (ax, yh)], col)
    else:
        yh = lerp(top, bot, x)
        L.line([(ax, top), (ax, yh - 40)], col, 22)
        L.poly([(ax - 46, yh - 60), (ax + 46, yh - 60), (ax, yh)], col)
    L.done(glow=14)
    ys = [top + 120, top + 400] if col == GRN else [top + 200, top + 480]
    if col == GRN:
        ys = [top + 120, top + 420]
    for i, (lv, y) in enumerate(zip(sp["ziele"], ys)):
        a = eo(prog(t, 0.6 + 0.35 * i, 0.3))
        L = f.lay((400, y - 20, 950, y + 60), 20)
        L.dash((420, y + 46), (930, y + 46), col, 3)
        L.done(alpha=a)
        f.text(f"{fmt_zahl(lv, sp.get("nk", 0))} {sp.get("einheit", "$")}", 700, y, 62, WHT, "Black", glow=8, a=a)
        f.text(f"ZIEL {len(sp['ziele']) - i if col == GRN else i + 1}", 480, y + 78, 22, col, "Bold", sp=1, a=a)


def sc_level(f, t, d, sp, ctx):
    f.pill(sp["pill"], 540, 330, farbe(sp.get("pill_farbe", "cyan")), 28, a=eo(prog(t, 0, 0.3)))
    a = back(prog(t, 0.1, 0.5))
    f.text(sp["wert"], 540, 560, 130, WHT, "Black", glow=16, a=clamp(a), sc=0.85 + 0.15 * clamp(a))
    yl = 760
    L = f.lay((130, yl - 10, 950, yl + 10), 30)
    L.dash((140, yl), (940, yl), CY, 4)
    L.done(glow=6, alpha=eo(prog(t, 0.3, 0.4)))
    # aktueller Kurs
    cx = lerp(160, 540, eo(prog(t, 0.5, 0.8)))
    L = f.lay((cx - 20, yl + 120, cx + 20, yl + 180), 20)
    L.ell(cx, yl + 140, 13, fill=CY)
    L.done(glow=10)
    f.text(sp["jetzt"], cx + 60, yl + 140, 36, GRY, "Bold", a=eo(prog(t, 0.6, 0.3)), anchor="l")
    c = farbe(sp.get("farbe", "gruen"))
    a2 = eo(prog(t, 1.0, 0.4))
    L = f.lay((540 - 40, yl + 220, 540 + 40, yl + 300), 20)
    if sp.get("richtung", "hoch") == "hoch":
        L.poly([(500, yl + 285), (580, yl + 285), (540, yl + 225)], c)
    else:
        L.poly([(500, yl + 225), (580, yl + 225), (540, yl + 285)], c)
    L.done(glow=10, alpha=a2)
    f.text(sp["text"], 540, yl + 360, 58, c, "Black", glow=10, a=a2)


def sc_zone(f, t, d, sp, ctx):
    """Zielzone als Band im Chart-Ausschnitt + aktueller Kurs darunter."""
    f.pill(sp.get("pill", "ZIELZONE"), 540, 330, ORG, 28, a=eo(prog(t, 0, 0.3)))
    a = eo(prog(t, 0.1, 0.4))
    f.text(sp["zahlen"], 540, 520, 100, WHT, "Black", glow=14, a=a)
    L = f.lay((150, 640, 930, 1000), 30)
    L.rr(150, 700, 930, 800, 10, fill=ORG, a=45 * eo(prog(t, 0.3, 0.4)))
    L.line([(150, 700), (930, 700)], ORG, 3, 220)
    L.line([(150, 800), (930, 800)], ORG, 3, 220)
    L.done(glow=8)
    x = eo(prog(t, 0.6, 1.2))
    cy = lerp(740, sp.get("y_jetzt", 940), x)
    L = f.lay((520, 700, 560, 1000), 30)
    L.ell(540, cy, 14, fill=WHT, outline=RED, w=4)
    L.done(glow=12)
    f.text(sp["jetzt"], 580, cy, 40, RED, "Black", glow=8, a=eo(prog(t, 1.2, 0.3)), anchor="l")


def sc_marken(f, t, d, sp, ctx):
    f.text(sp.get("titel", "DIE MARKEN"), 540, 330, 44, WHT, "ExtraBold", sp=2, glow=6, a=eo(prog(t, 0, 0.3)))
    y = 470
    for i, row in enumerate(sp["zeilen"]):
        a = eo(prog(t, 0.2 + 0.2 * i, 0.3))
        hl = row.get("hl", False)
        c = farbe(row.get("farbe", "weiss"))
        yy = y + i * 120
        L = f.lay((150, yy - 45, 930, yy + 55), 20)
        if hl:
            L.rr(150, yy - 45, 930, yy + 45, 14, fill=c, a=40)
        L.line([(150, yy + 55), (930, yy + 55)], (80, 110, 190), 2, 110)
        L.done(alpha=a)
        f.text(row["preis"], 170, yy, 50 if hl else 44, c, "Black", glow=8 if hl else 0, a=a, anchor="l")
        f.text(row["text"], 910, yy, 26, c if hl else GRY, "Bold", sp=1.5, a=a, anchor="r")


def sc_warn(f, t, d, sp, ctx):
    p = back(prog(t, 0, 0.5))
    L = f.lay((380, 380, 700, 650), 40)
    L.poly([(540, 400), (690, 640), (390, 640)], RED)
    L.poly([(540, 450), (655, 625), (425, 625)], (14, 22, 52))
    L.done(glow=16, alpha=clamp(p))
    f.text("!", 540, 560, 120, RED, "Black", glow=10, a=clamp(p))
    f.text(sp["z1"], 540, 800, 66, WHT, "Black", glow=10, a=eo(prog(t, 0.3, 0.3)))
    f.text(sp["z2"], 540, 900, 70, RED, "Black", glow=14, a=eo(prog(t, 0.5, 0.3)))
    f.text(sp.get("z3", ""), 540, 1000, 30, GRY, "SemiBold", sp=1, a=eo(prog(t, 0.7, 0.3)))


def sc_vs(f, t, d, sp, ctx):
    f.spr(blob_sprite(150), 540, 560, a=eo(prog(t, 0, 0.4)), sc=0.8 + 0.2 * back(prog(t, 0, 0.5)))
    f.text(sp["frage"], 540, 900, 70, WHT, "Black", glow=10, a=eo(prog(t, 0.25, 0.3)))
    f.pill(sp["a"], 540, 1010, GRN, 36, a=eo(prog(t, 0.5, 0.3)))
    f.text("VS", 540, 1080, 28, WHT, "Bold", a=eo(prog(t, 0.6, 0.3)))
    f.pill(sp["b"], 540, 1150, RED, 36, a=eo(prog(t, 0.7, 0.3)))


def sc_final(f, t, d, sp, ctx):
    f.text(sp["z1"], 540, 400, 64, WHT, "Black", glow=10, a=eo(prog(t, 0, 0.3)))
    if sp.get("z2"):
        f.text(sp["z2"], 540, 490, 70, CY, "Black", glow=14, a=eo(prog(t, 0.15, 0.3)))
    for i, (txt, c) in enumerate(zip(sp["pills"], (GRN, RED, CY))):
        a = back(prog(t, 0.4 + 0.3 * i, 0.4))
        y = 650 + i * 120
        wd = 640
        L = f.lay((540 - wd / 2, y - 45, 540 + wd / 2, y + 45), 30)
        L.rr(540 - wd / 2, y - 42, 540 + wd / 2, y + 42, 42, fill=DARK, outline=c, w=3)
        L.ell(540 - wd / 2 + 46, y, 14, fill=c)
        L.done(glow=8, alpha=clamp(a))
        f.text(txt, 540 - wd / 2 + 90, y, 34, WHT, "ExtraBold", a=clamp(a), anchor="l")
    if sp.get("stempel"):
        a = eo(prog(t, 1.6, 0.4))
        L = f.lay((200, 1020, 880, 1110), 30)
        L.rr(220, 1030, 860, 1100, 10, fill=(60, 10, 30), outline=RED, w=4)
        L.done(glow=8, alpha=a)
        f.text(sp["stempel"], 540, 1065, 34, RED, "ExtraBold", sp=1.5, a=a)


_B = {}


def sc_bild(f, t, d, sp, ctx):
    """Chart-Ausschnitt (Bilddatei) mit hervorgehobenen Marken; Marken-y in Pixeln des Originalbilds."""
    x0, y0, x1, y1 = sp.get("ausschnitt") or (0, 0) + Image.open(sp["datei"]).size
    hoehe = min(930.0, 960.0 * (y1 - y0) / (x1 - x0))
    k = hoehe / (y1 - y0)
    breite = (x1 - x0) * k
    key = (sp["datei"], x0, y0, x1, y1)
    if key not in _B:
        im = Image.open(sp["datei"]).convert("RGBA").crop((x0, y0, x1, y1))
        _B[key] = im.resize((int(breite * S), int(hoehe * S)), Image.LANCZOS)
    im = _B[key]
    f.pill(sp.get("pill", "TAGESCHART · TRADINGVIEW"), 540, 255, CY, 26, a=eo(prog(t, 0, 0.3)))
    links, oben = 540 - breite / 2, 300
    f.spr((im, im.width / 2, im.height / 2), 540, oben + hoehe / 2, a=eo(prog(t, 0, 0.35)))
    if sp.get("zone"):
        za, zb = (oben + (v - y0) * k for v in sp["zone"]["y"])
        L = f.lay((links, za, links + breite, zb), 20)
        L.rr(links, za, links + breite, zb, 4, fill=ORG, a=75)
        L.done(alpha=eo(prog(t, 0.5, 0.4)))
        f.text(sp["zone"]["text"], links + 20, (za + zb) / 2, 36, YEL, "Black", glow=8, a=eo(prog(t, 0.8, 0.3)), anchor="l")
    for i, m in enumerate(sp.get("marken", [])):
        y = oben + (m["y"] - y0) * k
        c = farbe(m.get("farbe", "gelb"))
        a = eo(prog(t, 0.6 + 0.4 * i, 0.3))
        L = f.lay((links, y - 4, links + breite, y + 4), 20)
        L.dash((links, y), (links + breite - 80, y), c, 5)
        L.done(glow=8, alpha=a)
        f.text(m["text"], links + 20, y + m.get("dy", -30), 36, c, "Black", glow=8, a=a, anchor="l")


def sc_domino(f, t, d, sp, ctx):
    """Szenario-Kette: Marken erscheinen nacheinander wie Dominosteine, mit Stoß-Effekt."""
    col = GRN if sp.get("richtung", "runter") == "hoch" else RED
    f.pill(sp.get("pill", "DOMINO-SZENARIO"), 540, 300, col, 30, a=eo(prog(t, 0, 0.3)))
    stufen = sp["stufen"]
    n = len(stufen)
    schritt = min(1.1, max(0.35, (d - 0.8) / max(1, n)))
    for i, st in enumerate(stufen):
        j = n - 1 - i if col == GRN else i
        t0 = 0.15 + schritt * i
        a = eo(prog(t, t0, 0.22))
        if a <= 0:
            continue
        y = 470 + j * 210
        stoss = math.sin((t - t0) * 40) * 18 * max(0.0, 1 - (t - t0) / 0.45)
        x0, x1 = 160 + j * 30 + stoss, 860 + j * 30 + stoss
        letzte = i == n - 1
        L = f.lay((x0 - 20, y - 90, x1 + 20, y + 90), 30)
        L.rr(x0, y - 78, x1, y + 78, 24, fill=DARK, outline=col, w=7 if letzte else 3)
        L.done(glow=18 if letzte else 8, alpha=a)
        f.text(st["preis"], (x0 + x1) / 2, y - 18, 74, WHT, "Black", glow=10, a=a, sc=1.12 - 0.12 * a)
        f.text(st["text"], (x0 + x1) / 2, y + 45, 28, col, "ExtraBold", sp=1.5, a=a)


def sc_chartmarken(f, t, d, sp, ctx):
    """v3: Kurslinie läuft, danach werden Marken/Zonen direkt IM Chart eingezeichnet (nacheinander)."""
    f.text(sp.get("titel", "90 TAGE"), 130, 330, 30, (225, 232, 250), "ExtraBold", sp=1.5, a=eo(prog(t, 0, 0.3)), anchor="l")
    if sp.get("pill"):
        f.pill(sp["pill"], 900, 330, farbe(sp.get("pill_farbe", "cyan")), 28, a=eo(prog(t, 0.1, 0.3)))
    vals = ctx.serie(sp.get("serie", "tage90"))
    marken = sp.get("marken", [])
    lo = min([min(vals)] + [m["y"] for m in marken]); hi = max([max(vals)] + [m["y"] for m in marken])
    X0, X1, Y0, Y1 = 130, 830, 470, 1130
    lo, hi = lo * 0.97, hi * 1.02
    pts = spark_pts(vals, X0, X1, Y0, Y1, lo, hi)
    col = farbe(sp.get("farbe", "weiss"))
    x = eo(prog(t, 0.1, sp.get("lauf", 1.4)))
    L = f.lay((X0, Y0, X1 + 200, Y1), 40)
    pe = draw_progress(L, pts, x, col, 6)
    L.done(glow=8)
    yy = lambda v: lerp(Y1, Y0, (v - lo) / (hi - lo + 1e-9))
    t0 = sp.get("marken_ab", 1.7)
    for i, m in enumerate(marken):
        c = farbe(m.get("farbe", "gelb"))
        a = eo(prog(t, t0 + 0.55 * i, 0.3))
        if a <= 0:
            continue
        y = yy(m["y"])
        wl = (X1 + 20 - X0) * eo(prog(t, t0 + 0.55 * i, 0.45))
        L = f.lay((X0, y - 6, X1 + 20, y + 6), 20)
        L.dash((X0, y), (X0 + wl, y), c, 5)
        L.done(glow=8, alpha=a)
        f.text(m["text"], X1 + 36, y, 30, c, "Black", glow=6, a=a, anchor="l")
        if m.get("sub"):
            f.text(m["sub"], X1 + 36, y + 34, 20, GRY, "Bold", a=a, anchor="l")
    L = f.lay((pe[0] - 20, pe[1] - 20, pe[0] + 20, pe[1] + 20), 20)
    L.ell(pe[0], pe[1], 12, fill=WHT, outline=col, w=4)
    L.done(glow=10)
    if sp.get("jetzt") and x > 0.97:
        f.text(sp["jetzt"], pe[0] - 18, pe[1] + 54, 36, farbe(sp.get("jetzt_farbe", "rot")), "Black", glow=8,
               a=eo(prog(t, 1.5, 0.3)), anchor="r")


def haken(L, x, y, c, w=12):
    L.line([(x - 26, y + 2), (x - 6, y + 24), (x + 32, y - 26)], c, w)


def sc_treffer(f, t, d, sp, ctx):
    """v3: Trefferquote – frühere Marke gegen den tatsächlichen Kurs geprüft (Haken / offen)."""
    f.pill(sp.get("pill", "TREFFERCHECK"), 540, 330, CY, 28, a=eo(prog(t, 0, 0.3)))
    f.text(sp.get("titel", ""), 540, 430, 40, WHT, "ExtraBold", sp=1.5, a=eo(prog(t, 0.1, 0.3)))
    for i, r in enumerate(sp["zeilen"]):
        t0 = 0.5 + 0.9 * i
        a = eo(prog(t, t0, 0.3))
        y = 600 + i * 270
        ok = r.get("ok", False)
        nein = ok == "nein"
        ok = ok is True
        c = GRN if ok else (RED if nein else YEL)
        L = f.lay((110, y - 100, 970, y + 100), 30)
        L.rr(130, y - 95, 950, y + 95, 26, fill=DARK, outline=c, w=5 if ok else 3)
        L.done(glow=14 if ok else 6, alpha=a)
        f.text(r["text"], 180, y - 40, 36, WHT, "Black", a=a, anchor="l")
        f.text(r["detail"], 180, y + 30, 28, GRY, "Bold", a=a, anchor="l")
        cx = 845
        L = f.lay((cx - 60, y - 60, cx + 60, y + 60), 20)
        if ok:
            hp = prog(t, t0 + 0.35, 0.35)
            L.ell(cx, y, 52, outline=GRN, w=6, a=255 * eo(hp))
            if hp > 0:
                pa, pb, pc = (cx - 26, y + 2), (cx - 6, y + 24), (cx + 32, y - 26)
                if hp < 0.5:
                    k = hp / 0.5; L.line([pa, (lerp(pa[0], pb[0], k), lerp(pa[1], pb[1], k))], GRN, 12)
                else:
                    k = (hp - 0.5) / 0.5; L.line([pa, pb, (lerp(pb[0], pc[0], k), lerp(pb[1], pc[1], k))], GRN, 12)
        elif nein:
            xp = eo(prog(t, t0 + 0.35, 0.35))
            L.ell(cx, y, 52, outline=RED, w=6, a=255 * xp)
            L.line([(cx - 24, y - 24), (cx + 24, y + 24)], RED, 10, 255 * xp)
            L.line([(cx + 24, y - 24), (cx - 24, y + 24)], RED, 10, 255 * xp)
        else:
            L.ell(cx, y, 52, outline=YEL, w=5, a=255 * eo(prog(t, t0 + 0.35, 0.3)))
            L.dash((cx - 22, y), (cx + 22, y), YEL, 8, on=8, off=6)
        L.done(glow=10, alpha=a)
    if sp.get("fuss"):
        f.text(sp["fuss"], 540, 600 + len(sp["zeilen"]) * 270 + 20, 46, GRN, "Black", glow=12,
               a=eo(prog(t, 0.5 + 0.9 * len(sp["zeilen"]), 0.35)))


SZENEN = {"chartmarken": sc_chartmarken, "treffer": sc_treffer, "domino": sc_domino, "bild": sc_bild, "hook": sc_hook, "mascot": sc_mascot, "save": sc_save, "bigpct": sc_bigpct, "line": sc_line,
          "rsi": sc_rsi, "elliott": sc_elliott, "szenario": sc_szenario, "ziele": sc_ziele, "level": sc_level,
          "zone": sc_zone, "marken": sc_marken, "warn": sc_warn, "vs": sc_vs, "final": sc_final}


# ------------------------------------------------------------------ Untertitel (Karaoke)
UN = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7,
      "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15,
      "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19}
TENS = {"zwanzig": 20, "dreißig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}


def _lt100(s):
    if s == "":
        return 0
    if s in UN:
        return UN[s]
    if s in TENS:
        return TENS[s]
    if "und" in s:
        u, t = s.split("und", 1)
        if u in UN and t in TENS:
            return UN[u] + TENS[t]
    return None


def _lt1000(s):
    if "hundert" in s:
        a, b = s.split("hundert", 1)
        h = 1 if a == "" else _lt100(a)
        r = _lt100(b)
        if h is None or r is None:
            return None
        return h * 100 + r
    return _lt100(s)


def de_zahl(w):
    w = w.lower()
    if w in ("eins", "ein", "eine") or len(w) < 4 and w not in UN:
        return UN.get(w)
    if "tausend" in w:
        a, b = w.split("tausend", 1)
        l = 1 if a == "" else _lt1000(a)
        r = _lt1000(b) if b else 0
        if l is None or r is None:
            return None
        return l * 1000 + r
    return _lt1000(w)


def anzeige_einheiten(woerter):
    """Wörter -> Anzeige-Einheiten (Ziffern, $, %), Index des ersten Wortes bleibt erhalten."""
    ein = []
    for i, w in enumerate(woerter):
        roh = w.get("raw", w["w"])
        satz_ende = bool(re.search(r"[.!?:]$", roh)) or roh.endswith(",")
        k = re.sub(r"[.,:;]+$", "", roh)
        frage = k.endswith("?") or k.endswith("!")
        base = k.rstrip("?!")
        low = base.lower()
        if low == "dollar" and ein and ein[-1]["zahl"]:
            ein[-1]["txt"] += " $"
            ein[-1]["ende"] = satz_ende
            continue
        if low == "prozent" and ein and ein[-1]["zahl"]:
            ein[-1]["txt"] += " %"
            ein[-1]["ende"] = satz_ende
            continue
        if low == "komma" and ein and ein[-1]["zahl"] and i + 1 < len(woerter):
            ein[-1]["txt"] += ","          # "drei Komma acht" -> "3,8"
            continue
        n = de_zahl(low) if low not in ("ein", "eine") else None
        if n is not None and ein and ein[-1]["txt"].endswith(","):
            ein[-1]["txt"] += str(n)
            ein[-1]["ende"] = satz_ende
            continue
        if n is not None:
            txt = fmt_zahl(n)
            ein.append(dict(i=i, txt=txt, zahl=True, ende=satz_ende))
        else:
            ein.append(dict(i=i, txt=base.upper() + ("?" if k.endswith("?") else "!" if k.endswith("!") else ""),
                            zahl=False, ende=satz_ende))
        ein[-1]["ende"] = satz_ende
    return ein


FUNK = {"DER", "DIE", "DAS", "UND", "ODER", "IST", "IM", "DEM", "EIN", "EINE", "ES", "ZU", "VON", "BIS", "BEI", "AUF", "MIT", "NUR", "ALSO", "SCHON", "NOCH"}


def chunks(woerter, speed):
    ein = anzeige_einheiten(woerter)
    ch, cur = [], []
    for e in ein:
        cur.append(e)
        laenge = sum(len(x["txt"]) for x in cur)
        if e["ende"] or len(cur) >= 3 or laenge > 17:
            if not e["ende"] and len(cur) > 1 and cur[-1]["txt"] in FUNK:
                rest = [cur.pop()]
                ch.append(cur)
                cur = rest
            else:
                ch.append(cur)
                cur = []
    if cur:
        ch.append(cur)
    res = []
    for k, c in enumerate(ch):
        t0 = woerter[c[0]["i"]]["t"] / speed
        res.append((t0, " ".join(x["txt"] for x in c)))
    return res


def caption(f, t, ch):
    cur = None
    for t0, txt in ch:
        if t0 <= t + 0.02:
            cur = (t0, txt)
        else:
            break
    if not cur:
        return
    t0, txt = cur
    p = back(prog(t, t0, 0.18))
    size = 64
    while tbreite(txt, size, "Black") > 820 and size > 36:
        size -= 4
    wichtig = re.search(r"\d|%|PROZENT|TAUSEND|CRASH|REKORD|ACHTUNG|NIE|ALLE", txt.upper())
    f.text(txt, 515, 1300, size, YEL if wichtig else CY, "Black", glow=12, a=clamp(p * 1.4), sc=0.9 + 0.1 * clamp(p))


# ------------------------------------------------------------------ Kontext / Daten
class Ctx:
    def __init__(s, prices):
        s.p = [x[1] for x in prices]

    def serie(s, name):
        if name == "tage90":
            return s.p
        if name == "tage7":
            return s.p[-14:]
        if name == "tage24":
            return s.p[-9:]
        return s.p


# ------------------------------------------------------------------ Rendern
G = {}


def init(story, prices, speed, woerter):
    G["bg"] = make_bg()
    G["story"] = story
    G["ctx"] = Ctx(prices)
    G["ch"] = chunks(woerter, speed) if woerter else []
    G["szenen"] = story["_szenen"]
    G["dauer"] = story["_dauer"]
    G["kamera"] = story.get("_kamera", True)


def frame_bei(t_abs):
    """Bild zum absoluten Zeitpunkt."""
    starts = G["szenen"]
    idx = 0
    for i, (s0, sp) in enumerate(starts):
        if t_abs >= s0 - 1e-6:
            idx = i
    s0, sp = starts[idx]
    d = (starts[idx + 1][0] if idx + 1 < len(starts) else G["dauer"]) - s0
    f = F(G["bg"])
    # Erste Szene = Cover: ab dem allerersten Bild fertig aufgebaut (TikTok nimmt Bild 0 als Vorschau)
    vorlauf = 3.0 if idx == 0 else 0.0
    SZENEN[sp["typ"]](f, t_abs - s0 + vorlauf, d + vorlauf, sp, G["ctx"])
    if G.get("kamera", True) and idx > 0:
        f.im = kamera(f.im, t_abs - s0, d, idx)
    header(f, t_abs)
    if G["story"].get("quelle"):
        f.text(G["story"]["quelle"], 540, 1790, 21, GRY, "SemiBold", a=0.85)
    caption(f, t_abs, G["ch"])
    return f.im


def kamera(im, t, d, idx):
    """v2: langsamer Push-in über die Szene + kurzer Punch beim Schnitt; Richtung wechselt je Szene."""
    z = 1.0 + 0.035 * clamp(t / max(d, 0.1)) + 0.06 * (1 - eo(clamp(t / 0.28)))
    if z <= 1.001:
        return im
    w, h = im.size
    cw, chh = w / z, h / z
    dx = (w - cw) * (0.35 if idx % 2 else 0.65)
    dy = (h - chh) * 0.5
    return im.crop((int(dx), int(dy), int(dx + cw), int(dy + chh))).resize((w, h), Image.BILINEAR)


def render_range(args):
    n0, n1, pfad = args
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}", "-r", str(FPS),
           "-i", "-", "-vf", f"scale={W}:{H}:flags=lanczos", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
           "-pix_fmt", "yuv420p", pfad]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for n in range(n0, n1):
        im = frame_bei(n / FPS).convert("RGB")
        p.stdin.write(im.tobytes())
    p.stdin.close()
    p.wait()
    return pfad


def pad_musik(dauer, pfad, bpm=100):
    """Hintergrundmusik: einfacher Beat (Kick, Clap, Hi-Hat, Bass, Arpeggio, Fläche), Am-F-C-G, selbst erzeugt."""
    sr = 44100
    n = int(dauer * sr) + sr
    sig = np.zeros(n)
    rng = np.random.default_rng(7)
    beat = 60.0 / bpm
    prog = [(110.00, (220.00, 261.63, 329.63)), (87.31, (174.61, 220.00, 261.63)),
            (130.81, (196.00, 261.63, 329.63)), (98.00, (196.00, 246.94, 293.66))]

    def add(start, wave):
        i = int(start * sr)
        if i < n:
            m = min(len(wave), n - i)
            sig[i:i + m] += wave[:m]

    def env(length, decay):
        t = np.arange(int(length * sr)) / sr
        return t, np.exp(-t / decay)

    tk, ek = env(0.30, 0.09)
    kick = np.sin(2 * np.pi * (45 * tk + 75 * 0.04 * (1 - np.exp(-tk / 0.04)))) * ek * 0.9
    th, eh = env(0.06, 0.015)
    tc, ec = env(0.18, 0.05)
    for b in range(int(dauer / beat) + 2):
        t0 = b * beat
        root, chord = prog[(b // 4) % 4]
        if b % 2 == 0:
            add(t0, kick)
        else:
            x = rng.standard_normal(len(tc))
            add(t0, (x - np.convolve(x, np.ones(8) / 8, "same")) * ec * 0.16)
        for off, amp in ((0.0, 0.06), (beat / 2, 0.10)):
            add(t0 + off, np.diff(rng.standard_normal(len(th)), prepend=0) * eh * amp)
        for k in range(2):
            tb, eb = env(beat / 2, 0.16)
            add(t0 + k * beat / 2, (np.sin(2 * np.pi * root * tb) + 0.4 * np.sin(4 * np.pi * root * tb)) * eb * 0.32)
            f = chord[(2 * b + k) % 3] * 2
            tp, ep = env(beat * 0.9, 0.12)
            add(t0 + k * beat / 2, (np.sin(2 * np.pi * f * tp) + 0.3 * np.sin(4 * np.pi * f * tp)) * ep * 0.10)
        if b % 4 == 0:
            L = beat * 4
            tl = np.arange(int(L * sr)) / sr
            e = np.minimum(1, tl / 0.4) * np.minimum(1, (L - tl) / 0.4)
            add(t0, sum(np.sin(2 * np.pi * f * tl) + 0.25 * np.sin(4 * np.pi * f * tl + 0.5) for f in chord) * e * 0.06)
    sig = sig[:int(dauer * sr)]
    t = np.arange(len(sig)) / sr
    sig *= np.clip(np.minimum(t / 0.8, (dauer - t) / 2.0), 0, 1)
    sig = np.clip(sig / (np.sqrt(np.mean(sig ** 2)) + 1e-9) * 0.1, -0.95, 0.95)
    st = np.stack([sig, sig], 1)
    import wave
    with wave.open(pfad, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((st * 32767).astype("<i2").tobytes())


def sfx_spur(dauer, starts, pfad):
    """v2: Whoosh bei jedem Szenenwechsel, tiefer Impact bei Enthüllungen (bigpct/warn/szenario/ziele/domino/final)."""
    sr = 44100
    n = int(dauer * sr) + sr
    sig = np.zeros(n)
    rng = np.random.default_rng(11)
    L = int(0.32 * sr)
    tw = np.arange(L) / sr
    noise = rng.standard_normal(L)
    # Bandpass-ähnlich: Differenz zweier gleitender Mittel, Hüllkurve an/ab
    lp1 = np.convolve(noise, np.ones(3) / 3, "same")
    lp2 = np.convolve(noise, np.ones(24) / 24, "same")
    whoosh = (lp1 - lp2) * np.sin(np.pi * np.clip(tw / 0.32, 0, 1)) ** 2 * 0.35
    Li = int(0.5 * sr)
    ti = np.arange(Li) / sr
    impact = (np.sin(2 * np.pi * (55 * ti + 60 * 0.05 * (1 - np.exp(-ti / 0.05)))) * np.exp(-ti / 0.16) * 0.7
              + rng.standard_normal(Li) * np.exp(-ti / 0.02) * 0.15)
    for i, (t0, sp) in enumerate(starts):
        if i == 0:
            continue
        a = int(max(0, t0 - 0.18) * sr)
        m = min(L, n - a)
        sig[a:a + m] += whoosh[:m]
        if sp.get("typ") in ("bigpct", "warn", "szenario", "ziele", "domino", "final"):
            b = int(t0 * sr)
            m = min(Li, n - b)
            sig[b:b + m] += impact[:m]
    sig = np.clip(sig[:int(dauer * sr)], -0.95, 0.95)
    st = np.stack([sig, sig], 1)
    import wave
    with wave.open(pfad, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((st * 32767).astype("<i2").tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--story", required=True)
    ap.add_argument("--daten", required=True)
    ap.add_argument("--stimme")
    ap.add_argument("--woerter")
    ap.add_argument("--text", help="Sprechertext (Zeichensetzung für Untertitel)")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--aus", default="out.mp4")
    ap.add_argument("--still", help="Zeiten in s, kommagetrennt")
    ap.add_argument("--musik", type=float, default=0.30, help="Lautstärke Musikbett vor Ducking (0 = aus)")
    ap.add_argument("--sfx", type=float, default=0.55, help="Lautstärke Soundeffekte (0 = aus)")
    ap.add_argument("--ohne-kamera", action="store_true", help="v1-Verhalten ohne Kamerabewegung")
    a = ap.parse_args()

    story = json.load(open(a.story, encoding="utf-8"))
    prices = json.load(open(a.daten))["prices"]
    woerter = json.load(open(a.woerter, encoding="utf-8"))["woerter"] if a.woerter else []
    if a.text and woerter:
        tok = open(a.text, encoding="utf-8").read().split()
        if len(tok) == len(woerter):
            for w_, tk in zip(woerter, tok):
                w_["raw"] = tk
        else:
            print("! Text und Wortzeiten passen nicht zusammen:", len(tok), len(woerter))
    speed = a.speed
    # Szenenstarts: "wort" = Index im Wortstrom, sonst "t" in Sekunden
    starts = []
    for sp in story["szenen"]:
        if "wort" in sp:
            t0 = woerter[sp["wort"]]["t"] / speed if sp["wort"] > 0 else 0.0
        else:
            t0 = sp["t"]
        starts.append((round(t0, 3), sp))
    ende = (woerter[-1]["t"] + woerter[-1]["d"]) / speed + story.get("nachlauf", 1.4)
    story["_szenen"], story["_dauer"] = starts, ende
    story["_kamera"] = not a.ohne_kamera
    init(story, prices, speed, woerter)

    if a.still:
        ts = [float(x) for x in a.still.split(",")]
        sw = int(os.environ.get('STILL_W', 360)); sh = sw * 16 // 9
        ims = [frame_bei(t).convert("RGB").resize((sw, sh)) for t in ts]
        sheet = Image.new("RGB", (sw * len(ims), sh))
        for i, im in enumerate(ims):
            sheet.paste(im, (sw * i, 0))
        sheet.save(a.aus)
        print("Standbilder:", a.aus, "| Dauer", round(ende, 1), "s | Szenen", len(starts))
        return

    nfr = int(ende * FPS)
    k = 4
    bounds = [int(nfr * i / k) for i in range(k + 1)]
    tmp = tempfile.mkdtemp()
    jobs = [(bounds[i], bounds[i + 1], os.path.join(tmp, f"teil{i}.mp4")) for i in range(k)]
    with Pool(2, initializer=init, initargs=(story, prices, speed, woerter)) as pool:
        teile = pool.map(render_range, jobs)
    liste = os.path.join(tmp, "l.txt")
    open(liste, "w").write("".join(f"file '{p}'\n" for p in teile))
    bild = os.path.join(tmp, "bild.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", liste, "-c", "copy", bild], check=True)
    # Ton
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", bild]
    if a.stimme:
        mus = os.path.join(tmp, "pad.wav")
        pad_musik(ende, mus)
        fx = os.path.join(tmp, "sfx.wav")
        sfx_spur(ende, starts, fx)
        cmd += ["-i", a.stimme, "-i", mus, "-i", fx, "-filter_complex",
                f"[1:a]atempo={speed},aresample=44100,aformat=channel_layouts=stereo,apad,asplit=2[v][vk];"
                f"[2:a]volume={a.musik}[m0];[m0][vk]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[m];"
                f"[3:a]volume={a.sfx}[s];[v][m][s]amix=inputs=3:duration=first:normalize=0,"
                f"loudnorm=I=-14:TP=-2:LRA=11,alimiter=limit=0.75:level=false[a]", "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-t", f"{ende:.3f}", "-movflags", "+faststart", a.aus]
    else:
        cmd += ["-c", "copy", a.aus]
    subprocess.run(cmd, check=True)
    print("Fertig:", a.aus, round(ende, 1), "s")


if __name__ == "__main__":
    main()
