"""Media-server client factory for Plex and Jellyfin."""

from __future__ import annotations

import ipaddress
import os
import urllib.parse
from typing import Any, Optional

from .jellyfin import JellyfinClient, discover_jellyfin_token
from .plex import PlexClient, discover_plex_token


class MediaConfigurationError(ValueError):
    pass


class UnavailableMediaClient:
    """Placeholder used before first-run setup has configured a media server."""

    server_type = "unconfigured"

    def get_sessions(self) -> list[Any]:
        return []

    def get_art(self, path: str) -> tuple[bytes, str]:
        raise MediaConfigurationError("media server is not configured yet")

    def get_media_details(self, rating_key: str) -> dict[str, Any]:
        return {}

    def get_external_guids(self, rating_key: str) -> dict[str, str]:
        return {}


def normalize_server_type(value: Any) -> str:
    server_type = str(value or "plex").strip().lower()
    aliases = {"jelly fish": "jellyfin", "jellyfin": "jellyfin", "plex": "plex"}
    if server_type not in aliases:
        raise MediaConfigurationError("media server type must be Plex or Jellyfin")
    return aliases[server_type]



def private_or_local_hostname(hostname: str) -> bool:
    normalized = hostname.strip().lower().strip("[]")
    if normalized in {"localhost", "host.docker.internal"} or normalized.endswith((".local", ".lan", ".internal", ".ts.net")) or "." not in normalized:
        return True
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    if address.is_loopback or address.is_private or address.is_link_local:
        return True
    if address.version == 4:
        first, second = address.packed[0], address.packed[1]
        return first == 100 and 64 <= second < 128  # Tailscale/CGNAT range
    return False


def validate_server_url(value: Any) -> str:
    raw = str(value or "").strip()
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise MediaConfigurationError("server URL must start with http:// or https://")
    if parsed.username or parsed.password:
        raise MediaConfigurationError("do not put credentials in the server URL")
    if parsed.fragment or parsed.query:
        raise MediaConfigurationError("server URL must not contain a query string or fragment")
    if parsed.scheme == "http" and not private_or_local_hostname(parsed.hostname):
        raise MediaConfigurationError("use https:// when the media server is outside your local network")
    if parsed.path not in {"", "/"}:
        raise MediaConfigurationError("server URL should be the server root, not an API path")
    return raw.rstrip("/")


def media_token_from_environment(server_type: str) -> Optional[str]:
    generic = os.environ.get("SPOOL_MEDIA_TOKEN")
    if generic and generic.strip():
        return generic.strip()
    if normalize_server_type(server_type) == "jellyfin":
        return discover_jellyfin_token()
    return discover_plex_token()


def create_media_client(server_type: Any, server_url: Any, token: Optional[str]):
    kind = normalize_server_type(server_type)
    url = validate_server_url(server_url)
    if not token or not str(token).strip():
        return UnavailableMediaClient()
    clean_token = str(token).strip()
    if kind == "jellyfin":
        return JellyfinClient(url, clean_token)
    return PlexClient(url, clean_token)


def client_from_config(config: dict[str, Any]):
    server_type = config.get("media_server_type") or "plex"
    server_url = config.get("media_server_url") or config.get("plex_base_url") or "http://127.0.0.1:32400"
    token = config.get("media_server_token") or media_token_from_environment(server_type)
    return create_media_client(server_type, server_url, token)
