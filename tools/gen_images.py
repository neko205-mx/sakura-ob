#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Procedural illustration generator for the "Sakura OB · 花信" obblog theme.

Every image under sakura-ob/assets/images/ is drawn from scratch with Pillow
and NumPy (gradients, shape masks, gaussian blur, soft light stamps). Nothing
is downloaded or copied from any upstream theme. The generator is
deterministic (fixed seeds) and can be re-run at any time:

    PYTHONPATH=$HOME/.local/lib/python3.13/site-packages python3 tools/gen_images.py
    PYTHONPATH=$HOME/.local/lib/python3.13/site-packages python3 tools/gen_images.py hero-spring favicon

Outputs (sakura-ob/assets/images/)
    hero-spring.webp    2160x1260  <= 450 KB   bright spring seaside, blossom branch, coastal tram
    hero-sea.webp       2160x1260  <= 450 KB   daytime coast, headland + lighthouse, torii islet
    hero-night.webp     2160x1260  <= 450 KB   dusk coast, stars, crescent moon, lit shore
    default-cover.webp  1600x1000  <= 250 KB   neutral cover (sky, hills, sea horizon)
    avatar.webp          400x400   <=  60 KB   friendly illustrated cat avatar
    favicon.png           64x64    <=   8 KB   sakura mark on a pink rounded square
"""

import io
import math
import os
import sys
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "sakura-ob", "assets", "images")
SEED = 20260321

LANCZOS = Image.Resampling.LANCZOS
BICUBIC = Image.Resampling.BICUBIC
KB = 1024


# ===========================================================================
# colour + gradient helpers
# ===========================================================================
def rgb(value):
    """'#rrggbb' (or an existing array) -> float32 RGB in 0..1."""
    if isinstance(value, np.ndarray):
        return value.astype(np.float32)
    s = value.lstrip("#")
    return np.array([int(s[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def _stops(stops):
    pos = np.array([p for p, _ in stops], dtype=np.float32)
    cols = np.stack([rgb(c) for _, c in stops]).astype(np.float32)
    return pos, cols


def vgrad(stops, h):
    """Vertical multi-stop gradient over the full height -> (h, 1, 3)."""
    pos, cols = _stops(stops)
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    out = np.empty((h, 3), dtype=np.float32)
    for c in range(3):
        out[:, c] = np.interp(ys, pos, cols[:, c])
    return out[:, None, :]


def vgrad_range(y0, y1, c0, c1, h):
    """Two-colour vertical gradient mapped onto pixel rows y0..y1 -> (h, 1, 3)."""
    ys = np.linspace(0.0, h - 1, h, dtype=np.float32)
    t = np.clip((ys - y0) / max(1.0, float(y1 - y0)), 0.0, 1.0)[:, None]
    return rgb(c0)[None, :] * (1.0 - t) + rgb(c1)[None, :] * t


def vgrad_stops(y0, y1, stops, h):
    """Vertical gradient mapped onto pixel rows y0..y1 with internal stops [(t, '#hex')]."""
    ys = np.linspace(0.0, h - 1, h, dtype=np.float32)
    t = np.clip((ys - y0) / max(1.0, float(y1 - y0)), 0.0, 1.0)
    pos, cols = _stops(stops)
    out = np.empty((h, 3), dtype=np.float32)
    for c in range(3):
        out[:, c] = np.interp(t, pos, cols[:, c])
    return out[:, None, :]


def hgrad_range(x0, x1, c0, c1, w):
    """Two-colour horizontal gradient mapped onto pixel columns x0..x1 -> (1, w, 3)."""
    xs = np.linspace(0.0, w - 1, w, dtype=np.float32)
    t = np.clip((xs - x0) / max(1.0, float(x1 - x0)), 0.0, 1.0)[:, None]
    return (rgb(c0)[None, :] * (1.0 - t) + rgb(c1)[None, :] * t)[None, :, :]


def diag_grad(w, h, stops, angle_deg=45.0):
    """Diagonal linear gradient across the canvas -> (h, w, 3)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(angle_deg)
    t = (xx / w) * math.cos(a) + (yy / h) * math.sin(a)
    t = (t - t.min()) / (t.max() - t.min())
    pos, cols = _stops(stops)
    out = np.empty((h, w, 3), dtype=np.float32)
    for c in range(3):
        out[..., c] = np.interp(t, pos, cols[:, c])
    return out


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


# ===========================================================================
# canvas / mask helpers
# ===========================================================================
def blur_mask(im, radius):
    if radius and radius > 0.05:
        return im.filter(ImageFilter.GaussianBlur(radius))
    return im


class Canvas:
    """Float RGBA canvas with straight alpha (0..1)."""

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.a = np.zeros((self.h, self.w, 4), dtype=np.float32)

    def over(self, color, alpha=1.0, opacity=1.0):
        """Alpha-composite `color` (constant, (h,3) or (h,w,3)) using alpha (scalar, uint8 or float)."""
        col = np.asarray(color, dtype=np.float32)
        if col.ndim == 1:
            col = col[None, None, :]
        elif col.ndim == 2:
            col = col[:, None, :]
        if np.ndim(alpha) == 0:
            a = np.full((self.h, self.w, 1), float(alpha) * opacity, dtype=np.float32)
        else:
            arr = alpha
            if arr.dtype == np.uint8:
                a = arr.astype(np.float32) * (opacity / 255.0)
            else:
                a = arr.astype(np.float32) * opacity
            a = a[..., None]
        dst_rgb = self.a[..., :3]
        da = self.a[..., 3:4]
        oa = a + da * (1.0 - a)
        self.a[..., :3] = (col * a + dst_rgb * da * (1.0 - a)) / np.maximum(oa, 1e-6)
        self.a[..., 3:4] = oa

    def draw(self, fn, blur=0.0):
        """Run fn(ImageDraw) on a fresh L mask; returns the (optionally blurred) uint8 array."""
        im = Image.new("L", (self.w, self.h), 0)
        fn(ImageDraw.Draw(im))
        return np.asarray(blur_mask(im, blur))

    def rgba_image(self):
        return Image.fromarray(np.clip(self.a * 255.0 + 0.5, 0, 255).astype(np.uint8))


class Glow:
    """Additive light buffer (stars, glints, halos) blended with a screen operation."""

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.a = np.zeros((self.h, self.w, 3), dtype=np.float32)

    def add(self, cx, cy, rx, ry, color, amount, px=2.0, py=2.0):
        if rx <= 0 or ry <= 0 or amount <= 0:
            return
        hx = rx * (8.0 ** (1.0 / px))
        hy = ry * (8.0 ** (1.0 / py))
        x0 = max(0, int(math.floor(cx - hx)))
        x1 = min(self.w, int(math.ceil(cx + hx)) + 1)
        y0 = max(0, int(math.floor(cy - hy)))
        y1 = min(self.h, int(math.ceil(cy + hy)) + 1)
        if x1 <= x0 or y1 <= y0:
            return
        xs = (np.arange(x0, x1, dtype=np.float32) - cx) / rx
        ys = (np.arange(y0, y1, dtype=np.float32) - cy) / ry
        prof = np.exp(-(np.abs(xs)[None, :] ** px) - (np.abs(ys)[:, None] ** py)) * amount
        self.a[y0:y1, x0:x1] += prof[..., None] * rgb(color)

    def screen(self, base, mask=None, gain=1.0):
        a = self.a if gain == 1.0 else self.a * gain
        if mask is not None:
            a = a * mask[..., None]
        base[:] = 1.0 - (1.0 - base) * (1.0 - np.clip(a, 0.0, 1.0))


def blur_arr(arr, radius):
    if radius <= 0.05:
        return arr
    return np.asarray(Image.fromarray(arr).filter(ImageFilter.GaussianBlur(radius)))


def and_mask(a, b):
    return ((a.astype(np.uint16) * b.astype(np.uint16)) // 255).astype(np.uint8)


def shift_mask(m, dx=0, dy=0):
    """Translate a mask by (dx, dy) pixels (positive dx -> right, positive dy -> down)."""
    out = np.zeros_like(m)
    H, W = m.shape
    xs0, xs1 = max(0, dx), min(W, W + dx)
    ys0, ys1 = max(0, dy), min(H, H + dy)
    if xs1 > xs0 and ys1 > ys0:
        out[ys0:ys1, xs0:xs1] = m[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx]
    return out


def edge_rim(m, dx=0, dy=0, blur=0.0):
    """Strip along the edge of a mask: set where m is set but its shifted copy is not."""
    s = shift_mask(m, dx, dy)
    r = np.clip(m.astype(np.int16) - s.astype(np.int16), 0, 255).astype(np.uint8)
    return blur_arr(r, blur) if blur else r


def ridge_mask(cv, profile, x0, x1, y_bottom, n=700):
    """Silhouette mask under a height profile function (normalised coords)."""
    xs = np.linspace(x0, x1, n)
    pts = [(float(x) * cv.w, float(profile(float(x))) * cv.h) for x in xs]
    pts.append((x1 * cv.w, y_bottom * cv.h))
    pts.append((x0 * cv.w, y_bottom * cv.h))
    return cv.draw(lambda d: d.polygon(pts, fill=255))


def strip_mask(cv, top_fn, bot_fn, x0=-0.02, x1=1.02, n=460, blur=0.0):
    """Mask of the band between two profile functions."""
    xs = np.linspace(x0, x1, n)
    pts = [(float(x) * cv.w, float(top_fn(float(x))) * cv.h) for x in xs]
    pts += [(float(x) * cv.w, float(bot_fn(float(x))) * cv.h) for x in xs[::-1]]
    return cv.draw(lambda d: d.polygon(pts, fill=255), blur=blur)


def catmull_rom(pts, samples=14):
    """Smooth curve through control points (pixel coords)."""
    p = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = (np.array(p[i - 1], np.float64), np.array(p[i], np.float64),
                          np.array(p[i + 1], np.float64), np.array(p[i + 2], np.float64))
        for j in range(samples):
            t = j / samples
            t2, t3 = t * t, t * t * t
            q = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                       + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            out.append((float(q[0]), float(q[1])))
    out.append((float(pts[-1][0]), float(pts[-1][1])))
    return out


def draw_tapered(d, pts, w0, w1, fill=255, samples=14):
    """Tapered smooth stroke along pixel-space control points (overlapping discs)."""
    path = catmull_rom(pts, samples)
    n = len(path)
    for i, (x, y) in enumerate(path):
        t = i / max(1, n - 1)
        r = (w0 * (1.0 - t) + w1 * t) * 0.5
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def blit_premultiplied(base, layer, cx, cy, angle=0.0, opacity=1.0):
    """Composite a PIL RGBA layer (centre at cx, cy), optionally rotated, onto RGB float base."""
    arr = np.asarray(layer, dtype=np.float32) / 255.0
    pm = np.concatenate([arr[..., :3] * arr[..., 3:4], arr[..., 3:4]], axis=-1)
    im = Image.fromarray(np.clip(pm * 255.0 + 0.5, 0, 255).astype(np.uint8))
    if abs(angle) > 1e-4:
        im = im.rotate(angle, resample=BICUBIC, expand=True)
    r = np.asarray(im, dtype=np.float32) / 255.0
    h, w = r.shape[:2]
    x0 = int(round(cx - w / 2.0))
    y0 = int(round(cy - h / 2.0))
    H, W = base.shape[:2]
    sx0, sy0 = max(0, -x0), max(0, -y0)
    sx1, sy1 = min(w, W - x0), min(h, H - y0)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    sub = r[sy0:sy1, sx0:sx1]
    dst = base[y0 + sy0:y0 + sy1, x0 + sx0:x0 + sx1]
    dst[:] = dst * (1.0 - sub[..., 3:4] * opacity) + sub[..., :3] * opacity


# ===========================================================================
# resampling / saving
# ===========================================================================
def downsample(arr, w, h):
    """High-quality float32 downsample of a 2D channel (LANCZOS)."""
    arr = np.ascontiguousarray(arr, dtype=np.float32)
    im = Image.fromarray(arr)
    return np.asarray(im.resize((w, h), LANCZOS), dtype=np.float32)


def downsample_rgb(arr, w, h):
    return np.clip(np.stack([downsample(arr[..., c], w, h) for c in range(3)], axis=-1), 0.0, 1.0)


def downsample_rgba(arr, w, h):
    """Alpha-aware downsample (premultiplied), returns straight-alpha RGBA in 0..1."""
    a = arr[..., 3]
    pm = [downsample(arr[..., c] * a, w, h) for c in range(3)]
    al = np.clip(downsample(a, w, h), 0.0, 1.0)
    rgb_out = np.stack(pm, axis=-1) / np.maximum(al[..., None], 1e-5)
    return np.concatenate([np.clip(rgb_out, 0.0, 1.0), al[..., None]], axis=-1)


def dither_u8(arr, seed):
    """Quantise float 0..1 to uint8 with triangular dither (~0.8 LSB) to kill banding."""
    rng = np.random.default_rng(seed)
    h, w = arr.shape[:2]
    n = (rng.random((h, w, 1), dtype=np.float32) - rng.random((h, w, 1), dtype=np.float32)) * (0.8 / 255.0)
    return np.clip((arr + n) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def finish_rgb(cv, W, H, seed):
    arr = downsample_rgb(cv.a[..., :3], W, H)
    return Image.fromarray(dither_u8(arr, seed))


def save_webp(im, path, cap):
    """Save WebP with the highest quality (78..84) that fits under `cap` bytes."""
    chosen = None
    for q in (84, 83, 82, 81, 80, 79, 78, 76, 74):
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=q, method=6)
        data = buf.getvalue()
        chosen = (q, data)
        if len(data) <= cap:
            break
    q, data = chosen
    with open(path, "wb") as fh:
        fh.write(data)
    return q, len(data)


def save_png(im, path, cap):
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    data = buf.getvalue()
    with open(path, "wb") as fh:
        fh.write(data)
    return 100, len(data)


# ===========================================================================
# shared illustration elements
# ===========================================================================
def paint_cloud(cv, blobs, lit="#FFFDF9", shade="#C9D8EA", blur_r=0.006, opacity=0.95,
                rim=0.35, rim_span=0.55):
    """Soft cumulus cloud from overlapping ellipses: lit top, shaded base, bright rim."""
    W, H = cv.w, cv.h

    def fn(d):
        for (x, y, rx, ry) in blobs:
            d.ellipse([(x - rx) * W, (y - ry) * H, (x + rx) * W, (y + ry) * H], fill=255)

    a = cv.draw(fn, blur=blur_r * W).astype(np.float32) * (opacity / 255.0)
    y0 = min(b[1] - b[3] for b in blobs)
    y1 = max(b[1] + b[3] for b in blobs)
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)
    t = np.clip((ys - (y0 + 0.10 * (y1 - y0))) / (0.90 * (y1 - y0)), 0.0, 1.0)[:, None, None]
    col = rgb(lit)[None, None, :] * (1.0 - t) + rgb(shade)[None, None, :] * t
    cv.over(col, a)
    if rim > 0:
        k = np.clip(1.0 - (ys - y0) / (rim_span * (y1 - y0)), 0.0, 1.0)[:, None]
        cv.over(rgb("#FFFFFF"), a * k * rim)
    return a


