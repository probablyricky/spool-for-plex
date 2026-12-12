"""Fast local answers for questions that do not need AI reasoning."""

from __future__ import annotations

import re
import time
from typing import Any, Optional

from .models import PlaybackState, format_offset


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def requested_fact_topics(text: str) -> set[str]:
    question = normalize_question(text)
    topics: set[str] = set()
    if any(
        phrase in question
        for phrase in (
            "when was it released",
            "when was this released",
            "when did it come out",
            "when did this come out",
            "release date",
            "released",
            "what year",
        )
    ):
        topics.add("release")
    if any(
        phrase in question
        for phrase in (
            "filming location",
            "filming locations",
            "where was it filmed",
            "where was this filmed",
            "where did they film",
            "where was it shot",
            "where was this shot",
        )
    ):
        topics.add("filming_locations")
    if any(
        phrase in question
        for phrase in (
            "box office",
            "box-office",
            "how much money",
            "how much did it make",
            "how much did this make",
            "gross",
            "earnings",
            "made in theaters",
        )
    ):
        topics.add("box_office")
    if any(
        phrase in question
        for phrase in (
            "budget",
            "cost to make",
            "production cost",
            "how much did it cost",
            "how much did this cost",
        )
    ):
        topics.add("budget")
    return topics


def classify_fast_intent(text: str, callback_data: Optional[str] = None) -> Optional[str]:
    """Classify questions that can be answered locally and cheaply.

    Returning None means the broker should use the configured deeper answer lane.
    """
    if callback_data == "who_is_that":
        return "cast"
    if callback_data == "no_spoilers":
        return "no_spoilers"
    callback_intents = {
        "director": "director",
        "year": "year",
        "time_left": "progress",
        "dialogue": "recent_dialogue",
        "what_watching": "watching",
        "sensitive_content": "sensitive_content",
    }
    if callback_data in callback_intents:
        return callback_intents[callback_data]

    question = normalize_question(text)
    if not question:
        return None
    compact = question.rstrip("?!.")

    if compact in {"/progress", "progress", "time left", "how much left", "where am i"}:
        return "progress"
    if any(
        phrase in question
        for phrase in (
            "how much time left",
            "how much is left",
            "how far in",
            "how far am i",
            "what minute",
            "playback position",
            "time remaining",
        )
    ):
        return "progress"

    if compact in {"cast", "actors"}:
        return "cast"
    if compact in {"bookmarks", "marked moments", "timeline"}:
        return "bookmarks"
    if compact in {"who is that", "who's that", "who was that", "who is this"}:
        return "cast"
    if any(
        phrase in question
        for phrase in (
            "who is in this",
            "who's in this",
            "who plays",
            "who acted",
            "main cast",
            "cast of",
        )
    ):
        return "cast"

    if "sensitive content" in question or compact in {"trigger warnings", "content warnings", "content warning"}:
        return "sensitive_content"

    if compact in {"facts", "movie facts", "show facts"} or any(
        phrase in question
        for phrase in (
            "what year",
            "when was it released",
            "when was this released",
            "when did it come out",
            "when did this come out",
            "release date",
            "who directed",
            "director of",
            "who wrote",
            "written by",
            "what genre",
            "content rating",
            "how long is",
            "runtime",
        )
    ):
        return "facts"

    if any(
        phrase in question
        for phrase in (
            "my bookmarks",
            "marked moments",
            "my reactions",
            "watch journal",
            "what did i mark",
        )
    ):
        return "bookmarks"

    if compact in {"what just happened", "what did they say", "recent dialogue"} or any(
        phrase in question
        for phrase in (
            "what just happened",
            "what did they just say",
            "what did he say",
            "what did she say",
            "recent dialogue",
        )
    ):
        return "recent_dialogue"

    if compact in {"no spoilers", "strict no spoilers"} or "no spoilers" in question:
        return "no_spoilers"
    return None


