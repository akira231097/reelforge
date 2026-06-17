"""
Video Stitcher

Combines generated assets with original video, applying:
- Montage overlays at specified timestamps (B-roll)
- Transitions (fade, crossfade, swipe) between clips
- Caption overlays from PIL images (kinetic typography)
- Precise frame-level timing
- Preserves original audio throughout
"""

import os
import sys
import numpy as np
from reelforge.models import GeneratedAsset, TranscriptData, ZoomEvent, EmphasisWord, TransitionType
from typing import List, Optional, Tuple
from PIL import Image

# Fix Windows console encoding for emojis
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

try:
    # MoviePy 2.x import path (uses PascalCase class names)
    from moviepy import VideoFileClip, CompositeVideoClip, ImageClip
    from moviepy.video.fx import FadeIn, FadeOut, CrossFadeIn, CrossFadeOut
    # Create lowercase aliases for compatibility
    fadein = lambda clip, duration: clip.with_effects([FadeIn(duration)])
    fadeout = lambda clip, duration: clip.with_effects([FadeOut(duration)])
    crossfadein = lambda clip, duration: clip.with_effects([CrossFadeIn(duration)])
    crossfadeout = lambda clip, duration: clip.with_effects([CrossFadeOut(duration)])
    MOVIEPY_V2 = True
except ImportError:
    try:
        # MoviePy 1.x fallback
        from moviepy.editor import VideoFileClip, CompositeVideoClip, ImageClip
        from moviepy.video.fx.all import fadein, fadeout, crossfadein, crossfadeout
        MOVIEPY_V2 = False
    except ImportError:
        VideoFileClip = None
        CompositeVideoClip = None
        ImageClip = None
        MOVIEPY_V2 = False
        print("Warning: 'moviepy' library not installed. Please install it to stitch videos.")


