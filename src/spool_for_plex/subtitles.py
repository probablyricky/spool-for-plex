"""Minimal SRT/WebVTT parsing for spoiler-safe local playback context."""

from __future__ import annotations

import html
import re
from typing import Any, Optional

_TIME_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")
_TAG_RE = re.compile(r"<[^>]+>")
_BRACKETED_NOISE_RE = re.compile(r"\[(?:music|applause|laughter|noise|sound|sfx)[^\]]*\]", re.IGNORECASE)


def parse_timestamp_ms(value: str) -> Optional[int]:
    match = _TIME_RE.search(value.strip())
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4).ljust(3, "0")[:3])
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def clean_subtitle_text(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    text = text.replace("\u200b", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_ass_timestamp_ms(value: str) -> Optional[int]:
    match = re.search(r"(\d+):(\d{2}):(\d{2})\.(\d{2})", value.strip())
    if not match:
        return None
    hours, minutes, seconds, centiseconds = (int(part) for part in match.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + centiseconds * 10


def parse_ass_subtitles(text: str) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    for line in text.split("\n"):
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        start_ms = parse_ass_timestamp_ms(parts[1])
        end_ms = parse_ass_timestamp_ms(parts[2])
        if start_ms is None or end_ms is None or end_ms <= start_ms:
            continue
        raw_text = re.sub(r"\{[^}]+\}", "", parts[9]).replace("\\N", " ").replace("\\n", " ")
        cleaned = clean_subtitle_text(raw_text)
        if cleaned:
            cues.append({"start_ms": start_ms, "end_ms": end_ms, "text": cleaned})
    cues.sort(key=lambda cue: (cue["start_ms"], cue["end_ms"]))
    return cues


def parse_subtitles(data: bytes) -> list[dict[str, Any]]:
    """Parse ordinary SRT, WebVTT, or ASS/SSA bytes into cue dictionaries.

    Unsupported or image-based subtitle formats return an empty list. The SRT/VTT
    parser intentionally scans for timing lines instead of depending on a strict
    file header because Plex can serve either format with sparse metadata.
    """
    text = data.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    if "Dialogue:" in text and "[Events]" in text:
        return parse_ass_subtitles(text)
    cues: list[dict[str, Any]] = []
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if "-->" not in line:
            index += 1
            continue
        start_text, end_text = line.split("-->", 1)
        start_ms = parse_timestamp_ms(start_text)
        end_ms = parse_timestamp_ms(end_text)
        if start_ms is None or end_ms is None or end_ms <= start_ms:
            index += 1
            continue
        index += 1
        text_lines = []
        while index < len(lines) and lines[index].strip():
            text_lines.append(lines[index].strip())
            index += 1
        cleaned = clean_subtitle_text(" ".join(text_lines))
        if cleaned:
            cues.append({"start_ms": start_ms, "end_ms": end_ms, "text": cleaned})
        index += 1
    cues.sort(key=lambda cue: (cue["start_ms"], cue["end_ms"]))
    return cues


def cues_through(cues: list[dict[str, Any]], offset_ms: int) -> list[dict[str, Any]]:
    """Return only cues that end at or before the spoiler boundary."""
    return [cue for cue in cues if int(cue["end_ms"]) <= offset_ms]


def recent_dialogue_lines(
    cues: list[dict[str, Any]],
    offset_ms: int,
    window_ms: int = 90_000,
    max_lines: int = 6,
    max_chars: int = 420,
) -> list[str]:
    """Return a compact tail of dialogue strictly before the playback boundary."""
    start_window = max(0, offset_ms - window_ms)
    selected = [
        cue
        for cue in cues
        if int(cue["end_ms"]) <= offset_ms and int(cue["end_ms"]) >= start_window
    ]
    lines: list[str] = []
    for cue in selected:
        text = _BRACKETED_NOISE_RE.sub("", str(cue["text"])).strip()
        text = re.sub(r"\s+", " ", text)
        if text and (not lines or lines[-1] != text):
            lines.append(text)
    compact: list[str] = []
    total = 0
    for line in reversed(lines[-max_lines:]):
        remaining = max_chars - total
        if remaining <= 0:
            break
        compact.insert(0, line[: remaining - 1] + "…" if len(line) > remaining else line)
        total += len(compact[0]) + 1
    return compact
