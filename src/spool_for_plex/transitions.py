"""Playback transition detection.

The broker uses this module to keep continuous telemetry local. Only meaningful
transitions can be forwarded without costly progress-heartbeat sessions.
"""

from __future__ import annotations

from dataclasses import replace
import time
from typing import Any, Optional

from .models import PlaybackState, build_spoiler_boundary


def clone_state(state: Optional[PlaybackState]) -> Optional[PlaybackState]:
    return replace(state) if state is not None else None


ACTIVE_STATES = {"playing", "paused", "buffering"}


def is_active(session: Optional[PlaybackState]) -> bool:
    return session is not None and session.state in ACTIVE_STATES


class PlaybackTransitionDetector:
    def __init__(
        self,
        seek_threshold_ms: int = 45_000,
        near_end_percent: float = 92.0,
        near_end_remaining_ms: int = 10 * 60 * 1000,
        finished_percent: float = 90.0,
        finished_remaining_ms: int = 2 * 60 * 1000,
    ):
        self.seek_threshold_ms = seek_threshold_ms
        self.near_end_percent = near_end_percent
        self.near_end_remaining_ms = near_end_remaining_ms
        self.finished_percent = finished_percent
        self.finished_remaining_ms = finished_remaining_ms
        self.previous: Optional[PlaybackState] = None
        self._near_end_sent_for: set[str] = set()

    def observe(self, current: Optional[PlaybackState]) -> list[dict[str, Any]]:
        previous = self.previous
        events: list[dict[str, Any]] = []

        if not is_active(previous) and is_active(current):
            events.append(self._event("media_started", current, previous))
        elif is_active(previous) and not is_active(current):
            assert previous is not None
            if self._looks_finished(previous):
                events.append(self._event("media_finished", current, previous))
            else:
                events.append(self._event("media_stopped", current, previous))
        elif is_active(previous) and is_active(current):
            assert previous is not None and current is not None
            if previous.rating_key != current.rating_key:
                if self._looks_finished(previous):
                    events.append(self._event("media_finished", current, previous))
                events.append(self._event("media_changed", current, previous))
            else:
                if previous.state != current.state:
                    if current.state == "paused":
                        events.append(self._event("media_paused", current, previous))
                    elif current.state == "playing" and previous.state == "paused":
                        events.append(self._event("media_resumed", current, previous))
                    else:
                        events.append(self._event("playback_state_changed", current, previous))

                seek_kind = self._detect_seek(previous, current)
                if seek_kind:
                    events.append(self._event(seek_kind, current, previous))

                if self._is_near_end(current) and current.rating_key not in self._near_end_sent_for:
                    self._near_end_sent_for.add(current.rating_key)
                    events.append(self._event("near_end", current, previous))

        self.previous = clone_state(current) if is_active(current) else None
        return events

    def _looks_finished(self, state: PlaybackState) -> bool:
        return (
            state.percent_complete >= self.finished_percent
            or state.remaining_ms <= self.finished_remaining_ms
        )

    def _is_near_end(self, state: PlaybackState) -> bool:
        if not state.duration_ms:
            return False
        if state.credits_start_ms and state.view_offset_ms >= state.credits_start_ms:
            return True
        return (
            state.percent_complete >= self.near_end_percent
            or state.remaining_ms <= self.near_end_remaining_ms
        )

    def _detect_seek(self, previous: PlaybackState, current: PlaybackState) -> Optional[str]:
        if previous.state not in ACTIVE_STATES or current.state not in ACTIVE_STATES:
            return None
        expected = previous.estimated_offset_ms(current.observed_at)
        delta = current.view_offset_ms - expected
        if abs(delta) < self.seek_threshold_ms:
            return None
        return "seek_forward" if delta > 0 else "seek_backward"

    def _event(
        self,
        kind: str,
        current: Optional[PlaybackState],
        previous: Optional[PlaybackState],
    ) -> dict[str, Any]:
        basis = (
            previous
            if kind in {"media_finished", "media_stopped"} and previous
            else current or previous
        )
        rating_key = basis.rating_key if basis else "none"
        offset = basis.view_offset_ms if basis else 0
        return {
            "kind": "playback_event",
            "event": kind,
            "dedup_key": f"{kind}:{rating_key}:{offset // 30_000}",
            "playback": current.compact_dict() if current else None,
            "previous_playback": previous.compact_dict() if previous else None,
            "spoiler_boundary": build_spoiler_boundary(basis, now=time.time()),
        }
