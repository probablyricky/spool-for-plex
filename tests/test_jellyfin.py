import unittest
import unittest.mock

from spool_for_plex.jellyfin import parse_item_details, parse_sessions_json, ticks_to_ms
from spool_for_plex.media import MediaConfigurationError, create_media_client, validate_server_url
from spool_for_plex.jellyfin import JellyfinClient


SESSION_PAYLOAD = [
    {
        "UserName": "Viewer",
        "DeviceName": "Living Room TV",
        "DeviceId": "device-1",
        "PlayState": {"IsPaused": True, "PositionTicks": 600_000 * 10_000, "MediaSourceId": "source-1", "SubtitleStreamIndex": 3},
        "NowPlayingItem": {
            "Id": "item-1",
            "Name": "Pilot",
            "Type": "Episode",
            "SeriesName": "Example Show",
            "SeriesId": "series-1",
            "SeasonId": "season-1",
            "ParentIndexNumber": 1,
            "IndexNumber": 2,
            "ProductionYear": 2024,
            "RunTimeTicks": 3_600_000 * 10_000,
            "Overview": "A spoiler-heavy synopsis.",
            "OfficialRating": "TV-14",
            "ProviderIds": {"Imdb": "tt1234567", "Tmdb": "42"},
        },
    }
]


class JellyfinTests(unittest.TestCase):
    def test_ticks_to_ms(self):
        self.assertEqual(ticks_to_ms(10_000), 1)
        self.assertEqual(ticks_to_ms(600_000 * 10_000), 600_000)

    def test_parse_episode_session(self):
        session = parse_sessions_json(SESSION_PAYLOAD, observed_at=100.0)[0]
        self.assertEqual(session.media_type, "episode")
        self.assertEqual(session.display_title, "Example Show S01E02 “Pilot”")
        self.assertEqual(session.state, "paused")
        self.assertEqual(session.view_offset_ms, 600_000)
        self.assertEqual(session.duration_ms, 3_600_000)
        self.assertEqual(session.player_title, "Living Room TV")
        self.assertEqual(session.account_title, "Viewer")
        self.assertEqual(session.external_guids["imdb"], "imdb://tt1234567")
        self.assertTrue(session.thumb.startswith("/Items/item-1/Images/Primary"))
        self.assertEqual(session.media_source_id, "source-1")
        self.assertEqual(session.subtitle_stream_index, 3)

    def test_parse_item_details(self):
        details = parse_item_details(
            {
                "Id": "item-1",
                "Name": "Example Movie",
                "Type": "Movie",
                "ProductionYear": 2024,
                "Genres": ["Drama"],
                "Studios": [{"Name": "Example Studio"}],
                "People": [
                    {"Name": "Example Director", "Type": "Director"},
                    {"Name": "Example Actor", "Type": "Actor", "Role": "Example Character", "Id": "person-1"},
                ],
                "ProviderIds": {"Imdb": "tt1234567"},
                "MediaSources": [
                    {"Id": "source-1", "MediaStreams": [{"Type": "Subtitle", "Index": 3, "Codec": "srt", "Language": "eng", "IsDefault": True}]}
                ],
            }
        )
        self.assertEqual(details["directors"], ["Example Director"])
        self.assertEqual(details["roles"][0]["actor"], "Example Actor")
        self.assertEqual(details["subtitle_streams"][0]["id"], "item-1:source-1:3")
        self.assertEqual(details["subtitle_streams"][0]["stream_index"], 3)
        self.assertEqual(details["subtitle_streams"][0]["media_source_id"], "source-1")
        self.assertEqual(details["external_guids"]["imdb"], "imdb://tt1234567")


    def test_server_identity_requires_jellyfin_shape(self):
        client = JellyfinClient("http://jellyfin.example", "token")
        client._get_json = lambda path: {"Id": "server-1", "ServerName": "Home", "Version": "10.9.0"}
        identity = client.get_server_identity()
        self.assertEqual(identity["version"], "10.9.0")
        self.assertEqual(identity["server_id"], "server-1")
        client._get_json = lambda path: {"Version": "10.9.0"}
        with self.assertRaises(Exception):
            client.get_server_identity()

    def test_subtitle_stream_download_uses_item_source_and_index(self):
        calls = []

        class Response:
            headers = type("Headers", (), {"get_content_type": lambda self: "application/x-subrip"})()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"

        def fake_urlopen(request, timeout):
            calls.append((request.full_url, request.headers, timeout))
            return Response()

        client = JellyfinClient("http://jellyfin.example", "token")
        with unittest.mock.patch("spool_for_plex.jellyfin.secure_urlopen", fake_urlopen):
            data, content_type = client.get_stream("item-1:source-1:3")
        self.assertEqual(data.startswith(b"1\n"), True)
        self.assertEqual(content_type, "application/x-subrip")
        self.assertEqual(calls[0][0], "http://jellyfin.example/Videos/item-1/source-1/Subtitles/3/Stream.srt")
        self.assertEqual(calls[0][1]["Authorization"], 'MediaBrowser Token="token"')
        self.assertEqual(calls[0][1]["X-emby-token"], "token")

    def test_url_validation_rejects_credentials_and_paths(self):
        self.assertEqual(validate_server_url("http://127.0.0.1:8096/"), "http://127.0.0.1:8096")
        for url in ("https://user:pass@example.com", "https://example.com/api", "ftp://example.com", "http://media.example.com"):
            with self.assertRaises(MediaConfigurationError, msg=url):
                validate_server_url(url)

    def test_factory_returns_jellyfin_client(self):
        client = create_media_client("jellyfin", "http://127.0.0.1:8096", "token")
        self.assertIsInstance(client, JellyfinClient)
        self.assertEqual(client.base_url, "http://127.0.0.1:8096")


if __name__ == "__main__":
    unittest.main()
