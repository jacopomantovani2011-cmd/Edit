"""PHASE 2 - text to speech scene by scene, loudness normalisation, real durations."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
from pathlib import Path

import numpy as np

from .util import Progress, log, read_json, run, sha, write_json_atomic

SR = 48000


# --------------------------------------------------------------------------- providers
async def _edge(text: str, vcfg: dict, mp3: Path) -> list[dict]:
    import edge_tts
    import edge_tts.network as net
    ca = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if ca and not getattr(net, "_studio_ca", False):   # corporate / sandbox proxies
        net.SSL_CTX.load_verify_locations(ca)
        net._studio_ca = True
    com = edge_tts.Communicate(text, vcfg["edge_voice"], rate=vcfg.get("edge_rate", "+0%"),
                               proxy=os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"),
                               boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                s = ch["offset"] / 1e7
                words.append({"w": ch["text"], "start": s, "end": s + ch["duration"] / 1e7})
    return words


def _elevenlabs(text: str, vcfg: dict, mp3: Path) -> list[dict]:
    import requests
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise SystemExit("voice.provider is elevenlabs but ELEVENLABS_API_KEY is missing in .env")
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{vcfg['elevenlabs_voice_id']}/with-timestamps",
        headers={"xi-api-key": key, "Content-Type": "application/json"},
        json={"text": text, "model_id": vcfg["elevenlabs_model"]}, timeout=300)
    r.raise_for_status()
    data = r.json()
    mp3.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data.get("alignment") or {}
    chars, st, en = al.get("characters", []), al.get("character_start_times_seconds", []), \
        al.get("character_end_times_seconds", [])
    words, cur, cs = [], "", None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur:
                words.append({"w": cur, "start": cs, "end": prev_e})
            cur, cs = "", None
        else:
            cur += c
            cs = s if cs is None else cs
            prev_e = e
    if cur:
        words.append({"w": cur, "start": cs, "end": prev_e})
    return words


def _openai(text: str, vcfg: dict, mp3: Path) -> list[dict]:
    import requests
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("voice.provider is openai but OPENAI_API_KEY is missing in .env")
    r = requests.post("https://api.openai.com/v1/audio/speech",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": vcfg["openai_model"], "voice": vcfg["openai_voice"],
                            "input": text, "response_format": "mp3"}, timeout=300)
    r.raise_for_status()
    mp3.write_bytes(r.content)
    return []  # no timings: estimated after decoding


# --------------------------------------------------------------------------- audio helpers
def decode(path: Path, sr: int = SR) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> None:
    from scipy.io import wavfile
    y = np.clip(x, -1, 1)
    wavfile.write(str(path), sr, (y * 32767).astype(np.int16))


def normalize_lufs(x: np.ndarray, target: float, sr: int = SR) -> np.ndarray:
    import pyloudnorm as pyln
    if len(x) < sr * 0.5:  # pyloudnorm needs >= 400 ms
        x_pad = np.concatenate([x, np.zeros(int(sr * 0.5))])
    else:
        x_pad = x
    meter = pyln.Meter(sr)
    loud = meter.integrated_loudness(x_pad.astype(np.float64))
    if not np.isfinite(loud):
        return x
    y = x * (10 ** ((target - loud) / 20))
    # gentle soft-knee limiter above -1.5 dBFS so peaks never clip
    th = 10 ** (-1.5 / 20)
    over = np.abs(y) > th
    y[over] = np.sign(y[over]) * (th + (1 - th) * np.tanh((np.abs(y[over]) - th) / (1 - th)))
    return y.astype(np.float32)


def trim_silence(x: np.ndarray, sr: int = SR, thresh_db: float = -45) -> tuple[np.ndarray, float]:
    """Trim leading/trailing silence, keeping 50 ms of head room. Returns (audio, seconds cut at start)."""
    win = int(sr * 0.01)
    n = len(x) // win
    if n == 0:
        return x, 0.0
    rms = np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    loud = np.where(20 * np.log10(rms) > thresh_db)[0]
    if len(loud) == 0:
        return x, 0.0
    a = max(0, loud[0] * win - int(0.05 * sr))
    b = min(len(x), (loud[-1] + 1) * win + int(0.12 * sr))
    return x[a:b], a / sr


def estimate_words(text: str, dur: float) -> list[dict]:
    toks = text.split()
    total = sum(len(t) + 1 for t in toks) or 1
    t, out = 0.0, []
    for tok in toks:
        d = dur * (len(tok) + 1) / total
        out.append({"w": tok, "start": t, "end": t + d * 0.9})
        t += d
    return out


# --------------------------------------------------------------------------- phase entry
def _scene_list(script: dict):
    for ch in script["chapters"]:
        for sc in ch["scenes"]:
            yield ch, sc


async def _synth_one(sc: dict, cfg: dict, paths, sem: asyncio.Semaphore) -> dict:
    vcfg = cfg["voice"]
    key = sha(sc["narration"], vcfg["provider"], vcfg.get("edge_voice"), vcfg.get("edge_rate"),
              vcfg.get("elevenlabs_voice_id"), vcfg.get("openai_voice"), vcfg["clip_lufs"], vcfg["scene_gap"])
    wav, meta_p, mp3 = (paths.audio / f"{sc['id']}.wav", paths.audio / f"{sc['id']}.json",
                        paths.audio / f"{sc['id']}.raw.mp3")
    if wav.exists() and meta_p.exists() and read_json(meta_p).get("key") == key:
        return {**read_json(meta_p), "cached": True}
    async with sem:
        for attempt in range(4):
            try:
                if vcfg["provider"] == "edge":
                    words = await _edge(sc["narration"], vcfg, mp3)
                elif vcfg["provider"] == "elevenlabs":
                    words = await asyncio.to_thread(_elevenlabs, sc["narration"], vcfg, mp3)
                elif vcfg["provider"] == "openai":
                    words = await asyncio.to_thread(_openai, sc["narration"], vcfg, mp3)
                else:
                    raise SystemExit(f"unknown voice provider {vcfg['provider']}")
                if mp3.stat().st_size == 0:
                    raise RuntimeError("empty audio")
                break
            except SystemExit:
                raise
            except Exception as e:  # network hiccups: retry with backoff
                if attempt == 3:
                    raise
                log.info(f"[voice] {sc['id']} failed ({e!r}), retrying")
                await asyncio.sleep(2 * (attempt + 1))
    x = decode(mp3)
    x, cut = trim_silence(x)
    if not words:
        words = estimate_words(sc["narration"], len(x) / SR)
    else:
        words = [{**w, "start": max(0.0, w["start"] - cut), "end": max(0.0, w["end"] - cut)} for w in words]
    x = normalize_lufs(x, vcfg["clip_lufs"])
    speech = len(x) / SR
    x = np.concatenate([x, np.zeros(int(round(vcfg["scene_gap"] * SR)), np.float32)])
    write_wav(wav, x)
    mp3.unlink(missing_ok=True)
    meta = {"key": key, "speech_seconds": round(speech, 3), "seconds": len(x) / SR,
            "samples": len(x), "words": words}
    write_json_atomic(meta_p, meta)
    return meta


async def _run_all(script: dict, cfg: dict, paths) -> None:
    scenes = [sc for _, sc in _scene_list(script)]
    prog = Progress("voice", sum(len(s["narration"].split()) for s in scenes), "words")
    sem = asyncio.Semaphore(4 if cfg["voice"]["provider"] == "edge" else 2)

    async def one(sc):
        meta = await _synth_one(sc, cfg, paths, sem)
        n = len(sc["narration"].split())
        if meta.get("cached"):
            prog.skip(n)
        else:
            prog.step(n, sc["id"])
        sc["audio_file"] = f"audio/{sc['id']}.wav"
        sc["audio_seconds"] = round(meta["seconds"], 4)
        sc["audio_samples"] = meta["samples"]
        sc["speech_seconds"] = meta["speech_seconds"]

    await asyncio.gather(*(one(sc) for sc in scenes))


def run_phase(script: dict, cfg: dict, paths) -> dict:
    asyncio.run(_run_all(script, cfg, paths))
    total = sum(sc["audio_seconds"] for _, sc in _scene_list(script))
    script["audio_total_seconds"] = round(total, 3)
    write_json_atomic(paths.script_json, script)
    words = sum(len(sc["narration"].split()) for _, sc in _scene_list(script))
    speech = sum(sc["speech_seconds"] for _, sc in _scene_list(script))
    wpm = words / max(speech, 1) * 60
    script["measured_wpm"] = round(wpm, 1)
    write_json_atomic(paths.script_json, script)
    log.info(f"[voice] done: {total / 60:.2f} min of narration (real, measured), voice speed {wpm:.0f} wpm")
    target = cfg["script"]["words_per_minute"]
    if abs(wpm - target) / target > 0.08:
        log.info(f"[voice] note: the voice speaks at {wpm:.0f} wpm, the script was sized for {target}. "
                 f"Set script.words_per_minute: {wpm:.0f} (or change voice.edge_rate) to hit target_minutes.")
    return script


def load_words(paths, scene_id: str) -> list[dict]:
    return json.loads((paths.audio / f"{scene_id}.json").read_text())["words"]
