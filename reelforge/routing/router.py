"""
Asset Router - The Central Traffic Controller

This module is the "Brain" that decides how to create a visual.
It routes segments to the appropriate generator based on visual_type,
managing cost efficiency and quality control.

Routing Logic:
- SORA_CINEMATIC → Sora 2 (with evaluation + fallback)
- STOCK_BROLL → Pexels API (free, fast)
- ZOOM_ONLY → None (internal zoom engine)
- TEXT_EMPHASIS → None (internal caption engine)
"""

import os
import time
from typing import List, Optional

from reelforge.models import (
    MontageSegment,
    GeneratedAsset,
    TranscriptData,
    VisualType,
    AssetSource,
    RoutedAsset,
    RoutingDecision,
    RoutingSummary,
    EvaluationGrade,
    ClipEvaluation,
)

from reelforge.routing.sora_generator import VisualGenerator
from reelforge.routing.stock_fetcher import StockFetcher
from reelforge.quality.evaluator import VisualEvaluator


class AssetRouter:
    """
    Asset Router - The "Brain"

    Routes segments to appropriate generators based on visual_type:
    - Sora for high-value cinematic content (with quality evaluation)
    - Pexels for cost-efficient stock footage
    - None for internal engines (zoom/text)
    """

    # Cost estimates (for analytics)
    SORA_COST_PER_VIDEO = 0.50  # Estimated cost per Sora generation
    MAX_SORA_RETRIES = 2  # Maximum regeneration attempts

    def __init__(self):
        self.sora_generator = VisualGenerator()
        self.stock_fetcher = StockFetcher()
        self.evaluator = VisualEvaluator()

        # Configuration
        self.output_dir = "assets"
        os.makedirs(self.output_dir, exist_ok=True)

        # Analytics tracking
        self.routing_decisions: List[RoutingDecision] = []

    def route_segments(
        self,
        segments: List[MontageSegment],
        transcript: TranscriptData,
    ) -> tuple[List[RoutedAsset], RoutingSummary]:
        """
        Route all segments to appropriate generators.

        Args:
            segments: List of MontageSegments with visual_type classification
            transcript: TranscriptData for context extraction

        Returns:
            Tuple of (List[RoutedAsset], RoutingSummary)
        """
        print("\n" + "=" * 70)
        print("ASSET ROUTING (The Brain)")
        print("=" * 70)
        print(f"Total segments to route: {len(segments)}")

        routed_assets = []
        self.routing_decisions = []

        for i, segment in enumerate(segments):
            print(f"\n{'─' * 70}")
            print(f"SEGMENT {i + 1}/{len(segments)}")
            print(f"{'─' * 70}")
            print(f"Time: {segment.start_time:.1f}s → {segment.end_time:.1f}s")
            print(f"Visual Type: {segment.visual_type}")
            print(f"Description: {segment.visual_description[:60]}...")

            # Get transcript context for this segment
            context = self._get_transcript_context(segment, transcript)

            # Route based on visual type
            routed_asset, decision = self._route_single_segment(
                segment=segment,
                segment_index=i,
                context=context
            )

            routed_assets.append(routed_asset)
            self.routing_decisions.append(decision)

        # Generate summary
        summary = self._generate_summary(routed_assets)

        print("\n" + "=" * 70)
        print("ROUTING COMPLETE")
        print("=" * 70)
        print(summary.summary())

        return routed_assets, summary

    def _route_single_segment(
        self,
        segment: MontageSegment,
        segment_index: int,
        context: str,
    ) -> tuple[RoutedAsset, RoutingDecision]:
        """
        Route a single segment to the appropriate generator.

        Implements the routing logic with fallback chains.
        """
        visual_type = self._parse_visual_type(segment.visual_type)
        initial_route = visual_type.value
        final_route = initial_route
        fallback_triggered = False
        fallback_reason = None

        output_filename = f"segment_{segment_index}.mp4"

        # PATH A: SORA_CINEMATIC (High Value)
        if visual_type == VisualType.SORA_CINEMATIC:
            print(f"\n🎬 Path A: Sora Cinematic (High Value)")

            routed_asset = self._handle_sora_path(
                segment=segment,
                context=context,
                output_filename=output_filename
            )

            # Check if fallback was triggered
            if routed_asset.source != AssetSource.SORA:
                fallback_triggered = True
                fallback_reason = "Sora generation failed or quality too low"
                final_route = routed_asset.source.value

        # PATH B: STOCK_BROLL (Efficiency)
        elif visual_type == VisualType.STOCK_BROLL:
            print(f"\n📦 Path B: Stock Footage (Cost-Efficient)")

            routed_asset = self._handle_stock_path(
                segment=segment,
                output_filename=output_filename
            )

        # PATH C: ZOOM_ONLY (Internal)
        elif visual_type == VisualType.ZOOM_ONLY:
            print(f"\n🔍 Path C: Zoom Only (Internal Engine)")

            routed_asset = RoutedAsset(
                segment=segment,
                video_path=None,
                source=AssetSource.NONE,
                cost_saved=True
            )

        # PATH D: TEXT_EMPHASIS (Internal)
        elif visual_type == VisualType.TEXT_EMPHASIS:
            print(f"\n📝 Path D: Text Emphasis (Internal Engine)")

            routed_asset = RoutedAsset(
                segment=segment,
                video_path=None,
                source=AssetSource.NONE,
                cost_saved=True
            )

        else:
            # Unknown type - default to stock
            print(f"\n❓ Unknown visual type: {segment.visual_type} - using stock")
            routed_asset = self._handle_stock_path(
                segment=segment,
                output_filename=output_filename
            )
            fallback_triggered = True
            fallback_reason = f"Unknown visual type: {segment.visual_type}"

        # Create routing decision record
        decision = RoutingDecision(
            segment_index=segment_index,
            visual_type=visual_type,
            initial_route=initial_route,
            final_route=final_route,
            fallback_triggered=fallback_triggered,
            fallback_reason=fallback_reason
        )

        return routed_asset, decision

    def _handle_sora_path(
        self,
        segment: MontageSegment,
        context: str,
        output_filename: str,
    ) -> RoutedAsset:
        """
        Handle SORA_CINEMATIC path with evaluation and fallback.

        Flow:
        1. Generate with Sora
        2. Evaluate with Gemini
        3. If PASS → use it
        4. If REGENERATE → try once more
        5. If fails twice or USE_FALLBACK → demote to stock
        """
        attempts = 0
        evaluation = None

        while attempts < self.MAX_SORA_RETRIES:
            attempts += 1
            print(f"\n   Attempt {attempts}/{self.MAX_SORA_RETRIES}")

            # Generate with Sora
            asset = self.sora_generator.generate_single(segment, output_filename)

            if not asset or not os.path.exists(asset.video_path):
                print(f"   ❌ Generation failed")
                continue

            # Evaluate with Gemini
            print(f"\n   🔍 Evaluating generated clip...")
            evaluation = self.evaluator.evaluate_sora_clip(
                video_path=asset.video_path,
                segment=segment,
                transcript_context=context
            )

            if evaluation.grade == EvaluationGrade.PASS:
                print(f"   ✅ PASS - Using Sora clip")
                return RoutedAsset(
                    segment=segment,
                    video_path=asset.video_path,
                    source=AssetSource.SORA,
                    evaluation=evaluation,
                    generation_attempts=attempts,
                    cost_saved=False
                )

            elif evaluation.grade == EvaluationGrade.USE_FALLBACK:
                print(f"   📦 USE_FALLBACK - Demoting to stock")
                break

            else:  # REGENERATE
                print(f"   🔄 REGENERATE - Trying again...")
                # Delete failed file
                if os.path.exists(asset.video_path):
                    os.remove(asset.video_path)

        # Fallback to stock
        print(f"\n   📦 Falling back to stock footage")
        stock_asset = self.stock_fetcher.fetch_for_segment(
            segment=segment,
            output_filename=output_filename
        )

        return RoutedAsset(
            segment=segment,
            video_path=stock_asset.video_path if stock_asset else None,
            source=AssetSource.PEXELS if stock_asset else AssetSource.FALLBACK,
            evaluation=evaluation,
            generation_attempts=attempts,
            cost_saved=True  # Saved cost by not using Sora successfully
        )

    def _handle_stock_path(
        self,
        segment: MontageSegment,
        output_filename: str,
    ) -> RoutedAsset:
        """
        Handle STOCK_BROLL path - direct to Pexels.
        """
        asset = self.stock_fetcher.fetch_for_segment(
            segment=segment,
            output_filename=output_filename
        )

        if asset and asset.video_path and os.path.exists(asset.video_path):
            return RoutedAsset(
                segment=segment,
                video_path=asset.video_path,
                source=AssetSource.PEXELS,
                cost_saved=True
            )
        else:
            return RoutedAsset(
                segment=segment,
                video_path=asset.video_path if asset else None,
                source=AssetSource.FALLBACK,
                cost_saved=True
            )

    def _parse_visual_type(self, visual_type_str: Optional[str]) -> VisualType:
        """
        Parse visual type string to enum.
        """
        if not visual_type_str:
            return VisualType.STOCK_BROLL  # Default

        try:
            return VisualType(visual_type_str)
        except ValueError:
            # Try to map common variations
            mapping = {
                "cinematic": VisualType.SORA_CINEMATIC,
                "sora": VisualType.SORA_CINEMATIC,
                "stock": VisualType.STOCK_BROLL,
                "broll": VisualType.STOCK_BROLL,
                "b-roll": VisualType.STOCK_BROLL,
                "zoom": VisualType.ZOOM_ONLY,
                "text": VisualType.TEXT_EMPHASIS,
            }

            for key, value in mapping.items():
                if key in visual_type_str.lower():
                    return value

            return VisualType.STOCK_BROLL  # Default

    def _get_transcript_context(
        self,
        segment: MontageSegment,
        transcript: TranscriptData
    ) -> str:
        """
        Extract transcript context for a segment.
        """
        context_words = transcript.get_words_in_range(
            segment.start_time, segment.end_time
        )
        context = " ".join(w.word for w in context_words)

        if not context:
            # Expand search window
            context_words = transcript.get_words_in_range(
                max(0, segment.start_time - 2),
                segment.end_time + 2
            )
            context = " ".join(w.word for w in context_words)

        if not context:
            context = transcript.get_text()[:200] + "..."

        return context

    def _generate_summary(self, routed_assets: List[RoutedAsset]) -> RoutingSummary:
        """
        Generate routing summary statistics.
        """
        sora_count = sum(1 for a in routed_assets if a.source == AssetSource.SORA)
        pexels_count = sum(1 for a in routed_assets if a.source == AssetSource.PEXELS)
        fallback_count = sum(1 for a in routed_assets if a.source == AssetSource.FALLBACK)
        none_count = sum(1 for a in routed_assets if a.source == AssetSource.NONE)

        fallbacks_triggered = sum(
            1 for d in self.routing_decisions if d.fallback_triggered
        )

        # Estimate cost savings
        # Stock instead of Sora = saved SORA_COST_PER_VIDEO
        cost_saved = (pexels_count + fallback_count) * self.SORA_COST_PER_VIDEO

        return RoutingSummary(
            total_segments=len(routed_assets),
            sora_generated=sora_count,
            stock_fetched=pexels_count + fallback_count,
            zoom_only=none_count,  # Simplified - includes both zoom and text
            text_emphasis=0,  # Could track separately if needed
            fallbacks_triggered=fallbacks_triggered,
            estimated_cost_savings=cost_saved
        )


# Convenience function
def route_assets(
    segments: List[MontageSegment],
    transcript: TranscriptData
) -> tuple[List[RoutedAsset], RoutingSummary]:
    """
    Convenience function to route assets.

    Usage:
        from reelforge.routing.router import route_assets
        assets, summary = route_assets(segments, transcript)
    """
    router = AssetRouter()
    return router.route_segments(segments, transcript)
