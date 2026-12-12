import unittest

from spool_for_plex.fastai import build_fast_answer_prompt, build_who_is_that_prompt, transcript_excerpt
from spool_for_plex.models import PlaybackState


def playback():
    return PlaybackState(
        media_type="movie",
        title="Example",
        rating_key="1",
        guid="guid",
        state="playing",
        view_offset_ms=300_000,
        duration_ms=7_200_000,
        observed_at=100.0,
    )


class FastAITests(unittest.TestCase):
    def test_scene_excerpt_uses_short_recent_window(self):
        cues = [
            {"start_ms": 100_000, "end_ms": 149_000, "text": "too old"},
            {"start_ms": 150_000, "end_ms": 151_000, "text": "inside window"},
            {"start_ms": 299_000, "end_ms": 301_000, "text": "future"},
        ]
        excerpt = transcript_excerpt(cues, 300_000, "explain_scene")
        self.assertNotIn("too old", excerpt)
        self.assertIn("inside window", excerpt)
        self.assertNotIn("future", excerpt)

    def test_scene_prompt_omits_speculative_cast_reference(self):
        details = {"roles": [{"actor": "Example Actor", "character": "Example Character"}]}
        _system, user = build_fast_answer_prompt(playback(), details, "Explain this scene", "[1:00] line", 300_000)
        self.assertNotIn("Cast reference", user)

    def test_person_prompt_includes_cast_reference(self):
        details = {"roles": [{"actor": "Example Actor", "character": "Example Character"}]}
        _system, user = build_fast_answer_prompt(playback(), details, "Who is that character?", "[1:00] line", 300_000)
        self.assertIn("Example Actor as Example Character", user)

    def test_who_is_that_prompt_constrains_visual_answer_to_cast(self):
        details = {"roles": [{"actor": "Example Actor", "character": "Example Character"}]}
        system, user = build_who_is_that_prompt(playback(), details)
        self.assertIn("constrained to the supplied cast reference", system)
        self.assertIn("Example Actor as Example Character", user)
        self.assertIn("likely", user.lower())


if __name__ == "__main__":
    unittest.main()
