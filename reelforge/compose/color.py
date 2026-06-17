"""
Color Grader

Applies LUT-based color grading to unify the visual appearance
of different video sources (iPhone footage, AI-generated clips,
stock footage) into a cohesive cinematic look.
"""

import os
import subprocess
import time
import sys
from typing import Optional

from reelforge.models import ColorGradingResult

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')


class ColorGrader:
    """
    Color grading engine using FFmpeg's lut3d filter.

    Applies Look Up Tables (LUTs) to create consistent color
    grading across all video sources in the final composition.
    """

    # Default LUT presets (relative to assets/luts/)
    PRESETS = {
        "cinematic_warm": "cinematic_warm.cube",
        "cinematic_cool": "cinematic_cool.cube",
        "vibrant": "vibrant.cube",
        "desaturated": "desaturated.cube",
        "vintage": "vintage.cube",
        "neutral": None,  # No LUT, pass-through
    }

    def __init__(self, luts_dir: str = "assets/luts"):
        """
        Initialize the color grader.

        Args:
            luts_dir: Directory containing .cube LUT files
        """
        self.luts_dir = luts_dir
        self._verify_ffmpeg()

    def _verify_ffmpeg(self) -> bool:
        """Verify FFmpeg is available."""
        try:
            result = subprocess.run(
                ['ffmpeg', '-version'],
                capture_output=True,
                text=True
            )
            return result.returncode == 0
        except FileNotFoundError:
            print("Warning: FFmpeg not found. Color grading will be disabled.")
            return False

    def list_available_luts(self) -> list:
        """List all available LUT files."""
        if not os.path.exists(self.luts_dir):
            return []

        luts = []
        for f in os.listdir(self.luts_dir):
            if f.endswith('.cube'):
                luts.append(f)
        return luts

    def apply_lut(
        self,
        input_path: str,
        output_path: str,
        lut_path: str,
        crf: int = 23
    ) -> str:
        """
        Apply a .cube LUT file for cinematic color grading.

        Args:
            input_path: Path to input video
            output_path: Path for color-graded output
            lut_path: Path to .cube LUT file
            crf: Constant Rate Factor for quality (lower = better, 18-28 typical)

        Returns:
            Path to color-graded video
        """
        print("\n" + "="*70)
        print("COLOR GRADING (LUT Application)")
        print("="*70)
        print(f"Input: {input_path}")
        print(f"LUT: {lut_path}")
        print(f"Quality (CRF): {crf}")

        # Verify LUT file exists
        if not os.path.exists(lut_path):
            print(f"   Error: LUT file not found: {lut_path}")
            print("   Copying input without color grading.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

        start_time = time.time()

        # Build FFmpeg command with lut3d filter
        # Note: Need to escape path for FFmpeg on Windows
        lut_path_escaped = lut_path.replace('\\', '/').replace(':', '\\:')

        cmd = [
            'ffmpeg', '-y',
            '-i', input_path,
            '-vf', f"lut3d='{lut_path_escaped}'",
            '-c:v', 'libx264',
            '-crf', str(crf),
            '-preset', 'medium',
            '-c:a', 'copy',  # Copy audio unchanged
            output_path
        ]

        print(f"\n   Applying color grade...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                # Try alternate path format for Windows
                cmd[5] = f'lut3d={lut_path}'
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True
                )

            if result.returncode != 0:
                print(f"   Warning: Color grading failed.")
                print(f"   Error: {result.stderr[:300]}")
                print("   Copying input without color grading.")
                import shutil
                shutil.copy(input_path, output_path)
            else:
                elapsed = time.time() - start_time
                print(f"   Color grading complete in {elapsed:.1f}s")

            return output_path

        except FileNotFoundError:
            print("   Error: FFmpeg not found. Copying without color grading.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path

    def apply_preset(
        self,
        input_path: str,
        output_path: str,
        preset: str = "cinematic_warm",
        crf: int = 23
    ) -> ColorGradingResult:
        """
        Apply a preset color grade.

        Args:
            input_path: Path to input video
            output_path: Path for output
            preset: Preset name (cinematic_warm, cinematic_cool, vibrant, etc.)
            crf: Quality setting

        Returns:
            ColorGradingResult with processing details
        """
        start_time = time.time()

        # Get LUT file for preset
        lut_file = self.PRESETS.get(preset)

        if lut_file is None:
            # Neutral preset - just copy
            print(f"\n   Using neutral preset (no color grading)")
            import shutil
            shutil.copy(input_path, output_path)
            return ColorGradingResult(
                input_path=input_path,
                output_path=output_path,
                lut_applied="none (neutral)",
                processing_time=time.time() - start_time
            )

        lut_path = os.path.join(self.luts_dir, lut_file)

        # Apply the LUT
        self.apply_lut(input_path, output_path, lut_path, crf)

        elapsed = time.time() - start_time

        return ColorGradingResult(
            input_path=input_path,
            output_path=output_path,
            lut_applied=lut_file,
            processing_time=elapsed
        )

    def apply_basic_grade(
        self,
        input_path: str,
        output_path: str,
        contrast: float = 1.1,
        saturation: float = 1.1,
        brightness: float = 0.0,
        crf: int = 23
    ) -> str:
        """
        Apply basic color adjustments without a LUT.

        Useful when no LUT file is available or for quick adjustments.

        Args:
            input_path: Path to input video
            output_path: Path for output
            contrast: Contrast multiplier (1.0 = unchanged)
            saturation: Saturation multiplier (1.0 = unchanged)
            brightness: Brightness offset (-1.0 to 1.0)
            crf: Quality setting

        Returns:
            Path to processed video
        """
        print("\n" + "="*70)
        print("BASIC COLOR ADJUSTMENT")
        print("="*70)
        print(f"Input: {input_path}")
        print(f"Contrast: {contrast:.2f}, Saturation: {saturation:.2f}, Brightness: {brightness:.2f}")

        start_time = time.time()

        # Build eq filter for basic adjustments
        eq_filter = f"eq=contrast={contrast}:saturation={saturation}:brightness={brightness}"

        cmd = [
            'ffmpeg', '-y',
            '-i', input_path,
            '-vf', eq_filter,
            '-c:v', 'libx264',
            '-crf', str(crf),
            '-preset', 'medium',
            '-c:a', 'copy',
            output_path
        ]

        print(f"\n   Applying color adjustments...")

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                print(f"   Warning: Color adjustment failed.")
                print(f"   Error: {result.stderr[:300]}")
                import shutil
                shutil.copy(input_path, output_path)
            else:
                elapsed = time.time() - start_time
                print(f"   Color adjustment complete in {elapsed:.1f}s")

            return output_path

        except FileNotFoundError:
            print("   Error: FFmpeg not found.")
            import shutil
            shutil.copy(input_path, output_path)
            return output_path


def create_sample_lut(output_path: str, style: str = "warm") -> str:
    """
    Create a simple sample .cube LUT file.

    This creates a basic LUT for testing. In production, you would
    use professionally designed LUTs.

    Args:
        output_path: Path to save the .cube file
        style: Style of LUT (warm, cool, vintage)

    Returns:
        Path to created LUT file
    """
    # LUT size (17x17x17 is common for basic LUTs)
    size = 17

    # Ensure directory exists
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(output_path, 'w') as f:
        f.write(f"# Created by ReelForge\n")
        f.write(f"TITLE \"{style.title()} Grade\"\n")
        f.write(f"LUT_3D_SIZE {size}\n\n")

        for b in range(size):
            for g in range(size):
                for r in range(size):
                    # Normalize to 0-1
                    r_val = r / (size - 1)
                    g_val = g / (size - 1)
                    b_val = b / (size - 1)

                    if style == "warm":
                        # Warm grade: boost reds/yellows, reduce blues
                        r_out = min(1.0, r_val * 1.05 + 0.02)
                        g_out = min(1.0, g_val * 1.02)
                        b_out = max(0.0, b_val * 0.95)
                    elif style == "cool":
                        # Cool grade: boost blues, reduce reds
                        r_out = max(0.0, r_val * 0.95)
                        g_out = min(1.0, g_val * 1.02)
                        b_out = min(1.0, b_val * 1.08 + 0.02)
                    elif style == "vintage":
                        # Vintage: lifted blacks, reduced contrast
                        r_out = min(1.0, r_val * 0.9 + 0.05)
                        g_out = min(1.0, g_val * 0.88 + 0.04)
                        b_out = min(1.0, b_val * 0.85 + 0.06)
                    else:
                        # Neutral
                        r_out, g_out, b_out = r_val, g_val, b_val

                    f.write(f"{r_out:.6f} {g_out:.6f} {b_out:.6f}\n")

    print(f"Created sample LUT: {output_path}")
    return output_path
