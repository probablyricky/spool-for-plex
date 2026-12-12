"""Local Spoolie broker.

Runs on the home media server. It keeps playback telemetry local, pairs one private
Telegram user, optionally forwards high-value events/questions to a user-owned
automation webhook, and never exposes secrets in logs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import logging
import signal
import socket
import stat
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Optional

from .config import AccessController, ensure_private_dir, load_config, save_config, write_private_text
from .doesthedogdie import DoesTheDogDieClient, DTDDError, choose_best_item, summarize_topic_stats
from .fastai import (
    FastAIError,
    OpenAICompatibleClient,
    build_fast_answer_prompt,
    build_who_is_that_prompt,
    transcript_excerpt,
)
from .frames import PlexFrameCapture, default_frame_helper_path
from .forwarder import NullForwarder, WebhookForwarder
from .fastpath import (
    bookmarks_answer,
    cast_answer,
    classify_fast_intent,
    director_answer,
    facts_answer,
    no_spoilers_answer,
    progress_answer,
    recent_dialogue_answer,
    year_answer,
    requested_fact_topics,
)
from .keychain import load_secret
from .models import PlaybackState, build_spoiler_boundary, format_offset, parse_int
from .media import client_from_config, create_media_client, media_token_from_environment, private_or_local_hostname
from .plex import PlexClient, PlexError, choose_primary_session
from .subtitles import cues_through, parse_subtitles, recent_dialogue_lines
from .telegram import (
    TelegramClient,
    TelegramError,
    TelegramInteraction,
    companion_keyboard,
    extract_interaction,
)
from .transitions import PlaybackTransitionDetector
from .web import CompanionWebService
from .wikidata import fetch_film_facts, film_facts_answer, imdb_id_from_guids

AUTOMATION_WEBHOOK_KEYCHAIN_SERVICE = "SpoolForPlexAutomation"
AUTOMATION_WEBHOOK_KEYCHAIN_ACCOUNT = "webhook-url"
TELEGRAM_KEYCHAIN_SERVICE = "SpoolForPlexTelegram"
TELEGRAM_KEYCHAIN_ACCOUNT = "bot-token"
FAST_AI_KEYCHAIN_SERVICE = "SpoolForPlexFastAI"
FAST_AI_KEYCHAIN_ACCOUNT = "api-key"



DEFAULT_FORWARDED_PLAYBACK_EVENTS = ["media_paused", "near_end", "media_finished"]

BOOKMARK_REACTIONS = {
    "great": "Great scene",
    "funny": "Funny",
    "confusing": "Confusing",
    "question": "Question",
}

WEB_COMPANION_ACTIONS = {
    "recap": ("recap", "Recap so far"),
    "explain": ("explain_scene", "Explain this scene"),
    "who": ("who_is_that", "Who is that?"),
    "dialogue": ("dialogue", "What did they say?"),
    "catch_up": ("catch_up", "Catch up"),
    "director": ("director", "Who directed it?"),
    "year": ("year", "What year is it?"),
    "time_left": ("time_left", "How much time left?"),
    "filming": ("filming_locations", "Where was it filmed?"),
    "sensitive": ("sensitive_content", "Sensitive content check"),
}


def setup_logging(log_path: Path, verbose: bool = False) -> None:
    ensure_private_dir(log_path.parent)
    if not log_path.exists():
        log_path.touch()
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    file_usable = True
    if log_path.is_file():
        try:
            log_path.chmod(0o600)
        except OSError as exc:
            try:
                mode = stat.S_IMODE(log_path.stat().st_mode)
            except OSError:
                mode = 0o777
            if mode & 0o077:
                print(f"warning: log file permissions cannot be tightened; logging to console only: {exc}", file=sys.stderr)
                file_usable = False
    if file_usable:
        try:
            handlers.insert(0, logging.FileHandler(log_path, encoding="utf-8"))
        except OSError as exc:
            print(f"warning: log file cannot be opened; logging to console only: {exc}", file=sys.stderr)
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


class CompanionBroker:
    def __init__(
        self,
        config_path: Path,
        state_path: Path,
        spool_path: Path,
        plex_client: Optional[PlexClient] = None,
        telegram_client: Optional[TelegramClient] = None,
        forwarder: Optional[object] = None,
    ):
        self.config_path = config_path
        self.config = load_config(config_path)
        self.config.setdefault("forwarded_playback_events", DEFAULT_FORWARDED_PLAYBACK_EVENTS)
        save_config(config_path, self.config)
        pairing_path = config_path.parent / "PAIRING_CODE.txt"
        if self.config.get("telegram_owner_user_id") is None and self.config.get("telegram_pairing_code"):
            write_private_text(pairing_path, str(self.config["telegram_pairing_code"]) + "\n")
        elif pairing_path.exists():
            pairing_path.unlink()

        self.state_path = state_path
        self.access = AccessController(config_path, self.config)
        self.stop_event = threading.Event()
        self._playback_lock = threading.Lock()
        self._latest_playback: Optional[PlaybackState] = None
        self._latest_media_details: dict[str, Any] = {}
        persisted_state = self._load_persistent_state()
        self._telegram_offset = self._persisted_telegram_offset(persisted_state)
        persisted_bookmarks = persisted_state.get("bookmarks", [])
        self._bookmarks: list[dict[str, Any]] = list(persisted_bookmarks) if isinstance(persisted_bookmarks, list) else []
        persisted_journal = persisted_state.get("watch_journal", [])
        self._watch_journal: list[dict[str, Any]] = list(persisted_journal) if isinstance(persisted_journal, list) else []
        self._last_spool_flush = 0.0
        self._telegram_thread: Optional[threading.Thread] = None
        self._next_telegram_retry = 0.0
        self._external_guid_cache: dict[str, tuple[float, dict[str, str]]] = {}
        self._media_details_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._subtitle_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._film_fact_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._film_fact_cache_lock = threading.Lock()
        self._film_fact_inflight: set[str] = set()
        self._fast_ai: Optional[OpenAICompatibleClient] = None
        self._fast_ai_vision: Optional[OpenAICompatibleClient] = None
        self._fast_ai_lock = threading.Lock()
        self._fast_ai_recent: dict[str, float] = {}
        self._vision_ai_recent: dict[str, float] = {}
        self._dtdd_answer_cache: dict[str, tuple[float, str]] = {}
        self._state_write_lock = threading.Lock()
        self._frame_capture: Optional[PlexFrameCapture] = None
        self._dtdd_client: Optional[DoesTheDogDieClient] = None
        self._recent_web_actions: dict[str, float] = {}
        self.web_service: Optional[CompanionWebService] = None
        self.web_host_override: Optional[str] = None

        if plex_client is None:
            plex_client = client_from_config(self.config)
        self.plex = plex_client
        self.media = plex_client

        self.telegram_missing = False
        if telegram_client is None:
            telegram_token = load_secret(
                "TELEGRAM_BOT_TOKEN",
                TELEGRAM_KEYCHAIN_SERVICE,
                TELEGRAM_KEYCHAIN_ACCOUNT,
            )
            if telegram_token:
                telegram_client = TelegramClient(telegram_token)
            else:
                self.telegram_missing = True
        self.telegram = telegram_client

        if forwarder is None:
            webhook_url = load_secret(
                "SPOOL_AUTOMATION_WEBHOOK_URL",
                AUTOMATION_WEBHOOK_KEYCHAIN_SERVICE,
                AUTOMATION_WEBHOOK_KEYCHAIN_ACCOUNT,
            )
            if webhook_url:
                try:
                    forwarder = WebhookForwarder(webhook_url, spool_path)
                except ValueError as exc:
                    logging.getLogger("spool_for_plex.broker").warning("Ignoring invalid automation webhook: %s", exc)
                    forwarder = NullForwarder()
            else:
                forwarder = NullForwarder()
        self.forwarder = forwarder

        self.detector = PlaybackTransitionDetector(
            seek_threshold_ms=int(self.config.get("seek_threshold_ms", 45_000)),
            near_end_percent=float(self.config.get("near_end_percent", 92.0)),
            near_end_remaining_ms=int(self.config.get("near_end_remaining_ms", 600_000)),
        )
        self.detector._near_end_sent_for.update(
            str(key) for key in persisted_state.get("near_end_sent_for", [])
        )
        self.log = logging.getLogger("spool_for_plex.broker")

    def setup_required(self) -> bool:
        return not bool(self.config.get("setup_completed"))

    def configure_media_server(
        self,
        server_type: str,
        server_url: str,
        token: str,
        allow_lan_access: bool = False,
        doesthedogdie_api_key: str = "",
        ai_base_url: str = "",
        ai_model: str = "",
        ai_api_key: str = "",
    ) -> dict[str, Any]:
        """Validate and persist first-run media-server settings."""
        token = str(token or "").strip() or str(media_token_from_environment(server_type) or "")
        client = create_media_client(server_type, server_url, token)
        if client.__class__.__name__ == "UnavailableMediaClient":
            raise ValueError("Enter the media-server API token.")
        # A successful sessions call proves the URL and token pair without
        # requiring anything to be playing right now.
        client.get_sessions()
        self.config["media_server_type"] = str(server_type).strip().lower()
        self.config["media_server_url"] = str(server_url).strip().rstrip("/")
        self.config["media_server_token"] = str(token).strip()
        self.config["doesthedogdie_api_key"] = str(doesthedogdie_api_key or "").strip() or None
        clean_ai_url = str(ai_base_url or "").strip().rstrip("/")
        clean_ai_model = str(ai_model or "").strip()
        if clean_ai_model:
            parsed_ai = urllib.parse.urlsplit(clean_ai_url)
            if parsed_ai.scheme not in {"http", "https"} or not parsed_ai.hostname or parsed_ai.username or parsed_ai.password or parsed_ai.query or parsed_ai.fragment:
                raise ValueError("AI endpoint must be an http:// or https:// URL without embedded credentials, query strings, or fragments.")
            if parsed_ai.scheme == "http" and not private_or_local_hostname(parsed_ai.hostname):
                raise ValueError("Use https:// when the AI provider is outside your local network.")
            self.config["fast_ai_enabled"] = True
            self.config["fast_ai_base_url"] = clean_ai_url
            self.config["fast_ai_model"] = clean_ai_model
            self.config["fast_ai_api_key"] = str(ai_api_key or "").strip() or None
        else:
            self.config["fast_ai_enabled"] = False
            self.config["fast_ai_model"] = None
            self.config["fast_ai_api_key"] = None
        self.config["setup_completed"] = True
        self.config["web_host"] = "0.0.0.0" if allow_lan_access else "127.0.0.1"
        save_config(self.config_path, self.config)
        self.plex = client
        self.media = client
        self._media_details_cache.clear()
        self._external_guid_cache.clear()
        self._subtitle_cache.clear()
        self._fast_ai = None
        self._fast_ai_vision = None
        self._dtdd_client = None
        return {
            "server_type": self.config["media_server_type"],
            "server_url": self.config["media_server_url"],
            "lan_access": allow_lan_access,
        }

    def run(self) -> None:
        self.log.info("Starting Spoolie broker")
        if self.config.get("web_enabled", True):
            try:
                self.web_service = CompanionWebService(
                    self,
                    self.web_host_override or str(self.config.get("web_host") or "127.0.0.1"),
                    int(self.config.get("web_port", 8787)),
                    str(self.config.get("web_access_token") or ""),
                )
                self.web_service.start()
                if self.setup_required():
                    print(f"First-run setup: open http://127.0.0.1:{self.web_service.port}/setup?setup_nonce={self.web_service.setup_nonce} in a browser on this machine")
                try:
                    self._write_web_url_file()
                except OSError as exc:
                    self.log.warning("Web URL file could not be written: %s", exc)
                self.log.info("Web display listening on port %s", self.web_service.port)
            except OSError as exc:
                self.web_service = None
                self.log.warning("Web display could not start: %s", exc)
        if self.telegram is not None:
            self._start_telegram_thread()
        else:
            self.log.info("Telegram is not configured; the browser second screen works without it")
        plex_thread = threading.Thread(target=self._plex_loop, name="plex-loop", daemon=True)
        plex_thread.start()
        try:
            while not self.stop_event.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop()
        finally:
            if self.web_service is not None:
                self.web_service.stop()
            if self._telegram_thread is not None:
                self._telegram_thread.join(timeout=3)
            plex_thread.join(timeout=3)

    def stop(self) -> None:
        self.stop_event.set()

    def _start_telegram_thread(self) -> None:
        if self.telegram is None or self._telegram_thread is not None:
            return
        self._telegram_thread = threading.Thread(target=self._telegram_loop, name="telegram-loop", daemon=True)
        self._telegram_thread.start()

    def _maybe_enable_telegram(self) -> None:
        if self.telegram is not None or not self.telegram_missing:
            return
        now = time.time()
        if now < self._next_telegram_retry:
            return
        self._next_telegram_retry = now + 30
        token = load_secret(
            "TELEGRAM_BOT_TOKEN",
            TELEGRAM_KEYCHAIN_SERVICE,
            TELEGRAM_KEYCHAIN_ACCOUNT,
        )
        if token:
            self.telegram = TelegramClient(token)
            self.telegram_missing = False
            self.log.info("Telegram token found; starting Telegram polling")
            self._start_telegram_thread()

    def _plex_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self._maybe_enable_telegram()
                self.poll_plex_once()
            except PlexError as exc:
                self.log.warning("Plex polling failed: %s", exc)
            except Exception:
                self.log.exception("Unexpected Plex loop failure")
            self.stop_event.wait(float(self.config.get("poll_interval_seconds", 5)))

    def _telegram_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                timeout = int(self.config.get("telegram_poll_timeout_seconds", 25))
                updates = self.telegram.get_updates(self._telegram_offset, timeout)
                for update in updates:
                    self._telegram_offset = max(self._telegram_offset or 0, int(update.get("update_id", 0)) + 1)
                    interaction = extract_interaction(update)
                    if interaction:
                        self.handle_interaction(interaction)
                if updates:
                    self._write_state(self.current_playback())
            except TelegramError as exc:
                self.log.warning("Telegram polling failed: %s", exc)
                self.stop_event.wait(5)
            except Exception:
                self.log.exception("Unexpected Telegram loop failure")
                self.stop_event.wait(5)

    def poll_plex_once(self) -> list[dict[str, Any]]:
        now = time.time()
        flush_interval = float(self.config.get("spool_flush_interval_seconds", 60))
        if now - self._last_spool_flush >= flush_interval:
            self._last_spool_flush = now
            batch_size = int(self.config.get("spool_flush_batch_size", 5))
            self.forwarder.flush_spool(batch_size)
        sessions = self.plex.get_sessions()
        current = choose_primary_session(
            sessions,
            self.config.get("preferred_account_title"),
            bool(self.config.get("restrict_to_preferred_account", False)),
        )
        media_details = self._enrich_media_details(current)
        self._enrich_external_guids(current)
        if current is not None:
            self.prime_film_facts(current, media_details)
        with self._playback_lock:
            self._latest_playback = current
            self._latest_media_details = media_details
        self._write_state(current)
        events = self.detector.observe(current)
        self._record_journal_events(events)
        if events:
            self._write_state(current)
        forwarded = []
        allowed = set(self.config.get("forwarded_playback_events") or DEFAULT_FORWARDED_PLAYBACK_EVENTS)
        for event in events:
            self.log.info("Detected playback transition: %s", event.get("event"))
            event_kind = event.get("event")
            if event_kind == "media_paused" and not self.config.get("proactive_pause_enabled", True):
                continue
            if event_kind in {"near_end", "media_finished"} and not self.config.get("proactive_end_enabled", True):
                continue
            if event_kind in allowed:
                owner_chat_id = self.access.owner_chat_id
                if owner_chat_id is not None:
                    event["telegram_notify"] = {"chat_id": owner_chat_id}
                forwarded.append(event)
                self.forwarder.post_or_spool(event)
        return forwarded

    def _enrich_media_details(self, current: Optional[PlaybackState]) -> dict[str, Any]:
        if current is None or not current.rating_key:
            return {}
        now = time.time()
        cached = self._media_details_cache.get(current.rating_key)
        if cached and now - cached[0] < 3600:
            details = dict(cached[1])
        else:
            try:
                details = dict(self.plex.get_media_details(current.rating_key))
            except (PlexError, AttributeError):
                details = {}
            self._media_details_cache[current.rating_key] = (now, details)

        if details.get("credits_start_ms") and not current.credits_start_ms:
            current.credits_start_ms = parse_int(details.get("credits_start_ms"), 0) or None

        guids = details.get("external_guids")
        if isinstance(guids, dict) and guids and not current.external_guids:
            current.external_guids = dict(guids)

        show_key = current.grandparent_rating_key or details.get("grandparent_rating_key")
        if current.is_episode and show_key and not details.get("roles") and not details.get("show_roles"):
            show_cached = self._media_details_cache.get(str(show_key))
            if show_cached and now - show_cached[0] < 3600:
                show_details = dict(show_cached[1])
            else:
                try:
                    show_details = dict(self.plex.get_media_details(str(show_key)))
                except (PlexError, AttributeError):
                    show_details = {}
                self._media_details_cache[str(show_key)] = (now, show_details)
            if show_details.get("roles"):
                details["show_roles"] = show_details.get("roles")
        return details

    def _enrich_external_guids(self, current: Optional[PlaybackState]) -> None:
        if current is None or current.external_guids or not current.rating_key:
            return
        now = time.time()
        cached = self._external_guid_cache.get(current.rating_key)
        if cached and now - cached[0] < 3600:
            current.external_guids = dict(cached[1])
            return
        try:
            guids = self.plex.get_external_guids(current.rating_key)
        except (PlexError, AttributeError):
            guids = {}
        self._external_guid_cache[current.rating_key] = (now, guids)
        current.external_guids = dict(guids)

    def _load_persistent_state(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _persisted_telegram_offset(self, payload: dict[str, Any]) -> Optional[int]:
        offset = payload.get("telegram_offset")
        return int(offset) if isinstance(offset, int) else None

    def _write_state(self, current: Optional[PlaybackState]) -> None:
        payload = {
            "updated_at": time.time(),
            "telegram_offset": self._telegram_offset,
            "near_end_sent_for": sorted(self.detector._near_end_sent_for),
            "bookmarks": self._bookmarks[:100],
            "watch_journal": self._watch_journal[:100],
            "playback": current.compact_dict() if current else None,
        }
        ensure_private_dir(self.state_path.parent)
        tmp = self.state_path.with_suffix(".tmp")
        with self._state_write_lock:
            write_private_text(tmp, json.dumps(payload, indent=2, sort_keys=True))
            tmp.replace(self.state_path)

    def current_playback(self) -> Optional[PlaybackState]:
        with self._playback_lock:
            return self._latest_playback


    def _spoiler_safe_offset_ms(self, playback: PlaybackState, now: Optional[float] = None) -> int:
        now = time.time() if now is None else now
        offset = playback.estimated_offset_ms(now)
        if playback.state != "playing":
            return offset
        margin_ms = max(1_000, int(float(self.config.get("poll_interval_seconds", 5)) * 1000))
        return max(0, offset - margin_ms)

    def current_media_details(self) -> dict[str, Any]:
        with self._playback_lock:
            return dict(self._latest_media_details)

    def current_bookmarks(self) -> list[dict[str, Any]]:
        with self._playback_lock:
            return [dict(item) for item in self._bookmarks]

    def current_watch_journal(self) -> list[dict[str, Any]]:
        with self._playback_lock:
            return [dict(item) for item in self._watch_journal]

    def _record_journal_events(self, events: list[dict[str, Any]]) -> None:
        if not events:
            return
        now = time.time()
        additions = []
        for event in events:
            kind = str(event.get("event") or "playback_event")
            basis = event.get("previous_playback") if kind in {"media_finished", "media_stopped"} else event.get("playback")
            if not isinstance(basis, dict):
                basis = event.get("playback") if isinstance(event.get("playback"), dict) else {}
            position = int(basis.get("view_offset_ms") or 0)
            additions.append(
                {
                    "id": str(event.get("dedup_key") or f"{kind}:{now}"),
                    "event": kind,
                    "rating_key": basis.get("rating_key"),
                    "title": basis.get("display_title") or basis.get("title") or "Unknown title",
                    "media_title": basis.get("title") or None,
                    "year": basis.get("year") or None,
                    "media_type": basis.get("media_type") or None,
                    "position_ms": position,
                    "time_label": format_offset(position),
                    "account_title": basis.get("account_title"),
                    "player_title": basis.get("player_title"),
                    "created_at": now,
                }
            )
        with self._playback_lock:
            for entry in additions:
                duplicate = any(
                    item.get("id") == entry["id"]
                    and item.get("event") == entry["event"]
                    and abs(float(item.get("created_at", 0)) - now) < 15
                    for item in self._watch_journal[:5]
                )
                if not duplicate:
                    self._watch_journal.insert(0, entry)
            self._watch_journal = self._watch_journal[:100]

    def _handle_web_companion_action(self, action: str) -> dict[str, Any]:
        playback = self.current_playback()
        if playback is None:
            return {"ok": False, "message": "Nothing is playing right now."}

        now = time.time()
        offset = playback.estimated_offset_ms(now)
        callback_data, label = WEB_COMPANION_ACTIONS[action]
        interaction = self._web_interaction(label, callback_data, int(now * 1000))
        if action in {"recap", "explain", "who", "sensitive"}:
            expensive_key = f"web-expensive-{action}:{playback.rating_key}:{offset // 30_000}"
            last_expensive = self._recent_web_actions.get(expensive_key, 0)
            if now - last_expensive < 8:
                return {"ok": False, "message": "Give that answer a few seconds before asking again."}
            self._recent_web_actions[expensive_key] = now
        answer = self._answer_fast_interaction(interaction)
        if answer:
            return {"ok": True, "message": label, "answer": answer, "answer_kind": "fast"}
        if action == "catch_up":
            fallback = self._local_catch_up_answer(playback)
            if fallback:
                return {"ok": True, "message": label, "answer": fallback, "answer_kind": "fast"}
            return {"ok": False, "message": "Catch-up needs a text subtitle track (SRT/ASS/VTT) from your media server; image-only subtitles cannot be read."}
        if action in {"recap", "explain"}:
            fallback = self._local_catch_up_answer(playback)
            if fallback:
                fallback = (
                    "A full spoiler-safe recap needs the optional local AI lane, but this built-in fallback still works offline.\n\n"
                    + fallback
                )
                return {"ok": True, "message": label, "answer": fallback, "answer_kind": "fast"}
            boundary = self._spoiler_safe_offset_ms(playback, now)
            return {
                "ok": True,
                "message": label,
                "answer": (
                    f"I can protect the spoiler boundary at {format_offset(boundary)}, but this title does not expose readable text subtitles, "
                    "so offline recap/explain context is unavailable. Add a local Ollama endpoint in Settings for AI recaps, or enable text subtitles in your media server."
                ),
                "answer_kind": "fast",
            }

        dedup_key = f"web-{action}:{playback.rating_key}:{offset // 30_000}:{int(now // 120)}"
        last_sent = self._recent_web_actions.get(dedup_key, 0)
        if now - last_sent < 20:
            return {"ok": False, "message": "That request was just sent."}

        owner_chat_id = self.access.owner_chat_id
        if owner_chat_id is None:
            return {"ok": False, "message": "Connect Telegram or a local AI provider in Settings to unlock this answer."}
        if not getattr(self.forwarder, "available", True):
            return {"ok": False, "message": "Connect Ollama, an OpenAI-compatible key, or an automation webhook in Settings to unlock this answer."}
        forwarded = self._forward_web_interaction(interaction, dedup_key)
        self._recent_web_actions[dedup_key] = now
        self._recent_web_actions = {key: value for key, value in self._recent_web_actions.items() if now - value < 300}
        if forwarded:
            return {"ok": True, "message": f"{label} needs the detailed companion answer. The answer will arrive through your configured notification or automation service.", "answer_kind": "deep"}
        return {"ok": True, "message": f"{label} is saved and will send when the connection returns.", "answer_kind": "deep"}

    def _handle_actor_library_lookup(self, payload: dict[str, Any]) -> dict[str, Any]:
        playback = self.current_playback()
        if playback is None:
            return {"ok": False, "message": "Nothing is playing right now."}
        details = self.current_media_details()
        roles = details.get("roles") or details.get("show_roles") or []
        requested_actor = str(payload.get("actor") or "").strip()[:120]
        selected_role = None
        if requested_actor:
            requested_fold = requested_actor.casefold()
            selected_role = next((role for role in roles if str(role.get("actor") or "").casefold() == requested_fold), None)
            actor = requested_actor
        else:
            selected_role = next((role for role in roles if role.get("actor")), None)
            actor = str((selected_role or {}).get("actor") or "")
        if not actor:
            return {"ok": False, "message": "Media-server metadata does not list cast for this title yet."}
        now = time.time()
        throttle_key = f"web-actor:{playback.rating_key}:{actor.casefold()}"
        if now - self._recent_web_actions.get(throttle_key, 0) < 8:
            return {"ok": False, "message": "Give that lookup a few seconds before trying again."}
        self._recent_web_actions[throttle_key] = now
        lookup = getattr(self.plex, "actor_library_items", None)
        if not callable(lookup):
            return {"ok": False, "message": "This media-server connection does not support library actor lookup."}
        try:
            items = lookup(actor, person_id=(selected_role or {}).get("person_id"), limit=8)
        except Exception as exc:
            self.log.warning("Library actor lookup failed: %s", exc)
            return {"ok": False, "message": "The media server could not search your library just now. Try again in a moment."}
        items = [item for item in items if str(item.get("rating_key") or "") != str(playback.rating_key)]
        if not items:
            return {
                "ok": True,
                "message": f"No other library titles found for {actor}.",
                "answer": f"I could not find other Plex/Jellyfin library titles for {actor}. They may be missing from this server, or the media server may not have linked that cast member yet.",
                "answer_kind": "fast",
            }
        lines = []
        for item in items[:6]:
            year = f" ({item['year']})" if item.get("year") else ""
            kind = "show" if item.get("media_type") == "show" else "movie"
            lines.append(f"• {item.get('title')}{year} — {kind} in your library")
        answer = f"Other library titles with {actor}:\n" + "\n".join(lines)
        return {"ok": True, "message": f"Library lookup for {actor}", "answer": answer, "answer_kind": "fast", "library_results": items}

    def handle_web_action(self, action: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        payload = payload or {}
        if action in WEB_COMPANION_ACTIONS:
            return self._handle_web_companion_action(action)
        if action == "question":
            question = str(payload.get("question") or "").strip()
            if not question:
                return {"ok": False, "message": "Type a question first."}
            if len(question) > 500:
                return {"ok": False, "message": "Keep the question under 500 characters."}
            now = time.time()
            interaction = self._web_interaction(question, None, int(now * 1000))
            active_playback = self.current_playback()
            question_throttle_key = f"web-question-fast:{active_playback.rating_key if active_playback else 'none'}:{hash(question.lower())}"
            last_question = self._recent_web_actions.get(question_throttle_key, 0)
            if now - last_question < 8:
                return {"ok": False, "message": "Give that answer a few seconds before asking again."}
            self._recent_web_actions[question_throttle_key] = now
            answer = self._answer_fast_interaction(interaction)
            if answer:
                return {"ok": True, "message": question, "answer": answer, "answer_kind": "fast"}
            playback = self.current_playback()
            if playback is None:
                return {"ok": False, "message": "Nothing is playing right now."}
            owner_chat_id = self.access.owner_chat_id
            if owner_chat_id is None:
                return {"ok": False, "message": "Connect Telegram or a local AI provider in Settings to unlock this answer."}
            if not getattr(self.forwarder, "available", True):
                return {"ok": False, "message": "Connect Ollama, an OpenAI-compatible key, or an automation webhook in Settings to unlock this answer."}
            dedup_key = f"web-question:{playback.rating_key}:{hash(question.lower())}:{int(now // 120)}"
            forwarded = self._forward_web_interaction(interaction, dedup_key)
            if forwarded:
                return {"ok": True, "message": "That needs the detailed companion answer. The answer will arrive through your configured notification or automation service.", "answer_kind": "deep"}
            return {"ok": True, "message": "Question saved and will send when the connection returns.", "answer_kind": "deep"}
        if action == "actor_lookup":
            return self._handle_actor_library_lookup(payload)
        if action != "bookmark":
            return {"ok": False, "message": "That companion action is not connected yet."}
        reaction = str(payload.get("reaction") or "").strip().lower() or None
        if reaction and reaction not in BOOKMARK_REACTIONS:
            return {"ok": False, "message": "That reaction is not supported."}
        reaction_label = BOOKMARK_REACTIONS.get(reaction or "")
        playback = self.current_playback()
        if playback is None:
            return {"ok": False, "message": "Nothing is playing right now."}
        now = time.time()
        offset = playback.estimated_offset_ms(now)
        time_label = format_offset(offset)
        with self._playback_lock:
            for item in self._bookmarks[:3]:
                same_moment = item.get("rating_key") == playback.rating_key and abs(int(item.get("position_ms", -1)) - offset) < 15_000
                if not same_moment:
                    continue
                if reaction and item.get("reaction") != reaction:
                    item["reaction"] = reaction
                    item["reaction_label"] = reaction_label
                    item["note"] = f"Reaction: {reaction_label}"
                    self._write_state(playback)
                    return {"ok": True, "message": f"{reaction_label} marked at {time_label}.", "bookmark": dict(item)}
                return {"ok": False, "message": "That moment is already marked."}
            bookmark = {
                "id": f"{playback.rating_key}:{offset}:{int(now)}",
                "rating_key": playback.rating_key,
                "position_ms": offset,
                "time_label": time_label,
                "title": playback.display_title,
                "note": f"Reaction: {reaction_label}" if reaction_label else "Marked from the second screen",
                "reaction": reaction,
                "reaction_label": reaction_label,
                "created_at": now,
            }
            self._bookmarks.insert(0, bookmark)
            self._bookmarks = self._bookmarks[:100]
        self._write_state(playback)
        message = f"{reaction_label} marked at {time_label}." if reaction_label else f"Moment marked at {time_label}."
        return {"ok": True, "message": message, "bookmark": bookmark}

    def _write_web_url_file(self) -> None:
        token = str(self.config.get("web_access_token") or "")
        if not token:
            return
        port = int(self.config.get("web_port", 8787))
        public_host = self.config.get("web_public_host")
        urls = []
        if public_host:
            urls.append(f"http://{public_host}:{port}/?k={token}")
        running_in_docker = bool(os.environ.get("SPOOL_IN_DOCKER"))
        effective_web_host = self.web_host_override or str(self.config.get("web_host") or "127.0.0.1")
        lan_enabled = effective_web_host == "0.0.0.0"
        if lan_enabled and not running_in_docker:
            try:
                probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    probe.connect(("192.0.2.1", 80))
                    local_ip = probe.getsockname()[0]
                finally:
                    probe.close()
                if local_ip and not str(local_ip).startswith("127."):
                    urls.append(f"http://{local_ip}:{port}/?k={token}")
            except OSError:
                pass
        urls.append(f"http://127.0.0.1:{port}/?k={token}")
        intro = "Open one of these URLs. The first network URL is usually best for a phone or tablet on the same network or Tailscale." if urls and not urls[0].startswith("http://127.0.0.1:") else "Open this URL on the computer running Spoolie."
        lines = [
            "Spoolie web display",
            "",
            intro,
        ]
        lines.extend(dict.fromkeys(urls))
        if running_in_docker and not public_host:
            lines.extend([
                "",
                "Docker note: replace 127.0.0.1 in the URL above with this computer's LAN IP before opening it on a phone.",
                "The container's private bridge address is intentionally not listed because phones cannot reach it.",
            ])
        elif not lan_enabled and not public_host:
            lines.extend([
                "",
                "Phone note: this URL only works on the computer running Spoolie. To use a phone, reopen setup on this computer and enable home-network access first.",
            ])
        if self.setup_required() and self.web_service is not None:
            lines.extend([
                "",
                f"First-run setup: http://127.0.0.1:{port}/setup?setup_nonce={self.web_service.setup_nonce}",
            ])
        lines.extend([
            "",
            "On iPhone, open the network URL in Safari and use Share -> Add to Home Screen.",
            "Keep this file private because the URL contains the local access token.",
        ])
        path = self.config_path.parent / "WEB_URL.txt"
        write_private_text(path, "\n".join(lines) + "\n")

    def _get_fast_ai(self) -> Optional[OpenAICompatibleClient]:
        if self._fast_ai is not None:
            return self._fast_ai
        if not self.config.get("fast_ai_enabled", True):
            return None
        model = str(self.config.get("fast_ai_model") or "").strip()
        if not model:
            return None
        base_url = str(self.config.get("fast_ai_base_url") or "http://127.0.0.1:11434/v1")
        api_key = str(self.config.get("fast_ai_api_key") or "").strip() or load_secret("FAST_AI_API_KEY", FAST_AI_KEYCHAIN_SERVICE, FAST_AI_KEYCHAIN_ACCOUNT)
        hostname = urllib.parse.urlparse(base_url).hostname or ""
        local_provider = private_or_local_hostname(hostname)
        if not api_key and not local_provider:
            return None
        self._fast_ai = OpenAICompatibleClient(
            base_url,
            api_key,
            model,
            timeout=float(self.config.get("fast_ai_timeout_seconds", 8)),
            reasoning_effort=(str(self.config.get("fast_ai_reasoning_effort") or "").strip() or None),
        )
        return self._fast_ai

    def _get_fast_ai_vision(self) -> Optional[OpenAICompatibleClient]:
        if self._fast_ai_vision is not None:
            return self._fast_ai_vision
        if not self.config.get("frame_vision_enabled", True):
            return None
        model = str(self.config.get("fast_ai_vision_model") or "").strip()
        if not model:
            return None
        base_url = str(self.config.get("fast_ai_base_url") or "http://127.0.0.1:11434/v1")
        api_key = str(self.config.get("fast_ai_api_key") or "").strip() or load_secret("FAST_AI_API_KEY", FAST_AI_KEYCHAIN_SERVICE, FAST_AI_KEYCHAIN_ACCOUNT)
        hostname = urllib.parse.urlparse(base_url).hostname or ""
        local_provider = private_or_local_hostname(hostname)
        if not api_key and not local_provider:
            return None
        self._fast_ai_vision = OpenAICompatibleClient(
            base_url,
            api_key,
            model,
            timeout=float(self.config.get("frame_vision_timeout_seconds", 35)),
            reasoning_effort=(str(self.config.get("fast_ai_reasoning_effort") or "").strip() or None),
        )
        return self._fast_ai_vision

    def _get_frame_capture(self) -> Optional[PlexFrameCapture]:
        if self._frame_capture is not None:
            return self._frame_capture
        configured = str(self.config.get("frame_extractor_path") or "").strip()
        helper_path = Path(configured) if configured else default_frame_helper_path()
        capture = PlexFrameCapture(
            self.plex,
            helper_path,
            timeout=float(self.config.get("frame_capture_timeout_seconds", 12)),
        )
        if not capture.available():
            return None
        self._frame_capture = capture
        return capture

    def _who_is_that_requested(self, interaction: TelegramInteraction) -> bool:
        if interaction.callback_data == "who_is_that":
            return True
        question = interaction.text.strip().lower().rstrip("?!.")
        return question in {"who is that", "who's that", "who was that", "who is this", "who's this"}

    def _try_visual_who_answer(self, interaction: TelegramInteraction) -> Optional[str]:
        if not self._who_is_that_requested(interaction):
            return None
        playback = self.current_playback()
        client = self._get_fast_ai_vision()
        capture = self._get_frame_capture()
        if playback is None or client is None or capture is None:
            return None
        now = time.time()
        vision_key = f"{playback.rating_key}:{int(playback.estimated_offset_ms(now) // 30_000)}"
        if now - self._vision_ai_recent.get(vision_key, 0) < 20:
            return "Give visual recognition a few seconds before trying again."
        self._vision_ai_recent[vision_key] = now
        details = self.current_media_details()
        if self.telegram is not None and interaction.chat_id:
            try:
                self.telegram.send_chat_action(interaction.chat_id)
            except TelegramError:
                pass
        frame = capture.capture(playback)
        if not frame:
            self.log.info("Visual who-is-that frame capture unavailable")
            return None
        system, user = build_who_is_that_prompt(playback, details)
        try:
            answer = client.complete_vision(system, user, frame)
        except FastAIError as exc:
            self.log.warning("Visual who-is-that failed; falling back to cast list: %s", exc)
            return None
        if not answer or answer.strip() == "INSUFFICIENT_CONTEXT":
            return None
        return answer

    def _fast_ai_mode(self, interaction: TelegramInteraction) -> Optional[str]:
        if interaction.callback_data in {"recap", "explain_scene", "catch_up"}:
            return str(interaction.callback_data)
        question = interaction.text.strip().lower()
        if not question:
            return None
        if "sensitive content" in question or "trigger" in question or "what next" in question:
            return None
        if "recap" in question or "catch me up" in question or "summary so far" in question:
            return "recap"
        if any(
            phrase in question
            for phrase in (
                "explain this scene",
                "explain the scene",
                "what just happened",
                "what happened",
                "why did",
                "what does that mean",
                "scene",
            )
        ):
            return "explain_scene"
        return None

    def _try_fast_ai_answer(self, interaction: TelegramInteraction) -> Optional[str]:
        client = self._get_fast_ai()
        mode = self._fast_ai_mode(interaction)
        playback = self.current_playback()
        if client is None or mode is None or playback is None:
            return None
        details = self.current_media_details()
        cues = self._load_subtitle_cues(playback, details)
        if not cues:
            return None
        now = time.time()
        offset = self._spoiler_safe_offset_ms(playback, now)
        bounded = cues_through(cues, offset)
        transcript = transcript_excerpt(bounded, offset, mode)
        if not transcript:
            return None
        question = interaction.text.strip() or str(interaction.callback_data or "").replace("_", " ")
        system, user = build_fast_answer_prompt(playback, details, question, transcript, offset)
        throttle_key = f"{playback.rating_key}:{mode}:{hash(question.lower())}"
        with self._fast_ai_lock:
            last_attempt = self._fast_ai_recent.get(throttle_key, 0)
            if now - last_attempt < 8:
                return "Give that answer a few seconds before asking again."
            self._fast_ai_recent[throttle_key] = now
            try:
                answer = client.complete(system, user)
            except FastAIError as exc:
                self.log.warning("Fast AI answer failed; falling back to the detailed answer service: %s", exc)
                return None
        if not answer or answer.strip() == "INSUFFICIENT_CONTEXT":
            return None
        return answer

    def _get_dtdd_client(self) -> Optional[DoesTheDogDieClient]:
        if self._dtdd_client is not None:
            return self._dtdd_client
        api_key = str(self.config.get("doesthedogdie_api_key") or os.environ.get("DOESTHEDOGDIE_API_KEY") or "").strip()
        if not api_key:
            return None
        self._dtdd_client = DoesTheDogDieClient(api_key)
        return self._dtdd_client

    def _sensitive_content_answer(self, playback: PlaybackState) -> str:
        cache_key = f"{playback.media_type}:{playback.rating_key}:{playback.season_number}:{playback.episode_number}"
        cached = self._dtdd_answer_cache.get(cache_key)
        now = time.time()
        if cached and now - cached[0] < 6 * 3600:
            return cached[1]
        answer = self._sensitive_content_answer_uncached(playback)
        if "could not be reached" not in answer and "need a DoesTheDogDie API key" not in answer:
            self._dtdd_answer_cache[cache_key] = (now, answer)
        return answer

    def _sensitive_content_answer_uncached(self, playback: PlaybackState) -> str:
        client = self._get_dtdd_client()
        if client is None:
            return (
                "Sensitive-content lookups need a DoesTheDogDie API key. "
                "Add one during setup or set DOESTHEDOGDIE_API_KEY, then ask again."
            )
        details = self.current_media_details()
        title = playback.show_title or playback.title
        year = details.get("year") or playback.year
        external_guids = details.get("external_guids") or playback.external_guids or {}
        try:
            items = []
            if external_guids.get("imdb"):
                items = client.search_imdb(external_guids["imdb"])
            if not items and external_guids.get("tmdb"):
                items = client.search_tmdb(external_guids["tmdb"])
            if not items:
                items = client.search_items(title)
            item = choose_best_item(items, title, year=year, external_guids=external_guids)
            if not item:
                return f"I could not find a confident DoesTheDogDie match for {title}. Coverage is community-powered and may be incomplete."
            item_details = client.get_item(item["id"])
            topics = summarize_topic_stats(item_details, limit=5)
        except (DTDDError, KeyError, TypeError, ValueError):
            return "DoesTheDogDie could not be reached just now. Please try again in a moment."
        if not topics:
            return (
                f"I found {item.get('name', title)} on DoesTheDogDie, but there are no strong broad community warnings yet. "
                "Coverage can be incomplete, so this is not a guarantee.\n"
                "Powered by DoesTheDogDie.com — https://www.doesthedogdie.com"
            )
        names = ", ".join(str(topic["topic_name"]) for topic in topics[:5] if topic.get("topic_name"))
        return (
            "Community reports flag these broad categories: " + names + ". "
            "I’m keeping this spoiler-safe; the data is crowd-sourced and may be incomplete.\n"
            "Powered by DoesTheDogDie.com — https://www.doesthedogdie.com"
        )

    def _film_fact_cache_key(self, playback: PlaybackState, details: dict[str, Any]) -> Optional[str]:
        external_guids = details.get("external_guids") or playback.external_guids or {}
        imdb_id = imdb_id_from_guids(external_guids)
        if not imdb_id:
            return None
        return f"{playback.rating_key}:{imdb_id}"

    def _fresh_film_fact_entry(self, cache_key: str) -> Optional[tuple[float, dict[str, Any]]]:
        with self._film_fact_cache_lock:
            cached = self._film_fact_cache.get(cache_key)
        if cached and time.time() - cached[0] < 24 * 3600:
            return cached
        return None

    def current_film_facts(self, playback: PlaybackState, details: dict[str, Any]) -> Optional[dict[str, Any]]:
        cache_key = self._film_fact_cache_key(playback, details)
        if not cache_key:
            return None
        cached = self._fresh_film_fact_entry(cache_key)
        return cached[1] if cached and cached[1] else None

    def prime_film_facts(self, playback: PlaybackState, details: dict[str, Any]) -> None:
        if not self.config.get("film_fact_prefetch_enabled", True):
            return
        cache_key = self._film_fact_cache_key(playback, details)
        if not cache_key or self._fresh_film_fact_entry(cache_key) is not None:
            return
        with self._film_fact_cache_lock:
            if cache_key in self._film_fact_inflight:
                return
            self._film_fact_inflight.add(cache_key)

        def worker() -> None:
            try:
                self._load_film_facts(playback, details)
            finally:
                with self._film_fact_cache_lock:
                    self._film_fact_inflight.discard(cache_key)

        threading.Thread(target=worker, name="film-fact-prefetch", daemon=True).start()

    def _load_film_facts(self, playback: PlaybackState, details: dict[str, Any]) -> Optional[dict[str, Any]]:
        cache_key = self._film_fact_cache_key(playback, details)
        if not cache_key:
            return None
        cached = self._fresh_film_fact_entry(cache_key)
        if cached is not None:
            return cached[1]
        imdb_id = cache_key.rsplit(":", 1)[1]
        now = time.time()
        try:
            facts = fetch_film_facts(imdb_id, timeout=4.0)
        except Exception as exc:
            self.log.warning("Wikidata film-fact lookup failed: %s", exc)
            facts = {}
        with self._film_fact_cache_lock:
            self._film_fact_cache[cache_key] = (now, facts)
        return facts

    def _external_fact_result(self, interaction: TelegramInteraction) -> Optional[tuple[str, bool]]:
        lookup_text = interaction.text
        if interaction.callback_data == "filming_locations":
            lookup_text = "filming locations"
        elif interaction.callback_data == "year":
            lookup_text = "what year"
        topics = requested_fact_topics(lookup_text)
        if not topics:
            return None
        playback = self.current_playback()
        if playback is None:
            return None
        details = self.current_media_details()
        fallback_year = details.get("year") or playback.year

        if topics == {"release"} and (details.get("originally_available_at") or fallback_year):
            return facts_answer(playback, details), True

        facts = self._load_film_facts(playback, details)
        if facts is None:
            return None
        has_release = bool(facts.get("release_dates")) or bool(fallback_year)
        has_box_office = bool(facts.get("box_office_grosses"))
        has_budget = bool(facts.get("budgets"))
        complete = True
        if "release" in topics and not has_release:
            complete = False
        if "box_office" in topics and not has_box_office:
            complete = False
        if "budget" in topics and not has_budget:
            complete = False
        answer = film_facts_answer(playback.display_title, facts, topics, fallback_year=fallback_year)
        if complete:
            return answer, True
        if "release" in topics and has_release:
            partial = film_facts_answer(playback.display_title, facts, {"release"}, fallback_year=fallback_year)
            return partial + "\nChecking trusted sources for the box-office gross…", False
        return None

    def _answer_fast_interaction(self, interaction: TelegramInteraction) -> Optional[str]:
        """Return an answer that can be produced locally or through the fast lane."""
        visual_answer = self._try_visual_who_answer(interaction)
        if visual_answer:
            return visual_answer
        fast_intent = classify_fast_intent(interaction.text, interaction.callback_data)
        local_intents = {"watching", "progress", "director", "year", "cast", "recent_dialogue", "bookmarks", "no_spoilers", "sensitive_content"}
        if fast_intent in local_intents:
            answer = self._build_fast_answer(fast_intent, interaction)
            if answer:
                return answer
        fact_result = self._external_fact_result(interaction)
        if fact_result and fact_result[1]:
            return fact_result[0]
        if fast_intent:
            answer = self._build_fast_answer(fast_intent, interaction)
            if answer:
                return answer
        fast_answer = self._try_fast_ai_answer(interaction)
        if fast_answer:
            return fast_answer
        question = interaction.text.strip().lower()
        if question in {
            "/watching",
            "what am i watching",
            "what am i watching?",
            "what's playing",
            "what's playing?",
            "whats playing",
            "whats playing?",
        }:
            playback = self.current_playback()
            if playback:
                return f"{playback.display_title}\n{playback.state.title()} at {playback.position_label} ({playback.percent_complete:.0f}%)."
            return "Nothing appears to be playing right now."
        return None

    def _web_interaction(self, text: str, callback_data: Optional[str], update_id: int) -> TelegramInteraction:
        owner_chat_id = self.access.owner_chat_id or 0
        owner_user_id = self.access.owner_user_id or 0
        return TelegramInteraction(
            update_id=update_id,
            interaction_type="callback_query" if callback_data else "message",
            chat_id=owner_chat_id,
            user_id=owner_user_id,
            username=None,
            display_name="Viewer",
            text=text,
            callback_data=callback_data,
        )

    def _forward_web_interaction(self, interaction: TelegramInteraction, dedup_key: str) -> bool:
        payload = self.build_user_event(interaction)
        payload["dedup_key"] = dedup_key
        payload["source"] = "second_screen"
        return self.forwarder.post_or_spool(payload)

    def _cloud_ack_text(self, interaction: TelegramInteraction) -> str:
        question = interaction.text.lower()
        if any(phrase in question for phrase in ("box office", "box-office", "how much money", "gross", "earnings")):
            return "On it — checking trusted box-office sources."
        if "sensitive content" in question or "trigger" in question:
            return "On it — checking content-warning sources without plot spoilers."
        if "what next" in question or "recommend" in question:
            return "On it — thinking through spoiler-safe recommendations."
        if any(phrase in question for phrase in ("recap", "scene", "what happened", "why did")):
            return "On it — checking within your exact playback boundary."
        return "On it — checking trusted sources."

    def handle_interaction(self, interaction: TelegramInteraction) -> bool:
        """Handle one Telegram input. Returns True when it was forwarded to the automation lane."""
        if not self.access.is_owner(interaction):
            if self.access.try_pair(interaction):
                self.telegram.send_message(
                    interaction.chat_id,
                    "Paired. I’ll keep track of what is playing and answer spoiler-safe questions here.",
                    reply_markup=companion_keyboard(),
                )
            elif interaction.text.startswith("/start"):
                self.telegram.send_message(interaction.chat_id, self.access.pairing_instructions())
            return False

        if interaction.interaction_type == "callback_query" and interaction.callback_query_id:
            try:
                self.telegram.answer_callback_query(interaction.callback_query_id)
            except TelegramError:
                pass

        visual_answer = self._try_visual_who_answer(interaction)
        if visual_answer:
            self.telegram.send_message(interaction.chat_id, visual_answer, reply_markup=companion_keyboard())
            return False

        prelude_sent = False
        fact_result = self._external_fact_result(interaction)
        if fact_result:
            fact_answer, complete = fact_result
            self.telegram.send_message(interaction.chat_id, fact_answer, reply_markup=companion_keyboard())
            if complete:
                return False
            prelude_sent = True

        if not prelude_sent and self._handle_local_command(interaction):
            return False

        fast_answer = self._try_fast_ai_answer(interaction)
        if fast_answer:
            self.telegram.send_message(interaction.chat_id, fast_answer, reply_markup=companion_keyboard())
            return False

        self.telegram.send_chat_action(interaction.chat_id)
        ack_message_id = None
        try:
            ack = None if prelude_sent else self.telegram.send_message(
                interaction.chat_id,
                self._cloud_ack_text(interaction),
            )
            if isinstance(ack, dict):
                ack_message_id = ack.get("message_id")
        except TelegramError:
            pass
        payload = self.build_user_event(interaction)
        if ack_message_id:
            payload["telegram_reply"]["ack_message_id"] = ack_message_id
        forwarded = self.forwarder.post_or_spool(payload)
        if not forwarded:
            self.telegram.send_message(
                interaction.chat_id,
                "The detailed answer service is not configured yet. Open setup to add an AI provider or automation webhook.",
            )
        return forwarded

    def _subtitle_candidates(self, details: dict[str, Any], playback: Optional[PlaybackState] = None) -> list[dict[str, Any]]:
        streams = details.get("subtitle_streams")
        if not isinstance(streams, list):
            return []
        usable = []
        image_codecs = {"pgs", "vobsub", "dvb", "dvd", "hdmv"}
        for stream in streams:
            if not isinstance(stream, dict) or not stream.get("id"):
                continue
            codec = str(stream.get("codec") or "").lower()
            if codec in image_codecs:
                continue
            usable.append(stream)

        if playback is not None and playback.media_source_id:
            source_matches = [stream for stream in usable if stream.get("media_source_id") == playback.media_source_id]
            if source_matches:
                usable = source_matches

        def rank(stream: dict[str, Any]) -> tuple[int, int, int, int]:
            language = str(stream.get("language") or "").lower()
            language_code = str(stream.get("language_code") or "").lower()
            english = language.startswith("english") or language_code in {"en", "eng"}
            active_index = playback.subtitle_stream_index if playback is not None else None
            exact_active = active_index is not None and active_index >= 0 and stream.get("stream_index") == active_index
            return (
                0 if exact_active else 1,
                0 if stream.get("selected") else 1,
                0 if english else 1,
                1 if stream.get("forced") else 0,
            )

        return sorted(usable, key=rank)

    def _load_subtitle_cues(self, playback: PlaybackState, details: dict[str, Any]) -> list[dict[str, Any]]:
        get_stream = getattr(self.plex, "get_stream", None)
        if get_stream is None:
            return []
        now = time.time()
        for stream in self._subtitle_candidates(details, playback)[:3]:
            stream_id = str(stream.get("id"))
            cache_key = f"{playback.rating_key}:{stream_id}"
            cached = self._subtitle_cache.get(cache_key)
            if cached and now - cached[0] < 6 * 3600:
                if cached[1]:
                    return cached[1]
                continue
            try:
                data, _content_type = get_stream(stream_id)
                cues = parse_subtitles(data)
            except Exception:
                cues = []
            self._subtitle_cache[cache_key] = (now, cues)
            if cues:
                return cues
        return []

    def _recent_dialogue_fast_lines(self, playback: PlaybackState) -> list[str]:
        details = self.current_media_details()
        cues = self._load_subtitle_cues(playback, details)
        if not cues:
            return []
        offset = self._spoiler_safe_offset_ms(playback, time.time())
        bounded = cues_through(cues, offset)
        return recent_dialogue_lines(bounded, offset)

    def _local_catch_up_answer(self, playback: PlaybackState) -> Optional[str]:
        details = self.current_media_details()
        cues = self._load_subtitle_cues(playback, details)
        if not cues:
            return None
        offset = self._spoiler_safe_offset_ms(playback, time.time())
        bounded = cues_through(cues, offset)
        lines = recent_dialogue_lines(bounded, offset, window_ms=240_000, max_lines=9, max_chars=900)
        if not lines:
            return None
        body = "\n".join(f"• {line}" for line in lines)
        return (
            f"Catch-up for {playback.display_title}, strictly using only subtitles through {format_offset(offset)}. "
            "Read top to bottom for the last few minutes:\n" + body
        )

    def _build_fast_answer(self, intent: str, interaction: TelegramInteraction) -> Optional[str]:
        if intent == "no_spoilers":
            return no_spoilers_answer()
        if intent == "bookmarks":
            return bookmarks_answer(self.current_bookmarks())

        playback = self.current_playback()
        if playback is None:
            return "Nothing appears to be playing right now."
        details = self.current_media_details()
        if intent == "progress":
            return progress_answer(playback)
        if intent == "watching":
            return f"{playback.display_title}\n{playback.state.title()} at {playback.position_label} ({playback.percent_complete:.0f}%)."
        if intent == "director":
            return director_answer(details)
        if intent == "year":
            return year_answer(playback, details)
        if intent == "cast":
            exact_person = interaction.callback_data == "who_is_that" or "who is that" in interaction.text.lower()
            return cast_answer(playback, details, exact_person_question=exact_person)
        if intent == "facts":
            return facts_answer(playback, details)
        if intent == "sensitive_content":
            return self._sensitive_content_answer(playback)
        if intent == "recent_dialogue":
            offset = self._spoiler_safe_offset_ms(playback, time.time())
            answer = recent_dialogue_answer(playback, self._recent_dialogue_fast_lines(playback), offset)
            if answer:
                return answer
            return "No readable text subtitles are available for this title, so I cannot quote recent dialogue. Image-only subtitles cannot be read locally."
        return None

    def _handle_local_command(self, interaction: TelegramInteraction) -> bool:
        if interaction.interaction_type == "message":
            if interaction.voice_file_id and not interaction.text.strip():
                self.telegram.send_message(
                    interaction.chat_id,
                    "Voice notes are not supported yet. Type the question instead.",
                )
                return True
            if interaction.unsupported_kind and not interaction.text.strip():
                self.telegram.send_message(
                    interaction.chat_id,
                    "I can only use text questions for now. Type the question instead.",
                )
                return True

        fast_intent = classify_fast_intent(interaction.text, interaction.callback_data)
        if fast_intent:
            answer = self._build_fast_answer(fast_intent, interaction)
            if answer:
                self.telegram.send_message(interaction.chat_id, answer, reply_markup=companion_keyboard())
                return True

        if interaction.interaction_type != "message":
            return False
        command = interaction.text.strip().split(maxsplit=1)[0].lower()
        if command == "/start":
            self.telegram.send_message(
                interaction.chat_id,
                "Spoolie is ready. Ask naturally, or tap a button while something is playing.",
                reply_markup=companion_keyboard(),
            )
            return True
        if command == "/help":
            self.telegram.send_message(
                interaction.chat_id,
                "Fast local answers: “What am I watching?”, “How much left?”, “Cast?”, “What did they say?”, "
                "or “Bookmarks?”. Recaps and explanations use your configured AI provider when available.",
                reply_markup=companion_keyboard(),
            )
            return True
        simple_watching_questions = {
            "what am i watching",
            "what am i watching?",
            "what's playing",
            "what's playing?",
            "whats playing",
            "whats playing?",
        }
        if command == "/watching" or interaction.text.strip().lower() in simple_watching_questions:
            self._send_watching(interaction.chat_id)
            return True
        return False

    def _send_watching(self, chat_id: int) -> None:
        playback = self.current_playback()
        if playback:
            text = f"{playback.display_title}\n{playback.state.title()} at {playback.position_label} ({playback.percent_complete:.0f}%)."
        else:
            text = "Nothing appears to be playing right now."
        self.telegram.send_message(chat_id, text, reply_markup=companion_keyboard())

    def build_user_event(self, interaction: TelegramInteraction) -> dict[str, Any]:
        playback = self.current_playback()
        now = time.time()
        boundary = build_spoiler_boundary(playback, now=now)
        if playback is not None and boundary.get("available"):
            safe_offset = self._spoiler_safe_offset_ms(playback, now)
            boundary["max_plot_offset_ms"] = safe_offset
            boundary["position_label"] = format_offset(safe_offset)
            boundary["percent_complete"] = round((safe_offset / playback.duration_ms) * 100, 2) if playback.duration_ms else None
            boundary["polling_safety_margin_ms"] = max(1_000, int(float(self.config.get("poll_interval_seconds", 5)) * 1000)) if playback.state == "playing" else 0
        return {
            "kind": "user_interaction",
            "dedup_key": f"telegram-update-{interaction.update_id}",
            "interaction": interaction.compact_dict(),
            "playback": playback.compact_dict(now=now) if playback else None,
            "spoiler_boundary": boundary,
            "telegram_reply": {
                "chat_id": interaction.chat_id,
                "message_id": interaction.message_id,
            },
        }


def docker_container_bind_host() -> str:
    """Return the container's primary IPv4 address, or loopback when it cannot be known."""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except OSError:
        return "127.0.0.1"
    for info in infos:
        address = str(info[4][0])
        if address and not address.startswith("127."):
            return address
    return "127.0.0.1"


