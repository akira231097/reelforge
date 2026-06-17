import os
import time
from typing import List
from reelforge.models import MontageSegment, GeneratedAsset
try:
    from openai import OpenAI
except ImportError:
    OpenAI = None
    print("Warning: 'openai' library not installed. Please install it to use Sora.")

class VisualGenerator:
    def __init__(self):
        # Prefer OPENAI_API_KEY for the official client, but check SORA_API_KEY as fallback/alternative
        self.api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("SORA_API_KEY")
        if not self.api_key:
            print("Warning: OPENAI_API_KEY or SORA_API_KEY not found in environment variables.")
        
        if OpenAI and self.api_key:
            self.client = OpenAI(api_key=self.api_key)
        else:
            self.client = None

    def generate_assets(self, segments: List[MontageSegment]) -> List[GeneratedAsset]:
        """
        Generates 1 visual for each segment using Sora-2.
        """
        print("\n" + "="*70)
        print("STEP 3: VIDEO GENERATION (Sora 2)")
        print("="*70)
        print(f"Total segments to generate: {len(segments)}")
        print(f"Model: sora-2")
        print(f"Resolution: 720x1280 (9:16 portrait)")
        print(f"Duration per video: 4 seconds")

        generated_assets = []
        output_dir = "assets"
        os.makedirs(output_dir, exist_ok=True)

        for i, segment in enumerate(segments):
            # Construct Sora-specific prompt
            sora_prompt = f"{segment.visual_description}, portrait 9:16 video, highly detailed, 4k"

            print(f"\n{'─'*70}")
            print(f"🎬 SEGMENT {i+1}/{len(segments)}")
            print(f"{'─'*70}")
            print(f"Timestamp: {segment.start_time:.1f}s → {segment.end_time:.1f}s")
            print(f"Prompt: {sora_prompt[:100]}...")

            filename = f"segment_{i}.mp4"
            filepath = os.path.join(output_dir, filename)

            if self.client:
                try:
                    # 1. Start Render Job
                    duration_seconds = segment.end_time - segment.start_time
                    sora_duration = "4"

                    print(f"\n📤 Submitting job to Sora API...")
                    print(f"   Requested duration: {duration_seconds:.1f}s → Using Sora duration: {sora_duration}s")
                    start_time = time.time()

                    video = self.client.videos.create(
                        model="sora-2",
                        prompt=sora_prompt,
                        size="720x1280",
                        seconds=sora_duration
                    )
                    print(f"   ✅ Job submitted! ID: {video.id}")

                    # 2. Poll for Completion
                    print(f"\n⏳ Waiting for video generation...")
                    last_progress = 0
                    poll_count = 0
                    while video.status in ("queued", "in_progress"):
                        time.sleep(5)
                        poll_count += 1
                        elapsed = int(time.time() - start_time)
                        video = self.client.videos.retrieve(video.id)
                        current_progress = getattr(video, 'progress', 0)

                        # Warn if progress goes backwards (shouldn't happen)
                        if current_progress < last_progress:
                            print(f"   ⚠️  WARNING: Progress went backwards! {last_progress}% → {current_progress}%")

                        # Show progress bar
                        bar_length = 30
                        filled = int(bar_length * current_progress / 100)
                        bar = "█" * filled + "░" * (bar_length - filled)

                        print(f"   [{bar}] {current_progress}% | {elapsed}s elapsed | Poll #{poll_count}")
                        last_progress = current_progress

                    total_time = int(time.time() - start_time)

                    if video.status == "completed":
                        # 3. Download Content
                        print(f"\n✅ Generation completed in {total_time}s!")
                        print(f"📥 Downloading video...")
                        content = self.client.videos.download_content(video.id, variant="video")
                        content.write_to_file(filepath)

                        # Validate the downloaded video
                        if not os.path.exists(filepath):
                            raise Exception(f"Video file was not saved: {filepath}")

                        file_size = os.path.getsize(filepath)
                        if file_size < 1000:  # Less than 1KB is likely an error
                            raise Exception(f"Downloaded video is too small ({file_size} bytes): {filepath}")

                        file_size_mb = file_size / (1024 * 1024)
                        print(f"   ✅ Saved: {filepath} ({file_size_mb:.2f} MB)")
                    else:
                        error_msg = getattr(video, 'error', 'Unknown error')
                        print(f"\n❌ Generation failed: {error_msg}")
                        print(f"   Creating dummy fallback video...")
                        self._create_dummy_video(filepath)

                except Exception as e:
                    print(f"\n❌ Error during Sora generation: {e}")
                    print(f"   Creating dummy fallback video...")
                    self._create_dummy_video(filepath)
            else:
                # Mock generation if client not available
                print(f"\n⚠️  Sora client not available. Creating mock video...")
                self._create_dummy_video(filepath)

            asset = GeneratedAsset(
                segment=segment,
                video_path=filepath
            )
            generated_assets.append(asset)

        print(f"\n{'='*70}")
        print(f"✅ Video generation complete! {len(generated_assets)} videos ready.")
        print(f"{'='*70}\n")

        return generated_assets

    def generate_single(
        self,
        segment: MontageSegment,
        output_filename: str = None
    ) -> GeneratedAsset:
        """
        Generate a single video for one segment.

        Added for use by AssetRouter.

        Args:
            segment: MontageSegment to generate
            output_filename: Optional custom filename

        Returns:
            GeneratedAsset with video_path
        """
        output_dir = "assets"
        os.makedirs(output_dir, exist_ok=True)

        if output_filename:
            filepath = os.path.join(output_dir, output_filename)
        else:
            timestamp = int(time.time())
            filepath = os.path.join(output_dir, f"sora_{timestamp}.mp4")

        # Construct Sora-specific prompt
        sora_prompt = f"{segment.visual_description}, portrait 9:16 video, highly detailed, 4k"

        print(f"\n🎬 Generating single Sora video...")
        print(f"   Timestamp: {segment.start_time:.1f}s → {segment.end_time:.1f}s")
        print(f"   Prompt: {sora_prompt[:80]}...")

        if self.client:
            try:
                # Start Render Job
                sora_duration = "4"

                print(f"\n   📤 Submitting job to Sora API...")
                start_time = time.time()

                video = self.client.videos.create(
                    model="sora-2",
                    prompt=sora_prompt,
                    size="720x1280",
                    seconds=sora_duration
                )
                print(f"   ✅ Job submitted! ID: {video.id}")

                # Poll for Completion
                print(f"\n   ⏳ Waiting for video generation...")
                while video.status in ("queued", "in_progress"):
                    time.sleep(5)
                    elapsed = int(time.time() - start_time)
                    video = self.client.videos.retrieve(video.id)
                    progress = getattr(video, 'progress', 0)
                    print(f"   Progress: {progress}% | {elapsed}s elapsed")

                total_time = int(time.time() - start_time)

                if video.status == "completed":
                    print(f"\n   ✅ Generation completed in {total_time}s!")
                    print(f"   📥 Downloading video...")
                    content = self.client.videos.download_content(video.id, variant="video")
                    content.write_to_file(filepath)

                    # Validate the downloaded video
                    if not os.path.exists(filepath):
                        raise Exception(f"Video file was not saved: {filepath}")

                    file_size = os.path.getsize(filepath)
                    if file_size < 1000:
                        raise Exception(f"Downloaded video is too small ({file_size} bytes)")

                    file_size_mb = file_size / (1024 * 1024)
                    print(f"   ✅ Saved: {filepath} ({file_size_mb:.2f} MB)")

                    return GeneratedAsset(
                        segment=segment,
                        video_path=filepath
                    )
                else:
                    error_msg = getattr(video, 'error', 'Unknown error')
                    print(f"\n   ❌ Generation failed: {error_msg}")
                    self._create_dummy_video(filepath)

            except Exception as e:
                print(f"\n   ❌ Error during Sora generation: {e}")
                self._create_dummy_video(filepath)
        else:
            print(f"\n   ⚠️ Sora client not available. Creating mock video...")
            self._create_dummy_video(filepath)

        return GeneratedAsset(
            segment=segment,
            video_path=filepath
        )

    def _create_dummy_video(self, filepath):
        if not os.path.exists(filepath):
            with open(filepath, 'w') as f:
                f.write("dummy video content")
