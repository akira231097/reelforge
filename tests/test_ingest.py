"""Unit tests for the ingest layer — no network or API keys required."""
import json
import os
import tempfile
import unittest

from reelforge.ingest.transcript_loader import TranscriptLoader
from reelforge.ingest.source import ClipSource

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(REPO_ROOT, "samples", "sample_transcript.json")


class TestTranscriptLoader(unittest.TestCase):
    def setUp(self):
        self.loader = TranscriptLoader()

    def test_loads_sample_transcript(self):
        t = self.loader.load(SAMPLE, "demo-001")
        self.assertGreater(len(t.words), 0)
        self.assertGreater(t.duration, 0)
        self.assertEqual(t.clip_id, "demo-001")

    def test_skips_malformed_words(self):
        payload = {
            "clip_id": "x",
            "words": [
                {"word": "good", "start_time": 0.0, "end_time": 0.5},
                {"word": "bad"},  # missing timings -> skipped
                {"word": "alsogood", "start_time": 0.5, "end_time": 1.0},
            ],
        }
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            t = self.loader.load(path, "x")
        self.assertEqual([w.word for w in t.words], ["good", "alsogood"])

    def test_derives_duration_when_absent(self):
        payload = [{"word": "a", "start_time": 0.0, "end_time": 2.5}]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            t = self.loader.load(path, "x")
        self.assertEqual(t.duration, 2.5)

    def test_basic_transcript_has_zero_timing(self):
        t = self.loader.create_basic_transcript("hello world", "x")
        self.assertEqual(len(t.words), 2)
        self.assertEqual(t.duration, 0.0)


class TestClipSource(unittest.TestCase):
    def test_load_falls_back_when_transcript_missing(self):
        """A bad transcript source degrades to a basic transcript, not a crash."""
        class _Src(ClipSource):
            def _resolve_transcript_source(self, clip_id):
                return os.path.join("does", "not", "exist.json")

        clip = _Src().load("demo-001")
        self.assertEqual(clip.clip_id, "demo-001")
        self.assertIsNotNone(clip.transcript)


if __name__ == "__main__":
    unittest.main()
