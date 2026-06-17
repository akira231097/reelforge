from pydantic import BaseModel, Field
from typing import List, Optional

class WordTimestamp(BaseModel):
    """Represents a single word with precise timing."""
    word: str = Field(..., description="The spoken word")
    start_time: float = Field(..., description="Start time in seconds")
    end_time: float = Field(..., description="End time in seconds")
    is_emphasis: bool = Field(default=False, description="Whether this word should be emphasized")

class TranscriptData(BaseModel):
    """Rich transcript with word-level timestamps."""
    clip_id: str = Field(..., description="Clip identifier")
    words: List[WordTimestamp] = Field(..., description="List of words with timestamps")
    duration: float = Field(..., description="Total duration in seconds")

    model_config = {"arbitrary_types_allowed": True}

    def get_text(self) -> str:
        """Reconstruct full transcript text for LLM analysis."""
        return " ".join(w.word for w in self.words)

    def get_words_in_range(self, start_time: float, end_time: float) -> List[WordTimestamp]:
        """Get all words within a specific time range."""
        return [w for w in self.words if w.start_time >= start_time and w.end_time <= end_time]

    def mark_emphasis(self, word: str, start_time: float, end_time: float, tolerance: float = 0.5) -> bool:
        """
        Mark a word as emphasized based on word text and timing.

        Args:
            word: The word to mark (case-insensitive, strips punctuation)
            start_time: Expected start time
            end_time: Expected end time
            tolerance: Time tolerance in seconds for matching

        Returns:
            True if word was found and marked, False otherwise
        """
        # Clean the target word for matching
        target_word = word.lower().strip('.,!?;:\'"')

        for w in self.words:
            # Clean the transcript word for matching
            transcript_word = w.word.lower().strip('.,!?;:\'"')

            # Check if word matches and timing is close
            if transcript_word == target_word:
                if abs(w.start_time - start_time) <= tolerance:
                    w.is_emphasis = True
                    return True

        return False

    def mark_all_emphasis(self, emphasis_list: List) -> int:
        """
        Mark multiple words as emphasized.

        Args:
            emphasis_list: List of EmphasisWord objects

        Returns:
            Number of words successfully marked
        """
        count = 0
        for emphasis in emphasis_list:
            if self.mark_emphasis(emphasis.word, emphasis.start_time, emphasis.end_time):
                count += 1
        return count

class ClipData(BaseModel):
    """Complete clip data assembled by the ingest layer."""
    clip_id: str = Field(..., description="Clip ID")
    context: str = Field(..., description="Plain text context for the clip")
    transcript: TranscriptData = Field(..., description="Rich transcript with word-level timestamps")
    video_path: str = Field(..., description="Path to input video file")
    duration: float = Field(..., description="Video duration in seconds")

class TransitionType:
    """
    Video transition types for B-roll cuts.

    Based on film editing standards:
    - cut: Hard cut, instant transition (default, most common)
    - fade: Fade through black (0.3s default)
    - crossfade: Dissolve/crossfade between clips (0.5s default)
    - swipe_left: Push/wipe transition left
    - swipe_right: Push/wipe transition right
    - swipe_up: Push/wipe transition up
    - swipe_down: Push/wipe transition down
    """
    CUT = "cut"
    FADE = "fade"
    CROSSFADE = "crossfade"
    SWIPE_LEFT = "swipe_left"
    SWIPE_RIGHT = "swipe_right"
    SWIPE_UP = "swipe_up"
    SWIPE_DOWN = "swipe_down"

    # Duration defaults (in seconds)
    DURATIONS = {
        "cut": 0.0,
        "fade": 0.3,
        "crossfade": 0.5,
        "swipe_left": 0.4,
        "swipe_right": 0.4,
        "swipe_up": 0.4,
        "swipe_down": 0.4,
    }


