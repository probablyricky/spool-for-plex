import unittest

from spool_for_plex.models import PlaybackState
from spool_for_plex.transitions import PlaybackTransitionDetector


def state(offset=60_000, observed_at=100.0, playback_state="playing", key="1", duration=7_200_000, title="Example"):
    return PlaybackState(
        media_type="movie",
        title=title,
        rating_key=key,
        guid="guid",
        state=playback_state,
        view_offset_ms=offset,
        duration_ms=duration,
        observed_at=observed_at,
    )


class TransitionTests(unittest.TestCase):
    def test_start_pause_resume(self):
        detector = PlaybackTransitionDetector()
        events = detector.observe(state())
        self.assertEqual([event["event"] for event in events], ["media_started"])

        events = detector.observe(state(playback_state="paused", observed_at=105.0))
        self.assertEqual([event["event"] for event in events], ["media_paused"])

        events = detector.observe(state(playback_state="playing", observed_at=110.0))
        self.assertEqual([event["event"] for event in events], ["media_resumed"])


    def test_event_includes_explicit_spoiler_boundary(self):
        detector = PlaybackTransitionDetector()
        events = detector.observe(state(playback_state="paused"))
        boundary = events[0]["spoiler_boundary"]
        self.assertEqual(boundary["mode"], "strict_no_spoilers")
        self.assertTrue(boundary["available"])
        self.assertEqual(boundary["max_plot_offset_ms"], 60_000)
        self.assertEqual(boundary["position_label"], "1:00")

    def test_seek_forward(self):
        detector = PlaybackTransitionDetector()
        detector.observe(state())
        events = detector.observe(state(offset=120_000, observed_at=105.0))
        self.assertEqual([event["event"] for event in events], ["seek_forward"])

    def test_near_end_only_once(self):
        detector = PlaybackTransitionDetector(near_end_percent=90.0)
        detector.observe(state(offset=6_600_000))
        events = detector.observe(state(offset=6_610_000, observed_at=105.0))
        self.assertIn("near_end", [event["event"] for event in events])
        events = detector.observe(state(offset=6_620_000, observed_at=110.0))
        self.assertNotIn("near_end", [event["event"] for event in events])

    def test_credits_marker_can_trigger_near_end(self):
        detector = PlaybackTransitionDetector(near_end_percent=99.0, near_end_remaining_ms=1)
        first = state(offset=4_000_000)
        first.credits_start_ms = 5_000_000
        detector.observe(first)
        second = state(offset=5_010_000, observed_at=105.0)
        second.credits_start_ms = 5_000_000
        events = detector.observe(second)
        self.assertIn("near_end", [event["event"] for event in events])

    def test_finished_when_near_end_session_disappears(self):
        detector = PlaybackTransitionDetector()
        detector.observe(state(offset=7_190_000))
        events = detector.observe(None)
        self.assertEqual([event["event"] for event in events], ["media_finished"])

    def test_stopped_when_not_finished(self):
        detector = PlaybackTransitionDetector()
        detector.observe(state(offset=100_000))
        events = detector.observe(None)
        self.assertEqual([event["event"] for event in events], ["media_stopped"])

    def test_finished_episode_is_reported_when_next_episode_autoplays(self):
        detector = PlaybackTransitionDetector()
        first = state(offset=43 * 60 * 1000, duration=45 * 60 * 1000, title="Episode")
        second = state(key="next", title="Next", offset=10_000, duration=45 * 60 * 1000)
        detector.observe(first)
        events = detector.observe(second)
        kinds = [event["event"] for event in events]
        self.assertEqual(kinds, ["media_finished", "media_changed"])
        self.assertEqual(events[0]["previous_playback"]["title"], "Episode")
        self.assertEqual(events[0]["playback"]["title"], "Next")
        self.assertEqual(events[0]["spoiler_boundary"]["rating_key"], "1")


if __name__ == "__main__":
    unittest.main()
