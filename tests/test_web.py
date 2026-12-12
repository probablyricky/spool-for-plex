import json
import os
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

from spool_for_plex.models import PlaybackState
from spool_for_plex.plex import parse_metadata_xml
from spool_for_plex.web import CompanionWebService, artwork_url, build_display_payload, validate_art_path


METADATA_XML = b"""<MediaContainer size="1">
  <Video ratingKey="14719" key="/library/metadata/14719" type="movie" title="Example Movie"
         year="2024" art="/library/metadata/14719/art/1" thumb="/library/metadata/14719/thumb/1"
         studio="Example Studio" tagline="A test tagline" contentRating="PG-13">
    <Guid id="imdb://tt1234567" />
    <Genre tag="Drama" />
    <Director tag="Example Director" />
    <Role tag="Example Actor" role="Example Character" thumb="/library/metadata/14719/role/1" />
    <Media><Part><Stream id="99" streamType="3" codec="srt" language="English" languageCode="eng" selected="1" key="/library/streams/99" /></Part></Media>
  </Video>
</MediaContainer>"""


def playback():
    return PlaybackState(
        media_type="movie",
        title="Example Movie",
        rating_key="14719",
        guid="plex://movie/example",
        state="playing",
        view_offset_ms=600_000,
        duration_ms=3_600_000,
        observed_at=time.time(),
        year=2024,
        player_title="iPhone",
        library_section_title="Movies",
        summary="A synopsis that should not reach the display payload.",
        content_rating="PG-13",
        external_guids={"imdb": "imdb://tt1234567"},
        art="/library/metadata/14719/art/1",
        thumb="/library/metadata/14719/thumb/1",
    )


class FakePlex:
    def get_art(self, path):
        return b"image-bytes", "image/jpeg"


class FakeBroker:
    def __init__(self):
        self.config = {"poll_interval_seconds": 5, "web_access_token": "test-token"}
        self.plex = FakePlex()
        self.playback = playback()
        self.details = {
            "art": self.playback.art,
            "thumb": self.playback.thumb,
            "roles": [
                {
                    "actor": "Example Actor",
                    "character": "Example Character",
                    "thumb": "/library/metadata/14719/role/1",
                }
            ],
            "genres": ["Drama"],
            "directors": ["Example Director"],
            "studio": "Example Studio",
        }

    def current_playback(self):
        return self.playback

    def current_media_details(self):
        return self.details

    def current_bookmarks(self):
        return list(getattr(self, "bookmarks", []))

    def current_watch_journal(self):
        return list(getattr(self, "watch_journal", []))

    def handle_web_action(self, action, payload=None):
        if action != "bookmark":
            return {"ok": False, "message": "Unsupported"}
        if not hasattr(self, "bookmarks"):
            self.bookmarks = []
        reaction = (payload or {}).get("reaction")
        bookmark = {"time_label": "10:00", "title": "Example Movie", "note": "Marked from the second screen", "reaction": reaction}
        self.bookmarks.insert(0, bookmark)
        return {"ok": True, "message": "Moment marked at 10:00.", "bookmark": bookmark}


