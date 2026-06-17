# ReelForge — Design Notes

ReelForge turns a single talking-head clip plus its word-level transcript into a
polished, captioned, color-graded, music-scored 9:16 vertical reel. The pipeline
is a linear orchestrator (`reelforge/cli.py`) that drives ten individually
skippable stages, passing typed Pydantic models between them. Every external
dependency (Gemini, Sora 2, Pexels, Freesound, FFmpeg) has a fallback so a
missing key degrades quality rather than crashing the run.

## Architecture / data flow

```mermaid
flowchart TD
    A["input.mp4 + word-level transcript<br/>(samples/sample_transcript.json)"] --> B["1 - Ingest<br/>ClipSource -> ClipData"]
    B --> C["2 - Analysis: The Director<br/>VideoAnalyzer (Gemini 3 Pro)"]

    C -->|"upload once, 3 passes"| C1["Pass 1: B-roll segments<br/>+ anchor-word snapping"]
    C -->|reuse file handle| C2["Pass 2: zoom events"]
    C -->|reuse file handle| C3["Pass 3: emphasis words"]

    C1 --> D["3 - Routing: The Brain<br/>AssetRouter"]
    D -->|sora_cinematic| D1["Sora 2 -> Gemini quality gate<br/>PASS / REGENERATE / USE_FALLBACK"]
    D -->|stock_broll| D2["Pexels stock fetch"]
    D -->|zoom_only / text_emphasis| D3["internal engines (no asset)"]
    D1 -.->|demote| D2

    B --> E["4 - Zoom engine<br/>MediaPipe + OpenCV, EMA smoothing"]
    C2 --> E
    C3 --> F["5 - Caption engine<br/>Pillow kinetic typography"]

    E --> G["6 - Stitch<br/>MoviePy CompositeVideoClip"]
    F --> G
    D1 --> G
    D2 --> G

    G --> H["7 - Audio mastering<br/>FFmpeg loudnorm -14 LUFS + SFX amix"]
    H --> I["8 - Color grade<br/>FFmpeg lut3d (.cube preset)"]
    I --> J["9 - Music<br/>Gemini classify -> Freesound -> sidechaincompress duck"]
    J --> K["10 - Quality eval: QA<br/>Gemini scores 6 dimensions, pass if avg >= 75"]
    K --> L["Final 9:16 reel + quality report"]
```

## Deep dive: the talking-head -> 9:16 reel post-production pipeline

**The problem.** A raw speaker clip is the wrong shape (usually 16:9 or square),
visually static, silent of any production polish, and inaccessible without
captions. Manually re-framing every shot onto the speaker, animating captions to
word-level timing, color-matching disparate sources, and mixing music under the
voice is hours of editor work per minute of footage. ReelForge's post-production
stages (4–9) automate exactly that, while keeping every effect deterministic and
frame-accurate so the result looks deliberate, not algorithmic.

**Face-tracking crop / digital zoom (`effects/zoom.py`).** The `ZoomEngine`
reads the source frame-by-frame with OpenCV and runs MediaPipe face detection
(`model_selection=1`, the full-range model) on each RGB frame, taking the most
confident detection's bounding-box center as a normalized `(center_x, center_y)`.
The naive approach — crop tightly around each per-frame detection — produces a
jittery, nauseating "camera." The fix is an exponential moving average:
`smoothed = alpha*raw + (1-alpha)*prev` with a default `alpha=0.3`, which lags
the crop center behind the raw signal just enough to read like a human operator
holding the shot. `apply_zoom` then performs the punch-in as a pure
crop-and-resize: it carves out a `w/zoom × h/zoom` window centered on the
smoothed face position, clamps it to the frame edges, and `cv2.resize`s back to
full resolution. When a frame has no detection it reuses the last valid position
(confidence 0.0); if MediaPipe is unavailable entirely, it falls back to a fixed
`(0.5, 0.4)` center crop. Because OpenCV's `VideoWriter` drops audio, the engine
writes a silent intermediate and re-merges the original audio track via MoviePy.

**Kinetic captions (`effects/captions.py`).** The `CaptionEngine` chunks the
transcript into display groups using three rules — max 4 words, max 2.0s span,
or a grammar break when the previous word ends in `.!?,` — so lines never overrun
the reader. Each chunk is rendered with Pillow onto a transparent 720×1280 RGBA
canvas: words are measured with `textbbox`, centered as a row, and drawn with a
4px black stroke for legibility over any background. Emphasis words (flagged by
the Director) render larger and in bright yellow. Captions sit at 78% of frame
height, inside the 9:16 safe zone that platform UI chrome would otherwise cover.

**Color / LUT grading (`compose/color.py`).** Sources are heterogeneous — phone
footage, Sora clips, Pexels stock — so the `ColorGrader` unifies them by applying
a single `.cube` LUT via FFmpeg's `lut3d` filter at CRF 23. Preset names map to
files in `assets/luts/`; if a requested preset's LUT is missing, `create_sample_lut`
synthesizes a 17³ LUT procedurally (warm/cool/vintage channel curves) so the
stage still produces a graded look without shipping proprietary LUTs.

**Assembly (`compose/stitcher.py`).** The stitcher composites bottom-to-top:
zoomed base video, then B-roll clips with their `transition_in`/`transition_out`
effects (cut/fade/crossfade/swipe, durations from `TransitionType.DURATIONS`),
then caption `ImageClip`s. Every start/end time is run through `_snap_to_frame`
(`round(t*fps)/fps`) so overlays land on exact frame boundaries, and the original
audio is reattached to the composite. Audio mastering (`compose/audio.py`) then
normalizes the voice to −14 LUFS *before* mixing SFX at a fixed −20 dB relative
level with `amix:normalize=0`; music (`compose/music.py`) ducks under speech with
`sidechaincompress` keyed on the voice.

**The key trade-off.** Zoom is implemented as a *digital* crop-and-resize rather
than true optical reframing or AI outpainting. Punching in throws away pixels and
upscales the remainder, so every zoom costs resolution — a deliberate choice that
buys a fully offline, dependency-light, deterministic "camera operator" (just
OpenCV + MediaPipe) instead of a heavier, non-deterministic model. The EMA's
single `alpha` knob is the lever: low values smooth aggressively but make the
crop sluggish to follow fast head movement; high values track tightly but
reintroduce jitter. ReelForge favors smoothness, accepting some tracking lag and
a modest resolution hit as the price of a stable, reproducible result.