#!/usr/bin/env python3
"""Verify Jellyfin client compatibility against the official Jellyfin Docker image.

The check creates a disposable loopback-only container, completes the first-run
wizard with random throwaway credentials, creates a temporary API key, and tests
Spoolie's real Jellyfin client. The container is always removed. No generated
credential is printed.
"""

from __future__ import annotations

import argparse
import json
import secrets
import string
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spool_for_plex.jellyfin import JellyfinClient  # noqa: E402

OFFICIAL_IMAGE = "jellyfin/jellyfin:latest"
AUTHENTICATE_PATH = "/Users" + "/AuthenticateByName"


class VerifyError(RuntimeError):
    pass


def run(args: list[str], timeout: int = 30) -> str:
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    if result.returncode != 0:
        raise VerifyError(result.stderr.strip() or f"command failed: {' '.join(args[:2])}")
    return result.stdout.strip()


def docker_port(container: str) -> int:
    output = run(["docker", "port", container, "8096/tcp"])
    first = output.splitlines()[0] if output else ""
    try:
        return int(first.rsplit(":", 1)[1])
    except (IndexError, ValueError) as exc:
        raise VerifyError("could not determine the disposable Jellyfin container port") from exc


def request(base_url: str, path: str, payload: Optional[dict[str, Any]] = None, token: Optional[str] = None, timeout: float = 5.0) -> tuple[int, bytes]:
    headers = {"Content-Type": "application/json"}
    if token is not None or path == AUTHENTICATE_PATH:
        authorization = 'MediaBrowser Client="spoolie-verify", Device="verify-container", DeviceId="spoolie-verify-device", Version="0.1"'
        if token:
            authorization += ', Token="' + token + '"'
        headers["Authorization"] = authorization
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        base_url + path,
        data=body,
        headers=headers,
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def wait_ready(base_url: str, timeout: float = 45.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, body = request(base_url, "/System/Info/Public")
            if status == 200:
                data = json.loads(body.decode("utf-8"))
                if data.get("Version"):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
        time.sleep(0.5)
    raise VerifyError("the disposable Jellyfin server did not become ready")


def expect_success(path: str, status: int, body: bytes) -> None:
    if status not in {200, 204}:
        raise VerifyError(f"Jellyfin setup step failed at {path} with HTTP {status}")


def verify(image: str, keep_container: bool = False) -> None:
    if image != OFFICIAL_IMAGE:
        raise VerifyError("this verification intentionally uses only the official jellyfin/jellyfin:latest image")
    run(["docker", "version"])
    inspect = subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if inspect.returncode != 0:
        print(f"pulling {image}…")
        run(["docker", "pull", image], timeout=600)
    container = "spoolie-jellyfin-verify-" + secrets.token_hex(4)
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
    container_id = ""
    try:
        container_id = run(["docker", "run", "-d", "--name", container, "-p", "127.0.0.1::8096", image], timeout=30)
        port = docker_port(container)
        base_url = f"http://127.0.0.1:{port}"
        public_info = wait_ready(base_url)
        if public_info.get("StartupWizardCompleted") is not False:
            raise VerifyError("disposable Jellyfin server unexpectedly did not start at the setup wizard")

        startup_deadline = time.time() + 15
        while True:
            status, _body = request(base_url, "/Startup/User")
            if status == 200:
                break
            if time.time() >= startup_deadline:
                raise VerifyError(f"Jellyfin startup user endpoint did not become ready: HTTP {status}")
            time.sleep(0.5)
        status, body = request(base_url, "/Startup/User", {"Name": "admin", "Password": password})
        expect_success("/Startup/User", status, body)
        status, body = request(
            base_url,
            "/Startup/Configuration",
            {"ServerName": "spoolie-verify", "UICulture": "en-US", "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"},
        )
        expect_success("/Startup/Configuration", status, body)
        status, body = request(base_url, "/Startup/RemoteAccess", {"EnableRemoteAccess": False, "EnableAutomaticPortMapping": False})
        expect_success("/Startup/RemoteAccess", status, body)
        status, body = request(base_url, "/Startup/Complete", {})
        expect_success("/Startup/Complete", status, body)

        status, body = request(base_url, AUTHENTICATE_PATH, {"Username": "admin", "Pw": password})
        if status != 200:
            raise VerifyError(f"could not authenticate the disposable Jellyfin admin user: HTTP {status}")
        user_token = str(json.loads(body.decode("utf-8")).get("AccessToken") or "")
        if not user_token:
            raise VerifyError("Jellyfin did not return a disposable user access token")

        status, body = request(base_url, "/Auth/Keys?app=" + urllib.parse.quote("spoolie-verify"), {}, token=user_token)
        expect_success("/Auth/Keys", status, body)
        status, body = request(base_url, "/Auth/Keys", token=user_token)
        if status != 200:
            raise VerifyError(f"could not list disposable Jellyfin API keys: HTTP {status}")
        keys = json.loads(body.decode("utf-8")).get("Items") or []
        api_key = next((str(item.get("AccessToken") or "") for item in keys if item.get("AppName") == "spoolie-verify"), "")
        if not api_key:
            raise VerifyError("the disposable Jellyfin API key was not created")

        client = JellyfinClient(base_url, api_key)
        identity = client.get_server_identity()
        sessions = client.get_sessions()
        actor_results = client.actor_library_items("No Such Actor", limit=1)
        if not identity.get("version"):
            raise VerifyError("Spoolie could not read the real Jellyfin server identity")
        if not isinstance(sessions, list):
            raise VerifyError("Spoolie did not parse the real Jellyfin sessions response as a list")
        if actor_results:
            raise VerifyError("empty real Jellyfin library unexpectedly returned actor results")
        print(f"verified official Jellyfin Docker image {image}")
        print(f"server version: {identity['version']}")
        print(f"client identity, sessions, and empty-library actor lookup: ok ({len(sessions)} active sessions)")
        print("disposable credentials were not printed")
    finally:
        if container_id and not keep_container:
            subprocess.run(["docker", "rm", "-f", container], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Spoolie against a real official Jellyfin Docker container")
    parser.add_argument("--keep-container", action="store_true", help="leave the disposable container running for manual debugging")
    args = parser.parse_args()
    try:
        verify(OFFICIAL_IMAGE, keep_container=args.keep_container)
    except (VerifyError, subprocess.TimeoutExpired) as exc:
        print(f"jellyfin docker verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
