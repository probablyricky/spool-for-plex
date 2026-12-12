# Spool for Plex 0.1.0 release notes

Spool for Plex is a free, open-source, local-first second screen for Plex and Jellyfin. It watches playback on your own server and answers spoiler-safe questions beside the TV without sending your library catalog to a hosted service.

## Install

1. Download `spool-for-plex-0.1.0.zip` from this release.
2. Optionally verify it against `spool-for-plex-0.1.0.zip.sha256` before unzipping.
3. Follow [`docs/launch/install.md`](install.md) inside the zip, or read the rendered copy in the repository.

Quick path:

```bash
unzip spool-for-plex-0.1.0.zip
cd spool-for-plex
docker compose up --build
```

Then open the exact first-run setup link printed in the local Docker logs.

## What is included

- Plex and Jellyfin playback support
- spoiler-safe progress, recap, dialogue, cast, director, year, facts, bookmarks, and time-remaining answers
- mobile-first installable PWA with artwork and local watch journal
- guided localhost setup
- optional local Ollama or OpenAI-compatible AI recaps
- optional DoesTheDogDie sensitive-content checks with your own API key
- Docker and no-dependency Python install paths
- MIT license

## Privacy and safety defaults

- loopback-only web binding by default
- LAN access is opt-in and token-protected
- no analytics, account system, hosted service, or library catalog upload
- media-server tokens stay in the local broker configuration
- media API requests do not use ambient proxy configuration
- setup and support logs must be redacted before sharing

## Known limits

- recaps and scene explanations need text subtitles plus a configured AI endpoint
- image-only subtitles such as PGS have limited text evidence
- DoesTheDogDie results are broad community reports, not complete guarantees
- this is an early open-source release; expect setup friction and please report it with redacted logs

## Supporting the project

Spool is free and open source. Optional tips through GitHub Sponsors are welcome but never required: `https://github.com/sponsors/probablyricky`

Independent software; not affiliated with, endorsed by, or sponsored by Plex or Jellyfin.
