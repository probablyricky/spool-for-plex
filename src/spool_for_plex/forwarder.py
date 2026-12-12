"""Optional forwarding of compact events to a customer-owned webhook."""

from __future__ import annotations

from .net import secure_urlopen
import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .config import ensure_private_dir, write_private_text
from .media import private_or_local_hostname


class WebhookForwardError(RuntimeError):
    pass


class NullForwarder:
    """No-op lane used when the customer has not configured an automation webhook."""

    available = False

    def post_or_spool(self, payload: dict[str, Any]) -> bool:
        return False

    def flush_spool(self, limit: int = 20) -> int:
        return 0


class WebhookForwarder:
    available = True

    def __init__(self, webhook_url: str, spool_path: Path, timeout: float = 10.0):
        parsed = urllib.parse.urlsplit(webhook_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError("automation webhook must be an http:// or https:// URL without embedded credentials or fragments")
        if parsed.scheme == "http" and not private_or_local_hostname(parsed.hostname):
            raise ValueError("automation webhook must use https:// outside the local network")
        self.webhook_url = webhook_url
        self.spool_path = spool_path
        self.timeout = timeout
        self._spool_lock = threading.Lock()

    def post(self, payload: dict[str, Any]) -> None:
        envelope = dict(payload)
        envelope.setdefault("sent_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        envelope.setdefault("source", "spool-for-plex-broker")
        envelope.setdefault("schema_version", 1)
        body = json.dumps(envelope).encode("utf-8")
        request = urllib.request.Request(
            self.webhook_url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with secure_urlopen(request, timeout=self.timeout) as response:
                if response.status >= 400:
                    raise WebhookForwardError(f"automation webhook returned HTTP {response.status}")
        except Exception as exc:
            message = str(exc).replace(self.webhook_url, "[automation-webhook-url]")
            raise WebhookForwardError(message) from exc

    def spool(self, payload: dict[str, Any]) -> None:
        ensure_private_dir(self.spool_path.parent)
        try:
            self.spool_path.touch(exist_ok=True)
            self.spool_path.chmod(0o600)
        except OSError:
            pass
        line = json.dumps(payload, separators=(",", ":")) + "\n"
        with self._spool_lock:
            with self.spool_path.open("a", encoding="utf-8") as handle:
                handle.write(line)
            try:
                self.spool_path.chmod(0o600)
            except OSError:
                pass

    def post_or_spool(self, payload: dict[str, Any]) -> bool:
        try:
            self.post(payload)
            return True
        except WebhookForwardError:
            self.spool(payload)
            return False

    def flush_spool(self, limit: int = 20) -> int:
        if not self.spool_path.exists():
            return 0
        with self._spool_lock:
            lines = self.spool_path.read_text(encoding="utf-8").splitlines()
            remaining: list[str] = []
            sent = 0
            for index, line in enumerate(lines):
                if index >= limit:
                    remaining.append(line)
                    continue
                try:
                    self.post(json.loads(line))
                    sent += 1
                except (WebhookForwardError, json.JSONDecodeError):
                    remaining.extend(lines[index:])
                    break
            if remaining:
                write_private_text(self.spool_path, "\n".join(remaining) + "\n")
            else:
                self.spool_path.unlink(missing_ok=True)
            return sent
