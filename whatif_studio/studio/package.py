"""PHASE 5 - YouTube package: .srt, titles, SEO description with real chapter timestamps, tags, thumbnail."""
from __future__ import annotations

import json
import math
import re

import cairo

from . import draw as D
from .tts import load_words
from .util import log, ts_srt, ts_yt, write_json_atomic
from .visuals import background


def _norm(s: str) -> str:
    return re.sub(r"[^\w]", "", s.lower())


def _align(narration: str, words: list[dict], speech: float) -> list[dict]:
    """Attach TTS word timings to the narration tokens (keeps punctuation for the subtitles)."""
    toks = narration.split()
    spoken = [t for t in toks if _norm(t)]
    if words and len(words) == len(spoken):
        it = iter(words)
        out = []
        for tok in toks:
            if _norm(tok):
                w = next(it)
                out.append({"w": tok, "start": w["start"], "end": w["end"]})
            elif out:
                out[-1]["w"] += " " + tok
        return out
    # fallback: spread tokens over the spoken span proportionally to their length
    a = words[0]["start"] if words else 0.0
    b = words[-1]["end"] if words else speech
    total = sum(len(t) + 1 for t in toks) or 1
    t, out = a, []
    for tok in toks:
        d = (b - a) * (len(tok) + 1) / total
        out.append({"w": tok, "start": t, "end": t + d})
        t += d
    return out


def build_srt(timeline, paths, max_chars=42, max_dur=3.2) -> str:
    cues = []
    for it in timeline:
        sc = it["scene"]
        words = _align(sc["narration"], load_words(paths, sc["id"]), sc.get("speech_seconds", 0))
        cur, c0 = [], None
        for w in words:
            text = " ".join(x["w"] for x in cur + [w])
            if cur and (len(text) > max_chars or w["end"] - c0 > max_dur):
                cues.append((it["start"] + c0, it["start"] + cur[-1]["end"], " ".join(x["w"] for x in cur)))
                cur, c0 = [], None
            if c0 is None:
                c0 = w["start"]
            cur.append(w)
            if re.search(r"[.!?]$", w["w"]):
                cues.append((it["start"] + c0, it["start"] + w["end"], " ".join(x["w"] for x in cur)))
                cur, c0 = [], None
        if cur:
            cues.append((it["start"] + c0, it["start"] + cur[-1]["end"], " ".join(x["w"] for x in cur)))
    lines = []
    for i, (a, b, s) in enumerate(cues, 1):
        b = max(b, a + 0.6)
        if i < len(cues):
            b = min(b, cues[i][0] - 0.02)
        lines.append(f"{i}\n{ts_srt(a)} --> {ts_srt(b)}\n{s}\n")
    return "\n".join(lines)


def chapters(timeline) -> list[tuple[float, str]]:
    out = []
    for it in timeline:
        if it["first_in_chapter"]:
            out.append((0.0 if not out else it["start"], it["chapter"]["title"]))
    return out


def thumbnail(script, cfg, path):
    W, H = 1280, 720
    st = D.Style(cfg["style"], W, H)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    ctx = cairo.Context(surf)
    ctx.set_source_surface(background(st, "hook"))
    ctx.paint()
    # burst of rays behind the figure
    cx, cy = W * 0.30, H * 0.52
    ctx.save()
    for i in range(18):
        a0 = i * 2 * math.pi / 18
        D.rgb(ctx, st.accent, 0.10 if i % 2 else 0.04)
        ctx.move_to(cx, cy)
        ctx.arc(cx, cy, W, a0, a0 + math.pi / 18)
        ctx.close_path()
        ctx.fill()
    ctx.restore()
    expr = script.get("thumbnail_expression") or "shock"
    pose = "shock" if expr in ("shock", "worried") else ("cheer" if expr == "happy" else "point")
    D.stick_figure(ctx, st, W * 0.30, H * 1.02, 2.15, pose, expr, t=0.4, seed=1.0)
    prop = script.get("thumbnail_prop") or "clock"
    D.icon(ctx, st, prop, W * 0.12, H * 0.22, 190 * st.S * 1.5, 0.3)
    words = (script.get("thumbnail_text") or script.get("topic", "")).upper().split()[:4]
    txt = " ".join(words)
    D.text(ctx, st, txt, W * 0.73, H * 0.47, 230, st.accent, max_w=1000, stroke=16, rot=-0.04)
    surf.write_to_png(str(path))


def run_phase(script: dict, timeline: list[dict], cfg: dict, paths) -> dict:
    out = paths.output
    srt = build_srt(timeline, paths)
    (out / "subtitles.srt").write_text(srt, encoding="utf-8")
    chs = chapters(timeline)
    ch_lines = "\n".join(f"{ts_yt(t)} {title}" for t, title in chs)
    titles = (script.get("title_variants") or [script.get("topic", "")])[:3]
    tags = list(dict.fromkeys(script.get("tags") or []))[:15]
    music_credit = ("Music: original score generated for this channel." if not cfg["music"].get("file")
                    else "Music: see license of the track used.")
    desc = (f"{script.get('description_seo', '').strip()}\n\n"
            f"CHAPTERS\n{ch_lines}\n\n"
            f"{music_credit}\n"
            f"Which part surprised you most? Tell us in the comments.\n\n"
            + " ".join("#" + re.sub(r"\W", "", t.title()) for t in tags[:3]))
    meta = {"titles": titles, "description": desc, "tags": tags,
            "chapters": [{"start": round(t, 2), "timestamp": ts_yt(t), "title": title} for t, title in chs],
            "language": cfg["language"]}
    write_json_atomic(out / "youtube.json", meta)
    md = ["# YouTube package", "", "## Title options", *[f"{i}. {t}" for i, t in enumerate(titles, 1)], "",
          "## Description", "```", desc, "```", "", "## Tags (15)", ", ".join(tags), "",
          "## Files", "- video.mp4", "- subtitles.srt", "- thumbnail.png"]
    (out / "youtube.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    thumbnail(script, cfg, out / "thumbnail.png")
    if len(chs) < 3:
        log.info("[package] note: YouTube needs >= 3 chapters (each >= 10 s) to show chapter markers")
    log.info(f"[package] done: subtitles.srt ({srt.count('-->')} cues), youtube.md, thumbnail.png")
    return meta
