"""The 12 animated scene templates the script can ask for."""
from __future__ import annotations

import math
import random

import cairo

from .draw import (appear, arrow, circle, clamp, ease_in_out, ease_out_cubic, icon, mix, rgb,
                   round_rect, stick_figure, text)


def _fmt_number(x: float, decimals: int) -> str:
    if decimals == 0:
        return f"{int(round(x)):,}"
    return f"{x:,.{decimals}f}"


def _decimals(*vals) -> int:
    d = 0
    for v in vals:
        if v is None:
            continue
        s = f"{v}"
        if "." in s and not s.endswith(".0"):
            d = max(d, min(2, len(s.split(".")[1])))
    return d


# --------------------------------------------------------------------------- templates
def t_hero(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    k = appear(t, 0.0, 0.5)
    has_prop = v.get("prop") not in (None, "none")
    fx = W * (0.42 if has_prop else 0.5)
    stick_figure(ctx, st, fx, H * 0.80, 1.25 * k + 0.0001, v.get("pose") or "stand",
                 v.get("expression") or "neutral", t, seed=seed, frozen=v.get("pose") == "frozen")
    if has_prop:
        kp = appear(t, 0.25, 0.5)
        icon(ctx, st, v["prop"], W * 0.64, H * 0.42 + math.sin(t * 2) * 12 * S, 230 * S * kp, t)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W / 2, H * 0.90, 58, st.ink, font="head",
             alpha=clamp((t - 0.35) / 0.3), stroke=5)


def t_counter(ctx, st, v, t, dur, seed):
    W, H = st.W, st.H
    a, b = v.get("number_from") or 0, v.get("number_to")
    if b is None:
        b = a
    dec = _decimals(a, b)
    p = ease_out_cubic((t - 0.2) / max(0.6, dur * 0.65))
    val = a + (b - a) * p
    s = f"{v.get('prefix') or ''}{_fmt_number(val, dec)}{v.get('suffix') or ''}"
    k = appear(t, 0.0, 0.45)
    pulse = 1 + 0.04 * math.sin(t * 6) * (1 - p)
    text(ctx, st, s, W * 0.56, H * 0.44, 230, st.accent, scale=k * pulse, stroke=8, max_w=1500)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W * 0.56, H * 0.68, 64, st.ink, alpha=clamp((t - 0.3) / 0.3),
             max_w=1200, stroke=4)
    stick_figure(ctx, st, W * 0.13, H * 0.86, 0.85 * appear(t, 0.15) + 1e-4, "point",
                 v.get("expression") or "shock", t, seed=seed)


def t_clock(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    mode = v.get("mode") or "running"
    cx, cy, R = W * 0.34, H * 0.50, 300 * S * appear(t, 0, 0.5)
    if R <= 1:
        return
    shake = (math.sin(t * 50) * 2 * S) if mode == "frozen" else 0
    cx += shake
    face_col = mix(st.ink, st.ice, 0.55) if mode == "frozen" else st.ink
    rgb(ctx, st.shadow, 0.5); circle(ctx, cx + 10 * S, cy + 14 * S, R); ctx.fill()
    rgb(ctx, face_col); circle(ctx, cx, cy, R); ctx.fill()
    rgb(ctx, st.accent2 if mode != "frozen" else st.ice); ctx.set_line_width(22 * S)
    circle(ctx, cx, cy, R); ctx.stroke()
    rgb(ctx, st.shadow)
    for i in range(60):
        a = i * math.pi / 30
        r1 = R * (0.80 if i % 5 == 0 else 0.86)
        ctx.set_line_width((10 if i % 5 == 0 else 4) * S)
        ctx.move_to(cx + math.cos(a) * r1, cy + math.sin(a) * r1)
        ctx.line_to(cx + math.cos(a) * R * 0.9, cy + math.sin(a) * R * 0.9)
        ctx.stroke()
    if mode == "frozen":
        sec, minute, hour = 0.6, 0.15, -0.6
    elif mode == "fast":
        minute = t * 6.0
        hour = minute / 12
        sec = t * 40
    else:
        sec = t * 2 * math.pi / 60 * 1.0 + 1.2
        minute = 0.15 + t * 0.002
        hour = -0.6
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    for ang, length, width, col in ((hour, 0.5, 20, st.shadow), (minute, 0.72, 14, st.shadow),
                                     (sec, 0.82, 6, st.accent2)):
        ctx.set_line_width(width * S)
        rgb(ctx, col)
        ctx.move_to(cx, cy)
        ctx.line_to(cx + math.sin(ang) * R * length, cy - math.cos(ang) * R * length)
        ctx.stroke()
    rgb(ctx, st.accent2); circle(ctx, cx, cy, 16 * S); ctx.fill()
    if mode == "frozen":   # frost cracks
        rnd = random.Random(int(seed * 1000))
        rgb(ctx, (1, 1, 1), 0.85)
        ctx.set_line_width(4 * S)
        grow = clamp(t / 1.2)
        for _ in range(7):
            a = rnd.uniform(0, 2 * math.pi)
            x, y = cx + math.cos(a) * R * 0.2, cy + math.sin(a) * R * 0.2
            ctx.move_to(x, y)
            for j in range(4):
                a += rnd.uniform(-0.6, 0.6)
                step = R * 0.2 * grow
                x, y = x + math.cos(a) * step, y + math.sin(a) * step
                ctx.line_to(x, y)
            ctx.stroke()
    readout = v.get("text") or ("00:00:00" if mode == "frozen" else "")
    if readout:
        col = st.ice if mode == "frozen" else st.accent
        text(ctx, st, readout, W * 0.73, H * 0.43, 150, col, scale=appear(t, 0.2), stroke=7, max_w=760)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W * 0.73, H * 0.62, 58, st.ink, alpha=clamp((t - 0.35) / 0.3),
             max_w=720, stroke=4)


