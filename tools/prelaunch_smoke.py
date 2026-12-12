#!/usr/bin/env python3
"""One-command live Plex/Jellyfin pre-launch smoke check.

The check uses the same validated media clients as the app. It never prints
media-server tokens and treats live server responses as untrusted input.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys
import time
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spool_for_plex.media import (  # noqa: E402
    MediaConfigurationError,
    create_media_client,
    media_token_from_environment,
    normalize_server_type,
    validate_server_url,
)
from spool_for_plex.plex import choose_primary_session  # noqa: E402
from spool_for_plex.web import validate_art_path  # noqa: E402


class SmokeConfigurationError(ValueError):
    pass


def _check(status: str, name: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": status, "detail": detail}


def load_config(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SmokeConfigurationError(f"could not read config file: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SmokeConfigurationError("config file is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise SmokeConfigurationError("config file must contain a JSON object")
    return payload


def config_permission_warning(path: Path) -> Optional[str]:
    if os.name == "nt":
        return None
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        return None
    if mode & 0o077:
        return "config file is readable by group/other; run chmod 600 on it"
    return None


def default_server_url(server_type: str) -> str:
    return "http://127.0.0.1:8096" if normalize_server_type(server_type) == "jellyfin" else "http://127.0.0.1:32400"


def explicit_media_token_from_environment(server_type: str) -> Optional[str]:
    generic = os.environ.get("SPOOL_MEDIA_TOKEN")
    if generic and generic.strip():
        return generic.strip()
    names = ("JELLYFIN_API_KEY", "JELLYFIN_TOKEN") if normalize_server_type(server_type) == "jellyfin" else ("PLEX_TOKEN", "X_PLEX_TOKEN")
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def resolve_settings(args: argparse.Namespace) -> tuple[str, str, str, list[str]]:
    warnings: list[str] = []
    config: dict[str, Any] = {}
    if args.config:
        config_path = Path(args.config).expanduser()
        config = load_config(config_path)
        permission_warning = config_permission_warning(config_path)
        if permission_warning:
            warnings.append(permission_warning)

    if args.server_type:
        server_type = normalize_server_type(args.server_type)
    else:
        server_type = normalize_server_type(config.get("media_server_type") or "plex")
    server_url = args.server_url or config.get("media_server_url") or config.get("plex_base_url")
    if not server_url:
        server_url = default_server_url(server_type)
    server_url = validate_server_url(server_url)

    try:
        config_type = normalize_server_type(config.get("media_server_type") or "plex")
        config_url = config.get("media_server_url") or config.get("plex_base_url")
        if not config_url:
            config_url = default_server_url(config_type)
        same_config_target = bool(config) and server_type == config_type and server_url == validate_server_url(config_url)
    except (SmokeConfigurationError, MediaConfigurationError):
        same_config_target = False

    target_is_default = server_url == default_server_url(server_type)
    allow_local_discovery = same_config_target or target_is_default
    config_token = config.get("media_server_token") if same_config_target else None
    if allow_local_discovery:
        token = config_token or media_token_from_environment(server_type)
    else:
        token = config_token or explicit_media_token_from_environment(server_type)
    if not token or not str(token).strip():
        raise SmokeConfigurationError(
            "no media-server token found; set SPOOL_MEDIA_TOKEN, use the server-specific token environment variable, or pass --config"
        )
    return server_type, server_url, str(token).strip(), warnings


def _safe_detail(value: Any, limit: int = 140) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def run_smoke(
    client: Any,
    server_type: str,
    allow_idle: bool = False,
    preferred_account: Optional[str] = None,
    strict_account: bool = False,
) -> dict[str, Any]:
    checks: list[dict[str, str]] = []
    started = time.time()
    playback = None
    details: dict[str, Any] = {}

    try:
        identity = client.get_server_identity()
        version = str(identity.get("version") or "") if isinstance(identity, dict) else ""
        if not version:
            raise ValueError("identity response did not include a server version")
        checks.append(_check("pass", "server identity", f"valid {server_type} server identity, version {version}"))
    except Exception as exc:
        checks.append(_check("fail", "server identity", f"server identity check failed: {_safe_detail(exc)}"))
        return {
            "ok": False,
            "server_type": server_type,
            "elapsed_seconds": round(time.time() - started, 3),
            "checks": checks,
        }

    try:
        sessions = client.get_sessions()
    except Exception as exc:
        checks.append(_check("fail", "connect and authenticate", f"media server request failed: {_safe_detail(exc)}"))
        return {
            "ok": False,
            "server_type": server_type,
            "elapsed_seconds": round(time.time() - started, 3),
            "checks": checks,
        }
    if not isinstance(sessions, list):
        checks.append(_check("fail", "connect and authenticate", "server returned an unexpected sessions payload"))
        sessions = []
    else:
        checks.append(_check("pass", "connect and authenticate", "server accepted the token and returned sessions"))

    playback = choose_primary_session(sessions, preferred_account, strict_account)
    if playback is None:
        status = "warn" if allow_idle else "fail"
        detail = "no active playback; start a movie or episode, then rerun" if not allow_idle else "no active playback; idle mode allowed"
        checks.append(_check(status, "active playback", detail))
    else:
        checks.append(
            _check(
                "pass",
                "active playback",
                f"{playback.display_title} is {playback.state} at {playback.position_label}",
            )
        )

    if playback is not None:
        shape_errors = []
        if not playback.rating_key:
            shape_errors.append("missing item id")
        if playback.state not in {"playing", "paused", "stopped"}:
            shape_errors.append(f"unexpected state {playback.state!r}")
        if playback.duration_ms <= 0:
            shape_errors.append("missing positive duration")
        if playback.view_offset_ms < 0:
            shape_errors.append("negative playback position")
        if playback.duration_ms and playback.view_offset_ms > playback.duration_ms + 60_000:
            shape_errors.append("playback position is far beyond duration")
        if shape_errors:
            checks.append(_check("fail", "playback payload shape", "; ".join(shape_errors)))
        else:
            checks.append(_check("pass", "playback payload shape", "title, progress, duration, and item id parsed"))

        try:
            details = client.get_media_details(playback.rating_key)
            if not isinstance(details, dict):
                details = {}
            checks.append(_check("pass", "metadata lookup", "media item details loaded"))
        except Exception as exc:
            checks.append(_check("fail", "metadata lookup", f"metadata request failed: {_safe_detail(exc)}"))

        art_path = details.get("art") or details.get("thumb") or playback.art or playback.thumb or playback.grandparent_thumb
        if not art_path:
            checks.append(_check("warn", "artwork proxy source", "no artwork path in live metadata; UI fallback will be used"))
        else:
            try:
                safe_path = validate_art_path(str(art_path))
                image, content_type = client.get_art(safe_path)
                if not image or not str(content_type).startswith("image/"):
                    checks.append(_check("warn", "artwork fetch", "server did not return image bytes; UI fallback may be used"))
                else:
                    checks.append(_check("pass", "artwork fetch", f"artwork loaded as {content_type}"))
            except Exception as exc:
                checks.append(_check("warn", "artwork fetch", f"artwork unavailable: {_safe_detail(exc)}"))

        subtitle_streams = details.get("subtitle_streams") or []
        if subtitle_streams:
            text_lanes = [row for row in subtitle_streams if str((row or {}).get("codec") or "").lower() in {"srt", "ass", "ssa", "subrip", "vtt", "webvtt"}]
            if text_lanes:
                checks.append(_check("pass", "subtitle recap lane", f"{len(text_lanes)} text subtitle stream(s) visible"))
            else:
                checks.append(_check("warn", "subtitle recap lane", "only image/unknown subtitle streams visible; recaps may be limited"))
        else:
            checks.append(_check("warn", "subtitle recap lane", "no subtitle streams visible for this item; recaps need text subtitles"))

        guids = details.get("external_guids") or playback.external_guids or {}
        if guids.get("imdb") or guids.get("tmdb"):
            checks.append(_check("pass", "external metadata ids", "IMDb/TMDB context is available"))
        else:
            checks.append(_check("warn", "external metadata ids", "no IMDb/TMDB id in live metadata; some fact cards may be sparse"))

    ok = not any(row["status"] == "fail" for row in checks)
    result: dict[str, Any] = {
        "ok": ok,
        "server_type": server_type,
        "elapsed_seconds": round(time.time() - started, 3),
        "checks": checks,
    }
    if playback is not None:
        result["playback"] = {
            "title": playback.display_title,
            "state": playback.state,
            "position": playback.position_label,
            "percent_complete": round(playback.percent_complete, 2),
            "player": playback.player_title,
        }
    return result


def print_human(result: dict[str, Any], warnings: list[str]) -> None:
    print("Spool pre-launch smoke check")
    print(f"server type: {result['server_type']}")
    for warning in warnings:
        print(f"warning: {warning}")
    for row in result["checks"]:
        marker = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[row["status"]]
        print(f"[{marker}] {row['name']}: {row['detail']}")
    playback = result.get("playback")
    if playback:
        print(
            "playback: "
            f"{playback['title']} — {playback['state']} at {playback['position']} "
            f"({playback['percent_complete']}%)"
        )
    print(f"result: {'pass' if result['ok'] else 'fail'} in {result['elapsed_seconds']}s")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check a live Plex or Jellyfin server before launch without printing secrets.",
    )
    parser.add_argument("--server-type", choices=["plex", "jellyfin"], help="media server type")
    parser.add_argument("--server-url", help="media server root URL, for example http://127.0.0.1:32400")
    parser.add_argument("--config", help="optional Spool config JSON containing the saved media-server token")
    parser.add_argument("--preferred-account", help="prefer sessions owned by this Plex/Jellyfin account name")
    parser.add_argument("--strict-account", action="store_true", help="only use sessions for the preferred account")
    parser.add_argument("--allow-idle", action="store_true", help="pass when the server is reachable but nothing is playing")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        server_type, server_url, token, warnings = resolve_settings(args)
        client = create_media_client(server_type, server_url, token)
    except (SmokeConfigurationError, MediaConfigurationError) as exc:
        result = {
            "ok": False,
            "checks": [{"name": "configuration", "status": "fail", "detail": _safe_detail(exc)}],
        }
        if args.json:
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            print(f"[FAIL] configuration: {result['checks'][0]['detail']}")
            print("result: fail")
        return 1

    result = run_smoke(
        client,
        server_type,
        allow_idle=args.allow_idle,
        preferred_account=args.preferred_account,
        strict_account=args.strict_account,
    )
    if args.json:
        payload = dict(result)
        if warnings:
            payload["warnings"] = warnings
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print_human(result, warnings)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
