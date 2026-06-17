"""
Zoom Engine

Face-tracking digital zoom using MediaPipe and OpenCV.
Creates dynamic "camera operator" movement by cropping and resizing frames.
"""

import sys
import cv2
import numpy as np
from typing import List, Tuple, Optional
from reelforge.models import FaceTrack

# Fix Windows console encoding
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

try:
    import mediapipe as mp
except ImportError:
    mp = None
    print("⚠️  MediaPipe not installed. Install with: pip install mediapipe")


class ZoomEngine:
    """
    Face-tracking zoom engine using MediaPipe.

    Features:
    - Real-time face detection frame-by-frame
    - Smooth camera movement (5-frame exponential moving average)
    - Handles detection failures gracefully
    - Digital zoom via crop + resize
    """

    def __init__(
        self,
        smoothing_alpha: float = 0.3,
        default_zoom: float = 1.2,
        min_detection_confidence: float = 0.5,
    ):
        """
        Initialize the zoom engine.

        Args:
            smoothing_alpha: EMA smoothing factor (0.0 = no smoothing, 1.0 = instant)
            default_zoom: Default zoom level (1.0 = no zoom, 1.5 = 50% zoom)
            min_detection_confidence: Minimum confidence for face detection
        """
        self.smoothing_alpha = smoothing_alpha
        self.default_zoom = default_zoom
        self.min_detection_confidence = min_detection_confidence

        # Initialize MediaPipe face detection
        if mp:
            self.face_detection = mp.solutions.face_detection.FaceDetection(
                model_selection=1,  # 1 = full range (5m), 0 = short range (2m)
                min_detection_confidence=self.min_detection_confidence
            )
        else:
            self.face_detection = None
            print("⚠️  MediaPipe not available - zoom engine will use center fallback")

    def track_faces(self, video_path: str) -> List[FaceTrack]:
        """
        Extract face center for every frame in the video.

        This is the core face tracking algorithm:
        1. Read video frame-by-frame
        2. Detect face using MediaPipe
        3. Extract center coordinates (normalized 0.0 to 1.0)
        4. Apply smoothing to prevent jitter
        5. Handle detection failures with fallback

        Args:
            video_path: Path to input video file

        Returns:
            List of FaceTrack objects (one per frame)
        """
        print("\n" + "="*70)
        print("ZOOM ENGINE: Tracking Faces")
        print("="*70)
        print(f"Video: {video_path}")
        print(f"Smoothing: EMA α={self.smoothing_alpha}")
        print(f"Min confidence: {self.min_detection_confidence}")

        if not self.face_detection:
            print("⚠️  MediaPipe not available - using center fallback")
            return self._create_center_fallback_tracks(video_path)

        tracks = []
        cap = cv2.VideoCapture(video_path)

        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {video_path}")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)

        print(f"Total frames: {total_frames}")
        print(f"FPS: {fps}")

        frame_index = 0
        last_valid_track = FaceTrack(center_x=0.5, center_y=0.4, confidence=1.0, frame_index=0)
        detection_failures = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # Convert BGR to RGB for MediaPipe
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            # Detect face
            results = self.face_detection.process(rgb_frame)

            if results.detections:
                # Get first (most confident) detection
                detection = results.detections[0]
                bbox = detection.location_data.relative_bounding_box

                # Calculate center of bounding box (normalized coordinates)
                center_x = bbox.xmin + bbox.width / 2
                center_y = bbox.ymin + bbox.height / 2
                confidence = detection.score[0] if detection.score else 1.0

                track = FaceTrack(
                    center_x=center_x,
                    center_y=center_y,
                    confidence=confidence,
                    frame_index=frame_index
                )
                tracks.append(track)
                last_valid_track = track
            else:
                # Detection failed - use last known position
                detection_failures += 1
                fallback_track = FaceTrack(
                    center_x=last_valid_track.center_x,
                    center_y=last_valid_track.center_y,
                    confidence=0.0,  # Mark as fallback
                    frame_index=frame_index
                )
                tracks.append(fallback_track)

            frame_index += 1

            # Progress indicator
            if frame_index % 100 == 0:
                progress = (frame_index / total_frames) * 100
                print(f"   Progress: {frame_index}/{total_frames} frames ({progress:.1f}%)")

        cap.release()

        # Calculate statistics
        detection_rate = ((total_frames - detection_failures) / total_frames) * 100 if total_frames > 0 else 0

        print(f"\n✅ Face tracking complete!")
        print(f"   Total frames: {total_frames}")
        print(f"   Successful detections: {total_frames - detection_failures}")
        print(f"   Failed detections: {detection_failures}")
        print(f"   Detection rate: {detection_rate:.1f}%")
        print("="*70)

        # Apply smoothing
        return self._smooth_tracks(tracks)

    def _smooth_tracks(self, tracks: List[FaceTrack]) -> List[FaceTrack]:
        """
        Apply Exponential Moving Average (EMA) to face tracks.

        This prevents jittery camera movement by smoothing the coordinates.
        EMA gives more weight to recent frames while considering history.

        Formula: smoothed[i] = α * raw[i] + (1 - α) * smoothed[i-1]

        Args:
            tracks: Raw face tracks

        Returns:
            Smoothed face tracks
        """
        if not tracks:
            return tracks

        print(f"\n🎯 Applying EMA smoothing (α={self.smoothing_alpha})...")

        smoothed = []
        prev_x = tracks[0].center_x
        prev_y = tracks[0].center_y

        for track in tracks:
            # Apply exponential moving average
            smoothed_x = self.smoothing_alpha * track.center_x + (1 - self.smoothing_alpha) * prev_x
            smoothed_y = self.smoothing_alpha * track.center_y + (1 - self.smoothing_alpha) * prev_y

            smoothed_track = FaceTrack(
                center_x=smoothed_x,
                center_y=smoothed_y,
                confidence=track.confidence,
                frame_index=track.frame_index
            )
            smoothed.append(smoothed_track)

            prev_x = smoothed_x
            prev_y = smoothed_y

        print(f"   ✅ Smoothed {len(smoothed)} tracks")
        return smoothed

    def apply_zoom(
        self,
        frame: np.ndarray,
        zoom_level: float,
        center: Tuple[float, float]
    ) -> np.ndarray:
        """
        Apply digital zoom to a frame by cropping and resizing.

        This creates the "punch-in" effect:
        1. Calculate crop region centered on face
        2. Extract that region
        3. Resize back to original size

        Args:
            frame: Input frame (numpy array)
            zoom_level: Zoom factor (1.0 = no zoom, 1.5 = 50% zoom)
            center: (x, y) normalized coordinates (0.0 to 1.0)

        Returns:
            Zoomed frame (same size as input)
        """
        h, w = frame.shape[:2]

        # Calculate crop dimensions
        crop_w = int(w / zoom_level)
        crop_h = int(h / zoom_level)

        # Calculate crop position (centered on face)
        x = int(center[0] * w - crop_w / 2)
        y = int(center[1] * h - crop_h / 2)

        # Clamp to frame boundaries
        x = max(0, min(x, w - crop_w))
        y = max(0, min(y, h - crop_h))

        # Crop the region
        cropped = frame[y:y+crop_h, x:x+crop_w]

        # Resize back to original size
        zoomed = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)

        return zoomed

    def process_video_with_zoom(
        self,
        input_path: str,
        output_path: str,
        tracks: Optional[List[FaceTrack]] = None,
        zoom_level: float = None
    ):
        """
        Process an entire video with face-tracking zoom.

        IMPORTANT: This method preserves the original audio track.

        Args:
            input_path: Input video path
            output_path: Output video path
            tracks: Pre-computed face tracks (if None, will compute)
            zoom_level: Zoom level (if None, uses default)
        """
        print("\n" + "="*70)
        print("ZOOM ENGINE: Processing Video with Zoom")
        print("="*70)

        # Get tracks if not provided
        if tracks is None:
            tracks = self.track_faces(input_path)

        if zoom_level is None:
            zoom_level = self.default_zoom

        # Open input video
        cap = cv2.VideoCapture(input_path)
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {input_path}")

        # Get video properties
        fps = cap.get(cv2.CAP_PROP_FPS)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        print(f"Input: {input_path}")
        print(f"Output: {output_path}")
        print(f"Resolution: {width}x{height}")
        print(f"FPS: {fps}")
        print(f"Zoom level: {zoom_level}x")
        print(f"Total frames: {total_frames}")

        # Create temporary video file (without audio)
        temp_video_path = output_path.replace('.mp4', '_temp_noaudio.mp4')

        # Create video writer
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(temp_video_path, fourcc, fps, (width, height))

        frame_index = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # Get face center for this frame
            if frame_index < len(tracks):
                track = tracks[frame_index]
                center = (track.center_x, track.center_y)
            else:
                # Fallback to center
                center = (0.5, 0.4)

            # Apply zoom
            zoomed_frame = self.apply_zoom(frame, zoom_level, center)

            # Write frame
            out.write(zoomed_frame)

            frame_index += 1
            if frame_index % 100 == 0:
                progress = (frame_index / total_frames) * 100
                print(f"   Processing: {frame_index}/{total_frames} frames ({progress:.1f}%)")

        cap.release()
        out.release()

        # Now merge original audio back using MoviePy
        print(f"\n   Merging original audio track...")
        self._merge_audio(input_path, temp_video_path, output_path)

        # Clean up temp file (with retry for Windows file locking)
        import os
        import time
        if os.path.exists(temp_video_path):
            for attempt in range(3):
                try:
                    time.sleep(0.5)  # Brief delay to ensure file handles are released
                    os.remove(temp_video_path)
                    break
                except PermissionError:
                    if attempt < 2:
                        time.sleep(1)
                    else:
                        print(f"   ⚠️ Could not delete temp file: {temp_video_path}")

        print(f"\n✅ Zoom processing complete!")
        print(f"   Output saved: {output_path}")
        print("="*70)

    def _merge_audio(self, original_video: str, zoomed_video: str, output_path: str):
        """
        Merge audio from original video with zoomed video.

        Uses MoviePy to extract audio and combine with video.
        """
        try:
            from moviepy import VideoFileClip
            MOVIEPY_V2 = True
        except ImportError:
            try:
                from moviepy.editor import VideoFileClip
                MOVIEPY_V2 = False
            except ImportError:
                print("   ⚠️ MoviePy not available - output will have no audio")
                import shutil
                shutil.copy(zoomed_video, output_path)
                return

        zoomed_clip = None
        original_clip = None
        final_clip = None

        try:
            # Load the zoomed video (no audio)
            zoomed_clip = VideoFileClip(zoomed_video)

            # Load original video and extract audio
            original_clip = VideoFileClip(original_video)

            if original_clip.audio is not None:
                # Set the audio from original to zoomed
                final_clip = zoomed_clip.with_audio(original_clip.audio)

                # Write the final video - MoviePy 2.x doesn't support verbose/logger
                final_clip.write_videofile(
                    output_path,
                    codec='libx264',
                    audio_codec='aac'
                )
            else:
                print("   ⚠️ Original video has no audio track")
                zoomed_clip.write_videofile(
                    output_path,
                    codec='libx264'
                )

        except Exception as e:
            print(f"   ⚠️ Audio merge failed: {e}")
            import traceback
            traceback.print_exc()
            import shutil
            shutil.copy(zoomed_video, output_path)

        finally:
            # Always close clips to release file handles
            if final_clip is not None:
                try:
                    final_clip.close()
                except:
                    pass
            if zoomed_clip is not None:
                try:
                    zoomed_clip.close()
                except:
                    pass
            if original_clip is not None:
                try:
                    original_clip.close()
                except:
                    pass

    def _create_center_fallback_tracks(self, video_path: str) -> List[FaceTrack]:
        """
        Create fallback tracks centered at (0.5, 0.4) when MediaPipe unavailable.

        Args:
            video_path: Video path

        Returns:
            List of centered FaceTrack objects
        """
        cap = cv2.VideoCapture(video_path)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()

        tracks = [
            FaceTrack(center_x=0.5, center_y=0.4, confidence=1.0, frame_index=i)
            for i in range(total_frames)
        ]

        print(f"   Created {len(tracks)} center fallback tracks")
        return tracks
