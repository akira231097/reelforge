"""ReelForge — an AI pipeline that forges scroll-stopping vertical reels from
talking-head video.

The package is organized by pipeline stage:

    reelforge.ingest     load a clip's transcript + source video
    reelforge.analysis   Gemini "Director" (segments, zoom, emphasis)
    reelforge.routing    asset routing (Sora / stock) with quality gating
    reelforge.effects    caption rendering + face-tracked zoom
    reelforge.compose    stitching, audio mastering, color, music
    reelforge.quality    Gemini quality evaluation
    reelforge.models     shared Pydantic domain models
    reelforge.config     environment-based configuration
"""

__version__ = "0.1.0"
