"""
Enhanced Video Analyzer

This module transforms the analyzer from a simple "clip finder" into a comprehensive
"Director" that performs multi-stage analysis to control the entire visual rhythm.

Three Stages:
1. Segment Identification - Find best moments for B-roll overlays
2. Zoom Event Identification - Identify camera movement moments (punch_in, punch_out, slow_push)
3. Emphasis Word Extraction - Find high-impact words for visual emphasis
"""

import os
import json
import time
from typing import List, Optional

from reelforge.models import (
    AnalysisResult,
    MontageSegment,
    ClipData,
    TranscriptData,
    ZoomEvent,
    ZoomType,
    EmphasisWord,
    EnrichedAnalysis,
    VisualType,
)

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    print("Warning: 'google-genai' library not installed. Please install it to use Gemini.")


class VideoAnalyzer:
    """
    Enhanced Video Analyzer - The "Director"

    Performs comprehensive multi-stage analysis:
    - Stage 1: Segment identification for B-roll overlays
    - Stage 2: Zoom event identification for camera movements
    - Stage 3: Emphasis word extraction for visual highlights
    """

    def __init__(self):
        self.api_key = os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            print("Warning: GEMINI_API_KEY not found in environment variables.")

        if genai and self.api_key:
            self.client = genai.Client(api_key=self.api_key)
        else:
            self.client = None

        # Configuration
        self.model_name = "gemini-3-pro-preview"  # Using Gemini 3 Pro
        self.min_zoom_spacing = 3.0  # Minimum seconds between zoom events
        self.min_segment_spacing = 5.0  # Minimum seconds between B-roll segments

    def analyze_video(self, clip_data: ClipData) -> EnrichedAnalysis:
        """
        Main entry point - performs comprehensive 3-stage analysis.

        Args:
            clip_data: Complete clip data with video path and transcript

        Returns:
            EnrichedAnalysis with segments, zoom_events, and emphasis_words
        """
        print("\n" + "=" * 70)
        print("ENHANCED VIDEO ANALYSIS (The Director)")
        print("=" * 70)
        print(f"Video path: {clip_data.video_path}")
        print(f"Clip ID: {clip_data.clip_id}")
        print(f"Duration: {clip_data.duration:.2f}s")
        print(f"Word count: {len(clip_data.transcript.words)} words")

        if not self.client:
            raise Exception("Gemini API Key not configured.")

        # Upload video once, reuse for all stages
        video_file = self._upload_video(clip_data.video_path)

        # Stage 1: Segment Identification
        print("\n" + "-" * 70)
        print("STAGE 1: Segment Identification (B-Roll Moments)")
        print("-" * 70)
        segments = self._identify_segments(video_file, clip_data.transcript)

        # Stage 2: Zoom Event Identification
        print("\n" + "-" * 70)
        print("STAGE 2: Zoom Event Identification (Camera Operator)")
        print("-" * 70)
        zoom_events = self._identify_zoom_events(video_file, clip_data.transcript, segments)

        # Stage 3: Emphasis Word Extraction
        print("\n" + "-" * 70)
        print("STAGE 3: Emphasis Word Extraction (Hype Man)")
        print("-" * 70)
        emphasis_words = self._extract_emphasis_words(video_file, clip_data.transcript, segments)

        # Apply emphasis to transcript words
        self._apply_emphasis_to_transcript(clip_data.transcript, emphasis_words)

        # Build final result
        result = EnrichedAnalysis(
            segments=segments,
            zoom_events=zoom_events,
            emphasis_words=emphasis_words
        )

        # Print summary
        self._print_analysis_summary(result)

        return result

    def _upload_video(self, video_path: str) -> object:
        """Upload video to Gemini API with retry logic."""
        print("\n📤 Uploading video to Gemini API...")
        file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
        print(f"   File size: {file_size_mb:.2f} MB")

        max_retries = 3
        for attempt in range(max_retries):
            try:
                video_file = self.client.files.upload(file=video_path)
                print(f"   ✅ Upload successful! File URI: {video_file.uri}")
                break
            except Exception as e:
                print(f"   ❌ Upload attempt {attempt + 1}/{max_retries} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2 * (attempt + 1))
                else:
                    raise e

        # Wait for file to be processed
        print("\n⏳ Waiting for video to be processed...")
        start_wait = time.time()
        while video_file.state.name != "ACTIVE":
            elapsed = int(time.time() - start_wait)
            print(f"   File state: {video_file.state.name} (waiting {elapsed}s)")
            time.sleep(5)
            video_file = self.client.files.get(name=video_file.name)

        print(f"   ✅ File is ACTIVE (total wait: {int(time.time() - start_wait)}s)")
        return video_file

    def _identify_segments(
        self, video_file: object, transcript: TranscriptData
    ) -> List[MontageSegment]:
        """
        Stage 1: Identify the best moments for B-roll overlays.

        Now includes visual_type classification for routing.
        Added transition types and anchor words for precise timing.
        """
        print("\n🎬 Analyzing for B-roll segment opportunities...")

        transcript_text = transcript.get_text()

        # Build detailed word timing list for precise anchoring
        word_timing_list = []
        for i, word in enumerate(transcript.words):
            word_timing_list.append(f"[{word.start_time:.2f}s] {word.word}")

        prompt = f"""You are an expert video editor specializing in highly engaging short-form content for TikTok, Instagram Reels, and YouTube Shorts.

Analyze this video and transcript to identify moments where visual montages (B-roll overlays) should be inserted to maximize engagement.

TRANSCRIPT:
{transcript_text}

WORD-LEVEL TIMING (for precise cut placement):
{chr(10).join(word_timing_list)}

TASK:
Identify 3-5 precise timestamp ranges for montage overlays.

CRITICAL - PRECISE TIMING:
The start_time MUST match EXACTLY when a specific word begins. Use the word timing list above.
For example, if you want B-roll to appear when the speaker says "money", find "[12.45s] money"
and use start_time: 12.45 (not 12.0 or 13.0).

Specify an "anchor_word" - the exact word that triggers this B-roll cut.

MONTAGE REQUIREMENTS:
1. Duration: Each montage must be EXACTLY 4 seconds long
2. Spacing: Montages must be at least {self.min_segment_spacing} seconds apart
3. Alignment: Match transcript moments discussing concepts, actions, or emotions
4. Visual Style: 9:16 portrait format using:
   - Stock footage (cinematic b-roll, action shots)
   - Retro graphics (Windows XP interfaces, error popups, vintage overlays)
   - Dynamic text overlays with keywords
   - Archival photos or relevant imagery

5. Specificity: Each description must include:
   - Shot type (close-up, wide shot, aerial, etc.)
   - Subject/action (what is happening)
   - Setting/environment
   - Lighting/mood (golden hour, neon, dramatic)
   - Style (cinematic, retro, modern, minimalist)

VISUAL TYPE CLASSIFICATION:
- "sora_cinematic": Complex scenes, abstract metaphors, specific actions not found in stock
- "stock_broll": Generic, literal concepts easily found in stock footage
- "zoom_only": No video overlay needed - speaker's moment is powerful enough
- "text_emphasis": Large kinetic text graphic instead of video

TRANSITION TYPES (how the B-roll enters and exits):
Choose appropriate transitions for each segment:

transition_in (how B-roll ENTERS):
- "cut": Hard cut, instant (best for energetic moments, surprise reveals)
- "fade": Fade from black (good for topic shifts, dramatic moments)
- "crossfade": Dissolve blend (smooth, professional, passage of time)
- "swipe_left" / "swipe_right": Push transition (dynamic, social media style)
- "swipe_up" / "swipe_down": Vertical push (works great for 9:16 format)

transition_out (how B-roll EXITS back to speaker):
- Same options as above
- Often use matching or complementary transitions

TRANSITION GUIDELINES:
- Use "cut" for fast-paced, energetic content (most common)
- Use "crossfade" for emotional or contemplative moments
- Use "swipe" for dynamic, modern social media feel
- Match transition to the ENERGY of the moment

OUTPUT FORMAT: JSON with segments array containing:
- start_time (float, precise to 0.01s - MUST match word timing)
- end_time (float, = start_time + 4.0)
- visual_description (string)
- reasoning (string)
- visual_type (string: "sora_cinematic" | "stock_broll" | "zoom_only" | "text_emphasis")
- stock_search_query (string, optional - for stock_broll types)
- transition_in (string: "cut" | "fade" | "crossfade" | "swipe_left" | "swipe_right" | "swipe_up" | "swipe_down")
- transition_out (string: same options as transition_in)
- anchor_word (string: the specific word that triggers this B-roll)"""

        # Enhanced schema with visual_type, transitions, and anchor_word
        segment_schema = {
            "type": "object",
            "properties": {
                "segments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "start_time": {"type": "number"},
                            "end_time": {"type": "number"},
                            "visual_description": {"type": "string"},
                            "reasoning": {"type": "string"},
                            "visual_type": {
                                "type": "string",
                                "enum": ["sora_cinematic", "stock_broll", "zoom_only", "text_emphasis"]
                            },
                            "stock_search_query": {"type": "string"},
                            "transition_in": {
                                "type": "string",
                                "enum": ["cut", "fade", "crossfade", "swipe_left", "swipe_right", "swipe_up", "swipe_down"]
                            },
                            "transition_out": {
                                "type": "string",
                                "enum": ["cut", "fade", "crossfade", "swipe_left", "swipe_right", "swipe_up", "swipe_down"]
                            },
                            "anchor_word": {"type": "string"}
                        },
                        "required": ["start_time", "end_time", "visual_description", "reasoning", "visual_type", "transition_in", "transition_out", "anchor_word"]
                    }
                }
            },
            "required": ["segments"]
        }

        response = self.client.models.generate_content(
            model=self.model_name,
            contents=[
                types.Content(
                    parts=[
                        types.Part(text=prompt),
                        types.Part(
                            file_data=types.FileData(
                                file_uri=video_file.uri, mime_type=video_file.mime_type
                            )
                        ),
                    ]
                )
            ],
            config={
                "response_mime_type": "application/json",
                "response_schema": segment_schema,
            },
        )

        try:
            data = json.loads(response.text)
            raw_segments = data.get("segments", [])

            # Convert to MontageSegment objects with visual_type, transitions, anchor_word
            segments = []
            for seg_data in raw_segments:
                try:
                    # Snap start_time to exact word timing if anchor_word provided
                    start_time = float(seg_data["start_time"])
                    anchor_word = seg_data.get("anchor_word", "")

                    if anchor_word:
                        # Find exact word timing for precision
                        snapped_time = self._snap_to_word_timing(
                            transcript, anchor_word, start_time
                        )
                        if snapped_time is not None:
                            start_time = snapped_time

                    segment = MontageSegment(
                        start_time=round(start_time, 2),  # Precision to 0.01s
                        end_time=round(start_time + 4.0, 2),  # Enforce 4s duration
                        visual_description=seg_data["visual_description"],
                        reasoning=seg_data["reasoning"],
                        visual_type=seg_data.get("visual_type", "stock_broll"),
                        stock_search_query=seg_data.get("stock_search_query"),
                        transition_in=seg_data.get("transition_in", "cut"),
                        transition_out=seg_data.get("transition_out", "cut"),
                        anchor_word=anchor_word
                    )
                    segments.append(segment)
                except (ValueError, KeyError) as e:
                    print(f"   ⚠️ Skipping invalid segment: {e}")

            # Post-process: enforce spacing constraints
            segments = self._enforce_segment_spacing(segments)

            # Count by visual type
            type_counts = {}
            for seg in segments:
                vtype = seg.visual_type or "unknown"
                type_counts[vtype] = type_counts.get(vtype, 0) + 1

            print(f"\n✅ Identified {len(segments)} B-roll segments:")
            for i, seg in enumerate(segments, 1):
                vtype_emoji = {
                    "sora_cinematic": "🎬",
                    "stock_broll": "📦",
                    "zoom_only": "🔍",
                    "text_emphasis": "📝"
                }.get(seg.visual_type, "❓")
                print(f"   {i}. [{seg.start_time:.2f}s → {seg.end_time:.2f}s] {vtype_emoji} {seg.visual_type}")
                print(f"      Anchor: \"{seg.anchor_word}\" | Transitions: {seg.transition_in} → {seg.transition_out}")
                print(f"      {seg.visual_description[:50]}...")
                if seg.stock_search_query:
                    print(f"      Stock query: \"{seg.stock_search_query}\"")

            print(f"\n   Visual Type Distribution:")
            for vtype, count in type_counts.items():
                print(f"      {vtype}: {count}")

            return segments

        except Exception as e:
            print(f"\n❌ Error parsing segment response: {e}")
            import traceback
            traceback.print_exc()
            return []

    def _snap_to_word_timing(
        self, transcript: TranscriptData, anchor_word: str, approximate_time: float
    ) -> Optional[float]:
        """
        Find the exact start time of a word in the transcript.

        Uses fuzzy matching to find the word closest to the approximate time.
        Returns the precise start_time of that word.
        """
        anchor_clean = anchor_word.lower().strip('.,!?;:\'"')

        best_match = None
        best_distance = float('inf')

        for word in transcript.words:
            word_clean = word.word.lower().strip('.,!?;:\'"')

            if word_clean == anchor_clean:
                distance = abs(word.start_time - approximate_time)
                if distance < best_distance:
                    best_distance = distance
                    best_match = word.start_time

        if best_match is not None and best_distance < 5.0:  # Within 5 seconds
            if best_distance > 0.1:
                print(f"   📍 Snapped '{anchor_word}' from {approximate_time:.2f}s → {best_match:.2f}s")
            return best_match

        return None

    def _identify_zoom_events(
        self,
        video_file: object,
        transcript: TranscriptData,
        segments: List[MontageSegment],
    ) -> List[ZoomEvent]:
        """
        Stage 2: Identify moments for camera zoom movements.

        Zoom Types:
        - punch_in: Quick zoom toward speaker (emphasis, bold claims, emotional peaks)
        - punch_out: Quick zoom out (reset after intense moment)
        - slow_push: Gradual zoom in (building intensity over time)
        """
        print("\n📹 Analyzing for zoom event opportunities...")

        transcript_text = transcript.get_text()

        # Build segment exclusion info
        segment_times = ", ".join(
            [f"[{s.start_time:.1f}s-{s.end_time:.1f}s]" for s in segments]
        )

        prompt = f"""You are a cinematographer analyzing a speaker video for dynamic camera movements.

Identify 4-8 moments for camera zoom movements to enhance visual engagement.

TRANSCRIPT:
{transcript_text}

B-ROLL SEGMENTS (avoid zooms during these times):
{segment_times if segment_times else "None"}

ZOOM TYPES:
1. "punch_in" - Quick zoom toward speaker
   - Use for: Bold claims, key revelations, emotional peaks, important statements
   - Creates emphasis and draws viewer attention

2. "punch_out" - Quick zoom away from speaker
   - Use for: Reset after intense moment, breathing room, transition
   - Creates relief and perspective shift

3. "slow_push" - Gradual creeping zoom in
   - Use for: Building intensity, creating tension, drawing viewer deeper
   - Works over longer phrases

RULES:
1. Space zooms at least {self.min_zoom_spacing} seconds apart
2. Do NOT place zooms during B-roll segments (they won't be visible)
3. punch_in on emotional peaks and key revelations
4. punch_out after intense moments to "reset"
5. slow_push for building anticipation

OUTPUT FORMAT: JSON array with objects containing:
- timestamp: float (seconds when zoom should start)
- zoom_type: "punch_in" | "punch_out" | "slow_push"
- intensity: float (1.0 to 1.5, where 1.2 is standard)
- reasoning: string (why this moment deserves a zoom)"""

        # Define schema for zoom events
        zoom_schema = {
            "type": "object",
            "properties": {
                "zoom_events": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "timestamp": {"type": "number"},
                            "zoom_type": {
                                "type": "string",
                                "enum": ["punch_in", "punch_out", "slow_push"],
                            },
                            "intensity": {"type": "number"},
                            "reasoning": {"type": "string"},
                        },
                        "required": ["timestamp", "zoom_type", "intensity"],
                    },
                }
            },
            "required": ["zoom_events"],
        }

        response = self.client.models.generate_content(
            model=self.model_name,
            contents=[
                types.Content(
                    parts=[
                        types.Part(text=prompt),
                        types.Part(
                            file_data=types.FileData(
                                file_uri=video_file.uri, mime_type=video_file.mime_type
                            )
                        ),
                    ]
                )
            ],
            config={
                "response_mime_type": "application/json",
                "response_schema": zoom_schema,
            },
        )

        try:
            data = json.loads(response.text)
            raw_events = data.get("zoom_events", [])

            # Convert to ZoomEvent objects
            zoom_events = []
            for event in raw_events:
                try:
                    zoom_events.append(
                        ZoomEvent(
                            timestamp=float(event["timestamp"]),
                            zoom_type=ZoomType(event["zoom_type"]),
                            intensity=min(1.5, max(1.0, float(event.get("intensity", 1.2)))),
                            reasoning=event.get("reasoning", ""),
                        )
                    )
                except (ValueError, KeyError) as e:
                    print(f"   ⚠️ Skipping invalid zoom event: {e}")

            # Post-process: enforce spacing and avoid segment overlap
            zoom_events = self._enforce_zoom_constraints(zoom_events, segments)

            print(f"\n✅ Identified {len(zoom_events)} zoom events:")
            for i, event in enumerate(zoom_events, 1):
                print(
                    f"   {i}. [{event.timestamp:.1f}s] {event.zoom_type.value} "
                    f"(intensity: {event.intensity:.2f})"
                )
                if event.reasoning:
                    print(f"      → {event.reasoning[:50]}...")

            return zoom_events

        except Exception as e:
            print(f"\n❌ Error parsing zoom events: {e}")
            return []

    def _extract_emphasis_words(
        self,
        video_file: object,
        transcript: TranscriptData,
        segments: List[MontageSegment],
    ) -> List[EmphasisWord]:
        """
        Stage 3: Extract high-impact words for visual emphasis.

        These words will be highlighted (e.g., yellow text, larger font)
        in the caption engine.
        """
        print("\n🎯 Analyzing for emphasis words...")

        # Build word list with indices and timestamps
        word_list = []
        for i, word in enumerate(transcript.words):
            word_list.append(f"{i}:{word.word}({word.start_time:.2f}s)")

        transcript_text = transcript.get_text()

        prompt = f"""You are a content strategist identifying high-impact words for visual emphasis in a short-form video.

TRANSCRIPT:
{transcript_text}

WORDS WITH INDICES AND TIMESTAMPS:
{', '.join(word_list[:100])}{'...' if len(word_list) > 100 else ''}

TASK:
Identify 8-15 high-impact words that should be visually emphasized (highlighted in yellow, larger font) when displayed as captions.

EMPHASIS CRITERIA:
1. Emotional peaks - Words that carry strong emotion
2. Key concepts - Important ideas, metrics, names
3. Action words - Powerful verbs that drive the narrative
4. Surprising elements - Unexpected terms that grab attention
5. Brand/person names - Important entities
6. Numbers/statistics - Quantitative impact

DO NOT EMPHASIZE:
- Common filler words (the, a, is, are, etc.)
- Connecting words (and, but, so, because)
- Words during B-roll segments (they won't be visible)

OUTPUT FORMAT: JSON array with objects containing:
- word: string (exact word from transcript)
- word_index: number (index from the word list above)
- start_time: number (word start time in seconds)
- end_time: number (word end time in seconds)
- emphasis_type: "highlight" | "scale" | "bold"
- reasoning: string (why this word should be emphasized)"""

        emphasis_schema = {
            "type": "object",
            "properties": {
                "emphasis_words": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "word": {"type": "string"},
                            "word_index": {"type": "integer"},
                            "start_time": {"type": "number"},
                            "end_time": {"type": "number"},
                            "emphasis_type": {
                                "type": "string",
                                "enum": ["highlight", "scale", "bold"],
                            },
                            "reasoning": {"type": "string"},
                        },
                        "required": ["word", "word_index", "start_time"],
                    },
                }
            },
            "required": ["emphasis_words"],
        }

        response = self.client.models.generate_content(
            model=self.model_name,
            contents=[
                types.Content(
                    parts=[
                        types.Part(text=prompt),
                        types.Part(
                            file_data=types.FileData(
                                file_uri=video_file.uri, mime_type=video_file.mime_type
                            )
                        ),
                    ]
                )
            ],
            config={
                "response_mime_type": "application/json",
                "response_schema": emphasis_schema,
            },
        )

        try:
            data = json.loads(response.text)
            raw_words = data.get("emphasis_words", [])

            # Convert to EmphasisWord objects and validate
            emphasis_words = []
            for item in raw_words:
                try:
                    word_index = int(item["word_index"])

                    # Validate index is in range
                    if 0 <= word_index < len(transcript.words):
                        actual_word = transcript.words[word_index]

                        # Check if word is during a B-roll segment
                        is_during_segment = any(
                            seg.start_time <= actual_word.start_time <= seg.end_time
                            for seg in segments
                        )

                        if not is_during_segment:
                            emphasis_words.append(
                                EmphasisWord(
                                    word=actual_word.word,
                                    word_index=word_index,
                                    start_time=actual_word.start_time,
                                    end_time=actual_word.end_time,
                                    emphasis_type=item.get("emphasis_type", "highlight"),
                                    reasoning=item.get("reasoning", ""),
                                )
                            )
                        else:
                            print(f"   ⚠️ Skipping '{actual_word.word}' (during B-roll)")

                except (ValueError, KeyError, IndexError) as e:
                    print(f"   ⚠️ Skipping invalid emphasis word: {e}")

            print(f"\n✅ Identified {len(emphasis_words)} emphasis words:")
            for word in emphasis_words[:10]:  # Show first 10
                print(f"   • '{word.word}' @ {word.start_time:.1f}s ({word.emphasis_type})")
            if len(emphasis_words) > 10:
                print(f"   ... and {len(emphasis_words) - 10} more")

            return emphasis_words

        except Exception as e:
            print(f"\n❌ Error parsing emphasis words: {e}")
            return []

    def _apply_emphasis_to_transcript(
        self, transcript: TranscriptData, emphasis_words: List[EmphasisWord]
    ) -> None:
        """Apply emphasis flags to the transcript's WordTimestamp objects."""
        emphasis_indices = {ew.word_index for ew in emphasis_words}

        for i, word in enumerate(transcript.words):
            if i in emphasis_indices:
                word.is_emphasis = True

        emphasized_count = sum(1 for w in transcript.words if w.is_emphasis)
        print(f"\n📝 Applied emphasis to {emphasized_count} words in transcript")

    def _enforce_segment_spacing(
        self, segments: List[MontageSegment]
    ) -> List[MontageSegment]:
        """Ensure segments are properly spaced."""
        if not segments:
            return []

        # Sort by start time
        sorted_segments = sorted(segments, key=lambda s: s.start_time)

        valid_segments = []
        last_end_time = -self.min_segment_spacing

        for seg in sorted_segments:
            # Enforce 4-second duration
            if seg.end_time - seg.start_time != 4.0:
                seg.end_time = seg.start_time + 4.0

            # Check spacing
            if seg.start_time >= last_end_time + self.min_segment_spacing:
                valid_segments.append(seg)
                last_end_time = seg.end_time
            else:
                print(f"   ⚠️ Skipping segment at {seg.start_time:.1f}s (too close to previous)")

        return valid_segments

    def _enforce_zoom_constraints(
        self, zoom_events: List[ZoomEvent], segments: List[MontageSegment]
    ) -> List[ZoomEvent]:
        """Ensure zoom events are properly spaced and don't overlap with segments."""
        if not zoom_events:
            return []

        # Sort by timestamp
        sorted_events = sorted(zoom_events, key=lambda z: z.timestamp)

        valid_events = []
        last_timestamp = -self.min_zoom_spacing

        for event in sorted_events:
            # Check if during a B-roll segment
            is_during_segment = any(
                seg.start_time <= event.timestamp <= seg.end_time for seg in segments
            )

            if is_during_segment:
                print(
                    f"   ⚠️ Skipping zoom at {event.timestamp:.1f}s (during B-roll segment)"
                )
                continue

            # Check spacing from previous zoom
            if event.timestamp >= last_timestamp + self.min_zoom_spacing:
                valid_events.append(event)
                last_timestamp = event.timestamp
            else:
                print(
                    f"   ⚠️ Skipping zoom at {event.timestamp:.1f}s (too close to previous)"
                )

        return valid_events

    def _print_analysis_summary(self, result: EnrichedAnalysis) -> None:
        """Print a comprehensive summary of the analysis."""
        print("\n" + "=" * 70)
        print("ANALYSIS COMPLETE - SUMMARY")
        print("=" * 70)
        print(f"\n📊 Results:")
        print(f"   • B-Roll Segments: {len(result.segments)}")
        print(f"   • Zoom Events: {len(result.zoom_events)}")
        print(f"   • Emphasis Words: {len(result.emphasis_words)}")

        # Zoom breakdown
        if result.zoom_events:
            zoom_types = {}
            for event in result.zoom_events:
                zoom_types[event.zoom_type.value] = zoom_types.get(event.zoom_type.value, 0) + 1
            print(f"\n   Zoom Breakdown:")
            for zoom_type, count in zoom_types.items():
                print(f"      - {zoom_type}: {count}")

        print("\n" + "=" * 70)

    # Legacy method for backward compatibility
    def analyze_video_legacy(self, clip_data: ClipData) -> AnalysisResult:
        """
        Legacy analyze method that returns just AnalysisResult.
        Use analyze_video() for the full EnrichedAnalysis.
        """
        enriched = self.analyze_video(clip_data)
        return AnalysisResult(segments=enriched.segments)
