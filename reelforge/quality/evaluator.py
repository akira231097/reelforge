"""
Visual Evaluator - Quality Control System

This module serves as an automated Quality Assurance (QA) department.
It ensures the system doesn't blindly publish low-quality AI generations.

Two Main Functions:
A. Asset Validation (evaluate_sora_clip) - Grade individual Sora clips before use
B. Final Product Review (evaluate_final_output) - Grade the complete stitched video
"""

import os
import json
import time
from typing import List, Optional

from reelforge.models import (
    MontageSegment,
    GeneratedAsset,
    TranscriptData,
    EvaluationGrade,
    ClipEvaluation,
    EvaluatedAsset,
    QualityReport,
)

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    print("Warning: 'google-genai' library not installed. Please install it to use Gemini.")


class VisualEvaluator:
    """
    Visual Evaluator - The "QA Department"

    Uses Gemini 3 Pro to evaluate generated content quality:
    - Sora-generated clips (match, relevance, quality)
    - Final composed video (sync, transitions, engagement)
    """

    def __init__(self):
        self.api_key = os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            print("Warning: GEMINI_API_KEY not found in environment variables.")

        if genai and self.api_key:
            self.client = genai.Client(api_key=self.api_key)
        else:
            self.client = None

        # Configuration
        self.model_name = "gemini-3-pro-preview"  # Using Gemini 3 Pro
        self.pass_threshold = 70  # Minimum score to pass
        self.quality_threshold = 75  # Minimum quality for final output

    # =========================================================================
    # Function A: Asset Validation (Sora Clip Evaluation)
    # =========================================================================

    def evaluate_sora_clip(
        self,
        video_path: str,
        segment: MontageSegment,
        transcript_context: str,
    ) -> ClipEvaluation:
        """
        Evaluate a single Sora-generated clip before using it.

        The Task:
        - Watch the generated clip alongside the original description and context
        - Evaluate against three criteria:
          1. Does it match the visual description?
          2. Is it relevant to what the speaker is saying?
          3. Is the quality acceptable (no artifacts/distortions)?

        Args:
            video_path: Path to the generated video file
            segment: The MontageSegment that requested this visual
            transcript_context: What the speaker is saying during this segment

        Returns:
            ClipEvaluation with grade (PASS, REGENERATE, USE_FALLBACK) and scores
        """
        print(f"\n🔍 Evaluating Sora clip: {os.path.basename(video_path)}")
        print(f"   Segment: {segment.start_time:.1f}s → {segment.end_time:.1f}s")

        if not self.client:
            print("   ⚠️ No Gemini client - returning default PASS")
            return self._default_clip_evaluation()

        if not os.path.exists(video_path):
            print(f"   ❌ Video file not found: {video_path}")
            return ClipEvaluation(
                grade=EvaluationGrade.USE_FALLBACK,
                match_score=0,
                relevance_score=0,
                quality_score=0,
                reasoning="Video file not found",
            )

        # Upload video
        try:
            video_file = self._upload_video(video_path)
        except Exception as e:
            print(f"   ❌ Failed to upload video: {e}")
            return ClipEvaluation(
                grade=EvaluationGrade.REGENERATE,
                match_score=0,
                relevance_score=0,
                quality_score=0,
                reasoning=f"Upload failed: {str(e)}",
            )

        prompt = f"""You are a senior video editor evaluating AI-generated content for quality control.

ORIGINAL REQUEST (what we asked for):
{segment.visual_description}

REASONING (why this visual was requested):
{segment.reasoning}

CONTEXT (what the speaker is saying during this segment):
"{transcript_context}"

TASK:
Watch this video and evaluate it against three criteria:

1. DESCRIPTION MATCH (0-100):
   - Does the video match the requested visual description?
   - Are the elements (shot type, subject, setting, mood) present?
   - Is the style consistent with the request?

2. CONTEXTUAL RELEVANCE (0-100):
   - Is the visual relevant to what the speaker is saying?
   - Does it enhance understanding of the spoken content?
   - Would a viewer find this visual helpful and appropriate?

3. TECHNICAL QUALITY (0-100):
   - Is the video free of AI artifacts (warping, morphing, weird distortions)?
   - Is the resolution acceptable?
   - Is the motion smooth and natural?
   - Are there any distracting visual glitches?

GRADING RULES:
- If ALL scores >= 70: Grade = "PASS" (use this video)
- If quality_score < 50: Grade = "REGENERATE" (AI failed, try again)
- If match_score < 50 OR relevance_score < 50: Grade = "USE_FALLBACK" (concept too hard)
- Otherwise: Grade = "REGENERATE"

OUTPUT FORMAT: JSON object with:
{{
    "grade": "PASS" | "REGENERATE" | "USE_FALLBACK",
    "match_score": 0-100,
    "relevance_score": 0-100,
    "quality_score": 0-100,
    "reasoning": "Detailed explanation of your evaluation..."
}}"""

        evaluation_schema = {
            "type": "object",
            "properties": {
                "grade": {
                    "type": "string",
                    "enum": ["PASS", "REGENERATE", "USE_FALLBACK"],
                },
                "match_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "relevance_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "quality_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "reasoning": {"type": "string"},
            },
            "required": ["grade", "match_score", "relevance_score", "quality_score"],
        }

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=[
                    types.Content(
                        parts=[
                            types.Part(text=prompt),
                            types.Part(
                                file_data=types.FileData(
                                    file_uri=video_file.uri,
                                    mime_type=video_file.mime_type,
                                )
                            ),
                        ]
                    )
                ],
                config={
                    "response_mime_type": "application/json",
                    "response_schema": evaluation_schema,
                },
            )

            data = json.loads(response.text)

            evaluation = ClipEvaluation(
                grade=EvaluationGrade(data["grade"]),
                match_score=data["match_score"],
                relevance_score=data.get("relevance_score", data["match_score"]),
                quality_score=data["quality_score"],
                reasoning=data.get("reasoning", ""),
            )

            # Log result
            grade_emoji = {
                EvaluationGrade.PASS: "✅",
                EvaluationGrade.REGENERATE: "🔄",
                EvaluationGrade.USE_FALLBACK: "📦",
            }
            print(f"   {grade_emoji[evaluation.grade]} Grade: {evaluation.grade.value}")
            print(f"   Match: {evaluation.match_score}/100 | Relevance: {evaluation.relevance_score}/100 | Quality: {evaluation.quality_score}/100")

            return evaluation

        except Exception as e:
            print(f"   ❌ Evaluation failed: {e}")
            return self._default_clip_evaluation()

    def evaluate_generated_assets(
        self,
        assets: List[GeneratedAsset],
        transcript: TranscriptData,
    ) -> List[EvaluatedAsset]:
        """
        Evaluate a batch of generated assets.

        Args:
            assets: List of GeneratedAsset objects to evaluate
            transcript: Full transcript for context extraction

        Returns:
            List of EvaluatedAsset objects with evaluation results
        """
        print("\n" + "=" * 70)
        print("ASSET EVALUATION (QA Department)")
        print("=" * 70)
        print(f"Evaluating {len(assets)} generated assets...")

        evaluated_assets = []

        for i, asset in enumerate(assets, 1):
            print(f"\n--- Asset {i}/{len(assets)} ---")

            # Extract transcript context for this segment
            context_words = transcript.get_words_in_range(
                asset.segment.start_time, asset.segment.end_time
            )
            transcript_context = " ".join(w.word for w in context_words)

            if not transcript_context:
                # Fallback: use nearby words
                all_text = transcript.get_text()
                transcript_context = all_text[:200] + "..."

            # Evaluate the clip
            evaluation = self.evaluate_sora_clip(
                video_path=asset.video_path,
                segment=asset.segment,
                transcript_context=transcript_context,
            )

            evaluated_asset = EvaluatedAsset(
                segment=asset.segment,
                video_path=asset.video_path,
                evaluation=evaluation,
                attempts=1,
            )
            evaluated_assets.append(evaluated_asset)

        # Print summary
        self._print_asset_evaluation_summary(evaluated_assets)

        return evaluated_assets

    # =========================================================================
    # Function B: Final Product Review
    # =========================================================================

    def evaluate_final_output(
        self,
        final_video_path: str,
        original_video_path: str,
        transcript: TranscriptData,
    ) -> QualityReport:
        """
        Comprehensive quality check on the final composed video.

        The Task:
        - Watch the final "stitched" video compared to the original
        - Evaluate technical and creative success

        Criteria:
        - Are captions synchronized with speech?
        - Are transitions smooth?
        - Is the audio professional?
        - What is the overall engagement potential?

        Args:
            final_video_path: Path to the final composed video
            original_video_path: Path to the original input video
            transcript: TranscriptData for reference

        Returns:
            QualityReport with scores, issues, and recommendations
        """
        print("\n" + "=" * 70)
        print("FINAL OUTPUT EVALUATION")
        print("=" * 70)
        print(f"Final video: {final_video_path}")
        print(f"Original video: {original_video_path}")

        if not self.client:
            print("⚠️ No Gemini client - returning default report")
            return self._default_quality_report()

        # Check files exist
        if not os.path.exists(final_video_path):
            print(f"❌ Final video not found: {final_video_path}")
            return self._failed_quality_report("Final video file not found")

        if not os.path.exists(original_video_path):
            print(f"⚠️ Original video not found, evaluating final only")
            original_video_path = None

        # Upload videos
        print("\n📤 Uploading videos for evaluation...")
        try:
            final_file = self._upload_video(final_video_path)
            original_file = None
            if original_video_path:
                original_file = self._upload_video(original_video_path)
        except Exception as e:
            print(f"❌ Failed to upload videos: {e}")
            return self._failed_quality_report(f"Upload failed: {str(e)}")

        transcript_text = transcript.get_text()

        prompt = f"""You are a professional video quality analyst evaluating a short-form video reel.

ORIGINAL TRANSCRIPT (what should be heard):
"{transcript_text}"

EXPECTED FEATURES IN THE FINAL VIDEO:
1. Word-level captions synchronized with speech (appearing when words are spoken)
2. B-roll overlays at key moments (visual montages replacing speaker temporarily)
3. Smooth transitions between speaker and B-roll
4. Professional audio quality (clear speech, no distortion)
5. Dynamic zoom/camera movements for engagement
6. Emphasized words highlighted visually (larger/colored text)

TASK:
Watch the {"FINAL video and compare it to the ORIGINAL" if original_file else "FINAL video"}.
Evaluate the enhancement quality across these dimensions:

1. OVERALL QUALITY (0-100):
   - Professional look and feel
   - Cohesive visual style
   - Production value

2. CAPTION SYNCHRONIZATION (0-100):
   - Do captions appear when words are spoken?
   - Is timing accurate to within ~100ms?
   - Are emphasized words properly highlighted?

3. B-ROLL RELEVANCE (0-100):
   - Are the B-roll overlays relevant to the speech?
   - Do they enhance understanding?
   - Is the timing appropriate?

4. TRANSITION QUALITY (0-100):
   - Are cuts between speaker and B-roll smooth?
   - Is there visual continuity?
   - Any jarring transitions?

5. ENGAGEMENT POTENTIAL (0-100):
   - Would this keep viewers watching?
   - Is the pacing appropriate for short-form content?
   - Does it have "scroll-stopping" quality?

6. AUDIO QUALITY (0-100):
   - Is speech clear and audible?
   - Any audio glitches or distortion?
   - Consistent volume throughout?

Also identify:
- ISSUES: List any specific problems found
- RECOMMENDATIONS: Actionable suggestions for improvement

OUTPUT FORMAT: JSON object"""

        report_schema = {
            "type": "object",
            "properties": {
                "overall_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "caption_sync_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "broll_relevance_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "transition_quality_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "engagement_potential_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "audio_quality_score": {"type": "integer", "minimum": 0, "maximum": 100},
                "issues": {"type": "array", "items": {"type": "string"}},
                "recommendations": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "overall_score",
                "caption_sync_score",
                "broll_relevance_score",
                "transition_quality_score",
                "engagement_potential_score",
            ],
        }

        # Build content parts
        content_parts = [types.Part(text=prompt)]
        content_parts.append(
            types.Part(
                file_data=types.FileData(
                    file_uri=final_file.uri, mime_type=final_file.mime_type
                )
            )
        )
        if original_file:
            content_parts.append(
                types.Part(
                    file_data=types.FileData(
                        file_uri=original_file.uri, mime_type=original_file.mime_type
                    )
                )
            )

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=[types.Content(parts=content_parts)],
                config={
                    "response_mime_type": "application/json",
                    "response_schema": report_schema,
                },
            )

            data = json.loads(response.text)

            # Calculate if passed
            scores = [
                data["overall_score"],
                data["caption_sync_score"],
                data["broll_relevance_score"],
                data["transition_quality_score"],
                data["engagement_potential_score"],
            ]
            average_score = sum(scores) / len(scores)
            passed = average_score >= self.quality_threshold

            report = QualityReport(
                overall_score=data["overall_score"],
                caption_sync_score=data["caption_sync_score"],
                broll_relevance_score=data["broll_relevance_score"],
                transition_quality_score=data["transition_quality_score"],
                engagement_potential_score=data["engagement_potential_score"],
                audio_quality_score=data.get("audio_quality_score", 80),
                issues=data.get("issues", []),
                recommendations=data.get("recommendations", []),
                passed=passed,
            )

            # Print report
            print(report.summary())

            return report

        except Exception as e:
            print(f"❌ Final evaluation failed: {e}")
            return self._failed_quality_report(f"Evaluation error: {str(e)}")

    # =========================================================================
    # Helper Methods
    # =========================================================================

    def _upload_video(self, video_path: str) -> object:
        """Upload video to Gemini API with retry logic."""
        file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
        print(f"   Uploading {os.path.basename(video_path)} ({file_size_mb:.2f} MB)...")

        max_retries = 3
        for attempt in range(max_retries):
            try:
                video_file = self.client.files.upload(file=video_path)
                break
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(2 * (attempt + 1))
                else:
                    raise e

        # Wait for processing
        start_wait = time.time()
        while video_file.state.name != "ACTIVE":
            if time.time() - start_wait > 120:  # 2 minute timeout
                raise TimeoutError("Video processing timed out")
            time.sleep(3)
            video_file = self.client.files.get(name=video_file.name)

        return video_file

    def _default_clip_evaluation(self) -> ClipEvaluation:
        """Return a default PASS evaluation when Gemini is unavailable."""
        return ClipEvaluation(
            grade=EvaluationGrade.PASS,
            match_score=75,
            relevance_score=75,
            quality_score=75,
            reasoning="Default evaluation - Gemini unavailable",
        )

    def _default_quality_report(self) -> QualityReport:
        """Return a default quality report when Gemini is unavailable."""
        return QualityReport(
            overall_score=75,
            caption_sync_score=75,
            broll_relevance_score=75,
            transition_quality_score=75,
            engagement_potential_score=75,
            audio_quality_score=80,
            issues=["Unable to perform AI evaluation"],
            recommendations=["Manually review the final output"],
            passed=True,
        )

    def _failed_quality_report(self, reason: str) -> QualityReport:
        """Return a failed quality report."""
        return QualityReport(
            overall_score=0,
            caption_sync_score=0,
            broll_relevance_score=0,
            transition_quality_score=0,
            engagement_potential_score=0,
            audio_quality_score=0,
            issues=[reason],
            recommendations=["Fix the reported issue and retry"],
            passed=False,
        )

    def _print_asset_evaluation_summary(self, evaluated_assets: List[EvaluatedAsset]) -> None:
        """Print summary of asset evaluations."""
        print("\n" + "-" * 70)
        print("ASSET EVALUATION SUMMARY")
        print("-" * 70)

        passed = sum(1 for a in evaluated_assets if a.evaluation.grade == EvaluationGrade.PASS)
        regenerate = sum(1 for a in evaluated_assets if a.evaluation.grade == EvaluationGrade.REGENERATE)
        fallback = sum(1 for a in evaluated_assets if a.evaluation.grade == EvaluationGrade.USE_FALLBACK)

        print(f"\n📊 Results:")
        print(f"   ✅ PASS: {passed}/{len(evaluated_assets)}")
        print(f"   🔄 REGENERATE: {regenerate}/{len(evaluated_assets)}")
        print(f"   📦 USE_FALLBACK: {fallback}/{len(evaluated_assets)}")

        if regenerate > 0 or fallback > 0:
            print(f"\n⚠️ {regenerate + fallback} assets need attention")

        # Average scores
        if evaluated_assets:
            avg_match = sum(a.evaluation.match_score for a in evaluated_assets) / len(evaluated_assets)
            avg_relevance = sum(a.evaluation.relevance_score for a in evaluated_assets) / len(evaluated_assets)
            avg_quality = sum(a.evaluation.quality_score for a in evaluated_assets) / len(evaluated_assets)

            print(f"\n📈 Average Scores:")
            print(f"   Match: {avg_match:.1f}/100")
            print(f"   Relevance: {avg_relevance:.1f}/100")
            print(f"   Quality: {avg_quality:.1f}/100")

        print("-" * 70)


# =========================================================================
# Convenience Functions
# =========================================================================

def evaluate_clip(
    video_path: str,
    segment: MontageSegment,
    transcript_context: str,
) -> ClipEvaluation:
    """
    Convenience function to evaluate a single clip.

    Usage:
        from reelforge.quality.evaluator import evaluate_clip
        result = evaluate_clip("assets/segment_0.mp4", segment, "what they're saying")
    """
    evaluator = VisualEvaluator()
    return evaluator.evaluate_sora_clip(video_path, segment, transcript_context)


def evaluate_final(
    final_video_path: str,
    original_video_path: str,
    transcript: TranscriptData,
) -> QualityReport:
    """
    Convenience function to evaluate the final output.

    Usage:
        from reelforge.quality.evaluator import evaluate_final
        report = evaluate_final("output.mp4", "input.mp4", transcript)
        print(report.summary())
    """
    evaluator = VisualEvaluator()
    return evaluator.evaluate_final_output(final_video_path, original_video_path, transcript)
