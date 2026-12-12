#!/usr/bin/env python3
"""Capture launch assets from the real embedded Spoolie web UI with fictional data.

The demo broker is local-only and uses synthetic media metadata. It never touches a
real Plex/Jellyfin server, user library, token, or personal watch history.
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spool_for_plex.models import PlaybackState  # noqa: E402
from spool_for_plex.web import CompanionWebService  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "docs" / "launch" / "assets"
ACCESS_VALUE = "launch-asset-demo-access"


def artwork_bytes(kind: str) -> bytes:
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise RuntimeError("Pillow is required to render fictional demo artwork") from exc

    width, height = (1280, 720) if kind == "backdrop" else (600, 900)
    image = Image.new("RGB", (width, height), "#08111f")
    draw = ImageDraw.Draw(image)
    for y in range(height):
        ratio = y / max(1, height - 1)
        red = int(8 + 30 * ratio)
        green = int(17 + 28 * ratio)
        blue = int(31 + 76 * ratio)
        draw.line([(0, y), (width, y)], fill=(red, green, blue))
    horizon = int(height * 0.58)
    draw.rectangle((0, horizon, width, height), fill="#07101a")
    moon_x = int(width * 0.72)
    moon_y = int(height * 0.22)
    moon_r = int(min(width, height) * 0.085)
    draw.ellipse((moon_x - moon_r, moon_y - moon_r, moon_x + moon_r, moon_y + moon_r), fill="#d7edf8")
    beam = [(int(width * 0.22), horizon), (int(width * 0.83), int(height * 0.2)), (int(width * 0.86), int(height * 0.25))]
    draw.polygon(beam, fill="#244d67")
    tower_x = int(width * 0.18)
    tower_w = int(width * 0.045)
    draw.polygon(
        [(tower_x, horizon), (tower_x + tower_w, horizon), (tower_x + int(tower_w * 0.72), int(height * 0.3)), (tower_x + int(tower_w * 0.28), int(height * 0.3))],
        fill="#0d1826",
    )
    draw.rectangle((tower_x - 4, int(height * 0.28), tower_x + tower_w + 4, int(height * 0.32)), fill="#d8edf8")
    for index in range(9):
        wave_y = horizon + 20 + index * int(height * 0.055)
        draw.arc((int(width * 0.05), wave_y, int(width * 0.95), wave_y + 40), 0, 180, fill="#1e5b78", width=2)
    if kind != "backdrop":
        shade = Image.new("RGBA", (width, height), (3, 8, 15, 72))
        image = Image.alpha_composite(image.convert("RGBA"), shade).convert("RGB")
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=88)
    return output.getvalue()


class DemoMediaClient:
    def __init__(self):
        self.backdrop = artwork_bytes("backdrop")
        self.poster = artwork_bytes("poster")

    def get_art(self, path: str):
        if "thumb" in path or "poster" in path or "role" in path:
            return self.poster, "image/jpeg"
        return self.backdrop, "image/jpeg"


class DemoBroker:
    def __init__(self, scenario: str):
        self.config = {"poll_interval_seconds": 5, "web_access_token": ACCESS_VALUE, "media_server_type": "plex"}
        self.plex = DemoMediaClient()
        self.scenario = scenario
        now = time.time()
        self.playback = None
        if scenario in {"active", "active_tall"}:
            self.playback = PlaybackState(
                media_type="movie",
                title="Midnight Harbor",
                rating_key="demo-001",
                guid="demo://movie/midnight-harbor",
                state="playing",
                view_offset_ms=4_230_000,
                duration_ms=7_200_000,
                observed_at=now,
                year=2026,
                player_title="Living Room TV",
                library_section_title="Movies",
                summary="Fictional demo metadata only.",
                content_rating="PG-13",
                external_guids={"imdb": "imdb://tt0000000", "tmdb": "tmdb://000000"},
                art="/library/metadata/demo-001/art/1",
                thumb="/library/metadata/demo-001/thumb/1",
            )
        self.details = {
            "art": "/library/metadata/demo-001/art/1",
            "thumb": "/library/metadata/demo-001/thumb/1",
            "roles": [
                {"actor": "Avery Lane", "character": "Mara", "thumb": "/library/metadata/demo-001/role/1"},
                {"actor": "Jordan Vale", "character": "Ellis", "thumb": "/library/metadata/demo-001/role/2"},
                {"actor": "Rin Carter", "character": "The Keeper", "thumb": "/library/metadata/demo-001/role/3"},
            ],
            "genres": ["Mystery", "Drama"],
            "directors": ["Sam Rivera"],
            "writers": ["Alex Morgan"],
            "studio": "Fictional Harbor Pictures",
            "content_rating": "PG-13",
            "year": 2026,
        }

    def setup_required(self) -> bool:
        return self.scenario == "setup"

    def current_playback(self):
        return self.playback

    def current_media_details(self):
        return self.details if self.playback else {}

    def current_bookmarks(self):
        if not self.playback:
            return []
        return [
            {"time_label": "58:12", "title": "The harbor light changes", "reaction_label": "Great scene", "note": "Fictional demo bookmark"},
            {"time_label": "1:03:44", "title": "Who is the keeper?", "reaction_label": "Question"},
        ]

    def current_watch_journal(self):
        return [
            {"event": "media_finished", "title": "Paper Moonrise", "time_label": "1:41:18", "player_title": "Living Room TV"},
            {"event": "media_paused", "title": "The Night Train", "time_label": "42:09", "player_title": "Bedroom TV"},
        ]

    def handle_web_action(self, action, payload=None):
        return {"ok": False, "message": "Demo capture only"}


def chrome_binary() -> str:
    for name in ("google-chrome", "chrome", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    raise RuntimeError("Chrome/Chromium is required for screenshots")


def capture(url: str, output: Path, width: int, height: int, wait_ms: int = 2500) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="spool-chrome-") as profile:
        command = [
            chrome_binary(),
            "--headless=new",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
            f"--virtual-time-budget={wait_ms}",
            f"--screenshot={output}",
            url,
        ]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
    if result.returncode != 0 or not output.exists() or output.stat().st_size < 10_000:
        raise RuntimeError(f"Chrome screenshot failed for {output.name}: {result.stderr[-500:]}")


def compose_cover(image_paths: list[Path], output: Path) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("Pillow is required to compose the launch cover") from exc

    width, height = 1200, 675
    cover = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(cover)
    title_font = ImageFont.load_default(size=34)
    subtitle_font = ImageFont.load_default(size=20)
    label_font = ImageFont.load_default(size=14)
    draw.text((48, 44), "Spoolie", fill="black", font=title_font)
    draw.text((48, 88), "A private, spoiler-safe second screen for movie night", fill="#444444", font=subtitle_font)

    shot_width = 220
    x_positions = (110, 490, 870)
    labels = ("Local QR setup", "Private idle state", "Live second screen")
    for index, (x, label) in enumerate(zip(x_positions, labels)):
        shot = Image.open(image_paths[index]).convert("RGB")
        shot_height = int(shot.height * (shot_width / shot.width))
        shot = shot.resize((shot_width, shot_height))
        y = 168 + (index % 2) * 24
        draw.text((x, y - 28), label, fill="#555555", font=label_font)
        cover.paste(shot, (x, y))
        draw.rectangle((x, y, x + shot_width, y + shot_height), outline="black", width=1)
    output.parent.mkdir(parents=True, exist_ok=True)
    cover.save(output, format="PNG", optimize=True)


def capture_assets(output_dir: Path = ASSET_DIR) -> list[Path]:
    written: list[Path] = []
    scenarios = {
        "setup": ("gallery-setup.png", "/setup", 844),
        "idle": ("gallery-idle.png", "/?k=" + ACCESS_VALUE, 844),
        "active": ("gallery-active.png", "/?k=" + ACCESS_VALUE, 844),
        "setup_complete": ("feature-setup-qr.png", "/setup-complete?k=" + ACCESS_VALUE, 844),
        "active_tall": ("feature-companion.png", "/?k=" + ACCESS_VALUE, 1450),
    }
    for scenario, (filename, route, height) in scenarios.items():
        broker = DemoBroker(scenario)
        service = CompanionWebService(broker, "127.0.0.1", 0, ACCESS_VALUE)
        service.start()
        try:
            if scenario == "setup":
                route = f"/setup?setup_nonce={service.setup_nonce}"
            url = f"http://127.0.0.1:{service.port}{route}"
            output = output_dir / filename
            capture(url, output, 390, height)
            written.append(output)
        finally:
            service.stop()
    cover = output_dir / "launch-cover.png"
    compose_cover([output_dir / "feature-setup-qr.png", output_dir / "gallery-idle.png", output_dir / "gallery-active.png"], cover)
    written.append(cover)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture fictional-data launch assets from the real Spoolie UI.")
    parser.add_argument("--output-dir", default=str(ASSET_DIR), help="asset output directory")
    args = parser.parse_args()
    try:
        written = capture_assets(Path(args.output_dir))
    except Exception as exc:
        print(f"asset capture failed: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
