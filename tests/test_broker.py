import logging
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from spool_for_plex.broker import CompanionBroker, docker_container_bind_host, setup_logging
from spool_for_plex.forwarder import NullForwarder, WebhookForwarder
from spool_for_plex.models import PlaybackState
from spool_for_plex.telegram import extract_interaction
from spool_for_plex.web import build_display_payload


class FakePlex:
    def __init__(self, sessions, external_guids=None, media_details=None, stream_data=None):
        self.sessions = sessions
        self.external_guids = external_guids or {}
        self.media_details = media_details or {}
        self.stream_data = stream_data or {}

    def get_sessions(self):
        return self.sessions

    def get_external_guids(self, rating_key):
        return self.external_guids

    def get_media_details(self, rating_key):
        return self.media_details.get(str(rating_key), {})

    def get_stream(self, stream_id):
        return self.stream_data[str(stream_id)], "application/x-subrip"


class FakeTelegram:
    def __init__(self):
        self.messages = []
        self.actions = []
        self.callbacks = []

    def send_message(self, chat_id, text, reply_markup=None, reply_to_message_id=None):
        self.messages.append((chat_id, text, reply_markup, reply_to_message_id))

    def send_chat_action(self, chat_id, action="typing"):
        self.actions.append((chat_id, action))

    def answer_callback_query(self, callback_query_id, text=None):
        self.callbacks.append((callback_query_id, text))


class FakeForwarder:
    def __init__(self):
        self.payloads = []

    def post_or_spool(self, payload):
        self.payloads.append(payload)
        return True

    def flush_spool(self, limit=20):
        return 0


class FakeFastAI:
    def __init__(self, answer="Fast spoiler-safe answer"):
        self.answer = answer
        self.prompts = []

    def complete(self, system, user):
        self.prompts.append((system, user))
        return self.answer


class FakeVisionAI:
    def __init__(self, answer="Likely Example Actor — Example Character"):
        self.answer = answer
        self.calls = []

    def complete_vision(self, system, user, image):
        self.calls.append((system, user, image))
        return self.answer


class FakeFrameCapture:
    def __init__(self, frame=b"\xff\xd8\xffexample"):
        self.frame = frame
        self.calls = []

    def capture(self, playback):
        self.calls.append(playback.rating_key)
        return self.frame


def playback():
    return PlaybackState(
        media_type="movie",
        title="Example",
        rating_key="1",
        guid="guid",
        state="playing",
        view_offset_ms=60_000,
        duration_ms=7_200_000,
        observed_at=100.0,
    )


def interaction(text="hello", update_id=1, user_id=123):
    return extract_interaction(
        {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "text": text,
                "from": {"id": user_id, "first_name": "Alex"},
                "chat": {"id": 456},
            },
        }
    )


def callback_interaction(data, update_id=1, user_id=123):
    return extract_interaction(
        {
            "update_id": update_id,
            "callback_query": {
                "id": f"callback-{update_id}",
                "data": data,
                "from": {"id": user_id, "first_name": "Alex"},
                "message": {"message_id": update_id, "chat": {"id": 456}},
            },
        }
    )


