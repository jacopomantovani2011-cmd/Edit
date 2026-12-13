"""Drawing primitives: palette, text sprites, stick figure, icons (cairo + Pillow)."""
from __future__ import annotations

import math
from functools import lru_cache

import cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .config import ASSETS

FONT_HEAD = str(ASSETS / "fonts" / "Anton-Regular.woff")
FONT_BODY = str(ASSETS / "fonts" / "Inter-ExtraBold.otf")


# --------------------------------------------------------------------------- colour / easing
def hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def ease_out_back(x, s=1.70158):
    x = clamp(x)
    x -= 1
    return 1 + (s + 1) * x ** 3 + s * x ** 2


def appear(t, start=0.0, dur=0.45):
    return ease_out_back((t - start) / dur) if t > start else 0.0


class Style:
    def __init__(self, cfg_style: dict, W: int, H: int):
        self.W, self.H = W, H
        self.S = W / 1920.0
        for k, v in cfg_style.items():
            setattr(self, k, hex_rgb(v))


# --------------------------------------------------------------------------- text sprites
@lru_cache(maxsize=64)
def _font(path: str, size: int):
    return ImageFont.truetype(path, size)


def _wrap(text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def pil_to_surface(img: Image.Image) -> cairo.ImageSurface:
    arr = np.asarray(img.convert("RGBA"), dtype=np.uint16)
    a = arr[..., 3:4]
    prem = (arr[..., :3] * a // 255).astype(np.uint8)
    bgra = np.empty(arr.shape[:2] + (4,), np.uint8)
    bgra[..., 0], bgra[..., 1], bgra[..., 2] = prem[..., 2], prem[..., 1], prem[..., 0]
    bgra[..., 3] = arr[..., 3]
    h, w = bgra.shape[:2]
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    stride = surf.get_stride()
    dst = np.ndarray(shape=(h, stride), dtype=np.uint8, buffer=surf.get_data())
    dst[:, : w * 4] = bgra.reshape(h, w * 4)
    surf.mark_dirty()
    return surf


@lru_cache(maxsize=512)
def text_sprite(text: str, size: int, color=(1, 1, 1), font: str = "head", max_w: int = 1600,
                stroke: int = 0, stroke_color=(0, 0, 0), align: str = "center",
                line_gap: float = 1.05) -> cairo.ImageSurface:
    f = _font(FONT_HEAD if font == "head" else FONT_BODY, size)
    lines = _wrap(text, f, max_w) or [" "]
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * line_gap)
    widths = [int(f.getlength(l)) for l in lines]
    pad = stroke + 8
    W = max(widths) + 2 * pad
    H = lh * len(lines) + 2 * pad
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c255 = tuple(int(c * 255) for c in color) + (255,)
    s255 = tuple(int(c * 255) for c in stroke_color) + (255,)
    for i, (l, w) in enumerate(zip(lines, widths)):
        x = pad + (W - 2 * pad - w) / 2 if align == "center" else pad
        d.text((x, pad + i * lh), l, font=f, fill=c255, stroke_width=stroke, stroke_fill=s255)
    return pil_to_surface(img)


def draw_sprite(ctx, surf, cx, cy, scale=1.0, alpha=1.0, anchor="center", rot=0.0):
    if alpha <= 0.001 or scale <= 0.001:
        return
    w, h = surf.get_width(), surf.get_height()
    ctx.save()
    ctx.translate(cx, cy)
    if rot:
        ctx.rotate(rot)
    ctx.scale(scale, scale)
    ox = {"center": -w / 2, "left": 0, "right": -w}[anchor]
    ctx.set_source_surface(surf, ox, -h / 2)
    ctx.paint_with_alpha(alpha)
    ctx.restore()


def text(ctx, st: Style, s: str, cx, cy, size, color=None, font="head", max_w=1600, scale=1.0,
         alpha=1.0, anchor="center", stroke=0, rot=0.0):
    if not s:
        return
    surf = text_sprite(s, int(size * st.S), color or st.ink, font, int(max_w * st.S),
                       int(stroke * st.S), st.shadow)
    draw_sprite(ctx, surf, cx, cy, scale, alpha, anchor, rot)


# --------------------------------------------------------------------------- shapes
def rgb(ctx, c, a=1.0):
    ctx.set_source_rgba(c[0], c[1], c[2], a)


def round_rect(ctx, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    ctx.close_path()


def circle(ctx, x, y, r):
    ctx.new_sub_path()
    ctx.arc(x, y, r, 0, 2 * math.pi)


def arrow(ctx, x1, y1, x2, y2, width, color, head=None, progress=1.0, alpha=1.0):
    if progress <= 0:
        return
    x2p, y2p = x1 + (x2 - x1) * progress, y1 + (y2 - y1) * progress
    head = head or width * 3
    ang = math.atan2(y2p - y1, x2p - x1)
    ctx.save()
    rgb(ctx, color, alpha)
    ctx.set_line_width(width)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.move_to(x1, y1)
    ctx.line_to(x2p - math.cos(ang) * head * 0.6, y2p - math.sin(ang) * head * 0.6)
    ctx.stroke()
    ctx.move_to(x2p, y2p)
    ctx.line_to(x2p - head * math.cos(ang - 0.45), y2p - head * math.sin(ang - 0.45))
    ctx.line_to(x2p - head * math.cos(ang + 0.45), y2p - head * math.sin(ang + 0.45))
    ctx.close_path()
    ctx.fill()
    ctx.restore()


def gradient_bg(W, H, top, bottom, vignette=0.55) -> cairo.ImageSurface:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    g = cairo.LinearGradient(0, 0, W * 0.25, H)
    g.add_color_stop_rgb(0, *top)
    g.add_color_stop_rgb(1, *bottom)
    ctx.set_source(g)
    ctx.paint()
    r = cairo.RadialGradient(W / 2, H * 0.45, H * 0.2, W / 2, H * 0.5, W * 0.75)
    r.add_color_stop_rgba(0, 0, 0, 0, 0)
    r.add_color_stop_rgba(1, 0, 0, 0, vignette)
    ctx.set_source(r)
    ctx.paint()
    return surf


# --------------------------------------------------------------------------- stick figure
# angles in degrees: 0 = pointing down, +90 = screen right, 180 = up, -90 = left
POSES = {
    #          left arm (upper, fore)   right arm            left leg            right leg       lean
    "stand":  ((-14, -6), (14, 6), (-9, -4), (9, 4), 0),
    "wave":   ((-14, -6), (128, 172), (-9, -4), (9, 4), 0),
    "point":  ((-16, -4), (88, 92), (-9, -4), (9, 4), 0),
    "think":  ((-18, -10), (28, 158), (-9, -4), (9, 4), -3),
    "shock":  ((-118, -158), (118, 158), (-18, -10), (18, 10), 0),
    "run":    ((-40, 40), (40, 100), (-35, -60), (30, -10), 10),
    "cheer":  ((-128, -150), (128, 150), (-12, -6), (12, 6), 0),
    "sad":    ((-4, 2), (4, -2), (-6, -3), (6, 3), 14),
    "frozen": ((-55, 25), (60, 120), (-32, -70), (28, -8), 8),
    "sit":    ((-22, 40), (22, -40), (82, 0), (92, 6), 0),
}

UPPER_ARM, FORE_ARM, THIGH, SHIN = 82, 78, 102, 98
TORSO, HEAD_R, NECK = 172, 48, 12


def _vec(a_deg, length):
    a = math.radians(a_deg)
    return math.sin(a) * length, math.cos(a) * length


def _lerp_pose(p, q, k):
    out = []
    for a, b in zip(p[:4], q[:4]):
        out.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
    out.append(p[4] + (q[4] - p[4]) * k)
    return out


def pose_at(pose: str, t: float, seed: float = 0.0):
    base = list(POSES.get(pose, POSES["stand"]))
    la, ra, ll, rl, lean = base
    breathe = math.sin(t * 2.2 + seed) * 2.5
    la = (la[0] - breathe, la[1] - breathe)
    ra = (ra[0] + breathe, ra[1] + breathe)
    if pose == "wave":
        ra = (ra[0], ra[1] + 22 * math.sin(t * 9))
    elif pose == "run":
        c = math.sin(t * 11 + seed)
        la = (-45 * c, -45 * c + 70)
        ra = (45 * c, 45 * c + 70)
        ll = (40 * c, 40 * c - 35 * max(0, c))
        rl = (-40 * c, -40 * c - 35 * max(0, -c))
    elif pose == "shock":
        j = math.sin(t * 40) * 3
        la, ra = (la[0] + j, la[1] + j), (ra[0] - j, ra[1] - j)
    elif pose == "cheer":
        k = math.sin(t * 7 + seed) * 10
        la, ra = (la[0] - k, la[1] - k), (ra[0] + k, ra[1] + k)
    elif pose == "think":
        ra = (ra[0] + math.sin(t * 1.5) * 3, ra[1])
    elif pose == "frozen":
        la, ra, ll, rl = POSES["frozen"][:4]
    return la, ra, ll, rl, lean


def stick_figure(ctx, st: Style, x, y, scale, pose="stand", expression="neutral", t=0.0,
                 color=None, seed=0.0, alpha=1.0, frozen=False, face_color=None, shadow=True):
    """Draws a stick figure whose feet touch (x, y)."""
    color = color or st.ink
    face_color = face_color or st.shadow
    s = scale * st.S
    la, ra, ll, rl, lean = pose_at(pose, t, seed)
    bob = 0.0
    if pose == "cheer":
        bob = -abs(math.sin(t * 7 + seed)) * 26
    elif pose == "run":
        bob = -abs(math.sin(t * 11 + seed)) * 12
    elif pose not in ("frozen", "sit") and not frozen:
        bob = math.sin(t * 2.2 + seed) * 2
    hip_y = -(THIGH + SHIN) + 6
    if pose == "sit":
        hip_y = -SHIN - 4

    ctx.save()
    ctx.translate(x, y)
    ctx.scale(s, s)
    if shadow:
        ctx.save()
        ctx.scale(1, 0.18)
        r = cairo.RadialGradient(0, 0, 4, 0, 0, 95)
        r.add_color_stop_rgba(0, 0, 0, 0, 0.35 * alpha)
        r.add_color_stop_rgba(1, 0, 0, 0, 0)
        ctx.set_source(r)
        circle(ctx, 0, 0, 95)
        ctx.fill()
        ctx.restore()
    if pose == "sit":   # little stool
        rgb(ctx, st.accent2, 0.9 * alpha)
        round_rect(ctx, -60, hip_y + 8, 120, 22, 8)
        ctx.fill()
        ctx.set_line_width(10)
        ctx.move_to(-45, hip_y + 28); ctx.line_to(-50, 0)
        ctx.move_to(45, hip_y + 28); ctx.line_to(50, 0)
        ctx.stroke()
    ctx.translate(0, bob)
    hip = (0.0, hip_y)
    lx, ly = _vec(180 - lean, TORSO)
    neck = (hip[0] + lx, hip[1] + ly)
    head = (neck[0] + _vec(180 - lean, NECK + HEAD_R)[0], neck[1] + _vec(180 - lean, NECK + HEAD_R)[1])
    shoulder = (hip[0] + lx * 0.86, hip[1] + ly * 0.86)

    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    def limb(origin, angs, l1, l2):
        e = (origin[0] + _vec(angs[0], l1)[0], origin[1] + _vec(angs[0], l1)[1])
        h = (e[0] + _vec(angs[1], l2)[0], e[1] + _vec(angs[1], l2)[1])
        ctx.move_to(*origin)
        ctx.line_to(*e)
        ctx.line_to(*h)
        return h

    # outline pass then colour pass so the figure pops on any background
    for pass_ in (0, 1):
        ctx.set_line_width(26 if pass_ == 0 else 16)
        c = st.shadow if pass_ == 0 else (mix(color, st.ice, 0.6) if frozen else color)
        rgb(ctx, c, alpha * (0.55 if pass_ == 0 else 1))
        limb(hip, ll, THIGH, SHIN)
        limb(hip, rl, THIGH, SHIN)
        ctx.move_to(*hip)
        ctx.line_to(*neck)
        limb(shoulder, la, UPPER_ARM, FORE_ARM)
        limb(shoulder, ra, UPPER_ARM, FORE_ARM)
        ctx.stroke()
        circle(ctx, head[0], head[1], HEAD_R + (5 if pass_ == 0 else 0))
        ctx.fill()

    face(ctx, head[0], head[1], HEAD_R, expression, t, face_color, alpha, seed, frozen, st)
    if frozen:
        rgb(ctx, st.ice, 0.85 * alpha)
        ctx.set_line_width(5)
        for i in range(5):
            a = i * 1.3 + seed
            cx, cy = head[0] + math.cos(a) * 70, head[1] + math.sin(a) * 70 + 60
            ctx.move_to(cx - 9, cy); ctx.line_to(cx + 9, cy)
            ctx.move_to(cx, cy - 9); ctx.line_to(cx, cy + 9)
        ctx.stroke()
    ctx.restore()
    return head


def face(ctx, hx, hy, r, expr, t, c, alpha, seed, frozen, st):
    blink = (not frozen) and ((t + seed * 0.7) % 3.4) < 0.12
    rgb(ctx, c, alpha)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ex, ey = r * 0.36, -r * 0.12
    if expr == "shock" and not blink:
        for sx in (-1, 1):
            rgb(ctx, c, alpha)
            circle(ctx, hx + sx * ex, hy + ey, r * 0.24)
            ctx.fill()
            rgb(ctx, (1, 1, 1), alpha)
            circle(ctx, hx + sx * ex, hy + ey, r * 0.13)
            ctx.fill()
            rgb(ctx, c, alpha)
            circle(ctx, hx + sx * ex, hy + ey, r * 0.07)
            ctx.fill()
    elif blink or expr == "happy":
        ctx.set_line_width(r * 0.11)
        for sx in (-1, 1):
            if expr == "happy" and not blink:
                ctx.arc(hx + sx * ex, hy + ey + r * 0.06, r * 0.12, math.pi * 1.1, math.pi * 1.9)
            else:
                ctx.move_to(hx + sx * ex - r * 0.12, hy + ey)
                ctx.line_to(hx + sx * ex + r * 0.12, hy + ey)
            ctx.stroke()
    else:
        for sx in (-1, 1):
            circle(ctx, hx + sx * ex, hy + ey, r * 0.1)
            ctx.fill()
    # brows
    ctx.set_line_width(r * 0.1)
    by = hy + ey - r * 0.3
    if expr in ("worried", "sad"):
        for sx in (-1, 1):
            ctx.move_to(hx + sx * ex * 0.45, by - r * 0.08)
            ctx.line_to(hx + sx * ex * 1.45, by + r * 0.06)
        ctx.stroke()
    elif expr in ("evil", "determined"):
        for sx in (-1, 1):
            ctx.move_to(hx + sx * ex * 0.4, by + r * 0.1)
            ctx.line_to(hx + sx * ex * 1.5, by - r * 0.06)
        ctx.stroke()
    elif expr == "shock":
        for sx in (-1, 1):
            ctx.arc(hx + sx * ex, by - r * 0.04, r * 0.18, math.pi * 1.15, math.pi * 1.85)
            ctx.stroke()
    # mouth
    my = hy + r * 0.42
    ctx.set_line_width(r * 0.11)
    if expr == "happy":
        ctx.arc(hx, my - r * 0.18, r * 0.3, math.pi * 0.15, math.pi * 0.85)
        ctx.stroke()
    elif expr == "shock":
        ctx.save()
        ctx.translate(hx, my)
        ctx.scale(1, 1.3 + 0.1 * math.sin(t * 8))
        circle(ctx, 0, 0, r * 0.15)
        ctx.restore()
        ctx.fill()
    elif expr in ("sad", "worried"):
        ctx.arc(hx, my + r * 0.2, r * 0.24, math.pi * 1.2, math.pi * 1.8)
        ctx.stroke()
    elif expr == "evil":
        ctx.move_to(hx - r * 0.34, my - r * 0.08)
        ctx.curve_to(hx - r * 0.1, my + r * 0.22, hx + r * 0.1, my + r * 0.22, hx + r * 0.34, my - r * 0.08)
        ctx.stroke()
    elif expr == "smirk":
        ctx.move_to(hx - r * 0.2, my + r * 0.04)
        ctx.curve_to(hx, my + r * 0.08, hx + r * 0.2, my + r * 0.02, hx + r * 0.3, my - r * 0.12)
        ctx.stroke()
    else:  # neutral / determined
        ctx.move_to(hx - r * 0.18, my)
        ctx.line_to(hx + r * 0.18, my)
        ctx.stroke()


# --------------------------------------------------------------------------- icons
def icon(ctx, st: Style, name: str, x, y, size, t=0.0, alpha=1.0):
    """Simple flat icons, centred at (x, y), size = approx diameter."""
    if name in (None, "none") or size < 1:
        return
    s = size / 200.0
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(s, s)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    sh = st.shadow
    if name == "clock":
        rgb(ctx, st.ink, alpha); circle(ctx, 0, 0, 92); ctx.fill()
        rgb(ctx, sh, alpha); ctx.set_line_width(12); circle(ctx, 0, 0, 92); ctx.stroke()
        for i in range(12):
            a = i * math.pi / 6
            ctx.move_to(math.cos(a) * 70, math.sin(a) * 70); ctx.line_to(math.cos(a) * 80, math.sin(a) * 80)
        ctx.set_line_width(8); ctx.stroke()
        ctx.set_line_width(12); ctx.move_to(0, 0); ctx.line_to(0, -55)
        ctx.move_to(0, 0); ctx.line_to(38, 10); ctx.stroke()
    elif name == "hourglass":
        rgb(ctx, st.accent, alpha)
        ctx.rectangle(-70, -95, 140, 18); ctx.rectangle(-70, 77, 140, 18); ctx.fill()
        rgb(ctx, st.ink, alpha)
        ctx.move_to(-55, -77); ctx.line_to(55, -77); ctx.line_to(8, 0); ctx.line_to(55, 77)
        ctx.line_to(-55, 77); ctx.line_to(-8, 0); ctx.close_path(); ctx.fill()
        rgb(ctx, st.accent, alpha)
        ctx.move_to(-30, 77); ctx.line_to(30, 77); ctx.line_to(0, 40); ctx.close_path(); ctx.fill()
    elif name == "globe":
        rgb(ctx, (0.24, 0.55, 0.95), alpha); circle(ctx, 0, 0, 90); ctx.fill()
        rgb(ctx, st.accent3, alpha)
        for (cx, cy, r) in ((-30, -30, 35), (25, 10, 40), (-20, 45, 22), (45, -45, 18)):
            circle(ctx, cx + math.sin(t) * 6, cy, r); ctx.fill()
        rgb(ctx, sh, alpha); ctx.set_line_width(10); circle(ctx, 0, 0, 90); ctx.stroke()
    elif name == "bolt":
        rgb(ctx, st.accent, alpha)
        ctx.move_to(20, -95); ctx.line_to(-55, 15); ctx.line_to(-5, 15); ctx.line_to(-25, 95)
        ctx.line_to(55, -20); ctx.line_to(5, -20); ctx.close_path(); ctx.fill_preserve()
        rgb(ctx, sh, alpha); ctx.set_line_width(8); ctx.stroke()
    elif name in ("coin", "money"):
        if name == "money":
            rgb(ctx, st.accent3, alpha); round_rect(ctx, -95, -55, 190, 110, 14); ctx.fill()
            rgb(ctx, sh, alpha); ctx.set_line_width(8); round_rect(ctx, -95, -55, 190, 110, 14); ctx.stroke()
            circle(ctx, 0, 0, 32); ctx.stroke()
        else:
            rgb(ctx, st.accent, alpha); circle(ctx, 0, 0, 88); ctx.fill()
            rgb(ctx, sh, alpha); ctx.set_line_width(10); circle(ctx, 0, 0, 88); ctx.stroke()
            circle(ctx, 0, 0, 64); ctx.set_line_width(6); ctx.stroke()
        ctx.restore()
        text(ctx, st, "$", x, y + size * 0.03, size * (0.62 if name == "coin" else 0.4), st.shadow, alpha=alpha)
        return
    elif name == "heart":
        k = 1 + 0.06 * math.sin(t * 6)
        ctx.scale(k, k)
        rgb(ctx, st.accent2, alpha)
        ctx.move_to(0, 85)
        ctx.curve_to(-120, 0, -70, -100, 0, -40)
        ctx.curve_to(70, -100, 120, 0, 0, 85)
        ctx.fill()
    elif name == "skull":
        rgb(ctx, st.ink, alpha)
        circle(ctx, 0, -15, 80); ctx.fill()
        round_rect(ctx, -45, 30, 90, 60, 14); ctx.fill()
        rgb(ctx, sh, alpha)
        circle(ctx, -30, -15, 22); circle(ctx, 30, -15, 22); ctx.fill()
        ctx.move_to(0, 15); ctx.line_to(-10, 32); ctx.line_to(10, 32); ctx.close_path(); ctx.fill()
        ctx.set_line_width(6)
        for i in (-20, 0, 20):
            ctx.move_to(i, 55); ctx.line_to(i, 88)
        ctx.stroke()
    elif name == "question":
        ctx.restore()
        text(ctx, st, "?", x, y, size * 1.1, st.accent, alpha=alpha, stroke=6)
        return
    elif name == "lightbulb":
        glow = 0.5 + 0.5 * math.sin(t * 5)
        r = cairo.RadialGradient(0, -20, 10, 0, -20, 140)
        r.add_color_stop_rgba(0, *st.accent, 0.5 * glow * alpha)
        r.add_color_stop_rgba(1, *st.accent, 0)
        ctx.set_source(r); circle(ctx, 0, -20, 140); ctx.fill()
        rgb(ctx, st.accent, alpha); circle(ctx, 0, -25, 65); ctx.fill()
        rgb(ctx, st.ink, alpha); round_rect(ctx, -32, 38, 64, 48, 10); ctx.fill()
        rgb(ctx, sh, alpha); ctx.set_line_width(7)
        ctx.move_to(-32, 55); ctx.line_to(32, 55); ctx.move_to(-32, 70); ctx.line_to(32, 70); ctx.stroke()
    elif name == "bomb":
        rgb(ctx, sh, alpha); circle(ctx, -10, 15, 75); ctx.fill()
        rgb(ctx, st.ink, alpha * 0.3); circle(ctx, -35, -10, 18); ctx.fill()
        rgb(ctx, st.ink, alpha); ctx.set_line_width(10)
        ctx.move_to(35, -40); ctx.curve_to(60, -70, 70, -80, 85, -75); ctx.stroke()
        rgb(ctx, st.accent, alpha); circle(ctx, 88, -78, 12 + 5 * math.sin(t * 20)); ctx.fill()
    elif name == "rocket":
        ctx.rotate(0.6)
        rgb(ctx, st.ink, alpha)
        ctx.move_to(0, -100); ctx.curve_to(45, -60, 40, 30, 30, 60); ctx.line_to(-30, 60)
        ctx.curve_to(-40, 30, -45, -60, 0, -100); ctx.fill()
        rgb(ctx, st.accent2, alpha)
        ctx.move_to(-30, 20); ctx.line_to(-60, 75); ctx.line_to(-28, 60); ctx.fill()
        ctx.move_to(30, 20); ctx.line_to(60, 75); ctx.line_to(28, 60); ctx.fill()
        rgb(ctx, (0.24, 0.55, 0.95), alpha); circle(ctx, 0, -35, 16); ctx.fill()
        rgb(ctx, st.accent, alpha)
        f = 40 + 18 * math.sin(t * 25)
        ctx.move_to(-20, 62); ctx.line_to(0, 62 + f); ctx.line_to(20, 62); ctx.fill()
    elif name == "star":
        ctx.rotate(t * 0.8)
        rgb(ctx, st.accent, alpha)
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = 92 if i % 2 == 0 else 40
            (ctx.move_to if i == 0 else ctx.line_to)(math.cos(a) * rr, math.sin(a) * rr)
        ctx.close_path(); ctx.fill()
    elif name == "brain":
        rgb(ctx, st.accent2, alpha)
        for (cx, cy, r) in ((-35, -20, 50), (30, -25, 52), (-40, 30, 42), (35, 28, 45), (0, 0, 50)):
            circle(ctx, cx, cy, r); ctx.fill()
        rgb(ctx, sh, alpha * 0.6); ctx.set_line_width(7)
        ctx.move_to(0, -70); ctx.curve_to(-15, -20, 15, 20, 0, 70); ctx.stroke()
    elif name == "sun":
        rgb(ctx, st.accent, alpha)
        ctx.save(); ctx.rotate(t * 0.5)
        for i in range(12):
            a = i * math.pi / 6
            ctx.move_to(math.cos(a) * 70, math.sin(a) * 70); ctx.line_to(math.cos(a) * 98, math.sin(a) * 98)
        ctx.set_line_width(12); ctx.stroke(); ctx.restore()
        circle(ctx, 0, 0, 58); ctx.fill()
    ctx.restore()
