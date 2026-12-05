"""Version 5: timed to ghosti_33 (ULTRA SLOWED + REVERB) by home4circus, 97 BPM.

Techniques taken from YouTube CapCut / After Effects car & bike edit tutorials:
- every clip has keyframed zoom + small rotation with a 'flow' ease (fast start,
  soft landing), with motion blur on that movement
- transitions: rotate/zoom, feathered mask wipe, wheel transition (zoom through
  the wheel into the next clip), black flash
- outline flash (white edges for ~0.1s) + shake + scale bounce only on the hits
- speed curves 'hero'-style (slow on the hit, then accelerate) on 3 clips
- grade like the tutorials: saturation up a bit, sharpen, clarity, contrast a
  touch lower, blues up, oranges down, deeper yellows, vignette
- 60 fps

The song itself is NOT included (copyright). Pass the audio file you own to
mux it: python3 edit/render_v5.py out/edit_v5.mp4 --song ghosti_33.mp3 [--offset SECONDS]
"""
import math
import os
import subprocess
import sys
from multiprocessing import Pool

import cv2
import numpy as np

from render import clips, smooth, speed_at, warp
from render_v3 import fetch_blur, shake_offsets
from config import H, SRC_FPS, W

BPM = 97
BEAT = 60 / BPM
FPS = 60
DROP = 8
END = 24
TAIL = 0.6
TOTAL = END * BEAT + TAIL
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HERO = [(0, 0.3), (0.45, 0.35), (0.75, 1.3), (1.0, 2.0)]          # slow on the hit, then go
VELO = [(0, 1.8), (0.3, 1.5), (0.5, 0.3), (0.75, 0.35), (1.0, 1.8)]


def S(clip, start, end, src, speed=0.8, kf=((1.12, -3, 0, 0), (1.0, 0, 0, 0)), center=(0.5, 0.5),
      fx=(), wheel=None):
    """kf: (zoom, rotation deg, dx px, dy px) at start -> end, flow-eased."""
    return dict(clip=clip, start=start, end=end, src=src, speed=speed, kf=kf, center=center,
                fx=set(fx), wheel=wheel)


SHOTS = [
    # intro: dreamy slow-mo, keyframed moves, one transition per pair
    S(1, 0, 2, 0.3, 0.5, ((1.18, -2, 0, 0), (1.02, 0, 0, 0)), (0.45, 0.5), ['fadein']),
    S(4, 2, 4, 0.6, 0.5, ((1.0, 3, 0, 0), (1.12, 0, 0, 0)), (0.5, 0.5), ['rot_out']),
    S(2, 4, 6, 0.3, 0.5, ((1.2, -3, 0, 0), (1.05, 0, 0, 0)), (0.45, 0.55), ['rot_in', 'wipe_out']),
    S(3, 6, 8, 1.0, 0.5, ((1.0, 0, 0, 40), (1.15, 0, 0, 0)), (0.45, 0.55), ['zoom_out_tr']),
    # DROP
    S(5, 8, 10, 0.3, HERO, ((1.15, -4, 0, 0), (1.0, 0, 0, 0)), (0.45, 0.55), ['hit']),
    S(6, 10, 11, 1.2, 1.0, ((1.12, 3, 0, 0), (1.0, 0, 0, 0)), (0.5, 0.5)),
    S(7, 11, 12, 0.3, 1.0, ((1.0, 0, 0, 0), (1.06, -2, 0, 0)), (0.5, 0.55), ['wheel_out'],
      wheel=(0.20, 0.80, 0.16)),
    S(4, 12, 13, 1.6, 1.0, ((1.1, 0, 0, 0), (1.0, 0, 0, 0)), (0.5, 0.55), ['wheel_in']),
    S(2, 13, 14, 1.6, 1.0, ((1.15, -3, 0, 0), (1.02, 0, 0, 0)), (0.5, 0.55), ['rot_out']),
    S(1, 14, 16, 1.6, VELO, ((1.0, 3, 0, 0), (1.12, 0, 0, 0)), (0.45, 0.55), ['rot_in']),
    # second hit: faster cuts, 1 beat each
    S(5, 16, 17, 2.6, 1.2, ((1.12, -3, 0, 0), (1.0, 0, 0, 0)), (0.45, 0.55), ['hit_small', 'blackflash']),
    S(3, 17, 18, 2.4, 1.2, ((1.0, 3, 0, 0), (1.1, 0, 0, 0)), (0.45, 0.55)),
    S(6, 18, 19, 2.6, 1.2, ((1.12, -3, 0, 0), (1.0, 0, 0, 0)), (0.5, 0.5)),
    S(7, 19, 20, 2.0, 1.2, ((1.0, 2, 0, 0), (1.12, 0, 0, 0)), (0.5, 0.55), ['zoom_out_tr']),
    # ending: hero shot
    S(4, 20, END + TAIL / BEAT + 0.1, 2.4, HERO[:2] + [(1.0, 0.3)], ((1.15, 0, 0, 0), (1.0, 0, 0, 0)),
      (0.5, 0.52), ['hit', 'fadeout']),
]


