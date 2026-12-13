"""PHASE 1 - script generation with the Anthropic API (outline -> chapters -> review)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .util import Progress, log, read_json, write_json_atomic

TEMPLATES = ["hero", "counter", "clock", "kinetic", "compare", "chain", "crowd",
             "planet", "bars", "timeline", "question", "checklist"]
POSES = ["stand", "wave", "point", "think", "shock", "run", "cheer", "sad", "frozen", "sit"]
EXPRESSIONS = ["neutral", "happy", "shock", "worried", "sad", "evil", "smirk", "determined"]
PROPS = ["none", "clock", "globe", "bolt", "coin", "heart", "skull", "question", "lightbulb",
         "bomb", "rocket", "star", "hourglass", "money", "brain", "sun"]
SFX = ["none", "whoosh", "pop", "tick", "boom", "riser", "ding", "freeze", "glitch"]
CHAPTER_KINDS = ["hook", "rules", "escalation", "physics", "society", "dark", "cosmic", "finale"]

LANG_NAME = {"en": "English", "it": "Italian"}


# --------------------------------------------------------------------------- schemas
def _nullable(t, enum=None):
    inner = {"type": t}
    if enum:
        inner["enum"] = enum
    return {"anyOf": [inner, {"type": "null"}]}


VISUAL_SCHEMA = {
    "type": "object",
    "properties": {
        "template": {"type": "string", "enum": TEMPLATES},
        "pose": _nullable("string", POSES),
        "expression": _nullable("string", EXPRESSIONS),
        "prop": _nullable("string", PROPS),
        "label": _nullable("string"),
        "text": _nullable("string"),
        "number_from": _nullable("number"),
        "number_to": _nullable("number"),
        "prefix": _nullable("string"),
        "suffix": _nullable("string"),
        "mode": _nullable("string", ["frozen", "running", "fast"]),
        "left_label": _nullable("string"),
        "right_label": _nullable("string"),
        "left_pose": _nullable("string", POSES),
        "right_pose": _nullable("string", POSES),
        "left_expression": _nullable("string", EXPRESSIONS),
        "right_expression": _nullable("string", EXPRESSIONS),
        "steps": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]},
        "items": {"anyOf": [{"type": "array", "items": {
            "type": "object",
            "properties": {"label": {"type": "string"}, "value": _nullable("number"), "ok": _nullable("boolean")},
            "required": ["label", "value", "ok"], "additionalProperties": False}}, {"type": "null"}]},
        "marks": {"anyOf": [{"type": "array", "items": {"type": "string"}}, {"type": "null"}]},
        "active": _nullable("integer"),
        "effect": _nullable("string", ["spin", "freeze", "crack", "glow"]),
        "count": _nullable("integer"),
    },
    "required": ["template", "pose", "expression", "prop", "label", "text", "number_from", "number_to",
                 "prefix", "suffix", "mode", "left_label", "right_label", "left_pose", "right_pose",
                 "left_expression", "right_expression", "steps", "items", "marks", "active", "effect", "count"],
    "additionalProperties": False,
}

SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "narration": {"type": "string"},
        "visual_description": {"type": "string"},
        "on_screen_text": _nullable("string"),
        "visual": VISUAL_SCHEMA,
        "sfx": {"type": "string", "enum": SFX},
    },
    "required": ["narration", "visual_description", "on_screen_text", "visual", "sfx"],
    "additionalProperties": False,
}

CHAPTER_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "scenes": {"type": "array", "items": SCENE_SCHEMA},
    },
    "required": ["title", "scenes"],
    "additionalProperties": False,
}

OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "title_variants": {"type": "array", "items": {"type": "string"}},
        "description_seo": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "thumbnail_text": {"type": "string"},
        "thumbnail_expression": {"type": "string", "enum": EXPRESSIONS},
        "thumbnail_prop": {"type": "string", "enum": PROPS},
        "chapters": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "kind": {"type": "string", "enum": CHAPTER_KINDS},
                "target_words": {"type": "integer"},
                "beats": {"type": "array", "items": {"type": "string"}},
                "open_loop": {"type": "string"},
            },
            "required": ["title", "kind", "target_words", "beats", "open_loop"],
            "additionalProperties": False}},
    },
    "required": ["title_variants", "description_seo", "tags", "thumbnail_text",
                 "thumbnail_expression", "thumbnail_prop", "chapters"],
    "additionalProperties": False,
}

# --------------------------------------------------------------------------- prompts
SYSTEM = """You write scripts for a faceless YouTube channel called "{channel}" that makes long
"What if...?" explainer videos animated with simple stick figures. The tone is curious, punchy and
a little dramatic, like a friend who knows a lot of science. Narration language: {lang}.

