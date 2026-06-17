"""Ingest layer: load a clip's transcript + source video into domain models."""
from reelforge.ingest.source import ClipSource
from reelforge.ingest.transcript_loader import TranscriptLoader

__all__ = ["ClipSource", "TranscriptLoader"]
