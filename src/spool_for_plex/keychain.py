"""Secret lookup helpers.

Secrets are read from environment variables first and macOS Keychain second.
This module never logs or prints secret values.
"""

from __future__ import annotations

import os
import subprocess
from typing import Optional


def keychain_find(service: str, account: str) -> Optional[str]:
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def keychain_set(service: str, account: str, value: str) -> bool:
    try:
        result = subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-s",
                service,
                "-a",
                account,
                "-w",
                value,
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def load_secret(env_name: str, keychain_service: str, keychain_account: str) -> Optional[str]:
    value = os.environ.get(env_name)
    if value and value.strip():
        return value.strip()
    return keychain_find(keychain_service, keychain_account)
