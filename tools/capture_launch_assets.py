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


def font_or_default(font_module, name: str, size: int):
    try:
        return font_module.truetype(f"/usr/share/fonts/truetype/dejavu/{name}", size=size)
    except OSError:
        return font_module.load_default()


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


def avatar_bytes(index: int) -> bytes:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("Pillow is required to render fictional demo avatars") from exc

    palettes = (
        ("#10263b", "#4aa3d8", "#d7edf8", "AL"),
        ("#251633", "#a967c7", "#f0d9f7", "JV"),
        ("#11332d", "#4fbf9d", "#d9f5e9", "RC"),
    )
    base, accent, ink, monogram = palettes[index % len(palettes)]
    size = 360
    image = Image.new("RGB", (size, size), base)
    draw = ImageDraw.Draw(image)
    for y in range(size):
        ratio = y / (size - 1)
        color = tuple(max(0, min(255, int(channel * (1 - ratio * 0.42)))) for channel in bytes.fromhex(base[1:]))
        draw.line([(0, y), (size, y)], fill=color)
    draw.ellipse((-90, -70, 220, 240), outline=accent, width=18)
    draw.ellipse((160, 150, 440, 430), fill=accent)
    draw.polygon([(0, 360), (360, 250), (360, 360)], fill=(5, 10, 18))
    draw.line((40, 288, 320, 288), fill=ink, width=4)
    font = font_or_default(ImageFont, "DejaVuSans-Bold.ttf", 112)
    draw.text((size // 2, int(size * 0.42)), monogram, fill=ink, font=font, anchor="mm")
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=92)
    return output.getvalue()


class DemoMediaClient:
    def __init__(self):
        self.backdrop = artwork_bytes("backdrop")
        self.poster = artwork_bytes("poster")

    def get_art(self, path: str):
        if "role" in path:
            try:
                index = int(path.rsplit("/", 1)[-1]) - 1
            except (ValueError, IndexError):
                index = 0
            return avatar_bytes(index), "image/jpeg"
        if "thumb" in path or "poster" in path:
            return self.poster, "image/jpeg"
        return self.backdrop, "image/jpeg"


class DemoBroker:
    def __init__(self, scenario: str):
        self.config = {"poll_interval_seconds": 5, "web_access_token": ACCESS_VALUE, "media_server_type": "plex", "web_public_host": "192.168.1.20", "web_port": 8787}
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
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except ImportError as exc:
        raise RuntimeError("Pillow is required to compose the launch cover") from exc

    width, height = 1200, 675
    cover = Image.new("RGB", (width, height), "#04070d")
    pixels = cover.load()
    for y in range(height):
        for x in range(width):
            vertical = y / (height - 1)
            center_glow = max(0.0, 1.0 - (((x - 820) / 520) ** 2 + ((y - 120) / 430) ** 2))
            base = 4 + int(10 * vertical + 10 * center_glow)
            green = 7 + int(13 * vertical + 18 * center_glow)
            blue = 13 + int(24 * vertical + 36 * center_glow)
            pixels[x, y] = (base, green, blue)

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    draw.polygon([(500, 0), (1120, 0), (920, height), (390, height)], fill=(72, 112, 158, 24))
    draw.ellipse((650, -210, 1320, 430), fill=(82, 132, 184, 28))
    for y in range(0, height, 4):
        draw.line((0, y, width, y), fill=(255, 255, 255, 4), width=1)
    overlay = overlay.filter(ImageFilter.GaussianBlur(1))
    cover = Image.alpha_composite(cover.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(cover)

    def font(name: str, size: int):
        return font_or_default(ImageFont, name, size)

    eyebrow_font = font("DejaVuSans-Bold.ttf", 17)
    title_font = font("DejaVuSans-Bold.ttf", 78)
    subtitle_font = font("DejaVuSans.ttf", 28)
    meta_font = font("DejaVuSans.ttf", 17)

    draw.text((72, 122), "SPOILER-SAFE SECOND SCREEN", fill="#83c9ff", font=eyebrow_font)
    draw.text((70, 158), "Spoolie", fill="#f3f7fb", font=title_font)
    draw.text((74, 258), "Cinematic companion context,\nwithout the spoilers.", fill="#c7d4df", font=subtitle_font, spacing=10)
    draw.line((74, 398, 392, 398), fill="#31506d", width=2)
    draw.text((74, 424), "Local-first  ·  Plex + Jellyfin  ·  private by design", fill="#7f95a8", font=meta_font)
    draw.text((74, 592), "spoolie.local", fill="#536b80", font=meta_font)

    def crop_phone(source: Path, width_px: int, height_px: int) -> Image.Image:
        shot = Image.open(source).convert("RGB")
        scale = max(width_px / shot.width, height_px / shot.height)
        resized = shot.resize((int(shot.width * scale), int(shot.height * scale)), Image.Resampling.LANCZOS)
        left = max(0, (resized.width - width_px) // 2)
        top = 0
        return resized.crop((left, top, left + width_px, top + height_px))

    def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
        return mask

    def phone_layer(source: Path, screen_size: tuple[int, int]) -> Image.Image:
        screen_w, screen_h = screen_size
        bezel = 10
        layer_w, layer_h = screen_w + bezel * 2, screen_h + bezel * 2
        layer = Image.new("RGBA", (layer_w + 36, layer_h + 44), (0, 0, 0, 0))
        shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((18, 18, layer_w + 18, layer_h + 18), radius=34, fill=(0, 0, 0, 150))
        shadow = shadow.filter(ImageFilter.GaussianBlur(16))
        layer.alpha_composite(shadow, (0, 8))
        frame_mask = rounded_mask((layer_w, layer_h), 34)
        frame = Image.new("RGBA", (layer_w, layer_h), (8, 13, 21, 255))
        ImageDraw.Draw(frame).rounded_rectangle((0, 0, layer_w - 1, layer_h - 1), radius=34, outline=(103, 137, 170, 150), width=2)
        layer.paste(frame, (18, 18), frame_mask)
        screen = crop_phone(source, screen_w, screen_h).convert("RGBA")
        layer.paste(screen, (18 + bezel, 18 + bezel), rounded_mask(screen_size, 24))
        return layer

    devices = [
        (phone_layer(image_paths[0], (150, 292)), 610, 232),
        (phone_layer(image_paths[1], (150, 292)), 990, 232),
        (phone_layer(image_paths[2], (184, 360)), 765, 160),
    ]
    for layer, x, y in devices:
        cover.alpha_composite(layer, (x, y))

    output.parent.mkdir(parents=True, exist_ok=True)
    cover.convert("RGB").save(output, format="PNG", optimize=True)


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