def water_streaks(cv, rng, y0, y1, n, x0, x1, len0, len1, thick, blur_r, value_range=(120, 255)):
    """Mask with n soft horizontal dashes (len in W units, thick in H units)."""
    W, H = cv.w, cv.h

    def fn(d):
        for _ in range(n):
            t = rng.random()
            y = y0 + (y1 - y0) * (t ** 0.85)
            x = rng.uniform(x0, x1)
            ln = (len0 + (len1 - len0) * t) * rng.uniform(0.55, 1.25)
            th = thick * (0.7 + 0.6 * t)
            d.rounded_rectangle([(x - ln) * W, (y - th) * H, (x + ln) * W, (y + th) * H],
                                radius=max(1.0, th * H), fill=int(rng.uniform(*value_range)))

    return cv.draw(fn, blur=blur_r)


def draw_blossom(cv, cx, cy, r, rng, lobes="#FBD6E2", base="#F5B3C8", center="#F3C15E",
                 dots="#E88AA6", alpha=1.0):
    """Five-petal sakura blossom with notched (heart-shaped) petals; coords in pixels."""
    rot = rng.uniform(0, 2 * math.pi / 5)
    W, H = cv.w, cv.h
    m_lobe = Image.new("L", (W, H), 0)
    dl = ImageDraw.Draw(m_lobe)
    m_base = Image.new("L", (W, H), 0)
    db = ImageDraw.Draw(m_base)
    for k in range(5):
        a = rot + k * 2 * math.pi / 5
        ca, sa = math.cos(a), math.sin(a)
        bx, by = cx + 0.40 * r * ca, cy + 0.40 * r * sa
        db.ellipse([bx - 0.36 * r, by - 0.36 * r, bx + 0.36 * r, by + 0.36 * r], fill=255)
        for sgn in (-1.0, 1.0):
            lx = cx + r * (0.74 * ca - sgn * 0.25 * sa)
            ly = cy + r * (0.74 * sa + sgn * 0.25 * ca)
            dl.ellipse([lx - 0.335 * r, ly - 0.335 * r, lx + 0.335 * r, ly + 0.335 * r], fill=255)
    cv.over(rgb(base), np.asarray(m_base), alpha)
    cv.over(rgb(lobes), np.asarray(m_lobe), alpha)
    m_c = Image.new("L", (W, H), 0)
    dc = ImageDraw.Draw(m_c)
    dc.ellipse([cx - 0.20 * r, cy - 0.20 * r, cx + 0.20 * r, cy + 0.20 * r], fill=255)
    cv.over(rgb(center), np.asarray(m_c), alpha)
    m_d = Image.new("L", (W, H), 0)
    dd = ImageDraw.Draw(m_d)
    for k in range(5):
        a = rot + (k + 0.5) * 2 * math.pi / 5
        px_, py_ = cx + 0.36 * r * math.cos(a), cy + 0.36 * r * math.sin(a)
        dd.ellipse([px_ - 0.055 * r, py_ - 0.055 * r, px_ + 0.055 * r, py_ + 0.055 * r], fill=255)
    dd.ellipse([cx - 0.07 * r, cy - 0.07 * r, cx + 0.07 * r, cy + 0.07 * r], fill=255)
    cv.over(rgb(dots), np.asarray(m_d), alpha)


def draw_gull(d, x, y, s, fill=255):
    """Tiny distant gull (two shallow wing arcs). x, y, s in pixels; s = half wingspan."""
    w = max(2, int(s * 0.24))
    d.arc([x - 2 * s, y - 0.42 * s, x, y + 0.72 * s], 180, 360, fill=fill, width=w)
    d.arc([x, y - 0.42 * s, x + 2 * s, y + 0.72 * s], 180, 360, fill=fill, width=w)


def draw_blades(d, rng, x_px, y_px, h_px, n, spread_px, w_px, lean=0.35, fill=255):
    """Clump of tapered grass blades growing upward from (x_px, y_px)."""
    for _ in range(n):
        dx = rng.uniform(-spread_px, spread_px)
        hh = h_px * rng.uniform(0.5, 1.0)
        lx = dx + lean * hh * rng.uniform(-0.7, 0.7) + dx * 0.5
        x0 = x_px + dx
        pts = [(x0 - w_px, y_px), (x0 + w_px, y_px),
               (x0 + lx * 0.45 + w_px * 0.55, y_px - hh * 0.55), (x0 + lx, y_px - hh)]
        d.polygon(pts, fill=fill)


def draw_sakura_tree(cv, rng, x, base_y, height, crown_r, alpha=1.0, trunk="#6B5560",
                     dark="#EC9DB9", mid="#F6B7CC", light="#FCDCE6"):
    """Blossom tree: tapered trunk + branches + crisp layered crown blobs (normalised coords)."""
    W, H = cv.w, cv.h
    bx, by = x * W, base_y * H
    cr = crown_r * W
    cy = by - height * H + cr * 0.72
    seed = int(x * 100000)

    def fn_trunk(d):
        r2 = np.random.default_rng(seed + 7)
        mid_y = (by + cy) * 0.5 + cr * 0.15
        draw_tapered(d, [(bx, by + 4), (bx + r2.uniform(-0.0015, 0.0015) * W, mid_y), (bx + r2.uniform(-0.002, 0.002) * W, cy)],
                     0.0042 * W, 0.0020 * W)
        draw_tapered(d, [(bx, mid_y), (bx - cr * 0.38, mid_y - cr * 0.30), (bx - cr * 0.60, cy - cr * 0.15)],
                     0.0024 * W, 0.0011 * W)
        draw_tapered(d, [(bx, mid_y + cr * 0.05), (bx + cr * 0.38, mid_y - cr * 0.40), (bx + cr * 0.62, cy - cr * 0.25)],
                     0.0024 * W, 0.0011 * W)

    cv.over(rgb(trunk), cv.draw(fn_trunk, blur=0.0003 * W), alpha)

    def crown(scale, dx, dy, n, off, rmin, rmax, spread):
        def fn(d):
            r2 = np.random.default_rng(seed + off)
            for i in range(n):
                a = 2 * math.pi * (i + r2.uniform(-0.3, 0.3)) / n
                rr = r2.uniform(0.25, 1.0) * spread * cr
                cx_ = bx + dx * cr + math.cos(a) * rr * 1.15
                cy_ = cy + dy * cr + math.sin(a) * rr * 0.78
                br = cr * scale * r2.uniform(rmin, rmax)
                d.ellipse([cx_ - br, cy_ - br * 0.92, cx_ + br, cy_ + br * 0.92], fill=255)
        return fn

    cv.over(rgb(dark), cv.draw(crown(1.00, 0.00, 0.12, 10, 1, 0.34, 0.48, 0.62), blur=0.0010 * W), alpha)
    cv.over(rgb(mid), cv.draw(crown(0.82, 0.10, -0.10, 9, 2, 0.32, 0.46, 0.56), blur=0.0009 * W), alpha)
    cv.over(rgb(light), cv.draw(crown(0.55, 0.22, -0.26, 8, 3, 0.30, 0.44, 0.48), blur=0.0008 * W), alpha * 0.95)

    def sparkle(d):
        r2 = np.random.default_rng(seed + 4)
        for _ in range(12):
            a = r2.uniform(0, 2 * math.pi)
            rr = r2.uniform(0.1, 0.75) * cr
            cx_ = bx + 0.15 * cr + math.cos(a) * rr * 1.1
            cy_ = cy - 0.12 * cr + math.sin(a) * rr * 0.7
            br = cr * r2.uniform(0.05, 0.09)
            d.ellipse([cx_ - br, cy_ - br, cx_ + br, cy_ + br], fill=255)

    cv.over(rgb("#FFF0F5"), cv.draw(sparkle, blur=0.0006 * W), alpha * 0.8)


# ===========================================================================
# 1. hero-spring.webp  -  bright spring seaside with a coastal tram
# ===========================================================================
def make_tram():
    """Side view of a small cream-and-coral seaside tram -> (Canvas, wheel_cy)."""
    L = 824
    pad = 46
    lw = L + 2 * pad
    x0, x1 = float(pad), float(pad + L)
    roof_top = 60
    body_top, body_bot = 90, 240
    under_bot = 264
    wheel_cy, wheel_r = 262, 30
    lh = int(wheel_cy + wheel_r + pad + 12)
    cv = Canvas(lw, lh)

    # soft ground shadow
    cv.over(rgb("#213C4C"),
            cv.draw(lambda d: d.ellipse([x0 + 6, wheel_cy + 8, x1 - 6, wheel_cy + 44], fill=255), blur=11), 0.26)

    # wheels
    wxs = (x0 + 112, x0 + 210, x0 + 614, x0 + 712)
    cv.over(rgb("#33364A"), cv.draw(lambda d: [d.ellipse([wx - wheel_r, wheel_cy - wheel_r,
                                                         wx + wheel_r, wheel_cy + wheel_r], fill=255) for wx in wxs], blur=0.8))
    cv.over(rgb("#5B6176"), cv.draw(lambda d: [d.ellipse([wx - 22, wheel_cy - 22, wx + 22, wheel_cy + 22], fill=255)
                                               for wx in wxs], blur=0.8))
    cv.over(rgb("#B6BBC9"), cv.draw(lambda d: [d.ellipse([wx - 10, wheel_cy - 10, wx + 10, wheel_cy + 10], fill=255)
                                               for wx in wxs], blur=0.8))

    # undercarriage + equipment boxes
    cv.over(rgb("#4A4E60"), cv.draw(lambda d: d.rounded_rectangle([x0 + 18, body_bot - 2, x1 - 18, under_bot], radius=8, fill=255)))
    cv.over(rgb("#3A3E50"), cv.draw(lambda d: (d.rounded_rectangle([x0 + 60, under_bot - 18, x0 + 150, under_bot + 2], radius=4, fill=255),
                                                 d.rounded_rectangle([x0 + 650, under_bot - 18, x0 + 730, under_bot + 2], radius=4, fill=255))), 0.95)

    # roof
    m_roof = cv.draw(lambda d: d.rounded_rectangle([x0 + 8, roof_top, x1 - 8, body_top + 12], radius=20, fill=255))
    cv.over(vgrad_range(roof_top, body_top + 12, "#95A3B5", "#6E7D91", lh), m_roof)
    cv.over(rgb("#C6D0DB"), and_mask(m_roof, cv.draw(lambda d: d.rounded_rectangle([x0 + 24, roof_top + 4, x1 - 24, roof_top + 13], radius=5, fill=255))), 0.55)
    cxm = (x0 + x1) / 2.0
    cv.over(rgb("#647388"), cv.draw(lambda d: d.rounded_rectangle([cxm - 54, roof_top - 13, cxm + 54, roof_top + 8], radius=7, fill=255), blur=0.6))
    cv.over(rgb("#93A1B2"), cv.draw(lambda d: d.rounded_rectangle([cxm - 44, roof_top - 9, cxm + 44, roof_top - 4], radius=2, fill=255), blur=0.6), 0.75)

    # body
    m_body = cv.draw(lambda d: d.rounded_rectangle([x0, body_top, x1, body_bot], radius=24, fill=255))
    cv.over(vgrad_range(body_top, body_bot, "#FFFCF6", "#F2E5D5", lh), m_body)
    # teal belt under the roof
    cv.over(rgb("#7FC0C6"), and_mask(m_body, cv.draw(lambda d: d.rectangle([x0, body_top + 6, x1, body_top + 14], fill=255))), 0.95)
    # coral skirt + cream pinstripe
    cv.over(vgrad_range(body_bot - 42, body_bot, "#F6A8B4", "#EE8F9F", lh),
            and_mask(m_body, cv.draw(lambda d: d.rectangle([x0, body_bot - 42, x1, body_bot], fill=255))))
    cv.over(rgb("#FFFDF8"), and_mask(m_body, cv.draw(lambda d: d.rectangle([x0, body_bot - 49, x1, body_bot - 43], fill=255))), 0.9)
    # subtle bottom shade of the cream body
    cv.over(rgb("#E9D9C6"), and_mask(m_body, cv.draw(lambda d: d.rectangle([x0, body_bot - 58, x1, body_bot - 49], fill=255), blur=3)), 0.35)

    # door + windows
    door = (x0 + 28, body_top + 16, x0 + 132, body_bot - 6)
    wins = [(x0 + 160 + i * 152, body_top + 18, x0 + 160 + i * 152 + 118, body_top + 100) for i in range(4)]
    endw = (x1 - 64, body_top + 18, x1 - 22, body_top + 100)

    def fn_frames(d):
        d.rounded_rectangle(list(door), radius=12, outline=255, width=4)
        for w in wins:
            d.rounded_rectangle(list(w), radius=13, outline=255, width=4)
        d.rounded_rectangle(list(endw), radius=11, outline=255, width=4)

    cv.over(rgb("#E0D0BD"), and_mask(m_body, cv.draw(fn_frames, blur=0.6)), 0.8)

    def fn_glass(d):
        d.rounded_rectangle([door[0] + 10, door[1] + 8, door[2] - 10, door[3] - 54], radius=9, fill=255)
        for w in wins:
            d.rounded_rectangle(list(w), radius=11, fill=255)
        d.rounded_rectangle(list(endw), radius=9, fill=255)

    m_glass = cv.draw(fn_glass, blur=0.8)
    cv.over(vgrad_stops(body_top + 16, body_top + 104, [(0.0, "#46627F"), (0.55, "#658AA7"), (1.0, "#8FB3CA")], lh), m_glass)

    def fn_glint(d):
        for w in wins:
            xa, ya, xb, yb = w
            ww, hh = xb - xa, yb - ya
            for (f0, wd) in ((0.50, 0.11), (0.84, 0.055)):
                xs_ = xa + ww * f0
                d.polygon([(xs_, ya), (xs_ + ww * wd, ya), (xs_ + ww * wd - hh * 0.45, yb), (xs_ - hh * 0.45, yb)], fill=255)

    cv.over(rgb("#FFFFFF"), and_mask(m_glass, cv.draw(fn_glint)), 0.19)
    # door handle + window sill line
    cv.over(rgb("#8D7F72"), cv.draw(lambda d: d.rounded_rectangle([door[0] + 16, door[1] + 66, door[0] + 22, door[1] + 96], radius=3, fill=255), blur=0.6), 0.85)

    # lights set into the coral skirt
    g = Glow(cv.w, cv.h)
    g.add(x1 - 26, body_bot - 21, 30, 30, "#FFE7A0", 0.85)
    cv.over(rgb("#FFF3C4"), cv.draw(lambda d: d.ellipse([x1 - 38, body_bot - 33, x1 - 14, body_bot - 9], fill=255), blur=0.7))
    cv.over(rgb("#F27F7F"), cv.draw(lambda d: d.ellipse([x0 + 10, body_bot - 31, x0 + 28, body_bot - 13], fill=255), blur=0.7))
    g.screen(cv.a[..., :3])
    return cv, wheel_cy


