"""PHASE 3 - one video clip per scene, exactly as long as its audio.

stickman : code-drawn animation (templates.py)
ai_images: one generated image every N seconds with a slow Ken Burns zoom/pan
Both modes share the same look: palette, fonts, gradient background, HUD, captions, chapter cards.
"""
from __future__ import annotations

import base64
import math
import multiprocessing as mp
import os
import random
import subprocess
import zlib
from pathlib import Path

import cairo

from . import draw as D
from .templates import TEMPLATES
from .tts import SR
from .util import Progress, log, read_json, sha, write_json_atomic

RENDER_VERSION = 3
CARD = 1.7            # seconds of chapter title card
TOP_LABEL_TEMPLATES = {"compare", "crowd", "planet", "bars", "timeline", "checklist"}


# --------------------------------------------------------------------------- timeline
def build_timeline(script: dict, fps: int) -> list[dict]:
    """Frame-exact placement of every scene (no drift over 40 minutes)."""
    items, t = [], 0.0
    nch = len(script["chapters"])
    for ch in script["chapters"]:
        for si, sc in enumerate(ch["scenes"]):
            dur = sc["audio_samples"] / SR
            f0, f1 = round(t * fps), round((t + dur) * fps)
            items.append({"scene": sc, "chapter": {"index": ch["index"], "title": ch["title"],
                                                    "kind": ch.get("kind", ""), "count": nch},
                          "first_in_chapter": si == 0, "start": t, "end": t + dur, "f0": f0, "f1": f1})
            t += dur
    total_frames = items[-1]["f1"] if items else 0
    for it in items:
        it["total_frames"] = total_frames
    return items


# --------------------------------------------------------------------------- shared frame layers
_BG_CACHE: dict = {}


def background(st: D.Style, kind: str) -> cairo.ImageSurface:
    key = (st.W, st.H, kind)
    if key not in _BG_CACHE:
        top, bot = st.bg_top, st.bg_bottom
        if kind == "dark":
            bot = D.mix(bot, st.accent2, 0.22)
            top = D.mix(top, (0, 0, 0), 0.2)
        elif kind == "cosmic":
            top = D.mix(top, (0, 0, 0), 0.45)
            bot = D.mix(bot, (0, 0, 0), 0.3)
        _BG_CACHE[key] = D.gradient_bg(st.W, st.H, top, bot)
    return _BG_CACHE[key]


def particles(ctx, st, t, seed):
    rnd = random.Random(seed)
    for _ in range(28):
        x0, y0 = rnd.uniform(0, st.W), rnd.uniform(0, st.H)
        sp, r = rnd.uniform(6, 22), rnd.uniform(2, 6) * st.S
        y = (y0 - t * sp * st.S) % st.H
        x = x0 + math.sin(t * 0.6 + x0) * 14 * st.S
        D.rgb(ctx, st.ink, 0.07)
        D.circle(ctx, x, y, r)
        ctx.fill()


def caption(ctx, st, s, t):
    k = D.appear(t, 0.2, 0.4)
    if k <= 0:
        return
    surf = D.text_sprite(s.upper(), int(66 * st.S), st.shadow, "head", int(1500 * st.S))
    w, h = surf.get_width(), surf.get_height()
    cx, cy = st.W / 2, st.H * 0.09
    ctx.save()
    ctx.translate(cx, cy)
    ctx.scale(k, k)
    D.rgb(ctx, st.shadow, 0.45)
    D.round_rect(ctx, -w / 2 - 30 * st.S + 8 * st.S, -h / 2 + 8 * st.S, w + 60 * st.S, h, h / 2)
    ctx.fill()
    D.rgb(ctx, st.accent)
    D.round_rect(ctx, -w / 2 - 30 * st.S, -h / 2, w + 60 * st.S, h, h / 2)
    ctx.fill()
    ctx.restore()
    D.draw_sprite(ctx, surf, cx, cy, k)


