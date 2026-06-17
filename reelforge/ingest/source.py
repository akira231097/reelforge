"""Clip data source — the single entry point that assembles a :class:`ClipData`.

Architectural note
------------------
In a production deployment this layer typically fetches clip metadata from a
relational database and the matching transcript from object storage, keyed by a
clip id. That backend is intentionally abstracted away here: ``ClipSource`` is a
thin, swappable adapter that loads everything from the local filesystem (paths
come from :mod:`reelforge.config`), keeping the project self-contained, runnable,
and free of any infrastructure coupling.

To plug in a real backend, subclass ``ClipSource`` and override
:meth:`_resolve_transcript_source` / :meth:`_resolve_video_path` (and optionally
:meth:`_resolve_context`) — the rest of the pipeline is unaffected.
"""
from __future__ import annotations

import os

from reelforge.config import settings
from reelforge.ingest.transcript_loader import TranscriptLoader
from reelforge.models import ClipData


class ClipSource:
    """Assembles a ClipData (context + word-level transcript + video) for a clip."""

    def __init__(self) -> None:
        self.transcript_loader = TranscriptLoader()

    def load(self, clip_id: str) -> ClipData:
        """Load everything the pipeline needs for ``clip_id``.

        Returns:
            ClipData with context text, rich transcript, video path, and duration.
        """
        print(f"\n{'='*70}")
        print("CLIP SOURCE: assembling clip data")
        print(f"{'='*70}")
        print(f"   Clip ID: {clip_id}")

        transcript_source = self._resolve_transcript_source(clip_id)
        video_path = self._resolve_video_path(clip_id)

        # Load the word-level transcript, falling back to an empty-timing
        # transcript if the source is missing/unreadable so the run never dies.
        try:
            transcript = self.transcript_loader.load(transcript_source, clip_id)
        except Exception as exc:  # noqa: BLE001 - graceful degradation by design
            print(f"   Transcript load failed ({exc}); using basic fallback transcript.")
            transcript = self.transcript_loader.create_basic_transcript("", clip_id)

        context = self._resolve_context(clip_id, transcript)
        duration = transcript.duration if transcript.duration > 0 else 60.0

        print(f"\n   Context: {len(context)} chars | Words: {len(transcript.words)} | "
              f"Duration: {duration:.2f}s | Video: {video_path}")
        print(f"{'='*70}\n")

        return ClipData(
            clip_id=clip_id,
            context=context,
            transcript=transcript,
            video_path=video_path,
            duration=duration,
        )

    # ------------------------------------------------------------------ #
    # Backend resolution hooks (override these to plug in a real backend)
    # ------------------------------------------------------------------ #
    def _resolve_transcript_source(self, clip_id: str) -> str:
        """Return a path/URL to the transcript for ``clip_id``.

        Default: the configured transcript path. A real implementation would
        look this up by clip id in a database / object store.
        """
        return settings.transcript_path

    def _resolve_video_path(self, clip_id: str) -> str:
        """Return the local path to the source video for ``clip_id``."""
        return settings.input_video

    def _resolve_context(self, clip_id: str, transcript) -> str:
        """Return the plain-text context for the clip.

        Default: reconstruct it from the transcript words.
        """
        return transcript.get_text()