def draw_hero_spring():
    W, H, S = 2160, 1260, 2
    cv = Canvas(W * S, H * S)
    rng = np.random.default_rng(SEED + 11)
    X = lambda v: v * cv.w
    Y = lambda v: v * cv.h
    HORIZON = 0.645

    # ---------------------------------------------------------------- sky
    cv.over(vgrad([
        (0.000, "#5FA6E0"), (0.120, "#78B8E8"), (0.260, "#93C8EE"),
        (0.400, "#AED6F2"), (0.500, "#C7E2F2"), (0.570, "#DFEBEA"),
        (0.615, "#F4E9E0"), (0.650, "#FBE4DA"), (0.690, "#FCE3D9"),
    ], cv.h), 1.0)

    g = Glow(cv.w, cv.h)
    g.add(X(0.705), Y(0.140), 0.46 * cv.w, 0.42 * cv.h, "#FFF0D2", 0.30, 2.0, 2.0)
    g.add(X(0.705), Y(0.140), 0.17 * cv.w, 0.17 * cv.w, "#FFF5DC", 0.26, 2.0, 2.0)
    g.add(X(0.705), Y(0.140), 0.050 * cv.w, 0.050 * cv.w, "#FFFFFF", 0.62, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g

    # -------------------------------------------------------------- clouds
    def fn_wisp(d):
        for (x, y, rx, ry, v) in [(0.36, 0.105, 0.150, 0.011, 120), (0.50, 0.080, 0.105, 0.008, 95),
                                  (0.42, 0.140, 0.085, 0.007, 90), (0.57, 0.165, 0.070, 0.006, 80)]:
            d.ellipse([X(x - rx), Y(y - ry), X(x + rx), Y(y + ry)], fill=v)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_wisp, blur=0.014 * cv.w), 0.75)

    # cumulus banks hugging the left and right edges (centre stays calm)
    paint_cloud(cv, [(0.030, 0.352, 0.112, 0.040), (-0.005, 0.330, 0.072, 0.050), (0.072, 0.318, 0.062, 0.052),
                     (0.128, 0.336, 0.050, 0.036), (0.168, 0.358, 0.040, 0.022), (0.040, 0.296, 0.046, 0.040)],
                lit="#FFFEFA", shade="#C7D8EB", blur_r=0.0065, opacity=0.96, rim=0.35)
    paint_cloud(cv, [(0.935, 0.298, 0.118, 0.048), (1.012, 0.282, 0.075, 0.056), (0.882, 0.280, 0.060, 0.050),
                     (0.830, 0.304, 0.050, 0.032), (0.782, 0.318, 0.032, 0.018), (0.962, 0.258, 0.040, 0.036)],
                lit="#FFFEF8", shade="#C9D9EB", blur_r=0.0065, opacity=0.96, rim=0.40)
    # small far clouds sitting low on the horizon
    paint_cloud(cv, [(0.610, 0.574, 0.056, 0.013), (0.640, 0.565, 0.032, 0.019), (0.584, 0.568, 0.028, 0.015)],
                lit="#FFFDF8", shade="#D9E3EE", blur_r=0.0045, opacity=0.85, rim=0.3)
    paint_cloud(cv, [(0.872, 0.584, 0.052, 0.011), (0.900, 0.576, 0.028, 0.015)],
                lit="#FFFDF8", shade="#DCE5EE", blur_r=0.004, opacity=0.8, rim=0.3)

    # ----------------------------------------------------------- mountains
    def far_profile(x):
        h = (0.026 * math.exp(-((x - 0.03) / 0.08) ** 2) + 0.022 * math.exp(-((x - 0.27) / 0.06) ** 2)
             + 0.016 * math.exp(-((x - 0.47) / 0.055) ** 2) + 0.030 * math.exp(-((x - 0.70) / 0.075) ** 2)
             + 0.024 * math.exp(-((x - 0.93) / 0.07) ** 2))
        h += 0.0035 * math.sin(x * 41.0 + 0.6) + 0.002 * math.sin(x * 97.0)
        return HORIZON + 0.003 - h

    def near_profile(x):
        h = 0.112 * math.exp(-((x - 0.145) / 0.082) ** 2) + 0.056 * math.exp(-((x - 0.965) / 0.072) ** 2)
        h += 0.004 * math.sin(x * 27.0 + 0.5) * math.exp(-((x - 0.15) / 0.12) ** 2)
        return HORIZON + 0.004 - h

    m_far = ridge_mask(cv, far_profile, -0.02, 1.02, HORIZON + 0.004)
    cv.over(vgrad([(0.590, "#A7C0DC"), (0.618, "#BCD1E5"), (0.650, "#DDE7EE")], cv.h), m_far, 0.95)

    m_near = ridge_mask(cv, near_profile, -0.02, 1.02, HORIZON + 0.005)
    cv.over(vgrad([(0.530, "#8EABCB"), (0.575, "#A1BAD6"), (0.615, "#C2D3E3"), (0.652, "#DDE6EE")], cv.h), m_near, 0.97)
    # sunlit right-facing rim of the near hill
    cv.over(rgb("#EDF1F5"), edge_rim(m_near, dx=int(0.007 * cv.w), blur=0.002 * cv.w), 0.38)
    # tiny trees along the hill ridge
    def fn_trees(d):
        r2 = np.random.default_rng(SEED + 12)
        for _ in range(16):
            x = r2.uniform(0.055, 0.235)
            y = near_profile(x) - 0.002
            rr = r2.uniform(0.0022, 0.0034) * cv.w
            d.ellipse([X(x) - rr, Y(y) - rr * 1.9, X(x) + rr, Y(y) + rr * 0.6], fill=255)
    cv.over(rgb("#7D9BBD"), cv.draw(fn_trees, blur=0.0009 * cv.w), 0.8)

    # soft haze where hills meet the sea
    cv.over(rgb("#FFF1E6"), cv.draw(lambda d: d.ellipse([X(-0.2), Y(0.628), X(1.2), Y(0.654)], fill=255), blur=0.012 * cv.w), 0.34)

    # ----------------------------------------------------------------- sea
    sea_rect = cv.draw(lambda d: d.rectangle([0, Y(HORIZON), cv.w, cv.h], fill=255))
    cv.over(vgrad([(0.645, "#CDE7EC"), (0.680, "#A7D2DE"), (0.740, "#83BED1"), (0.820, "#63A7C1"), (1.0, "#4C90AC")], cv.h), sea_rect)

    # sun glints on the water (masked to the sea)
    gl = Glow(cv.w, cv.h)
    for _ in range(190):
        t = rng.random() ** 1.6
        y = HORIZON + 0.004 + t * 0.21
        spread = 0.012 + 0.060 * t
        x = 0.705 + rng.normal(0.0, spread)
        ln = (0.006 + 0.032 * t) * rng.uniform(0.5, 1.3)
        th = 0.0012 + 0.0024 * t
        gl.add(X(x), Y(y), ln * cv.w, th * cv.h, "#FFF7E4", rng.uniform(0.25, 0.85) * (1.0 - 0.5 * t), 2.0, 2.0)
    for _ in range(110):
        t = rng.random()
        y = HORIZON + 0.006 + t * 0.21
        x = rng.uniform(-0.02, 1.02)
        ln = (0.003 + 0.014 * t) * rng.uniform(0.5, 1.2)
        gl.add(X(x), Y(y), ln * cv.w, (0.0010 + 0.0014 * t) * cv.h, "#FFFFFF", rng.uniform(0.12, 0.40), 2.0, 2.0)
    gl.add(X(0.705), Y(HORIZON + 0.006), 0.22 * cv.w, 0.010 * cv.h, "#FFF8E8", 0.45, 2.0, 2.0)
    gl.screen(cv.a[..., :3], mask=sea_rect.astype(np.float32) / 255.0)
    del gl

    # soft swell streaks
    cv.over(rgb("#FFFFFF"), and_mask(sea_rect, water_streaks(cv, rng, 0.655, 0.86, 46, 0.0, 1.0, 0.02, 0.075, 0.0016, 0.002 * cv.w)), 0.16)
    cv.over(rgb("#2F7594"), and_mask(sea_rect, water_streaks(cv, rng, 0.658, 0.86, 38, 0.0, 1.0, 0.02, 0.085, 0.0018, 0.0025 * cv.w)), 0.14)

    # tiny sailboat near the horizon
    def fn_boat(d):
        bx, by = X(0.465), Y(HORIZON + 0.006)
        d.polygon([(bx - 0.014 * cv.w, by), (bx + 0.014 * cv.w, by), (bx + 0.010 * cv.w, by + 0.007 * cv.h), (bx - 0.010 * cv.w, by + 0.007 * cv.h)], fill=255)
    cv.over(rgb("#33566F"), cv.draw(fn_boat), 0.9)
    cv.over(rgb("#FFFDF6"), cv.draw(lambda d: d.polygon([(X(0.466), Y(0.606)), (X(0.466), Y(0.650)), (X(0.484), Y(0.650))], fill=255)), 0.95)
    cv.over(rgb("#F2EADF"), cv.draw(lambda d: d.polygon([(X(0.462), Y(0.616)), (X(0.462), Y(0.650)), (X(0.448), Y(0.650))], fill=255)), 0.9)

    # ------------------------------------------------- embankment + railway
    def track_y(x):
        t = min(1.0, max(0.0, (x - 0.10) / 0.90))
        s = t * t * (3.0 - 2.0 * t)
        return 0.876 - 0.094 * (s ** 1.12)

    def emb_top(x):
        return track_y(x) - 0.040

    # embankment fill with a gradient relative to its top edge
    xs = np.linspace(0.0, 1.0, cv.w, dtype=np.float32)
    top_line = np.array([emb_top(float(x)) for x in xs], dtype=np.float32)[None, :]
    yy = np.linspace(0.0, 1.0, cv.h, dtype=np.float32)[:, None]
    delta = yy - top_line
    estops = [(0.000, "#97C088"), (0.004, "#A9CF98"), (0.011, "#C6D5A8"),
              (0.019, "#E7D6BB"), (0.050, "#F2E3CC"), (0.110, "#ECD8BD"), (0.220, "#E2CBAE")]
    pos = np.array([p for p, _ in estops], np.float32)
    cols = np.stack([rgb(c) for _, c in estops])
    emb_grad = np.empty((cv.h, cv.w, 3), np.float32)
    for c in range(3):
        emb_grad[..., c] = np.interp(delta, pos, cols[:, c])
    del delta, top_line
    m_emb = strip_mask(cv, emb_top, lambda x: 1.03, x0=-0.02, x1=1.02)
    cv.over(emb_grad, m_emb)
    del emb_grad

    # darker grass lip along the top edge
    cv.over(rgb("#78A873"), strip_mask(cv, lambda x: emb_top(x) - 0.0005, lambda x: emb_top(x) + 0.0028, blur=0.0009 * cv.w), 0.55)

    # sandy texture: soft drifts, pebbles and little grass clumps on the embankment
    def fn_drifts(d):
        r2 = np.random.default_rng(SEED + 19)
        for _ in range(46):
            x = r2.uniform(-0.05, 1.05)
            y = r2.uniform(0.0, 1.0)
            y = track_y(x) + 0.045 + (1.0 - track_y(x) - 0.045) * (y ** 0.8)
            ln = r2.uniform(0.03, 0.11)
            th = r2.uniform(0.002, 0.006)
            d.ellipse([X(x - ln), Y(y - th), X(x + ln), Y(y + th)], fill=int(r2.uniform(60, 150)))
    m_drifts = cv.draw(fn_drifts, blur=0.005 * cv.w)
    cv.over(rgb("#FBEFDC"), and_mask(m_emb, m_drifts), 0.55)
    cv.over(rgb("#CDB394"), and_mask(m_emb, shift_mask(m_drifts, dy=int(0.006 * cv.h))), 0.30)

    def fn_pebbles(d):
        r2 = np.random.default_rng(SEED + 20)
        for _ in range(190):
            x = r2.uniform(-0.01, 1.01)
            t = r2.random() ** 0.7
            y = track_y(x) + 0.040 + (1.02 - track_y(x) - 0.040) * t
            rr = (0.0006 + 0.0016 * t) * r2.uniform(0.7, 1.3) * cv.w
            d.ellipse([X(x) - rr, Y(y) - rr * 0.62, X(x) + rr, Y(y) + rr * 0.62], fill=int(r2.uniform(90, 230)))
    m_peb = cv.draw(fn_pebbles, blur=0.0005 * cv.w)
    cv.over(rgb("#C4AB8C"), and_mask(m_emb, m_peb), 0.55)
    cv.over(rgb("#FBF0DF"), and_mask(m_emb, shift_mask(m_peb, dx=int(0.0007 * cv.w), dy=int(-0.0008 * cv.h))), 0.40)

    # ballast bed + its soft shadow on the sand
    cv.over(rgb("#8C7A62"), strip_mask(cv, lambda x: track_y(x) + 0.022, lambda x: track_y(x) + 0.036, blur=0.004 * cv.w), 0.24)
    m_ballast = strip_mask(cv, lambda x: track_y(x) - 0.021, lambda x: track_y(x) + 0.023)
    cv.over(vgrad_range(Y(0.76), Y(0.90), "#E0CDB3", "#C1A88B", cv.h), m_ballast)

    # sleepers
    def fn_sleepers(d):
        for x in np.arange(0.004, 1.0, 0.0132):
            cx, cy = x * cv.w, track_y(float(x)) * cv.h
            hw, hh = 0.0031 * cv.w, 0.0108 * cv.h
            d.rounded_rectangle([cx - hw, cy - hh, cx + hw, cy + hh], radius=hw * 0.45, fill=235)
    cv.over(rgb("#8B7365"), cv.draw(fn_sleepers, blur=0.0003 * cv.w), 0.92)

    # rails
    def fn_rails(d):
        xs_ = np.linspace(-0.02, 1.02, 520)
        for off, th in ((-0.0126, 0.0036), (0.0126, 0.0042)):
            pts_ = [(float(x) * cv.w, (track_y(float(x)) + off) * cv.h) for x in xs_]
            d.line(pts_, fill=255, width=max(2, int(th * cv.h)), joint="curve")
    cv.over(vgrad_range(Y(0.77), Y(0.90), "#77738A", "#4E4A5C", cv.h), cv.draw(fn_rails, blur=0.0004 * cv.w))

    def fn_rails_hi(d):
        xs_ = np.linspace(-0.02, 1.02, 520)
        for off, th in ((-0.0141, 0.0009), (0.0111, 0.0010)):
            pts_ = [(float(x) * cv.w, (track_y(float(x)) + off) * cv.h) for x in xs_]
            d.line(pts_, fill=255, width=max(1, int(th * cv.h)))
    cv.over(rgb("#CBC8D6"), cv.draw(fn_rails_hi, blur=0.0003 * cv.w), 0.55)

    # blossom trees on the sea side of the track
    for (tx, th_, cr) in [(0.575, 0.080, 0.020), (0.690, 0.094, 0.024), (0.905, 0.108, 0.028)]:
        draw_sakura_tree(cv, rng, tx, emb_top(tx) + 0.003, th_, cr)

    # grass along the embankment edge (behind the track, so the tram passes in front)
    def fn_edge_tufts(d):
        r2 = np.random.default_rng(SEED + 13)
        for _ in range(72):
            x = r2.uniform(-0.01, 1.01)
            draw_blades(d, r2, x * cv.w, (emb_top(x) + 0.003) * cv.h, r2.uniform(0.007, 0.016) * cv.h,
                        int(r2.integers(3, 6)), 0.0035 * cv.w, 0.0011 * cv.w)
        # tufts at the feet of the blossom trees
        for (tx, _, cr) in [(0.575, 0.080, 0.020), (0.690, 0.094, 0.024), (0.905, 0.108, 0.028)]:
            for _ in range(4):
                x = tx + r2.uniform(-cr, cr) * 0.9
                draw_blades(d, r2, x * cv.w, (emb_top(x) + 0.004) * cv.h, r2.uniform(0.010, 0.020) * cv.h,
                            int(r2.integers(3, 6)), 0.004 * cv.w, 0.0012 * cv.w)
        # small grass clumps scattered on the sand
        for _ in range(16):
            x = r2.uniform(0.0, 1.0)
            y = track_y(x) + r2.uniform(0.075, 0.16)
            draw_blades(d, r2, x * cv.w, y * cv.h, r2.uniform(0.010, 0.020) * cv.h,
                        int(r2.integers(3, 6)), 0.004 * cv.w, 0.0012 * cv.w)
    cv.over(rgb("#8FBC83"), cv.draw(fn_edge_tufts, blur=0.0005 * cv.w), 0.92)

    # --------------------------------------------------------------- tram
    tram, wheel_cy = make_tram()
    xc = 0.335
    e = 0.01
    ang = -math.degrees(math.atan2((track_y(xc + e) - track_y(xc - e)) * cv.h, 2 * e * cv.w))
    cy_anchor = Y(track_y(xc)) - 0.004 * cv.h - (wheel_cy - tram.h / 2.0)
    blit_premultiplied(cv.a[..., :3], tram.rgba_image(), X(xc), cy_anchor, angle=ang)

    # ------------------------------------------- grass, flowers, foreground
    def fn_tufts(d):
        r2 = np.random.default_rng(SEED + 14)
        # big foreground tufts growing up from the bottom edge
        for _ in range(84):
            x = r2.uniform(-0.01, 1.01)
            draw_blades(d, r2, x * cv.w, 1.01 * cv.h, r2.uniform(0.020, 0.048) * cv.h,
                        int(r2.integers(3, 6)), 0.006 * cv.w, 0.0017 * cv.w)
    cv.over(rgb("#8FBC83"), cv.draw(fn_tufts, blur=0.0005 * cv.w), 0.92)

    def fn_tufts2(d):
        r2 = np.random.default_rng(SEED + 24)
        for _ in range(44):
            x = r2.uniform(-0.01, 1.01)
            draw_blades(d, r2, x * cv.w, 1.015 * cv.h, r2.uniform(0.016, 0.040) * cv.h,
                        int(r2.integers(2, 5)), 0.005 * cv.w, 0.0015 * cv.w)
    cv.over(rgb("#6FA36E"), cv.draw(fn_tufts2, blur=0.0006 * cv.w), 0.85)

    def fn_flowers(d):
        r2 = np.random.default_rng(SEED + 15)
        for _ in range(110):
            x = r2.uniform(-0.01, 1.01)
            if r2.random() < 0.55:
                y = emb_top(x) + r2.uniform(0.004, 0.014)
            else:
                y = 1.0 - r2.uniform(0.0, 0.060)
            rr = r2.uniform(0.0014, 0.0024) * cv.w
            d.ellipse([x * cv.w - rr, y * cv.h - rr, x * cv.w + rr, y * cv.h + rr], fill=255)
    cv.over(rgb("#FFFDF4"), cv.draw(fn_flowers, blur=0.0005 * cv.w), 0.9)

    def fn_flowers_pink(d):
        r2 = np.random.default_rng(SEED + 25)
        for _ in range(34):
            x = r2.uniform(-0.01, 1.01)
            y = emb_top(x) + r2.uniform(0.004, 0.014) if r2.random() < 0.5 else 1.0 - r2.uniform(0.0, 0.06)
            rr = r2.uniform(0.0014, 0.0023) * cv.w
            d.ellipse([x * cv.w - rr, y * cv.h - rr, x * cv.w + rr, y * cv.h + rr], fill=255)
    cv.over(rgb("#F9C2D4"), cv.draw(fn_flowers_pink, blur=0.0005 * cv.w), 0.9)

    # ------------------------------------------------- sakura branch (top-left)
    def branch(ctrl, w0, w1):
        pts = [(X(x), Y(y)) for x, y in ctrl]
        cv.over(rgb("#6E5560"), cv.draw(lambda d: draw_tapered(d, pts, w0 * cv.w, w1 * cv.w), blur=0.0005 * cv.w), 0.95)

    main_b = [(-0.03, 0.292), (0.012, 0.240), (0.062, 0.198), (0.118, 0.176), (0.172, 0.166), (0.228, 0.134)]
    twig_a = [(0.052, 0.203), (0.074, 0.152), (0.100, 0.106), (0.138, 0.074)]
    twig_b = [(0.122, 0.174), (0.152, 0.201), (0.184, 0.216), (0.216, 0.210)]
    twig_c = [(0.170, 0.166), (0.202, 0.172), (0.236, 0.164)]
    branch(main_b, 0.0090, 0.0034)
    branch(twig_a, 0.0042, 0.0018)
    branch(twig_b, 0.0040, 0.0018)
    branch(twig_c, 0.0034, 0.0016)

    # soft background blossoms for depth
    r_bg = np.random.default_rng(SEED + 16)
    for (bx, by, br) in [(0.050, 0.252, 0.015), (0.150, 0.142, 0.013), (0.205, 0.190, 0.012), (0.012, 0.205, 0.014)]:
        draw_blossom(cv, X(bx), Y(by), br * cv.w, r_bg, lobes="#FBD3E0", base="#F3AFC6", alpha=0.85)
    # (re-blur those by painting a light veil is unnecessary; foreground blossoms cover them)

    r_fl = np.random.default_rng(SEED + 17)
    blossoms = [(0.030, 0.226, 0.0165), (0.066, 0.186, 0.0150), (0.100, 0.203, 0.0125), (0.130, 0.166, 0.0150),
                (0.166, 0.186, 0.0130), (0.186, 0.150, 0.0125), (0.216, 0.130, 0.0140), (0.086, 0.136, 0.0135),
                (0.106, 0.100, 0.0120), (0.136, 0.078, 0.0110), (0.166, 0.206, 0.0115), (0.200, 0.216, 0.0120),
                (0.226, 0.166, 0.0100), (0.176, 0.120, 0.0105)]
    for (bx, by, br) in blossoms:
        draw_blossom(cv, X(bx), Y(by), br * cv.w, r_fl, lobes="#FCD9E4", base="#F6B4C9",
                     center="#F4C25E", dots="#E789A6")

    # buds at the twig tips
    def fn_buds(d):
        for (bx, by, br) in [(0.240, 0.132, 0.0055), (0.142, 0.070, 0.0052), (0.220, 0.208, 0.0048), (0.006, 0.262, 0.0052)]:
            d.ellipse([X(bx - br), Y(by - br), X(bx + br), Y(by + br)], fill=255)
    cv.over(rgb("#F3A5BE"), cv.draw(fn_buds, blur=0.0006 * cv.w), 0.95)

    # drifting petals
    def fn_petals(d):
        r2 = np.random.default_rng(SEED + 18)
        for _ in range(26):
            x, y = r2.uniform(0.0, 1.0), r2.uniform(0.12, 0.96)
            r = r2.uniform(0.0038, 0.0068) * cv.w
            rot = r2.uniform(0, math.pi)
            pts = [(x * cv.w + r * math.cos(a) * math.cos(rot) - r * 0.5 * math.sin(a) * math.sin(rot),
                    y * cv.h + r * math.cos(a) * math.sin(rot) * (cv.w / cv.h) * 1.0 + r * 0.5 * math.sin(a) * math.cos(rot) * (cv.w / cv.h))
                   for a in np.linspace(0, 2 * math.pi, 14, endpoint=False)]
            d.polygon(pts, fill=int(r2.uniform(150, 235)))
    cv.over(rgb("#FBD0DE"), cv.draw(fn_petals, blur=0.0005 * cv.w), 0.9)

    # gentle grounding at the very bottom
    cv.over(vgrad([(0.0, "#6B4F3A"), (1.0, "#6B4F3A")], cv.h), np.linspace(0.0, 1.0, cv.h, dtype=np.float32)[:, None] ** 3.0 * 0.14 * np.ones((1, cv.w), np.float32))

    return finish_rgb(cv, W, H, SEED + 101)


