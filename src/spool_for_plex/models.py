"""Shared data models for Spool for Plex."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


def parse_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def format_offset(milliseconds: int) -> str:
    seconds = max(0, milliseconds // 1000)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def build_spoiler_boundary(playback: Optional["PlaybackState"], now: Optional[float] = None) -> dict[str, Any]:
    """Describe the exact plot boundary a companion answer must respect."""
    if playback is None:
        return {
            "mode": "strict_no_spoilers",
            "available": False,
            "reason": "no active playback",
        }
    if now is None:
        now = playback.observed_at
    offset = playback.estimated_offset_ms(now)
    return {
        "mode": "strict_no_spoilers",
        "available": True,
        "rating_key": playback.rating_key,
        "max_plot_offset_ms": offset,
        "position_label": format_offset(offset),
        "duration_ms": playback.duration_ms,
        "percent_complete": round((offset / playback.duration_ms) * 100, 2) if playback.duration_ms else None,
        "observed_at": playback.observed_at,
        "staleness_seconds": max(0, round(now - playback.observed_at, 3)),
    }


@dataclass
class PlaybackState:
    media_type: str
    title: str
    rating_key: str
    guid: str
    state: str
    view_offset_ms: int
    duration_ms: int
    observed_at: float
    year: Optional[int] = None
    show_title: Optional[str] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None
    player_title: Optional[str] = None
    player_uuid: Optional[str] = None
    account_title: Optional[str] = None
    library_section_title: Optional[str] = None
    summary: Optional[str] = None
    content_rating: Optional[str] = None
    external_guids: dict[str, str] = field(default_factory=dict)
    key: Optional[str] = None
    art: Optional[str] = None
    thumb: Optional[str] = None
    parent_thumb: Optional[str] = None
    grandparent_thumb: Optional[str] = None
    parent_rating_key: Optional[str] = None
    grandparent_rating_key: Optional[str] = None
    credits_start_ms: Optional[int] = None
    media_source_id: Optional[str] = None
    subtitle_stream_index: Optional[int] = None

    @property
    def percent_complete(self) -> float:
        if not self.duration_ms:
            return 0.0
        return min(100.0, max(0.0, (self.view_offset_ms / self.duration_ms) * 100.0))

    @property
    def remaining_ms(self) -> int:
        return max(0, self.duration_ms - self.view_offset_ms)

    @property
    def is_episode(self) -> bool:
        return self.media_type == "episode"

    @property
    def display_title(self) -> str:
        if self.is_episode and self.show_title:
            parts = [self.show_title]
            if self.season_number is not None and self.episode_number is not None:
                parts.append(f"S{self.season_number:02d}E{self.episode_number:02d}")
            if self.title and self.title != self.show_title:
                parts.append(f"“{self.title}”")
            return " ".join(parts)
        if self.year:
            return f"{self.title} ({self.year})"
        return self.title

    @property
    def position_label(self) -> str:
        if self.duration_ms:
            return f"{format_offset(self.view_offset_ms)} of {format_offset(self.duration_ms)}"
        return format_offset(self.view_offset_ms)

    def estimated_offset_ms(self, now: float) -> int:
        """Estimate the current offset without querying Plex again."""
        if self.state != "playing":
            return self.view_offset_ms
        elapsed_ms = max(0, int((now - self.observed_at) * 1000))
        estimated = self.view_offset_ms + elapsed_ms
        if self.duration_ms:
            estimated = min(estimated, self.duration_ms)
        return estimated

    def compact_dict(self, now: Optional[float] = None) -> dict[str, Any]:
        data = asdict(self)
        data["display_title"] = self.display_title
        data["position_label"] = self.position_label
        data["percent_complete"] = round(self.percent_complete, 2)
        data["remaining_ms"] = self.remaining_ms
        if now is not None:
            estimated = self.estimated_offset_ms(now)
            data["estimated_view_offset_ms"] = estimated
            data["estimated_position_label"] = format_offset(estimated)
        return data
