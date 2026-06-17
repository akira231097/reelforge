"""Unit tests for the core domain models — no network or API keys required."""
import unittest

from reelforge.models import (
    WordTimestamp,
    TranscriptData,
    CaptionChunk,
    EmphasisWord,
    RoutingSummary,
    QualityReport,
)


def _transcript():
    words = [
        WordTimestamp(word="Build", start_time=0.0, end_time=0.4),
        WordTimestamp(word="a", start_time=0.4, end_time=0.5),
        WordTimestamp(word="system", start_time=0.5, end_time=1.0),
        WordTimestamp(word="you", start_time=1.0, end_time=1.2),
        WordTimestamp(word="trust", start_time=1.2, end_time=1.7),
    ]
    return TranscriptData(clip_id="t1", words=words, duration=1.7)


class TestTranscriptData(unittest.TestCase):
    def test_get_text(self):
        self.assertEqual(_transcript().get_text(), "Build a system you trust")

    def test_get_words_in_range(self):
        sub = _transcript().get_words_in_range(0.5, 1.2)
        self.assertEqual([w.word for w in sub], ["system", "you"])

    def test_mark_emphasis_matches_by_word_and_time(self):
        t = _transcript()
        self.assertTrue(t.mark_emphasis("system", 0.5, 1.0))
        self.assertTrue(next(w for w in t.words if w.word == "system").is_emphasis)

    def test_mark_emphasis_respects_time_tolerance(self):
        t = _transcript()
        # right word, far-off time -> no match
        self.assertFalse(t.mark_emphasis("system", 9.0, 9.5))

    def test_mark_all_emphasis_counts_matches(self):
        t = _transcript()
        marks = [
            EmphasisWord(word="Build", word_index=0, start_time=0.0, end_time=0.4),
            EmphasisWord(word="trust", word_index=4, start_time=1.2, end_time=1.7),
            EmphasisWord(word="missing", word_index=9, start_time=5.0, end_time=5.5),
        ]
        self.assertEqual(t.mark_all_emphasis(marks), 2)


class TestCaptionChunk(unittest.TestCase):
    def test_from_words_aggregates_timing_and_text(self):
        words = _transcript().words[:3]
        chunk = CaptionChunk.from_words(words)
        self.assertEqual(chunk.text, "Build a system")
        self.assertEqual(chunk.start_time, 0.0)
        self.assertEqual(chunk.end_time, 1.0)
        self.assertFalse(chunk.has_emphasis)

    def test_from_words_detects_emphasis(self):
        words = [WordTimestamp(word="now", start_time=0.0, end_time=0.3, is_emphasis=True)]
        self.assertTrue(CaptionChunk.from_words(words).has_emphasis)

    def test_from_words_rejects_empty(self):
        with self.assertRaises(ValueError):
            CaptionChunk.from_words([])


class TestReports(unittest.TestCase):
    def test_routing_summary_renders(self):
        s = RoutingSummary(
            total_segments=4, sora_generated=1, stock_fetched=2,
            zoom_only=1, fallbacks_triggered=1, estimated_cost_savings=1.0,
        )
        out = s.summary()
        self.assertIn("Total Segments:     4", out)
        self.assertIn("$1.00", out)

    def test_quality_report_pass_flag(self):
        r = QualityReport(
            overall_score=82, caption_sync_score=90, broll_relevance_score=80,
            transition_quality_score=78, engagement_potential_score=85, passed=True,
        )
        self.assertIn("PASSED", r.summary())


if __name__ == "__main__":
    unittest.main()
