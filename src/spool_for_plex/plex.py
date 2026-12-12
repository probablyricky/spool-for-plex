"""Small Plex server client used by the local companion broker."""

from __future__ import annotations

from .net import secure_urlopen
import json
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Optional

from .models import PlaybackState, parse_int


class PlexError(RuntimeError):
    pass


def _extract_token_text(raw: str) -> Optional[str]:
    text = raw.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        for key in ("token", "LocalAdminToken", "localAdminToken", "plexToken"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None
    if text.startswith("<"):
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            return None
        for key in ("token", "localAdminToken", "plexToken"):
            value = root.attrib.get(key)
            if value:
                return value.strip()
        return None
    # The normal .LocalAdminToken format is treated as opaque secret text.
    # Keep the whole file contents except surrounding whitespace.
    return text


def discover_plex_token(extra_paths: Iterable[Path] = ()) -> Optional[str]:
    """Find a local Plex admin token without printing or logging it."""
    env_token = os.environ.get("PLEX_TOKEN") or os.environ.get("X_PLEX_TOKEN")
    if env_token and env_token.strip():
        return env_token.strip()

    home = Path.home()
    candidates = [
        home / "Library" / "Application Support" / "Plex Media Server" / ".LocalAdminToken",
        home / "Library" / "Application Support" / "PlexMediaServer" / ".LocalAdminToken",
        Path("/var/lib/plexmediaserver/Library/Application Support/Plex Media Server/.LocalAdminToken"),
    ]
    candidates.extend(extra_paths)
    for path in candidates:
        try:
            if path.is_file():
                token = _extract_token_text(path.read_text(encoding="utf-8", errors="replace"))
                if token:
                    return token
        except (OSError, UnicodeError):
            continue
    return None


class PlexClient:
    def __init__(self, base_url: str, token: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _open(self, path: str) -> tuple[bytes, str]:
        url = f"{self.base_url}{path}"
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/xml,image/*,*/*", "X-Plex-Token": self.token},
        )
        try:
            with secure_urlopen(request, timeout=self.timeout) as response:
                return response.read(), response.headers.get_content_type()
        except Exception as exc:  # network errors vary by Python/macOS version
            raise PlexError(f"Could not reach Plex at {self.base_url}: {exc}") from exc

    def _get(self, path: str) -> bytes:
        return self._open(path)[0]

    def get_server_identity(self) -> dict[str, str]:
        try:
            root = ET.fromstring(self._get("/identity"))
        except ET.ParseError as exc:
            raise PlexError("Plex returned invalid identity XML") from exc
        if root.tag != "MediaContainer" or not root.attrib.get("machineIdentifier") or not root.attrib.get("version"):
            raise PlexError("server did not return a valid Plex identity")
        return {
            "machine_identifier": str(root.attrib.get("machineIdentifier")),
            "version": str(root.attrib.get("version")),
        }

    def get_sessions_xml(self) -> bytes:
        return self._get("/status/sessions")

    def get_sessions(self) -> list[PlaybackState]:
        return parse_sessions_xml(self.get_sessions_xml())

    def get_art(self, path: str) -> tuple[bytes, str]:
        return self._open(path)

    def get_media_details(self, rating_key: str) -> dict[str, object]:
        path = "/library/metadata/" + urllib.parse.quote(str(rating_key), safe="")
        return parse_metadata_xml(self._get(path))

    def get_stream(self, stream_id: str) -> tuple[bytes, str]:
        path = "/library/streams/" + urllib.parse.quote(str(stream_id), safe="")
        return self._open(path)

    def actor_library_items(self, actor: str, person_id: Optional[str] = None, limit: int = 8) -> list[dict[str, Any]]:
        """Return matching movies and shows already in this Plex library."""
        if not person_id:
            return []
        safe_person = urllib.parse.quote(str(person_id), safe="")
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for media_type in ("1", "2"):
            path = f"/library/all?type={media_type}&actor={safe_person}"
            try:
                root = ET.fromstring(self._get(path))
            except ET.ParseError:
                continue
            for node in list(root):
                if node.tag not in {"Video", "Directory"}:
                    continue
                rating_key = str(node.attrib.get("ratingKey") or node.attrib.get("key") or "")
                title = str(node.attrib.get("title") or "").strip()
                if not rating_key or not title or rating_key in seen:
                    continue
                seen.add(rating_key)
                items.append(
                    {
                        "rating_key": rating_key,
                        "title": title,
                        "year": parse_int(node.attrib.get("year"), 0) or None,
                        "media_type": "show" if node.attrib.get("type") == "show" else "movie",
                        "thumb": node.attrib.get("thumb") or node.attrib.get("art") or None,
                    }
                )
                if len(items) >= limit:
                    return items
        return items

    def get_external_guids(self, rating_key: str) -> dict[str, str]:
        details = self.get_media_details(rating_key)
        guids = details.get("external_guids", {})
        return dict(guids) if isinstance(guids, dict) else {}


def parse_metadata_xml(xml_bytes: bytes) -> dict[str, Any]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise PlexError(f"Plex returned invalid metadata XML: {exc}") from exc
    video = root.find(".//Video")
    if video is None:
        video = root.find(".//Directory")
    if video is None:
        return {}

    def tags(name: str) -> list[str]:
        values = []
        for node in video.findall(name):
            value = node.attrib.get("tag")
            if value:
                values.append(value)
        return values

    roles = []
    for node in video.findall("Role"):
        actor = node.attrib.get("tag")
        if not actor:
            continue
        roles.append(
            {
                "actor": actor,
                "character": node.attrib.get("role") or None,
                "thumb": node.attrib.get("thumb") or None,
                "person_id": node.attrib.get("id") or (urllib.parse.parse_qs(node.attrib.get("filter", "")).get("actor", [None])[0]),
            }
        )

    subtitle_streams = []
    for node in video.iter():
        if node.tag.split("}", 1)[-1] != "Stream" or node.attrib.get("streamType") != "3":
            continue
        stream_id = node.attrib.get("id")
        if not stream_id:
            continue
        subtitle_streams.append(
            {
                "id": stream_id,
                "key": node.attrib.get("key") or None,
                "codec": (node.attrib.get("codec") or node.attrib.get("format") or "").lower() or None,
                "language": node.attrib.get("language") or node.attrib.get("languageCode") or None,
                "language_code": node.attrib.get("languageCode") or None,
                "selected": node.attrib.get("selected") in {"1", "true", "True"},
                "forced": node.attrib.get("forced") in {"1", "true", "True"},
                "hearing_impaired": node.attrib.get("hearingImpaired") in {"1", "true", "True"},
                "title": node.attrib.get("title") or node.attrib.get("displayTitle") or None,
            }
        )

    external_guids: dict[str, str] = {}
    for guid_node in video.findall("Guid"):
        guid_id = guid_node.attrib.get("id", "")
        if "://" in guid_id:
            external_guids[guid_id.split("://", 1)[0]] = guid_id

    credits_start_ms = None
    for node in video.iter():
        if node.tag.split("}", 1)[-1].lower() != "marker":
            continue
        marker_type = (node.attrib.get("type") or "").lower()
        if "credit" not in marker_type:
            continue
        raw_start = (
            node.attrib.get("startTimeOffset")
            or node.attrib.get("start_time_offset")
            or node.attrib.get("start")
        )
        parsed_start = parse_int(raw_start, 0)
        if parsed_start:
            credits_start_ms = parsed_start
            break

    return {
        "rating_key": video.attrib.get("ratingKey") or None,
        "credits_start_ms": credits_start_ms,
        "key": video.attrib.get("key") or None,
        "type": video.attrib.get("type") or None,
        "title": video.attrib.get("title") or None,
        "year": parse_int(video.attrib.get("year"), 0) or None,
        "originally_available_at": video.attrib.get("originallyAvailableAt") or None,
        "art": video.attrib.get("art") or None,
        "thumb": video.attrib.get("thumb") or None,
        "parent_thumb": video.attrib.get("parentThumb") or None,
        "grandparent_thumb": video.attrib.get("grandparentThumb") or None,
        "parent_rating_key": video.attrib.get("parentRatingKey") or None,
        "grandparent_rating_key": video.attrib.get("grandparentRatingKey") or None,
        "studio": video.attrib.get("studio") or None,
        "tagline": video.attrib.get("tagline") or None,
        "content_rating": video.attrib.get("contentRating") or None,
        "rating": video.attrib.get("rating") or None,
        "audience_rating": video.attrib.get("audienceRating") or None,
        "genres": tags("Genre"),
        "directors": tags("Director"),
        "writers": tags("Writer"),
        "roles": roles,
        "subtitle_streams": subtitle_streams,
        "external_guids": external_guids,
    }


def parse_sessions_xml(xml_bytes: bytes, observed_at: Optional[float] = None) -> list[PlaybackState]:
    observed = time.time() if observed_at is None else observed_at
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise PlexError(f"Plex returned invalid session XML: {exc}") from exc

    sessions: list[PlaybackState] = []
    for video in root.findall(".//Video"):
        player = video.find("Player")
        user = video.find("User")
        media_type = video.attrib.get("type", "unknown")
        title = video.attrib.get("title", "Unknown title")
        year = parse_int(video.attrib.get("year"), 0) or None
        season = parse_int(video.attrib.get("parentIndex"), 0) or None
        episode = parse_int(video.attrib.get("index"), 0) or None
        external_guids: dict[str, str] = {}
        for guid_node in video.findall("Guid"):
            guid_id = guid_node.attrib.get("id", "")
            if "://" in guid_id:
                scheme = guid_id.split("://", 1)[0]
                external_guids[scheme] = guid_id
        sessions.append(
            PlaybackState(
                media_type=media_type,
                title=title,
                rating_key=video.attrib.get("ratingKey", ""),
                guid=video.attrib.get("guid", ""),
                state=(player.attrib.get("state", "unknown") if player is not None else "unknown"),
                view_offset_ms=parse_int(video.attrib.get("viewOffset"), 0),
                duration_ms=parse_int(video.attrib.get("duration"), 0),
                observed_at=observed,
                year=year,
                show_title=video.attrib.get("grandparentTitle") or None,
                season_number=season,
                episode_number=episode,
                player_title=player.attrib.get("title") if player is not None else None,
                player_uuid=(
                    player.attrib.get("uuid") or player.attrib.get("machineIdentifier")
                    if player is not None
                    else None
                ),
                account_title=user.attrib.get("title") if user is not None else None,
                library_section_title=video.attrib.get("librarySectionTitle") or None,
                summary=video.attrib.get("summary") or None,
                content_rating=video.attrib.get("contentRating") or None,
                external_guids=external_guids,
                key=video.attrib.get("key") or None,
                art=video.attrib.get("art") or None,
                thumb=video.attrib.get("thumb") or None,
                parent_thumb=video.attrib.get("parentThumb") or None,
                grandparent_thumb=video.attrib.get("grandparentThumb") or None,
                parent_rating_key=video.attrib.get("parentRatingKey") or None,
                grandparent_rating_key=video.attrib.get("grandparentRatingKey") or None,
            )
        )
    return sessions


def choose_primary_session(
    sessions: list[PlaybackState],
    preferred_account_title: Optional[str] = None,
    restrict_to_preferred_account: bool = False,
) -> Optional[PlaybackState]:
    if not sessions:
        return None
    candidates = sessions
    if preferred_account_title:
        preferred = preferred_account_title.casefold()
        matched = [s for s in sessions if (s.account_title or "").casefold() == preferred]
        if restrict_to_preferred_account:
            candidates = matched
        elif matched:
            candidates = matched
    if not candidates:
        return None

    def priority(session: PlaybackState) -> tuple[int, float]:
        state_rank = {"playing": 3, "paused": 2, "buffering": 1}.get(session.state, 0)
        return (state_rank, session.observed_at)

    return sorted(candidates, key=priority, reverse=True)[0]