def build_time_maps():
    for idx, sh in enumerate(SHOTS):
        t0, t1 = sh['start'] * BEAT, sh['end'] * BEAT
        nfr = max(1, int(round(t1 * FPS)) - int(round(t0 * FPS)))
        sh['t0'], sh['t1'] = t0, t1
        sub = 8
        dt = (t1 - t0) / (nfr * sub)
        us = (np.arange(nfr * sub) + 0.5) / (nfr * sub)
        sp = np.array([speed_at(sh['speed'], u) for u in us])
        cum = np.concatenate([[0], np.cumsum(sp * dt)])[::sub][:nfr]
        dur = (len(clips[sh['clip']]) - 3) / SRC_FPS
        total = cum[-1] + sp[-sub:].mean() * dt * sub
        src = sh['src']
        if src + total > dur:
            print(f'  shot {idx}: clip{sh["clip"]} in-point {src} -> {max(0, dur - total):.2f}', file=sys.stderr)
            src = max(0.0, dur - total)
        sh['srcmap'] = src + cum
        sh['spmap'] = sp[::sub][:nfr]


# ------------------------------------------------------------------ grade

def make_luts():
    x = np.arange(256) / 255.0
    y = 0.5 + (x - 0.5) * 0.95          # contrast a touch lower (tutorial)
    y = np.clip(y, 0, 1) ** 1.05
    to = lambda c: np.clip(c * 255, 0, 255).astype(np.uint8)
    return to(y)


LUT = make_luts()


