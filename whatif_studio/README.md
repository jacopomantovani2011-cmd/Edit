# What-If Studio

A pipeline that builds long (30–40 min) "What if…?" YouTube explainers from a single topic:
script → voice → animation → montage → YouTube package. It uses its own channel name,
palette, fonts, stick-figure style and generated music, so nothing is copied from an existing channel.

```bash
python make_video.py --config config.yaml
```

**Test result (2 min):** [`samples/stop-time-2min/video.mp4`](samples/stop-time-2min/video.mp4) ·
[thumbnail](samples/stop-time-2min/thumbnail.png) · [subtitles](samples/stop-time-2min/subtitles.srt) ·
[YouTube package](samples/stop-time-2min/youtube.md) · [script](samples/stop-time-2min/script.json)

## Setup

1. **Python 3.10+** and **ffmpeg** (with `ffprobe`) on your PATH
   - macOS: `brew install ffmpeg` · Ubuntu/Debian: `sudo apt install ffmpeg` · Windows: `winget install ffmpeg`
2. Install the Python packages:
   ```bash
   cd whatif_studio
   python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   `pycairo` ships wheels for most systems. If pip tries to build it from source, install cairo first
   (`brew install cairo pkg-config` / `sudo apt install libcairo2-dev pkg-config`).
3. API keys: copy `.env.example` to `.env` and fill in what you use.
   | Key | Needed for |
   |---|---|
   | `ANTHROPIC_API_KEY` | Phase 1, script writing (`script.provider: anthropic`) |
   | `ELEVENLABS_API_KEY` | `voice.provider: elevenlabs` (optional) |
   | `OPENAI_API_KEY` | `voice.provider: openai` and/or `visual_mode: ai_images` (optional) |

   The default setup (edge-tts voice + stick-figure animation) only needs the Anthropic key.

## Run

```bash
python make_video.py --config config.test.yaml    # 2-minute test, hand-written script, no API key needed
python make_video.py --config config.yaml         # full 35-minute video
python make_video.py --config config.yaml --until script   # stop after the script so you can read/edit it
python make_video.py --config config.yaml --redo voice     # throw away one phase's cache and rebuild it
```

Each run writes to `projects/<topic-slug>-<minutes>m/`:

```
script/   outline.json, chapter_XX.draft.json, chapter_XX.json, script.json
audio/    one normalised .wav + word timings (.json) per scene
visuals/  clips/<scene>.mp4 (and img/ in ai_images mode)
output/   video.mp4, subtitles.srt, thumbnail.png, youtube.md, youtube.json
make_video.log
```

**Resuming:** every phase caches its work per scene, keyed on its inputs. After a crash or Ctrl+C,
run the same command again. Finished scenes are skipped, and only what changed is rebuilt. For example,
if you edit one scene's narration in `script/script.json`, only that scene's voice and the clips after it are redone.
The log shows the progress and the estimated time left for every phase.

## The five phases

| Phase | What it does |
|---|---|
| 1 · Script | Claude (default `claude-opus-5-5`, adaptive thinking, structured JSON output) writes an outline with 8 chapters: hook, rules, escalation (second → hour → day → week → year), physics, society, dark side, cosmic scale, and a twist finale. It then writes each chapter scene by scene at 150 words/min, so 35 min ≈ 5,250 words. A second review pass fixes pacing, repetition, long sentences and weak science. Each chapter ends on an open loop. Each scene has narration, a visual description, an animation spec, an optional caption and an optional sound effect. Short targets (< 24 min) get a compressed 4–6 chapter version. |
| 2 · Voice | TTS scene by scene. Silence is trimmed and each clip is normalised to −14 LUFS with a soft limiter. The real duration and word timings are written back to `script.json`, and the voice speed is reported. |
| 3 · Visuals | **stickman**: each scene is drawn in code with Cairo at 1920×1080/30 fps. There are 12 animated templates: hero figure with poses, expressions and props; counter; clock/timer; kinetic text; compare; cause→effect chain; crowd; planet; bar chart; timeline; question; checklist. On top come a fixed palette and fonts, a gradient background, chapter title cards, captions, a chapter label, a progress bar and a watermark. **ai_images**: one image every `seconds_per_image` (6–10 s), with a slow Ken Burns zoom/pan and crossfades, plus the same overlays. Clip length matches the audio to the frame, with no drift over 40 minutes. |
| 4 · Montage | ffmpeg joins the clips. It mixes the voice, an original generated music bed at −25 LUFS that ducks under the voice with a sidechain compressor, sound effects, and a whoosh on chapter cards. It then runs two-pass loudness normalisation to −14 LUFS and exports H.264 + AAC 192k at 1080p30. |
| 5 · YouTube | Subtitles in `.srt`, synced word by word. 3 title options, an SEO description with the **real** chapter timestamps, 15 tags, and a 1280×720 thumbnail: a big stick figure with a strong expression and at most 4 words. |

## Config reference (`config.yaml`)

- `topic`, `language` (`en`/`it`), `target_minutes`, `channel_name`
- `script.provider`: `anthropic` or `file` (use your own `script.json`; see `examples/stop_time_2min.script.json` for the format)
- `voice.provider`: `edge` (free), `elevenlabs`, `openai`. `voice.edge_voice` / `edge_rate`. For Italian, `it-IT-DiegoNeural` or `it-IT-GiuseppeMultilingualNeural`
- `visual_mode`: `stickman` or `ai_images` (`ai_images.provider: placeholder` tests it offline)
- `music.file`: your own royalty-free track instead of the generated one. `music.level_db`, `music.duck_db`
- `style`: the palette used everywhere (background gradient, accents, ink, shadow)
- `video`: resolution, fps, `crf`, x264 `preset`, number of parallel render `workers`

## Timing and cost (35-minute video, default settings)

- Script: about 17 API calls (outline + 8 drafts + 8 reviews), roughly 5–10 minutes.
- Voice (edge-tts, free): about 5–10 minutes. ElevenLabs bills per character, about 30k characters for 35 minutes.
- Visuals: about 63,000 frames. On a 4-core laptop this takes roughly 15–30 minutes (raise `video.workers` on bigger machines).
- Montage + package: 1–3 minutes.

## Notes

- **Voice speed.** The free edge voice reads at about 155 words/min with `edge_rate: "-10%"`. If you change voice or
  rate, phase 2 logs the measured speed. Set `script.words_per_minute` to it so the video lands on `target_minutes`.
- **Music.** The default bed is synthesised from scratch by `studio/sound.py`, so there are no rights issues.
  If you use your own track, keep its license.
- **Monetisation.** YouTube can refuse to monetise mass-produced AI content that has no human contribution.
  Read and edit each script (`--until script`), add your own jokes, research and sources, and consider recording the
  narration yourself (put your takes in `audio/` with the same names, or adapt `tts.py`).
- **Edge-tts behind a proxy.** The pipeline honours `HTTPS_PROXY` and `SSL_CERT_FILE` automatically.

## Code map

```
make_video.py        CLI, phase orchestration, --until / --redo
studio/config.py     defaults, config + .env loading, project paths
studio/script_gen.py phase 1 (prompts, JSON schemas, review pass)
studio/tts.py        phase 2 (edge / ElevenLabs / OpenAI, LUFS, word timings)
studio/draw.py       palette, text sprites, stick figure, icons
studio/templates.py  the 12 scene templates
studio/visuals.py    phase 3 (frame-exact timeline, HUD, chapter cards, Ken Burns, parallel render)
studio/sound.py      generated music bed and sound effects
studio/assemble.py   phase 4 (mix, ducking, loudness, mux)
studio/package.py    phase 5 (srt, description, chapters, tags, thumbnail)
```

Fonts: Anton and Inter (SIL Open Font License), in `assets/fonts/`.