class MontageSegment(BaseModel):
    start_time: float = Field(..., description="Start time of the segment in seconds (precise to 0.01s)")
    end_time: float = Field(..., description="End time of the segment in seconds (precise to 0.01s)")
    visual_description: str = Field(..., description="Detailed description of the visual to be generated")
    reasoning: str = Field(..., description="Why this visual is engaging and relevant at this moment")
    # Visual Type Classification
    visual_type: Optional[str] = Field(
        default=None,
        description="Type of visual: sora_cinematic, stock_broll, zoom_only, or text_emphasis"
    )
    stock_search_query: Optional[str] = Field(
        default=None,
        description="Search query for stock footage (used when visual_type is stock_broll)"
    )
    # Transition Types
    transition_in: Optional[str] = Field(
        default="cut",
        description="Transition type when entering this segment: cut, fade, crossfade, swipe_left, swipe_right, swipe_up, swipe_down"
    )
    transition_out: Optional[str] = Field(
        default="cut",
        description="Transition type when exiting this segment: cut, fade, crossfade, swipe_left, swipe_right, swipe_up, swipe_down"
    )
    # Anchor word for precise timing
    anchor_word: Optional[str] = Field(
        default=None,
        description="The specific word in transcript that triggers this segment (for precise timing)"
    )

class AnalysisResult(BaseModel):
    segments: List[MontageSegment]

class GeneratedAsset(BaseModel):
    segment: MontageSegment
    video_path: str = Field(..., description="Local file path to the generated video")

class CaptionChunk(BaseModel):
    """Represents a group of words displayed together as a caption."""
    words: List[WordTimestamp] = Field(..., description="Words in this chunk")
    start_time: float = Field(..., description="Start time of chunk (from first word)")
    end_time: float = Field(..., description="End time of chunk (from last word)")
    text: str = Field(..., description="Combined text of all words")
    has_emphasis: bool = Field(default=False, description="Whether any word in chunk is emphasized")

    @staticmethod
    def from_words(words: List[WordTimestamp]) -> 'CaptionChunk':
        """Create a CaptionChunk from a list of words."""
        if not words:
            raise ValueError("Cannot create CaptionChunk from empty word list")

        return CaptionChunk(
            words=words,
            start_time=words[0].start_time,
            end_time=words[-1].end_time,
            text=" ".join(w.word for w in words),
            has_emphasis=any(w.is_emphasis for w in words)
        )

class FaceTrack(BaseModel):
    """Represents face position in a video frame (normalized coordinates)."""
    center_x: float = Field(..., description="Horizontal center (0.0 = left, 1.0 = right)")
    center_y: float = Field(..., description="Vertical center (0.0 = top, 1.0 = bottom)")
    confidence: float = Field(default=1.0, description="Detection confidence (0.0 to 1.0)")
    frame_index: int = Field(default=0, description="Frame number in video")


# ============================================================================
# Enhanced Analysis + Evaluation Models
# ============================================================================

from typing import Literal
from enum import Enum


class ZoomType(str, Enum):
    """Types of camera zoom movements."""
    PUNCH_IN = "punch_in"      # Quick zoom toward speaker (emphasis, bold claims)
    PUNCH_OUT = "punch_out"    # Quick zoom out (reset, after intense moment)
    SLOW_PUSH = "slow_push"    # Gradual zoom in (building intensity)


class ZoomEvent(BaseModel):
    """Represents a camera zoom event identified by the analyzer."""
    timestamp: float = Field(..., description="Time in seconds when zoom should occur")
    zoom_type: ZoomType = Field(..., description="Type of zoom movement")
    intensity: float = Field(
        default=1.2,
        ge=1.0,
        le=1.5,
        description="Zoom intensity (1.0 = no zoom, 1.5 = 50% zoom)"
    )
    reasoning: str = Field(default="", description="Why this zoom was selected")


class EmphasisWord(BaseModel):
    """Represents a word that should be visually emphasized."""
    word: str = Field(..., description="The word to emphasize")
    word_index: int = Field(..., description="Index in the transcript words list")
    start_time: float = Field(..., description="Start time of the word")
    end_time: float = Field(..., description="End time of the word")
    emphasis_type: str = Field(
        default="highlight",
        description="Type of emphasis (highlight, bold, scale, etc.)"
    )
    reasoning: str = Field(default="", description="Why this word should be emphasized")


