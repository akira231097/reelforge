"""
Music Engine

Adds intelligent background music that enhances without overpowering:
1. Gemini Classification → What type of music fits this content?
2. Freesound Fetching → Get royalty-free tracks (CC licensed)
3. Audio Ducking → Automatically lower music when speaker talks

Based on research:
- Freesound API v2: https://freesound.org/docs/api/resources_apiv2.html
- FFmpeg sidechaincompress: https://ffmpeg.org/ffmpeg-filters.html#sidechaincompress
"""

import os
import subprocess
import time
import sys
import json
import requests
from typing import List, Optional

from reelforge.models import (
    MusicClassification,
    MusicTrack,
    MusicProcessingResult
)

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')

# Try importing Gemini
try:
    from google import genai
    from google.genai import types
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False
    print("Warning: google-genai not available. Music classification will use defaults.")


class MusicClassifier:
    """
    Uses Gemini to classify what music fits the content.

    Analyzes transcript and content energy to recommend:
    - Mood (uplifting, calm, dramatic, etc.)
    - Genre (lo-fi, cinematic, ambient, etc.)
    - Search queries for music APIs
    """

    MUSIC_SCHEMA = {
        "type": "object",
        "properties": {
            "mood": {
                "type": "string",
                "enum": [
                    "uplifting", "motivational", "calm", "intense",
                    "dramatic", "playful", "melancholic", "mysterious",
                    "energetic", "hopeful"
                ]
            },
            "genre": {
                "type": "string",
                "enum": [
                    "lo-fi", "cinematic", "electronic", "acoustic",
                    "ambient", "corporate", "epic", "jazz",
                    "classical", "indie", "pop"
                ]
            },
            "energy": {
                "type": "string",
                "enum": ["low", "medium", "high"]
            },
            "tempo": {
                "type": "string",
                "enum": ["slow", "medium", "fast"]
            },
            "instruments": {
                "type": "array",
                "items": {"type": "string"}
            },
            "search_queries": {
                "type": "array",
                "items": {"type": "string"}
            },
            "reasoning": {
                "type": "string"
            }
        },
        "required": ["mood", "genre", "energy", "tempo", "search_queries"]
    }

    def __init__(self):
        if GEMINI_AVAILABLE:
            api_key = os.environ.get("GEMINI_API_KEY")
            if api_key:
                self.client = genai.Client(api_key=api_key)
            else:
                self.client = None
        else:
            self.client = None

    def classify(self, transcript: str, content_energy: str = "medium") -> MusicClassification:
        """
        Classify what music fits this content.

        Args:
            transcript: The speaker's words
            content_energy: From analyzer ("low", "medium", "high")

        Returns:
            MusicClassification with mood, genre, search queries
        """
        if not self.client:
            return self._default_classification(content_energy)

        prompt = f"""You are a music supervisor for short-form video content (TikTok, Reels, Shorts).

SPEAKER'S TRANSCRIPT:
{transcript[:2000]}  # Truncate for efficiency

CONTENT ENERGY LEVEL: {content_energy}

TASK: Recommend background music that will:
1. ENHANCE the emotional impact without overpowering the voice
2. Match the content's mood and energy
3. Be appropriate for social media

GUIDELINES:
- Motivational/business content → uplifting, corporate, or lo-fi
- Storytelling → cinematic, ambient, or acoustic
- Comedy/casual → playful, lo-fi, or indie
- Intense/dramatic → epic, electronic, or dramatic
- Educational → calm, ambient, or lo-fi

Provide 3-5 search queries that will find royalty-free music matching your recommendation.
Keep queries simple (2-4 words each) for best API results.

Good search query examples:
- "ambient background music"
- "uplifting corporate"
- "lo-fi chill beats"
- "cinematic emotional piano"
"""

        try:
            response = self.client.models.generate_content(
                model="gemini-2.0-flash",
                contents=[types.Content(
                    role="user",
                    parts=[types.Part(text=prompt)]
                )],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=self.MUSIC_SCHEMA
                )
            )

            result = json.loads(response.text)
            return MusicClassification(**result)

        except Exception as e:
            print(f"   Gemini classification failed: {e}")
            return self._default_classification(content_energy)

    def _default_classification(self, energy: str) -> MusicClassification:
        """Fallback classification based on energy level."""
        defaults = {
            "low": MusicClassification(
                mood="calm",
                genre="ambient",
                energy="low",
                tempo="slow",
                instruments=["piano", "synth pad"],
                search_queries=["ambient background music", "calm piano", "soft atmospheric"],
                reasoning="Default calm classification for low-energy content"
            ),
            "medium": MusicClassification(
                mood="uplifting",
                genre="corporate",
                energy="medium",
                tempo="medium",
                instruments=["piano", "acoustic guitar"],
                search_queries=["uplifting background music", "corporate motivational", "inspiring acoustic"],
                reasoning="Default uplifting classification for medium-energy content"
            ),
            "high": MusicClassification(
                mood="energetic",
                genre="electronic",
                energy="high",
                tempo="fast",
                instruments=["synth", "drums"],
                search_queries=["energetic background music", "upbeat electronic", "driving beat"],
                reasoning="Default energetic classification for high-energy content"
            )
        }
        return defaults.get(energy, defaults["medium"])