def hud(ctx, st, item, frame, channel):
    ch = item["chapter"]
    S = st.S
    label = f"{ch['index']:02d}  {ch['title'].upper()}"
    surf = D.text_sprite(label, int(30 * S), st.ink, "body", 1200)
    D.rgb(ctx, st.shadow, 0.5)
    D.round_rect(ctx, 34 * S, 30 * S, surf.get_width() + 30 * S, surf.get_height() + 6 * S, 12 * S)
    ctx.fill()
    D.draw_sprite(ctx, surf, 49 * S, 30 * S + 3 * S + surf.get_height() / 2, anchor="left", alpha=0.9)
    D.text(ctx, st, channel, st.W - 40 * S, st.H - 44 * S, 26, st.ink, font="body", anchor="right", alpha=0.45)
    p = frame / max(1, item["total_frames"])
    D.rgb(ctx, st.shadow, 0.6)
    ctx.rectangle(0, st.H - 8 * S, st.W, 8 * S)
    ctx.fill()
    D.rgb(ctx, st.accent)
    ctx.rectangle(0, st.H - 8 * S, st.W * p, 8 * S)
    ctx.fill()


def chapter_card(ctx, st, item, t):
    """Slide-in / slide-out title card at the start of each chapter."""
    if t > CARD:
        return
    S = st.S
    ch = item["chapter"]
    kin = D.ease_out_cubic(t / 0.35)
    kout = D.ease_in_out((t - (CARD - 0.35)) / 0.35)
    x = -st.W * (1 - kin) + st.W * kout
    ctx.save()
    ctx.translate(x, 0)
    D.rgb(ctx, st.shadow, 0.92)
    ctx.rectangle(0, 0, st.W, st.H)
    ctx.fill()
    D.rgb(ctx, st.accent)
    ctx.rectangle(0, st.H * 0.5 + 105 * S, st.W, 10 * S)
    ctx.fill()
    D.text(ctx, st, f"CHAPTER {ch['index']}", st.W / 2, st.H * 0.33, 64, st.accent, font="body")
    D.text(ctx, st, ch["title"].upper(), st.W / 2, st.H * 0.5, 150, st.ink, max_w=1700, stroke=6)
    ctx.restore()


# --------------------------------------------------------------------------- AI images
def _image_paths(paths, item, cfg) -> list[Path]:
    dur = item["end"] - item["start"]
    n = max(1, round(dur / cfg["ai_images"]["seconds_per_image"]))
    return [paths.visuals / "img" / f"{item['scene']['id']}_{k}.png" for k in range(n)]


def generate_images(timeline, cfg, paths, st) -> None:
    (paths.visuals / "img").mkdir(exist_ok=True)
    jobs = [(it, k, p) for it in timeline for k, p in enumerate(_image_paths(paths, it, cfg))]
    prog = Progress("images", len(jobs), "images")
    ac = cfg["ai_images"]
    for it, k, p in jobs:
        sc = it["scene"]
        prompt = (f"{ac['style']}. Scene: {sc.get('visual_description') or sc['narration']}. "
                  f"Variation {k + 1}: {'wide establishing shot' if k % 2 == 0 else 'close-up detail'}. "
                  "Recurring character: a simple white stick figure with a round head. No words, no letters.")
        meta = p.with_suffix(".json")
        key = sha(prompt, ac["provider"], ac["model"])
        if p.exists() and meta.exists() and read_json(meta).get("key") == key:
            prog.skip()
            continue
        if ac["provider"] == "openai":
            import requests
            api_key = os.environ.get("OPENAI_API_KEY")
            if not api_key:
                raise SystemExit("visual_mode ai_images needs OPENAI_API_KEY in .env "
                                 "(or ai_images.provider: placeholder for an offline test)")
            r = requests.post("https://api.openai.com/v1/images/generations",
                              headers={"Authorization": f"Bearer {api_key}"},
                              json={"model": ac["model"], "prompt": prompt, "size": "1536x1024", "n": 1},
                              timeout=600)
            r.raise_for_status()
            p.write_bytes(base64.b64decode(r.json()["data"][0]["b64_json"]))
        else:   # placeholder: a still of the stickman template, so the Ken Burns path can be tested offline
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, st.W, st.H)
            ctx = cairo.Context(surf)
            ctx.set_source_surface(background(st, it["chapter"]["kind"]))
            ctx.paint()
            TEMPLATES[sc["visual"]["template"]](ctx, st, sc["visual"], 3.0 + k, 6.0, 1.0 + k)
            surf.write_to_png(str(p))
        write_json_atomic(meta, {"key": key, "prompt": prompt})
        prog.step(note=p.name)