# ===========================================================================
# 2. hero-sea.webp  -  daytime coast: headland + lighthouse, torii islet
# ===========================================================================
def draw_torii(cv, tf, xc, y_base, alpha=1.0, W=None):
    """Vermilion torii gate; tf maps normalised (x, y) to pixel (px, py)."""
    W = cv.w if W is None else W
    bl = max(1.0, 0.0003 * W)

    def beam(hw, ytop_c, thick, rise, n=26):
        us = np.linspace(-1.0, 1.0, n)
        top = [(xc + u * hw, ytop_c - rise * u * u) for u in us]
        bot = [(xc + u * hw, ytop_c - rise * u * u + thick) for u in us[::-1]]
        return [tf(x, y) for x, y in top + bot]

    def pillar_quad(sgn, inset_l=0.0, inset_r=0.0):
        xb, xt = xc + sgn * 0.0168, xc + sgn * 0.0140
        return [tf(xb - 0.0030 + inset_l, y_base), tf(xb + 0.0030 - inset_r, y_base),
                tf(xt + 0.0027 - inset_r, y_base - 0.080), tf(xt - 0.0027 + inset_l, y_base - 0.080)]

    # pillars
    cv.over(rgb("#E2645A"), cv.draw(lambda d: [d.polygon(pillar_quad(s), fill=255) for s in (-1, 1)], blur=bl), alpha)
    # shaded left half of each pillar
    cv.over(rgb("#B64742"), cv.draw(lambda d: [d.polygon(pillar_quad(s, inset_r=0.0026), fill=255) for s in (-1, 1)], blur=bl), alpha * 0.85)
    # nuki (lower cross beam)
    cv.over(rgb("#DE5E55"), cv.draw(lambda d: d.polygon([tf(xc - 0.0290, y_base - 0.0565), tf(xc + 0.0290, y_base - 0.0565),
                                                         tf(xc + 0.0290, y_base - 0.0492), tf(xc - 0.0290, y_base - 0.0492)], fill=255), blur=bl), alpha)
    cv.over(rgb("#B64742"), cv.draw(lambda d: d.polygon([tf(xc - 0.0290, y_base - 0.0518), tf(xc + 0.0290, y_base - 0.0518),
                                                         tf(xc + 0.0290, y_base - 0.0492), tf(xc - 0.0290, y_base - 0.0492)], fill=255), blur=bl), alpha * 0.8)
    # gakuzuka (centre strut)
    cv.over(rgb("#D95B52"), cv.draw(lambda d: d.polygon([tf(xc - 0.0046, y_base - 0.076), tf(xc + 0.0046, y_base - 0.076),
                                                         tf(xc + 0.0046, y_base - 0.0565), tf(xc - 0.0046, y_base - 0.0565)], fill=255), blur=bl), alpha)
    # shimaki (second lintel) + kasagi (top lintel, ends swept upward)
    cv.over(rgb("#D95B52"), cv.draw(lambda d: d.polygon(beam(0.0345, y_base - 0.0705, 0.0070, 0.0085), fill=255), blur=bl), alpha)
    cv.over(rgb("#E86A5E"), cv.draw(lambda d: d.polygon(beam(0.0395, y_base - 0.0800, 0.0094, 0.0095), fill=255), blur=bl), alpha)
    cv.over(rgb("#F9A493"), cv.draw(lambda d: d.polygon(beam(0.0370, y_base - 0.0792, 0.0024, 0.0090), fill=255), blur=bl), alpha * 0.75)


def draw_lighthouse(cv, X, Y, lx, base_y, glow):
    """Small white lighthouse with a coral roof; base_y is the tower foot (normalised)."""
    W, H = cv.w, cv.h
    top_y = base_y - 0.080
    tower = [(lx - 0.0118, base_y), (lx + 0.0118, base_y), (lx + 0.0072, top_y), (lx - 0.0072, top_y)]
    m_tower = cv.draw(lambda d: d.polygon([(X(x), Y(y)) for x, y in tower], fill=255))
    cv.over(hgrad_range(X(lx - 0.012), X(lx + 0.012), "#BDD0E1", "#FFFCF4", W), m_tower)
    # coral band
    band = [(lx - 0.0104, base_y - 0.034), (lx + 0.0104, base_y - 0.034),
            (lx + 0.0084, base_y - 0.050), (lx - 0.0084, base_y - 0.050)]
    cv.over(hgrad_range(X(lx - 0.011), X(lx + 0.011), "#BC4B45", "#EF7C6E", W),
            and_mask(m_tower, cv.draw(lambda d: d.polygon([(X(x), Y(y)) for x, y in band], fill=255))), 0.96)
    # door + tiny window
    cv.over(rgb("#3B4A60"), cv.draw(lambda d: d.rounded_rectangle([X(lx - 0.0024), Y(base_y - 0.015), X(lx + 0.0024), Y(base_y + 0.001)],
                                                                  radius=0.0016 * W, fill=255), blur=0.0004 * W), 0.9)
    cv.over(rgb("#3B4A60"), cv.draw(lambda d: d.rounded_rectangle([X(lx - 0.0020), Y(base_y - 0.063), X(lx + 0.0020), Y(base_y - 0.052)],
                                                                  radius=0.0012 * W, fill=255), blur=0.0004 * W), 0.9)
    # gallery
    cv.over(rgb("#3D4B61"), cv.draw(lambda d: d.rounded_rectangle([X(lx - 0.0112), Y(top_y - 0.0085), X(lx + 0.0112), Y(top_y + 0.001)],
                                                                  radius=0.002 * W, fill=255), blur=0.0004 * W))
    cv.over(rgb("#8795A8"), cv.draw(lambda d: d.rounded_rectangle([X(lx - 0.0100), Y(top_y - 0.0085), X(lx + 0.0100), Y(top_y - 0.0066)],
                                                                  radius=0.0008 * W, fill=255)), 0.7)
    # lantern room
    ly0, ly1 = top_y - 0.026, top_y - 0.0085
    cv.over(hgrad_range(X(lx - 0.006), X(lx + 0.006), "#F2C46E", "#FFF3C2", W),
            cv.draw(lambda d: d.rectangle([X(lx - 0.0060), Y(ly0), X(lx + 0.0060), Y(ly1)], fill=255), blur=0.0004 * W))
    # roof
    roof = [(lx - 0.0104, ly0 + 0.0005), (lx, ly0 - 0.0205), (lx + 0.0104, ly0 + 0.0005)]
    cv.over(hgrad_range(X(lx - 0.010), X(lx + 0.010), "#BC4A45", "#EF7C6E", W),
            cv.draw(lambda d: d.polygon([(X(x), Y(y)) for x, y in roof], fill=255), blur=0.0005 * W))
    # finial
    cv.over(rgb("#3D4B61"), cv.draw(lambda d: d.ellipse([X(lx) - 0.0022 * W, Y(ly0 - 0.0240), X(lx) + 0.0022 * W, Y(ly0 - 0.0205)], fill=255)))
    # warm lantern glow
    glow.add(X(lx), Y((ly0 + ly1) / 2), 0.050 * W, 0.050 * W, "#FFD98C", 0.40, 2.0, 2.0)
    glow.add(X(lx), Y((ly0 + ly1) / 2), 0.014 * W, 0.014 * W, "#FFF1C4", 0.55, 2.0, 2.0)


