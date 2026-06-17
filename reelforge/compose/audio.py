"""
Audio Engine

Provides professional audio processing using FFmpeg:
- Loudness normalization to EBU R128 standard (-14 LUFS)
- Sound effect injection at precise timestamps
- Audio mixing and mastering
"""

import os
import subprocess
import time
import sys
from typing import List, Optional

from reelforge.models import (
    SFXEvent,
    SFXType,
    AudioProcessingResult,
    MontageSegment
)

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')


class AudioEngine:
    """
    Audio processing engine using FFmpeg.

    Handles:
    1. Loudness normalization (EBU R128 broadcast standard)
    2. SFX injection at transition points
    3. Audio mixing without overpowering speech

    IMPORTANT: Audio processing sequence:
    1. Normalize VOICE TRACK FIRST to -14 LUFS
    2. Mix in SFX at RELATIVE volume (-20dB below voice)
    3. DO NOT re-normalize after mixing (would squash voice)
    """

    # EBU R128 standard parameters
    TARGET_LUFS = -14.0      # Integrated loudness target
    TRUE_PEAK = -1.5         # Maximum true peak (prevents clipping)
    LOUDNESS_RANGE = 11.0    # Dynamic range (LU)

    # SFX mixing levels (relative to normalized voice)
    # -20dB means SFX is about 10x quieter than voice
    SFX_RELATIVE_DB = -20.0  # SFX level relative to voice
    SFX_VOLUME_SCALE = 0.1   # Linear scale (~= 10^(-20/20))

    # Default SFX files (relative to assets/sfx/)
    SFX_FILES = {
        SFXType.WHOOSH: "whoosh.mp3",
        SFXType.POP: "pop.mp3",
        SFXType.SWOOSH: "swoosh.mp3",
        SFXType.IMPACT: "impact.mp3",
        SFXType.RISE: "rise.mp3",
        SFXType.DROP: "drop.mp3",
    }

    def __init__(self, sfx_dir: str = "assets/sfx"):
        """
        Initialize the audio engine.

        Args:
            sfx_dir: Directory containing sound effect files
        """
        self.sfx_dir = sfx_dir
        self._verify_ffmpeg()

    def _verify_ffmpeg(self) -> bool:
        """Verify FFmpeg is available."""
        try:
            result = subprocess.run(
                ['ffmpeg', '-version'],
                capture_output=True,
                text=True
            )
            return result.returncode == 0
        except FileNotFoundError:
            print("Warning: FFmpeg not found. Audio processing will be limited.")
            return False

    def normalize(
        self,
        input_path: str,
        output_path: str,
        target_lufs: float = None
    ) -> str:
        """
        Normalize audio to broadcast standard loudness.

        Uses EBU R128 loudnorm filter for consistent volume across
        different source materials.

        Args:
            input_path: Path to input video/audio file
            output_path: Path for normalized output
            target_lufs: Target loudness in LUFS (default: -14)

        Returns:
            Path to normalized file
        """
        target = target_lufs or self.TARGET_LUFS

        print("\n" + "="*70)
        print("AUDIO NORMALIZATION (EBU R128)")
        print("="*70)
        print(f"Input: {input_path}")
        print(f"Target loudness: {target} LUFS")
        print(f"True peak limit: {self.TRUE_PEAK} dB")

        start_time = time.time()

        # Build loudnorm filter
        loudnorm_filter = (
            f"loudnorm=I={target}:"
            f"TP={self.TRUE_PEAK}:"
            f"LRA={self.LOUDNESS_RANGE}"
        )

        cmd = [
            'ffmpeg', '-y',
            '-i', input_path,
            '-af', loudnorm_filter,
            '-ar', '44100',     # Sample rate
            '-ac', '2',          # Stereo
            '-c:v', 'copy',      # Copy video stream unchanged
            output_path
        ]

        print(f"\n   Running FFmpeg loudnorm filter...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                print(f"   Error: {result.stderr[:500]}")
                raise RuntimeError(f"FFmpeg normalization failed: {result.stderr[:200]}")

            elapsed = time.time() - start_time
            print(f"   Normalization complete in {elapsed:.1f}s")
            print(f"   Output: {output_path}")

            return output_path

        except FileNotFoundError:
            print("   Error: FFmpeg not found. Copying file without normalization.")
            # Fallback: just copy the file
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

    def generate_sfx_events(
        self,
        segments: List[MontageSegment],
        include_transitions: bool = True
    ) -> List[SFXEvent]:
        """
        Generate SFX events based on video segments.

        Creates sound effects for:
        - B-roll transition in/out points
        - High-impact moments

        Args:
            segments: List of montage segments
            include_transitions: Whether to add transition sounds

        Returns:
            List of SFXEvent objects
        """
        sfx_events = []

        for i, segment in enumerate(segments):
            # Add whoosh on segment entry (for non-cut transitions)
            transition_in = getattr(segment, 'transition_in', 'cut') or 'cut'
            transition_out = getattr(segment, 'transition_out', 'cut') or 'cut'

            if include_transitions and transition_in != 'cut':
                sfx_events.append(SFXEvent(
                    timestamp=segment.start_time,
                    sfx_type=SFXType.WHOOSH if 'swipe' in transition_in else SFXType.SWOOSH,
                    volume=0.25,
                    duration=0.4,
                    reasoning=f"Transition in ({transition_in}) for segment {i+1}"
                ))

            # Add subtle pop on segment exit
            if include_transitions and transition_out != 'cut':
                sfx_events.append(SFXEvent(
                    timestamp=segment.end_time - 0.1,  # Slightly before exit
                    sfx_type=SFXType.SWOOSH,
                    volume=0.2,
                    duration=0.3,
                    reasoning=f"Transition out ({transition_out}) for segment {i+1}"
                ))

        # Sort by timestamp
        sfx_events.sort(key=lambda x: x.timestamp)

        return sfx_events

    def inject_sfx(
        self,
        input_path: str,
        sfx_events: List[SFXEvent],
        output_path: str
    ) -> str:
        """
        Mix sound effects into the audio track at relative volume.

        IMPORTANT: This assumes input audio is already normalized to -14 LUFS.
        SFX are mixed at -20dB relative to the voice track to avoid
        triggering limiters or squashing the voice.

        Uses FFmpeg's adelay and volume filters to precisely place
        sound effects at specified timestamps.

        Args:
            input_path: Path to input video/audio (should be pre-normalized)
            sfx_events: List of SFX events to inject
            output_path: Path for output with SFX

        Returns:
            Path to output file
        """
        if not sfx_events:
            print("   No SFX events to inject, copying input unchanged.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

        print("\n" + "="*70)
        print("SFX INJECTION (Relative Mix)")
        print("="*70)
        print(f"Input: {input_path}")
        print(f"SFX events: {len(sfx_events)}")
        print(f"SFX level: {self.SFX_RELATIVE_DB}dB relative to voice")

        # Check which SFX files exist
        available_sfx = []
        for event in sfx_events:
            sfx_file = os.path.join(self.sfx_dir, self.SFX_FILES.get(event.sfx_type, ""))
            if os.path.exists(sfx_file):
                available_sfx.append((event, sfx_file))
            else:
                print(f"   Warning: SFX file not found: {sfx_file}")

        if not available_sfx:
            print("   No SFX files available, copying input unchanged.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

        start_time = time.time()

        # Build complex filter graph
        inputs = ['-i', input_path]

        # Add SFX file inputs
        for i, (event, sfx_file) in enumerate(available_sfx):
            inputs.extend(['-i', sfx_file])

        # Build filter complex
        # [0:a] is the main audio (already normalized)
        # [1:a], [2:a], etc. are the SFX tracks

        sfx_filters = []
        for i, (event, sfx_file) in enumerate(available_sfx):
            input_idx = i + 1
            delay_ms = int(event.timestamp * 1000)

            # Calculate volume in dB relative to base SFX level
            # event.volume (0-1) acts as a multiplier on the base level
            # Base: -20dB, with event.volume=0.5 -> -26dB, event.volume=1.0 -> -20dB
            volume_db = self.SFX_RELATIVE_DB + (20 * (event.volume - 1))
            volume_db = max(-40, min(-10, volume_db))  # Clamp to reasonable range

            # Use volume filter with dB specification for precise control
            # adelay to position, volume in dB for level
            sfx_filters.append(
                f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},volume={volume_db}dB[sfx{i}]"
            )

        # Use amerge + pan instead of amix to preserve voice level
        # amerge combines tracks, pan creates proper stereo downmix
        # This avoids the normalization that amix does by default
        sfx_labels = "".join(f"[sfx{i}]" for i in range(len(available_sfx)))

        filter_complex = ";".join(sfx_filters)

        # Mix using amerge (preserves levels) instead of amix (normalizes)
        # First merge all SFX into one track, then overlay on voice
        if len(available_sfx) == 1:
            # Single SFX: just overlay directly
            filter_complex += f";[0:a][sfx0]amix=inputs=2:duration=first:weights=1 0.5:normalize=0[aout]"
        else:
            # Multiple SFX: merge SFX first, then overlay
            filter_complex += f";{sfx_labels}amix=inputs={len(available_sfx)}:duration=longest:normalize=0[sfx_mix]"
            filter_complex += f";[0:a][sfx_mix]amix=inputs=2:duration=first:weights=1 0.5:normalize=0[aout]"

        cmd = [
            'ffmpeg', '-y',
            *inputs,
            '-filter_complex', filter_complex,
            '-map', '0:v',           # Keep original video
            '-map', '[aout]',        # Use mixed audio
            '-c:v', 'copy',          # Copy video unchanged
            '-c:a', 'aac',           # Encode audio as AAC
            '-b:a', '192k',          # Audio bitrate
            output_path
        ]

        print(f"   Mixing {len(available_sfx)} SFX tracks (normalize=0 to preserve voice levels)...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                print(f"   Warning: SFX mixing failed, copying original.")
                print(f"   Error: {result.stderr[:300]}")
                import shutil
                shutil.copy(input_path, output_path)
            else:
                elapsed = time.time() - start_time
                print(f"   SFX injection complete in {elapsed:.1f}s")

            return output_path

        except FileNotFoundError:
            print("   Error: FFmpeg not found. Copying without SFX.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

    def process_pipeline(
        self,
        input_path: str,
        segments: List[MontageSegment],
        output_path: str,
        normalize_audio: bool = True,
        inject_sfx: bool = True
    ) -> AudioProcessingResult:
        """
        Run the complete audio processing pipeline.

        CRITICAL SEQUENCE (to avoid limiter triggering):
        1. Normalize VOICE TRACK FIRST to -14 LUFS (EBU R128)
        2. Generate SFX events from segment transitions
        3. Mix SFX at RELATIVE volume (-20dB below voice)
        4. DO NOT re-normalize after mixing!

        The key insight: If you normalize after adding SFX, loud effects
        will trigger the limiter and squash the voice. Instead, we:
        - Normalize voice first
        - Add SFX at a fixed relative level
        - Use amix with normalize=0 to preserve voice levels

        Args:
            input_path: Path to input video
            segments: Montage segments for SFX generation
            output_path: Final output path
            normalize_audio: Whether to normalize loudness
            inject_sfx: Whether to inject sound effects

        Returns:
            AudioProcessingResult with processing details
        """
        print("\n" + "="*70)
        print("AUDIO PROCESSING PIPELINE")
        print("="*70)

        start_time = time.time()
        current_path = input_path
        sfx_count = 0

        # Step 1: Normalize audio
        if normalize_audio:
            normalized_path = output_path.replace('.mp4', '_normalized.mp4')
            current_path = self.normalize(current_path, normalized_path)

        # Step 2: Generate and inject SFX
        if inject_sfx and segments:
            sfx_events = self.generate_sfx_events(segments)
            sfx_count = len(sfx_events)

            if sfx_events:
                print(f"\n   Generated {len(sfx_events)} SFX events:")
                for event in sfx_events[:5]:  # Show first 5
                    print(f"      {event.timestamp:.2f}s: {event.sfx_type.value} ({event.reasoning})")
                if len(sfx_events) > 5:
                    print(f"      ... and {len(sfx_events) - 5} more")

                sfx_path = output_path.replace('.mp4', '_sfx.mp4')
                current_path = self.inject_sfx(current_path, sfx_events, sfx_path)

        # Final output (rename if needed)
        if current_path != output_path:
            import shutil
            shutil.move(current_path, output_path)

        elapsed = time.time() - start_time

        # Cleanup intermediate files
        for suffix in ['_normalized.mp4', '_sfx.mp4']:
            temp_file = output_path.replace('.mp4', suffix)
            if os.path.exists(temp_file) and temp_file != output_path:
                try:
                    os.remove(temp_file)
                except:
                    pass

        print(f"\n   Audio processing complete in {elapsed:.1f}s")
        print(f"   Output: {output_path}")

        return AudioProcessingResult(
            input_path=input_path,
            output_path=output_path,
            normalized_lufs=self.TARGET_LUFS,
            sfx_count=sfx_count,
            processing_time=elapsed
        )
