"""
ReelForge — pipeline entry point.

Turns a talking-head / podcast clip plus its word-level transcript into a
polished 9:16 vertical reel. The orchestrator wires together ten stages:

  1. Ingest          — load the clip's transcript + source video
  2. Analysis        — Gemini "Director": B-roll segments, zoom events, emphasis
  3. Routing         — "Brain": Sora vs stock vs zoom/text, quality-gated
  4. Zoom engine     — MediaPipe face-tracked digital zoom
  5. Caption engine  — kinetic typography with emphasis highlighting
  6. Stitch          — composite base + B-roll (transitions) + captions
  7. Audio mastering — loudness normalization + SFX injection
  8. Color grade     — LUT-based cinematic color
  9. Music           — mood-classified, sidechain-ducked background track
 10. Quality eval    — Gemini scores the final reel across six dimensions

See docs/architecture.md for a full breakdown.
"""

import argparse
import os
from reelforge.ingest.source import ClipSource
from reelforge.analysis.director import VideoAnalyzer
from reelforge.routing.router import AssetRouter
from reelforge.effects.captions import CaptionEngine
from reelforge.effects.zoom import ZoomEngine
from reelforge.compose.audio import AudioEngine
from reelforge.compose.color import ColorGrader, create_sample_lut
from reelforge.compose.music import MusicEngine
from reelforge.quality.evaluator import VisualEvaluator
from reelforge.compose.stitcher import VideoStitcher