def _load_cover(path: Path, W: int, H: int, over: float = 1.18) -> cairo.ImageSurface:
    from PIL import Image
    img = Image.open(path).convert("RGBA")
    s = max(W * over / img.width, H * over / img.height)
    img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    return D.pil_to_surface(img)


def ken_burns(ctx, st, imgs, t, dur, seed):
    n = len(imgs)
    seg = dur / n
    xf = 0.45
    for k, surf in enumerate(imgs):
        a0, a1 = k * seg, (k + 1) * seg
        if t < a0 - xf or t > a1 + xf:
            continue
        alpha = 1.0 if k == 0 else D.clamp((t - a0 + xf / 2) / xf)
        local = D.clamp((t - a0 + xf) / (seg + 2 * xf))
        rnd = random.Random(seed * 100 + k)
        zin = rnd.random() < 0.6
        z = 1.0 + 0.10 * (local if zin else 1 - local)
        ang = rnd.uniform(0, 2 * math.pi)
        w, h = surf.get_width(), surf.get_height()
        maxdx, maxdy = (w * z - st.W) / 2, (h * z - st.H) / 2
        dx = math.cos(ang) * maxdx * 0.8 * (local - 0.5) * 2
        dy = math.sin(ang) * maxdy * 0.8 * (local - 0.5) * 2
        ctx.save()
        ctx.translate(st.W / 2 + dx, st.H / 2 + dy)
        ctx.scale(z, z)
        ctx.set_source_surface(surf, -w / 2, -h / 2)
        ctx.get_source().set_filter(cairo.FILTER_GOOD)
        ctx.paint_with_alpha(alpha)
        ctx.restore()
    g = cairo.LinearGradient(0, st.H * 0.55, 0, st.H)    # readability for captions / HUD
    g.add_color_stop_rgba(0, 0, 0, 0, 0)
    g.add_color_stop_rgba(1, 0, 0, 0, 0.45)
    ctx.set_source(g)
    ctx.paint()


