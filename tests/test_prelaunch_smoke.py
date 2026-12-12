import io
import json
import tempfile
import unittest
import unittest.mock
import threading
from contextlib import redirect_stdout
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import tools.prelaunch_smoke as smoke
from spool_for_plex.models import PlaybackState


def playback_state():
    return PlaybackState(
        media_type="movie",
        title="Example Movie",
        rating_key="item-1",
        guid="guid",
        state="playing",
        view_offset_ms=600_000,
        duration_ms=3_600_000,
        observed_at=100.0,
        year=2024,
        player_title="Living Room TV",
        art="/library/metadata/item-1/art/1",
        thumb="/library/metadata/item-1/thumb/1",
        external_guids={"imdb": "imdb://tt1234567"},
    )


class HealthyClient:
    def get_server_identity(self):
        return {"version": "1.0"}

    def get_sessions(self):
        return [playback_state()]

    def get_media_details(self, rating_key):
        return {
            "art": "/library/metadata/item-1/art/1",
            "external_guids": {"imdb": "imdb://tt1234567"},
            "subtitle_streams": [{"codec": "srt"}],
        }

    def get_art(self, path):
        return b"image", "image/jpeg"


class PlexSmokeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send(self, body, content_type="application/xml"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("X-Plex-Token") != "integration-token":
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/identity":
            self._send(b"<MediaContainer machineIdentifier=\"machine-1\" version=\"1.41.0\"/>")
        elif self.path == "/status/sessions":
            self._send(b"""<MediaContainer><Video ratingKey='item-1' type='movie' title='Integration Movie' year='2024' viewOffset='600000' duration='3600000' art='/library/metadata/item-1/art/1' thumb='/library/metadata/item-1/thumb/1'><Player state='playing' title='Living Room TV'/></Video></MediaContainer>""")
        elif self.path == "/library/metadata/item-1":
            self._send(b"""<MediaContainer><Video ratingKey='item-1' art='/library/metadata/item-1/art/1' thumb='/library/metadata/item-1/thumb/1'><Guid id='imdb://tt1234567'/><Media><Part><Stream id='9' streamType='3' codec='srt'/></Part></Media></Video></MediaContainer>""")
        elif self.path == "/library/metadata/item-1/art/1":
            self._send(b"fake-jpeg", "image/jpeg")
        else:
            self.send_response(404)
            self.end_headers()


class PrelaunchSmokeTests(unittest.TestCase):
    def test_live_playback_smoke_passes(self):
        result = smoke.run_smoke(HealthyClient(), "plex")
        self.assertTrue(result["ok"])
        statuses = {row["name"]: row["status"] for row in result["checks"]}
        self.assertEqual(statuses["connect and authenticate"], "pass")
        self.assertEqual(statuses["active playback"], "pass")
        self.assertEqual(statuses["metadata lookup"], "pass")
        self.assertEqual(statuses["artwork fetch"], "pass")
        self.assertEqual(result["playback"]["title"], "Example Movie (2024)")

    def test_idle_server_fails_unless_allowed(self):
        class IdleClient(HealthyClient):
            def get_sessions(self):
                return []

        result = smoke.run_smoke(IdleClient(), "jellyfin")
        self.assertFalse(result["ok"])
        allowed = smoke.run_smoke(IdleClient(), "jellyfin", allow_idle=True)
        self.assertTrue(allowed["ok"])
        self.assertEqual(
            [row for row in allowed["checks"] if row["name"] == "active playback"][0]["status"],
            "warn",
        )

    def test_connection_error_is_redacted_to_safe_single_line(self):
        class FailingClient:
            def get_server_identity(self):
                return {"version": "1.0"}

            def get_sessions(self):
                raise RuntimeError("token\nsecret-like-detail")

        result = smoke.run_smoke(FailingClient(), "plex")
        self.assertFalse(result["ok"])
        detail = [row for row in result["checks"] if row["name"] == "connect and authenticate"][0]["detail"]
        self.assertNotIn("\n", detail)
        self.assertIn("media server request failed", detail)


    def test_cli_passes_against_live_plex_compatible_http_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), PlexSmokeHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stdout = io.StringIO()
        try:
            with redirect_stdout(stdout), unittest.mock.patch.dict("os.environ", {"SPOOL_MEDIA_TOKEN": "integration-token"}):
                code = smoke.main(["--server-type", "plex", "--server-url", f"http://127.0.0.1:{server.server_port}", "--json"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
        self.assertEqual(code, 0, stdout.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"])
        self.assertNotIn("integration-token", stdout.getvalue())

    def test_unrelated_server_response_fails_identity_even_when_idle_allowed(self):
        class WrongServerClient:
            def get_server_identity(self):
                return {"version": ""}

            def get_sessions(self):
                return []

        result = smoke.run_smoke(WrongServerClient(), "plex", allow_idle=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["checks"][0]["name"], "server identity")
        self.assertEqual(result["checks"][0]["status"], "fail")


    def test_config_token_wins_over_environment_like_the_app(self):
        import argparse

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps({"media_server_type": "plex", "media_server_url": "http://127.0.0.1:32400", "media_server_token": "saved-token"}), encoding="utf-8")
            args = argparse.Namespace(server_type=None, server_url=None, config=str(config))
            with unittest.mock.patch.dict("os.environ", {"SPOOL_MEDIA_TOKEN": "env-token"}):
                _server_type, _server_url, token, _warnings = smoke.resolve_settings(args)
            self.assertEqual(token, "saved-token")

    def test_saved_config_token_is_not_sent_to_an_overridden_server(self):
        import argparse

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps({"media_server_type": "plex", "media_server_url": "http://127.0.0.1:32400", "media_server_token": "saved-token"}), encoding="utf-8")
            args = argparse.Namespace(server_type=None, server_url="http://192.168.1.50:32400", config=str(config))
            with unittest.mock.patch.dict("os.environ", {"SPOOL_MEDIA_TOKEN": "env-token"}):
                _server_type, server_url, token, _warnings = smoke.resolve_settings(args)
            self.assertEqual(server_url, "http://192.168.1.50:32400")
            self.assertEqual(token, "env-token")

    def test_overridden_server_does_not_use_discovered_local_admin_token(self):
        import argparse

        args = argparse.Namespace(server_type=None, server_url="http://192.168.1.50:32400", config=None)
        with unittest.mock.patch.dict("os.environ", {}, clear=True), unittest.mock.patch("spool_for_plex.media.discover_plex_token", return_value="local-admin-token"):
            with self.assertRaises(smoke.SmokeConfigurationError) as caught:
                smoke.resolve_settings(args)
        self.assertIn("no media-server token", str(caught.exception))

    def test_explicit_default_plex_target_may_use_local_admin_discovery(self):
        import argparse

        args = argparse.Namespace(server_type="plex", server_url="http://127.0.0.1:32400", config=None)
        with unittest.mock.patch.dict("os.environ", {}, clear=True), unittest.mock.patch("spool_for_plex.media.discover_plex_token", return_value="local-admin-token"):
            server_type, server_url, token, _warnings = smoke.resolve_settings(args)
        self.assertEqual(server_type, "plex")
        self.assertEqual(server_url, "http://127.0.0.1:32400")
        self.assertEqual(token, "local-admin-token")

    def test_valid_cli_target_ignores_invalid_unused_saved_settings(self):
        import argparse

        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text(json.dumps({"media_server_type": "not-a-server", "media_server_url": "not a url", "media_server_token": "saved-token"}), encoding="utf-8")
            args = argparse.Namespace(server_type="plex", server_url="http://192.168.1.50:32400", config=str(config))
            with unittest.mock.patch.dict("os.environ", {"SPOOL_MEDIA_TOKEN": "env-token"}, clear=True):
                server_type, server_url, token, _warnings = smoke.resolve_settings(args)
            self.assertEqual(server_type, "plex")
            self.assertEqual(server_url, "http://192.168.1.50:32400")
            self.assertEqual(token, "env-token")


    def test_config_loader_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("not json", encoding="utf-8")
            with self.assertRaises(smoke.SmokeConfigurationError):
                smoke.load_config(path)

    def test_json_failure_output_contains_no_secret_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config.json"
            config.write_text('{"media_server_type": "plex"}', encoding="utf-8")
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = smoke.main(["--config", str(config), "--json"])
            self.assertEqual(code, 1)
            payload = json.loads(stdout.getvalue())
            self.assertFalse(payload["ok"])
            self.assertIn("no media-server token", payload["checks"][0]["detail"])


if __name__ == "__main__":
    unittest.main()