Hard rules:
- Science must be real. Only use established physics, biology, chemistry, astronomy and economics.
  Name the real concept (e.g. "inertia", "Brownian motion", "the second law of thermodynamics").
  Never invent studies, quotes, statistics or numbers. When something is a rough estimate say so.
- Write for the ear: short sentences (mostly under 16 words), contractions, concrete images,
  direct "you". No lists read aloud, no parentheses, no abbreviations the voice could misread,
  write numbers as a voice would say them when that is clearer.
- Never repeat the same fact, joke or phrasing twice in the video.
- The channel is original: never mention other YouTube channels or shows.
"""

STRUCTURE_LONG = """Use exactly these 8 chapters, in this order, with escalating stakes:
1 hook - 0:00-0:45. The precise instant you get the power, then a suspense question. Under 120 words.
2 rules - what you can and cannot do, grounded in physics.
3 escalation - first second -> first hour -> first day -> first week -> first year.
4 physics - real physical and biological consequences.
5 society - impact on society, economy and governments.
6 dark - the dark side: what goes wrong.
7 cosmic - cosmic scale: the planet and the universe.
8 finale - a twist ending plus a question for the comments.
Chapters 2-8 each last 3-5 minutes. Every chapter except the finale ends with an open loop
that pulls the viewer into the next one (e.g. "but the real problem starts on day three...")."""

STRUCTURE_SHORT = """This is a SHORT version. Use {n} chapters that compress the same arc:
hook (the instant you get the power + a suspense question) -> rules / escalation in time ->
consequences and the dark side -> cosmic scale and a twist finale with a question for the comments.
Choose the chapter "kind" values from: hook, rules, escalation, physics, society, dark, cosmic, finale.
Every chapter except the last ends with an open loop into the next one."""

VISUAL_GUIDE = """Each scene is one beat of narration: 1-3 sentences, 12-40 words (about 5-15 seconds).
Every scene needs a `visual` that our code animates. Pick the template that best SHOWS the line:
- hero: one stick figure. pose in {poses}; expression in {expressions}; prop in {props}; label = optional short caption under the figure.
- counter: big animated number from number_from to number_to; prefix/suffix (e.g. "$", " km/h"); label explains it.
- clock: a clock. mode frozen|running|fast; text = digital readout like "00:00:01" or "DAY 3"; label.
- kinetic: bold kinetic typography; text = max 6 words.
- compare: two figures side by side; left_label/right_label, left_pose/right_pose, left_expression/right_expression; text = optional verdict.
- chain: cause -> effect arrows; steps = 2-4 labels of max 3 words.
- crowd: many figures (society); count 6-40; pose = pose of the highlighted figure; mode frozen|running; label.
- planet: Earth; effect spin|freeze|crack|glow; label.
- bars: bar chart; items = 2-5 {{label, value}}; label = chart title; suffix = unit.
- timeline: marks = 3-6 short time labels; active = index (0-based) of the current one; label.
- question: big question mark + thinking figure; text = the question (max 8 words).
- checklist: items = 2-4 {{label, ok}} (ok true = allowed, false = not allowed); label = title.
Set every unused visual field to null. Vary templates: never use the same template 3 times in a row.
on_screen_text: 0-5 punchy words shown as a caption, or null. Use it in about half the scenes.
visual_description: one sentence describing the image, used for AI image generation (no text in the image).
sfx: one of {sfx}; use "none" most of the time, sound effects only on strong beats.
All on-screen words (labels, text, steps, marks) are in {lang} and SHORT (max 4 words each, uppercase is fine)."""


def _client():
    import anthropic
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        raise SystemExit(
            "No Anthropic credentials. Put ANTHROPIC_API_KEY=... in .env (see README), "
            "or set script.provider: file to use a hand-written script.json.")
    return anthropic.Anthropic()


def _call(client, cfg: dict, system: str, prompt: str, schema: dict, what: str) -> dict:
    sc = cfg["script"]
    log.info(f"[script] calling {sc['model']} for {what} ...")
    with client.beta.messages.stream(
        model=sc["model"],
        max_tokens=64000,
        system=system,
        thinking={"type": "adaptive"},
        output_config={"effort": sc["effort"], "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",   # if the model declines, the API re-runs the request on a fallback model
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"model refused while writing {what}: {getattr(msg, 'stop_details', None)}")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError(f"output for {what} hit max_tokens; lower target_minutes or split chapters")
    text = next(b.text for b in msg.content if b.type == "text")
    return json.loads(text)


def _n_chapters(minutes: float) -> int:
    return 8 if minutes >= 24 else min(8, max(4, round(minutes / 2.5)))


# --------------------------------------------------------------------------- normalisation
def _clean_visual(v: dict | None, fallback_text: str = "") -> dict:
    v = dict(v or {})
    t = v.get("template") if v.get("template") in TEMPLATES else "hero"
    v["template"] = t
    for k, allowed, d in (("pose", POSES, "stand"), ("expression", EXPRESSIONS, "neutral"), ("prop", PROPS, "none"),
                          ("left_pose", POSES, "stand"), ("right_pose", POSES, "stand"),
                          ("left_expression", EXPRESSIONS, "neutral"), ("right_expression", EXPRESSIONS, "neutral")):
        if v.get(k) not in allowed:
            v[k] = d
    if t == "kinetic" and not v.get("text"):
        v["text"] = fallback_text or "?"
    if t == "chain" and not v.get("steps"):
        v.update(template="kinetic", text=fallback_text or "...")
    if t in ("bars", "checklist") and not v.get("items"):
        v.update(template="hero")
    if t == "timeline" and not v.get("marks"):
        v["marks"] = ["1 SEC", "1 HOUR", "1 DAY", "1 WEEK", "1 YEAR"]
    return v


def finalize_script(data: dict, cfg: dict) -> dict:
    """Assign ids, estimate durations, sanitise visuals. Idempotent."""
    wpm = cfg["script"]["words_per_minute"]
    data.setdefault("topic", cfg["topic"])
    data.setdefault("language", cfg["language"])
    data["channel"] = cfg["channel_name"]
    total_words = 0
    for ci, ch in enumerate(data["chapters"], 1):
        ch["index"] = ci
        ch.setdefault("kind", "hook" if ci == 1 else "escalation")
        for si, sc in enumerate(ch["scenes"], 1):
            sc["id"] = f"c{ci:02d}_s{si:03d}"
            words = len(sc["narration"].split())
            total_words += words
            sc["est_seconds"] = round(words / wpm * 60, 2)
            sc["sfx"] = sc.get("sfx") if sc.get("sfx") in SFX else "none"
            sc["visual"] = _clean_visual(sc.get("visual"), sc.get("on_screen_text") or "")
            sc.setdefault("on_screen_text", None)
            sc.setdefault("visual_description", "")
    data["total_words"] = total_words
    data["est_minutes"] = round(total_words / wpm, 2)
    return data


# --------------------------------------------------------------------------- phase entry
def run_phase(cfg: dict, paths) -> dict:
    out = paths.script_json
    if out.exists():
        log.info(f"[script] cached: {out}")
        return read_json(out)

    if cfg["script"]["provider"] == "file":
        src = Path(cfg["script"]["file"] or "")
        if not src.exists():
            raise SystemExit(f"script.provider is 'file' but {src} does not exist")
        data = finalize_script(read_json(src), cfg)
        write_json_atomic(out, data)
        log.info(f"[script] loaded hand-written script {src.name}: {data['total_words']} words, "
                 f"~{data['est_minutes']} min")
        return data

    client = _client()
    lang = LANG_NAME[cfg["language"]]
    minutes = cfg["target_minutes"]
    wpm = cfg["script"]["words_per_minute"]
    words = int(minutes * wpm)
    n = _n_chapters(minutes)
    system = SYSTEM.format(channel=cfg["channel_name"], lang=lang)
    d = paths.script

    # ---- outline
    outline_p = d / "outline.json"
    if outline_p.exists():
        outline = read_json(outline_p)
    else:
        structure = STRUCTURE_LONG if n == 8 and minutes >= 24 else STRUCTURE_SHORT.format(n=n)
        prompt = f"""Topic: "{cfg['topic']}"
