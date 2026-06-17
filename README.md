# ReelForge

**An AI pipeline that forges scroll-stopping vertical reels from talking-head video.**

ReelForge takes a single speaker clip (a podcast cut, an interview, a webinar
moment) plus its word-level transcript and automatically produces a polished,
captioned, color-graded, music-scored **9:16 short** — the kind of clip you'd
post to TikTok, Reels, or Shorts. It plans the edit with a vision LLM, generates
or sources B-roll, tracks the speaker's face for dynamic zoom, renders kinetic
captions, masters the audio, grades the color, scores it with ducked music, and
finally **grades its own output** with an AI quality check.

It is built as a sequence of ten independent, individually-skippable stages, each
with graceful fallbacks so a missing API key or service degrades quality rather
than crashing the run.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-portfolio%20project-orange)

> **Note** — This is a self-contained portfolio/reference implementation.
> No API keys, credentials, or media are included. The data-ingest layer reads a
> local sample transcript (`samples/sample_transcript.json`) instead of any
> production backend, so you can read and run the pipeline without external
> infrastructure. Bring your own `input.mp4` and API keys to generate real reels.

---

## The pipeline at a glance

```mermaid
flowchart TD
    A[Clip + word-level transcript] --> B[1 · Ingest]
    B --> C[2 · Analysis — Gemini 'Director'<br/>segments · zoom · emphasis]
    C --> D[3 · Routing — 'Brain'<br/>Sora vs stock vs zoom/text]
    D --> E[4 · Zoom engine<br/>MediaPipe face tracking]
    C --> F[5 · Caption engine<br/>kinetic typography]
    E --> G[6 · Stitch<br/>base + B-roll + captions]
    D --> G
    F --> G
    G --> H[7 · Audio mastering<br/>loudness + SFX]
    H --> I[8 · Color grade<br/>LUT]
    I --> J[9 · Music<br/>classify + sidechain duck]
    J --> K[10 · Quality eval — Gemini QA]
    K --> L[Final 9:16 reel + quality report]
```

| # | Stage | What it does | Tech |
|---|-------|--------------|------|
| 1 | **Ingest** | Load the clip's word-level transcript + source video into typed models | pluggable loader (local file / URL) |
| 2 | **Analysis — "The Director"** | One video upload → three Gemini passes: B-roll *segments*, camera *zoom events*, and *emphasis words* | Gemini (Files API) |
| 3 | **Routing — "The Brain"** | Per segment, choose the cheapest sufficient source: Sora (cinematic) → quality gate → stock fallback; or internal zoom/text | Sora 2 · Pexels · Gemini eval |
| 4 | **Zoom engine** | Detect & track the speaker's face, apply smoothed digital "punch-in" zoom | MediaPipe · OpenCV |
| 5 | **Caption engine** | Render word-chunked kinetic captions; emphasis words pop in color | Pillow |
| 6 | **Stitch** | Composite base video + B-roll (with fade/crossfade/swipe transitions) + captions, frame-snapped | MoviePy |
| 7 | **Audio mastering** | Normalize the voice to broadcast loudness, then inject transition SFX without crushing speech | FFmpeg (`loudnorm`, `amix`) |
| 8 | **Color grade** | Apply a cinematic `.cube` LUT (warm / cool / vibrant / vintage) | FFmpeg (`lut3d`) |
| 9 | **Music** | Classify the clip's mood/genre, fetch a matching CC track, duck it under speech | Gemini · Freesound · FFmpeg (`sidechaincompress`) |
| 10 | **Quality eval — "QA"** | Score the finished reel across six dimensions; pass/fail ≥ 75 | Gemini |

---

## Engineering highlights

These are the decisions I'm most proud of — the parts that separate "calls an
API" from "a production-minded pipeline":

- **Single-upload, three-stage analysis.** The source video is uploaded to the
  Gemini Files API **once** and the file handle is reused across the segment,
  zoom, and emphasis passes — a deliberate cost/latency optimization over three
  separate uploads.
- **Anchor-word timing snapping.** LLMs give loose timestamps. Instead of
  trusting them, each AI-proposed segment carries an *anchor word* that is
  fuzzy-matched (case-insensitive, punctuation-stripped) against the real
  transcript word timings — pulling cut points to **~0.01 s precision**.
