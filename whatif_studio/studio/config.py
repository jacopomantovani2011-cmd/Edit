"""Config loading, defaults, project paths and .env handling."""
from __future__ import annotations

import copy
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

DEFAULTS: dict = {
    "topic": "What if you could stop time?",
    "language": "en",
    "target_minutes": 35,
    "channel_name": "THE MAYBE MACHINE",
    "project_dir": None,            # default: projects/<slug-of-topic>-<minutes>m
    "script": {
        "provider": "anthropic",    # anthropic | file
        "file": None,               # used when provider == file (hand-written script.json)
        "model": "claude-opus-5-5",
        "effort": "high",
        "review_pass": True,
        "words_per_minute": 150,
    },
    "voice": {
        "provider": "edge",         # edge | elevenlabs | openai
        "edge_voice": None,         # default chosen by language
        "edge_rate": "-10%",
        "elevenlabs_voice_id": "JBFqnCBsd6RMkjVDRZzb",
        "elevenlabs_model": "eleven_multilingual_v2",
        "openai_voice": "onyx",
        "openai_model": "gpt-4o-mini-tts",
        "clip_lufs": -14.0,
        "scene_gap": 0.30,          # seconds of silence after each scene
    },
    "visual_mode": "stickman",      # stickman | ai_images
    "ai_images": {
        "provider": "openai",       # openai | placeholder (offline test)
        "model": "gpt-image-1",
        "seconds_per_image": 8,
        "style": "flat vector illustration, bold shapes, clean outlines, deep navy and indigo background, yellow and coral accents, no text",
    },
    "video": {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "crf": 20,
        "preset": "veryfast",
        "workers": max(1, (os.cpu_count() or 2) // 2),
        "show_captions": True,       # short on-screen text from the script
    },
    "music": {
        "file": None,               # your own royalty-free track; None = built-in generated bed
        "level_db": -25.0,          # music loudness before ducking (LUFS)
        "duck_db": 8.0,             # extra reduction while the voice talks
    },
    "loudness_lufs": -14.0,
    "style": {
        "bg_top": "#141A3A",
        "bg_bottom": "#2A1B4D",
        "accent": "#FFD23F",
        "accent2": "#FF5D73",
        "accent3": "#3DDC97",
        "ink": "#F7F7FB",
        "shadow": "#0B0E22",
        "ice": "#8FE3FF",
    },
}

EDGE_VOICES = {
    "en": "en-US-AndrewMultilingualNeural",
    "it": "it-IT-DiegoNeural",
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def slugify(text: str, maxlen: int = 48) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text[:maxlen].strip("-") or "video"


def load_env(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


@dataclass
class Paths:
    root: Path

    @property
    def script(self) -> Path: return self.root / "script"
    @property
    def audio(self) -> Path: return self.root / "audio"
    @property
    def visuals(self) -> Path: return self.root / "visuals"
    @property
    def output(self) -> Path: return self.root / "output"
    @property
    def script_json(self) -> Path: return self.script / "script.json"

    def make(self) -> None:
        for p in (self.script, self.audio, self.visuals, self.output):
            p.mkdir(parents=True, exist_ok=True)


def load_config(path: str | Path) -> tuple[dict, Paths]:
    path = Path(path).resolve()
    user = yaml.safe_load(path.read_text()) or {}
    cfg = deep_merge(DEFAULTS, user)
    # accept the short forms from the brief: `voice: edge`, `voice: elevenlabs` ...
    if isinstance(user.get("voice"), str):
        cfg["voice"] = deep_merge(DEFAULTS["voice"], {"provider": user["voice"]})
    if cfg["language"] not in ("en", "it"):
        raise SystemExit(f"language must be 'en' or 'it', got {cfg['language']!r}")
    if not cfg["voice"].get("edge_voice"):
        cfg["voice"]["edge_voice"] = EDGE_VOICES[cfg["language"]]
    load_env(path.parent / ".env")
    load_env(ROOT / ".env")
    if cfg["project_dir"]:
        proj = Path(cfg["project_dir"])
        if not proj.is_absolute():
            proj = path.parent / proj
    else:
        proj = ROOT / "projects" / f"{slugify(cfg['topic'])}-{cfg['target_minutes']}m"
    if cfg["script"].get("file"):
        f = Path(cfg["script"]["file"])
        cfg["script"]["file"] = str(f if f.is_absolute() else (path.parent / f).resolve())
    paths = Paths(proj.resolve())
    paths.make()
    return cfg, paths
