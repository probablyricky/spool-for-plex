import unittest
from pathlib import Path

from spool_for_plex.plex import choose_primary_session, parse_metadata_xml, parse_sessions_xml


ROOT = Path(__file__).resolve().parents[1]


class PlexParsingTests(unittest.TestCase):
    def test_parse_movie_session(self):
        sessions = parse_sessions_xml((ROOT / "examples" / "plex-session.xml").read_bytes(), observed_at=1000.0)
        self.assertEqual(len(sessions), 1)
        session = sessions[0]
        self.assertEqual(session.media_type, "movie")
        self.assertEqual(session.title, "Home Alone 2: Lost in New York")
        self.assertEqual(session.year, 1992)
        self.assertEqual(session.rating_key, "15070")
        self.assertEqual(session.state, "playing")
        self.assertEqual(session.view_offset_ms, 1089000)
        self.assertEqual(session.duration_ms, 7200447)
        self.assertEqual(session.display_title, "Home Alone 2: Lost in New York (1992)")
        self.assertEqual(session.position_label, "18:09 of 2:00:00")
        self.assertAlmostEqual(session.percent_complete, 15.12, places=2)

    def test_parse_episode_session(self):
        sessions = parse_sessions_xml((ROOT / "examples" / "plex-episode-session.xml").read_bytes(), observed_at=1000.0)
        session = sessions[0]
        self.assertEqual(session.media_type, "episode")
        self.assertEqual(session.show_title, "Example Show")
        self.assertEqual(session.season_number, 2)
        self.assertEqual(session.episode_number, 7)
        self.assertEqual(session.display_title, "Example Show S02E07 “The One With the Example”")

    def test_choose_primary_prefers_playing(self):
        sessions = parse_sessions_xml((ROOT / "examples" / "plex-session.xml").read_bytes(), observed_at=1000.0)
        self.assertIs(choose_primary_session(sessions), sessions[0])

    def test_player_machine_identifier_is_accepted_as_uuid(self):
        xml = b"""<MediaContainer><Video ratingKey='1' type='movie' title='Example' viewOffset='0' duration='1000'><Player machineIdentifier='machine-1' state='playing'/></Video></MediaContainer>"""
        session = parse_sessions_xml(xml)[0]
        self.assertEqual(session.player_uuid, "machine-1")

    def test_strict_account_filter_ignores_other_accounts(self):
        from spool_for_plex.models import PlaybackState

        mine = PlaybackState("movie", "Mine", "1", "guid", "playing", 1, 100, 100.0, account_title="DemoUser")
        guest = PlaybackState("movie", "Guest", "2", "guid", "playing", 1, 100, 101.0, account_title="Guest")
        self.assertIs(choose_primary_session([guest, mine], "DemoUser", True), mine)
        self.assertIsNone(choose_primary_session([guest], "DemoUser", True))
        self.assertIs(choose_primary_session([guest], "DemoUser", False), guest)



    def test_parse_show_directory_roles_for_episode_fallback(self):
        xml = b"""<MediaContainer><Directory ratingKey='show-1' type='show' title='Example Show'><Role tag='Example Actor' role='Example Character'/></Directory></MediaContainer>"""
        details = parse_metadata_xml(xml)
        self.assertEqual(details["rating_key"], "show-1")
        self.assertEqual(details["roles"][0]["actor"], "Example Actor")
        self.assertEqual(details["roles"][0]["character"], "Example Character")


if __name__ == "__main__":
    unittest.main()