def default_app_dir() -> Path:
    override = os.environ.get("SPOOL_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(root) / "Spoolie"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Spoolie"
    root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(root) / "spoolie"


def migrate_legacy_app_dir() -> None:
    if os.environ.get("SPOOL_DATA_DIR"):
        return
    path = default_app_dir()
    if os.name == "nt":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        legacy = Path(root) / "SpoolForPlex"
    elif sys.platform == "darwin":
        legacy = Path.home() / "Library" / "Application Support" / "SpoolForPlex"
    else:
        root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        legacy = Path(root) / "spool-for-plex"
    try:
        if legacy.exists() and not path.exists():
            legacy.rename(path)
    except OSError:
        pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Spoolie broker")
    parser.add_argument("--config", type=Path, default=default_app_dir() / "config.json")
    parser.add_argument("--state", type=Path, default=default_app_dir() / "state.json")
    parser.add_argument("--spool", type=Path, default=default_app_dir() / "outbox.jsonl")
    parser.add_argument("--log", type=Path, default=default_app_dir() / "spoolie.log")
    parser.add_argument("--host", default=None, help="Override the web bind address; default is loopback")
    parser.add_argument("--port", type=int, default=None, help="Override the web port")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--once", action="store_true", help="Poll the media server once and exit; useful for setup checks")
    args = parser.parse_args(argv)
    migrate_legacy_app_dir()

    setup_logging(args.log, args.verbose)
    broker = CompanionBroker(args.config, args.state, args.spool)

    def request_stop(signum, frame):
        broker.stop()

    signal.signal(signal.SIGTERM, request_stop)
    if args.host:
        broker.web_host_override = args.host
    elif os.environ.get("SPOOL_IN_DOCKER") and str(broker.config.get("web_host") or "127.0.0.1") == "127.0.0.1":
        broker.web_host_override = docker_container_bind_host()
    if args.port is not None:
        broker.config["web_port"] = args.port
    if args.once:
        events = broker.poll_plex_once()
        playback = broker.current_playback()
        if playback:
            print(f"Playback: {playback.display_title} — {playback.state} at {playback.position_label}")
        else:
            print("Playback: none")
        print(f"Forwarded events: {len(events)}")
        return 0
    broker.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
