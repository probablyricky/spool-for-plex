"""Telegram Bot API helpers."""

from __future__ import annotations

from .net import secure_urlopen
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional


class TelegramError(RuntimeError):
    pass


@dataclass
class TelegramInteraction:
    update_id: int
    interaction_type: str  # message or callback_query
    chat_id: int
    user_id: int
    username: Optional[str]
    display_name: str
    text: str
    message_id: Optional[int] = None
    callback_query_id: Optional[str] = None
    callback_data: Optional[str] = None
    voice_file_id: Optional[str] = None
    unsupported_kind: Optional[str] = None

    def compact_dict(self) -> dict[str, Any]:
        return {
            "update_id": self.update_id,
            "interaction_type": self.interaction_type,
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "username": self.username,
            "display_name": self.display_name,
            "text": self.text,
            "message_id": self.message_id,
            "callback_query_id": self.callback_query_id,
            "callback_data": self.callback_data,
            "voice_file_id": self.voice_file_id,
            "unsupported_kind": self.unsupported_kind,
        }


def _display_name(user: dict[str, Any]) -> str:
    parts = [user.get("first_name") or "", user.get("last_name") or ""]
    name = " ".join(part for part in parts if part).strip()
    return name or user.get("username") or str(user.get("id", "unknown"))


def extract_interaction(update: dict[str, Any]) -> Optional[TelegramInteraction]:
    update_id = int(update.get("update_id", 0))
    message = update.get("message")
    if message:
        user = message.get("from") or {}
        chat = message.get("chat") or {}
        voice = message.get("voice") or message.get("audio") or {}
        text = message.get("text") or message.get("caption") or ""
        return TelegramInteraction(
            update_id=update_id,
            interaction_type="message",
            chat_id=int(chat.get("id", 0)),
            user_id=int(user.get("id", 0)),
            username=user.get("username"),
            display_name=_display_name(user),
            text=text,
            message_id=message.get("message_id"),
            voice_file_id=voice.get("file_id") or None,
            unsupported_kind=None if text or voice else "media_or_empty_message",
        )

    callback = update.get("callback_query")
    if callback:
        user = callback.get("from") or {}
        message = callback.get("message") or {}
        chat = message.get("chat") or {}
        return TelegramInteraction(
            update_id=update_id,
            interaction_type="callback_query",
            chat_id=int(chat.get("id", 0)),
            user_id=int(user.get("id", 0)),
            username=user.get("username"),
            display_name=_display_name(user),
            text=callback.get("data") or "",
            message_id=message.get("message_id"),
            callback_query_id=callback.get("id"),
            callback_data=callback.get("data") or "",
        )
    return None


class TelegramClient:
    def __init__(self, token: str, timeout: float = 35.0):
        self.token = token
        self.timeout = timeout
        self.base_url = "https://api.telegram.org"

    def api(self, method: str, payload: Optional[dict[str, Any]] = None, timeout: Optional[float] = None) -> dict[str, Any]:
        body = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        url = f"{self.base_url}/bot{urllib.parse.quote(self.token, safe=':')}/{method}"
        request = urllib.request.Request(url, data=body, headers=headers)
        try:
            with secure_urlopen(request, timeout=timeout or self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            safe_error = str(exc).replace(self.token, "[telegram-token]")
            raise TelegramError(f"Telegram API call {method} failed: {safe_error}") from exc
        if not data.get("ok"):
            raise TelegramError(f"Telegram API call {method} returned an error: {data.get('description', 'unknown')}")
        return data.get("result")

    def get_updates(self, offset: Optional[int], timeout_seconds: int = 25) -> list[dict[str, Any]]:
        return self.api(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout_seconds,
                "allowed_updates": ["message", "callback_query"],
            },
            timeout=timeout_seconds + 10,
        ) or []

    def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: Optional[dict[str, Any]] = None,
        reply_to_message_id: Optional[int] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if reply_to_message_id:
            payload["reply_to_message_id"] = reply_to_message_id
        return self.api("sendMessage", payload)

    def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        try:
            self.api("sendChatAction", {"chat_id": chat_id, "action": action}, timeout=5)
        except TelegramError:
            pass

    def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None) -> None:
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        self.api("answerCallbackQuery", payload, timeout=5)


def companion_keyboard() -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "Recap", "callback_data": "recap"},
                {"text": "Explain scene", "callback_data": "explain_scene"},
            ],
            [
                {"text": "Who is that?", "callback_data": "who_is_that"},
                {"text": "What did they say?", "callback_data": "dialogue"},
            ],
            [
                {"text": "Director", "callback_data": "director"},
                {"text": "Year", "callback_data": "year"},
            ],
            [
                {"text": "Time left", "callback_data": "time_left"},
                {"text": "Filming locations", "callback_data": "filming_locations"},
            ],
            [
                {"text": "Sensitive content?", "callback_data": "sensitive_content"},
            ],
        ]
    }
