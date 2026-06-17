# ReelForge — Architecture

This document explains how ReelForge turns a single speaker clip into a finished
9:16 reel, stage by stage. It is written to be read top-to-bottom: each stage
consumes the previous stage's output and adds one layer of polish.

## Design principles

1. **Typed data flows.** Every artifact passed between stages is a Pydantic
   model (`reelforge/models.py`). The contract is explicit and validated.
2. **Stages are independent and skippable.** The orchestrator (`reelforge/cli.py`)
   runs ten stages in order; any can be disabled with a `--skip-*` flag.
3. **Graceful degradation over hard failure.** Every external dependency has a
   fallback. A missing key, service, font, or LUT downgrades quality; it does
   not crash the run.
4. **Correct the LLM in code.** The model proposes; deterministic post-processing
   (timing snapping, spacing rules, overlap removal, frame snapping) disposes.

## Domain models (`reelforge/models.py`)

| Model | Role |
|-------|------|
| `WordTimestamp` | A single spoken word with `start_time`/`end_time` and an `is_emphasis` flag |
| `TranscriptData` | The full word-level transcript; helpers for ranges + emphasis marking |
| `ClipData` | The ingest output: context text, transcript, video path, duration |
| `MontageSegment` | A planned B-roll moment: time range, visual description, `visual_type`, transitions, `anchor_word` |
| `ZoomEvent` | A camera move (`punch_in` / `punch_out` / `slow_push`) with intensity |
| `EmphasisWord` | A word to highlight visually |
| `EnrichedAnalysis` | The Director's combined output (segments + zooms + emphasis) |
| `RoutedAsset` / `RoutingSummary` | A realized segment + per-run routing/cost analytics |
| `ClipEvaluation` / `QualityReport` | Per-clip grade and final six-dimension reel score |
| `AudioProcessingResult` / `ColorGradingResult` / `MusicProcessingResult` | Post-production results |

---

## Stage 1 — Ingest (`reelforge/ingest/`)