class BrokerTests(unittest.TestCase):
    def make_broker(self, tmp):
        root = Path(tmp)
        telegram = FakeTelegram()
        forwarder = FakeForwarder()
        broker = CompanionBroker(
            root / "config.json",
            root / "state.json",
            root / "outbox.jsonl",
            plex_client=FakePlex([playback()]),
            telegram_client=telegram,
            forwarder=forwarder,
        )
        broker.config["film_fact_prefetch_enabled"] = False
        return broker, telegram, forwarder

    def test_poll_forwards_only_proactive_transition_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, forwarder = self.make_broker(tmp)
            forwarded = broker.poll_plex_once()
            # media_started is detected but deliberately not forwarded in the
            # cost-efficient default configuration.
            self.assertEqual(forwarded, [])
            self.assertEqual(forwarder.payloads, [])


    def test_proactive_playback_event_includes_owner_chat_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            session = playback()
            broker.plex.sessions = [session]
            broker.poll_plex_once()
            session.state = "paused"
            forwarded = broker.poll_plex_once()
            self.assertEqual(len(forwarded), 1)
            self.assertEqual(forwarded[0]["event"], "media_paused")
            self.assertEqual(forwarded[0]["telegram_notify"], {"chat_id": 456})

    def test_user_event_contains_exact_playback_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            forwarded = broker.handle_interaction(interaction("Recap so far"))
            self.assertTrue(forwarded)
            self.assertEqual(len(forwarder.payloads), 1)
            payload = forwarder.payloads[0]
            self.assertEqual(payload["kind"], "user_interaction")
            self.assertEqual(payload["telegram_reply"]["chat_id"], 456)
            self.assertEqual(payload["playback"]["title"], "Example")
            self.assertEqual(payload["spoiler_boundary"]["max_plot_offset_ms"], 60_000)
            self.assertEqual(payload["spoiler_boundary"]["position_label"], "1:00")
            self.assertEqual(telegram.actions, [(456, "typing")])
            self.assertIn("On it", telegram.messages[-1][1])

    def test_progress_question_is_local_and_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("How much time left?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("1:59:00 left", telegram.messages[-1][1])

    def test_cast_question_is_local_and_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.media_details["1"] = {
                "roles": [{"actor": "Example Actor", "character": "Example Character"}]
            }
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(callback_interaction("who_is_that"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Example Actor — Example Character", telegram.messages[-1][1])
            self.assertIn("without visual recognition", telegram.messages[-1][1])

    def test_who_is_that_uses_visual_frame_when_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.media_details["1"] = {
                "roles": [{"actor": "Example Actor", "character": "Example Character"}]
            }
            fake_ai = FakeVisionAI()
            fake_capture = FakeFrameCapture()
            broker._fast_ai_vision = fake_ai
            broker._frame_capture = fake_capture
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(callback_interaction("who_is_that"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertEqual(telegram.messages[-1][1], "Likely Example Actor — Example Character")
            self.assertEqual(fake_capture.calls, ["1"])
            self.assertEqual(len(fake_ai.calls), 1)
            self.assertIn("Example Actor as Example Character", fake_ai.calls[0][1])

    def test_who_is_that_falls_back_to_cast_without_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.media_details["1"] = {
                "roles": [{"actor": "Example Actor", "character": "Example Character"}]
            }
            broker._fast_ai_vision = FakeVisionAI()
            broker._frame_capture = FakeFrameCapture(frame=None)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("Who is that?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Example Actor — Example Character", telegram.messages[-1][1])

    def test_recent_dialogue_is_local_and_spoiler_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = b"""1
00:00:50,000 --> 00:00:52,000
We need to leave now.

2
00:01:10,000 --> 00:01:12,000
This future line must not appear.
"""
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.plex.media_details["1"] = {
                "subtitle_streams": [
                    {"id": "99", "codec": "srt", "language": "English", "language_code": "eng", "selected": True}
                ]
            }
            broker.plex.stream_data["99"] = srt
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("What did they say?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("We need to leave now.", telegram.messages[-1][1])
            self.assertNotIn("future line", telegram.messages[-1][1])

    def test_recent_dialogue_stays_instant_even_when_fast_ai_is_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = b"""1
00:00:50,000 --> 00:00:52,000
We need to leave now.
"""
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.plex.media_details["1"] = {
                "subtitle_streams": [
                    {"id": "99", "codec": "srt", "language": "English", "language_code": "eng", "selected": True}
                ]
            }
            broker.plex.stream_data["99"] = srt
            fake_ai = FakeFastAI()
            broker._fast_ai = fake_ai
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("What did they say?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertEqual(fake_ai.prompts, [])
            self.assertIn("We need to leave now.", telegram.messages[-1][1])

    def test_fast_ai_recap_uses_spoiler_bounded_subtitles_before_cloud(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = b"""1
00:00:50,000 --> 00:00:52,000
We need to leave now.

2
00:01:10,000 --> 00:01:12,000
This future line must not appear.
"""
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.plex.media_details["1"] = {
                "roles": [{"actor": "Example Actor", "character": "Example Character"}],
                "subtitle_streams": [
                    {"id": "99", "codec": "srt", "language": "English", "language_code": "eng", "selected": True}
                ],
            }
            broker.plex.stream_data["99"] = srt
            fake_ai = FakeFastAI()
            broker._fast_ai = fake_ai
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(callback_interaction("recap"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertEqual(telegram.messages[-1][1], "Fast spoiler-safe answer")
            self.assertEqual(len(fake_ai.prompts), 1)
            prompt = fake_ai.prompts[0][1]
            self.assertIn("We need to leave now.", prompt)
            self.assertNotIn("future line", prompt)

    def test_local_fast_ai_provider_does_not_require_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.config["fast_ai_enabled"] = True
            broker.config["fast_ai_base_url"] = "http://127.0.0.1:11434/v1"
            broker.config["fast_ai_model"] = "llama3.2:3b"
            with mock.patch("spool_for_plex.broker.load_secret", return_value=None):
                client = broker._get_fast_ai()
            self.assertIsNotNone(client)
            self.assertEqual(client.model, "llama3.2:3b")

    def test_docker_host_fast_ai_provider_does_not_require_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.config["fast_ai_enabled"] = True
            broker.config["fast_ai_base_url"] = "http://host.docker.internal:11434/v1"
            broker.config["fast_ai_model"] = "llama3.2:3b"
            with mock.patch("spool_for_plex.broker.load_secret", return_value=None):
                self.assertIsNotNone(broker._get_fast_ai())

    def test_remote_fast_ai_provider_requires_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.config["fast_ai_enabled"] = True
            broker.config["fast_ai_base_url"] = "https://api.openai.com/v1"
            broker.config["fast_ai_model"] = "gpt-4.1-mini"
            with mock.patch("spool_for_plex.broker.load_secret", return_value=None):
                self.assertIsNone(broker._get_fast_ai())

    def test_film_fact_lookup_uses_enriched_playback_guids_when_details_lack_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.poll_plex_once()
            playback = broker.current_playback()
            playback.external_guids = {"imdb": "imdb://tt0133093"}
            with mock.patch("spool_for_plex.broker.fetch_film_facts", return_value={}) as fetch:
                self.assertEqual(broker._load_film_facts(playback, {}), {})
            self.assertEqual(fetch.call_args.args[0], "tt0133093")

    def test_film_fact_prefetch_populates_cache_in_background(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.config["film_fact_prefetch_enabled"] = True
            broker.plex.media_details["1"] = {
                "external_guids": {"imdb": "imdb://tt0133093"},
            }
            facts = {"release_dates": ["1999-03-31T00:00:00Z"]}
            with mock.patch("spool_for_plex.broker.fetch_film_facts", return_value=facts) as fetch:
                broker.poll_plex_once()
                deadline = time.time() + 2
                while time.time() < deadline and broker.current_film_facts(broker.current_playback(), broker.current_media_details()) is None:
                    time.sleep(0.01)
                self.assertEqual(broker.current_film_facts(broker.current_playback(), broker.current_media_details()), facts)
            self.assertEqual(fetch.call_count, 1)

    def test_display_payload_uses_cached_facts_without_blocking_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.plex.media_details["1"] = {
                "year": 1999,
                "external_guids": {"imdb": "imdb://tt0133093"},
            }
            broker.poll_plex_once()
            with mock.patch("spool_for_plex.broker.fetch_film_facts", side_effect=AssertionError("should not fetch")) as fetch:
                payload = build_display_payload(broker)
            self.assertEqual(fetch.call_count, 0)
            self.assertFalse(any(card["eyebrow"] == "Trusted fact" for card in payload["display"]["engagement_cards"]))

            facts = {"release_dates": ["1999-03-31T00:00:00Z"]}
            with mock.patch("spool_for_plex.broker.fetch_film_facts", return_value=facts):
                broker._load_film_facts(broker.current_playback(), broker.current_media_details())
            payload = build_display_payload(broker)
            eyebrows = [card["eyebrow"] for card in payload["display"]["engagement_cards"]]
            self.assertIn("Trusted fact", eyebrows)
            self.assertNotIn("Release", eyebrows)

    def test_box_office_question_uses_fast_wikidata_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.plex.media_details["1"] = {
                "year": 1999,
                "external_guids": {"imdb": "imdb://tt0133093"},
            }
            facts = {
                "release_dates": ["1999-03-31T00:00:00Z"],
                "box_office_grosses": [{"amount": 53_478_579.0, "unit_id": "Q4917", "unit_label": "United States dollar"}],
            }
            broker.poll_plex_once()
            with mock.patch("spool_for_plex.broker.fetch_film_facts", return_value=facts):
                forwarded = broker.handle_interaction(interaction("When was it released and how much did it make at the box office?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            answer = telegram.messages[-1][1]
            self.assertIn("First known release", answer)
            self.assertIn("$53.5 million", answer)
            self.assertIn("Wikidata", answer)

    def test_box_office_cloud_ack_is_relevant_when_fast_lookup_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("How much money did it make at the box office?"))
            self.assertTrue(forwarded)
            self.assertEqual(len(forwarder.payloads), 1)
            self.assertIn("trusted box-office sources", telegram.messages[-1][1])
            self.assertNotIn("exact playback position", telegram.messages[-1][1])

    def test_release_question_is_local_from_plex_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.plex.media_details["1"] = {"year": 1999, "originally_available_at": "1999-03-31"}
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("When was it released?"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Release date: 1999-03-31", telegram.messages[-1][1])

    def test_watching_command_is_local_and_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.poll_plex_once()
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            forwarded = broker.handle_interaction(interaction("/watching"))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Example", telegram.messages[-1][1])

    def test_voice_note_gets_local_unsupported_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            item = interaction("", user_id=123)
            item.voice_file_id = "voice-file"
            forwarded = broker.handle_interaction(item)
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Voice notes are not supported yet", telegram.messages[-1][1])

    def test_telegram_offset_is_persisted_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker._telegram_offset = 456
            broker._write_state(None)
            restarted, _, _ = self.make_broker(tmp)
            self.assertEqual(restarted._telegram_offset, 456)

    def test_simple_watching_question_is_local_and_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            broker.poll_plex_once()
            forwarded = broker.handle_interaction(interaction("What am I watching?", user_id=123))
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("Example", telegram.messages[-1][1])

    def test_near_end_dedup_is_persisted_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.detector._near_end_sent_for.add("rating-1")
            broker._write_state(None)
            restarted, _, _ = self.make_broker(tmp)
            self.assertIn("rating-1", restarted.detector._near_end_sent_for)

    def test_unsupported_media_gets_local_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, telegram, forwarder = self.make_broker(tmp)
            broker.config["telegram_owner_user_id"] = 123
            broker.config["telegram_owner_chat_id"] = 456
            broker.access.config = broker.config
            item = interaction("", user_id=123)
            item.unsupported_kind = "media_or_empty_message"
            forwarded = broker.handle_interaction(item)
            self.assertFalse(forwarded)
            self.assertEqual(forwarder.payloads, [])
            self.assertIn("only use text questions", telegram.messages[-1][1])

    def test_missing_telegram_token_degrades_to_plex_only_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}, clear=False), mock.patch(
                "spool_for_plex.broker.load_secret", return_value=None
            ):
                broker = CompanionBroker(
                    root / "config.json",
                    root / "state.json",
                    root / "outbox.jsonl",
                    plex_client=FakePlex(None),
                    telegram_client=None,
                    forwarder=FakeForwarder(),
                )
            self.assertTrue(broker.telegram_missing)
            self.assertIsNone(broker.telegram)

    def test_episode_display_details_fall_back_to_show_cast(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = PlaybackState(
                media_type="episode",
                title="Episode title",
                rating_key="episode-1",
                guid="guid",
                state="playing",
                view_offset_ms=60_000,
                duration_ms=2_400_000,
                observed_at=100.0,
                show_title="Show title",
                grandparent_rating_key="show-1",
            )
            plex = FakePlex(
                [state],
                media_details={
                    "episode-1": {"roles": []},
                    "show-1": {"roles": [{"actor": "Show Actor", "character": "Show Character"}]},
                },
            )
            broker = CompanionBroker(
                root / "config.json",
                root / "state.json",
                root / "outbox.jsonl",
                plex_client=plex,
                telegram_client=FakeTelegram(),
                forwarder=FakeForwarder(),
            )
            broker.poll_plex_once()
            details = broker.current_media_details()
            self.assertEqual(details["show_roles"][0]["actor"], "Show Actor")

    def test_web_director_action_answers_fast_without_cloud(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, forwarder = self.make_broker(tmp)
            broker.plex.media_details["1"] = {"directors": ["Example Director"]}
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            result = broker.handle_web_action("director", {})
            self.assertTrue(result["ok"])
            self.assertEqual(result["answer_kind"], "fast")
            self.assertEqual(result["answer"], "Director: Example Director")
            repeat = broker.handle_web_action("director", {})
            self.assertTrue(repeat["ok"])
            self.assertEqual(repeat["answer"], "Director: Example Director")
            self.assertEqual(forwarder.payloads, [])

    def test_web_typed_progress_question_answers_fast_without_cloud(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            result = broker.handle_web_action("question", {"question": "How much time left?"})
            self.assertTrue(result["ok"])
            self.assertEqual(result["answer_kind"], "fast")
            self.assertIn("1:59:00 left", result["answer"])
            self.assertEqual(forwarder.payloads, [])

    def test_web_bookmark_is_local_deduplicated_and_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            result = broker.handle_web_action("bookmark")
            self.assertTrue(result["ok"])
            self.assertEqual(result["bookmark"]["time_label"], "1:00")
            duplicate = broker.handle_web_action("bookmark")
            self.assertFalse(duplicate["ok"])
            restarted, _, _ = self.make_broker(tmp)
            self.assertEqual(restarted.current_bookmarks()[0]["time_label"], "1:00")

    def test_web_companion_recap_has_offline_fallback_before_cloud(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, forwarder = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            unpaired = broker.handle_web_action("recap", {})
            self.assertTrue(unpaired["ok"])
            self.assertEqual(unpaired["answer_kind"], "fast")
            self.assertIn("offline recap/explain context is unavailable", unpaired["answer"])
            self.assertEqual(forwarder.payloads, [])

    def test_reaction_bookmark_can_update_a_marked_moment_and_persist(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            first = broker.handle_web_action("bookmark", {})
            self.assertTrue(first["ok"])
            reacted = broker.handle_web_action("bookmark", {"reaction": "great"})
            self.assertTrue(reacted["ok"])
            self.assertEqual(reacted["bookmark"]["reaction_label"], "Great scene")
            duplicate = broker.handle_web_action("bookmark", {"reaction": "great"})
            self.assertFalse(duplicate["ok"])
            restarted, _, _ = self.make_broker(tmp)
            self.assertEqual(restarted.current_bookmarks()[0]["reaction"], "great")

    def test_watch_journal_records_transitions_even_when_not_forwarded(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = self.make_broker(tmp)
            broker.poll_plex_once()
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            journal = broker.current_watch_journal()
            self.assertEqual(journal[0]["event"], "media_paused")
            self.assertEqual(journal[0]["title"], "Example")
            restarted, _, _ = self.make_broker(tmp)
            self.assertEqual(restarted.current_watch_journal()[0]["event"], "media_paused")

    def test_external_guids_are_enriched_and_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = playback()
            plex = FakePlex([state], {"imdb": "imdb://tt0104431"})
            broker = CompanionBroker(
                root / "config.json",
                root / "state.json",
                root / "outbox.jsonl",
                plex_client=plex,
                telegram_client=FakeTelegram(),
                forwarder=FakeForwarder(),
            )
            broker.poll_plex_once()
            self.assertEqual(state.external_guids["imdb"], "imdb://tt0104431")
            self.assertIn("1", broker._external_guid_cache)



    def test_setup_logging_does_not_chmod_device_files(self):
        from unittest import mock

        real_chmod = Path.chmod

        def rejecting_chmod(self, mode):
            if self == Path("/dev/null"):
                raise AssertionError("must not chmod device files")
            return real_chmod(self, mode)

        with mock.patch.object(Path, "chmod", rejecting_chmod), mock.patch("logging.basicConfig"):
            setup_logging(Path("/dev/null"))


if __name__ == "__main__":
    unittest.main()


class SensitiveContentTests(unittest.TestCase):
    def test_sensitive_content_answer_is_broad_and_attributed(self):
        class FakeDTDD:
            def search_items(self, title):
                return [{"id": 7, "name": title, "releaseYear": 2024}]

            def get_item(self, item_id):
                return {
                    "topicItemStats": [
                        {"topicId": 1, "topicName": "jump scares", "yesSum": 8, "noSum": 1},
                        {"topicId": 2, "topicName": "animal harm", "yesSum": 5, "noSum": 1},
                    ]
                }

        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.plex.sessions[0].year = 2024
            broker.poll_plex_once()
            broker._dtdd_client = FakeDTDD()
            answer = broker._sensitive_content_answer(broker.current_playback())
            self.assertIn("jump scares", answer)
            self.assertIn("animal harm", answer)
            self.assertIn("Powered by DoesTheDogDie.com", answer)

    def test_sensitive_content_without_key_explains_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.poll_plex_once()
            with mock.patch.dict(os.environ, {}, clear=True):
                answer = broker._sensitive_content_answer(broker.current_playback())
            self.assertIn("DoesTheDogDie API key", answer)


class CostGuardTests(unittest.TestCase):
    def test_instant_metadata_action_does_not_call_configured_ai(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.plex.media_details = {"1": {"directors": ["Example Director"]}}
            fake_ai = FakeFastAI()
            broker._fast_ai = fake_ai
            broker.poll_plex_once()
            answer = broker._answer_fast_interaction(callback_interaction("director"))
            self.assertEqual(answer, "Director: Example Director")
            self.assertEqual(fake_ai.prompts, [])


class DockerWebUrlTests(unittest.TestCase):
    def test_docker_web_url_file_uses_host_replacement_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.config["web_access_token"] = "test-token"
            with mock.patch.dict(os.environ, {"SPOOL_IN_DOCKER": "1"}):
                broker._write_web_url_file()
            text = (Path(tmp) / "WEB_URL.txt").read_text(encoding="utf-8")
            self.assertIn("replace 127.0.0.1", text)
            self.assertNotIn("172.", text)


    def test_playing_subtitle_cutoff_leaves_polling_margin(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            session = playback()
            session.view_offset_ms = 60_000
            session.observed_at = time.time()
            session.state = "playing"
            broker.plex.sessions = [session]
            broker.poll_plex_once()
            current = broker.current_playback()
            safe = broker._spoiler_safe_offset_ms(current, current.observed_at)
            self.assertEqual(safe, 55_000)
            current.state = "paused"
            self.assertEqual(broker._spoiler_safe_offset_ms(current, current.observed_at), 60_000)


    def test_jellyfin_subtitles_prefer_active_media_source_and_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            current = playback()
            current.media_source_id = "source-2"
            current.subtitle_stream_index = 8
            details = {
                "subtitle_streams": [
                    {"id": "item:source-1:7", "media_source_id": "source-1", "stream_index": 7, "codec": "srt", "selected": True, "language": "English"},
                    {"id": "item:source-2:8", "media_source_id": "source-2", "stream_index": 8, "codec": "srt", "selected": False, "language": "English"},
                ]
            }
            ranked = broker._subtitle_candidates(details, current)
            self.assertEqual([row["id"] for row in ranked], ["item:source-2:8"])


    def test_web_deep_question_is_not_saved_when_no_forwarder_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.forwarder = NullForwarder()
            broker.access.config["telegram_owner_user_id"] = 123
            broker.access.config["telegram_owner_chat_id"] = 456
            broker.poll_plex_once()
            result = broker.handle_web_action("question", {"question": "Why did that happen?"})
            self.assertFalse(result["ok"])
            self.assertIn("automation webhook", result["message"])


    def test_web_host_override_is_runtime_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.web_host_override = "172.18.0.2"
            broker.stop_event.set()

            class FakeWebService:
                port = 8787
                setup_nonce = "nonce"

                def start(self):
                    pass

                def stop(self):
                    pass

            with mock.patch("spool_for_plex.broker.CompanionWebService", return_value=FakeWebService()) as service_class:
                broker.run()
            self.assertEqual(service_class.call_args.args[1], "172.18.0.2")
            self.assertEqual(broker.config.get("web_host"), "127.0.0.1")

    def test_web_url_file_follows_runtime_host_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker.config["web_access_token"] = "private-token"
            broker.config["web_host"] = "0.0.0.0"
            broker.web_host_override = "127.0.0.1"
            broker._write_web_url_file()
            text = (Path(tmp) / "WEB_URL.txt").read_text(encoding="utf-8")
            self.assertIn("http://127.0.0.1:8787/?k=private-token", text)
            self.assertNotIn("http://192.", text)

    def test_docker_container_bind_host_prefers_non_loopback_ipv4(self):
        infos = [(None, None, None, None, ("172.18.0.2", 0)), (None, None, None, None, ("127.0.0.1", 0))]
        with mock.patch("socket.getaddrinfo", return_value=infos):
            self.assertEqual(docker_container_bind_host(), "172.18.0.2")

    def test_docker_container_bind_host_falls_back_to_loopback(self):
        with mock.patch("socket.getaddrinfo", side_effect=OSError("no address")):
            self.assertEqual(docker_container_bind_host(), "127.0.0.1")



class FilePermissionTests(unittest.TestCase):
    def test_state_and_spool_files_are_private(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            broker, _, _ = BrokerTests().make_broker(tmp)
            broker._write_state(None)
            self.assertEqual(os.stat(Path(tmp) / "state.json").st_mode & 0o777, 0o600)

            forwarder = WebhookForwarder("http://127.0.0.1:9/webhook", Path(tmp) / "outbox.jsonl")
            forwarder.spool({"kind": "test"})
            self.assertEqual(os.stat(Path(tmp) / "outbox.jsonl").st_mode & 0o777, 0o600)

    def test_existing_shared_output_directories_keep_their_permissions(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            shared.mkdir()
            shared.chmod(0o755)
            broker = CompanionBroker(Path(tmp) / "config.json", shared / "state.json", shared / "outbox.jsonl")
            broker._write_state(None)
            forwarder = WebhookForwarder("http://127.0.0.1:9/webhook", shared / "outbox.jsonl")
            forwarder.spool({"kind": "test"})
            self.assertEqual(os.stat(shared).st_mode & 0o777, 0o755)
            self.assertEqual(os.stat(shared / "state.json").st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(shared / "outbox.jsonl").st_mode & 0o777, 0o600)


    def test_setup_logging_does_not_chmod_device_files(self):
        from unittest import mock

        real_chmod = Path.chmod

        def rejecting_chmod(self, mode):
            if self == Path("/dev/null"):
                raise AssertionError("must not chmod device files")
            return real_chmod(self, mode)

        with mock.patch.object(Path, "chmod", rejecting_chmod), mock.patch("logging.basicConfig"):
            setup_logging(Path("/dev/null"))


    def test_unwritable_log_permissions_fall_back_to_console(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "spool.log"
            log_path.write_text("", encoding="utf-8")
            real_chmod = Path.chmod

            def rejecting_chmod(self, mode):
                if self == log_path:
                    raise OSError("not owner")
                return real_chmod(self, mode)

            with mock.patch.object(Path, "chmod", rejecting_chmod), mock.patch("logging.basicConfig") as basic:
                setup_logging(log_path)
            handlers = basic.call_args.kwargs["handlers"]
            self.assertEqual(len(handlers), 1)
            self.assertIsInstance(handlers[0], logging.StreamHandler)
            self.assertNotIsInstance(handlers[0], logging.FileHandler)

class SpoolieFeatureTests(unittest.TestCase):
    def make_broker(self, tmp, details=None, stream_data=None):
        root = Path(tmp)
        broker = CompanionBroker(
            root / "config.json",
            root / "state.json",
            root / "outbox.jsonl",
            plex_client=FakePlex([playback()], media_details={"1": details or {}}, stream_data=stream_data or {}),
            telegram_client=FakeTelegram(),
            forwarder=FakeForwarder(),
        )
        broker.config["film_fact_prefetch_enabled"] = False
        return broker

    def test_catch_up_uses_local_subtitles_without_ai(self):
        details = {"subtitle_streams": [{"id": "99", "codec": "srt", "language": "English", "selected": True}]}
        stream_data = {
            "99": b"1\n00:00:45,000 --> 00:00:47,000\nThe harbor light changed.\n\n2\n00:00:50,000 --> 00:00:52,000\nThen the keeper arrived.\n"
        }
        with tempfile.TemporaryDirectory() as tmp:
            broker = self.make_broker(tmp, details, stream_data)
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            result = broker.handle_web_action("catch_up", {})
            self.assertTrue(result["ok"])
            self.assertIn("harbor light changed", result["answer"])
            self.assertIn("strictly using only subtitles through", result["answer"])

    def test_actor_lookup_uses_own_library_results(self):
        details = {"roles": [{"actor": "Example Actor", "character": "Lead", "person_id": "p1"}]}

        class ActorPlex(FakePlex):
            def actor_library_items(self, actor, person_id=None, limit=8):
                self.actor_lookup = (actor, person_id)
                return [
                    {"rating_key": "2", "title": "Other Movie", "year": 2020, "media_type": "movie"},
                    {"rating_key": "1", "title": "Example", "year": 2024, "media_type": "movie"},
                ]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            broker = CompanionBroker(
                root / "config.json",
                root / "state.json",
                root / "outbox.jsonl",
                plex_client=ActorPlex([playback()], media_details={"1": details}),
                telegram_client=FakeTelegram(),
                forwarder=FakeForwarder(),
            )
            broker.config["film_fact_prefetch_enabled"] = False
            broker.plex.sessions[0].state = "paused"
            broker.poll_plex_once()
            result = broker.handle_web_action("actor_lookup", {"actor": "Example Actor"})
            self.assertTrue(result["ok"])
            self.assertEqual(broker.plex.actor_lookup, ("Example Actor", "p1"))
            self.assertIn("Other Movie (2020)", result["answer"])
            self.assertNotIn("Example (2024)", result["answer"])