class EnrichedAnalysis(BaseModel):
    """
    Complete analysis result from the enhanced 3-stage analyzer.
    Combines segment identification, zoom events, and emphasis words.
    """
    segments: List[MontageSegment] = Field(
        default_factory=list,
        description="B-roll montage segments"
    )
    zoom_events: List[ZoomEvent] = Field(
        default_factory=list,
        description="Camera zoom events"
    )
    emphasis_words: List[EmphasisWord] = Field(
        default_factory=list,
        description="Words to visually emphasize"
    )

    def get_zoom_at_time(self, timestamp: float, tolerance: float = 0.5) -> Optional[ZoomEvent]:
        """Find a zoom event near the given timestamp."""
        for event in self.zoom_events:
            if abs(event.timestamp - timestamp) <= tolerance:
                return event
        return None

    def has_segment_at_time(self, timestamp: float) -> bool:
        """Check if there's a B-roll segment covering this timestamp."""
        for seg in self.segments:
            if seg.start_time <= timestamp <= seg.end_time:
                return True
        return False


# ============================================================================
# Evaluator Models
# ============================================================================

class EvaluationGrade(str, Enum):
    """Grades for evaluated assets."""
    PASS = "PASS"                  # Use the video
    REGENERATE = "REGENERATE"      # AI failed, try again
    USE_FALLBACK = "USE_FALLBACK"  # Concept too hard, use stock footage


class ClipEvaluation(BaseModel):
    """Evaluation result for a single Sora-generated clip."""
    grade: EvaluationGrade = Field(..., description="Overall grade for the clip")
    match_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="How well the video matches the description (0-100)"
    )
    relevance_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="How relevant to the spoken context (0-100)"
    )
    quality_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Technical quality (no artifacts, distortions) (0-100)"
    )
    reasoning: str = Field(default="", description="Detailed reasoning for the grade")


class EvaluatedAsset(BaseModel):
    """Asset that has been evaluated and graded."""
    segment: MontageSegment = Field(..., description="The original segment")
    video_path: str = Field(..., description="Path to the video file")
    evaluation: ClipEvaluation = Field(..., description="Evaluation result")
    attempts: int = Field(default=1, description="Number of generation attempts")


class QualityReport(BaseModel):
    """
    Comprehensive quality report for the final composed video.
    Generated by the evaluator after stitching.
    """
    overall_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Overall quality score (0-100)"
    )
    caption_sync_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Caption synchronization accuracy (0-100)"
    )
    broll_relevance_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="B-roll relevance to speech (0-100)"
    )
    transition_quality_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Transition smoothness (0-100)"
    )
    engagement_potential_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Estimated engagement potential (0-100)"
    )
    audio_quality_score: int = Field(
        default=100,
        ge=0,
        le=100,
        description="Audio quality and sync (0-100)"
    )
    issues: List[str] = Field(
        default_factory=list,
        description="List of identified issues"
    )
    recommendations: List[str] = Field(
        default_factory=list,
        description="Suggested improvements"
    )
    passed: bool = Field(
        default=False,
        description="Whether the video passed quality threshold"
    )

    def summary(self) -> str:
        """Generate a human-readable summary of the report."""
        status = "✅ PASSED" if self.passed else "❌ NEEDS IMPROVEMENT"
        return f"""
Quality Report {status}
{'='*50}
Overall Score:      {self.overall_score}/100
Caption Sync:       {self.caption_sync_score}/100
B-Roll Relevance:   {self.broll_relevance_score}/100
Transition Quality: {self.transition_quality_score}/100
Engagement:         {self.engagement_potential_score}/100
Audio Quality:      {self.audio_quality_score}/100

Issues ({len(self.issues)}):
{chr(10).join(f'  • {issue}' for issue in self.issues) if self.issues else '  None identified'}

Recommendations ({len(self.recommendations)}):
{chr(10).join(f'  • {rec}' for rec in self.recommendations) if self.recommendations else '  None'}
"""


