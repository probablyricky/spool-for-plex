"""DoesTheDogDie API client and spoiler-safe summarization helpers."""

from __future__ import annotations

from .net import secure_urlopen
import json
import urllib.parse
import urllib.request
from typing import Any, Optional


class DTDDError(RuntimeError):
    pass


def external_id(value: str) -> str:
    return str(value).split("://", 1)[-1].strip()


class DoesTheDogDieClient:
    base_url = "https://www.doesthedogdie.com/api/v3"

    def __init__(self, api_key: str, timeout: float = 10.0):
        self.api_key = api_key
        self.timeout = timeout

    def _get(self, path: str, params: Optional[dict[str, Any]] = None) -> Any:
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        request = urllib.request.Request(
            f"{self.base_url}{path}{query}",
            headers={"X-API-KEY": self.api_key, "Accept": "application/json"},
        )
        try:
            with secure_urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            safe_error = str(exc).replace(self.api_key, "[dtdd-api-key]")
            raise DTDDError(f"DoesTheDogDie request failed: {safe_error}") from exc

    def search_items(self, query: str) -> list[dict[str, Any]]:
        return self._get("/items", {"name": query}) or []

    def search_imdb(self, imdb_id: str) -> list[dict[str, Any]]:
        return self._get("/items", {"imdb": external_id(imdb_id)}) or []

    def search_tmdb(self, tmdb_id: str) -> list[dict[str, Any]]:
        return self._get("/items", {"tmdb": external_id(tmdb_id)}) or []

    def get_item(self, item_id: int) -> dict[str, Any]:
        return self._get(f"/items/{int(item_id)}") or {}

    def get_ratings(self, item_id: int, topic_id: int) -> list[dict[str, Any]]:
        return self._get(f"/items/{int(item_id)}/ratings", {"topicId": int(topic_id)}) or []


def choose_best_item(
    items: list[dict[str, Any]],
    title: str,
    year: Optional[int] = None,
    external_guids: Optional[dict[str, str]] = None,
) -> Optional[dict[str, Any]]:
    if not items:
        return None
    normalized = title.strip().lower()
    external_guids = external_guids or {}

    def identifier_matches(item: dict[str, Any]) -> bool:
        for scheme, guid in external_guids.items():
            raw_id = guid.split("://", 1)[-1]
            accepted = {guid, raw_id}
            for key, value in item.items():
                if scheme.lower() not in key.lower():
                    continue
                if str(value).strip() in accepted:
                    return True
        return False

    def score(item: dict[str, Any]) -> tuple[int, int]:
        value = 0
        if identifier_matches(item):
            value += 30
        if str(item.get("name", "")).strip().lower() == normalized:
            value += 10
        try:
            release_year = int(item.get("releaseYear") or 0)
        except (TypeError, ValueError):
            release_year = 0
        if year is not None and release_year == year:
            value += 5
        return (value, release_year)

    best = sorted(items, key=score, reverse=True)[0]
    if identifier_matches(best) or str(best.get("name", "")).strip().lower() == normalized:
        return best
    return None


def summarize_topic_stats(item: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    """Return broad spoiler-safe warning topics ordered by confidence/votes."""
    topics = []
    for stat in item.get("topicItemStats") or []:
        yes = int(stat.get("yesSum") or 0)
        no = int(stat.get("noSum") or 0)
        total = yes + no
        if yes < 2 or yes <= no:
            continue
        confidence = "strong" if yes >= no * 3 and yes >= 5 else "mixed"
        topics.append(
            {
                "topic_id": stat.get("topicId"),
                "topic_name": stat.get("topicName"),
                "yes_votes": yes,
                "no_votes": no,
                "total_votes": total,
                "confidence": confidence,
                "comments": int(stat.get("numComments") or 0),
            }
        )
    return sorted(topics, key=lambda topic: (topic["yes_votes"], topic["total_votes"]), reverse=True)[:limit]


def ratings_for_episode(ratings: list[dict[str, Any]], season: int, episode: int) -> list[dict[str, Any]]:
    """Filter detailed ratings to a TV season/episode when indexes are present."""
    matched = []
    for rating in ratings:
        index1 = int(rating.get("index1") or -1)
        index2 = int(rating.get("index2") or -1)
        if index1 == int(season) and index2 == int(episode):
            matched.append(rating)
    return matched
