"""Optional low-latency OpenAI-compatible fast-answer lane.

The lane works with hosted OpenAI-compatible providers or a local server such as
Ollama. It only receives playback metadata plus subtitle excerpts that already
respect the current spoiler boundary.
"""

from __future__ import annotations

from .net import secure_urlopen
import base64
import json
import urllib.request
from typing import Any, Optional

from .models import PlaybackState, format_offset


class FastAIError(RuntimeError):
    pass


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        api_key: Optional[str],
        model: str,
        timeout: float = 8.0,
        reasoning_effort: Optional[str] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.model = model
        self.timeout = timeout
        self.reasoning_effort = reasoning_effort

    def complete(self, system_prompt: str, user_prompt: str, max_tokens: int = 300) -> str:
        return self._complete_messages(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_tokens,
        )

    def complete_vision(self, system_prompt: str, user_prompt: str, jpeg_image: bytes, max_tokens: int = 180) -> str:
        image_url = "data:image/jpeg;base64," + base64.b64encode(jpeg_image).decode("ascii")
        return self._complete_messages(
            [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": image_url}},
                    ],
                },
            ],
            max_tokens=max_tokens,
            temperature=0.1,
        )

    def _complete_messages(self, messages: list[dict[str, Any]], max_tokens: int, temperature: float = 0.2) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
        )
        try:
            with secure_urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            safe_error = str(exc)
            if self.api_key:
                safe_error = safe_error.replace(self.api_key, "[fast-ai-key]")
            raise FastAIError(f"Fast AI request failed: {safe_error}") from exc
        try:
            return str(data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise FastAIError("Fast AI provider returned an unrecognized response") from exc


def _cue_lines(cues: list[dict[str, Any]], start_ms: int, end_ms: int, max_chars: int) -> list[str]:
    lines = []
    total = 0
    for cue in cues:
        cue_end = int(cue.get("end_ms") or 0)
        cue_start = int(cue.get("start_ms") or 0)
        if cue_end < start_ms or cue_start > end_ms:
            continue
        text = str(cue.get("text") or "").strip()
        if not text:
            continue
        line = f"[{format_offset(cue_start)}] {text}"
        if total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line) + 1
    return lines


def transcript_excerpt(cues: list[dict[str, Any]], offset_ms: int, mode: str, max_chars: int = 7000) -> str:
    """Build a bounded transcript excerpt using only cues before the offset."""
    bounded = [cue for cue in cues if int(cue.get("end_ms") or 0) <= offset_ms]
    if not bounded:
        return ""
    if mode in {"explain_scene", "scene", "recent"}:
        lines = _cue_lines(bounded, max(0, offset_ms - 150_000), offset_ms, min(max_chars, 2500))
    else:
        total = sum(len(str(cue.get("text") or "")) + 16 for cue in bounded)
        if total <= max_chars:
            lines = _cue_lines(bounded, 0, offset_ms, max_chars)
        else:
            midpoint = max(0, offset_ms // 2)
            lines = []
            lines.extend(_cue_lines(bounded, 0, 180_000, 1600))
            lines.append("[…middle excerpt…]")
            lines.extend(_cue_lines(bounded, max(0, midpoint - 90_000), min(offset_ms, midpoint + 90_000), 1600))
            lines.append("[…recent excerpt…]")
            lines.extend(_cue_lines(bounded, max(0, offset_ms - 420_000), offset_ms, 3600))
    return "\n".join(lines)


def build_fast_answer_prompt(
    playback: PlaybackState,
    details: dict[str, Any],
    question: str,
    transcript: str,
    offset_ms: int,
) -> tuple[str, str]:
    roles = details.get("roles") or details.get("show_roles") or []
    cast = []
    for role in roles[:10]:
        actor = role.get("actor")
        character = role.get("character")
        if actor and character:
            cast.append(f"{actor} as {character}")
        elif actor:
            cast.append(str(actor))
    system = (
        "You are the fast first-pass layer of Spool for Plex. Answer concisely using only the supplied "
        "playback metadata and spoiler-bounded subtitle excerpt. Use only actions or dialogue directly "
        "evidenced in the excerpt. Do not use outside plot knowledge, do not infer which character is speaking "
        "unless the excerpt makes it explicit, and prefer neutral descriptions over guessing names. Do not "
        "reveal anything beyond the supplied playback boundary. If the excerpt is not enough to answer "
        "accurately, output exactly INSUFFICIENT_CONTEXT and nothing else."
    )
    cast_needed = any(word in question.lower() for word in ("who", "cast", "actor", "character"))
    cast_line = f"Cast reference: {', '.join(cast) if cast else 'not available'}\n" if cast_needed else ""
    user = (
        f"Question: {question}\n\n"
        f"Playback: {playback.display_title}\n"
        f"State/position: {playback.state} at {format_offset(offset_ms)}"
        + (f" of {format_offset(playback.duration_ms)}" if playback.duration_ms else "")
        + "\n"
        f"Media type: {playback.media_type}\n"
        f"{cast_line}\n"
        "Spoiler-bounded subtitle excerpt (may omit connective scenes):\n"
        f"{transcript}\n\n"
        "Answer in at most 4 short sentences. Be explicit when the evidence is partial."
    )
    return system, user


def build_who_is_that_prompt(playback: PlaybackState, details: dict[str, Any]) -> tuple[str, str]:
    roles = details.get("roles") or details.get("show_roles") or []
    cast = []
    for role in roles[:12]:
        actor = str(role.get("actor") or "").strip()
        character = str(role.get("character") or "").strip()
        if actor and character:
            cast.append(f"{actor} as {character}")
        elif actor:
            cast.append(actor)
    system = (
        "You are the visual who-is-that layer of Spool for Plex. The user is watching a film or show and "
        "provided a frame from their current playback position. Identify only public actors/characters visible "
        "in that frame, constrained to the supplied cast reference. Do not identify private individuals. Do not "
        "claim certainty when the face, angle, lighting, or image quality is uncertain. If no cast member is "
        "visually plausible, output exactly INSUFFICIENT_CONTEXT. Never use plot knowledge beyond the frame and cast list."
    )
    user = (
        f"Playback: {playback.display_title}\n"
        f"Position: {playback.state} at {format_offset(playback.estimated_offset_ms(playback.observed_at))}\n"
        f"Cast reference: {', '.join(cast) if cast else 'not available'}\n\n"
        "Look at the image and answer in at most 2 short sentences. Use cautious wording such as 'likely' unless "
        "the visible person is unmistakable. Prefer the format: Likely ACTOR — CHARACTER."
    )
    return system, user