# ============================================================================
# Asset Generation Routing Models
# ============================================================================

class VisualType(str, Enum):
    """
    Classification of visual segments for routing decisions.
    Determines whether to use Sora (expensive), Pexels (free), or internal engines.
    """
    SORA_CINEMATIC = "sora_cinematic"    # Complex scenes, metaphors, specific actions
    STOCK_BROLL = "stock_broll"          # Generic footage (people, offices, cities)
    ZOOM_ONLY = "zoom_only"              # No overlay, just zoom on speaker
    TEXT_EMPHASIS = "text_emphasis"      # Large kinetic text graphic


class AssetSource(str, Enum):
    """Tracks where an asset came from for analytics."""
    SORA = "sora"                        # Generated by Sora 2
    PEXELS = "pexels"                    # Fetched from Pexels stock
    FALLBACK = "fallback"                # Generic fallback footage
    NONE = "none"                        # No video asset (zoom/text only)


class RoutedAsset(BaseModel):
    """
    Asset that has been routed through the AssetRouter.
    Extends GeneratedAsset with routing metadata.
    """
    segment: MontageSegment = Field(..., description="The original segment")
    video_path: Optional[str] = Field(
        default=None,
        description="Path to video file (None if zoom_only or text_emphasis)"
    )
    source: AssetSource = Field(..., description="Where this asset came from")
    evaluation: Optional[ClipEvaluation] = Field(
        default=None,
        description="Evaluation result (only for Sora-generated assets)"
    )
    generation_attempts: int = Field(
        default=1,
        description="Number of generation attempts (for Sora)"
    )
    stock_video_id: Optional[str] = Field(
        default=None,
        description="Pexels video ID (for attribution)"
    )
    cost_saved: bool = Field(
        default=False,
        description="True if stock was used instead of Sora"
    )


class RoutingDecision(BaseModel):
    """Records a routing decision for debugging and analytics."""
    segment_index: int = Field(..., description="Index of the segment")
    visual_type: VisualType = Field(..., description="Classified visual type")
    initial_route: str = Field(..., description="Initial routing decision")
    final_route: str = Field(..., description="Final route after fallbacks")
    fallback_triggered: bool = Field(
        default=False,
        description="Whether a fallback was needed"
    )
    fallback_reason: Optional[str] = Field(
        default=None,
        description="Reason for fallback if triggered"
    )


class RoutingSummary(BaseModel):
    """Summary statistics for a batch of routed assets."""
    total_segments: int = Field(..., description="Total segments processed")
    sora_generated: int = Field(default=0, description="Segments using Sora")
    stock_fetched: int = Field(default=0, description="Segments using Pexels stock")
    zoom_only: int = Field(default=0, description="Segments using zoom only")
    text_emphasis: int = Field(default=0, description="Segments using text only")
    fallbacks_triggered: int = Field(default=0, description="Number of fallbacks")
    estimated_cost_savings: float = Field(
        default=0.0,
        description="Estimated $ saved by using stock instead of Sora"
    )

    def summary(self) -> str:
        """Generate a human-readable summary."""
        return f"""
Routing Summary
{'='*50}
Total Segments:     {self.total_segments}
├─ Sora Generated:  {self.sora_generated} (high-value)
├─ Stock Fetched:   {self.stock_fetched} (cost-efficient)
├─ Zoom Only:       {self.zoom_only} (internal)
└─ Text Emphasis:   {self.text_emphasis} (internal)

Fallbacks Triggered: {self.fallbacks_triggered}
Est. Cost Savings:   ${self.estimated_cost_savings:.2f}
"""


# ============================================================================
# Audio + Color Models
# ============================================================================

class SFXType(str, Enum):
    """Types of sound effects for transitions and emphasis."""
    WHOOSH = "whoosh"          # Fast transition sound
    POP = "pop"                # Quick pop for emphasis
    SWOOSH = "swoosh"          # Soft swoosh for cuts
    IMPACT = "impact"          # Impact sound for bold statements
    RISE = "rise"              # Rising tone for building tension
    DROP = "drop"              # Drop sound for reveals


