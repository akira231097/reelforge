"""Routing layer: decide how each segment is realized (Sora / stock / internal)."""
from reelforge.routing.router import AssetRouter
from reelforge.routing.sora_generator import VisualGenerator
from reelforge.routing.stock_fetcher import StockFetcher

__all__ = ["AssetRouter", "VisualGenerator", "StockFetcher"]