def draw_hero_sea():
    W, H, S = 2160, 1260, 2
    cv = Canvas(W * S, H * S)
    rng = np.random.default_rng(SEED + 21)
    X = lambda v: v * cv.w
    Y = lambda v: v * cv.h
    HORIZON = 0.625

    # ---------------------------------------------------------------- sky
    cv.over(vgrad([
        (0.000, "#1D5AA6"), (0.100, "#2B6EB8"), (0.220, "#4286CB"),
        (0.340, "#5F9ED7"), (0.450, "#84B7E2"), (0.540, "#AFD2EC"),
        (0.600, "#D3E7F1"), (0.635, "#ECF3EE"), (0.665, "#F5F1E6"),
    ], cv.h), 1.0)

    SUN_X, SUN_Y = 0.645, 0.205
    g = Glow(cv.w, cv.h)
    g.add(X(SUN_X), Y(SUN_Y), 0.42 * cv.w, 0.40 * cv.w, "#FFEEC2", 0.32, 2.0, 2.0)
    g.add(X(SUN_X), Y(SUN_Y), 0.17 * cv.w, 0.17 * cv.w, "#FFF4D4", 0.28, 2.0, 2.0)
    g.add(X(SUN_X), Y(SUN_Y), 0.060 * cv.w, 0.060 * cv.w, "#FFFFFF", 0.65, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g
    r_sun = 0.025 * cv.w
    cv.over(rgb("#FFFDF3"), cv.draw(lambda d: d.ellipse([X(SUN_X) - r_sun, Y(SUN_Y) - r_sun, X(SUN_X) + r_sun, Y(SUN_Y) + r_sun], fill=255),
                                    blur=0.0018 * cv.w), 0.96)

    # -------------------------------------------------------------- clouds
    def fn_wisp(d):
        for (x, y, rx, ry, v) in [(0.40, 0.085, 0.14, 0.008, 95), (0.50, 0.115, 0.085, 0.006, 80),
                                  (0.34, 0.130, 0.070, 0.006, 75), (0.77, 0.085, 0.080, 0.005, 60)]:
            d.ellipse([X(x - rx), Y(y - ry), X(x + rx), Y(y + ry)], fill=v)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_wisp, blur=0.014 * cv.w), 0.55)

    # bold cumulus banks at the left and right edges (centre stays open)
    paint_cloud(cv, [(0.045, 0.330, 0.105, 0.045), (-0.005, 0.300, 0.075, 0.058), (0.085, 0.285, 0.055, 0.060),
                     (0.130, 0.300, 0.045, 0.050), (0.168, 0.335, 0.048, 0.028), (0.060, 0.248, 0.040, 0.042),
                     (0.105, 0.238, 0.030, 0.030), (0.020, 0.360, 0.070, 0.028)],
                lit="#FFFFFF", shade="#A4BFE1", blur_r=0.0055, opacity=0.97, rim=0.45)
    paint_cloud(cv, [(0.930, 0.372, 0.110, 0.040), (1.008, 0.345, 0.075, 0.056), (0.875, 0.345, 0.060, 0.045),
                     (0.835, 0.372, 0.045, 0.025), (0.968, 0.318, 0.040, 0.036)],
                lit="#FFFFFF", shade="#A9C3E3", blur_r=0.0055, opacity=0.96, rim=0.42)
    # distant flat cumulus low on the horizon
    paint_cloud(cv, [(0.800, 0.586, 0.056, 0.012), (0.826, 0.576, 0.032, 0.019), (0.774, 0.580, 0.026, 0.013)],
                lit="#FFFFFF", shade="#C6DAEC", blur_r=0.004, opacity=0.88, rim=0.35)
    paint_cloud(cv, [(0.385, 0.592, 0.050, 0.011), (0.408, 0.583, 0.028, 0.016), (0.362, 0.588, 0.024, 0.011)],
                lit="#FFFFFF", shade="#C9DCED", blur_r=0.0038, opacity=0.85, rim=0.35)

    # ---------------------------------------------------------- headlands
    def far_head(x):
        return HORIZON + 0.003 - 0.046 * math.exp(-((x - 0.400) / 0.080) ** 2) - 0.012 * math.exp(-((x - 0.295) / 0.05) ** 2)

    m_far = ridge_mask(cv, far_head, 0.20, 0.57, HORIZON + 0.004)
    cv.over(vgrad([(0.570, "#6E9EB9"), (0.598, "#88B0C6"), (0.630, "#BCD3DF")], cv.h), m_far, 0.93)

    near_pts = [(-0.02, 0.385), (0.02, 0.402), (0.05, 0.428), (0.08, 0.452), (0.11, 0.474), (0.14, 0.500),
                (0.17, 0.524), (0.20, 0.540), (0.225, 0.548), (0.25, 0.553), (0.275, 0.565), (0.30, 0.585),
                (0.325, 0.603), (0.35, 0.617), (0.375, 0.628), (0.40, 0.636)]
    px_ = np.array([p[0] for p in near_pts])
    py_ = np.array([p[1] for p in near_pts])
    xs_dense = np.linspace(-0.02, 0.40, 600)
    ys_dense = np.interp(xs_dense, px_, py_)
    ker = np.ones(41) / 41.0
    ys_smooth = np.convolve(np.pad(ys_dense, 20, mode="edge"), ker, mode="valid")

    def near_head(x):
        return float(np.interp(x, xs_dense, ys_smooth))

    poly = [(X(float(x)), Y(float(y))) for x, y in zip(xs_dense, ys_smooth)]
    poly += [(X(0.40), Y(HORIZON + 0.02)), (X(-0.02), Y(HORIZON + 0.02))]
    m_near = cv.draw(lambda d: d.polygon(poly, fill=255))
    cv.over(vgrad([(0.380, "#4A8CA0"), (0.450, "#367A92"), (0.530, "#286482"), (0.600, "#205673"), (0.635, "#1C4E6A")], cv.h), m_near)

    # cliff faces: soft vertical strata inside the headland
    def fn_strata(d):
        r2 = np.random.default_rng(SEED + 26)
        for _ in range(9):
            x = r2.uniform(0.02, 0.31)
            yt = near_head(x) + 0.006
            w_ = r2.uniform(0.006, 0.014)
            sk = r2.uniform(-0.008, 0.010)
            d.polygon([(X(x), Y(yt)), (X(x + w_), Y(yt + 0.004)), (X(x + w_ + sk), Y(0.64)), (X(x - 0.004 + sk), Y(0.64))],
                      fill=int(r2.uniform(120, 230)))
    m_strata = and_mask(m_near, cv.draw(fn_strata, blur=0.004 * cv.w))
    cv.over(rgb("#1B4B66"), m_strata, 0.30)
    cv.over(rgb("#5C9BAE"), and_mask(m_near, shift_mask(m_strata, dx=int(0.007 * cv.w), dy=int(-0.002 * cv.h))), 0.16)

    # sunlit rim: top edge and right-facing edges of the cliff
    cv.over(rgb("#8CC0C6"), edge_rim(m_near, dx=0, dy=int(0.006 * cv.h), blur=0.0018 * cv.w), 0.50)
    cv.over(rgb("#A4D0D2"), edge_rim(m_near, dx=int(-0.004 * cv.w), dy=int(0.004 * cv.h), blur=0.0018 * cv.w), 0.34)
    # grassy top band
    cv.over(rgb("#4C8F86"), edge_rim(m_near, dx=0, dy=int(0.0035 * cv.h), blur=0.0012 * cv.w), 0.45)

    # little trees on the ridge
    def fn_ridge_trees(d):
        r2 = np.random.default_rng(SEED + 27)
        for _ in range(20):
            x = r2.uniform(0.015, 0.31)
            y = near_head(x) - 0.001
            rr = r2.uniform(0.0020, 0.0034) * cv.w
            d.ellipse([X(x) - rr, Y(y) - rr * 2.0, X(x) + rr, Y(y) + rr * 0.8], fill=255)
    cv.over(rgb("#2A6474"), cv.draw(fn_ridge_trees, blur=0.0008 * cv.w), 0.85)

    # lighthouse on its knoll
    LX = 0.243
    cv.over(rgb("#235A74"), cv.draw(lambda d: d.ellipse([X(LX - 0.034), Y(0.556), X(LX + 0.034), Y(0.592)], fill=255), blur=0.0015 * cv.w))
    cv.over(rgb("#4F8D9E"), cv.draw(lambda d: d.ellipse([X(LX - 0.030), Y(0.552), X(LX + 0.030), Y(0.560)], fill=255), blur=0.0015 * cv.w), 0.7)
    glow_l = Glow(cv.w, cv.h)
    draw_lighthouse(cv, X, Y, LX, 0.556, glow_l)
    glow_l.screen(cv.a[..., :3])
    del glow_l

    # ----------------------------------------------------------------- sea
    sea_rect = cv.draw(lambda d: d.rectangle([0, Y(HORIZON), cv.w, cv.h], fill=255))
    cv.over(vgrad([(0.625, "#9DD1DB"), (0.660, "#72B6C9"), (0.720, "#4194AF"), (0.820, "#287D9E"),
                   (0.920, "#1E6B8F"), (1.000, "#185C80")], cv.h), sea_rect)
    # soft bright haze right on the horizon line
    cv.over(rgb("#EFF6F1"), cv.draw(lambda d: d.ellipse([X(-0.1), Y(HORIZON - 0.006), X(1.1), Y(HORIZON + 0.011)], fill=255),
                                    blur=0.005 * cv.w), 0.55)

    # swell streaks
    cv.over(rgb("#FFFFFF"), and_mask(sea_rect, water_streaks(cv, rng, 0.642, 0.985, 70, -0.02, 1.02, 0.02, 0.085, 0.0018, 0.002 * cv.w)), 0.15)
    cv.over(rgb("#0F4C70"), and_mask(sea_rect, water_streaks(cv, rng, 0.645, 0.985, 56, -0.02, 1.02, 0.02, 0.095, 0.0022, 0.0028 * cv.w)), 0.18)

    # sun glitter column + scattered sparkles
    gl = Glow(cv.w, cv.h)
    for _ in range(230):
        t = rng.random() ** 1.45
        y = HORIZON + 0.004 + t * 0.26
        spread = 0.010 + 0.075 * t
        x = SUN_X + rng.normal(0.0, spread)
        ln = (0.006 + 0.038 * t) * rng.uniform(0.45, 1.3)
        th = 0.0011 + 0.0024 * t
        gl.add(X(x), Y(y), ln * cv.w, th * cv.h, "#FFFFFF" if rng.random() < 0.6 else "#FFF7DE",
               rng.uniform(0.28, 0.95) * (1.0 - 0.45 * t), 2.0, 2.0)
    for _ in range(170):
        t = rng.random()
        y = HORIZON + 0.006 + t * 0.34
        x = rng.uniform(-0.02, 1.02)
        ln = (0.0025 + 0.016 * t) * rng.uniform(0.5, 1.2)
        gl.add(X(x), Y(y), ln * cv.w, (0.0010 + 0.0016 * t) * cv.h, "#FFFFFF", rng.uniform(0.14, 0.55), 2.0, 2.0)
    gl.add(X(SUN_X), Y(HORIZON + 0.007), 0.20 * cv.w, 0.011 * cv.h, "#FFF8E6", 0.50, 2.0, 2.0)
    gl.screen(cv.a[..., :3], mask=sea_rect.astype(np.float32) / 255.0)
    del gl

    # ------------------------------------------------- torii on a rock islet
    TX, YW, YB = 0.822, 0.634, 0.622

    # reflection (mirrored about the waterline, slightly compressed, blurred)
    refl = Canvas(cv.w, cv.h)
    tf_refl = lambda x, y: (X(x), Y(YW + (YW - y) * 0.84))
    draw_torii(refl, tf_refl, TX, YB, alpha=1.0, W=cv.w)
    m_refl = refl.a[..., 3]
    m_refl = blur_arr((m_refl * 255.0).astype(np.uint8), 0.0030 * cv.w)
    refl_col = np.zeros((cv.h, cv.w, 3), np.float32)
    refl_col[:] = rgb("#B85A52")
    cv.over(refl_col, and_mask(m_refl, sea_rect), 0.34)
    del refl, refl_col

    # islet rock
    def fn_islet(d):
        d.polygon([(X(TX - 0.040), Y(0.646)), (X(TX - 0.032), Y(0.630)), (X(TX - 0.018), Y(0.621)),
                   (X(TX + 0.002), Y(0.6175)), (X(TX + 0.020), Y(0.621)), (X(TX + 0.034), Y(0.631)),
                   (X(TX + 0.042), Y(0.646))], fill=255)
        d.polygon([(X(0.868), Y(0.642)), (X(0.874), Y(0.630)), (X(0.884), Y(0.627)), (X(0.893), Y(0.633)), (X(0.897), Y(0.642))], fill=255)
    m_islet = cv.draw(fn_islet, blur=0.0008 * cv.w)
    cv.over(vgrad([(0.615, "#3A6F84"), (0.634, "#234F65"), (0.648, "#1B4258")], cv.h), m_islet)
    cv.over(rgb("#79AFB8"), edge_rim(m_islet, dx=0, dy=int(0.003 * cv.h), blur=0.0012 * cv.w), 0.55)
    # foam ring around the islet
    def fn_foam(d):
        d.ellipse([X(TX - 0.050), Y(0.640), X(TX + 0.052), Y(0.647)], fill=255)
        d.ellipse([X(0.860), Y(0.638), X(0.900), Y(0.644)], fill=220)
    cv.over(rgb("#EAF6F6"), cv.draw(fn_foam, blur=0.0022 * cv.w), 0.72)

    draw_torii(cv, lambda x, y: (X(x), Y(y)), TX, YB, alpha=1.0, W=cv.w)

    # ----------------------------------------------------------- sailboat
    bx, by = 0.452, HORIZON + 0.008
    cv.over(rgb("#2E5068"), cv.draw(lambda d: d.polygon([(X(bx - 0.012), Y(by)), (X(bx + 0.012), Y(by)),
                                                         (X(bx + 0.008), Y(by + 0.006)), (X(bx - 0.008), Y(by + 0.006))], fill=255)), 0.9)
    cv.over(rgb("#FFFDF6"), cv.draw(lambda d: d.polygon([(X(bx + 0.001), Y(0.588)), (X(bx + 0.001), Y(by - 0.001)), (X(bx + 0.017), Y(by - 0.001))], fill=255)), 0.96)
    cv.over(rgb("#EFE8DC"), cv.draw(lambda d: d.polygon([(X(bx - 0.002), Y(0.598)), (X(bx - 0.002), Y(by - 0.001)), (X(bx - 0.015), Y(by - 0.001))], fill=255)), 0.92)
    cv.over(rgb("#FFFFFF"), cv.draw(lambda d: d.ellipse([X(bx - 0.022), Y(by + 0.004), X(bx + 0.024), Y(by + 0.010)], fill=255), blur=0.002 * cv.w), 0.35)

    # ------------------------------------------------- foreground rocks
    rock1 = [(-0.04, 0.925), (0.005, 0.900), (0.035, 0.878), (0.062, 0.884), (0.090, 0.905), (0.112, 0.930),
             (0.128, 0.958), (0.140, 0.985), (0.150, 1.04), (-0.04, 1.04)]
    rock2 = [(0.176, 1.02), (0.190, 0.982), (0.206, 0.966), (0.226, 0.970), (0.244, 0.990), (0.254, 1.02)]
    rock3 = [(0.872, 1.04), (0.890, 0.998), (0.916, 0.980), (0.950, 0.976), (0.985, 0.984), (1.04, 0.998), (1.04, 1.04)]
    m_r1 = cv.draw(lambda d: [d.polygon([(X(x), Y(y)) for x, y in r], fill=255) for r in (rock1, rock2, rock3)], blur=0.0007 * cv.w)
    cv.over(vgrad([(0.870, "#3A6E84"), (0.930, "#245468"), (1.000, "#153B51")], cv.h), m_r1)
    # sunlit top-right rim
    cv.over(rgb("#A2CDD0"), edge_rim(m_r1, dx=int(-0.0035 * cv.w), dy=int(0.0045 * cv.h), blur=0.0011 * cv.w), 0.62)
    # facets + crevices
    def fn_crev(d):
        d.polygon([(X(0.035), Y(0.878)), (X(0.062), Y(0.884)), (X(0.050), Y(0.950)), (X(0.020), Y(0.985)), (X(-0.01), Y(0.965)), (X(0.012), Y(0.915))], fill=150)
        d.line([(X(0.050), Y(0.950)), (X(0.062), Y(1.02))], fill=255, width=int(0.0030 * cv.w))
        d.line([(X(0.090), Y(0.905)), (X(0.104), Y(0.948)), (X(0.118), Y(1.01))], fill=255, width=int(0.0026 * cv.w))
        d.line([(X(0.916), Y(0.982)), (X(0.930), Y(1.01))], fill=255, width=int(0.0022 * cv.w))
    cv.over(rgb("#0F3145"), and_mask(m_r1, cv.draw(fn_crev, blur=0.0010 * cv.w)), 0.42)
    # crisp foam hugging the waterline of the rocks
    def fn_foam2(d):
        d.rounded_rectangle([X(0.070), Y(0.934), X(0.176), Y(0.945), ], radius=0.006 * cv.h, fill=255)
        d.rounded_rectangle([X(0.160), Y(0.962), X(0.262), Y(0.972)], radius=0.005 * cv.h, fill=235)
        d.rounded_rectangle([X(0.866), Y(0.988), X(1.03), Y(1.000)], radius=0.006 * cv.h, fill=240)
        d.rounded_rectangle([X(-0.03), Y(0.906), X(0.060), Y(0.916)], radius=0.005 * cv.h, fill=215)
        d.ellipse([X(0.128), Y(0.946), X(0.200), Y(0.958)], fill=170)
    cv.over(rgb("#F4FBFB"), cv.draw(fn_foam2, blur=0.0016 * cv.w), 0.80)
    cv.over(rgb("#FFFFFF"), water_streaks(cv, rng, 0.86, 0.99, 22, 0.0, 1.0, 0.02, 0.07, 0.0018, 0.0016 * cv.w), 0.34)

    # ---------------------------------------------------------------- gulls
    def fn_gulls(d):
        for (gx, gy, gs) in [(0.285, 0.300, 0.0105), (0.335, 0.335, 0.0080), (0.845, 0.430, 0.0095),
                             (0.792, 0.398, 0.0075), (0.870, 0.392, 0.0055), (0.255, 0.352, 0.0055)]:
            draw_gull(d, X(gx), Y(gy), gs * cv.w)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_gulls, blur=0.0004 * cv.w), 0.92)

    # soft grounding at the bottom edge
    ramp = (np.linspace(0.0, 1.0, cv.h, dtype=np.float32)[:, None] ** 5.0) * 0.16
    cv.over(rgb("#0C2A40"), np.repeat(ramp, cv.w, axis=1))

    return finish_rgb(cv, W, H, SEED + 202)


