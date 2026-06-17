"""Load word-level transcripts into the rich :class:`TranscriptData` model.

A transcript is the backbone of the whole pipeline — every downstream stage
(caption timing, emphasis highlighting, segment anchoring) relies on accurate
per-word start/end times.

This loader is deliberately backend-agnostic. In a production deployment the
transcript might live in object storage, a database, or be produced on the fly
by a speech-to-text service; here it is loaded from a local JSON file (or any
HTTP URL), so the project is fully self-contained and runnable.

Expected JSON schema (see ``samples/sample_transcript.json``)::

    {
        "clip_id": "demo-001",
        "duration": 12.34,                 # optional; derived if absent
        "words": [
            {"word": "Hello", "start_time": 0.00, "end_time": 0.32},
            {"word": "world", "start_time": 0.32, "end_time": 0.78}
        ]
    }

A bare list of word objects is also accepted.
"""
from __future__ import annotations

import json
from typing import Any, List

import requests

from reelforge.models import TranscriptData, WordTimestamp


class TranscriptLoader:
    """Loads transcripts from a local file or remote URL into TranscriptData."""

    def load(self, source: str, clip_id: str) -> TranscriptData:
        """Load a transcript from a local path or http(s) URL.

        Args:
            source: Local file path or http(s):// URL to a transcript JSON.
            clip_id: Identifier used to tag the resulting TranscriptData.

        Returns:
            A populated :class:`TranscriptData`.
        """
        if source.startswith("http://") or source.startswith("https://"):
            return self._load_from_url(source, clip_id)
        return self._load_from_file(source, clip_id)

    # ------------------------------------------------------------------ #
    # Sources
    # ------------------------------------------------------------------ #
    def _load_from_file(self, path: str, clip_id: str) -> TranscriptData:
        print(f"   Loading transcript from file: {path}")
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return self._parse(data, clip_id)

    def _load_from_url(self, url: str, clip_id: str) -> TranscriptData:
        print(f"   Fetching transcript from URL: {url}")
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            return self._parse(response.json(), clip_id)
        except requests.RequestException as exc:
            raise RuntimeError(f"Failed to fetch transcript from {url}: {exc}") from exc

    # ------------------------------------------------------------------ #
    # Parsing
    # ------------------------------------------------------------------ #
    def _parse(self, data: Any, clip_id: str) -> TranscriptData:
        """Parse a transcript payload into TranscriptData, skipping bad words."""
        if isinstance(data, list):
            raw_words = data
        elif isinstance(data, dict):
            raw_words = data.get("words", [])
        else:
            raise ValueError(f"Unsupported transcript payload type: {type(data)}")

        if not raw_words:
            raise ValueError("Transcript contains no words")

        words: List[WordTimestamp] = []
        for w in raw_words:
            try:
                words.append(
                    WordTimestamp(
                        word=w["word"],
                        start_time=float(w["start_time"]),
                        end_time=float(w["end_time"]),
                        is_emphasis=False,  # set later by the analyzer
                    )
                )
            except (KeyError, ValueError, TypeError) as exc:
                print(f"   Skipping malformed word entry {w!r}: {exc}")
                continue

        if not words:
            raise ValueError("No valid words found in transcript")

        # Duration: prefer explicit value, else derive from the last word.
        duration = 0.0
        if isinstance(data, dict) and data.get("duration"):
            duration = float(data["duration"])
        if duration <= 0:
            duration = max(w.end_time for w in words)

        print(f"   Parsed {len(words)} words ({duration:.2f}s)")
        return TranscriptData(clip_id=clip_id, words=words, duration=duration)

    def create_basic_transcript(self, text: str, clip_id: str) -> TranscriptData:
        """Fallback: build a transcript from plain text with no timing data.

        Used when only the raw text is available. All timestamps are 0.0, so
        timing-dependent stages degrade gracefully rather than crash.
        """
        print("   Creating basic transcript (no timing data available)")
        words = [
            WordTimestamp(word=token, start_time=0.0, end_time=0.0, is_emphasis=False)
            for token in text.split()
        ]
        return TranscriptData(clip_id=clip_id, words=words, duration=0.0)