def main():
    parser = argparse.ArgumentParser(description="ReelForge")
    parser.add_argument("--clip_id", type=str, default="test-clip-id", help="ID of the clip to process")
    parser.add_argument("--skip-evaluation", action="store_true", help="Skip final quality evaluation")
    parser.add_argument("--skip-zoom", action="store_true", help="Skip zoom processing")
    parser.add_argument("--skip-captions", action="store_true", help="Skip caption generation")
    parser.add_argument("--skip-audio", action="store_true", help="Skip audio normalization and SFX")
    parser.add_argument("--skip-color", action="store_true", help="Skip color grading")
    parser.add_argument("--skip-music", action="store_true", help="Skip background music")
    parser.add_argument("--color-preset", type=str, default="cinematic_warm",
                        help="Color grading preset (cinematic_warm, cinematic_cool, vibrant, vintage, neutral)")
    parser.add_argument("--music-energy", type=str, default=None,
                        help="Music energy override (low, medium, high) - auto-detected if not set")
    args = parser.parse_args()

    print("\n" + "="*70)
    print("ReelForge — AI Reel Pipeline")
    print("="*70)
    print(f"Clip ID: {args.clip_id}")
    print(f"Target format: 9:16 portrait (720x1280)")
    print(f"AI Models: Gemini 3 Pro + Sora 2 + Pexels")
    print("="*70)

    # =========================================================================
    # STEP 1: INGEST
    # =========================================================================
    print("\n" + "="*70)
    print("STEP 1: INGEST")
    print("="*70)
    source = ClipSource()
    clip_data = source.load(args.clip_id)

    if not os.path.exists(clip_data.video_path):
        print(f"\n   Source video not found: {clip_data.video_path}")
        print("   Place your speaker video there (or set REELFORGE_INPUT_VIDEO) and re-run.")
        print("   See README.md > Getting started.")
        return

    print(f"\n   Video: {clip_data.video_path}")
    print(f"   Transcript words: {len(clip_data.transcript.words)}")
    print(f"   Duration: {clip_data.duration:.2f}s")

    # =========================================================================
    # STEP 2: ENHANCED ANALYSIS (The Director)
    # =========================================================================
    print("\n" + "="*70)
    print("STEP 2: ENHANCED ANALYSIS (The Director)")
    print("="*70)
    analyzer = VideoAnalyzer()
    enriched_analysis = analyzer.analyze_video(clip_data)

    if not enriched_analysis.segments:
        print("\n   No segments identified by Gemini. Cannot proceed.")
        return

    # Display analysis summary
    print(f"\n   Segments identified: {len(enriched_analysis.segments)}")
    print(f"   Zoom events: {len(enriched_analysis.zoom_events)}")
    print(f"   Emphasis words: {len(enriched_analysis.emphasis_words)}")

    # Show visual type distribution
    visual_types = {}
    for seg in enriched_analysis.segments:
        vt = seg.visual_type or "unknown"
        visual_types[vt] = visual_types.get(vt, 0) + 1

    print("\n   Visual Type Distribution:")
    for vt, count in visual_types.items():
        print(f"      - {vt}: {count}")

    # =========================================================================
    # STEP 3: ASSET ROUTING (The Brain)
    # =========================================================================
    print("\n" + "="*70)
    print("STEP 3: ASSET ROUTING (The Brain)")
    print("="*70)

    router = AssetRouter()
    routed_assets, routing_summary = router.route_segments(
        segments=enriched_analysis.segments,
        transcript=clip_data.transcript
    )

    # Convert RoutedAsset to GeneratedAsset format for stitcher compatibility
    from reelforge.models import GeneratedAsset
    generated_assets = []
    for ra in routed_assets:
        if ra.video_path:
            generated_assets.append(GeneratedAsset(
                segment=ra.segment,
                video_path=ra.video_path,
                prompt_used=ra.segment.visual_description
            ))

    # =========================================================================
    # STEP 4: ZOOM ENGINE (Face Tracking)
    # =========================================================================
    zoomed_video_path = clip_data.video_path  # Default to original

    if not args.skip_zoom:
        print("\n" + "="*70)
        print("STEP 4: ZOOM ENGINE (Face Tracking)")
        print("="*70)

        try:
            zoom_engine = ZoomEngine()
            zoomed_video_path = "temp_zoomed.mp4"

            # Process video with face-tracking zoom
            zoom_engine.process_video_with_zoom(
                input_path=clip_data.video_path,
                output_path=zoomed_video_path,
                zoom_level=1.2  # 20% zoom
            )
            print(f"   Zoomed video saved: {zoomed_video_path}")
        except Exception as e:
            print(f"   Zoom processing failed: {e}")
            print(f"   Falling back to original video")
            zoomed_video_path = clip_data.video_path
    else:
        print("\n" + "="*70)
        print("STEP 4: ZOOM ENGINE (Skipped)")
        print("="*70)

    # =========================================================================
    # STEP 5: CAPTION ENGINE (Kinetic Typography)
    # =========================================================================
    caption_images = []

    if not args.skip_captions:
        print("\n" + "="*70)
        print("STEP 5: CAPTION ENGINE (Kinetic Typography)")
        print("="*70)

        try:
            caption_engine = CaptionEngine()

            # Mark emphasis words in transcript
            if enriched_analysis.emphasis_words:
                print(f"   Marking {len(enriched_analysis.emphasis_words)} emphasis words...")
                for emphasis in enriched_analysis.emphasis_words:
                    clip_data.transcript.mark_emphasis(
                        emphasis.word,
                        emphasis.start_time,
                        emphasis.end_time
                    )

            # Generate caption images with timing
            caption_images = caption_engine.generate_all_captions(clip_data.transcript)
            print(f"   Generated {len(caption_images)} caption frames")
        except Exception as e:
            print(f"   Caption generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        print("\n" + "="*70)
        print("STEP 5: CAPTION ENGINE (Skipped)")
        print("="*70)

    # =========================================================================
    # STEP 6: VIDEO STITCHING (with Zoom + Captions + B-Roll)
    # =========================================================================
    print("\n" + "="*70)
    print("STEP 6: VIDEO STITCHING")
    print("="*70)

    stitcher = VideoStitcher()
    output_path = "output.mp4"

    # Track if output file existed before stitching (to detect stale files)
    import time
    output_existed_before = os.path.exists(output_path)
    output_mtime_before = os.path.getmtime(output_path) if output_existed_before else 0
    stitch_start_time = time.time()

    # Pass zoomed video, montage assets, and caption images
    stitching_success = False
    try:
        stitcher.stitch_video(
            input_video=zoomed_video_path,
            generated_assets=generated_assets,
            output_path=output_path,
            transcript=clip_data.transcript,
            caption_images=caption_images,
            zoom_events=enriched_analysis.zoom_events,
            emphasis_words=enriched_analysis.emphasis_words
        )
        # Verify stitching actually created/updated the file
        if os.path.exists(output_path):
            output_mtime_after = os.path.getmtime(output_path)
            if output_mtime_after > stitch_start_time:
                stitching_success = True
            elif output_existed_before and output_mtime_after == output_mtime_before:
                print("\n   Warning: Output file was not updated (stale file detected)")
    except Exception as e:
        print(f"\n   Stitching failed: {e}")
        import traceback
        traceback.print_exc()

    # =========================================================================
    # STEP 7: AUDIO PROCESSING (Sound Engineering)
    # =========================================================================
    audio_processed_path = output_path  # Default to stitched output

    if not args.skip_audio and stitching_success:
        print("\n" + "="*70)
        print("STEP 7: AUDIO PROCESSING (Sound Engineering)")
        print("="*70)

        try:
            audio_engine = AudioEngine()
            audio_processed_path = "temp_audio.mp4"

            # Run audio pipeline (normalize + inject SFX)
            audio_result = audio_engine.process_pipeline(
                input_path=output_path,
                segments=enriched_analysis.segments,
                output_path=audio_processed_path,
                normalize_audio=True,
                inject_sfx=True  # Will gracefully skip if no SFX files
            )

            print(f"\n   Audio processing result:")
            print(f"      Normalized to: {audio_result.normalized_lufs} LUFS")
            print(f"      SFX injected: {audio_result.sfx_count}")
            print(f"      Processing time: {audio_result.processing_time:.1f}s")

        except Exception as e:
            print(f"   Audio processing failed: {e}")
            print(f"   Continuing with original audio")
            audio_processed_path = output_path
    elif not args.skip_audio and not stitching_success:
        print("\n" + "="*70)
        print("STEP 7: AUDIO PROCESSING (Skipped - stitching failed)")
        print("="*70)
    else:
        print("\n" + "="*70)
        print("STEP 7: AUDIO PROCESSING (Skipped by user)")
        print("="*70)

    # =========================================================================
    # STEP 8: COLOR GRADING (Cinematic Polish)
    # =========================================================================
    final_output_path = "final_reel.mp4"
    color_grading_success = False

    if not args.skip_color and stitching_success:
        print("\n" + "="*70)
        print("STEP 8: COLOR GRADING (Cinematic Polish)")
        print("="*70)

        try:
            color_grader = ColorGrader()

            # Ensure LUT directory exists and has sample LUTs
            luts_dir = "assets/luts"
            os.makedirs(luts_dir, exist_ok=True)

            # Create sample LUT if it doesn't exist
            lut_file = os.path.join(luts_dir, f"{args.color_preset}.cube")
            if not os.path.exists(lut_file) and args.color_preset != "neutral":
                print(f"   Creating sample LUT: {args.color_preset}")
                style = args.color_preset.replace("cinematic_", "")
                create_sample_lut(lut_file, style)

            # Apply color grading
            color_result = color_grader.apply_preset(
                input_path=audio_processed_path,
                output_path=final_output_path,
                preset=args.color_preset
            )

            print(f"\n   Color grading result:")
            print(f"      LUT applied: {color_result.lut_applied}")
            print(f"      Processing time: {color_result.processing_time:.1f}s")

            color_grading_success = os.path.exists(final_output_path)

        except Exception as e:
            print(f"   Color grading failed: {e}")
            print(f"   Using ungraded video")
            # Copy audio-processed file as final output
            import shutil
            shutil.copy(audio_processed_path, final_output_path)
            color_grading_success = os.path.exists(final_output_path)
    elif not args.skip_color and not stitching_success:
        print("\n" + "="*70)
        print("STEP 8: COLOR GRADING (Skipped - stitching failed)")
        print("="*70)
    else:
        print("\n" + "="*70)
        print("STEP 8: COLOR GRADING (Skipped by user)")
        print("="*70)
        # Use audio-processed (or stitched) output as final
        if stitching_success:
            import shutil
            shutil.copy(audio_processed_path, final_output_path)
            color_grading_success = True

    # =========================================================================
    # STEP 9: BACKGROUND MUSIC (Intelligent Music + Ducking)
    # =========================================================================
    music_output_path = "final_with_music.mp4"
    music_success = False
    current_final = final_output_path if color_grading_success else output_path

    if not args.skip_music and (stitching_success or color_grading_success):
        print("\n" + "="*70)
        print("STEP 9: BACKGROUND MUSIC (Intelligent Ducking)")
        print("="*70)

        try:
            music_engine = MusicEngine()

            # Determine content energy (from analysis or override)
            content_energy = args.music_energy or "medium"
            # Could enhance this by analyzing enriched_analysis for energy hints

            music_result = music_engine.add_background_music(
                video_path=current_final,
                transcript=clip_data.transcript.get_text(),
                content_energy=content_energy,
                output_path=music_output_path
            )

            if music_result.ducking_applied:
                print(f"\n   Music processing result:")
                if music_result.classification:
                    print(f"      Mood: {music_result.classification.mood}")
                    print(f"      Genre: {music_result.classification.genre}")
                if music_result.track_used:
                    print(f"      Track: {music_result.track_used.title}")
                    print(f"      Source: {music_result.track_used.source}")
                print(f"      Processing time: {music_result.processing_time:.1f}s")
                music_success = os.path.exists(music_output_path)
                if music_success:
                    current_final = music_output_path
            else:
                print(f"\n   Music was not applied (no suitable track found)")

        except Exception as e:
            print(f"   Background music failed: {e}")
            import traceback
            traceback.print_exc()
    elif not args.skip_music and not (stitching_success or color_grading_success):
        print("\n" + "="*70)
        print("STEP 9: BACKGROUND MUSIC (Skipped - no video to process)")
        print("="*70)
    else:
        print("\n" + "="*70)
        print("STEP 9: BACKGROUND MUSIC (Skipped by user)")
        print("="*70)

    # =========================================================================
    # STEP 10: QUALITY EVALUATION (QA Department)
    # =========================================================================
    final_video_for_eval = current_final

    if not args.skip_evaluation and (stitching_success or color_grading_success or music_success):
        print("\n" + "="*70)
        print("STEP 10: QUALITY EVALUATION (QA Department)")
        print("="*70)

        evaluator = VisualEvaluator()
        quality_report = evaluator.evaluate_final_output(
            final_video_path=final_video_for_eval,
            original_video_path=clip_data.video_path,
            transcript=clip_data.transcript
        )

        if quality_report:
            print(quality_report.summary())
    elif not args.skip_evaluation and not stitching_success:
        print("\n" + "="*70)
        print("STEP 10: QUALITY EVALUATION (Skipped - stitching failed)")
        print("="*70)

    # =========================================================================
    # FINAL SUMMARY
    # =========================================================================
    print("\n" + "="*70)
    print("PIPELINE COMPLETED")
    print("="*70)

    print("\nRouting Summary:")
    print(routing_summary.summary())

    # Determine final output file
    final_file = current_final

    print(f"\nOutput Files:")
    print(f"   Stitched:     {output_path}")
    if audio_processed_path != output_path:
        print(f"   Audio:        {audio_processed_path}")
    if color_grading_success:
        print(f"   Color:        {final_output_path}")
    if music_success:
        print(f"   Music:        {music_output_path}")

    if os.path.exists(final_file):
        file_size = os.path.getsize(final_file) / (1024 * 1024)
        print(f"\nFinal output: {final_file}")
        print(f"File size: {file_size:.2f} MB")
        print("\nYour highly engaging reel is ready!")
    elif os.path.exists(output_path):
        print("\nWarning: Stale output file exists from a previous run.")
        print("Video stitching failed - please check errors above.")
    else:
        print("\nNote: Output file was not created (stitching failed)")

    # Cleanup temp files
    temp_files = []
    if zoomed_video_path != clip_data.video_path:
        temp_files.append(zoomed_video_path)
    if audio_processed_path != output_path and audio_processed_path != final_file:
        temp_files.append(audio_processed_path)
    if final_output_path != final_file and os.path.exists(final_output_path):
        temp_files.append(final_output_path)

    if temp_files:
        print(f"\nTemp files (can be deleted):")
        for tf in temp_files:
            if os.path.exists(tf):
                print(f"   {tf}")
        # Uncomment to auto-delete:
        # for tf in temp_files:
        #     if os.path.exists(tf):
        #         os.remove(tf)


if __name__ == "__main__":
    main()
