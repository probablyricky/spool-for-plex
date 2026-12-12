# Security and privacy model

Spool is local-first consumer software. The design goal is that a buyer can use the useful parts without creating a cloud account or trusting a hosted operator with their media library.

## What stays local

- media-server tokens
- active playback state and progress
- artwork proxy requests
- bookmarks, reactions, and watch journal entries
- subtitle excerpts unless the customer intentionally configures a hosted AI provider
- runtime configuration, written owner-only where the operating system supports permissions

## Network exposure defaults

- The Python app binds to `127.0.0.1` by default.
- Docker Compose publishes `127.0.0.1:8787` by default; inside the container the app binds the primary container interface rather than every interface unless LAN access is explicitly enabled.
- LAN access is opt-in because phones normally need it.
- Even when LAN access is enabled, playback state, artwork, and actions require a random access token. The static app shell may load without data so installed PWAs can reuse a locally saved token.
- Setup is localhost-only. After completion it requires the private access token and no longer discloses the private link on the completion page.
- No tunnel, public port-forward, analytics endpoint, or account system is created.

## Input and proxy boundaries

- Server URLs must be root `http://` or `https://` URLs and cannot contain embedded credentials.
- Plex/Jellyfin identifiers are URL-encoded before use.
- Artwork proxying is restricted to media-server metadata paths, and external artwork URLs are not rendered by the second screen.
- Telegram, Plex/Jellyfin metadata, subtitles, AI output, and web content are treated as untrusted input.
- HTTP responses use `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and no-store caching for dynamic state.

## AI privacy choice

Local Ollama is the recommended private AI option. Hosted OpenAI-compatible providers are optional. If enabled, they may receive:

- title/episode metadata
- cast reference
- limited subtitle text ending at the current playback position
- for visual who-is-that, one low-resolution frame when supported

They should not receive the media-server token or the whole library catalog.

## Threat model quick version

Protected assets: media-server tokens, AI keys, local access token, playback history, subtitles, and the buyer’s watch journal.

Main attackers/risks: someone on the LAN scanning open ports, a malicious webpage trying to drive localhost, a leaked setup URL, a malicious media metadata payload, or a misconfigured reverse proxy.

Mitigations: loopback defaults, random access token on dynamic routes, localhost-only first-run setup, nonce-checked setup POST, owner-only config permissions, strict media path proxying, no cookies before pairing, no secret logging, no unauthenticated internet exposure.

Residual risks buyers must understand:

- Any token-protected LAN app can be attacked by a compromised device on the same LAN.
- The phone browser stores the local access token so the installed app can reopen. Treat the phone as trusted and use device lock protection.
- HTTP on a LAN is not encrypted. Use a private trusted LAN or an overlay network; do not expose the app publicly.
- Docker networking differs by platform. Check the actual server URL carefully.
- Sensitive-content data is community-sourced and incomplete.
- AI answers can be wrong even when spoiler-bounded.

## Launch checklist

- [ ] full unit tests pass
- [ ] `pre_ship_check.py . --fail-on high` has no unresolved critical/high findings
- [ ] `repo_standards_scan.py . --no-metadata` passes
- [ ] Docker image builds cleanly
- [ ] browser QA covers setup, locked state, mobile viewport, idle state, and playback state
- [ ] `tools/prelaunch_smoke.py` passes against a live Plex or Jellyfin playback session
- [ ] `tools/build_release.py` verifies the release zip and writes a matching SHA-256 file
- [ ] README matches the actual quickstart and limitations
- [ ] no real tokens or personal paths are committed
- [ ] rollback instructions are documented