def grade(img):
    img = cv2.LUT(img, LUT)
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV).astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    blue = np.exp(-((h - 110) / 14) ** 2)
    orange = np.exp(-((h - 14) / 7) ** 2)
    yellow = np.exp(-((h - 28) / 6) ** 2)
    s *= 1.15 + 0.35 * blue - 0.3 * orange          # saturation up, blues up, oranges down
    v *= 1 - 0.12 * yellow * (s / 255)              # deeper yellows
    hsv[..., 1] = np.clip(s, 0, 255)
    hsv[..., 2] = np.clip(v, 0, 255)
    img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB)
    # clarity: local contrast on mid-frequencies
    big = cv2.GaussianBlur(img, (0, 0), 12)
    return cv2.addWeighted(img, 1.18, big, -0.18, 0)


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
_d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
VIG = (1 - 0.4 * np.clip((_d - 0.5) / 0.85, 0, 1) ** 1.5)[..., None].astype(np.float32)
del _d
GRAIN = [np.random.default_rng(i).normal(0, 1, (H // 2, W // 2)).astype(np.float32) for i in range(8)]


def flow(p):
    """CapCut 'flow'-like ease: quick start, long soft landing."""
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3.2


def shot_at(t):
    for i, sh in enumerate(SHOTS):
        if sh['t0'] - 1e-6 <= t < sh['t1']:
            return i, sh
    return len(SHOTS) - 1, SHOTS[-1]


def motion_params(sh, t):
    u = (t - sh['t0']) / (sh['t1'] - sh['t0'])
    a, b = sh['kf']
    e = flow(u)
    return [a[i] + (b[i] - a[i]) * e for i in range(4)]


def shot_frame(idx, t, fi, extra_zoom=1.0, extra_rot=0.0, extra_dy=0.0, blur_motion=True):
    """Render one shot at time t (with its keyframed move + transitions inside the shot)."""
    sh = SHOTS[idx]
    k = max(0, min(int(round(t * FPS)) - int(round(sh['t0'] * FPS)), len(sh['srcmap']) - 1))
    src = grade(fetch_blur(sh['clip'], sh['srcmap'][k], sh['spmap'][k]))
    cx, cy = sh['center']

    def pose(tt):
        z, r, dx, dy = motion_params(sh, tt)
        return z * extra_zoom, r + extra_rot, dx, dy + extra_dy

    z, r, dx, dy = pose(t)
    z2, r2, _, _ = pose(t + 1 / FPS)
    moving = abs(z2 - z) > 0.004 or abs(r2 - r) > 0.15
    if blur_motion and moving:
        acc = np.zeros((H, W, 3), np.float32)
        for j in range(3):
            zj, rj, dxj, dyj = pose(t + (j - 1) / FPS / 2.5)
            acc += warp(src, zj, cx, cy, dxj, dyj, rj)
        return (acc / 3).astype(np.uint8), src, (z, r, dx, dy)
    return warp(src, z, cx, cy, dx, dy, r), src, (z, r, dx, dy)


def outline(frame, amt):
    g = cv2.cvtColor(cv2.resize(frame, (W // 2, H // 2)), cv2.COLOR_RGB2GRAY)
    e = cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.5), 40, 110)
    e = cv2.dilate(e, np.ones((2, 2), np.uint8))
    e = cv2.resize(e, (W, H)).astype(np.float32) / 255
    glow = cv2.GaussianBlur(e, (0, 0), 6) * 1.5
    m = np.clip(e + glow, 0, 1)[..., None]
    dark = frame.astype(np.float32) * (1 - 0.75 * amt)
    return np.clip(dark + m * 255 * amt, 0, 255).astype(np.uint8)


def render_frame(fi):
    t = fi / FPS
    idx, sh = shot_at(t)
    since, to_end = t - sh['t0'], sh['t1'] - t
    prev = SHOTS[idx - 1] if idx > 0 else None
    fx = sh['fx']

    ez, er, edy = 1.0, 0.0, 0.0
    TR = 0.22
    zb = 0.0
    # rotate / zoom transitions
    if 'rot_out' in fx and to_end < TR:
        p = smooth(1 - to_end / TR)
        ez *= 1 + 0.35 * p * p
        er += 14 * p * p
        zb = p
    if 'rot_in' in fx and since < TR:
        p = 1 - smooth(since / TR)
        ez *= 1 + 0.35 * p
        er -= 14 * p
        zb = max(zb, p)
    if 'zoom_out_tr' in fx and to_end < TR:
        p = smooth(1 - to_end / TR)
        ez *= 1 + 0.8 * p * p
        zb = max(zb, p)
    if 'zoom_land' in fx and since < TR:
        p = 1 - smooth(since / TR)
        ez *= 1 + 0.45 * p
        zb = max(zb, p)
    # scale bounce on hits
    if ('hit' in fx or 'hit_small' in fx) and since < 0.35:
        ez *= 1 + 0.12 * math.sin(math.pi * since / 0.35) * (1 if 'hit' in fx else 0.6)

    dx = dy = rot = 0.0
    amp = 1.0 if 'hit' in fx else 0.6 if 'hit_small' in fx else 0.0
    if amp and since < 0.7:
        dx, dy, rot = shake_offsets(sh['t0'], t, amp)
    edy += dy
    er += rot

    frame, src, (z, r, mdx, mdy) = shot_frame(idx, t, fi, ez, er, edy)
    if dx:
        frame = np.roll(frame, int(dx), axis=1)

    if zb > 0.05:     # radial zoom blur on transitions
        cx, cy = sh['center']
        acc = frame.astype(np.float32)
        for j in range(1, 5):
            acc += warp(src, z * (1 + 0.03 * j * zb), cx, cy, mdx, mdy, r)
        frame = (acc / 5).astype(np.uint8)

    # wheel transition: zoom through the wheel into the next clip
    if 'wheel_out' in fx and to_end < 0.3 and sh['wheel']:
        p = smooth(1 - to_end / 0.3)
        wx, wy, wr = sh['wheel']
        zoomf = 1 + 5 * p ** 2
        cxp = wx * W + (W / 2 - wx * W) * p
        cyp = wy * H + (H / 2 - wy * H) * p
        M = np.float32([[zoomf, 0, cxp - wx * W * zoomf], [0, zoomf, cyp - wy * H * zoomf]])
        out = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        nxt, _, _ = shot_frame(idx + 1, SHOTS[idx + 1]['t0'], fi, 1.3 - 0.3 * p, 0, 0, False)
        rad = wr * W * zoomf
        mask = np.zeros((H, W), np.float32)
        cv2.circle(mask, (int(cxp), int(cyp)), int(rad), 1.0, -1, cv2.LINE_AA)
        mask = cv2.GaussianBlur(mask, (0, 0), 6)[..., None]
        frame = (out * (1 - mask) + nxt * mask).astype(np.uint8)

    # feathered mask wipe into the next clip
    if 'wipe_out' in fx and to_end < 0.25:
        p = smooth(1 - to_end / 0.25)
        nxt, _, _ = shot_frame(idx + 1, SHOTS[idx + 1]['t0'], fi, 1.0, 0, 0, False)
        edge = p * (H + 300) - 150
        ys = np.arange(H, dtype=np.float32)
        m = np.clip((edge - ys) / 150 + 0.5, 0, 1)[:, None, None]
        frame = (frame * (1 - m) + nxt * m).astype(np.uint8)

    blur = cv2.GaussianBlur(frame, (0, 0), 1.4)
    frame = cv2.addWeighted(frame, 1.45, blur, -0.45, 0)       # sharpen ~40

    # outline flash on the hits (~0.12s)
    if ('hit' in fx or 'hit_small' in fx) and since < 0.12:
        cx, cy = sh['center']
        clean = warp(src, z, cx, cy, mdx, mdy, r)     # sharp frame -> clean edges
        frame = outline(clean, 1 - since / 0.12 * 0.6)

    f = frame.astype(np.float32)
    px = int(round(10 * zb))
    if px:
        f[..., 0] = np.roll(f[..., 0], px, axis=1)
        f[..., 2] = np.roll(f[..., 2], -px, axis=1)
    f *= VIG
    if 'blackflash' in fx and since < 0.1:
        f *= since / 0.1
    if 'fadein' in fx and since < 0.3:
        f *= smooth(since / 0.3)
    if 'fadeout' in fx and TOTAL - t < 0.8:
        f *= smooth((TOTAL - t) / 0.8)
    gr = cv2.resize(GRAIN[fi % len(GRAIN)], (W, H), interpolation=cv2.INTER_LINEAR)
    f += gr[..., None] * 2.5
    return np.clip(f, 0, 255).astype(np.uint8)


def _work(fi):
    return render_frame(fi).tobytes()


def main(out_path, song=None, offset=0.0, preview=False):
    build_time_maps()
    nframes = int(TOTAL * FPS)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-']
    if song:
        cmd += ['-ss', str(offset), '-i', song, '-map', '0:v', '-map', '1:a',
                '-af', f'afade=t=out:st={TOTAL - 0.8}:d=0.8', '-c:a', 'aac', '-b:a', '256k', '-shortest']
    else:
        cmd += ['-an']
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast' if preview else 'slow',
            '-crf', '23' if preview else '17', '-maxrate', '25M', '-bufsize', '50M',
            '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-movflags', '+faststart', out_path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with Pool(4) as pool:
        for buf in pool.imap(_work, range(nframes), chunksize=4):
            p.stdin.write(buf)
    p.stdin.close()
    p.wait()
    print('wrote', out_path)


if __name__ == '__main__':
    args = sys.argv[1:]
    out = os.path.join(ROOT, 'out', 'edit_v5.mp4')
    song, offset = None, 0.0
    if args and not args[0].startswith('--'):
        out = args.pop(0)
    if '--song' in args:
        song = args[args.index('--song') + 1]
    if '--offset' in args:
        offset = float(args[args.index('--offset') + 1])
    main(out, song, offset, '--preview' in args)