class FreesoundFetcher:
    """
    Fetches royalty-free music from Freesound.org.

    API Documentation: https://freesound.org/docs/api/resources_apiv2.html

    Key features:
    - Preview files (preview-hq-mp3) accessible without OAuth
    - Text search with duration filtering
    - Creative Commons licensed
    """

    API_URL = "https://freesound.org/apiv2"

    def __init__(self):
        self.api_key = os.environ.get("FREESOUND_API_KEY")
        if not self.api_key:
            print("Warning: FREESOUND_API_KEY not set. Music fetching will be limited.")

    def search(
        self,
        classification: MusicClassification,
        min_duration: float = 30.0,
        max_duration: float = 300.0
    ) -> List[MusicTrack]:
        """
        Search Freesound for background music.

        Args:
            classification: Music classification from Gemini
            min_duration: Minimum track length in seconds
            max_duration: Maximum track length in seconds

        Returns:
            List of matching MusicTrack objects
        """
        if not self.api_key:
            return []

        tracks = []

        for query in classification.search_queries[:3]:
            try:
                response = requests.get(
                    f"{self.API_URL}/search/text/",
                    params={
                        "query": query,
                        "filter": f"duration:[{min_duration} TO {max_duration}]",
                        "sort": "rating_desc",
                        "fields": "id,name,duration,previews,license,username,tags",
                        "page_size": 5,
                        "token": self.api_key
                    },
                    timeout=10
                )

                if response.status_code == 200:
                    data = response.json()
                    for result in data.get("results", []):
                        # Get high-quality preview URL (no OAuth needed)
                        previews = result.get("previews", {})
                        preview_url = previews.get("preview-hq-mp3") or previews.get("preview-lq-mp3")

                        if preview_url:
                            tracks.append(MusicTrack(
                                id=str(result["id"]),
                                title=result.get("name", "Unknown"),
                                duration=result.get("duration", 0),
                                download_url=preview_url,
                                source="freesound",
                                license=result.get("license"),
                                username=result.get("username")
                            ))
                else:
                    print(f"   Freesound API error: {response.status_code}")

            except Exception as e:
                print(f"   Freesound search failed for '{query}': {e}")

        # Remove duplicates by ID
        seen = set()
        unique_tracks = []
        for track in tracks:
            if track.id not in seen:
                seen.add(track.id)
                unique_tracks.append(track)

        return unique_tracks

    def download(self, track: MusicTrack, output_path: str) -> Optional[str]:
        """
        Download a music track.

        Args:
            track: MusicTrack to download
            output_path: Where to save the file

        Returns:
            Path to downloaded file, or None if failed
        """
        try:
            response = requests.get(track.download_url, stream=True, timeout=30)

            if response.status_code == 200:
                os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
                with open(output_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)
                return output_path
            else:
                print(f"   Download failed: HTTP {response.status_code}")
                return None

        except Exception as e:
            print(f"   Download error: {e}")
            return None