class SFXEvent(BaseModel):
    """Represents a sound effect to be injected at a specific timestamp."""
    timestamp: float = Field(..., description="Time in seconds when SFX should play")
    sfx_type: SFXType = Field(..., description="Type of sound effect")
    volume: float = Field(
        default=0.3,
        ge=0.0,
        le=1.0,
        description="Volume level (0.0 = silent, 1.0 = full)"
    )
    duration: float = Field(
        default=0.5,
        description="Duration of the sound effect in seconds"
    )
    reasoning: str = Field(default="", description="Why this SFX was chosen")


class AudioProcessingResult(BaseModel):
    """Result of audio processing pipeline."""
    input_path: str = Field(..., description="Original audio/video path")
    output_path: str = Field(..., description="Processed output path")
    original_lufs: Optional[float] = Field(
        default=None,
        description="Original loudness in LUFS"
    )
    normalized_lufs: float = Field(
        default=-14.0,
        description="Target loudness in LUFS (EBU R128 standard)"
    )
    sfx_count: int = Field(default=0, description="Number of SFX injected")
    processing_time: float = Field(default=0.0, description="Processing time in seconds")


class ColorGradingResult(BaseModel):
    """Result of color grading operation."""
    input_path: str = Field(..., description="Input video path")
    output_path: str = Field(..., description="Output video path")
    lut_applied: str = Field(..., description="Name of LUT file applied")
    processing_time: float = Field(default=0.0, description="Processing time in seconds")


# ============================================================================
# Background Music Models
# ============================================================================

class MusicMood(str, Enum):
    """Music mood classifications."""
    UPLIFTING = "uplifting"
    MOTIVATIONAL = "motivational"
    CALM = "calm"
    INTENSE = "intense"
    DRAMATIC = "dramatic"
    PLAYFUL = "playful"
    MELANCHOLIC = "melancholic"
    MYSTERIOUS = "mysterious"
    ENERGETIC = "energetic"
    HOPEFUL = "hopeful"


class MusicGenre(str, Enum):
    """Music genre classifications."""
    LOFI = "lo-fi"
    CINEMATIC = "cinematic"
    ELECTRONIC = "electronic"
    ACOUSTIC = "acoustic"
    AMBIENT = "ambient"
    CORPORATE = "corporate"
    EPIC = "epic"
    JAZZ = "jazz"
    CLASSICAL = "classical"
    INDIE = "indie"
    POP = "pop"


class MusicClassification(BaseModel):
    """Output from Gemini music classification."""
    mood: str = Field(..., description="Primary mood of the music")
    genre: str = Field(..., description="Music genre")
    energy: str = Field(..., description="Energy level: low, medium, high")
    tempo: str = Field(..., description="Tempo: slow, medium, fast")
    instruments: List[str] = Field(default_factory=list, description="Suggested instruments")
    search_queries: List[str] = Field(..., description="Search queries for music APIs")
    reasoning: str = Field(default="", description="Why this music style fits")


class MusicTrack(BaseModel):
    """A music track from any source."""
    id: str = Field(..., description="Unique track identifier")
    title: str = Field(..., description="Track title")
    duration: float = Field(..., description="Duration in seconds")
    download_url: str = Field(..., description="URL to download/stream")
    source: str = Field(..., description="Source: freesound, local, etc.")
    license: Optional[str] = Field(default=None, description="License type")
    username: Optional[str] = Field(default=None, description="Creator username")


class MusicProcessingResult(BaseModel):
    """Result of background music processing."""
    input_path: str = Field(..., description="Input video path")
    output_path: str = Field(..., description="Output video path")
    classification: Optional[MusicClassification] = Field(default=None, description="Music classification used")
    track_used: Optional[MusicTrack] = Field(default=None, description="Music track that was used")
    ducking_applied: bool = Field(default=False, description="Whether audio ducking was applied")
    processing_time: float = Field(default=0.0, description="Processing time in seconds")
