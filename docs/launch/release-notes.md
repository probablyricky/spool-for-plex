# Spoolie 0.1.0 release notes

Spoolie is a free, open-source, local-first second screen for Plex and Jellyfin. It watches playback on your own server and answers spoiler-safe questions beside the TV without sending your library catalog to a hosted service.

## New in this Spoolie preview

- Local-only QR phone setup — no external QR API sees the private link.
- One-tap catch-up from local text subtitles with an offline fallback.
- Library actor lookup using only the user’s own Plex/Jellyfin library.
- Letterboxd-compatible CSV export for the watch journal/bookmarks, with spreadsheet formula-injection neutralization.
- Faster 5-second default fast-AI timeout and clearer offline fallbacks when AI, Telegram, subtitles, or content-warning keys are not configured.

## Install

1. Download `spoolie-0.1.0.zip` from this release.
2. Optionally verify it against `spoolie-0.1.0.zip.sha256` before unzipping.
3. Follow [`docs/launch/install.md`](install.md) inside the zip, or read the rendered copy in the repository.

Quick path:

```bash
unzip spoolie-0.1.0.zip
cd spoolie
docker compose up --build
```

Then open the exact first-run setup link printed in the local Docker logs.

## What is included

- Plex and Jellyfin playback support
- spoiler-safe progress, catch-up, recap, dialogue, cast, director, year, facts, bookmarks, and time-remaining answers
- mobile-first installable PWA with artwork and local watch journal
- guided localhost setup with locally generated QR phone pairing
- optional local Ollama or OpenAI-compatible AI recaps
- library actor lookup and Letterboxd-compatible CSV export
- optional DoesTheDogDie sensitive-content checks with your own API key
- Docker and Python install paths (one small pinned QR dependency)
- MIT license

## Privacy and safety defaults

- loopback-only web binding by default
- LAN access is opt-in and token-protected
- no analytics, account system, hosted service, or library catalog upload
- media-server tokens stay in the local broker configuration
- media API requests do not use ambient proxy configuration
- setup and support logs must be redacted before sharing

## Known limits

- full recaps and scene explanations are best with text subtitles plus a configured AI endpoint; without AI they fall back to bounded local subtitle excerpts
- image-only subtitles such as PGS have limited text evidence
- DoesTheDogDie results are broad community reports, not complete guarantees
- this is an early open-source release; expect setup friction and please report it with redacted logs

## Supporting the project

Spoolie is free and open source. Optional Ko-fi tips are welcome but never required: `https://ko-fi.com/probablyricky`

Independent software; not affiliated with, endorsed by, or sponsored by Plex or Jellyfin.