# ===========================================================================
# 3. hero-night.webp  -  dusk coast: stars, crescent moon, lit shore
# ===========================================================================
def draw_hero_night():
    W, H, S = 2160, 1260, 2
    cv = Canvas(W * S, H * S)
    rng = np.random.default_rng(SEED + 31)
    X = lambda v: v * cv.w
    Y = lambda v: v * cv.h
    HORIZON = 0.665

    # ---------------------------------------------------------------- sky
    cv.over(vgrad([
        (0.000, "#03061A"), (0.100, "#070C28"), (0.230, "#0C1436"),
        (0.370, "#141D4A"), (0.500, "#1D275A"), (0.590, "#2A306B"),
        (0.635, "#3F3C79"), (0.662, "#5A477C"), (0.690, "#684B7B"),
    ], cv.h), 1.0)

    # afterglow of the sunset, left of centre on the horizon
    g = Glow(cv.w, cv.h)
    g.add(X(0.30), Y(0.662), 0.36 * cv.w, 0.085 * cv.h, "#C96E8C", 0.26, 2.0, 2.0)
    g.add(X(0.29), Y(0.660), 0.13 * cv.w, 0.034 * cv.h, "#F09A7A", 0.20, 2.0, 2.0)
    g.add(X(0.80), Y(0.662), 0.22 * cv.w, 0.045 * cv.h, "#5666B4", 0.14, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g

    # ---------------------------------------------------------------- stars
    gs = Glow(cv.w, cv.h)
    tints = ("#FFFFFF", "#DCE7FF", "#FFEACB", "#C4D6FF", "#FFFFFF")
    for _ in range(580):
        u = rng.random()
        y = 0.615 * (u ** 1.22)
        x = rng.uniform(0.0, 1.0)
        fade = float(smoothstep(0.63, 0.42, y))
        mag = rng.random() ** 2.3
        r = (0.00055 + 0.0015 * mag) * cv.w
        b = (0.22 + 0.78 * mag) * (0.30 + 0.70 * fade)
        gs.add(X(x), Y(y), r, r, tints[int(rng.integers(0, len(tints)))], b, 2.0, 2.0)
    # faint milky band drifting down the left side
    for _ in range(950):
        t = rng.random()
        x = 0.44 * t + rng.normal(0.0, 0.046)
        y = 0.63 * t + rng.normal(0.0, 0.050)
        if y > 0.62 or y < 0.0 or x < -0.02 or x > 1.02:
            continue
        fade = float(smoothstep(0.63, 0.45, y))
        r = (0.00045 + 0.0005 * rng.random()) * cv.w
        gs.add(X(x), Y(y), r, r, "#CFE0FF", rng.uniform(0.10, 0.42) * fade, 2.0, 2.0)
    for _ in range(16):
        t = rng.uniform(0.0, 1.0)
        gs.add(X(0.44 * t + rng.normal(0, 0.02)), Y(0.63 * t + rng.normal(0, 0.02)), 0.09 * cv.w, 0.055 * cv.h,
               "#3A4C96", 0.050, 2.0, 2.0)
    # a handful of bright stars with tiny flares
    for (sx, sy, sm) in [(0.085, 0.085, 1.00), (0.205, 0.195, 0.80), (0.330, 0.075, 0.90), (0.455, 0.165, 0.70),
                         (0.560, 0.060, 0.85), (0.615, 0.300, 0.65), (0.125, 0.370, 0.75), (0.395, 0.300, 0.70),
                         (0.880, 0.090, 0.80), (0.945, 0.270, 0.65), (0.690, 0.060, 0.70), (0.265, 0.430, 0.60),
                         (0.515, 0.425, 0.60), (0.865, 0.420, 0.55)]:
        r = 0.0019 * cv.w * (0.75 + 0.5 * sm)
        gs.add(X(sx), Y(sy), r, r, "#FFFFFF", 0.95 * sm, 2.0, 2.0)
        gs.add(X(sx), Y(sy), r * 3.4, r * 0.42, "#DCE7FF", 0.42 * sm, 2.0, 2.0)
        gs.add(X(sx), Y(sy), r * 0.42, r * 3.4, "#DCE7FF", 0.42 * sm, 2.0, 2.0)
        gs.add(X(sx), Y(sy), r * 5.0, r * 5.0, "#8FA8FF", 0.10 * sm, 2.0, 2.0)
    gs.screen(cv.a[..., :3])
    del gs

    # thin dark cloud wisps near the horizon and one drifting past the moon
    def fn_wisp(d):
        d.ellipse([X(-0.05), Y(0.598), X(0.42), Y(0.622)], fill=150)
        d.ellipse([X(0.72), Y(0.578), X(1.05), Y(0.600)], fill=140)
        d.ellipse([X(0.60), Y(0.634), X(0.95), Y(0.648)], fill=120)
        d.ellipse([X(0.66), Y(0.240), X(0.98), Y(0.264)], fill=95)
    cv.over(rgb("#0B1236"), cv.draw(fn_wisp, blur=0.012 * cv.w), 0.62)

    # ---------------------------------------------------------------- moon
    MX, MY, MR = 0.765, 0.170, 0.036 * cv.w
    g = Glow(cv.w, cv.h)
    g.add(X(MX), Y(MY), 0.30 * cv.w, 0.30 * cv.w, "#7F97FF", 0.07, 2.0, 2.0)
    g.add(X(MX), Y(MY), 0.115 * cv.w, 0.115 * cv.w, "#FFE7AE", 0.22, 2.0, 2.0)
    g.add(X(MX), Y(MY), 0.050 * cv.w, 0.050 * cv.w, "#FFF0C8", 0.24, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g
    # earthshine (faint dark disc) + crescent
    cv.over(rgb("#1B2759"), cv.draw(lambda d: d.ellipse([X(MX) - MR, Y(MY) - MR, X(MX) + MR, Y(MY) + MR], fill=255),
                                    blur=0.0018 * cv.w), 0.36)
    cutx, cuty, cutr = X(MX) + 0.336 * MR, Y(MY) - 0.252 * MR, 0.95 * MR
    m_full = cv.draw(lambda d: d.ellipse([X(MX) - MR, Y(MY) - MR, X(MX) + MR, Y(MY) + MR], fill=255))
    m_cut = cv.draw(lambda d: d.ellipse([cutx - cutr, cuty - cutr, cutx + cutr, cuty + cutr], fill=255))
    m_cres = np.clip(m_full.astype(np.int16) - m_cut.astype(np.int16), 0, 255).astype(np.uint8)
    cv.over(rgb("#FFF2CE"), blur_arr(m_cres, 0.0008 * cv.w))
    # soft crater hints on the lit limb
    cv.over(rgb("#F3E1B8"), and_mask(m_cres, cv.draw(lambda d: d.ellipse([X(MX) - 0.62 * MR, Y(MY) + 0.12 * MR, X(MX) - 0.32 * MR, Y(MY) + 0.42 * MR], fill=255),
                                                         blur=0.0016 * cv.w)), 0.5)

    # ----------------------------------------------------------------- sea
    sea_rect = cv.draw(lambda d: d.rectangle([0, Y(HORIZON), cv.w, cv.h], fill=255))
    cv.over(vgrad([(0.665, "#27326A"), (0.690, "#1C2656"), (0.760, "#121B44"), (0.860, "#0B1231"), (1.000, "#060A1E")], cv.h), sea_rect)
    # afterglow reflected along the horizon line
    cv.over(rgb("#6A5088"), cv.draw(lambda d: d.ellipse([X(-0.05), Y(HORIZON - 0.004), X(1.05), Y(HORIZON + 0.010)], fill=255),
                                    blur=0.005 * cv.w), 0.55)
    cv.over(rgb("#C07A92"), cv.draw(lambda d: d.ellipse([X(0.06), Y(HORIZON - 0.002), X(0.52), Y(HORIZON + 0.012)], fill=255),
                                    blur=0.006 * cv.w), 0.42)
    # quiet swell streaks
    cv.over(rgb("#3D4E96"), and_mask(sea_rect, water_streaks(cv, rng, 0.675, 0.99, 60, -0.02, 1.02, 0.02, 0.085, 0.0018, 0.0022 * cv.w)), 0.17)
    cv.over(rgb("#02051A"), and_mask(sea_rect, water_streaks(cv, rng, 0.675, 0.99, 52, -0.02, 1.02, 0.025, 0.10, 0.0026, 0.003 * cv.w)), 0.26)

    # --------------------------------------------------------------- shore
    shore_l = [(-0.02, 0.632), (0.04, 0.639), (0.10, 0.645), (0.16, 0.647), (0.22, 0.645), (0.28, 0.651),
               (0.34, 0.657), (0.40, 0.663), (0.46, 0.669)]
    shore_r = [(0.78, 0.670), (0.84, 0.660), (0.88, 0.652), (0.92, 0.646), (0.96, 0.642), (1.02, 0.638)]
    lx_ = [p[0] for p in shore_l]
    ly_ = [p[1] for p in shore_l]
    rx_ = [p[0] for p in shore_r]
    ry_ = [p[1] for p in shore_r]

    def shore_y(x):
        return float(np.interp(x, lx_, ly_)) if x < 0.46 else float(np.interp(x, rx_, ry_))

    def wl(x):
        return shore_y(x) + 0.007

    m_land = strip_mask(cv, shore_y, wl, x0=-0.02, x1=0.46) | strip_mask(cv, shore_y, wl, x0=0.78, x1=1.02)
    cv.over(rgb("#04081A"), m_land)

    # tiny trees on the shore hills
    def fn_shore_trees(d):
        r2 = np.random.default_rng(SEED + 36)
        for _ in range(34):
            x = r2.uniform(-0.01, 0.44) if r2.random() < 0.75 else r2.uniform(0.80, 1.0)
            y = shore_y(x) + 0.001
            rr = r2.uniform(0.0018, 0.0030) * cv.w
            d.ellipse([X(x) - rr, Y(y) - rr * 2.0, X(x) + rr, Y(y) + rr * 0.6], fill=255)
    cv.over(rgb("#04081A"), cv.draw(fn_shore_trees, blur=0.0006 * cv.w))

    # houses: silhouettes + pitched roofs
    r2 = np.random.default_rng(SEED + 34)
    houses = []
    for (cx_, n_, spread_, lo, hi) in [(0.070, 12, 0.028, -0.01, 0.43), (0.160, 15, 0.032, -0.01, 0.43),
                                        (0.272, 10, 0.030, -0.01, 0.43), (0.345, 6, 0.022, -0.01, 0.43),
                                        (0.855, 6, 0.020, 0.79, 1.0), (0.935, 10, 0.028, 0.79, 1.0)]:
        for _ in range(n_):
            hx = cx_ + r2.normal(0.0, spread_)
            if not (lo <= hx <= hi):
                continue
            w_ = r2.uniform(0.0042, 0.0090)
            h_ = w_ * (cv.w / cv.h) * r2.uniform(0.72, 1.22)
            houses.append((hx, w_, h_))

    def fn_houses(d):
        r3 = np.random.default_rng(SEED + 35)
        for (hx, w_, h_) in houses:
            base = shore_y(hx) + 0.0030
            top = base - h_
            d.rectangle([X(hx - w_ * 0.5), Y(top), X(hx + w_ * 0.5), Y(base)], fill=255)
            if r3.random() < 0.7:
                d.polygon([(X(hx - w_ * 0.60), Y(top + 0.0006)), (X(hx), Y(top - h_ * 0.36)),
                           (X(hx + w_ * 0.60), Y(top + 0.0006))], fill=255)
    cv.over(rgb("#03071A"), cv.draw(fn_houses, blur=0.0003 * cv.w))

    # windows
    win_cols = ("#FFD27A", "#FFB35A", "#FFF0C8")
    windows = []
    r3 = np.random.default_rng(SEED + 37)
    for (hx, w_, h_) in houses:
        base = shore_y(hx) + 0.0030
        nwin = int(r3.integers(1, 4))
        for _ in range(nwin):
            if r3.random() < 0.82:
                hw_ = r3.uniform(0.0009, 0.0013)
                hh_ = min(0.0026, h_ * 0.17)
                wx = hx + r3.uniform(-0.26, 0.26) * w_
                wy = base - r3.uniform(0.30, 0.70) * h_
                windows.append((wx, wy, hw_, hh_, int(r3.integers(0, 3)), float(r3.uniform(0.6, 1.0))))
    # a few lone street lamps along the waterfront
    for xl in (0.105, 0.195, 0.238, 0.305, 0.365, 0.845, 0.905, 0.965):
        windows.append((xl, shore_y(xl) - 0.0035, 0.0010, 0.0022, 2, 0.95))

    for k in range(3):
        def fn_w(k=k):
            def fn(d):
                for (wx, wy, hw_, hh_, kk, val) in windows:
                    if kk == k:
                        d.rounded_rectangle([X(wx - hw_), Y(wy - hh_), X(wx + hw_), Y(wy + hh_)],
                                            radius=hw_ * 0.35, fill=int(140 + 115 * val))
            return fn
        cv.over(rgb(win_cols[k]), cv.draw(fn_w(), blur=0.00045 * cv.w), 0.97)

    # warm glow pooling around the windows
    gw = Glow(cv.w, cv.h)
    for (wx, wy, hw_, hh_, kk, val) in windows:
        gw.add(X(wx), Y(wy), 0.020 * cv.w, 0.015 * cv.h, "#FFAE58", 0.045 + 0.05 * val, 2.0, 2.0)
    gw.screen(cv.a[..., :3])
    del gw

    # ---------------------------------------------------- pier, lamps, boat
    PIER_Y = 0.704
    lamps = (0.070, 0.120, 0.170, 0.220, 0.268)

    def fn_pier(d):
        d.rectangle([X(0.040), Y(PIER_Y), X(0.292), Y(PIER_Y + 0.007)], fill=255)
        for px_ in (0.050, 0.095, 0.140, 0.185, 0.230, 0.278):
            d.rectangle([X(px_ - 0.0022), Y(PIER_Y + 0.005), X(px_ + 0.0022), Y(PIER_Y + 0.026)], fill=255)
        for lx2 in lamps:
            d.rectangle([X(lx2 - 0.0011), Y(PIER_Y - 0.024), X(lx2 + 0.0011), Y(PIER_Y + 0.002)], fill=255)
            d.rounded_rectangle([X(lx2 - 0.0044), Y(PIER_Y - 0.033), X(lx2 + 0.0044), Y(PIER_Y - 0.024)],
                                radius=0.002 * cv.w, fill=255)
        # a small moored boat at the end of the pier
        d.polygon([(X(0.296), Y(0.701)), (X(0.346), Y(0.701)), (X(0.338), Y(0.712)), (X(0.303), Y(0.712))], fill=255)
        d.rounded_rectangle([X(0.312), Y(0.690), X(0.332), Y(0.702)], radius=0.002 * cv.w, fill=255)
        d.rectangle([X(0.320), Y(0.676), X(0.3215), Y(0.690)], fill=255)
    cv.over(rgb("#03071A"), cv.draw(fn_pier, blur=0.0004 * cv.w))

    # lamp + boat lights (crisp dots)
    def fn_lamp_dots(d):
        for lx2 in lamps:
            d.ellipse([X(lx2) - 0.0032 * cv.w, Y(PIER_Y - 0.0300), X(lx2) + 0.0032 * cv.w, Y(PIER_Y - 0.0236)], fill=255)
        d.ellipse([X(0.321) - 0.0030 * cv.w, Y(0.6835), X(0.321) + 0.0030 * cv.w, Y(0.6895)], fill=255)
    cv.over(rgb("#FFE6AE"), cv.draw(fn_lamp_dots, blur=0.0007 * cv.w))
    gl_l = Glow(cv.w, cv.h)
    for lx2 in lamps:
        gl_l.add(X(lx2), Y(PIER_Y - 0.0268), 0.022 * cv.w, 0.022 * cv.w, "#FFC46E", 0.42, 2.0, 2.0)
    gl_l.add(X(0.321), Y(0.6865), 0.020 * cv.w, 0.020 * cv.w, "#FFC46E", 0.40, 2.0, 2.0)
    gl_l.screen(cv.a[..., :3])
    del gl_l

    # ------------------------------------------- rippled reflections on water
    ys_n = np.linspace(0.0, 1.0, cv.h, dtype=np.float32)[:, None]
    xs_n = np.linspace(0.0, 1.0, cv.w, dtype=np.float32)
    wl_row = np.array([wl(float(x)) if (x < 0.46 or x > 0.78) else HORIZON + 0.0005 for x in xs_n], dtype=np.float32)[None, :]
    water_2d = (ys_n > wl_row).astype(np.float32)
    rip = 0.40 + 0.60 * (0.5 + 0.5 * np.sin(ys_n * 2 * math.pi * 46.0 + 0.9 * np.sin(ys_n * 2 * math.pi * 13.7 + 0.4)))
    rip2 = 0.78 + 0.22 * np.sin(ys_n * 2 * math.pi * 8.5 + 1.1)

    refl = Glow(cv.w, cv.h)
    r4 = np.random.default_rng(SEED + 38)
    for (hx, w_, h_) in houses:
        if r4.random() < 0.75:
            xr = hx + r4.uniform(-0.3, 0.3) * w_
            top_r = wl(xr) + 0.002
            ln = r4.uniform(0.018, 0.046)
            refl.add(X(xr), Y(top_r + ln * 0.42), r4.uniform(0.0018, 0.0048) * cv.w, ln * cv.h,
                     "#FFB25E", r4.uniform(0.14, 0.34), 2.0, 2.0)
    for lx2 in lamps:
        refl.add(X(lx2), Y(PIER_Y + 0.007 + 0.020), 0.0032 * cv.w, 0.038 * cv.h, "#FFC46E", 0.50, 2.0, 2.0)
    refl.add(X(0.321), Y(0.712 + 0.022), 0.0045 * cv.w, 0.036 * cv.h, "#FFC46E", 0.42, 2.0, 2.0)
    a = np.clip(refl.a, 0.0, 1.0) * (rip * rip2)[..., None] * water_2d[..., None]
    cv.a[..., :3] = 1.0 - (1.0 - cv.a[..., :3]) * (1.0 - a)
    del refl, a

    # cool moon glints + column of broken light under the moon
    refl_c = Glow(cv.w, cv.h)
    for _ in range(130):
        t = rng.random() ** 1.25
        y = HORIZON + 0.004 + t * 0.25
        x = MX + rng.normal(0.0, 0.004 + 0.026 * t)
        ln = (0.003 + 0.017 * t) * rng.uniform(0.5, 1.2)
        refl_c.add(X(x), Y(y), ln * cv.w, (0.0010 + 0.0016 * t) * cv.h, "#D3DEFF",
                   rng.uniform(0.25, 0.82) * (1.0 - 0.45 * t), 2.0, 2.0)
    refl_c.add(X(MX), Y(HORIZON + 0.035), 0.030 * cv.w, 0.055 * cv.h, "#8FA6E8", 0.16, 2.0, 2.0)
    rip_c = 0.34 + 0.66 * (0.5 + 0.5 * np.sin(ys_n * 2 * math.pi * 52.0 + 0.6 * np.sin(ys_n * 2 * math.pi * 15.1)))
    a2 = np.clip(refl_c.a, 0.0, 1.0) * rip_c[..., None] * water_2d[..., None]
    cv.a[..., :3] = 1.0 - (1.0 - cv.a[..., :3]) * (1.0 - a2)
    del refl_c, a2

    # subtle foreground wave sheen + bottom vignette
    cv.over(rgb("#3D4E96"), water_streaks(cv, rng, 0.80, 0.99, 22, -0.02, 1.02, 0.02, 0.08, 0.0016, 0.0022 * cv.w), 0.16)
    ramp = (ys_n ** 4.0) * 0.30
    cv.over(rgb("#01030F"), np.repeat(ramp, cv.w, axis=1))

    return finish_rgb(cv, W, H, SEED + 303)


# ===========================================================================
# 4. default-cover.webp  -  neutral cover: soft sky, distant hills, sea horizon
# ===========================================================================
def draw_default_cover():
    W, H, S = 1600, 1000, 2
    cv = Canvas(W * S, H * S)
    rng = np.random.default_rng(SEED + 41)
    X = lambda v: v * cv.w
    Y = lambda v: v * cv.h
    HORIZON = 0.665

    # ---------------------------------------------------------------- sky
    cv.over(vgrad([
        (0.000, "#A2C3DC"), (0.140, "#B4D2E5"), (0.300, "#C9DFEC"),
        (0.450, "#DDEAEF"), (0.560, "#ECEEE9"), (0.620, "#F5EEE3"), (0.680, "#F8EEE2"),
    ], cv.h), 1.0)

    # soft low sun behind the hills on the right (no hard disc: keeps it generic)
    g = Glow(cv.w, cv.h)
    g.add(X(0.70), Y(0.50), 0.42 * cv.w, 0.34 * cv.h, "#FFF6E6", 0.50, 2.0, 2.0)
    g.add(X(0.70), Y(0.50), 0.14 * cv.w, 0.14 * cv.w, "#FFFBF0", 0.35, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g

    # faint high wisps
    def fn_wisp(d):
        for (x, y, rx, ry, v) in [(0.30, 0.20, 0.17, 0.013, 110), (0.72, 0.135, 0.14, 0.010, 95),
                                  (0.55, 0.31, 0.10, 0.007, 80), (0.16, 0.34, 0.09, 0.006, 70)]:
            d.ellipse([X(x - rx), Y(y - ry), X(x + rx), Y(y + ry)], fill=v)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_wisp, blur=0.016 * cv.w), 0.55)

    # low-contrast cloud banks cropped by the left and right edges
    paint_cloud(cv, [(0.010, 0.415, 0.100, 0.038), (-0.030, 0.392, 0.070, 0.048), (0.058, 0.380, 0.055, 0.044),
                     (0.105, 0.398, 0.045, 0.028), (0.140, 0.418, 0.035, 0.018)],
                lit="#FDFEFF", shade="#C3D5E4", blur_r=0.008, opacity=0.78, rim=0.25)
    paint_cloud(cv, [(0.985, 0.352, 0.095, 0.034), (1.025, 0.330, 0.065, 0.044), (0.925, 0.336, 0.050, 0.036),
                     (0.885, 0.356, 0.035, 0.020)],
                lit="#FDFEFF", shade="#C6D7E5", blur_r=0.008, opacity=0.74, rim=0.25)

    # --------------------------------------------------------------- hills
    def far_p(x):
        h = (0.036 * math.exp(-((x - 0.10) / 0.09) ** 2) + 0.042 * math.exp(-((x - 0.34) / 0.08) ** 2)
             + 0.030 * math.exp(-((x - 0.56) / 0.07) ** 2) + 0.046 * math.exp(-((x - 0.80) / 0.09) ** 2)
             + 0.034 * math.exp(-((x - 1.02) / 0.08) ** 2))
        h += 0.003 * math.sin(x * 37.0 + 0.5) + 0.0018 * math.sin(x * 83.0)
        return HORIZON + 0.003 - h

    def near_p(x):
        h = 0.070 * math.exp(-((x - 0.13) / 0.105) ** 2) + 0.082 * math.exp(-((x - 0.875) / 0.115) ** 2)
        h += 0.020 * math.exp(-((x - 0.50) / 0.060) ** 2)
        h += 0.003 * math.sin(x * 23.0 + 1.0) * math.exp(-((x - 0.15) / 0.15) ** 2)
        return HORIZON + 0.004 - h

    m_far = ridge_mask(cv, far_p, -0.02, 1.02, HORIZON + 0.004)
    cv.over(vgrad([(0.585, "#A9BCCD"), (0.622, "#C1D0DB"), (0.655, "#E1E7E9")], cv.h), m_far, 0.92)
    m_near = ridge_mask(cv, near_p, -0.02, 1.02, HORIZON + 0.005)
    cv.over(vgrad([(0.570, "#90A7BB"), (0.605, "#A6BACB"), (0.640, "#C7D4DC"), (0.668, "#E1E7E8")], cv.h), m_near, 0.95)
    cv.over(rgb("#F0F3F2"), edge_rim(m_near, dx=int(0.008 * cv.w), blur=0.0025 * cv.w), 0.42)

    # soft haze where hills meet the sea
    cv.over(rgb("#F8F2E8"), cv.draw(lambda d: d.ellipse([X(-0.2), Y(0.648), X(1.2), Y(0.676)], fill=255), blur=0.012 * cv.w), 0.36)

    # ----------------------------------------------------------------- sea
    sea_rect = cv.draw(lambda d: d.rectangle([0, Y(HORIZON), cv.w, cv.h], fill=255))
    cv.over(vgrad([(0.665, "#C8DDE4"), (0.720, "#AECDD9"), (0.820, "#92B7CA"), (0.920, "#80A5BB"), (1.000, "#7298AF")], cv.h), sea_rect)
    cv.over(rgb("#F5F3EC"), cv.draw(lambda d: d.ellipse([X(-0.1), Y(HORIZON - 0.006), X(1.1), Y(HORIZON + 0.010)], fill=255),
                                    blur=0.005 * cv.w), 0.50)

    # sun column glints + gentle sparkle
    gl = Glow(cv.w, cv.h)
    for _ in range(130):
        t = rng.random() ** 1.5
        y = HORIZON + 0.005 + t * 0.20
        x = 0.70 + rng.normal(0.0, 0.02 + 0.075 * t)
        ln = (0.008 + 0.045 * t) * rng.uniform(0.5, 1.25)
        gl.add(X(x), Y(y), ln * cv.w, (0.0013 + 0.0026 * t) * cv.h, "#FFF8E8", rng.uniform(0.18, 0.55) * (1.0 - 0.45 * t), 2.0, 2.0)
    for _ in range(90):
        t = rng.random()
        y = HORIZON + 0.008 + t * 0.30
        x = rng.uniform(-0.02, 1.02)
        ln = (0.004 + 0.02 * t) * rng.uniform(0.5, 1.2)
        gl.add(X(x), Y(y), ln * cv.w, (0.0012 + 0.0018 * t) * cv.h, "#FFFFFF", rng.uniform(0.10, 0.30), 2.0, 2.0)
    gl.screen(cv.a[..., :3], mask=sea_rect.astype(np.float32) / 255.0)
    del gl

    # soft swell streaks
    cv.over(rgb("#FFFFFF"), and_mask(sea_rect, water_streaks(cv, rng, 0.675, 0.99, 46, -0.02, 1.02, 0.025, 0.09, 0.0020, 0.0026 * cv.w)), 0.16)
    cv.over(rgb("#557D97"), and_mask(sea_rect, water_streaks(cv, rng, 0.678, 0.99, 40, -0.02, 1.02, 0.03, 0.10, 0.0026, 0.0032 * cv.w)), 0.16)

    # gentle foreground wave bands to frame the bottom edge
    cv.over(vgrad([(0.0, "#5F88A2"), (1.0, "#4E7893")], cv.h),
            cv.draw(lambda d: d.ellipse([X(-0.15), Y(0.955), X(0.55), Y(1.07)], fill=255), blur=0.012 * cv.w), 0.34)
    cv.over(vgrad([(0.0, "#6A92AB"), (1.0, "#58829C")], cv.h),
            cv.draw(lambda d: d.ellipse([X(0.50), Y(0.975), X(1.15), Y(1.09)], fill=255), blur=0.012 * cv.w), 0.30)

    return finish_rgb(cv, W, H, SEED + 404)


# ===========================================================================
# 5. avatar.webp  -  friendly illustrated cat avatar (400x400)
# ===========================================================================
def draw_avatar():
    S = 4
    N = 400
    cv = Canvas(N * S, N * S)
    k = S
    P = lambda v: v * k
    rng = np.random.default_rng(SEED + 51)

    # background: blossom pink -> cream -> pale sky
    cv.over(diag_grad(cv.w, cv.h, [(0.00, "#FFD0DF"), (0.36, "#FFE4E2"), (0.66, "#FFF2E6"), (1.00, "#CDE8F8")], 50.0), 1.0)
    g = Glow(cv.w, cv.h)
    g.add(P(200), P(206), P(210), P(200), "#FFFFFF", 0.50, 2.0, 2.0)
    g.screen(cv.a[..., :3])
    del g

    # bokeh + floating petals near the rim
    def fn_bokeh(d):
        for (x, y, r, v) in [(42, 62, 30, 70), (358, 50, 22, 60), (374, 150, 14, 55), (28, 170, 16, 60),
                             (50, 354, 26, 60), (352, 354, 30, 70), (384, 262, 12, 50), (18, 262, 10, 50)]:
            d.ellipse([P(x - r), P(y - r), P(x + r), P(y + r)], fill=v)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_bokeh, blur=P(3)), 0.9)

    def fn_petals(d):
        for (x, y, r, rot) in [(60, 120, 9, 30), (340, 302, 8, -25), (82, 308, 7, 65), (322, 90, 8, 10),
                               (38, 214, 6, -40), (360, 214, 6, 20)]:
            a = math.radians(rot)
            pts = [(P(x + r * math.cos(t) * math.cos(a) - r * 0.55 * math.sin(t) * math.sin(a)),
                    P(y + r * math.cos(t) * math.sin(a) + r * 0.55 * math.sin(t) * math.cos(a)))
                   for t in np.linspace(0, 2 * math.pi, 22, endpoint=False)]
            d.polygon(pts, fill=255)
    cv.over(rgb("#FFB5CB"), cv.draw(fn_petals, blur=P(0.35)), 0.85)

    # ------------------------------------------------------------- shoulders
    m_body = cv.draw(lambda d: d.ellipse([P(200 - 206), P(478 - 166), P(200 + 206), P(478 + 166)], fill=255))
    cv.over(vgrad_range(P(316), P(480), "#FFFBF5", "#EFE0D2", cv.h), m_body)
    # shadow of the head on the chest
    cv.over(rgb("#D6B3A1"), and_mask(m_body, cv.draw(lambda d: d.ellipse([P(100), P(326), P(300), P(364)], fill=255), blur=P(9))), 0.42)

    # collar band (its ends tuck into the shoulder silhouette)
    def fn_collar(d):
        outer = [(P(200 + 100 * math.cos(a)), P(332 + 46 * math.sin(a))) for a in np.linspace(0, math.pi, 44)]
        inner = [(P(200 + 86 * math.cos(a)), P(324 + 34 * math.sin(a))) for a in np.linspace(math.pi, 0, 44)]
        d.polygon(outer + inner, fill=255)
    cv.over(vgrad_range(P(330), P(380), "#F8A4B6", "#E9809A", cv.h), cv.draw(fn_collar, blur=P(0.5)))
    cv.over(rgb("#FFD6DF"), cv.draw(lambda d: d.arc([P(110), P(298), P(290), P(372)], 24, 156, fill=255, width=int(P(2.6))), blur=P(0.7)), 0.42)

    # golden bell
    cv.over(vgrad_range(P(367), P(397), "#FFE190", "#EDB850", cv.h),
            cv.draw(lambda d: d.ellipse([P(185), P(367), P(215), P(397)], fill=255), blur=P(0.6)))
    cv.over(rgb("#FFF7DA"), cv.draw(lambda d: d.ellipse([P(188), P(372), P(197.5), P(381.5)], fill=255), blur=P(1.6)), 0.85)
    cv.over(rgb("#A9793A"), cv.draw(lambda d: d.rounded_rectangle([P(190), P(386), P(210), P(389.5)], radius=P(1.7), fill=255), blur=P(0.5)), 0.9)
    cv.over(rgb("#C9973F"), cv.draw(lambda d: d.ellipse([P(194), P(358), P(206), P(370)], outline=255, width=int(P(3))), blur=P(0.4)), 0.95)

    # ----------------------------------------------------------------- ears
    def fn_ears(d):
        for sx in (-1, 1):
            tx, ty = 200 + sx * 128, 70
            d.polygon([(P(200 + sx * 100), P(188)), (P(tx), P(ty)), (P(200 + sx * 30), P(128))], fill=255)
            d.ellipse([P(tx - 12), P(ty - 12), P(tx + 12), P(ty + 12)], fill=255)
    m_ears = cv.draw(fn_ears, blur=P(0.6))
    cv.over(vgrad_range(P(64), P(190), "#FFFCF7", "#F5E9DE", cv.h), m_ears)

    def fn_ears_in(d):
        for sx in (-1, 1):
            tx, ty = 200 + sx * 122, 92
            d.polygon([(P(200 + sx * 104), P(172)), (P(tx), P(ty)), (P(200 + sx * 42), P(134))], fill=255)
            d.ellipse([P(tx - 6), P(ty - 6), P(tx + 6), P(ty + 6)], fill=255)
    cv.over(vgrad_range(P(86), P(174), "#FFD3DF", "#F7A9BF", cv.h), and_mask(m_ears, cv.draw(fn_ears_in, blur=P(0.8))), 0.95)

    # ----------------------------------------------------------------- head
    m_head = cv.draw(lambda d: d.ellipse([P(78), P(120), P(322), P(328)], fill=255), blur=P(0.5))
    cv.over(vgrad_range(P(118), P(330), "#FFFDF9", "#F4E7DB", cv.h), m_head)
    # warm shade along the bottom of the head
    cv.over(rgb("#E2CABA"), edge_rim(m_head, dx=0, dy=-int(P(14)), blur=P(5)), 0.50)

    # tabby stripes on the forehead
    def fn_stripes(d):
        for (cx, cy, w, h, ang) in [(180, 148, 11, 30, -16), (200, 140, 11, 32, 0), (220, 148, 11, 30, 16)]:
            a = math.radians(ang)
            ca, sa = math.cos(a), math.sin(a)
            pts = [(P(cx + dx * ca - dy * sa), P(cy + dx * sa + dy * ca))
                   for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
            d.polygon(pts, fill=255)
    cv.over(rgb("#F4BE9F"), and_mask(m_head, cv.draw(fn_stripes, blur=P(1.8))), 0.78)

    # blush
    def fn_blush(d):
        d.ellipse([P(128 - 23), P(260 - 12), P(128 + 23), P(260 + 12)], fill=255)
        d.ellipse([P(272 - 23), P(260 - 12), P(272 + 23), P(260 + 12)], fill=255)
    cv.over(rgb("#FFAEC2"), and_mask(m_head, cv.draw(fn_blush, blur=P(7))), 0.55)

    # eyes
    cv.over(rgb("#3A3042"), cv.draw(lambda d: [d.ellipse([P(ex - 17), P(228 - 20), P(ex + 17), P(228 + 20)], fill=255) for ex in (156, 244)],
                                    blur=P(0.5)))

    def fn_eye_hi(d):
        for ex in (156, 244):
            d.ellipse([P(ex - 10), P(215), P(ex - 1.5), P(223.5)], fill=255)
            d.ellipse([P(ex + 3.5), P(234), P(ex + 8.5), P(239)], fill=255)
    cv.over(rgb("#FFFFFF"), cv.draw(fn_eye_hi, blur=P(0.3)), 0.96)

    # nose
    def fn_nose(d):
        d.polygon([(P(192), P(241)), (P(208), P(241)), (P(200), P(251))], fill=255)
        d.ellipse([P(190), P(239), P(196), P(245)], fill=255)
        d.ellipse([P(204), P(239), P(210), P(245)], fill=255)
        d.ellipse([P(197), P(246), P(203), P(252)], fill=255)
    cv.over(rgb("#F28CA4"), cv.draw(fn_nose, blur=P(0.4)))
    cv.over(rgb("#FFE4EA"), cv.draw(lambda d: d.ellipse([P(194.5), P(242), P(199), P(245.5)], fill=255), blur=P(0.6)), 0.7)

    # mouth ("w")
    cv.over(rgb("#6A5560"), cv.draw(lambda d: (d.arc([P(181), P(241), P(201), P(261)], 0, 180, fill=255, width=int(P(4.2))),
                                              d.arc([P(199), P(241), P(219), P(261)], 0, 180, fill=255, width=int(P(4.2)))), blur=P(0.35)), 0.95)

    # whiskers
    def fn_whisk(d):
        for (x0, y0, x1, y1) in [(120, 246, 62, 234), (118, 258, 54, 260), (120, 270, 64, 286),
                                 (280, 246, 338, 234), (282, 258, 346, 260), (280, 270, 336, 286)]:
            d.line([(P(x0), P(y0)), (P(x1), P(y1))], fill=255, width=int(P(3.6)))
            d.ellipse([P(x1 - 1.8), P(y1 - 1.8), P(x1 + 1.8), P(y1 + 1.8)], fill=255)
    cv.over(rgb("#C99BA3"), cv.draw(fn_whisk, blur=P(0.35)), 0.92)

    # sakura hair flower
    fx, fy, fr = 268, 150, 25
    cv.over(rgb("#D97C99"), cv.draw(lambda d: d.ellipse([P(fx - fr), P(fy - fr + 3), P(fx + fr), P(fy + fr + 3)], fill=255), blur=P(3)), 0.32)
    draw_blossom(cv, P(fx), P(fy), P(fr), rng, lobes="#FFD6E2", base="#FFAEC7", center="#FFD36B", dots="#F08CA6")

    return finish_rgb(cv, N, N, SEED + 505)


# ===========================================================================
# 6. favicon.png  -  sakura mark on a pink rounded square (64x64, transparent corners)
# ===========================================================================
def finish_rgba_clean(cv, W, H, seed):
    """Alpha-aware downsample + RGB-only dither; alpha stays crisp (no specks)."""
    arr = downsample_rgba(cv.a, W, H)
    rng = np.random.default_rng(seed)
    n = (rng.random((H, W, 1), dtype=np.float32) - rng.random((H, W, 1), dtype=np.float32)) * (0.8 / 255.0)
    out = np.empty((H, W, 4), dtype=np.uint8)
    out[..., :3] = np.clip((arr[..., :3] + n) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(arr[..., 3] * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return Image.fromarray(out)


def draw_favicon():
    S = 8
    N = 64
    cv = Canvas(N * S, N * S)
    P = lambda v: v * S

    # rounded-square background
    m_bg = cv.draw(lambda d: d.rounded_rectangle([0, 0, cv.w - 1, cv.h - 1], radius=P(14), fill=255))
    cv.over(vgrad([(0.0, "#FFA3BF"), (0.55, "#FA86A9"), (1.0, "#EE668F")], cv.h), m_bg)
    g = Glow(cv.w, cv.h)
    g.add(P(18), P(12), P(30), P(26), "#FFFFFF", 0.22, 2.0, 2.0)
    g.screen(cv.a[..., :3], mask=m_bg.astype(np.float32) / 255.0)
    del g

    # five-petal blossom (notched petals)
    c = cv.w / 2.0
    L = 0.285 * cv.w
    m_pet = Image.new("L", (cv.w, cv.h), 0)
    dp = ImageDraw.Draw(m_pet)
    for i in range(5):
        a = -math.pi / 2 + i * 2 * math.pi / 5
        ca, sa = math.cos(a), math.sin(a)
        bx, by = c + 0.40 * L * ca, c + 0.40 * L * sa
        dp.ellipse([bx - 0.36 * L, by - 0.36 * L, bx + 0.36 * L, by + 0.36 * L], fill=255)
        for sgn in (-1.0, 1.0):
            lx = c + L * (0.74 * ca - sgn * 0.25 * sa)
            ly = c + L * (0.74 * sa + sgn * 0.25 * ca)
            dp.ellipse([lx - 0.335 * L, ly - 0.335 * L, lx + 0.335 * L, ly + 0.335 * L], fill=255)
    m_pet_a = np.asarray(m_pet)

    # soft drop shadow under the flower
    sh = blur_arr(shift_mask(m_pet_a, dy=int(0.022 * cv.w)), 0.018 * cv.w)
    cv.over(rgb("#A8325E"), and_mask(sh, m_bg), 0.40)

    # petals: warm white, a touch pink toward the centre
    yy, xx = np.mgrid[0:cv.h, 0:cv.w].astype(np.float32)
    dist = np.sqrt((xx - c) ** 2 + (yy - c) ** 2) / L
    t = np.clip((dist - 0.30) / 0.55, 0.0, 1.0)[..., None]
    cv.over(rgb("#FFE4ED") * (1.0 - t) + rgb("#FFFFFF") * t, m_pet_a)

    # golden centre
    rc = 0.175 * L
    cv.over(vgrad_range(c - rc, c + rc, "#FFE18A", "#F8B84B", cv.h),
            cv.draw(lambda d: d.ellipse([c - rc, c - rc, c + rc, c + rc], fill=255), blur=0.004 * cv.w))
    cv.over(rgb("#FFF6D2"), cv.draw(lambda d: d.ellipse([c - rc * 0.55, c - rc * 0.62, c - rc * 0.05, c - rc * 0.12], fill=255),
                                    blur=0.012 * cv.w), 0.75)

    return finish_rgba_clean(cv, N, N, SEED + 606)


# ===========================================================================
# registry / main
# ===========================================================================
JOBS = [
    ("hero-spring", draw_hero_spring, "webp", 450 * KB),
    ("hero-sea", draw_hero_sea, "webp", 450 * KB),
    ("hero-night", draw_hero_night, "webp", 450 * KB),
    ("default-cover", draw_default_cover, "webp", 250 * KB),
    ("avatar", draw_avatar, "webp", 60 * KB),
    ("favicon", draw_favicon, "png", 8 * KB),
]


def main(argv):
    os.makedirs(OUT_DIR, exist_ok=True)
    wanted = [a for a in argv[1:] if not a.startswith("-")]
    rows = []
    failed = False
    for (name, fn, fmt, cap) in JOBS:
        if wanted and name not in wanted:
            continue
        t0 = time.time()
        im = fn()
        ext = "webp" if fmt == "webp" else "png"
        path = os.path.join(OUT_DIR, f"{name}.{ext}")
        if fmt == "webp":
            q, size = save_webp(im, path, cap)
        else:
            q, size = save_png(im, path, cap)
        ok = size <= cap
        failed = failed or not ok
        rows.append((name, f"{im.size[0]}x{im.size[1]}", im.mode, q, size, cap, ok, time.time() - t0))
    print()
    print(f"{'file':<22}{'size':<12}{'mode':<6}{'q':<5}{'bytes':>9}{'cap':>9}  ok   secs")
    print("-" * 74)
    for (name, dims, mode, q, size, cap, ok, secs) in rows:
        print(f"{name + '.' + ('webp' if name != 'favicon' else 'png'):<22}{dims:<12}{mode:<6}{q:<5}{size:>9}{cap:>9}  {'yes' if ok else 'NO ':>3}  {secs:5.1f}")
    print()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