- **Cost-aware, quality-gated routing.** Expensive Sora generation is tried
  first, each clip is graded by a Gemini evaluator, `REGENERATE` retries, and
  `USE_FALLBACK` automatically demotes to free Pexels stock — with estimated
  dollar savings tracked per run.
- **Audio mastering done in the right order.** The voice is normalized to
  −14 LUFS *first*, then SFX are mixed in at a fixed relative level with
  `amix:normalize=0` — deliberately avoiding a second normalization pass that
  would re-trigger the limiter and squash the speech.
- **Content-aware sidechain ducking.** Background music is ducked under the
  voice with FFmpeg `sidechaincompress`, using per-energy presets so a calm clip
  and a high-energy clip duck differently.
- **EMA-smoothed face tracking.** Per-frame MediaPipe detections are smoothed
  with an exponential moving average to mimic a real camera operator and kill
  jitter, with graceful fallback to the last known position / center crop.
- **Deterministic safety nets over the LLM.** Spacing rules, zoom/segment
  overlap removal, and frame-boundary snapping *correct* the model's output in
  code rather than hoping the prompt was obeyed.
- **Graceful degradation everywhere.** Every external dependency (Gemini, Sora,
  Pexels, Freesound, FFmpeg, fonts, LUTs) has a fallback, so the pipeline
  produces *something* even when a service is unavailable.

See **[docs/architecture.md](docs/architecture.md)** for the full, stage-by-stage
technical breakdown.

---

## Tech stack

**Python 3.10+** · **Pydantic** (typed domain models) · **Google Gemini**
(`google-genai`) · **OpenAI Sora 2** · **Pexels** · **Freesound** ·
**MediaPipe** · **OpenCV** · **Pillow** · **MoviePy** · **FFmpeg/ffprobe**
(`loudnorm`, `lut3d`, `sidechaincompress`, `amix`).

## Project structure

```
reelforge/
├── cli.py              # orchestrator — drives all 10 stages
├── config.py           # environment-based settings (no hardcoded secrets)
├── models.py           # shared Pydantic domain models
├── ingest/             # load transcript + video -> ClipData (pluggable backend)
│   ├── source.py
│   └── transcript_loader.py
├── analysis/           # Gemini "Director": segments, zoom, emphasis
│   └── director.py
├── routing/            # "Brain": Sora / stock routing + quality gate
│   ├── router.py
│   ├── sora_generator.py
│   └── stock_fetcher.py
├── effects/            # kinetic captions + face-tracked zoom
│   ├── captions.py
│   └── zoom.py
├── compose/            # stitching + audio mastering + color + music
│   ├── stitcher.py
│   ├── audio.py
│   ├── color.py
│   └── music.py
└── quality/            # Gemini quality evaluation
    └── evaluator.py

assets/luts/            # sample cinematic color LUT
samples/                # synthetic sample transcript for a runnable demo
docs/                   # architecture deep-dive
tests/                  # self-contained unit tests (no network required)
```

## Getting started

```bash
# 1. Install dependencies (FFmpeg must also be on your PATH)
pip install -r requirements.txt
#   ...or install as a package:  pip install -e .

# 2. Configure credentials (all optional; missing keys -> stage skipped/fallback)
cp .env.example .env        # then edit .env with your keys

# 3. Add a source video named input.mp4 in the project root

# 4. Run the pipeline
python -m reelforge --clip_id demo-001
#   ...or, if installed:  reelforge --clip_id demo-001
```

Useful flags: `--skip-zoom`, `--skip-captions`, `--skip-audio`, `--skip-color`,
`--skip-music`, `--skip-evaluation`, `--color-preset {cinematic_warm,cinematic_cool,vibrant,vintage,neutral}`,
`--music-energy {low,medium,high}`.

### Run the tests

```bash
python -m unittest discover -s tests -v
```

The included tests exercise the transcript model, the ingest layer, caption
chunking, and routing math using synthetic fixtures — no network or API keys
needed.

## Notes

- **FFmpeg** is required for stages 6–9 and must be installed separately.
- No media, keys, or proprietary data ship with this repo. The ingest layer is a
  swappable adapter (`ClipSource`) that defaults to local files; point it at your
  own backend by overriding its resolution hooks.

## License

[MIT](LICENSE)