def progress_answer(playback: PlaybackState, now: Optional[float] = None) -> str:
    now = time.time() if now is None else now
    offset = playback.estimated_offset_ms(now)
    remaining = max(0, playback.duration_ms - offset) if playback.duration_ms else 0
    pieces = [
        playback.display_title,
        f"{playback.state.title()} at {format_offset(offset)}",
    ]
    if playback.duration_ms:
        pieces.append(f"{format_offset(remaining)} left")
        pieces.append(f"{min(100.0, (offset / playback.duration_ms) * 100.0):.0f}% through")
    return "\n".join(pieces)


def _roles_from_details(details: dict[str, Any]) -> list[dict[str, Any]]:
    roles = details.get("roles")
    if not roles:
        roles = details.get("show_roles")
    return list(roles) if isinstance(roles, list) else []


def cast_answer(playback: PlaybackState, details: dict[str, Any], exact_person_question: bool = False) -> Optional[str]:
    roles = _roles_from_details(details)
    if not roles:
        return None
    lines = []
    for role in roles[:7]:
        actor = str(role.get("actor") or "").strip()
        character = str(role.get("character") or "").strip()
        if actor and character:
            lines.append(f"{actor} — {character}")
        elif actor:
            lines.append(actor)
    if not lines:
        return None
    intro = f"Main cast for {playback.display_title}:"
    if exact_person_question:
        intro = (
            "I can’t identify the exact person on screen without visual recognition, "
            f"but the main cast for {playback.display_title} is:"
        )
    return intro + "\n" + "\n".join(lines)


def director_answer(details: dict[str, Any]) -> str:
    directors = [str(item) for item in (details.get("directors") or [])[:3]]
    if directors:
        return "Director: " + ", ".join(directors)
    return "Media-server metadata does not list a director for this title."


def year_answer(playback: PlaybackState, details: dict[str, Any]) -> str:
    release_date = details.get("originally_available_at")
    if release_date:
        return f"Release date: {release_date}"
    year = details.get("year") or playback.year
    if year:
        return f"Release year: {year}"
    return "Media-server metadata does not list a release year for this title."


def facts_answer(playback: PlaybackState, details: dict[str, Any]) -> str:
    lines = [playback.display_title]
    year = details.get("year") or playback.year
    release_date = details.get("originally_available_at")
    if release_date:
        lines.append(f"Release date: {release_date}")
    elif year:
        lines.append(f"Year: {year}")
    if playback.duration_ms:
        lines.append(f"Runtime: {format_offset(playback.duration_ms)}")
    content_rating = details.get("content_rating") or playback.content_rating
    if content_rating:
        lines.append(f"Rated: {content_rating}")
    genres = details.get("genres") or []
    if genres:
        lines.append("Genres: " + ", ".join(str(item) for item in genres[:5]))
    directors = details.get("directors") or []
    if directors:
        lines.append("Director: " + ", ".join(str(item) for item in directors[:3]))
    writers = details.get("writers") or []
    if writers:
        lines.append("Writers: " + ", ".join(str(item) for item in writers[:3]))
    studio = details.get("studio")
    if studio:
        lines.append(f"Studio: {studio}")
    return "\n".join(lines)


def bookmarks_answer(bookmarks: list[dict[str, Any]]) -> str:
    if not bookmarks:
        return "No marked moments yet. Use Mark this moment or a reaction on the second screen while watching."
    lines = ["Recent marked moments:"]
    for item in bookmarks[:5]:
        title = item.get("display_title") or item.get("title") or "Unknown title"
        time_label = item.get("time_label") or "unknown time"
        reaction = item.get("reaction_label") or item.get("reaction")
        suffix = f" — {reaction}" if reaction else ""
        lines.append(f"{time_label}: {title}{suffix}")
    return "\n".join(lines)


def recent_dialogue_answer(playback: PlaybackState, lines: list[str], offset_ms: int) -> Optional[str]:
    if not lines:
        return None
    body = "\n".join(f"“{line}”" for line in lines)
    return (
        f"Recent dialogue context for {playback.display_title}, strictly up to "
        f"{format_offset(offset_ms)}:\n{body}"
    )


def no_spoilers_answer() -> str:
    return "Strict no-spoilers is already on. I’ll only use what is knowable up to your current playback position."
