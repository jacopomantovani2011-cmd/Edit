# Edit TikTok – Supermoto Night

Edit verticale 9:16 (1080×1920, 30fps, ~18s) stile TikTok, montato a tempo su una base phonk originale (130 BPM) generata da zero, senza musica coperta da copyright.

**Risultato:** [`out/edit.mp4`](out/edit.mp4)

## Struttura
| Tempo | Sezione | Cosa succede |
|---|---|---|
| 0–3.5s | Intro | slow-mo, beat ovattato, riser, titolo "NIGHT RIDE" |
| 3.5–3.7s | Pausa | freeze desaturato + silenzio prima del drop |
| 3.7–11s | Drop | tagli su ogni battuta, flash, shake, zoom punch, RGB split, speed ramp |
| 11–14.8s | Velocity | rampe veloce→lento→veloce con whip pan e whoosh |
| 14.8–17.8s | Outro | slow-mo sulla moto, titolo "2 TEMPI", fade |

## Come rifarlo con altre clip
```bash
pip install numpy opencv-python-headless pillow
edit/prepare.sh clip1.mov clip2.mov ... clip7.mov   # 7 clip verticali
python3 edit/render.py out/edit.mp4                 # --preview per una prova veloce
```
- `edit/config.py` – BPM, struttura, pattern della batteria (video e audio usano gli stessi tempi)
- `edit/music.py` – sintesi della base (cowbell, 808, kick, clap, hi-hat, riser, impatti)
- `edit/render.py` – lista degli shot (`SHOTS`), titoli (`TITLES`), effetti e color grading

Font: Anton (SIL Open Font License).

## Versione 2 – [`out/edit_v2.mp4`](out/edit_v2.mp4)
Più dura e più cinematografica, ~15s, nessuna scritta:
- parte subito sul colpo (niente intro lenta) e finisce sulla stessa inquadratura dell'inizio, così il video va in loop
- base funk/phonk a 135 BPM con 808 distorto, campane FM e clap (`edit/music_v2.py`)
- tagli su cassa e clap, nel secondo drop anche a mezzo battito
- grading freddo con contrasto alto e bagliore sulle luci del distributore
- pausa a metà: slow-mo con bande cinema, tutto in bianco e nero tranne il rosso, poi silenzio e secondo drop
- transizioni: zoom, whip verticale, stacco al nero, glitch, effetto scattoso a fotogrammi

```bash
python3 edit/render_v2.py out/edit_v2.mp4
```

## Versione 3 – [`out/edit_v3.mp4`](out/edit_v3.mp4)
Costruita seguendo le regole dei tutorial di edit auto/moto (CapCut, After Effects):
- **struttura**: build con 2 inquadrature lunghe (4 battiti), la clip più forte esattamente sul drop, poi un taglio ogni 2 battiti, raffica di 4 tagli su ogni battito (solo inquadrature larghe e leggibili), chiusura in slow-mo
- **speed ramp solo su 3 clip** (drop, metà, finale) con curva normale → lento → veloce
- **shake + flash solo sui 3 colpi forti**: shake che si spegne in ~20 fotogrammi a ~15 Hz con motion blur, alla S_Shake
- **una transizione per cambio di sezione** (zoom nel drop, whip nella raffica); tutto il resto sono tagli secchi a tempo
- **motion blur vero** (fusione dei fotogrammi) quando il video va più veloce del reale
- **colore pulito**: +15% contrasto, alte luci abbassate, ombre leggermente sollevate, colori della moto che risaltano
- **60 fps**, 1080×1920, ~16 Mbps

```bash
python3 edit/render_v3.py out/edit_v3.mp4
```

## Versione 4 – [`out/edit_v4.mp4`](out/edit_v4.mp4)
Stessa struttura della v3, con lo stile moto che va di più adesso su TikTok:
- **transizioni glitch** brevissime (~4 fotogrammi) all'inizio delle clip dopo il drop
- **colori desaturati e freddi, contrasto forte**, solo il rosso della moto resta acceso
- **movimenti di camera a tempo**: lo zoom avanza a scatti, uno a ogni battito
- **scale bounce 100% → 115% → 100%** sui colpi forti
- speed ramp con il **punto più lento esattamente sul beat**
- 60 fps, ~21 Mbps

```bash
python3 edit/render_v4.py out/edit_v4.mp4
```

## Versione 5 – [`out/edit_v5.mp4`](out/edit_v5.mp4) – per ghosti_33
Tagli a tempo su **ghosti_33 (ULTRA SLOWED + REVERB) – home4circus, 97 BPM**. Il video è **senza audio**: la canzone è protetta da copyright e va aggiunta su TikTok/CapCut, oppure:
```bash
python3 edit/render_v5.py out/edit_v5.mp4 --song ghosti_33.mp3 --offset 0
```
Tecniche prese dalle trascrizioni dei tutorial YouTube (CapCut / After Effects):
- zoom + rotazione a keyframe su ogni clip con easing "flow" e motion blur
- transizioni: rotazione/zoom, wipe con maschera sfumata, **transizione attraverso la ruota**, black flash
- **contorno bianco (outline)** + shake + scale bounce solo sui colpi
- speed ramp "hero" (lento sul colpo, poi accelera) su 3 clip
- colore: saturazione +, sharpen, clarity, contrasto leggermente più basso, blu +, arancio −, gialli più profondi, vignetta

---

# What-If Studio (long YouTube explainers)

A separate project lives in [`whatif_studio/`](whatif_studio/README.md). It is a pipeline that generates 30–40 minute
"What if…?" videos with stick-figure animation, voice, music, subtitles and a YouTube package.
Run it with `python make_video.py --config config.yaml`.
2-minute test: [`whatif_studio/samples/stop-time-2min/video.mp4`](whatif_studio/samples/stop-time-2min/video.mp4)
