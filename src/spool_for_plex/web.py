"""Embedded local second-screen web display.

The server is intentionally small and standard-library only. It exposes a
mobile-first static UI, a JSON state endpoint, and a tightly constrained media-server
artwork proxy. Media-server tokens stay inside the broker process.
"""

from __future__ import annotations

import html
import io
import json
import secrets
import socket
import os
import threading
import time
import urllib.parse
from http import cookies
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

from .exporting import letterboxd_csv
from .wikidata import format_money, format_release_date

ASSET_DIR = Path(__file__).with_name("web_assets")
ACCESS_COOKIE = "spool_for_plex_access"

STATIC_FILES = {
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
}


def validate_art_path(path: str) -> str:
    """Return a safe media-server-local art path or raise ValueError."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError("art path must be local and absolute")
    parsed = urllib.parse.urlsplit(path)
    if parsed.scheme or parsed.netloc:
        raise ValueError("external art paths are not proxied")
    clean = parsed.path
    allowed_prefixes = (
        "/library/metadata/",
        "/library/sections/",
        "/library/collections/",
        "/Items/",
    )
    if not clean.startswith(allowed_prefixes):
        raise ValueError("art path is outside the media metadata namespace")
    parts = clean.split("/")
    if ".." in parts:
        raise ValueError("art path traversal is not allowed")
    if clean.startswith("/Items/"):
        if len(parts) < 6 or parts[3] != "Images":
            raise ValueError("Jellyfin art path must be an item image")
    elif clean.startswith("/library/metadata/"):
        if not {"thumb", "art", "poster", "role", "people"}.intersection(parts):
            raise ValueError("metadata art path must name an image resource")
    elif not {"thumb", "art", "poster", "composite"}.intersection(parts):
        raise ValueError("library art path must name an image resource")
    return clean


def artwork_url(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    if path.startswith("https://") or path.startswith("http://"):
        return None
    try:
        safe = validate_art_path(path)
    except ValueError:
        return None
    return "/art?path=" + urllib.parse.quote(safe, safe="")


def _guid_value(value: str) -> str:
    return str(value).split("://", 1)[-1].strip()


def external_links(playback: Any) -> dict[str, str]:
    links: dict[str, str] = {}
    guids = getattr(playback, "external_guids", {}) or {}
    imdb = guids.get("imdb")
    tmdb = guids.get("tmdb")
    if imdb:
        links["IMDb"] = "https://www.imdb.com/title/" + _guid_value(imdb) + "/"
    if tmdb:
        kind = "tv" if getattr(playback, "media_type", "") == "episode" else "movie"
        links["TMDB"] = f"https://www.themoviedb.org/{kind}/" + _guid_value(tmdb)
    return links


def _clean_roles(raw_roles: Any, limit: int = 12) -> list[dict[str, Optional[str]]]:
    roles = []
    if not isinstance(raw_roles, list):
        return roles
    for item in raw_roles[:limit]:
        if not isinstance(item, dict):
            continue
        actor = item.get("actor")
        if not actor:
            continue
        roles.append(
            {
                "actor": str(actor),
                "character": str(item.get("character")) if item.get("character") else None,
                "image": artwork_url(item.get("thumb")),
            }
        )
    return roles


def build_display_payload(broker: Any) -> dict[str, Any]:
    now = time.time()
    playback = broker.current_playback()
    details = broker.current_media_details() or {}
    payload: dict[str, Any] = {
        "server_time": now,
        "server_type": str(broker.config.get("media_server_type") or "plex"),
        "stale_after_seconds": max(10, int(float(broker.config.get("poll_interval_seconds", 5)) * 3)),
        "playback": None,
        "display": {"state": "idle"},
    }
    if playback is None:
        idle_journal = []
        if hasattr(broker, "current_watch_journal"):
            try:
                idle_journal = list(broker.current_watch_journal() or [])[:6]
            except Exception:
                idle_journal = []
        payload["display"]["watch_journal"] = idle_journal
        return payload

    playback_data = playback.compact_dict(now=now)
    playback_data.pop("summary", None)
    payload["playback"] = playback_data

    art = details.get("art") or playback.art
    thumb = details.get("thumb") or playback.thumb or playback.grandparent_thumb or playback.parent_thumb
    roles = details.get("roles") or details.get("show_roles") or []
    cast = _clean_roles(roles)

    facts = []
    if playback.library_section_title:
        facts.append({"label": "Library", "value": playback.library_section_title})
    if playback.content_rating or details.get("content_rating"):
        facts.append({"label": "Rated", "value": playback.content_rating or details.get("content_rating")})
    if details.get("studio"):
        facts.append({"label": "Studio", "value": details.get("studio")})
    if details.get("genres"):
        facts.append({"label": "Genres", "value": ", ".join(details.get("genres", [])[:4])})
    if details.get("directors"):
        facts.append({"label": "Director", "value": ", ".join(details.get("directors", [])[:2])})
    if playback.player_title:
        facts.append({"label": "Player", "value": playback.player_title})

    engagement_cards = []
    if hasattr(broker, "current_engagement_cards"):
        try:
            engagement_cards.extend(broker.current_engagement_cards() or [])
        except Exception:
            pass

    percent = playback.percent_complete
    position = playback.position_label
    if playback.state == "paused":
        if percent < 25:
            engagement_cards.append(
                {
                    "eyebrow": "Paused early",
                    "title": "Need orientation?",
                    "body": f"A recap can stop strictly at {position}; nothing later in the story should be used.",
                }
            )
        elif percent < 85:
            engagement_cards.append(
                {
                    "eyebrow": "Paused mid-story",
                    "title": "Scene context is safest here",
                    "body": "Cast, character, and spoiler-safe explanation cards are the useful pause actions at this point.",
                }
            )
        else:
            engagement_cards.append(
                {
                    "eyebrow": "Paused near the end",
                    "title": "Almost there",
                    "body": "Ending explanations stay locked until the finish boundary; broad sensitive-content categories are safer here.",
                }
            )
    elif playback.credits_start_ms and playback.view_offset_ms >= playback.credits_start_ms:
        engagement_cards.append(
            {
                "eyebrow": "Credits detected",
                "title": "Wrapping up",
                "body": "This is the right moment for a debrief, rating, bookmark review, or next-watch decision.",
            }
        )
    elif percent >= 85:
        engagement_cards.append(
            {
                "eyebrow": "Endgame",
                "title": "The final stretch",
                "body": "Reactions marked now will be useful for the post-watch debrief.",
            }
        )

    if playback.duration_ms:
        engagement_cards.append(
            {
                "eyebrow": "You are here",
                "title": f"{playback.percent_complete:.0f}% through",
                "body": f"{playback.position_label}; about {max(1, playback.remaining_ms // 60000)} minutes remain.",
            }
        )
    if cast:
        for person in cast[:3]:
            character = f" as {person['character']}" if person.get("character") else ""
            engagement_cards.append(
                {
                    "eyebrow": "Cast spotlight",
                    "title": str(person["actor"]) + character,
                    "body": "Cast and character context is kept spoiler-safe.",
                }
            )
    if details.get("directors"):
        engagement_cards.append(
            {
                "eyebrow": "Directed by",
                "title": ", ".join(str(item) for item in details.get("directors", [])[:2]),
                "body": "Production context from your media-server metadata.",
            }
        )
    if details.get("writers"):
        engagement_cards.append(
            {
                "eyebrow": "Written by",
                "title": ", ".join(str(item) for item in details.get("writers", [])[:2]),
                "body": "A quick credit card while you watch.",
            }
        )
    if details.get("studio"):
        engagement_cards.append(
            {
                "eyebrow": "Studio",
                "title": str(details.get("studio")),
                "body": "Production context from your local library metadata.",
            }
        )
    if details.get("genres"):
        engagement_cards.append(
            {
                "eyebrow": "Genre",
                "title": ", ".join(str(item) for item in details.get("genres", [])[:3]),
                "body": "Local metadata, no lookup required.",
            }
        )
    if playback.content_rating or details.get("content_rating"):
        engagement_cards.append(
            {
                "eyebrow": "Rating",
                "title": str(playback.content_rating or details.get("content_rating")),
                "body": "A quick content-rating reference from Plex.",
            }
        )
    if playback.year or details.get("year"):
        engagement_cards.append(
            {
                "eyebrow": "Release",
                "title": str(details.get("originally_available_at") or details.get("year") or playback.year),
                "body": "Release information already available locally.",
            }
        )
    if details.get("tagline"):
        engagement_cards.append(
            {
                "eyebrow": "Tagline",
                "title": str(details.get("tagline")),
                "body": "A little atmosphere while you watch.",
            }
        )

    trusted_facts = None
    has_trusted_release_card = False
    cached_facts = getattr(broker, "current_film_facts", None)
    if callable(cached_facts):
        try:
            trusted_facts = cached_facts(playback, details)
        except Exception:
            trusted_facts = None
    if trusted_facts:
        release_dates = trusted_facts.get("release_dates") or []
        if release_dates:
            has_trusted_release_card = True
            engagement_cards.append(
                {
                    "eyebrow": "Trusted fact",
                    "title": "First released " + format_release_date(str(release_dates[0])),
                    "body": "From Wikidata, cached locally for this title.",
                }
            )
        grosses = trusted_facts.get("box_office_grosses") or []
        if grosses:
            primary = grosses[0]
            engagement_cards.append(
                {
                    "eyebrow": "Box office",
                    "title": "About " + format_money(float(primary["amount"]), str(primary["unit_label"])),
                    "body": "Highest reported gross in Wikidata; regional figures can vary.",
                }
            )
        budgets = trusted_facts.get("budgets") or []
        if budgets:
            primary = budgets[0]
            engagement_cards.append(
                {
                    "eyebrow": "Budget",
                    "title": "About " + format_money(float(primary["amount"]), str(primary["unit_label"])),
                    "body": "Reported production budget from Wikidata.",
                }
            )
        locations = trusted_facts.get("filming_locations") or []
        if locations:
            engagement_cards.append(
                {
                    "eyebrow": "Filming locations",
                    "title": ", ".join(str(item) for item in locations[:3]),
                    "body": "Trusted production geography from Wikidata.",
                }
            )
        production_cards = (
            ("Composer", "composers", "Music credit from Wikidata."),
            ("Cinematography", "cinematographers", "Cinematography credit from Wikidata."),
            ("Production", "production_companies", "Production-company context from Wikidata."),
            ("Based on", "based_on", "Adaptation source listed by Wikidata."),
            ("Awards", "awards", "Award recognition listed by Wikidata."),
        )
        for eyebrow, field, body in production_cards:
            values = trusted_facts.get(field) or []
            if values:
                engagement_cards.append(
                    {
                        "eyebrow": eyebrow,
                        "title": ", ".join(str(item) for item in values[:2]),
                        "body": body,
                    }
                )

    watch_journal = []
    if hasattr(broker, "current_watch_journal"):
        try:
            watch_journal = list(broker.current_watch_journal() or [])
        except Exception:
            watch_journal = []

    bookmarks = []
    if hasattr(broker, "current_bookmarks"):
        try:
            bookmarks = list(broker.current_bookmarks() or [])
        except Exception:
            bookmarks = []

    if bookmarks:
        latest_mark = bookmarks[0]
        reaction_title = latest_mark.get("reaction_label") or "Marked moment"
        engagement_cards.append(
            {
                "eyebrow": "Your timeline",
                "title": f"{reaction_title} at {latest_mark.get('time_label') or 'unknown time'}",
                "body": "Your reactions and marked moments are stored locally for the post-watch debrief.",
            }
        )

    if has_trusted_release_card:
        engagement_cards = [card for card in engagement_cards if card.get("eyebrow") != "Release"]

    payload["display"] = {
        "state": playback.state,
        "hero_art": artwork_url(art),
        "poster_art": artwork_url(thumb),
        "bookmarks": bookmarks[:8],
        "cast": cast,
        "facts": facts,
        "links": external_links(playback),
        "engagement_cards": engagement_cards,
        "watch_journal": watch_journal[:6],
        "summary_hidden": bool(playback.summary),
    }
    return payload


def qr_svg(data: str, border: int = 2) -> str:
    """Render a QR code locally as SVG without contacting an external service."""
    import qrcode
    import qrcode.image.svg

    image = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=border)
    output = io.BytesIO()
    image.save(output)
    return output.getvalue().decode("utf-8")


def preferred_access_url(broker: Any, host_header: Optional[str] = None) -> str:
    config = getattr(broker, "config", {}) or {}
    token = str(config.get("web_access_token") or "")
    port = int(config.get("web_port", 8787))
    public_host = str(config.get("web_public_host") or "").strip()
    host = ""
    if public_host:
        host = public_host
    elif host_header:
        candidate = host_header.split(":", 1)[0].strip().strip("[]").lower()
        if candidate and candidate not in {"127.0.0.1", "localhost", "::1"} and not candidate.endswith(".localhost"):
            host = candidate
    if not host and str(config.get("web_host") or "") == "0.0.0.0" and not os.environ.get("SPOOL_IN_DOCKER"):
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                probe.connect(("192.0.2.1", 80))
                local_ip = str(probe.getsockname()[0])
            finally:
                probe.close()
            if local_ip and not local_ip.startswith("127."):
                host = local_ip
        except OSError:
            pass
    if not host:
        host = "127.0.0.1"
    return f"http://{host}:{port}/?k={urllib.parse.quote(token)}"


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def normalized_http_endpoint(value: str) -> str:
    try:
        parsed = urllib.parse.urlsplit(str(value or "").strip())
        hostname = (parsed.hostname or "").lower()
        if not parsed.scheme or not hostname:
            return str(value or "").strip().rstrip("/")
        port = parsed.port
        default_port = 443 if parsed.scheme.lower() == "https" else 80
        host = f"[{hostname}]" if ":" in hostname else hostname
        netloc = host if port in {None, default_port} else f"{host}:{port}"
        return urllib.parse.urlunsplit((parsed.scheme.lower(), netloc, parsed.path.rstrip("/"), "", ""))
    except ValueError:
        return str(value or "").strip().rstrip("/")


def friendly_setup_error(exc: Exception, server_type: str) -> str:
    raw = str(exc)
    lower = raw.lower()
    server_name = "Jellyfin" if str(server_type).lower() == "jellyfin" else "Plex"
    if "enter the media-server api token" in lower:
        return f"Enter your {server_name} API token, or leave it blank only for same-machine Plex auto-detection."
    if "401" in lower or "403" in lower or "unauthorized" in lower or "forbidden" in lower or "token" in lower and "reject" in lower:
        return f"Your {server_name} token was rejected — double-check it and paste it again."
    if any(part in lower for part in ("connection refused", "errno 111", "timed out", "timeout", "could not reach", "name or service not known", "temporary failure", "unreachable")):
        return f"Could not reach a {server_name} server at that address — make sure it is running and reachable from this machine."
    if "ai endpoint" in lower or "use https://" in lower:
        return raw
    return f"Spoolie could not connect to {server_name}. Check the server address and token, then try again."


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, max_workers: int = 32, request_timeout: float = 10.0, **kwargs):
        self._worker_slots = threading.BoundedSemaphore(max_workers)
        self._request_timeout = request_timeout
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._worker_slots.acquire(blocking=False):
            try:
                request.close()
            except OSError:
                pass
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(self._request_timeout)
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()


class CompanionWebService:
    """Small threaded HTTP server managed by the broker."""

    def __init__(self, broker: Any, host: str, port: int, access_token: str):
        self.broker = broker
        self.access_token = access_token
        self.setup_nonce = secrets.token_urlsafe(18)
        handler_class = self._make_handler()
        self.httpd = BoundedThreadingHTTPServer((host, port), handler_class)
        self.httpd.daemon_threads = True
        self.thread: Optional[threading.Thread] = None

    @property
    def port(self) -> int:
        return int(self.httpd.server_address[1])

    def start(self) -> None:
        if self.thread is not None:
            return
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="web-display", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=3)

    def rotate_setup_nonce(self) -> None:
        self.setup_nonce = secrets.token_urlsafe(18)

    def _make_handler(self):
        broker = self.broker
        access_token = self.access_token
        service = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "SpoolieWeb/0.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _token_from_query(self) -> Optional[str]:
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                values = query.get("k") or []
                return values[0] if values else None

            def _token_matches(self, value: Optional[str]) -> bool:
                return bool(value) and hmac.compare_digest(str(value), access_token)

            def _authorized(self) -> bool:
                if self._token_matches(self._token_from_query()):
                    return True
                header = self.headers.get("Cookie")
                if not header:
                    return False
                jar = cookies.SimpleCookie()
                try:
                    jar.load(header)
                except cookies.CookieError:
                    return False
                morsel = jar.get(ACCESS_COOKIE)
                return bool(morsel and self._token_matches(morsel.value))

            def _send_bytes(
                self,
                body: bytes,
                content_type: str,
                status: int = 200,
                extra_headers: Optional[dict[str, str]] = None,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                for key, value in (extra_headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
                self._send_bytes(
                    _json_bytes(payload),
                    "application/json; charset=utf-8",
                    status,
                    {"Cache-Control": "no-store"},
                )

            def _forbidden(self) -> None:
                body = b"""<!doctype html><meta name='viewport' content='width=device-width,initial-scale=1'><title>Spoolie locked</title><body style='background:#08080d;color:white;font-family:system-ui;display:grid;place-items:center;min-height:100vh'><div><h1>Spoolie is locked</h1><p>Open the private local URL from WEB_URL.txt on the computer running Spoolie.</p></div>"""
                self._send_bytes(body, "text/html; charset=utf-8", 403, {"Cache-Control": "no-store"})

            def _setup_allowed_from_host(self) -> bool:
                client_ip = str(self.client_address[0] if self.client_address else "")
                return client_ip in {"127.0.0.1", "::1"}

            def _direct_loopback_browser_request(self) -> bool:
                host = (self.headers.get("Host") or "").split(":", 1)[0].strip().lower().strip("[]")
                return self._setup_allowed_from_host() and host in {"127.0.0.1", "localhost", "::1"}

            def _setup_nonce_valid(self, payload: dict[str, Any]) -> bool:
                return bool(payload.get("setup_nonce")) and hmac.compare_digest(str(payload.get("setup_nonce")), service.setup_nonce)

            def _setup_query_nonce_valid(self) -> bool:
                params = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                supplied = (params.get("setup_nonce") or [""])[0]
                return bool(supplied) and hmac.compare_digest(supplied, service.setup_nonce)

            def _serve_setup_page(self, message: str = "", status: int = 200, form_values: Optional[dict[str, Any]] = None) -> None:
                try:
                    template = (ASSET_DIR / "setup.html").read_text(encoding="utf-8")
                except OSError:
                    self._send_json({"error": "setup assets missing"}, 500)
                    return
                form_values = form_values or {}
                config = getattr(broker, "config", {}) or {}
                editing = not bool(getattr(broker, "setup_required", lambda: True)())
                server_type = str(form_values.get("server_type") or config.get("media_server_type") or "plex")
                server_url = str(form_values.get("server_url") or (config.get("media_server_url") if editing else "") or "")
                ai_base_url = str(form_values.get("ai_base_url") or (config.get("fast_ai_base_url") if editing and config.get("fast_ai_enabled") else "") or "")
                ai_model = str(form_values.get("ai_model") or (config.get("fast_ai_model") if editing else "") or "")
                allow_lan = form_values.get("allow_lan") if form_values else ("yes" if editing and str(config.get("web_host") or "") == "0.0.0.0" else "")

                body = template.replace("__SETUP_NONCE__", html.escape(service.setup_nonce, quote=True))
                body = body.replace("__SERVER_URL__", html.escape(server_url, quote=True))
                body = body.replace("__AI_BASE_URL__", html.escape(ai_base_url, quote=True))
                body = body.replace("__AI_MODEL__", html.escape(ai_model, quote=True))
                body = body.replace(f'<option value="{html.escape(server_type)}">', f'<option value="{html.escape(server_type)}" selected>', 1)
                if allow_lan:
                    body = body.replace('type="checkbox" name="allow_lan"', 'type="checkbox" name="allow_lan" checked', 1)
                if editing:
                    body = body.replace('<div class="eyebrow">first-run setup</div>', '<div class="eyebrow">setup</div>')
                    body = body.replace('<h1>Make movie night feel magical.</h1>', '<h1>Update your connection.</h1>')
                    body = body.replace('Setup takes about two minutes and keeps your media-server token on this machine.', 'Review the connection, optional AI, and network settings. Secret fields stay saved when left blank.')
                    body = body.replace('placeholder="Paste the token, or leave blank for same-machine Plex auto-detection"', 'placeholder="Leave blank to keep the saved token"')
                    body = body.replace('Test connection and finish setup', 'Test connection and save settings')
                if message:
                    body = body.replace('<p class="error" id="setup-error" role="alert" hidden></p>', f'<p class="error" id="setup-error" role="alert">{html.escape(message)}</p>')
                headers = {"Cache-Control": "no-store"}
                if self._token_matches(self._token_from_query()):
                    headers["Set-Cookie"] = f"{ACCESS_COOKIE}={access_token}; Path=/; SameSite=Lax; HttpOnly"
                self._send_bytes(body.encode("utf-8"), "text/html; charset=utf-8", status, headers)

            def _setup_complete_page(self, include_private_link: bool = False) -> None:
                token = urllib.parse.quote(str(broker.config.get("web_access_token") or "")) if include_private_link else ""
                qr_panel = ""
                if include_private_link and token:
                    access_url = preferred_access_url(broker, self.headers.get("Host"))
                    qr_host = urllib.parse.urlsplit(access_url).hostname or ""
                    if qr_host not in {"127.0.0.1", "localhost", "::1"}:
                        qr = qr_svg(access_url)
                        qr_panel = (
                            "<section class='qr-panel'><div class='qr'>" + qr + "</div>"
                            "<p><strong>Scan once on your phone.</strong> The QR code is generated locally and contains your private access link; anyone who scans it can use this second screen.</p></section>"
                        )
                    else:
                        qr_panel = (
                            "<section class='qr-panel'><p><strong>Phone setup needs a network address.</strong> "
                            "Open this completion page using the computer's LAN or Tailscale address, then scan the refreshed locally generated QR code. Docker users must also publish the port intentionally.</p></section>"
                        )
                body = f"""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='theme-color' content='#07070d'><title>Spoolie setup complete</title><style>*{{box-sizing:border-box}}body{{margin:0;min-height:100vh;display:grid;place-items:center;padding:28px;background:radial-gradient(circle at 50% -10%,#30225d 0,#0b0b13 42%,#050508 100%);color:#fff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif}}.card{{width:min(560px,100%);padding:clamp(28px,6vw,48px);border-radius:34px;background:linear-gradient(180deg,rgba(20,20,32,.92),rgba(10,10,17,.94));border:1px solid rgba(255,255,255,.14);box-shadow:0 34px 100px rgba(0,0,0,.58);text-align:center}}.eyebrow{{margin:0 0 10px;color:#a99dff;font-size:.72rem;font-weight:800;letter-spacing:.16em;text-transform:uppercase}}h1{{font-size:clamp(2.15rem,8vw,3.4rem);line-height:.98;margin:0 0 12px;letter-spacing:-.05em}}p{{color:#c9c5d8;line-height:1.55}}.lede{{max-width:28rem;margin:0 auto;color:#c9c5d8}}a{{color:#c9bdff}}.qr-panel{{display:grid;place-items:center;gap:14px;margin:28px auto 24px;text-align:center}}.qr{{padding:12px;border-radius:24px;background:linear-gradient(145deg,#fff,#e9e6f8);box-shadow:0 16px 42px rgba(0,0,0,.35),0 0 0 1px rgba(255,255,255,.12)}}.qr svg{{display:block;width:172px;height:172px}}.qr-panel p{{max-width:24rem;margin:0;font-size:.9rem;color:#aaa4bd}}.qr-panel strong{{color:#fff}}.primary-action{{display:inline-flex;align-items:center;justify-content:center;min-height:48px;margin-top:4px;padding:0 22px;border-radius:999px;background:linear-gradient(135deg,#a99dff,#ff9f7d);color:#08070d!important;font-weight:850;text-decoration:none;box-shadow:0 14px 32px rgba(157,140,255,.25)}}.hint{{max-width:28rem;margin:18px auto 0;font-size:.82rem;color:#817b93}}</style></head><body><main class='card'><p class='eyebrow'>Setup complete</p><h1>Spoolie is ready.</h1><p class='lede'>Restart the app if you changed network access, then scan the local QR code or open your private second screen.</p>{qr_panel}{f"<a class='primary-action' href='/?k={html.escape(token)}'>Open Spoolie</a>" if token else "<p>Open the private link written to <code>WEB_URL.txt</code>.</p>"}<p class='hint'>If the scanned link does not open on your phone, reopen this page using the computer's LAN or Tailscale address and scan the refreshed QR code.</p></main></body></html>""".encode("utf-8")
                headers = {"Cache-Control": "no-store"}
                if include_private_link and self._token_matches(self._token_from_query()):
                    headers["Set-Cookie"] = f"{ACCESS_COOKIE}={access_token}; Path=/; SameSite=Lax; HttpOnly"
                self._send_bytes(body, "text/html; charset=utf-8", 200, headers)


            def _first_run_instructions_page(self) -> None:
                body = """<!doctype html><html lang='en'><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>Finish Spoolie setup</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#090911;color:white;font-family:system-ui}.card{max-width:560px;padding:40px;border-radius:28px;background:#151522;border:1px solid #343446}h1{font-size:42px;line-height:1;margin:0 0 12px}p{color:#c8c5d9;line-height:1.55}code{color:#fff;background:#252536;padding:2px 6px;border-radius:6px}</style></head><body><main class='card'><h1>Finish Spoolie setup.</h1><p>For your privacy, Spoolie does not hand its first-run setup key to browsers or other users on this machine.</p><p>Copy the exact <code>First-run setup</code> link from the terminal or Docker logs where Spoolie is running, then open it in this browser.</p></main></body></html>""".encode("utf-8")
                self._send_bytes(body, "text/html; charset=utf-8", 200, {"Cache-Control": "no-store"})

            def do_GET(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                path = parsed.path
                query_token = self._token_from_query()
                authorized = self._authorized()
                setup_required = bool(getattr(broker, "setup_required", lambda: False)())

                if path == "/setup":
                    if setup_required and not self._setup_query_nonce_valid():
                        self._send_json({"error": "open the exact setup link printed in the local Spoolie logs"}, 403)
                    elif setup_required or authorized:
                        self._serve_setup_page()
                    else:
                        self._setup_complete_page(False)
                    return

                if path == "/setup-complete":
                    if not authorized:
                        self._send_json({"error": "unauthorized"}, 401)
                    else:
                        self._setup_complete_page(True)
                    return

                if setup_required and path in {"/", "/index.html"} and not authorized:
                    self._first_run_instructions_page()
                    return

                if path in STATIC_FILES:
                    filename, content_type = STATIC_FILES[path]
                    try:
                        body = (ASSET_DIR / filename).read_bytes()
                    except OSError:
                        self._send_json({"error": "asset missing"}, 404)
                        return
                    self._send_bytes(body, content_type, 200, {"Cache-Control": "no-cache"})
                    return

                if path in {"/", "/index.html"}:
                    try:
                        body = (ASSET_DIR / "index.html").read_bytes()
                    except OSError:
                        self._send_json({"error": "web assets missing"}, 500)
                        return
                    headers = {"Cache-Control": "no-store"}
                    if self._token_matches(query_token):
                        headers["Set-Cookie"] = (
                            f"{ACCESS_COOKIE}={access_token}; Path=/; SameSite=Lax; HttpOnly"
                        )
                    self._send_bytes(body, "text/html; charset=utf-8", 200, headers)
                    return

                if not authorized:
                    self._send_json({"error": "unauthorized"}, 401)
                    return

                if path == "/api/state":
                    self._send_json(build_display_payload(broker))
                    return

                if path == "/api/export/letterboxd.csv":
                    try:
                        journal = list(broker.current_watch_journal() or [])
                        bookmarks = list(broker.current_bookmarks() or [])
                    except Exception:
                        self._send_json({"error": "export unavailable"}, 500)
                        return
                    body = letterboxd_csv(journal, bookmarks).encode("utf-8")
                    self._send_bytes(
                        body,
                        "text/csv; charset=utf-8",
                        200,
                        {
                            "Cache-Control": "no-store",
                            "Content-Disposition": 'attachment; filename="spoolie-letterboxd-watch-journal.csv"',
                        },
                    )
                    return

                if path == "/art":
                    params = urllib.parse.parse_qs(parsed.query)
                    raw_path = (params.get("path") or [""])[0]
                    try:
                        art_path = validate_art_path(raw_path)
                    except ValueError:
                        self._send_json({"error": "invalid art path"}, 400)
                        return
                    try:
                        image, content_type = broker.plex.get_art(art_path)
                    except Exception:
                        self._send_json({"error": "art unavailable"}, 502)
                        return
                    if not content_type.startswith("image/"):
                        content_type = "application/octet-stream"
                    self._send_bytes(image, content_type, 200, {"Cache-Control": "private, max-age=3600"})
                    return

                self._send_json({"error": "not found"}, 404)

            def do_POST(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                setup_required = bool(getattr(broker, "setup_required", lambda: False)())

                if parsed.path == "/api/setup":
                    if not setup_required and not self._authorized():
                        self._send_json({"error": "unauthorized"}, 401)
                        return
                    try:
                        length = int(self.headers.get("Content-Length") or "0")
                    except ValueError:
                        length = 0
                    if length <= 0 or length > 8192:
                        self._send_json({"error": "invalid request body"}, 400)
                        return
                    raw = self.rfile.read(length)
                    content_type = self.headers.get("Content-Type", "")
                    try:
                        if "application/json" in content_type:
                            payload = json.loads(raw.decode("utf-8"))
                        else:
                            payload = {key: values[0] for key, values in urllib.parse.parse_qs(raw.decode("utf-8")).items() if values}
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._send_json({"error": "invalid setup payload"}, 400)
                        return
                    if not isinstance(payload, dict) or not self._setup_nonce_valid(payload):
                        self._send_json({"error": "invalid setup token"}, 403)
                        return
                    try:
                        existing = getattr(broker, "config", {}) or {}
                        keep_secrets = not setup_required
                        same_connection = (
                            str(payload.get("server_type") or "").strip().lower() == str(existing.get("media_server_type") or "").strip().lower()
                            and str(payload.get("server_url") or "").strip().rstrip("/") == str(existing.get("media_server_url") or "").strip().rstrip("/")
                        )
                        token = str(payload.get("token") or "") or (str(existing.get("media_server_token") or "") if keep_secrets and same_connection else "")
                        dtdd_key = str(payload.get("dtdd_api_key") or "") or (str(existing.get("doesthedogdie_api_key") or "") if keep_secrets else "")
                        same_ai_endpoint = normalized_http_endpoint(str(payload.get("ai_base_url") or "")) == normalized_http_endpoint(str(existing.get("fast_ai_base_url") or ""))
                        ai_key = str(payload.get("ai_api_key") or "") or (str(existing.get("fast_ai_api_key") or "") if keep_secrets and same_ai_endpoint else "")
                        was_setup_required = setup_required
                        result = broker.configure_media_server(
                            str(payload.get("server_type") or ""),
                            str(payload.get("server_url") or ""),
                            token,
                            allow_lan_access=str(payload.get("allow_lan") or "").lower() in {"1", "true", "yes", "on"},
                            doesthedogdie_api_key=dtdd_key,
                            ai_base_url=str(payload.get("ai_base_url") or ""),
                            ai_model=str(payload.get("ai_model") or ""),
                            ai_api_key=ai_key,
                        )
                    except Exception as exc:
                        friendly = friendly_setup_error(exc, str(payload.get("server_type") or ""))
                        if "application/json" in content_type:
                            self._send_json({"error": friendly}, 400)
                        else:
                            self._serve_setup_page(friendly, 400, payload)
                        return
                    if was_setup_required:
                        service.rotate_setup_nonce()
                    if "application/json" in content_type:
                        token_query = urllib.parse.quote(str(broker.config.get("web_access_token") or ""))
                        self._send_json({"ok": True, "result": result, "open_url": f"/setup-complete?k={token_query}"})
                    else:
                        token_query = urllib.parse.quote(str(broker.config.get("web_access_token") or ""))
                        self.send_response(303)
                        self.send_header("Location", f"/setup-complete?k={token_query}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                    return

                if not self._authorized():
                    self._send_json({"error": "unauthorized"}, 401)
                    return
                if parsed.path != "/api/action":
                    self._send_json({"error": "not found"}, 404)
                    return
                try:
                    length = int(self.headers.get("Content-Length") or "0")
                except ValueError:
                    length = 0
                if length <= 0 or length > 4096:
                    self._send_json({"error": "invalid request body"}, 400)
                    return
                try:
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json({"error": "invalid JSON"}, 400)
                    return
                action = str(payload.get("action") or "") if isinstance(payload, dict) else ""
                handler = getattr(broker, "handle_web_action", None)
                if not callable(handler):
                    self._send_json({"error": "actions unsupported"}, 501)
                    return
                try:
                    result = handler(action, payload)
                except Exception:
                    self._send_json({"error": "action failed"}, 500)
                    return
                if not isinstance(result, dict):
                    result = {"ok": False, "message": "Action failed."}
                self._send_json(result, 200 if result.get("ok") else 400)

        return Handler
