"""Original, generated audio: background music bed and sound effects (no copyright issues)."""
from __future__ import annotations

import numpy as np
from scipy.signal import fftconvolve

SR = 48000
NOTE = {"A": 57, "B": 59, "C": 60, "D": 62, "E": 64, "F": 65, "G": 67}


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _env(n, a, r, sr=SR):
    e = np.ones(n, np.float32)
    na, nr = int(a * sr), int(r * sr)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def _lowpass(x, cutoff, sr=SR):
    a = np.exp(-2 * np.pi * cutoff / sr)
    from scipy.signal import lfilter
    return lfilter([1 - a], [1, -a], x).astype(np.float32)


def _reverb_ir(seconds=2.2, sr=SR, seed=1):
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    t = np.arange(n) / sr
    ir = rng.standard_normal((2, n)).astype(np.float32) * np.exp(-t * 3.2)
    ir[:, : int(0.01 * sr)] = 0
    return ir / np.abs(ir).sum(axis=1, keepdims=True) * 18


def music_loop(bpm: float = 92, bars: int = 32, seed: int = 7) -> np.ndarray:
    """Curious, light 'explainer' bed: pad + plucked arpeggio + sub + soft drums. Seamless loop, stereo."""
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = 4 * beat
    n = int(round(bars * bar * SR))
    out = np.zeros((2, n), np.float32)
    t_all = np.arange(n) / SR
    prog = [("A", [0, 3, 7]), ("F", [0, 4, 7]), ("C", [0, 4, 7]), ("G", [0, 4, 7])]
    for b in range(bars):
        root, chord = prog[(b // 2) % 4]
        r = NOTE[root] - 12
        s0, s1 = int(b * bar * SR), int((b + 1) * bar * SR)
        seg_t = t_all[s0:s1] - b * bar
        m = s1 - s0
        # pad (two slightly detuned saw-ish voices, filtered)
        pad = np.zeros((2, m), np.float32)
        for iv in chord:
            f = mtof(r + 12 + iv)
            for ch, det in ((0, 0.997), (1, 1.003)):
                ph = 2 * np.pi * f * det * seg_t
                pad[ch] += (np.sin(ph) + 0.3 * np.sin(2 * ph) + 0.12 * np.sin(3 * ph)).astype(np.float32)
        pad *= _env(m, 0.25, 0.25) * 0.05
        out[:, s0:s1] += pad
        # sub bass on beats 1 and 3
        for k in (0, 2):
            a = s0 + int(k * beat * SR)
            L = int(beat * 1.6 * SR)
            tt = np.arange(L) / SR
            sub = np.sin(2 * np.pi * mtof(r) * tt) * np.exp(-tt * 2.5) * 0.12
            e = min(n, a + L)
            out[:, a:e] += sub[: e - a]
        # pluck arpeggio in 8ths (busier in the second half of the loop)
        pattern = [0, 1, 2, 1, 2, 0, 1, 2]
        for k in range(8):
            if b < bars // 4 and k % 2:
                continue
            iv = chord[pattern[k]] + (12 if (b >= bars // 2 and k in (2, 6)) else 0)
            f = mtof(r + 24 + iv)
            a = s0 + int(k * beat / 2 * SR)
            L = int(0.5 * SR)
            tt = np.arange(L) / SR
            pl = (np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(4 * np.pi * f * tt)) * np.exp(-tt * 9) * 0.06
            e = min(n, a + L)
            pan = 0.5 + 0.3 * np.sin(k)
            out[0, a:e] += pl[: e - a] * (1 - pan) * 2
            out[1, a:e] += pl[: e - a] * pan * 2
        # soft drums from bar 3
        if b >= 2:
            for k in range(4):
                a = s0 + int(k * beat * SR)
                if k in (0, 2):
                    L = int(0.25 * SR)
                    tt = np.arange(L) / SR
                    kick = np.sin(2 * np.pi * (45 + 70 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 14) * 0.16
                    out[:, a:a + L] += kick[: max(0, min(L, n - a))]
                else:
                    L = int(0.18 * SR)
                    nz = rng.standard_normal(L).astype(np.float32)
                    sn = _lowpass(nz, 3500) * np.exp(-np.arange(L) / SR * 22) * 0.05
                    out[:, a:a + L] += sn[: max(0, min(L, n - a))]
            for k in range(8):   # hats
                a = s0 + int((k + 0.5) * beat / 2 * SR) if k % 2 else s0 + int(k * beat / 2 * SR)
                L = int(0.05 * SR)
                nz = rng.standard_normal(L).astype(np.float32)
                hp = nz - _lowpass(nz, 6000)
                h = hp * np.exp(-np.arange(L) / SR * 70) * (0.022 if k % 2 else 0.012)
                out[:, a:a + L] += h[: max(0, min(L, n - a))]
    # circular reverb so the loop point is seamless
    ir = _reverb_ir()
    wet = np.stack([fftconvolve(np.concatenate([out[c], out[c]]), ir[c])[: 2 * n] for c in range(2)])
    wet = wet[:, n:2 * n]
    mixd = out * 0.8 + wet * 0.35
    return (mixd / (np.abs(mixd).max() + 1e-9) * 0.8).astype(np.float32)


def sfx(name: str, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)

    def tt(sec):
        return np.arange(int(sec * SR)) / SR

    if name == "whoosh":
        t = tt(0.6)
        nz = rng.standard_normal(len(t)).astype(np.float32)
        env = np.sin(np.pi * np.clip(t / 0.6, 0, 1)) ** 2
        lo = _lowpass(nz, 900) * 2.5
        return (lo * env * 0.5).astype(np.float32)
    if name == "pop":
        t = tt(0.15)
        return (np.sin(2 * np.pi * (500 + 900 * np.exp(-t * 40)) * t) * np.exp(-t * 30) * 0.5).astype(np.float32)
    if name == "tick":
        out = []
        for _ in range(4):
            t = tt(0.25)
            out.append(np.sin(2 * np.pi * 2200 * t) * np.exp(-t * 120) * 0.45)
        return np.concatenate(out).astype(np.float32)
    if name == "boom":
        t = tt(1.4)
        nz = _lowpass(rng.standard_normal(len(t)).astype(np.float32), 300)
        return ((np.sin(2 * np.pi * (40 + 60 * np.exp(-t * 8)) * t) * 0.8 + nz * 1.5) * np.exp(-t * 3.5) * 0.6).astype(np.float32)
    if name == "riser":
        t = tt(1.5)
        nz = rng.standard_normal(len(t)).astype(np.float32)
        env = (t / 1.5) ** 2
        tone = np.sin(2 * np.pi * (200 * t + 300 * t ** 2))
        return ((nz - _lowpass(nz, 2000)) * 0.15 + tone * 0.2) * env * np.linspace(1, 0.85, len(t))
    if name == "ding":
        t = tt(1.6)
        x = sum(np.sin(2 * np.pi * 880 * k * t) * np.exp(-t * (2.5 + k)) / k for k in (1, 2.76, 5.4))
        return (x * 0.35).astype(np.float32)
    if name == "freeze":
        t = tt(1.4)
        x = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) for f in (2093, 2637, 3136, 4186))
        env = np.exp(-t * 2.2) * (1 - np.exp(-t * 60))
        return (x * env * 0.08).astype(np.float32)
    if name == "glitch":
        t = tt(0.4)
        sq = np.sign(np.sin(2 * np.pi * 180 * t * (1 + (rng.random(len(t)) > 0.97))))
        gate = (np.floor(t * 40) % 2).astype(np.float32)
        return (sq * gate * 0.12).astype(np.float32)
    return np.zeros(1, np.float32)