# --------------------------------------------------------------------------- scene renderer (worker)
def render_scene(job: dict) -> tuple[str, int, bool]:
    item, cfg, out, keyfile, key, img_files = (job["item"], job["cfg"], Path(job["out"]),
                                               Path(job["keyfile"]), job["key"], job["imgs"])
    vc = cfg["video"]
    W, H, fps = vc["width"], vc["height"], vc["fps"]
    st = D.Style(cfg["style"], W, H)
    sc = item["scene"]
    v = sc["visual"]
    n = item["f1"] - item["f0"]
    dur = n / fps
    seed = (zlib.crc32(sc["id"].encode()) % 1000) / 37.0
    card = item["first_in_chapter"] and item["chapter"]["index"] > 1
    tpl_offset = CARD * 0.8 if card else 0.0
    imgs = [_load_cover(Path(p), W, H) for p in img_files] if img_files else None
    tpl = TEMPLATES[v["template"]]
    cap = sc.get("on_screen_text") if vc.get("show_captions", True) else None
    if cap and (v["template"] == "kinetic" or (v["template"] in TOP_LABEL_TEMPLATES and v.get("label"))):
        cap = None

    tmp = out.with_suffix(".part.mp4")
    threads = max(1, (os.cpu_count() or 2) // max(1, vc["workers"]))
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", vc["preset"], "-crf", str(vc["crf"]),
         "-pix_fmt", "yuv420p", "-threads", str(threads), "-g", str(fps * 2), "-movflags", "+faststart",
         "-f", "mp4", str(tmp)], stdin=subprocess.PIPE)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    bg = background(st, item["chapter"]["kind"])
    for i in range(n):
        t = i / fps
        ctx.set_source_surface(bg)
        ctx.paint()
        tt = t - tpl_offset
        fade = D.clamp((tt + 0.05) / 0.25) * D.clamp((dur - t) / 0.12)
        if imgs:
            ken_burns(ctx, st, imgs, t, dur, seed)
        else:
            particles(ctx, st, item["start"] + t, int(seed * 10))
        if tt > -0.05 and fade > 0:
            ctx.push_group()
            z = 0.965 + 0.035 * D.ease_out_cubic((tt + 0.05) / 0.35)
            ctx.translate(W / 2, H / 2)
            ctx.scale(z, z)
            ctx.translate(-W / 2, -H / 2)
            if not imgs:
                tpl(ctx, st, v, max(0.0, tt), dur - tpl_offset, seed)
            if cap:
                caption(ctx, st, cap, max(0.0, tt))
            ctx.pop_group_to_source()
            ctx.paint_with_alpha(fade)
        hud(ctx, st, item, item["f0"] + i, cfg["channel_name"])
        if card:
            chapter_card(ctx, st, item, t)
        surf.flush()
        proc.stdin.write(surf.get_data())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {sc['id']}")
    os.replace(tmp, out)
    write_json_atomic(keyfile, {"key": key, "frames": n})
    return sc["id"], n, False


# --------------------------------------------------------------------------- phase entry
def run_phase(script: dict, cfg: dict, paths) -> list[dict]:
    vc = cfg["video"]
    timeline = build_timeline(script, vc["fps"])
    st = D.Style(cfg["style"], vc["width"], vc["height"])
    mode = cfg["visual_mode"]
    if mode == "ai_images":
        generate_images(timeline, cfg, paths, st)
    clips = paths.visuals / "clips"
    clips.mkdir(exist_ok=True)
    jobs, cached_frames = [], 0
    for it in timeline:
        sc = it["scene"]
        imgs = [str(p) for p in _image_paths(paths, it, cfg)] if mode == "ai_images" else []
        img_keys = [read_json(Path(p).with_suffix(".json"))["key"] for p in imgs]
        key = sha(RENDER_VERSION, mode, sc["visual"], sc.get("on_screen_text"), it["f0"], it["f1"],
                  it["total_frames"], it["chapter"], it["first_in_chapter"], cfg["style"], vc, img_keys,
                  cfg["channel_name"])
        out, keyfile = clips / f"{sc['id']}.mp4", clips / f"{sc['id']}.key.json"
        it["clip"] = str(out)
        if out.exists() and keyfile.exists() and read_json(keyfile).get("key") == key:
            cached_frames += it["f1"] - it["f0"]
            continue
        jobs.append({"item": it, "cfg": cfg, "out": str(out), "keyfile": str(keyfile), "key": key, "imgs": imgs})
    total = timeline[-1]["f1"] if timeline else 0
    prog = Progress("visuals", total, "frames")
    prog.skip(cached_frames)
    if cached_frames:
        log.info(f"[visuals] {cached_frames}/{total} frames already rendered (cache)")
    if jobs:
        # longest scenes first so the pool stays busy
        jobs.sort(key=lambda j: j["item"]["f0"] - j["item"]["f1"])
        workers = max(1, int(vc["workers"]))
        if workers == 1:
            for j in jobs:
                sid, n, _ = render_scene(j)
                prog.step(n, sid)
        else:
            with mp.get_context("spawn").Pool(workers) as pool:
                for sid, n, _ in pool.imap_unordered(render_scene, jobs):
                    prog.step(n, sid)
    log.info(f"[visuals] done: {len(timeline)} clips, {total} frames")
    return timeline