def t_kinetic(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    words = (v.get("text") or "").upper().split()
    if not words:
        return
    longest = max(range(len(words)), key=lambda i: len(words[i]))
    span = max(0.6, min(dur * 0.55, 0.28 * len(words)))
    # lay words out in lines of <= ~16 characters
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and sum(len(words[j]) + 1 for j in cur) + len(w) > 16:
            lines.append(cur)
            cur = []
        cur.append(i)
    lines.append(cur)
    size = 150 if len(lines) <= 2 else 118
    lh = size * 1.12 * S
    y0 = H * 0.5 - (len(lines) - 1) * lh / 2
    from .draw import _font, FONT_HEAD
    f = _font(FONT_HEAD, int(size * S))
    gap = f.getlength(" ")
    for li, line in enumerate(lines):
        widths = [f.getlength(words[i]) for i in line]
        x = W / 2 - (sum(widths) + gap * (len(line) - 1)) / 2
        for i, w in zip(line, widths):
            start = span * i / max(1, len(words))
            k = appear(t, start, 0.35)
            col = st.accent if i == longest else st.ink
            text(ctx, st, words[i], x + w / 2, y0 + li * lh, size, col, scale=k, stroke=7,
                 rot=(1 - clamp(k)) * 0.2)
            x += w + gap


def t_compare(ctx, st, v, t, dur, seed):
    W, H = st.W, st.H
    for side, xf, delay in (("left", 0.27, 0.0), ("right", 0.73, 0.2)):
        k = appear(t, delay, 0.5)
        stick_figure(ctx, st, W * xf, H * 0.80, 1.0 * k + 1e-4, v.get(f"{side}_pose") or "stand",
                     v.get(f"{side}_expression") or "neutral", t, seed=seed + (0 if side == "left" else 3),
                     color=st.ink if side == "left" else mix(st.ink, st.accent, 0.35),
                     frozen=v.get(f"{side}_pose") == "frozen")
        lab = v.get(f"{side}_label")
        if lab:
            text(ctx, st, lab.upper(), W * xf, H * 0.17, 76, st.accent if side == "left" else st.accent2,
                 scale=appear(t, delay + 0.15), stroke=6, max_w=760)
    text(ctx, st, "VS", W / 2, H * 0.48, 120, st.ink, alpha=0.9, scale=appear(t, 0.35), stroke=8)
    if v.get("text"):
        text(ctx, st, v["text"].upper(), W / 2, H * 0.92, 56, st.ink, alpha=clamp((t - 0.8) / 0.3), stroke=5)


def t_chain(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    steps = (v.get("steps") or [])[:4]
    n = len(steps)
    if not n:
        return
    per = max(0.45, min(1.4, dur * 0.7 / n))
    bw, bh = (1600 / n - 120) * S, 230 * S
    xs = [W * (0.5 + (i - (n - 1) / 2) * (1 / n) * 0.86) for i in range(n)]
    cols = [st.accent, st.accent3, st.accent2, st.ice]
    for i, (x, s) in enumerate(zip(xs, steps)):
        k = appear(t, i * per, 0.45)
        if k <= 0:
            continue
        ctx.save()
        ctx.translate(x, H * 0.5)
        ctx.scale(k, k)
        rgb(ctx, st.shadow, 0.55); round_rect(ctx, -bw / 2 + 10 * S, -bh / 2 + 14 * S, bw, bh, 34 * S); ctx.fill()
        rgb(ctx, cols[i % 4]); round_rect(ctx, -bw / 2, -bh / 2, bw, bh, 34 * S); ctx.fill()
        ctx.restore()
        text(ctx, st, s.upper(), x, H * 0.5, 62 if n > 3 else 70, st.shadow, scale=k, max_w=bw / S - 40)
        if i > 0:
            pr = ease_in_out((t - i * per + 0.35) / 0.35)
            arrow(ctx, xs[i - 1] + bw / 2 + 12 * S, H * 0.5, x - bw / 2 - 14 * S, H * 0.5, 12 * S,
                  st.ink, head=34 * S, progress=pr)
    stick_figure(ctx, st, W * 0.5, H * 0.97, 0.5, "think", "worried", t, seed=seed, shadow=False,
                 alpha=clamp((t - 0.4) / 0.4))


def t_crowd(ctx, st, v, t, dur, seed):
    W, H = st.W, st.H
    n = int(clamp(v.get("count") or 18, 4, 40))
    frozen = v.get("mode") == "frozen"
    rnd = random.Random(int(seed * 997) + n)
    rows = 3 if n > 14 else 2
    per_row = math.ceil(n / rows)
    hi = n - per_row // 2 - 1 if n > per_row else n // 2   # front row, near the centre
    idx = 0
    for r in range(rows):
        depth = r / max(1, rows - 1)
        sc = (0.30 + 0.22 * depth) * (1.25 if n <= 10 else 1.0)
        y = H * (0.50 + 0.36 * depth) if rows > 1 else H * 0.8
        for c in range(per_row):
            if idx >= n:
                break
            x = W * (0.10 + 0.80 * (c + 0.5 * (r % 2)) / max(1, per_row - 0.5)) + rnd.uniform(-12, 12)
            is_hi = idx == hi
            pose = (v.get("pose") or "shock") if is_hi else ("frozen" if frozen else rnd.choice(
                ["stand", "run", "stand", "wave", "think"]))
            k = appear(t, 0.03 * idx, 0.4)
            stick_figure(ctx, st, x, y, (sc * (1.25 if is_hi else 1)) * k + 1e-4, pose,
                         (v.get("expression") or "shock") if is_hi else rnd.choice(["neutral", "happy", "neutral"]),
                         0 if (frozen and not is_hi) else t, seed=idx * 1.7,
                         color=st.accent if is_hi else mix(st.ink, st.bg_bottom, 0.35 + 0.3 * (1 - depth)),
                         frozen=frozen and not is_hi)
            idx += 1
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W / 2, H * 0.14, 76, st.ink, scale=appear(t, 0.3), stroke=6)


def t_planet(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    eff = v.get("effect") or "spin"
    rnd = random.Random(7)
    for i in range(90):   # stars
        x, y = rnd.uniform(0, W), rnd.uniform(0, H)
        tw = 0.4 + 0.6 * abs(math.sin(t * rnd.uniform(0.5, 2) + i))
        rgb(ctx, st.ink, 0.6 * tw)
        circle(ctx, x, y, rnd.uniform(1, 3) * S)
        ctx.fill()
    cx, cy = W * 0.5, H * 0.53
    R = 330 * S * appear(t, 0, 0.6)
    if R <= 1:
        return
    glow_k = 1 + (0.25 * math.sin(t * 3) if eff == "glow" else 0)
    g = cairo.RadialGradient(cx, cy, R * 0.9, cx, cy, R * 1.35 * glow_k)
    gc = st.accent2 if eff == "glow" else (0.45, 0.75, 1.0)
    g.add_color_stop_rgba(0, *gc, 0.45)
    g.add_color_stop_rgba(1, *gc, 0)
    ctx.set_source(g); circle(ctx, cx, cy, R * 1.4); ctx.fill()
    ctx.save()
    circle(ctx, cx, cy, R)
    ctx.clip()
    rgb(ctx, (0.16, 0.45, 0.86)); ctx.paint()
    spin = 0 if eff == "freeze" else t * 40 * S
    rnd = random.Random(3)
    blobs = [(rnd.uniform(-1.2, 1.2), rnd.uniform(-0.8, 0.8), rnd.uniform(0.12, 0.3)) for _ in range(16)]
    rgb(ctx, st.accent3)
    for bx, by, br in blobs:
        x = cx + ((bx * R + spin) % (2.6 * R)) - 1.3 * R
        circle(ctx, x, cy + by * R, br * R)
        ctx.fill()
    rgb(ctx, (1, 1, 1), 0.9)      # ice caps
    circle(ctx, cx, cy - R * 1.02, R * 0.32); ctx.fill()
    circle(ctx, cx, cy + R * 1.04, R * 0.26); ctx.fill()
    sh = cairo.RadialGradient(cx - R * 0.35, cy - R * 0.35, R * 0.2, cx, cy, R * 1.05)
    sh.add_color_stop_rgba(0, 1, 1, 1, 0.12)
    sh.add_color_stop_rgba(0.7, 0, 0, 0, 0)
    sh.add_color_stop_rgba(1, 0, 0, 0, 0.45)
    ctx.set_source(sh); ctx.paint()
    if eff == "freeze":
        rgb(ctx, st.ice, 0.55 * clamp(t / 1.5)); ctx.paint()
    ctx.restore()
    if eff == "crack":
        rnd = random.Random(11)
        grow = clamp(t / max(1.0, dur * 0.6))
        ctx.set_line_width(7 * S)
        rgb(ctx, st.accent, 0.95)
        for _ in range(6):
            a = rnd.uniform(0, 2 * math.pi)
            x, y = cx, cy
            ctx.move_to(x, y)
            for _ in range(5):
                a += rnd.uniform(-0.5, 0.5)
                x, y = x + math.cos(a) * R * 0.22 * grow, y + math.sin(a) * R * 0.22 * grow
                ctx.line_to(x, y)
            ctx.stroke()
    if v.get("prop") == "sun" or v.get("pose") == "sun":
        icon(ctx, st, "sun", W * 0.12, H * 0.2, 220 * S, t)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W / 2, H * 0.1, 70, st.ink, alpha=clamp((t - 0.3) / 0.3), stroke=6)


def t_bars(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    items = [i for i in (v.get("items") or []) if i.get("value") is not None][:5]
    if not items:
        return
    vmax = max(abs(i["value"]) for i in items) or 1
    n = len(items)
    base_y, top_y = H * 0.80, H * 0.26
    bw = min(260, 1300 / n * 0.6) * S
    cols = [st.accent, st.accent2, st.accent3, st.ice, st.ink]
    dec = _decimals(*[i["value"] for i in items])
    rgb(ctx, st.ink, 0.6); ctx.set_line_width(5 * S)
    ctx.move_to(W * 0.12, base_y); ctx.line_to(W * 0.88, base_y); ctx.stroke()
    for i, it in enumerate(items):
        x = W * (0.5 + (i - (n - 1) / 2) * 0.76 / n)
        p = ease_out_cubic((t - 0.2 - i * 0.18) / 0.9)
        h = (base_y - top_y) * abs(it["value"]) / vmax * p
        rgb(ctx, cols[i % 5]); round_rect(ctx, x - bw / 2, base_y - h, bw, h + 1, 16 * S); ctx.fill()
        if p > 0:
            val = f"{_fmt_number(it['value'] * p, dec)}{v.get('suffix') or ''}"
            text(ctx, st, val, x, base_y - h - 44 * S, 58, st.ink, alpha=clamp(p * 2), stroke=4)
        text(ctx, st, it["label"].upper(), x, base_y + 56 * S, 46, st.ink, max_w=1300 / n - 20,
             alpha=clamp((t - 0.1) / 0.3), font="body")
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W / 2, H * 0.12, 72, st.accent, scale=appear(t, 0), stroke=6)


def t_timeline(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    marks = (v.get("marks") or [])[:6]
    n = len(marks)
    active = int(clamp(v.get("active") if v.get("active") is not None else n - 1, 0, n - 1))
    y = H * 0.58
    x0, x1 = W * 0.1, W * 0.9
    xs = [x0 + (x1 - x0) * i / max(1, n - 1) for i in range(n)]
    draw_k = ease_out_cubic(t / 0.6)
    rgb(ctx, st.ink, 0.35); ctx.set_line_width(14 * S); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.move_to(x0, y); ctx.line_to(x0 + (x1 - x0) * draw_k, y); ctx.stroke()
    prog = ease_in_out((t - 0.3) / max(0.8, dur * 0.45))
    target = xs[active]
    xp = x0 + (target - x0) * prog
    rgb(ctx, st.accent); ctx.move_to(x0, y); ctx.line_to(xp, y); ctx.stroke()
    for i, (x, m) in enumerate(zip(xs, marks)):
        k = appear(t, 0.1 + i * 0.08)
        on = i < active or (i == active and prog > 0.98)
        rr = (22 + (8 * math.sin(t * 6) if i == active and on else 0)) * S * k
        rgb(ctx, st.accent if on else st.ink); circle(ctx, x, y, rr); ctx.fill()
        text(ctx, st, m.upper(), x, y + 80 * S, 50 if n > 4 else 60, st.accent if i == active else st.ink,
             scale=k, max_w=(x1 - x0) / S / n, stroke=4)
    stick_figure(ctx, st, xp, y - 22 * S, 0.62, "run" if prog < 0.98 else "shock",
                 "determined" if prog < 0.98 else "shock", t, seed=seed, shadow=False)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W / 2, H * 0.16, 80, st.ink, scale=appear(t, 0.1), stroke=6)


def t_question(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    stick_figure(ctx, st, W * 0.3, H * 0.82, 1.15 * appear(t, 0) + 1e-4, v.get("pose") or "think",
                 v.get("expression") or "worried", t, seed=seed)
    k = appear(t, 0.15, 0.6)
    text(ctx, st, "?", W * 0.66, H * 0.42, 520, st.accent, scale=k, stroke=12, rot=math.sin(t * 2.2) * 0.08)
    if v.get("text"):
        text(ctx, st, v["text"].upper(), W * 0.5, H * 0.92, 64, st.ink, alpha=clamp((t - 0.4) / 0.3),
             stroke=5, max_w=1700)


def t_checklist(ctx, st, v, t, dur, seed):
    W, H, S = st.W, st.H, st.S
    items = (v.get("items") or [])[:4]
    n = len(items)
    if v.get("label"):
        text(ctx, st, v["label"].upper(), W * 0.40, H * 0.15, 84, st.accent, scale=appear(t, 0), stroke=6)
    per = max(0.5, min(1.6, dur * 0.7 / max(1, n)))
    for i, it in enumerate(items):
        y = H * (0.34 + 0.16 * i) + (H * 0.08 if n <= 2 else 0)
        k = appear(t, 0.3 + i * per, 0.4)
        if k <= 0:
            continue
        x = W * 0.09
        ok = it.get("ok")
        col = st.accent3 if ok else (st.accent2 if ok is False else st.ink)
        rgb(ctx, col); round_rect(ctx, x, y - 42 * S * k, 84 * S * k, 84 * S * k, 18 * S); ctx.fill()
        rgb(ctx, st.shadow); ctx.set_line_width(12 * S); ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        cx, cy = x + 42 * S, y
        if k > 0.6:
            if ok:
                ctx.move_to(cx - 20 * S, cy); ctx.line_to(cx - 4 * S, cy + 18 * S); ctx.line_to(cx + 22 * S, cy - 18 * S)
            else:
                ctx.move_to(cx - 18 * S, cy - 18 * S); ctx.line_to(cx + 18 * S, cy + 18 * S)
                ctx.move_to(cx + 18 * S, cy - 18 * S); ctx.line_to(cx - 18 * S, cy + 18 * S)
            ctx.stroke()
        text(ctx, st, it["label"].upper(), x + 120 * S, y, 66, st.ink, anchor="left", alpha=clamp(k),
             max_w=1000, stroke=4)
    last_ok = items[-1].get("ok") if items else True
    stick_figure(ctx, st, W * 0.83, H * 0.86, 0.95, "point" if last_ok else "shock",
                 "happy" if last_ok else "worried", t, seed=seed)


TEMPLATES = {
    "hero": t_hero, "counter": t_counter, "clock": t_clock, "kinetic": t_kinetic,
    "compare": t_compare, "chain": t_chain, "crowd": t_crowd, "planet": t_planet,
    "bars": t_bars, "timeline": t_timeline, "question": t_question, "checklist": t_checklist,
}