`ClipSource.load(clip_id)` assembles a `ClipData`: it resolves a transcript
source and a video path, loads the word-level transcript via `TranscriptLoader`,
derives the context text, and computes duration (explicit value, else the last
word's `end_time`, else a 60 s default).

`ClipSource` is a **swappable adapter**. The default reads from the local
filesystem; to back it with a database + object store, subclass it and override
`_resolve_transcript_source` / `_resolve_video_path`. `TranscriptLoader` accepts
a local path or an `http(s)` URL and tolerates malformed word entries by skipping
them. If the transcript can't be loaded at all, a basic (timing-free) transcript
keeps the pipeline alive.

## Stage 2 — Analysis: "The Director" (`reelforge/analysis/director.py`)

`VideoAnalyzer.analyze_video()` uploads the video to the Gemini Files API **once**
(with retry + `ACTIVE`-state polling) and reuses the handle across three passes:

- **Segments** — 3–5 four-second `MontageSegment`s, each with a `visual_type`
  (`sora_cinematic` / `stock_broll` / `zoom_only` / `text_emphasis`), an
  `anchor_word`, transitions, and a stock search query. `_snap_to_word_timing`
  fuzzy-matches the anchor word to the real transcript timing; `_enforce_segment_spacing`
  applies the 4 s duration and minimum spacing.
- **Zoom events** — 4–8 `ZoomEvent`s, constrained to a minimum spacing and kept
  off of B-roll ranges (`_enforce_zoom_constraints`).
- **Emphasis words** — 8–15 `EmphasisWord`s; `_apply_emphasis_to_transcript`
  flips `WordTimestamp.is_emphasis` on the matching words.

Output: an `EnrichedAnalysis`.

> **Why one upload, three passes?** Uploading once and prompting three times is
> dramatically cheaper and faster than three uploads, and keeps each prompt
> focused on a single job (better, more reliable structured output).

## Stage 3 — Routing: "The Brain" (`reelforge/routing/`)

`AssetRouter.route_segments()` decides, per segment, the cheapest source that
meets the bar:

- **`sora_cinematic`** → `VisualGenerator` calls **Sora 2** (720×1280, 4 s),
  polls, downloads, then `VisualEvaluator.evaluate_sora_clip()` grades it.
  `REGENERATE` retries up to a cap; `USE_FALLBACK` demotes to stock.
- **`stock_broll`** → `StockFetcher` searches **Pexels** for portrait footage,
  scoring candidates by orientation/duration/resolution, and downloads the best.
- **`zoom_only` / `text_emphasis`** → no external asset; handled later by the
  zoom and caption engines.

A `RoutingSummary` records how many segments used each source and the estimated
dollars saved by routing to free stock instead of Sora.

## Stage 4 — Zoom engine (`reelforge/effects/zoom.py`)

`ZoomEngine` reads the base video frame-by-frame through **MediaPipe** face
detection, normalizes the face-center coordinates, and smooths them with an
**exponential moving average** (`alpha = 0.3`) to imitate a steady camera
operator. `apply_zoom` crops around the smoothed face center and resizes back to
720×1280; original audio is re-attached afterward. No face detected → center crop.

## Stage 5 — Caption engine (`reelforge/effects/captions.py`)

`CaptionEngine` groups words into readable chunks (≤ 4 words, ≤ 2 s span, broken
at punctuation) and renders each chunk to a transparent RGBA frame with **Pillow**:
bold font, black stroke outline for legibility, white body text, and emphasized
words drawn larger and in color. Output: `(image, start_time, end_time)` tuples.

## Stage 6 — Stitch (`reelforge/compose/stitcher.py`)

`VideoStitcher.stitch_video()` composites three layers with **MoviePy** (v1/v2
compatible):

1. base speaker video (resized to 720×1280),
2. routed B-roll clips — frame-snapped, trimmed, muted, with `transition_in/out`
   (cut / fade / crossfade / custom swipe implemented via eased `with_position`),
3. caption image clips at frame-precise timing.

All start/end times are snapped to exact frame boundaries (`round(t*fps)/fps`)
and sub-2-frame captions are dropped to eliminate flicker. Exports H.264 + AAC.

## Stage 7 — Audio mastering (`reelforge/compose/audio.py`)

`AudioEngine.process_pipeline()` normalizes the voice to **−14 LUFS** (EBU R128)
with FFmpeg `loudnorm` **first**, then injects transition SFX at a fixed −20 dB
relative level using `amix:normalize=0`. Doing normalization before mixing — and
disabling amix's own normalization — prevents a second limiter pass from
squashing the speech.

## Stage 8 — Color grade (`reelforge/compose/color.py`)

`ColorGrader.apply_preset()` maps a preset name to a `.cube` LUT and applies it
with FFmpeg `lut3d`. `create_sample_lut()` procedurally generates 17×17×17 LUTs
(warm / cool / vibrant / vintage) so the project ships a working grade without
bundling large LUT binaries. `neutral` skips grading.

## Stage 9 — Music (`reelforge/compose/music.py`)

`MusicEngine.add_background_music()`:

1. `MusicClassifier` asks Gemini for mood / genre / energy / tempo + search
   queries derived from the transcript;
2. `FreesoundFetcher` pulls a Creative-Commons track (falling back to bundled
   audio);
3. `AudioDucker` mixes it under the voice with FFmpeg `sidechaincompress`, using
   energy-specific threshold/ratio/attack/release presets so the music dips
   automatically whenever the speaker talks.

## Stage 10 — Quality evaluation: "QA" (`reelforge/quality/evaluator.py`)

`VisualEvaluator.evaluate_final_output()` uploads the finished reel to Gemini and
scores six dimensions — overall, caption sync, B-roll relevance, transition
quality, engagement, audio — producing a `QualityReport` with concrete issues and
recommendations. The reel "passes" when the average of the key scores ≥ 75. The
same evaluator powers the per-clip Sora grading in Stage 3
(`PASS` / `REGENERATE` / `USE_FALLBACK`).

---

## Extending ReelForge

- **Swap the data backend:** subclass `ClipSource` (Stage 1) — nothing downstream
  changes.
- **Add a B-roll source:** add a branch in `AssetRouter` and a fetcher alongside
  `StockFetcher`.
- **Add a color look:** drop a `.cube` file in `assets/luts/` or extend
  `create_sample_lut`.
- **Tune the edit:** the Director's spacing/zoom/emphasis constraints live in
  `director.py` and are pure functions over the model output.