class VideoStitcher:
    """
    Video Stitcher with transition effects and precise timing.

    Supports transitions:
    - cut: Hard cut (instant)
    - fade: Fade in/out through black
    - crossfade: Dissolve blend between clips
    - swipe_left/right/up/down: Push transitions
    """

    def __init__(self):
        # Transition durations (in seconds)
        self.transition_durations = TransitionType.DURATIONS

    def stitch_video(
        self,
        input_video: str,
        generated_assets: List[GeneratedAsset],
        output_path: str,
        transcript: Optional[TranscriptData] = None,
        caption_images: Optional[List[Tuple[Image.Image, float, float]]] = None,
        zoom_events: Optional[List[ZoomEvent]] = None,
        emphasis_words: Optional[List[EmphasisWord]] = None
    ):
        """
        Stitches the original video with generated visuals and captions.

        Layering order (bottom to top):
        1. Base video (zoomed speaker footage)
        2. B-roll montage clips with transitions
        3. Caption overlays (kinetic typography)
        """
        original_video_path = input_video
        assets = generated_assets

        print("\n" + "="*70)
        print("VIDEO STITCHING (with Transitions)")
        print("="*70)
        print(f"Base video: {original_video_path}")
        print(f"B-roll clips: {len(assets)}")
        print(f"Caption frames: {len(caption_images) if caption_images else 0}")
        print(f"Output: {output_path}")

        if not VideoFileClip or not CompositeVideoClip:
            print("Error: moviepy not available. Cannot stitch videos.")
            raise RuntimeError("moviepy library not available for video stitching")

        try:
            # ===================================================================
            # LAYER 1: Load Base Video
            # ===================================================================
            print("\n   Loading base video...")
            video = VideoFileClip(original_video_path)

            original_width, original_height = video.size
            original_duration = video.duration
            original_fps = video.fps
            target_width, target_height = 720, 1280

            print(f"   Original: {original_width}x{original_height}, {original_duration:.2f}s, {original_fps:.2f} fps")

            # Calculate frame duration for precise timing
            frame_duration = 1.0 / original_fps
            print(f"   Frame duration: {frame_duration*1000:.2f}ms")

            # Resize to target if needed
            if (original_width, original_height) != (target_width, target_height):
                print(f"   Resizing to: {target_width}x{target_height} (9:16 portrait)")
                video = video.resized((target_width, target_height))

            # Start with base video
            final_clips = [video]

            # ===================================================================
            # LAYER 2: Add B-Roll Montage Clips with Transitions
            # ===================================================================
            if assets:
                print(f"\n   Layering {len(assets)} B-roll clips with transitions...")
                for i, asset in enumerate(assets):
                    print(f"\n   B-roll {i+1}/{len(assets)}")

                    if not os.path.exists(asset.video_path):
                        print(f"      Video file not found: {asset.video_path}")
                        continue

                    # Load B-roll clip
                    print(f"      Loading: {asset.video_path}")
                    clip = VideoFileClip(asset.video_path)

                    # Get transition types from segment
                    transition_in = getattr(asset.segment, 'transition_in', 'cut') or 'cut'
                    transition_out = getattr(asset.segment, 'transition_out', 'cut') or 'cut'

                    # Snap timing to frame boundaries for precision
                    start_time = self._snap_to_frame(asset.segment.start_time, original_fps)
                    required_duration = asset.segment.end_time - asset.segment.start_time
                    required_duration = self._snap_to_frame(required_duration, original_fps)
                    actual_duration = clip.duration

                    print(f"      Timing: {start_time:.3f}s for {required_duration:.2f}s (frame-aligned)")
                    print(f"      Transitions: {transition_in} → {transition_out}")

                    # Trim clip if needed
                    if actual_duration > required_duration:
                        clip = clip.subclipped(0, required_duration)
                    elif actual_duration < required_duration:
                        print(f"      Warning: Clip shorter than needed ({actual_duration:.1f}s)")
                        required_duration = actual_duration

                    # Resize to match target
                    clip_width, clip_height = clip.size
                    if (clip_width, clip_height) != (target_width, target_height):
                        clip = clip.resized((target_width, target_height))

                    # Apply transitions
                    clip = self._apply_transition_in(clip, transition_in)
                    clip = self._apply_transition_out(clip, transition_out)

                    # Set timing and mute (keep original audio)
                    clip = clip.with_start(start_time).with_duration(required_duration)
                    clip = clip.with_audio(None)

                    final_clips.append(clip)
                    print(f"      Added B-roll with {transition_in}/{transition_out} transitions")

            # ===================================================================
            # LAYER 3: Add Caption Overlays
            # ===================================================================
            if caption_images:
                print(f"\n   Layering {len(caption_images)} caption frames...")

                for i, (pil_image, start_time, end_time) in enumerate(caption_images):
                    # Snap to frame boundaries
                    start_time = self._snap_to_frame(start_time, original_fps)
                    end_time = self._snap_to_frame(end_time, original_fps)
                    duration = end_time - start_time

                    # Skip if duration is too short (less than 2 frames)
                    if duration < frame_duration * 2:
                        continue

                    # Convert PIL Image to numpy array for MoviePy
                    img_array = np.array(pil_image)

                    # Create ImageClip from numpy array
                    caption_clip = ImageClip(img_array)

                    # Set timing with frame precision
                    caption_clip = caption_clip.with_start(start_time)
                    caption_clip = caption_clip.with_duration(duration)

                    # Position at center
                    caption_clip = caption_clip.with_position("center")

                    final_clips.append(caption_clip)

                    # Progress indicator
                    if (i + 1) % 20 == 0:
                        print(f"      Processed {i + 1}/{len(caption_images)} captions...")

                print(f"      Added {len(caption_images)} caption overlays")

            # ===================================================================
            # COMPOSITE AND EXPORT
            # ===================================================================
            print(f"\n   Compositing {len(final_clips)} layers...")
            print(f"      Layer 1: Base video")
            if assets:
                print(f"      Layers 2-{1 + len(assets)}: B-roll clips")
            if caption_images:
                print(f"      Layers {2 + len(assets)}-{len(final_clips)}: Captions")

            final_video = CompositeVideoClip(final_clips)

            # Preserve original audio
            print(f"\n   Preserving original audio track")
            final_video = final_video.with_audio(video.audio)
            final_video = final_video.with_duration(video.duration)

            # Export
            print(f"\n   Exporting final video...")
            print(f"      Codec: H.264 (libx264)")
            print(f"      Audio: AAC")
            print(f"      FPS: {original_fps:.2f}")
            print(f"      Resolution: {target_width}x{target_height}")
            print(f"\n   This may take a few minutes...\n")

            final_video.write_videofile(
                output_path,
                codec='libx264',
                audio_codec='aac',
                fps=original_fps,
                preset='medium',
                threads=4
            )

            # Cleanup
            print(f"\n   Cleaning up resources...")
            video.close()
            for clip in final_clips[1:]:
                try:
                    clip.close()
                except:
                    pass

            # Final output info
            output_size_mb = os.path.getsize(output_path) / (1024 * 1024)
            print(f"\n{'='*70}")
            print(f"STITCHING COMPLETE!")
            print(f"{'='*70}")
            print(f"Output file: {output_path}")
            print(f"File size: {output_size_mb:.2f} MB")
            print(f"{'='*70}\n")

        except Exception as e:
            print(f"Error during video stitching: {e}")
            import traceback
            traceback.print_exc()
            raise

    def _snap_to_frame(self, time_seconds: float, fps: float) -> float:
        """
        Snap a timestamp to the nearest frame boundary.

        This ensures precise frame-level timing by rounding to exact frame positions.

        Args:
            time_seconds: Time in seconds
            fps: Frames per second

        Returns:
            Time snapped to nearest frame boundary
        """
        frame_number = round(time_seconds * fps)
        return frame_number / fps

    def _apply_transition_in(self, clip, transition_type: str):
        """
        Apply entrance transition to a clip.

        Args:
            clip: MoviePy clip
            transition_type: Type of transition

        Returns:
            Clip with transition applied
        """
        duration = self.transition_durations.get(transition_type, 0.0)

        if duration <= 0 or transition_type == "cut":
            return clip

        try:
            if transition_type == "fade":
                # Fade in from black
                return fadein(clip, duration)

            elif transition_type == "crossfade":
                # Crossfade (dissolve) in
                return crossfadein(clip, duration)

            elif transition_type.startswith("swipe"):
                # Swipe transitions - implemented as slide-in
                return self._apply_swipe_in(clip, transition_type, duration)

        except Exception as e:
            print(f"      Warning: Failed to apply {transition_type} transition: {e}")

        return clip

    def _apply_transition_out(self, clip, transition_type: str):
        """
        Apply exit transition to a clip.

        Args:
            clip: MoviePy clip
            transition_type: Type of transition

        Returns:
            Clip with transition applied
        """
        duration = self.transition_durations.get(transition_type, 0.0)

        if duration <= 0 or transition_type == "cut":
            return clip

        try:
            if transition_type == "fade":
                # Fade out to black
                return fadeout(clip, duration)

            elif transition_type == "crossfade":
                # Crossfade (dissolve) out
                return crossfadeout(clip, duration)

            elif transition_type.startswith("swipe"):
                # Swipe transitions - implemented as slide-out
                return self._apply_swipe_out(clip, transition_type, duration)

        except Exception as e:
            print(f"      Warning: Failed to apply {transition_type} transition: {e}")

        return clip

    def _apply_swipe_in(self, clip, direction: str, duration: float):
        """
        Apply swipe/push entrance transition.

        Creates a slide-in effect from the specified direction.
        """
        width, height = clip.size

        # Define start positions based on direction
        start_positions = {
            "swipe_left": (width, 0),      # Start from right, slide left
            "swipe_right": (-width, 0),    # Start from left, slide right
            "swipe_up": (0, height),       # Start from bottom, slide up
            "swipe_down": (0, -height),    # Start from top, slide down
        }

        start_x, start_y = start_positions.get(direction, (0, 0))

        def position_func(t):
            # Ease-out animation
            progress = min(1.0, t / duration)
            ease_progress = 1 - (1 - progress) ** 2  # Quadratic ease-out

            x = start_x * (1 - ease_progress)
            y = start_y * (1 - ease_progress)
            return (x, y)

        # Only apply position animation during transition duration
        original_duration = clip.duration

        def conditional_position(t):
            if t < duration:
                return position_func(t)
            return (0, 0)

        return clip.with_position(conditional_position)

    def _apply_swipe_out(self, clip, direction: str, duration: float):
        """
        Apply swipe/push exit transition.

        Creates a slide-out effect to the specified direction.
        """
        width, height = clip.size
        clip_duration = clip.duration

        # Define end positions based on direction
        end_positions = {
            "swipe_left": (-width, 0),     # Slide out to left
            "swipe_right": (width, 0),     # Slide out to right
            "swipe_up": (0, -height),      # Slide out to top
            "swipe_down": (0, height),     # Slide out to bottom
        }

        end_x, end_y = end_positions.get(direction, (0, 0))

        def position_func(t):
            # Only animate during the last `duration` seconds
            transition_start = clip_duration - duration
            if t < transition_start:
                return (0, 0)

            # Ease-in animation
            progress = (t - transition_start) / duration
            ease_progress = progress ** 2  # Quadratic ease-in

            x = end_x * ease_progress
            y = end_y * ease_progress
            return (x, y)

        return clip.with_position(position_func)
