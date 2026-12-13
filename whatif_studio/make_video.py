#!/usr/bin/env python3
"""One command, five resumable phases:

    python make_video.py --config config.yaml

Every phase caches its results on disk inside the project folder, so after a crash
or Ctrl+C the same command continues where it stopped.
"""
from __future__ import annotations

import argparse
import sys
import time

from studio import assemble, package, script_gen, tts, visuals
from studio.config import load_config
from studio.util import fmt_secs, log, need_bin, setup_logging

PHASES = ["script", "voice", "visuals", "montage", "package"]


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate a long 'What if...?' YouTube video.")
    ap.add_argument("--config", required=True, help="path to config.yaml")
    ap.add_argument("--until", choices=PHASES, help="stop after this phase (e.g. --until script to review it first)")
    ap.add_argument("--redo", choices=PHASES, help="delete the cache of this phase and rebuild it")
    args = ap.parse_args()

    cfg, paths = load_config(args.config)
    setup_logging(paths.root / "make_video.log")
    need_bin("ffmpeg")
    need_bin("ffprobe")
    log.info(f"project: {paths.root}")
    log.info(f"topic: {cfg['topic']!r}  language={cfg['language']}  target={cfg['target_minutes']} min  "
             f"voice={cfg['voice']['provider']}  visuals={cfg['visual_mode']}")

    if args.redo:
        _invalidate(args.redo, paths)

    t0 = time.time()
    data = script_gen.run_phase(cfg, paths)
    if args.until == "script":
        return 0
    data = tts.run_phase(data, cfg, paths)
    if args.until == "voice":
        return 0
    timeline = visuals.run_phase(data, cfg, paths)
    if args.until == "visuals":
        return 0
    video = assemble.run_phase(data, timeline, cfg, paths)
    if args.until == "montage":
        return 0
    package.run_phase(data, timeline, cfg, paths)
    log.info(f"ALL DONE in {fmt_secs(time.time() - t0)} -> {video}")
    log.info(f"YouTube package: {paths.output / 'youtube.md'}")
    return 0


def _invalidate(phase: str, paths) -> None:
    import shutil
    log.info(f"--redo {phase}: clearing its cache")
    if phase == "script":
        shutil.rmtree(paths.script, ignore_errors=True)
        paths.script.mkdir()
    elif phase == "voice":
        for p in paths.audio.glob("*"):
            p.unlink()
    elif phase == "visuals":
        shutil.rmtree(paths.visuals, ignore_errors=True)
        paths.visuals.mkdir()
    elif phase == "montage":
        (paths.output / "video.key.json").unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log.info("interrupted - run the same command again to resume")
        sys.exit(130)
