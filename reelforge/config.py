"""Centralized, environment-driven configuration.

All secrets and deployment-specific paths are read from environment variables
(or a local ``.env`` file) — nothing is hardcoded. Copy ``.env.example`` to
``.env`` and fill in your own keys, or export the variables in your shell.

The pipeline degrades gracefully when an API key is missing: the corresponding
stage is skipped or falls back to a free/local alternative rather than crashing.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional


def _load_dotenv() -> None:
    """Minimal .env loader (no external dependency).

    Reads KEY=VALUE lines from a ``.env`` file in the current working directory
    and populates os.environ for any keys that are not already set.
    """
    path = os.path.join(os.getcwd(), ".env")
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key, value = key.strip(), value.strip().strip('"').strip("'")
                os.environ.setdefault(key, value)
    except OSError:
        pass


@dataclass
class Settings:
    """Resolved runtime settings."""

    # --- API credentials (never hardcode; supply via env / .env) -------------
    gemini_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    pexels_api_key: Optional[str] = None
    freesound_api_key: Optional[str] = None

    # --- Input / output paths -------------------------------------------------
    input_video: str = "input.mp4"
    transcript_path: str = os.path.join("samples", "sample_transcript.json")

    # --- Output format --------------------------------------------------------
    width: int = 720
    height: int = 1280

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv()
        return cls(
            gemini_api_key=os.environ.get("GEMINI_API_KEY"),
            openai_api_key=os.environ.get("OPENAI_API_KEY"),
            pexels_api_key=os.environ.get("PEXELS_API_KEY"),
            freesound_api_key=os.environ.get("FREESOUND_API_KEY"),
            input_video=os.environ.get("REELFORGE_INPUT_VIDEO", "input.mp4"),
            transcript_path=os.environ.get(
                "REELFORGE_TRANSCRIPT", os.path.join("samples", "sample_transcript.json")
            ),
        )


# Module-level singleton for convenient import: ``from reelforge.config import settings``
settings = Settings.from_env()
