"""Configuration persistence and private-chat pairing."""

from __future__ import annotations

import csv
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from .telegram import TelegramInteraction


DEFAULT_CONFIG: dict[str, Any] = {
    "media_server_type": "plex",
    "media_server_url": "http://127.0.0.1:32400",
    "media_server_token": None,
    "setup_completed": False,
    "plex_base_url": "http://127.0.0.1:32400",
    "preferred_account_title": None,
    "restrict_to_preferred_account": False,
    "poll_interval_seconds": 5,
    "telegram_poll_timeout_seconds": 25,
    "telegram_owner_user_id": None,
    "telegram_owner_chat_id": None,
    "telegram_pairing_code": None,
    "seek_threshold_ms": 45_000,
    "near_end_percent": 92.0,
    "near_end_remaining_ms": 600_000,
    "proactive_pause_enabled": True,
    "proactive_end_enabled": True,
    "spool_flush_interval_seconds": 60,
    "spool_flush_batch_size": 5,
    "web_enabled": True,
    "web_host": "127.0.0.1",
    "web_port": 8787,
    "web_access_token": None,
    "web_public_host": None,
    "fast_ai_enabled": False,
    "fast_ai_base_url": "http://127.0.0.1:11434/v1",
    "fast_ai_model": None,
    "fast_ai_timeout_seconds": 8,
    "fast_ai_reasoning_effort": None,
    "frame_vision_enabled": False,
    "fast_ai_vision_model": None,
    "frame_vision_timeout_seconds": 35,
    "frame_capture_timeout_seconds": 12,
    "frame_extractor_path": None,
    "film_fact_prefetch_enabled": True,
    "doesthedogdie_api_key": None,
}


def ensure_private_dir(path: Path) -> None:
    missing = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    if missing:
        try:
            path.chmod(0o700)
        except OSError:
            try:
                path.rmdir()
            except OSError:
                pass
            raise


_HAS_FCHMOD = hasattr(os, "fchmod")
_IS_WINDOWS = os.name == "nt"


def _windows_current_user_sid() -> str:
    result = subprocess.run(
        ["whoami", "/user", "/fo", "csv", "/nh"],
        check=True,
        capture_output=True,
        timeout=5,
    )
    text = result.stdout.decode("utf-8", errors="replace")
    row = next(csv.reader(text.splitlines()), [])
    if len(row) < 2 or not re.fullmatch(r"S-1-[0-9-]+", row[1]):
        raise OSError("could not determine the current Windows user SID")
    return row[1]


def _chmod_private_file(fd: int, path: Path) -> None:
    if _HAS_FCHMOD:
        os.fchmod(fd, 0o600)
        return
    os.chmod(path, 0o600)
    if _IS_WINDOWS:
        sid = _windows_current_user_sid()
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"*{sid}:(F)"],
            check=True,
            capture_output=True,
            timeout=5,
        )


def write_private_text(path: Path, text: str) -> None:
    ensure_private_dir(path.parent)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent), text=True)
    temp_path = Path(temporary)
    try:
        handle = os.fdopen(fd, "w", encoding="utf-8")
        fd = -1
        with handle:
            _chmod_private_file(handle.fileno(), temp_path)
            handle.write(text)
        os.replace(temp_path, path)
    except Exception:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise


def load_config(path: Path) -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                config.update(stored)
        except json.JSONDecodeError:
            backup = path.with_suffix(path.suffix + ".invalid")
            path.replace(backup)
    changed = False
    pairing_code = str(config.get("telegram_pairing_code") or "")
    if config.get("telegram_owner_user_id") is None and (not pairing_code or pairing_code == "generated-on-first-run"):
        config["telegram_pairing_code"] = f"{secrets.randbelow(1_000_000):06d}"
        changed = True
    access_token = str(config.get("web_access_token") or "")
    if not access_token or access_token == "generated-on-first-run":
        config["web_access_token"] = secrets.token_urlsafe(18)
        changed = True
    if changed:
        save_config(path, config)
    return config


def save_config(path: Path, config: dict[str, Any]) -> None:
    ensure_private_dir(path.parent)
    write_private_text(path, json.dumps(config, indent=2, sort_keys=True) + "\n")


class AccessController:
    """Restrict the companion to one paired Telegram user."""

    def __init__(self, config_path: Path, config: dict[str, Any]):
        self.config_path = config_path
        self.config = config

    @property
    def owner_user_id(self) -> Optional[int]:
        value = self.config.get("telegram_owner_user_id")
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def owner_chat_id(self) -> Optional[int]:
        value = self.config.get("telegram_owner_chat_id")
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def is_owner(self, interaction: TelegramInteraction) -> bool:
        owner = self.owner_user_id
        owner_chat = self.owner_chat_id
        return owner is not None and interaction.user_id == owner and owner_chat is not None and interaction.chat_id == owner_chat

    def try_pair(self, interaction: TelegramInteraction) -> bool:
        """Pair /start <code>; returns True only when pairing succeeds."""
        if self.owner_user_id is not None:
            return False
        expected = str(self.config.get("telegram_pairing_code") or "")
        parts = interaction.text.strip().split()
        if len(parts) == 2 and parts[0] == "/start" and parts[1] == expected:
            self.config["telegram_owner_user_id"] = interaction.user_id
            self.config["telegram_owner_chat_id"] = interaction.chat_id
            self.config["telegram_pairing_code"] = None
            save_config(self.config_path, self.config)
            pairing_file = self.config_path.parent / "PAIRING_CODE.txt"
            try:
                pairing_file.unlink(missing_ok=True)
            except OSError:
                pass
            return True
        return False

    def pairing_instructions(self) -> str:
        return (
            "This Spool for Plex is not paired yet. Use the pairing code written "
            "to PAIRING_CODE.txt during local installation, then send `/start <code>` "
            "from the Telegram account that should own it."
        )
