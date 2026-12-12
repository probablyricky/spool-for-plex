import unittest

from spool_for_plex.fastpath import classify_fast_intent, requested_fact_topics
from spool_for_plex.subtitles import cues_through, parse_subtitles, recent_dialogue_lines


SRT = b"""1
00:00:01,000 --> 00:00:03,000
Hello there.

2
00:00:10,000 --> 00:00:12,000
We need to leave now.

3
00:00:20,000 --> 00:00:22,000
This future line must not appear.
"""

VTT = b"""WEBVTT

00:01.000 --> 00:03.000
<i>Hello</i> there.

00:10.000 --> 00:12.000
We need to leave now.
"""


class FastPathTests(unittest.TestCase):
    def test_fast_intent_classification(self):
        self.assertEqual(classify_fast_intent("how much time left?"), "progress")
        self.assertEqual(classify_fast_intent("who is in this?"), "cast")
        self.assertEqual(classify_fast_intent("what did they say?"), "recent_dialogue")
        self.assertEqual(classify_fast_intent("my bookmarks?"), "bookmarks")
        self.assertEqual(classify_fast_intent("who directed this?"), "facts")
        self.assertIsNone(classify_fast_intent("explain the ending in detail"))
        self.assertEqual(classify_fast_intent("", "who_is_that"), "cast")

    def test_srt_parser_and_spoiler_boundary(self):
        cues = parse_subtitles(SRT)
        self.assertEqual(len(cues), 3)
        bounded = cues_through(cues, 15_000)
        self.assertEqual(len(bounded), 2)
        lines = recent_dialogue_lines(bounded, 15_000, window_ms=90_000)
        self.assertIn("We need to leave now.", lines)
        self.assertNotIn("This future line must not appear.", lines)

    def test_vtt_parser_strips_markup(self):
        cues = parse_subtitles(VTT)
        self.assertEqual(cues[0]["text"], "Hello there.")
        self.assertEqual(cues[0]["start_ms"], 1_000)

    def test_director_and_year_buttons_have_classifications(self):
        self.assertEqual(classify_fast_intent("", "director"), "director")
        self.assertEqual(classify_fast_intent("", "year"), "year")
        self.assertEqual(classify_fast_intent("", "time_left"), "progress")

    def test_filming_location_topic_is_detected(self):
        self.assertIn("filming_locations", requested_fact_topics("Where was it filmed?"))

    def test_budget_topic_is_detected(self):
        self.assertIn("budget", requested_fact_topics("What was the budget?"))

    def test_srt_zero_timestamp_is_kept(self):
        cues = parse_subtitles(b"1\n00:00:00,000 --> 00:00:01,000\nOpening line.\n")
        self.assertEqual(cues[0]["start_ms"], 0)
        self.assertEqual(cues[0]["text"], "Opening line.")

    def test_ass_parser(self):
        ass = b"""[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\\i1}Hello{\\i0}\\Nthere.
"""
        cues = parse_subtitles(ass)
        self.assertEqual(cues[0]["start_ms"], 1_000)
        self.assertEqual(cues[0]["text"], "Hello there.")


if __name__ == "__main__":
    unittest.main()
