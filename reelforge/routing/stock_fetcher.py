"""
Stock Footage Fetcher

This module integrates the Pexels API to provide free, high-quality HD stock footage.
It's used as a cost-efficient alternative to Sora for generic B-roll concepts.

Features:
- Portrait orientation filtering (9:16 format)
- Duration matching for segments
- Automatic fallback handling
- Attribution tracking
"""

import os
import time
import requests
from typing import Optional, List, Dict, Any

from reelforge.models import MontageSegment, GeneratedAsset


class StockFetcher:
    """
    Fetches stock footage from Pexels API.

    Pexels provides free, high-quality videos with no attribution required
    (though we track video IDs for optional attribution).
    """

    PEXELS_API_URL = "https://api.pexels.com/videos/search"

    def __init__(self):
        self.api_key = os.environ.get("PEXELS_API_KEY")
        if not self.api_key:
            print("Warning: PEXELS_API_KEY not found in environment variables.")

        # Configuration
        self.output_dir = "assets"
        self.preferred_orientation = "portrait"  # For 9:16 reels
        self.preferred_size = "medium"  # Good balance of quality and speed
        self.max_results = 5  # Fetch top 5 to choose from
        self.target_duration = 4.0  # Default segment duration

        # Ensure output directory exists
        os.makedirs(self.output_dir, exist_ok=True)

    def fetch_for_segment(
        self,
        segment: MontageSegment,
        output_filename: Optional[str] = None,
    ) -> Optional[GeneratedAsset]:
        """
        Search and download stock footage for a segment.

        Args:
            segment: MontageSegment with stock_search_query
            output_filename: Optional custom filename

        Returns:
            GeneratedAsset with video_path, or None if fetch failed
        """
        # Determine search query
        query = segment.stock_search_query
        if not query:
            # Extract keywords from visual description
            query = self._extract_keywords(segment.visual_description)

        print(f"\n📦 Fetching stock footage for: \"{query}\"")

        if not self.api_key:
            print("   ❌ No Pexels API key - using fallback")
            return self._get_fallback_footage(segment, output_filename)

        # Search Pexels
        videos = self._search_pexels(query)

        if not videos:
            print(f"   ⚠️ No results for \"{query}\" - trying fallback query")
            # Try a more generic fallback query
            fallback_query = self._get_fallback_query(query)
            videos = self._search_pexels(fallback_query)

        if not videos:
            print("   ❌ No stock footage found - using generic fallback")
            return self._get_fallback_footage(segment, output_filename)

        # Select best video
        target_duration = segment.end_time - segment.start_time
        best_video = self._select_best_video(videos, target_duration)

        if not best_video:
            print("   ❌ No suitable video found - using fallback")
            return self._get_fallback_footage(segment, output_filename)

        # Download video
        video_path = self._download_video(best_video, output_filename)

        if video_path:
            return GeneratedAsset(
                segment=segment,
                video_path=video_path
            )
        else:
            return self._get_fallback_footage(segment, output_filename)

    def _search_pexels(self, query: str) -> List[Dict[str, Any]]:
        """
        Search Pexels API for videos.

        Args:
            query: Search query (2-4 keywords)

        Returns:
            List of video objects from Pexels API
        """
        try:
            response = requests.get(
                self.PEXELS_API_URL,
                headers={"Authorization": self.api_key},
                params={
                    "query": query,
                    "orientation": self.preferred_orientation,
                    "size": self.preferred_size,
                    "per_page": self.max_results
                },
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()
                videos = data.get("videos", [])
                print(f"   📹 Found {len(videos)} videos for \"{query}\"")
                return videos
            else:
                print(f"   ❌ Pexels API error: {response.status_code}")
                return []

        except requests.RequestException as e:
            print(f"   ❌ Pexels request failed: {e}")
            return []

    def _select_best_video(
        self,
        videos: List[Dict[str, Any]],
        target_duration: float
    ) -> Optional[Dict[str, Any]]:
        """
        Select the best video from search results.

        Selection criteria:
        1. Duration closest to target
        2. Portrait orientation preferred
        3. Higher resolution preferred
        """
        if not videos:
            return None

        scored_videos = []

        for video in videos:
            video_duration = video.get("duration", 0)
            width = video.get("width", 0)
            height = video.get("height", 0)

            # Score based on duration match (lower is better)
            duration_diff = abs(video_duration - target_duration)
            duration_score = max(0, 10 - duration_diff)  # 10 = perfect match

            # Score based on orientation (portrait preferred)
            orientation_score = 5 if height > width else 0

            # Score based on resolution
            resolution_score = min(height / 1000, 2)  # Max 2 points for 2000+ height

            total_score = duration_score + orientation_score + resolution_score

            scored_videos.append({
                "video": video,
                "score": total_score,
                "duration": video_duration
            })

        # Sort by score (highest first)
        scored_videos.sort(key=lambda x: x["score"], reverse=True)

        best = scored_videos[0]
        print(f"   ✅ Selected video: {best['duration']}s duration (score: {best['score']:.1f})")

        return best["video"]

    def _download_video(
        self,
        video: Dict[str, Any],
        output_filename: Optional[str] = None
    ) -> Optional[str]:
        """
        Download video from Pexels.

        Args:
            video: Pexels video object
            output_filename: Optional custom filename

        Returns:
            Path to downloaded file, or None if failed
        """
        video_id = video.get("id")
        video_files = video.get("video_files", [])

        if not video_files:
            print("   ❌ No video files available")
            return None

        # Find best quality portrait video
        best_file = None
        best_height = 0

        for vf in video_files:
            height = vf.get("height", 0)
            width = vf.get("width", 0)

            # Prefer portrait orientation and higher resolution
            if height > width and height > best_height:
                best_file = vf
                best_height = height
            elif best_file is None:
                # Fallback to any available file
                best_file = vf
                best_height = height

        if not best_file:
            print("   ❌ No suitable video file found")
            return None

        download_url = best_file.get("link")
        if not download_url:
            print("   ❌ No download URL available")
            return None

        # Generate filename
        if output_filename:
            filepath = os.path.join(self.output_dir, output_filename)
        else:
            filepath = os.path.join(self.output_dir, f"stock_{video_id}.mp4")

        print(f"   📥 Downloading: {download_url[:50]}...")

        try:
            response = requests.get(download_url, stream=True, timeout=60)
            response.raise_for_status()

            with open(filepath, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)

            file_size_mb = os.path.getsize(filepath) / (1024 * 1024)
            print(f"   ✅ Downloaded: {filepath} ({file_size_mb:.2f} MB)")

            return filepath

        except requests.RequestException as e:
            print(f"   ❌ Download failed: {e}")
            return None

    def _extract_keywords(self, description: str) -> str:
        """
        Extract search keywords from a visual description.

        Simple keyword extraction - takes first few significant words.
        """
        # Remove common filler words
        stop_words = {
            "a", "an", "the", "of", "in", "on", "at", "to", "for", "with",
            "and", "or", "but", "is", "are", "was", "were", "be", "been",
            "close-up", "close", "up", "wide", "shot", "cinematic", "dramatic",
            "portrait", "9:16", "highly", "detailed", "4k"
        }

        words = description.lower().split()
        keywords = [w.strip(".,!?\"'") for w in words if w.lower() not in stop_words]

        # Take first 3-4 meaningful words
        query = " ".join(keywords[:4])

        return query if query else "abstract background"

    def _get_fallback_query(self, original_query: str) -> str:
        """
        Generate a more generic fallback query.
        """
        # Map specific terms to generic ones
        fallback_mappings = {
            "coding": "technology computer",
            "programming": "technology laptop",
            "startup": "business office",
            "entrepreneur": "business success",
            "money": "finance wealth",
            "investment": "finance business",
            "success": "achievement celebration",
            "failure": "challenge struggle",
            "fire": "flames burning",
            "explosion": "energy burst",
        }

        for specific, generic in fallback_mappings.items():
            if specific in original_query.lower():
                return generic

        # Default fallback
        return "business professional"

    def _get_fallback_footage(
        self,
        segment: MontageSegment,
        output_filename: Optional[str] = None
    ) -> Optional[GeneratedAsset]:
        """
        Get fallback footage when Pexels search fails.

        Creates a simple placeholder or uses a pre-cached generic clip.
        """
        print("   📦 Using fallback footage...")

        # Generate filename
        if output_filename:
            filepath = os.path.join(self.output_dir, output_filename)
        else:
            timestamp = int(time.time())
            filepath = os.path.join(self.output_dir, f"fallback_{timestamp}.mp4")

        # Try to fetch a generic abstract background
        if self.api_key:
            generic_queries = [
                "abstract background dark",
                "particles motion",
                "gradient animation",
                "bokeh lights"
            ]

            for query in generic_queries:
                videos = self._search_pexels(query)
                if videos:
                    best = self._select_best_video(videos, self.target_duration)
                    if best:
                        downloaded = self._download_video(best, output_filename)
                        if downloaded:
                            return GeneratedAsset(
                                segment=segment,
                                video_path=downloaded
                            )

        # Ultimate fallback: create a placeholder file
        print("   ⚠️ Creating placeholder fallback file")
        self._create_placeholder(filepath)

        return GeneratedAsset(
            segment=segment,
            video_path=filepath
        )

    def _create_placeholder(self, filepath: str) -> None:
        """Create a placeholder video file."""
        # This is a minimal placeholder
        # In production, you'd want a pre-rendered generic video
        with open(filepath, 'wb') as f:
            f.write(b"placeholder video content")


# Convenience function
def fetch_stock(segment: MontageSegment) -> Optional[GeneratedAsset]:
    """
    Convenience function to fetch stock footage for a segment.

    Usage:
        from reelforge.routing.stock_fetcher import fetch_stock
        asset = fetch_stock(segment)
    """
    fetcher = StockFetcher()
    return fetcher.fetch_for_segment(segment)
