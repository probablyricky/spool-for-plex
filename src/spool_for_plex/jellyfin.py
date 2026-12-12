"""Small Jellyfin server client used by the local companion broker."""

from __future__ import annotations

from .net import secure_urlopen
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from .models import PlaybackState, parse_int


class JellyfinError(RuntimeError):
    pass


def discover_jellyfin_token() -> Optional[str]:
    for name in ("JELLYFIN_API_KEY", "JELLYFIN_TOKEN", "SPOOL_MEDIA_TOKEN"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


class JellyfinClient:
    def __init__(self, base_url: str, token: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _open(self, path: str) -> tuple[bytes, str]:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            headers={
                "Accept": "application/json,image/*,*/*",
                "Authorization": 'MediaBrowser Token="' + "".join(ch for ch in self.token if ch.isalnum() or ch in "-_") + '"',
                "X-Emby-Token": self.token,
            },
        )
        try:
            with secure_urlopen(request, timeout=self.timeout) as response:
                return response.read(), response.headers.get_content_type()
        except urllib.error.HTTPError as exc:
            raise JellyfinError(f"Jellyfin returned HTTP {exc.code} at {self.base_url}") from exc
        except Exception as exc:
            raise JellyfinError(f"Could not reach Jellyfin at {self.base_url}: {exc}") from exc

    def _get_json(self, path: str) -> Any:
        raw, _content_type = self._open(path)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise JellyfinError("Jellyfin returned invalid JSON") from exc

    def get_server_identity(self) -> dict[str, str]:
        payload = self._get_json("/System/Info")
        if not isinstance(payload, dict) or not payload.get("Version") or not (payload.get("Id") or payload.get("ServerName")):
            raise JellyfinError("server did not return a valid Jellyfin identity")
        return {
            "server_id": str(payload.get("Id") or ""),
            "server_name": str(payload.get("ServerName") or ""),
            "version": str(payload.get("Version")),
        }

    def get_sessions(self) -> list[PlaybackState]:
        payload = self._get_json("/Sessions")
        if not isinstance(payload, list):
            return []
        return parse_sessions_json(payload)

    def get_art(self, path: str) -> tuple[bytes, str]:
        return self._open(path)

    def get_media_details(self, item_id: str) -> dict[str, Any]:
        safe_id = urllib.parse.quote(str(item_id), safe="")
        payload = self._get_json(f"/Items/{safe_id}")
        return parse_item_details(payload if isinstance(payload, dict) else {})

    def get_external_guids(self, item_id: str) -> dict[str, str]:
        details = self.get_media_details(item_id)
        guids = details.get("external_guids", {})
        return dict(guids) if isinstance(guids, dict) else {}

    def actor_library_items(self, actor: str, person_id: Optional[str] = None, limit: int = 8) -> list[dict[str, Any]]:
        """Return matching movies and series already in this Jellyfin library."""
        actor_name = str(actor or "").strip()[:120]
        if not actor_name and not person_id:
            return []
        if not person_id:
            query = urllib.parse.urlencode({"searchTerm": actor_name, "Limit": 8})
            payload = self._get_json("/Persons?" + query)
            people = payload.get("Items") if isinstance(payload, dict) else payload
            if not isinstance(people, list):
                return []
            exact = next(
                (person for person in people if isinstance(person, dict) and str(person.get("Name") or "").casefold() == actor_name.casefold()),
                people[0] if people and isinstance(people[0], dict) else None,
            )
            person_id = str((exact or {}).get("Id") or "")
        if not person_id:
            return []
        query = urllib.parse.urlencode(
            {
                "Recursive": "true",
                "IncludeItemTypes": "Movie,Series",
                "PersonIds": person_id,
                "Limit": int(limit),
                "Fields": "People",
            }
        )
        payload = self._get_json("/Items?" + query)
        rows = payload.get("Items") if isinstance(payload, dict) else []
        if not isinstance(rows, list):
            return []
        items = []
        for row in rows[:limit]:
            if not isinstance(row, dict) or not row.get("Id") or not row.get("Name"):
                continue
            items.append(
                {
                    "rating_key": str(row.get("Id")),
                    "title": str(row.get("Name")),
                    "year": parse_int(row.get("ProductionYear"), 0) or None,
                    "media_type": "show" if row.get("Type") == "Series" else "movie",
                    "thumb": image_path(str(row.get("Id")), "Primary"),
                }
            )
        return items

    def get_stream(self, stream_id: str) -> tuple[bytes, str]:
        """Download a text subtitle stream as SRT.

        Jellyfin addresses subtitles relative to both the item and media source,
        so metadata parsing stores those values in a compact composite stream id:
        ``item_id:media_source_id:stream_index``.
        """
        parts = str(stream_id).split(":", 2)
        if len(parts) != 3 or not all(parts):
            raise JellyfinError("invalid Jellyfin subtitle stream id")
        item_id, media_source_id, stream_index = (urllib.parse.quote(part, safe="") for part in parts)
        return self._open(f"/Videos/{item_id}/{media_source_id}/Subtitles/{stream_index}/Stream.srt")


def ticks_to_ms(value: Any) -> int:
    return parse_int(value, 0) // 10_000


def image_path(item_id: Optional[str], image_type: str, index: int = 0) -> Optional[str]:
    if not item_id:
        return None
    safe_id = urllib.parse.quote(str(item_id), safe="")
    return f"/Items/{safe_id}/Images/{urllib.parse.quote(image_type, safe='')}/{index}"


def parse_sessions_json(payload: list[dict[str, Any]], observed_at: Optional[float] = None) -> list[PlaybackState]:
    observed = time.time() if observed_at is None else observed_at
    sessions: list[PlaybackState] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        item = row.get("NowPlayingItem")
        if not isinstance(item, dict):
            continue
        play_state = row.get("PlayState") if isinstance(row.get("PlayState"), dict) else {}
        media_type = str(item.get("Type") or "unknown").lower()
        if media_type == "movie":
            normalized_type = "movie"
        elif media_type == "episode":
            normalized_type = "episode"
        else:
            normalized_type = media_type
        item_id = str(item.get("Id") or "")
        series_id = item.get("SeriesId")
        duration_ms = ticks_to_ms(item.get("RunTimeTicks"))
        position_ms = ticks_to_ms(play_state.get("PositionTicks"))
        provider_ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
        external_guids = {str(key).lower(): f"{str(key).lower()}://{value}" for key, value in provider_ids.items() if value}
        sessions.append(
            PlaybackState(
                media_type=normalized_type,
                title=str(item.get("Name") or "Unknown title"),
                rating_key=item_id,
                guid=str(item.get("Id") or ""),
                state="paused" if play_state.get("IsPaused") else "playing",
                view_offset_ms=position_ms,
                duration_ms=duration_ms,
                observed_at=observed,
                year=parse_int(item.get("ProductionYear"), 0) or None,
                show_title=item.get("SeriesName") or None,
                season_number=parse_int(item.get("ParentIndexNumber"), 0) or None,
                episode_number=parse_int(item.get("IndexNumber"), 0) or None,
                player_title=row.get("DeviceName") or row.get("Client") or None,
                player_uuid=row.get("DeviceId") or None,
                account_title=row.get("UserName") or None,
                library_section_title=item.get("CollectionType") or None,
                summary=item.get("Overview") or None,
                content_rating=item.get("OfficialRating") or None,
                external_guids=external_guids,
                key=f"/Items/{item_id}" if item_id else None,
                art=image_path(item_id, "Backdrop"),
                thumb=image_path(item_id, "Primary"),
                parent_thumb=image_path(str(item.get("ParentLogoItemId") or "") or None, "Primary"),
                grandparent_thumb=image_path(str(series_id or "") or None, "Primary"),
                parent_rating_key=item.get("SeasonId") or None,
                grandparent_rating_key=series_id or None,
                media_source_id=str(play_state.get("MediaSourceId") or item.get("MediaSourceId") or "") or None,
                subtitle_stream_index=parse_int(play_state.get("SubtitleStreamIndex"), -1) if play_state.get("SubtitleStreamIndex") is not None else None,
            )
        )
    return sessions


def parse_item_details(item: dict[str, Any]) -> dict[str, Any]:
    people = []
    for person in item.get("People") or []:
        if not isinstance(person, dict) or not person.get("Name") or person.get("Type") not in {None, "Actor"}:
            continue
        people.append(
            {
                "actor": person.get("Name"),
                "character": person.get("Role") or None,
                "person_id": person.get("Id") or None,
                "thumb": image_path(person.get("Id"), "Primary"),
            }
        )

    provider_ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), dict) else {}
    external_guids = {str(key).lower(): f"{str(key).lower()}://{value}" for key, value in provider_ids.items() if value}
    subtitle_streams = []
    media_sources = item.get("MediaSources") or []
    for source in media_sources if isinstance(media_sources, list) else []:
        streams = (source.get("MediaStreams") or []) if isinstance(source, dict) else []
        for stream in streams if isinstance(streams, list) else []:
            if not isinstance(stream, dict) or str(stream.get("Type") or "").lower() != "subtitle":
                continue
            codec = str(stream.get("Codec") or "").lower()
            source_id = str(source.get("Id") or item.get("Id") or "") if isinstance(source, dict) else str(item.get("Id") or "")
            stream_index = stream.get("Index")
            composite_id = f"{item.get('Id')}:{source_id}:{stream_index}" if item.get("Id") and source_id and stream_index is not None else None
            subtitle_streams.append(
                {
                    "id": composite_id,
                    "media_source_id": source_id or None,
                    "stream_index": stream_index,
                    "key": None,
                    "codec": codec or None,
                    "language": stream.get("Language") or None,
                    "language_code": stream.get("Language") or None,
                    "selected": bool(stream.get("IsDefault")),
                    "forced": bool(stream.get("IsForced")),
                    "hearing_impaired": bool(stream.get("IsHearingImpaired")),
                    "title": stream.get("DisplayTitle") or None,
                }
            )

    studios = item.get("Studios") or []
    studio_names = [row.get("Name") for row in studios if isinstance(row, dict) and row.get("Name")]
    return {
        "rating_key": item.get("Id") or None,
        "credits_start_ms": None,
        "key": f"/Items/{item.get('Id')}" if item.get("Id") else None,
        "type": str(item.get("Type") or "").lower() or None,
        "title": item.get("Name") or None,
        "year": parse_int(item.get("ProductionYear"), 0) or None,
        "originally_available_at": item.get("PremiereDate") or None,
        "art": image_path(item.get("Id"), "Backdrop"),
        "thumb": image_path(item.get("Id"), "Primary"),
        "parent_thumb": None,
        "grandparent_thumb": image_path(item.get("SeriesId"), "Primary"),
        "parent_rating_key": item.get("SeasonId") or None,
        "grandparent_rating_key": item.get("SeriesId") or None,
        "studio": studio_names[0] if studio_names else None,
        "tagline": (item.get("Taglines") or [None])[0] if isinstance(item.get("Taglines"), list) else None,
        "content_rating": item.get("OfficialRating") or None,
        "rating": item.get("CommunityRating") or None,
        "audience_rating": item.get("CriticRating") or None,
        "genres": list(item.get("Genres") or []),
        "directors": [p.get("Name") for p in item.get("People") or [] if isinstance(p, dict) and p.get("Type") == "Director" and p.get("Name")],
        "writers": [p.get("Name") for p in item.get("People") or [] if isinstance(p, dict) and p.get("Type") == "Writer" and p.get("Name")],
        "roles": people,
        "subtitle_streams": subtitle_streams,
        "external_guids": external_guids,
    }