Target length: {minutes} minutes of narration = about {words} words at {wpm} words per minute.

{structure}

Return the outline: for each chapter a title (max 5 words, {lang}), its kind, target_words (they must
sum to about {words}), 4-10 concrete beats (specific facts, numbers, scenarios - real science only),
and the open_loop sentence that ends it.
Also return YouTube packaging in {lang}: exactly 3 title_variants (curiosity-driven, under 70
characters, each a different angle), description_seo (2 short paragraphs, keywords early, no
timestamps - we add them later), exactly 15 tags, thumbnail_text (MAX 4 words, huge-impact),
thumbnail_expression and thumbnail_prop for the stick figure on the thumbnail."""
        outline = _call(client, cfg, system, prompt, OUTLINE_SCHEMA, "outline")
        write_json_atomic(outline_p, outline)
    chapters_plan = outline["chapters"]
    log.info(f"[script] outline: {len(chapters_plan)} chapters, "
             f"{sum(c['target_words'] for c in chapters_plan)} target words")

    visual_guide = VISUAL_GUIDE.format(poses=", ".join(POSES), expressions=", ".join(EXPRESSIONS),
                                       props=", ".join(PROPS), sfx=", ".join(SFX), lang=lang)
    prog = Progress("script", len(chapters_plan) * (2 if cfg["script"]["review_pass"] else 1), "calls")
    chapters = []
    for i, plan in enumerate(chapters_plan, 1):
        draft_p, final_p = d / f"chapter_{i:02d}.draft.json", d / f"chapter_{i:02d}.json"
        prev_tail = chapters[-1]["scenes"][-1]["narration"] if chapters else "(this is the first chapter)"
        if draft_p.exists():
            draft = read_json(draft_p)
            prog.skip()
        else:
            prompt = f"""Video topic: "{cfg['topic']}". Full outline (for context, do not repeat other chapters' facts):
{json.dumps([{k: c[k] for k in ('title', 'kind', 'beats')} for c in chapters_plan], ensure_ascii=False)}

Write chapter {i} of {len(chapters_plan)}: "{plan['title']}" (kind: {plan['kind']}).
Beats to cover: {json.dumps(plan['beats'], ensure_ascii=False)}
Length: about {plan['target_words']} words of narration in total across the scenes.
The previous chapter ended with: "{prev_tail}"
{"End the chapter with this open loop (rephrase freely): " + plan['open_loop'] if i < len(chapters_plan) else "End with the twist and a direct question that invites viewers to answer in the comments."}

{visual_guide}"""
            draft = _call(client, cfg, system, prompt, CHAPTER_SCHEMA, f"chapter {i} draft")
            write_json_atomic(draft_p, draft)
            prog.step(note=f"chapter {i} draft")
        if not cfg["script"]["review_pass"]:
            final = draft
        elif final_p.exists():
            final = read_json(final_p)
            prog.skip()
        else:
            prompt = f"""You are the script editor. Revise this chapter of a "{cfg['topic']}" video.
Fix: pacing (alternate short punchy lines with slightly longer ones, no flat stretches), repetitions
(also against the earlier chapters below), sentences that are too long for a voice (split them),
anything that is not solid science (correct or remove it), weak visuals (make them SHOW the line,
vary templates). Keep length within 10% of {plan['target_words']} words and keep the open loop.
Earlier chapters' narration (do not repeat it):
{" ".join(s['narration'] for c in chapters for s in c['scenes'])[-6000:] or "(none)"}

Chapter to revise:
{json.dumps(draft, ensure_ascii=False)}

{visual_guide}
Return the full revised chapter."""
            final = _call(client, cfg, system, prompt, CHAPTER_SCHEMA, f"chapter {i} review")
            write_json_atomic(final_p, final)
            prog.step(note=f"chapter {i} reviewed")
        final["kind"] = plan["kind"]
        final["open_loop"] = plan["open_loop"]
        chapters.append(final)

    data = {k: outline[k] for k in ("title_variants", "description_seo", "tags", "thumbnail_text",
                                    "thumbnail_expression", "thumbnail_prop")}
    data["chapters"] = chapters
    data = finalize_script(data, cfg)
    write_json_atomic(out, data)
    log.info(f"[script] done: {data['total_words']} words, ~{data['est_minutes']} min estimated")
    return data