class WebTests(unittest.TestCase):
    def test_metadata_parser_extracts_display_details(self):
        details = parse_metadata_xml(METADATA_XML)
        self.assertEqual(details["title"], "Example Movie")
        self.assertEqual(details["genres"], ["Drama"])
        self.assertEqual(details["directors"], ["Example Director"])
        self.assertEqual(details["roles"][0]["actor"], "Example Actor")
        self.assertEqual(details["subtitle_streams"][0]["id"], "99")
        self.assertTrue(details["subtitle_streams"][0]["selected"])
        self.assertEqual(details["external_guids"]["imdb"], "imdb://tt1234567")

    def test_metadata_parser_extracts_credits_marker(self):
        xml = b"""<MediaContainer><Video ratingKey="1" title="Credits Example">
        <Marker type="credits" startTimeOffset="5400000" endTimeOffset="5700000" />
        </Video></MediaContainer>"""
        details = parse_metadata_xml(xml)
        self.assertEqual(details["credits_start_ms"], 5_400_000)

    def test_paused_payload_prioritizes_smart_pause_card(self):
        broker = FakeBroker()
        broker.playback.state = "paused"
        broker.playback.view_offset_ms = 1_800_000
        payload = build_display_payload(broker)
        first = payload["display"]["engagement_cards"][0]
        self.assertEqual(first["eyebrow"], "Paused mid-story")

    def test_art_path_validation_is_restricted(self):
        self.assertEqual(
            validate_art_path("/library/metadata/1/thumb/2"),
            "/library/metadata/1/thumb/2",
        )
        for path in (
            "https://example.com/image.jpg",
            "/status/sessions",
            "/library/metadata/../servers",
            "/library/metadata/14719",
            "/Items/item-1",
            "relative/path",
            "/library/metadata/14719/%2e%2e/servers",
            "/library/metadata/14719/%252e%252e%252fservers",
        ):
            with self.assertRaises(ValueError, msg=path):
                validate_art_path(path)

    def test_display_payload_is_spoiler_safe_and_uses_art_proxy(self):
        payload = build_display_payload(FakeBroker())
        self.assertNotIn("summary", payload["playback"])
        self.assertTrue(payload["display"]["hero_art"].startswith("/art?path="))
        self.assertEqual(payload["display"]["cast"][0]["actor"], "Example Actor")
        self.assertTrue(payload["display"]["cast"][0]["image"].startswith("/art?path="))
        self.assertEqual(payload["display"]["links"]["IMDb"], "https://www.imdb.com/title/tt1234567/")
        self.assertTrue(payload["display"]["engagement_cards"])

    def test_remote_art_is_not_rendered_or_proxied(self):
        self.assertIsNone(artwork_url("https://metadata.example/image.jpg"))

    def test_http_server_requires_token_and_serves_state_and_art(self):
        broker = FakeBroker()
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            with self.assertRaises(urllib.error.HTTPError) as unauthorized:
                urllib.request.urlopen(base + "/api/state", timeout=3)
            self.assertEqual(unauthorized.exception.code, 401)

            with urllib.request.urlopen(base + "/", timeout=3) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(b"Spoolie", response.read())

            with urllib.request.urlopen(base + "/?k=test-token", timeout=3) as response:
                self.assertEqual(response.status, 200)
                cookie = response.headers.get("Set-Cookie", "").split(";", 1)[0]
                self.assertIn("spool_for_plex_access=test-token", cookie)

            request = urllib.request.Request(base + "/api/state", headers={"Cookie": cookie})
            with urllib.request.urlopen(request, timeout=3) as response:
                state = json.loads(response.read().decode("utf-8"))
            self.assertEqual(state["playback"]["title"], "Example Movie")

            art_path = state["display"]["poster_art"]
            request = urllib.request.Request(base + art_path, headers={"Cookie": cookie})
            with urllib.request.urlopen(request, timeout=3) as response:
                self.assertEqual(response.headers.get_content_type(), "image/jpeg")
                self.assertEqual(response.read(), b"image-bytes")

            action_request = urllib.request.Request(
                base + "/api/action",
                data=b'{"action":"bookmark","reaction":"great"}',
                headers={"Cookie": cookie, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(action_request, timeout=3) as response:
                action_result = json.loads(response.read().decode("utf-8"))
            self.assertTrue(action_result["ok"])
            self.assertEqual(broker.current_bookmarks()[0]["time_label"], "10:00")
            self.assertEqual(broker.current_bookmarks()[0]["reaction"], "great")
        finally:
            service.stop()


if __name__ == "__main__":
    unittest.main()


class FailingSetupBroker(FakeBroker):
    def setup_required(self):
        return True

    def configure_media_server(self, server_type, server_url, token, allow_lan_access=False, doesthedogdie_api_key="", ai_base_url="", ai_model="", ai_api_key=""):
        raise Exception("urlopen error [Errno 111] Connection refused")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class FriendlySetupFailureTests(unittest.TestCase):
    def test_failed_setup_uses_plain_english_and_preserves_nonsecret_inputs(self):
        broker = FailingSetupBroker()
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            with urllib.request.urlopen(base + "/setup?setup_nonce=" + service.setup_nonce, timeout=3) as response:
                page = response.read().decode("utf-8")
            import re
            nonce = re.search(r'name="setup_nonce" value="([^"]+)"', page).group(1)
            body = urllib.parse.urlencode(
                {
                    "setup_nonce": nonce,
                    "server_type": "jellyfin",
                    "server_url": "http://127.0.0.1:8096",
                    "token": "typed" + "-secret",
                    "ai_base_url": "http://127.0.0.1:11434/v1",
                    "ai_model": "llama3.2:3b",
                    "allow_lan": "yes",
                }
            ).encode("utf-8")
            request = urllib.request.Request(base + "/api/setup", data=body, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(request, timeout=3)
            html = failure.exception.read().decode("utf-8")
            self.assertIn("Could not reach a Jellyfin server at that address", html)
            self.assertNotIn("Errno 111", html)
            self.assertIn('value="http://127.0.0.1:8096"', html)
            self.assertIn('value="http://127.0.0.1:11434/v1"', html)
            self.assertIn('value="llama3.2:3b"', html)
            self.assertIn('name="allow_lan" checked', html)
            self.assertNotIn('value="typed-secret"', html)
        finally:
            service.stop()

    def test_endpoint_normalization_keeps_ipv6_hosts_distinct(self):
        from spool_for_plex.web import preferred_access_url, normalized_http_endpoint

        self.assertEqual(
            normalized_http_endpoint("http://[2001:db8::10]:80/v1"),
            normalized_http_endpoint("http://[2001:db8::10]/v1"),
        )
        self.assertNotEqual(
            normalized_http_endpoint("http://[2001:db8::10]:81/v1"),
            normalized_http_endpoint("http://[2001:db8::10]/v1"),
        )
        self.assertNotEqual(
            normalized_http_endpoint("http://[2001:db8::10]:81/v1"),
            normalized_http_endpoint("http://[2001:db8::1]:81/v1"),
        )

        broker = type("Broker", (), {"config": {"web_access_token": "token", "web_port": 8787, "web_host": "0.0.0.0"}})()
        with mock.patch.dict(os.environ, {"SPOOL_IN_DOCKER": "1"}):
            self.assertEqual(preferred_access_url(broker, "127.0.0.1:8787"), "http://127.0.0.1:8787/?k=token")
        self.assertEqual(preferred_access_url(broker, "192.0.2.10:8787"), "http://192.0.2.10:8787/?k=token")

    def test_blank_ai_key_is_not_reused_when_endpoint_changes(self):
        broker = FakeSetupBroker()
        broker.complete = True
        broker.config.update(
            {
                "media_server_type": "plex",
                "media_server_url": "http://127.0.0.1:32400",
                "media_server_token": "saved-media-token",
                "fast_ai_enabled": True,
                "fast_ai_base_url": "http://127.0.0.1:11434/v1",
                "fast_ai_model": "llama3.2:3b",
                "fast_ai_api_key": "saved-ai-key",
            }
        )
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            body = urllib.parse.urlencode(
                {
                    "setup_nonce": service.setup_nonce,
                    "server_type": "plex",
                    "server_url": "http://127.0.0.1:32400",
                    "ai_base_url": "http://127.0.0.1:9999/v1",
                    "ai_model": "llama3.2:3b",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                base + "/api/setup?k=test-token",
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=3):
                pass
            self.assertEqual(broker.setup_calls[-1][-1], "")

            broker.config["fast_ai_base_url"] = "https://ai.example/v1"
            broker.config["fast_ai_api_key"] = "saved-ai-key"
            equivalent_body = urllib.parse.urlencode(
                {
                    "setup_nonce": service.setup_nonce,
                    "server_type": "plex",
                    "server_url": "http://127.0.0.1:32400",
                    "ai_base_url": "https://ai.example:443/v1",
                    "ai_model": "llama3.2:3b",
                }
            ).encode("utf-8")
            equivalent_request = urllib.request.Request(
                base + "/api/setup?k=test-token",
                data=equivalent_body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(equivalent_request, timeout=3):
                pass
            self.assertEqual(broker.setup_calls[-1][-1], "saved-ai-key")
        finally:
            service.stop()



class FakeSetupBroker(FakeBroker):
    def __init__(self):
        super().__init__()
        self.setup_calls = []
        self.complete = False

    def setup_required(self):
        return not self.complete

    def configure_media_server(self, server_type, server_url, token, allow_lan_access=False, doesthedogdie_api_key="", ai_base_url="", ai_model="", ai_api_key=""):
        self.setup_calls.append((server_type, server_url, token, allow_lan_access, doesthedogdie_api_key, ai_base_url, ai_model, ai_api_key))
        self.complete = True
        if allow_lan_access:
            self.config["web_host"] = "0.0.0.0"
        return {"server_type": server_type, "server_url": server_url, "lan_access": allow_lan_access}



class FirstRunSetupTests(unittest.TestCase):
    def test_first_run_homepage_gives_instructions_without_exposing_nonce(self):
        broker = FakeSetupBroker()
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            with urllib.request.urlopen(base + "/", timeout=3) as response:
                body = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("exact", body)
            self.assertIn("First-run setup", body)
            self.assertNotIn(service.setup_nonce, body)
        finally:
            service.stop()

    def test_setup_page_is_available_before_configuration_and_locked_after(self):
        broker = FakeSetupBroker()
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            with urllib.request.urlopen(base + "/setup?setup_nonce=" + service.setup_nonce, timeout=3) as response:
                html = response.read().decode("utf-8")
            self.assertIn("first-run setup", html)
            self.assertIn('name="server_type"', html)
            with self.assertRaises(urllib.error.HTTPError) as missing_nonce:
                urllib.request.urlopen(base + "/setup", timeout=3)
            self.assertEqual(missing_nonce.exception.code, 403)
            import re
            nonce = re.search(r'name="setup_nonce" value="([^"]+)"', html).group(1)
            self.assertNotEqual(nonce, "test-token")

            token_value = "test-double-media-token"
            body = urllib.parse.urlencode(
                {
                    "setup_nonce": nonce,
                    "server_type": "jellyfin",
                    "server_url": "http://127.0.0.1:8096",
                    "token": token_value,
                    "allow_lan": "yes",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                base + "/api/setup",
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                complete = response.read().decode("utf-8")
            self.assertIn("Spoolie", complete)
            self.assertIn("generated locally", complete)
            self.assertIn("qr-panel", complete)
            self.assertIn("/setup-complete?k=test-token", response.geturl())
            self.assertNotEqual(service.setup_nonce, nonce)
            self.assertEqual(
                broker.setup_calls,
                [("jellyfin", "http://127.0.0.1:8096", token_value, True, "", "", "", "")],
            )

            with urllib.request.urlopen(base + "/setup", timeout=3) as response:
                finished = response.read().decode("utf-8")
            self.assertIn("Spoolie is ready", finished)
            self.assertNotIn("/?k=test-token", finished)
        finally:
            service.stop()


    def test_authorized_local_user_can_reopen_settings_and_keep_saved_token(self):
        broker = FakeSetupBroker()
        broker.complete = True
        broker.config.update(
            {
                "media_server_type": "jellyfin",
                "media_server_url": "http://host.docker.internal:8096",
                "media_server_token": "saved-token",
                "fast_ai_enabled": True,
                "fast_ai_base_url": "http://host.docker.internal:11434/v1",
                "fast_ai_model": "llama3.2:3b",
            }
        )
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            with urllib.request.urlopen(base + "/setup?k=test-token", timeout=3) as response:
                html = response.read().decode("utf-8")
            self.assertIn("Update your connection", html)
            self.assertIn('value="http://host.docker.internal:8096"', html)
            self.assertIn("Leave blank to keep the saved token", html)
            import re
            nonce = re.search(r'name="setup_nonce" value="([^"]+)"', html).group(1)

            body = urllib.parse.urlencode(
                {
                    "setup_nonce": nonce,
                    "server_type": "jellyfin",
                    "server_url": "http://host.docker.internal:8096",
                    "token": "",
                    "ai_base_url": "http://host.docker.internal:11434/v1",
                    "ai_model": "llama3.2:3b",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                base + "/api/setup?k=test-token",
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                self.assertEqual(response.status, 200)
            self.assertEqual(broker.setup_calls[-1][2], "saved-token")
        finally:
            service.stop()

    def test_setup_rejects_bad_nonce(self):
        broker = FakeSetupBroker()
        service = CompanionWebService(broker, "127.0.0.1", 0, "test-token")
        service.start()
        try:
            base = f"http://127.0.0.1:{service.port}"
            body = urllib.parse.urlencode({"setup_nonce": "wrong", "server_type": "plex"}).encode("utf-8")
            request = urllib.request.Request(base + "/api/setup", data=body, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request, timeout=3)
            self.assertEqual(error.exception.code, 403)
            self.assertEqual(broker.setup_calls, [])
        finally:
            service.stop()

