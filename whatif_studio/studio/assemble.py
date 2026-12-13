"""PHASE 4 - montage: clips + voice + ducked music + sfx -> 1080p H.264/AAC at -14 LUFS."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np

from . import sound
from .tts import SR
from .util import ffprobe_duration, log, read_json, run, sha, write_json_atomic


def _build_voice_and_sfx(timeline, paths) -> tuple[Path, Path, int]:
    from scipy.io import wavfile
    total = sum(it["scene"]["audio_samples"] for it in timeline)
    voice_raw, sfx_raw = paths.output / "voice.s16", paths.output / "sfx.s16"
    with open(voice_raw, "wb") as f:
        for it in timeline:
            sr, x = wavfile.read(str(paths.root / it["scene"]["audio_file"]))
            assert sr == SR
            f.write(x.astype("<i2").tobytes())
    sfx_mm = np.memmap(sfx_raw, dtype="<i2", mode="w+", shape=(total,))
    pos = 0
    for k, it in enumerate(timeline):
        name = it["scene"].get("sfx") or "none"
        if it["first_in_chapter"] and it["chapter"]["index"] > 1 and name == "none":
            name = "whoosh"           # chapter card transition
        if name != "none":
            fx = sound.sfx(name, seed=k)
            if name == "riser":       # risers end on the cut
                start = max(0, pos - len(fx) + int(0.1 * SR))
            else:
                start = pos
            end = min(total, start + len(fx))
            seg = sfx_mm[start:end].astype(np.float32) / 32767 + fx[: end - start] * 0.55
            sfx_mm[start:end] = (np.clip(seg, -1, 1) * 32767).astype("<i2")
        pos += it["scene"]["audio_samples"]
    sfx_mm.flush()
    del sfx_mm
    return voice_raw, sfx_raw, total


def _music_file(cfg, paths) -> Path:
    mc = cfg["music"]
    if mc.get("file"):
        p = Path(mc["file"])
        if not p.exists():
            raise SystemExit(f"music.file not found: {p}")
        src = p
    else:
        src = paths.output / "music_loop_raw.wav"
        if not src.exists():
            log.info("[montage] generating original background music loop ...")
            loop = sound.music_loop()
            from scipy.io import wavfile
            wavfile.write(str(src), SR, (loop.T * 32767).astype(np.int16))
    # normalise the bed to the requested level (default -25 LUFS)
    out = paths.output / f"music_bed_{abs(mc['level_db']):.0f}lufs.wav"
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        r = run(["ffmpeg", "-v", "error", "-i", str(src), "-t", "600", "-ac", "2", "-ar", str(SR),
                 "-f", "f32le", "-"], text=False)
        x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2).T
        import pyloudnorm as pyln
        loud = pyln.Meter(SR).integrated_loudness(x.T.astype(np.float64))
        x = x * 10 ** ((mc["level_db"] - loud) / 20)
        from scipy.io import wavfile
        wavfile.write(str(out), SR, (np.clip(x.T, -1, 1) * 32767).astype(np.int16))
    return out


def run_phase(script: dict, timeline: list[dict], cfg: dict, paths) -> Path:
    vc = cfg["video"]
    final = paths.output / "video.mp4"
    keyfile = paths.output / "video.key.json"
    clip_keys = [read_json(Path(it["clip"]).with_suffix(".key.json"))["key"] for it in timeline]
    key = sha(clip_keys, [it["scene"]["audio_samples"] for it in timeline],
              [it["scene"].get("sfx") for it in timeline], cfg["music"], cfg["loudness_lufs"])
    if final.exists() and keyfile.exists() and read_json(keyfile).get("key") == key:
        log.info(f"[montage] cached: {final}")
        return final

    log.info("[montage] building voice + sfx tracks ...")
    voice_raw, sfx_raw, total = _build_voice_and_sfx(timeline, paths)
    music = _music_file(cfg, paths)
    dur = total / SR

    # duck amount -> compressor ratio (voice clips sit around -14 LUFS, rms ~0.2)
    thr = 0.03
    over_db = 20 * math.log10(0.2 / thr)
    ratio = max(1.2, min(20.0, 1 / max(0.05, 1 - cfg["music"]["duck_db"] / over_db)))

    mix = paths.output / "mix.wav"
    graph = (
        "[0:a]aformat=sample_rates=48000:channel_layouts=mono,asplit=2[vo][vk];"
        "[vo]pan=stereo|c0=c0|c1=c0[v2];"
        f"[1:a]atrim=0:{dur:.3f},aformat=sample_rates=48000:channel_layouts=stereo[m];"
        f"[m][vk]sidechaincompress=threshold={thr}:ratio={ratio:.2f}:attack=40:release=700[md];"
        "[2:a]aformat=sample_rates=48000:channel_layouts=mono,pan=stereo|c0=c0|c1=c0[fx];"
        "[v2][md][fx]amix=inputs=3:normalize=0:duration=first[out]"
    )
    log.info(f"[montage] mixing voice + music (ducking ratio {ratio:.1f}) + sfx ...")
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(voice_raw),
         "-stream_loop", "-1", "-i", str(music),
         "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(sfx_raw),
         "-filter_complex", graph, "-map", "[out]", "-c:a", "pcm_s16le", str(mix)])

    # two-pass loudness normalisation to the YouTube target
    target = cfg["loudness_lufs"]
    r = run(["ffmpeg", "-v", "info", "-i", str(mix), "-af",
             f"loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    meas = json.loads(r.stderr[r.stderr.rfind("{"): r.stderr.rfind("}") + 1])
    ln = (f"loudnorm=I={target}:TP=-1.5:LRA=11:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}"
          f":measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}"
          f":offset={meas['target_offset']}:linear=true")

    concat = paths.output / "clips.txt"
    concat.write_text("".join(f"file '{Path(it['clip']).as_posix()}'\n" for it in timeline))
    log.info("[montage] muxing final video ...")
    tmp = paths.output / "video.part.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
         "-i", str(mix), "-map", "0:v", "-map", "1:a", "-af", ln, "-c:v", "copy",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(tmp)])
    os.replace(tmp, final)
    for p in (voice_raw, sfx_raw, mix):
        p.unlink(missing_ok=True)
    write_json_atomic(keyfile, {"key": key})
    log.info(f"[montage] done: {final} ({ffprobe_duration(final) / 60:.2f} min)")
    return final