class AudioDucker:
    """
    Applies sidechain compression to duck music under voice.

    Uses FFmpeg's sidechaincompress filter.
    Documentation: https://ffmpeg.org/ffmpeg-filters.html#sidechaincompress

    The key insight: Voice triggers the sidechain, reducing music volume
    dynamically so speech is always clear.
    """

    # Ducking presets for different content types
    PRESETS = {
        "podcast": {
            # Voice is priority, music very subtle
            "threshold": 0.015,
            "ratio": 10,
            "attack": 3,
            "release": 150,
            "music_volume": 0.12
        },
        "motivational": {
            # Music more prominent, dramatic effect
            "threshold": 0.025,
            "ratio": 6,
            "attack": 10,
            "release": 300,
            "music_volume": 0.25
        },
        "storytelling": {
            # Balanced, music complements narrative
            "threshold": 0.02,
            "ratio": 8,
            "attack": 5,
            "release": 250,
            "music_volume": 0.20
        },
        "high_energy": {
            # Music stays more present
            "threshold": 0.03,
            "ratio": 5,
            "attack": 15,
            "release": 400,
            "music_volume": 0.30
        },
        "default": {
            "threshold": 0.02,
            "ratio": 8,
            "attack": 5,
            "release": 200,
            "music_volume": 0.18
        }
    }

    def __init__(self, preset: str = "default"):
        self.settings = self.PRESETS.get(preset, self.PRESETS["default"]).copy()

    def get_preset_for_energy(self, energy: str) -> dict:
        """Get appropriate preset based on content energy."""
        energy_map = {
            "low": "podcast",
            "medium": "storytelling",
            "high": "motivational"
        }
        preset_name = energy_map.get(energy, "default")
        return self.PRESETS.get(preset_name, self.PRESETS["default"])

    def duck_and_mix(
        self,
        video_path: str,
        music_path: str,
        output_path: str,
        video_duration: float,
        energy: str = "medium"
    ) -> Optional[str]:
        """
        Apply ducking and mix voice + music into the video.

        Pipeline:
        1. Prepare music (loop/trim to match video duration)
        2. Apply sidechain compression (duck music when voice detected)
        3. Mix ducked music with original voice
        4. Replace audio in video

        Args:
            video_path: Input video with voice
            music_path: Background music file
            output_path: Final video output
            video_duration: Video length in seconds
            energy: Content energy level

        Returns:
            Path to output file, or None if failed
        """
        settings = self.get_preset_for_energy(energy)

        print(f"\n   Ducking settings (preset: {energy}):")
        print(f"      Threshold: {settings['threshold']}")
        print(f"      Ratio: {settings['ratio']}")
        print(f"      Music volume: {settings['music_volume']}")

        # Prepare music (loop if needed)
        prepared_music = self._prepare_music(music_path, video_duration)
        if not prepared_music:
            print("   Failed to prepare music")
            return None

        # Build the sidechain compression filter
        # [0:a] = video's audio (voice)
        # [1:a] = music
        #
        # Process:
        # 1. Set music volume
        # 2. Split voice for sidechain input and final mix
        # 3. Apply sidechaincompress: music is compressed when voice is detected
        # 4. Mix the ducked music with original voice

        filter_complex = (
            f"[1:a]volume={settings['music_volume']}[music_vol];"
            f"[0:a]asplit=2[voice][sc];"
            f"[music_vol][sc]sidechaincompress="
            f"threshold={settings['threshold']}:"
            f"ratio={settings['ratio']}:"
            f"attack={settings['attack']}:"
            f"release={settings['release']}:"
            f"level_sc=0.8[ducked];"
            f"[voice][ducked]amix=inputs=2:duration=first:weights=1 0.8:normalize=0[final]"
        )

        cmd = [
            'ffmpeg', '-y',
            '-i', video_path,           # Input 0: Video with voice
            '-i', prepared_music,       # Input 1: Prepared music
            '-filter_complex', filter_complex,
            '-map', '0:v',              # Keep original video
            '-map', '[final]',          # Use mixed audio
            '-c:v', 'copy',             # Copy video stream
            '-c:a', 'aac',              # Encode audio as AAC
            '-b:a', '192k',
            '-ar', '44100',
            output_path
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300  # 5 minute timeout
            )

            if result.returncode != 0:
                print(f"   FFmpeg ducking failed: {result.stderr[:300]}")
                return None

            # Cleanup temp file
            if prepared_music.startswith("temp/") and os.path.exists(prepared_music):
                os.remove(prepared_music)

            return output_path

        except subprocess.TimeoutExpired:
            print("   FFmpeg ducking timed out")
            return None
        except Exception as e:
            print(f"   Ducking error: {e}")
            return None

    def _prepare_music(self, music_path: str, target_duration: float) -> Optional[str]:
        """
        Prepare music track: loop if too short, trim if too long.
        Adds fade out at the end.
        """
        # Get music duration
        try:
            probe_cmd = [
                'ffprobe', '-v', 'quiet',
                '-show_entries', 'format=duration',
                '-of', 'csv=p=0',
                music_path
            ]
            probe = subprocess.run(probe_cmd, capture_output=True, text=True)
            music_duration = float(probe.stdout.strip())
        except:
            music_duration = 60  # Assume 60s if probe fails

        output_path = "temp/prepared_music.wav"
        os.makedirs("temp", exist_ok=True)

        # Fade out duration (last 10% or 3 seconds, whichever is smaller)
        fade_duration = min(3.0, target_duration * 0.1)
        fade_start = target_duration - fade_duration

        try:
            if music_duration < target_duration:
                # Loop music to fill duration
                loops_needed = int(target_duration / music_duration) + 1
                cmd = [
                    'ffmpeg', '-y',
                    '-stream_loop', str(loops_needed),
                    '-i', music_path,
                    '-t', str(target_duration),
                    '-af', f'afade=t=out:st={fade_start}:d={fade_duration}',
                    '-acodec', 'pcm_s16le',
                    '-ar', '44100',
                    '-ac', '2',
                    output_path
                ]
            else:
                # Trim music with fade out
                cmd = [
                    'ffmpeg', '-y',
                    '-i', music_path,
                    '-t', str(target_duration),
                    '-af', f'afade=t=out:st={fade_start}:d={fade_duration}',
                    '-acodec', 'pcm_s16le',
                    '-ar', '44100',
                    '-ac', '2',
                    output_path
                ]

            result = subprocess.run(cmd, capture_output=True, text=True)

            if result.returncode == 0 and os.path.exists(output_path):
                return output_path
            else:
                print(f"   Music preparation failed: {result.stderr[:200]}")
                return None

        except Exception as e:
            print(f"   Music preparation error: {e}")
            return None


