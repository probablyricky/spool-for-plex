"""Capture a low-resolution frame near the current Plex playback position.

Plex cannot hand out arbitrary still frames directly, so this uses its normal
transcode machinery for a few seconds: request a tiny HLS rendition, download
only the segment containing the current offset, extract one frame locally with
the native macOS helper, then stop the temporary transcode session. The source
media file is never opened directly and no token is written to disk or logs.
"""

from __future__ import annotations

from .net import secure_urlopen
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Optional

from .models import PlaybackState
from .plex import PlexClient, PlexError

HLS_PROFILE_EXTRA = (
    "add-transcode-target(type=videoProfile&context=streaming&protocol=hls&container=mpegts"
    "&videoCodec=h264&audioCodec=aac&replace=true)"
)


def default_frame_helper_path() -> Path:
    return Path(__file__).resolve().parents[2] / "frameextract"


class PlexFrameCapture:
    def __init__(self, plex: PlexClient, helper_path: Path, timeout: float = 12.0):
        self.plex = plex
        self.helper_path = helper_path
        self.timeout = timeout

    def available(self) -> bool:
        return self.helper_path.is_file()

    def capture(self, playback: PlaybackState) -> Optional[bytes]:
        if not self.available():
            return None
        session = "pc" + uuid.uuid4().hex[:12]
        started = time.monotonic()
        try:
            return self._capture_session(playback, session, started)
        except (OSError, urllib.error.URLError, PlexError, subprocess.SubprocessError, ValueError):
            return None
        finally:
            self._stop(session)

    def _headers(self) -> dict[str, str]:
        return {
            "X-Plex-Token": self.plex.token,
            "X-Plex-Client-Identifier": "spool-for-plex-frame-capture",
            "X-Plex-Product": "Spool for Plex",
            "X-Plex-Version": "1.0",
            "X-Plex-Device": "Mac",
            "X-Plex-Device-Name": "Spool for Plex",
            "X-Plex-Platform": "macOS",
            "X-Plex-Platform-Version": "15.0",
            "X-Plex-Client-Profile-Name": "Generic",
            "X-Plex-Client-Profile-Extra": HLS_PROFILE_EXTRA,
            "Accept": "*/*",
        }

    def _fetch(self, url: str) -> bytes:
        request = urllib.request.Request(url, headers=self._headers())
        with secure_urlopen(request, timeout=min(8.0, self.timeout)) as response:
            return response.read()

    def _capture_session(self, playback: PlaybackState, session: str, started: float) -> Optional[bytes]:
        base = self.plex.base_url + "/video/:/transcode/universal/"
        estimated_seconds = int(playback.estimated_offset_ms(time.time()) / 1000)
        reaction_seconds = 3 if playback.state == "playing" else 0
        offset_seconds = max(0, estimated_seconds - reaction_seconds)
        params = {
            "path": "/library/metadata/" + str(playback.rating_key),
            "mediaIndex": "0",
            "partIndex": "0",
            "session": session,
            "protocol": "hls",
            "offset": str(offset_seconds),
            "fastSeek": "1",
            "directPlay": "0",
            "directStream": "0",
            "videoQuality": "40",
            "videoResolution": "640x360",
            "maxVideoBitrate": "800",
            "location": "lan",
            "mediaBufferSize": "102400",
            "subtitles": "none",
        }
        query = urllib.parse.urlencode(params)
        self._fetch(base + "decision?" + query)
        master = self._fetch(base + "start.m3u8?" + query).decode("utf-8", errors="replace")
        variant = next((line.strip() for line in master.splitlines() if line.strip() and not line.startswith("#")), "")
        if not variant:
            return None
        variant_url = urllib.parse.urljoin(base, variant)
        playlist = self._fetch(variant_url).decode("utf-8", errors="replace")
        lines = playlist.splitlines()
        target_duration = 8.0
        for line in lines:
            if line.startswith("#EXT-X-TARGETDURATION:"):
                try:
                    target_duration = max(1.0, float(line.rsplit(":", 1)[1]))
                except (TypeError, ValueError):
                    pass
                break
        segments = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
        if not segments:
            return None
        target_index = max(0, min(len(segments) - 1, int(offset_seconds // target_duration)))
        in_segment = offset_seconds - (target_index * target_duration)
        extract_at = min(max(0.5, in_segment + 0.2), max(0.5, target_duration - 0.5))
        candidates = sorted({target_index, target_index + 1, target_index - 1})
        with tempfile.TemporaryDirectory(prefix="spool-for-plex-frame-") as tmp:
            tmp_path = Path(tmp)
            for index in candidates:
                if index < 0 or index >= len(segments) or time.monotonic() - started > self.timeout:
                    continue
                segment = self._fetch(urllib.parse.urljoin(variant_url, segments[index]))
                if len(segment) < 10_000:
                    continue
                segment_path = tmp_path / "segment.ts"
                frame_path = tmp_path / "frame.jpg"
                segment_path.write_bytes(segment)
                result = subprocess.run(
                    [str(self.helper_path), str(segment_path), str(frame_path), str(extract_at)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=8,
                )
                if result.returncode == 0 and frame_path.exists():
                    frame = frame_path.read_bytes()
                    if frame.startswith(b"\xff\xd8\xff") and len(frame) > 2_000:
                        return frame
        return None

    def _stop(self, session: str) -> None:
        try:
            url = self.plex.base_url + "/video/:/transcode/universal/stop?session=" + urllib.parse.quote(session)
            request = urllib.request.Request(url, headers=self._headers())
            with secure_urlopen(request, timeout=3):
                pass
        except Exception:
            pass
