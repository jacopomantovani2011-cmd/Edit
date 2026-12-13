"""Logging, progress/ETA, hashing, ffmpeg helpers."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("studio")


def setup_logging(logfile: Path | None = None) -> None:
    fmt = logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(fmt)
    log.addHandler(h)
    if logfile:
        fh = logging.FileHandler(logfile, encoding="utf-8")
        fh.setFormatter(fmt)
        log.addHandler(fh)


def fmt_secs(s: float) -> str:
    s = int(round(max(0, s)))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


class Progress:
    """Counts work units (weighted) and logs done/total with an ETA."""

    def __init__(self, label: str, total: float, unit: str = "items"):
        self.label, self.total, self.unit = label, max(total, 1e-9), unit
        self.done = 0.0
        self.cached = 0.0
        self.t0 = time.time()
        self._last = 0.0

    def skip(self, weight: float = 1.0) -> None:
        """Work found in the cache: counts as done but not toward the speed estimate."""
        self.done += weight
        self.cached += weight

    def step(self, weight: float = 1.0, note: str = "") -> None:
        self.done += weight
        now = time.time()
        if now - self._last < 2 and self.done < self.total:
            return
        self._last = now
        worked = self.done - self.cached
        rate = worked / max(now - self.t0, 1e-6)
        eta = (self.total - self.done) / rate if rate > 0 else 0
        pct = 100 * self.done / self.total
        log.info(f"[{self.label}] {pct:5.1f}%  {self.done:.0f}/{self.total:.0f} {self.unit}"
                 f"  elapsed {fmt_secs(now - self.t0)}  ETA {fmt_secs(eta)}  {note}")


def sha(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, ensure_ascii=False).encode() if not isinstance(p, bytes) else p)
    return h.hexdigest()[:16]


def write_json_atomic(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def need_bin(name: str) -> str:
    p = shutil.which(name)
    if not p:
        raise SystemExit(f"'{name}' not found on PATH. Install ffmpeg (see README).")
    return p


def run(cmd: list[str], text: bool = True, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=text, **kw)
    if r.returncode != 0:
        err = r.stderr if text else r.stderr.decode(errors="replace")
        raise RuntimeError(f"command failed ({r.returncode}): {' '.join(map(str, cmd))}\n{err[-3000:]}")
    return r


def ffprobe_duration(path: Path) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


def ts_srt(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ts_yt(t: float) -> str:
    t = int(t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