class MusicEngine:
    """
    Orchestrates the complete background music pipeline.

    1. Classify content → music style (Gemini)
    2. Fetch matching music (Freesound)
    3. Apply ducking (FFmpeg sidechaincompress)
    4. Mix with original audio
    """

    # Bundled fallback tracks (relative to assets/music/)
    FALLBACK_TRACKS = {
        "uplifting": "uplifting_corporate.mp3",
        "calm": "ambient_lofi.mp3",
        "dramatic": "cinematic_tension.mp3",
        "energetic": "electronic_upbeat.mp3",
        "default": "neutral_background.mp3"
    }

    def __init__(self, music_dir: str = "assets/music"):
        self.classifier = MusicClassifier()
        self.fetcher = FreesoundFetcher()
        self.ducker = AudioDucker()
        self.music_dir = music_dir

    def add_background_music(
        self,
        video_path: str,
        transcript: str,
        content_energy: str = "medium",
        output_path: str = None
    ) -> MusicProcessingResult:
        """
        Complete pipeline to add background music.

        Args:
            video_path: Input video file
            transcript: Speaker's words (for classification)
            content_energy: "low", "medium", or "high"
            output_path: Where to save final video (default: temp/with_music.mp4)

        Returns:
            MusicProcessingResult with details
        """
        start_time = time.time()

        if output_path is None:
            output_path = "temp/with_music.mp4"

        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        os.makedirs("temp", exist_ok=True)

        print("\n" + "="*70)
        print("BACKGROUND MUSIC")
        print("="*70)

        # Get video duration
        duration = self._get_duration(video_path)
        print(f"Video duration: {duration:.1f}s")

        # Step 1: Classify what music fits
        print("\n   Step 1: Classifying music style...")
        classification = self.classifier.classify(transcript, content_energy)
        print(f"      Mood: {classification.mood}")
        print(f"      Genre: {classification.genre}")
        print(f"      Energy: {classification.energy}")
        print(f"      Queries: {classification.search_queries[:3]}")

        # Step 2: Fetch music
        print("\n   Step 2: Fetching matching music...")
        music_path, track = self._fetch_music(classification, duration)

        if not music_path:
            print("   No music available - copying video without background music")
            import shutil
            shutil.copy(video_path, output_path)
            return MusicProcessingResult(
                input_path=video_path,
                output_path=output_path,
                classification=classification,
                track_used=None,
                ducking_applied=False,
                processing_time=time.time() - start_time
            )

        print(f"      Using: {track.title if track else 'fallback'}")
        print(f"      Source: {track.source if track else 'local'}")

        # Step 3: Apply ducking and mix
        print("\n   Step 3: Applying audio ducking...")
        result = self.ducker.duck_and_mix(
            video_path=video_path,
            music_path=music_path,
            output_path=output_path,
            video_duration=duration,
            energy=content_energy
        )

        if not result:
            print("   Ducking failed - copying video without background music")
            import shutil
            shutil.copy(video_path, output_path)
            return MusicProcessingResult(
                input_path=video_path,
                output_path=output_path,
                classification=classification,
                track_used=track,
                ducking_applied=False,
                processing_time=time.time() - start_time
            )

        elapsed = time.time() - start_time

        print(f"\n   Background music added in {elapsed:.1f}s")
        print(f"   Output: {output_path}")

        return MusicProcessingResult(
            input_path=video_path,
            output_path=output_path,
            classification=classification,
            track_used=track,
            ducking_applied=True,
            processing_time=elapsed
        )

    def _fetch_music(
        self,
        classification: MusicClassification,
        min_duration: float
    ) -> tuple:
        """
        Fetch music with fallback chain.

        Returns:
            Tuple of (music_path, MusicTrack or None)
        """
        # Try Freesound first
        if self.fetcher.api_key:
            try:
                tracks = self.fetcher.search(classification, min_duration=min_duration)

                # Filter for tracks long enough
                valid_tracks = [t for t in tracks if t.duration >= min_duration]

                if valid_tracks:
                    best = valid_tracks[0]
                    output = f"temp/music_{best.id}.mp3"

                    downloaded = self.fetcher.download(best, output)
                    if downloaded:
                        return downloaded, best

            except Exception as e:
                print(f"      Freesound failed: {e}")

        # Fallback to bundled track
        fallback_key = classification.mood if classification.mood in self.FALLBACK_TRACKS else "default"
        fallback_file = os.path.join(self.music_dir, self.FALLBACK_TRACKS[fallback_key])

        if os.path.exists(fallback_file):
            print(f"      Using bundled fallback: {fallback_key}")
            return fallback_file, MusicTrack(
                id="fallback",
                title=f"Bundled {fallback_key}",
                duration=60,
                download_url="",
                source="local"
            )

        # No music available
        print("      No music sources available")
        return None, None

    def _get_duration(self, video_path: str) -> float:
        """Get video duration in seconds."""
        try:
            cmd = [
                'ffprobe', '-v', 'quiet',
                '-show_entries', 'format=duration',
                '-of', 'csv=p=0',
                video_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            return float(result.stdout.strip())
        except:
            return 60.0  # Default fallback
