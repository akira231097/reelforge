"""
Caption Engine

Generates kinetic typography captions synchronized to word-level timestamps.
Modern, bold styling optimized for short-form vertical video (9:16).
"""

import os
import sys
from typing import List, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont
from reelforge.models import TranscriptData, WordTimestamp, CaptionChunk

# Fix Windows console encoding
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass


class CaptionEngine:
    """
    Renders word-level captions with modern styling for short-form video.

    Features:
    - Intelligent chunking (max 4 words, max 2 seconds, grammar-aware)
    - Bold, modern font styling (Impact/Bebas style)
    - Clean stroke outline (not messy shadow)
    - Emphasis highlighting with contrasting color
    - Positioned in safe zone for 9:16 format
    """

    def __init__(
        self,
        frame_size: Tuple[int, int] = (720, 1280),
        font_size: int = 52,
        emphasis_font_size: int = 58,
        max_words_per_chunk: int = 4,
        max_chunk_duration: float = 2.0,
    ):
        """
        Initialize the caption engine.

        Args:
            frame_size: Video resolution (width, height)
            font_size: Base font size in pixels
            emphasis_font_size: Font size for emphasized words
            max_words_per_chunk: Maximum words per caption chunk
            max_chunk_duration: Maximum duration of a chunk in seconds
        """
        self.frame_size = frame_size
        self.font_size = font_size
        self.emphasis_font_size = emphasis_font_size
        self.max_words_per_chunk = max_words_per_chunk
        self.max_chunk_duration = max_chunk_duration

        # Load fonts - try modern bold fonts in order of preference
        self.font = self._load_font(font_size)
        self.emphasis_font = self._load_font(emphasis_font_size)

        # Visual settings - clean modern look
        self.normal_color = (255, 255, 255)  # White
        self.emphasis_color = (255, 230, 0)  # Bright yellow
        self.stroke_color = (0, 0, 0)  # Black stroke
        self.stroke_width = 4  # Clean stroke, not too thick

        # Position settings - centered, in bottom safe zone
        # 9:16 safe zone: keep captions above bottom 15% (for platform UI)
        # and below top 20% (for status bars)
        self.caption_y_position = int(frame_size[1] * 0.78)  # 78% down = safe zone

    def _load_font(self, size: int) -> ImageFont.FreeTypeFont:
        """
        Load a modern, bold font for captions.

        Tries fonts in order of preference:
        1. Impact (classic bold caption font)
        2. Arial Black
        3. Bebas Neue (if installed)
        4. Helvetica Bold
        5. Arial Bold
        6. Default
        """
        # List of fonts to try (bold, impactful fonts for captions)
        font_candidates = [
            # Windows fonts
            "impact.ttf",
            "IMPACT.TTF",
            "arialbd.ttf",
            "ARIALBD.TTF",
            "ariblk.ttf",
            "ARIBLK.TTF",
            # Common caption fonts
            "BebasNeue-Regular.ttf",
            "Montserrat-Bold.ttf",
            "Oswald-Bold.ttf",
            # Fallbacks
            "arial.ttf",
            "ARIAL.TTF",
            "helvetica.ttf",
        ]

        # Also check common font directories
        font_dirs = [
            "",  # Current directory
            "C:/Windows/Fonts/",
            "/usr/share/fonts/truetype/",
            "/System/Library/Fonts/",
            os.path.expanduser("~/.fonts/"),
        ]

        for font_name in font_candidates:
            for font_dir in font_dirs:
                try:
                    font_path = os.path.join(font_dir, font_name) if font_dir else font_name
                    font = ImageFont.truetype(font_path, size)
                    if font_name.lower() in ['impact.ttf', 'ariblk.ttf', 'bebasneue']:
                        print(f"   Loaded font: {font_name}")
                    return font
                except (OSError, IOError):
                    continue

        print("   Warning: No bold font found, using default")
        return ImageFont.load_default()

    def create_caption_chunks(self, transcript: TranscriptData) -> List[CaptionChunk]:
        """
        Chunk words into display groups using intelligent logic.

        Algorithm:
        1. Start new chunk if current chunk has 4 words (count limit)
        2. Start new chunk if current chunk duration exceeds 2 seconds (time limit)
        3. Start new chunk if previous word ends with punctuation (grammar break)

        Args:
            transcript: TranscriptData with word-level timestamps

        Returns:
            List of CaptionChunk objects ready for rendering
        """
        print("\n" + "="*70)
        print("CAPTION ENGINE: Creating Caption Chunks")
        print("="*70)
        print(f"Total words: {len(transcript.words)}")
        print(f"Max words per chunk: {self.max_words_per_chunk}")
        print(f"Max chunk duration: {self.max_chunk_duration}s")

        chunks = []
        current_chunk = []

        for i, word in enumerate(transcript.words):
            # Add word to current chunk
            current_chunk.append(word)

            # Determine if we should finalize this chunk
            should_finalize = False

            # Rule 1: Count limit (4 words)
            if len(current_chunk) >= self.max_words_per_chunk:
                should_finalize = True

            # Rule 2: Time limit (2 seconds from first word)
            elif len(current_chunk) > 1:
                chunk_duration = word.end_time - current_chunk[0].start_time
                if chunk_duration >= self.max_chunk_duration:
                    should_finalize = True

            # Rule 3: Grammar break (previous word ends with punctuation)
            if len(current_chunk) > 1:
                prev_word = current_chunk[-2].word
                if prev_word.endswith(('.', '!', '?', ',')):
                    should_finalize = True

            # Finalize chunk and start new one
            if should_finalize:
                chunk = CaptionChunk.from_words(current_chunk)
                chunks.append(chunk)
                current_chunk = []

        # Add remaining words as final chunk
        if current_chunk:
            chunk = CaptionChunk.from_words(current_chunk)
            chunks.append(chunk)

        print(f"\n   Created {len(chunks)} caption chunks")
        print("-" * 70)

        # Show first 5 chunks as preview
        for i, chunk in enumerate(chunks[:5], 1):
            duration = chunk.end_time - chunk.start_time
            emphasis_marker = " [EMPHASIS]" if chunk.has_emphasis else ""
            print(f"   {i}. [{chunk.start_time:.2f}s - {chunk.end_time:.2f}s] '{chunk.text}'{emphasis_marker}")

        if len(chunks) > 5:
            print(f"   ... and {len(chunks) - 5} more chunks")

        print("="*70)
        return chunks

    def render_caption_image(self, chunk: CaptionChunk) -> Image.Image:
        """
        Render a single caption chunk as a transparent PNG.

        Uses proper stroke rendering (not multiple offset draws).

        Args:
            chunk: CaptionChunk to render

        Returns:
            PIL Image (RGBA) with transparent background
        """
        # Create transparent canvas
        img = Image.new('RGBA', self.frame_size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Build the text with word-by-word styling info
        # First, calculate total width to center properly
        total_width = 0
        word_info = []

        for i, word_obj in enumerate(chunk.words):
            word_text = word_obj.word
            is_emphasis = word_obj.is_emphasis
            font = self.emphasis_font if is_emphasis else self.font
            color = self.emphasis_color if is_emphasis else self.normal_color

            # Get word dimensions
            bbox = draw.textbbox((0, 0), word_text, font=font)
            word_width = bbox[2] - bbox[0]

            # Add space width between words
            space_width = 0
            if i < len(chunk.words) - 1:
                space_bbox = draw.textbbox((0, 0), " ", font=font)
                space_width = space_bbox[2] - space_bbox[0]

            word_info.append({
                'text': word_text,
                'font': font,
                'color': color,
                'width': word_width,
                'space_width': space_width,
                'is_emphasis': is_emphasis
            })

            total_width += word_width + space_width

        # Calculate starting X position (centered)
        x = (self.frame_size[0] - total_width) // 2
        y = self.caption_y_position

        # Draw each word with stroke
        current_x = x
        for info in word_info:
            word_text = info['text']
            font = info['font']
            color = info['color']

            # Draw stroke (outline) using PIL's stroke parameter
            # This is cleaner than multiple offset draws
            draw.text(
                (current_x, y),
                word_text,
                font=font,
                fill=color,
                stroke_width=self.stroke_width,
                stroke_fill=self.stroke_color
            )

            # Move to next word position
            current_x += info['width'] + info['space_width']

        return img

    def generate_all_captions(self, transcript: TranscriptData) -> List[Tuple[Image.Image, float, float]]:
        """
        Generate all caption images for a transcript.

        This is the main entry point that:
        1. Chunks the transcript
        2. Renders each chunk as an image
        3. Returns list of (image, start_time, end_time) tuples

        Args:
            transcript: TranscriptData with word-level timestamps

        Returns:
            List of (Image, start_time, end_time) tuples ready for stitching
        """
        print("\n" + "="*70)
        print("CAPTION ENGINE: Generating All Captions")
        print("="*70)

        # Create chunks
        chunks = self.create_caption_chunks(transcript)

        # Render each chunk
        caption_images = []
        for i, chunk in enumerate(chunks):
            img = self.render_caption_image(chunk)
            caption_images.append((img, chunk.start_time, chunk.end_time))

            if (i + 1) % 20 == 0:
                print(f"   Rendered {i + 1}/{len(chunks)} captions...")

        print(f"\n   Generated {len(caption_images)} caption images")
        print("="*70)

        return caption_images

    def save_preview(self, chunk: CaptionChunk, output_path: str):
        """
        Save a single caption chunk as PNG for preview/debugging.

        Args:
            chunk: CaptionChunk to render
            output_path: Path to save PNG file
        """
        img = self.render_caption_image(chunk)
        # Add a dark background for visibility in preview
        preview = Image.new('RGBA', self.frame_size, (30, 30, 30, 255))
        preview.paste(img, (0, 0), img)
        preview.save(output_path)
        print(f"   Saved caption preview: {output_path}")
