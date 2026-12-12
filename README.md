# Spoolie

Spoolie is a free, open-source, local-first second screen for movie night. It watches playback on your own Plex or Jellyfin server, answers spoiler-safe questions beside the TV, and turns a phone into a cinematic companion without sending your library to a hosted service.

![Spoolie dark cinema companion banner](docs/launch/assets/launch-cover.png)

## What users can expect

- **One-tap catch-up** — reads the last few minutes of local text subtitles, strictly up to the current playback boundary; with Ollama or an OpenAI-compatible endpoint, the same lane can produce a tighter AI recap.
- **Spoiler-safe questions** — recaps, scene explanations, typed questions, and dialogue lookup never use subtitle content after the current playback position.
- **Fast built-in answers** — progress, cast, director, release year, recent dialogue, facts, time remaining, and bookmarks work locally even before optional AI is configured.
- **Library actor lookup** — tap a cast member to answer “what else have I seen them in?” using only the user’s own Plex or Jellyfin library.
- **Watch journal and bookmarks** — reactions and finished/stopped playback stay local, then can export as a Letterboxd-compatible CSV with spreadsheet formula-injection neutralization.
- **Local QR phone setup** — after setup, Spoolie generates the private phone link as a QR code on-device; no external QR API sees the link or token.
- **A real phone app feel** — the mobile-first interface is an installable PWA with artwork, progress, quick actions, reactions, and responsive layouts.
- **Plex and Jellyfin** — one product supports both home media servers through a clean backend adapter.
- **Private by default** — loopback binding, token-protected local access, no analytics, no account system, and no library catalog upload.
- **Optional sensitive-content checks** — DoesTheDogDie community warnings can be enabled with your own API key and include the required attribution.

Telegram is not required. It is only an optional owner notification/companion transport for advanced setups; the browser second screen and all built-in local answers work without it.

## Interface

| Guided local QR setup | Live companion | Full phone layout |
| --- | --- | --- |
| ![Spoolie local QR setup](docs/launch/assets/feature-setup-qr.png) | ![Spoolie live companion](docs/launch/assets/gallery-active.png) | ![Spoolie full phone layout](docs/launch/assets/feature-companion.png) |

Spoolie is independent software. It is not affiliated with, endorsed by, or sponsored by Plex. **Spoolie** is the unique product name; “for Plex” and “Jellyfin” are used only to describe compatibility.

## Quick start with Docker

Prerequisites: Docker and a running Plex or Jellyfin server.

```bash
unzip spoolie-0.1.0.zip
cd spoolie
docker compose up --build
```

The release zip is the beginner install path. A git clone is only needed for development.

Open the guided setup page on the same machine:

```text
http://127.0.0.1:8787/setup
```

The wizard asks for:

1. Plex or Jellyfin
2. server URL (`http://host.docker.internal:32400` for Plex or `http://host.docker.internal:8096` for Jellyfin when the media server runs directly on the Docker host)
3. server API token
4. optional local/hosted AI endpoint and model
5. optional DoesTheDogDie API key
6. whether phones on your trusted home LAN may open the second screen

After setup, scan the locally generated QR code or open the private URL written to `WEB_URL.txt`. With Docker, print it with `docker compose exec spool cat /data/WEB_URL.txt`. On iPhone/Android, use the browser’s **Add to Home Screen** action to install it like an app.

> Docker publishes `127.0.0.1:8787` only by default. To use a phone on the same LAN, either edit the compose port line intentionally or keep the app loopback-only and access it through a private overlay network such as Tailscale.

## Quick start without Docker

Requires Python 3.9+. The only runtime package dependency is the mature, pinned `qrcode` Python package used to render phone-setup QR codes locally.

```bash
python3 -m pip install .
spoolie
```

Then open `http://127.0.0.1:8787/setup` in a browser on that machine.

For a source checkout:

```bash
python3 -m pip install -e .
PYTHONPATH=src python3 run_broker.py
```

## Using the second screen

While something is playing, the phone interface shows:

- artwork, title, episode context, playback state, and progress
- quick actions for catch-up, recap, explain this scene, who is that, recent dialogue, actor library lookup, director, year, filming locations, time left, bookmarks, and sensitive-content checks
- typed spoiler-safe questions with inline answers when local evidence or the configured AI lane can answer
- cast cards with per-actor “in your library” lookup
- rotating production facts from local metadata and cached Wikidata facts when available
- reaction bookmarks, a local watch journal, and a Letterboxd-compatible CSV export link
- responsive portrait, landscape, tablet, and compact Picture-in-Picture-friendly layouts

Local instant answers do not require AI. Offline recap/explain fallbacks use readable text subtitles when available; fuller AI recaps need subtitles plus either local Ollama or an OpenAI-compatible provider. Sensitive-content checks need a DoesTheDogDie API key. Questions outside those lanes can be forwarded to a user-owned automation webhook when one is configured; otherwise the app says plainly what is missing instead of silently failing.

## Configuration and privacy

Runtime configuration lives outside the repository:

- Docker: the `spoolie-data` volume at `/data`
- macOS: `~/Library/Application Support/Spoolie`
- Linux: `~/.local/share/spoolie` unless `XDG_DATA_HOME` or `SPOOL_DATA_DIR` overrides it
- Windows: `%APPDATA%\\Spoolie`

The config file is written with owner-only permissions. Tokens are never printed in logs. Setup is available only from localhost; after the first run, reopening it requires the private access token so it can act as a protected settings page.

Security model:

- web server binds to `127.0.0.1` by default
- LAN access is opt-in and still requires the random access token
- no public tunnel or port-forwarding is created
- media-server tokens stay in the local broker process/config
- playback telemetry stays local; only compact user-triggered events leave when a user configures the optional webhook
- artwork proxying is restricted to media-server metadata paths
- setup is rejected for URLs with embedded credentials or non-HTTP schemes

See [docs/security.md](docs/security.md) for the full threat model and launch checklist.

## Development

```bash
python3 -m pip install -e .
python3 -m pip install "pytest==9.2.0; python_version >= '3.10'" "pytest==8.3.5; python_version < '3.10'"
PYTHONPATH=src python3 -m pytest tests/
pipx run ruff==0.17.7 check src tests tools
python3 -m compileall -q src tools run_broker.py
```

Useful local demo without credentials:

```bash
python3 tools/demo.py
```

Repository layout:

```text
src/spool_for_plex/       broker, Plex/Jellyfin adapters, web app, AI/content helpers
src/spool_for_plex/web_assets/  mobile-first PWA HTML/CSS/JS
tests/                    unit and local HTTP tests
tools/                    release builder, live smoke check, credential-free demos, and asset capture
docs/                     setup, security, launch, and operations guides
examples/                 sample payloads used by parser tests
```

## Support the project

Spoolie is free and open source. If it saves your movie night, optional support is available through [Ko-fi](https://ko-fi.com/probablyricky); no feature is paywalled and no payment is required.

## Product launch material

- [Free open-source launch kit](docs/launch/README.md) — real UI assets, install guide, release notes, Reddit drafts, and go-live checklist
- [Beginner launch playbook](docs/launch-playbook.md)
- [User setup guide](docs/setup.md)
- [Security and privacy model](docs/security.md)
- [Operations and troubleshooting](docs/operations.md)

## License

MIT license — see [LICENSE](LICENSE). The license does not grant rights to Plex, Jellyfin, DoesTheDogDie, or Spoolie trademarks.
