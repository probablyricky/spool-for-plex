# Operations and troubleshooting

## Everyday commands

```bash
docker compose up --build   # start or rebuild
docker compose logs -f      # watch logs
docker compose down         # stop
```

Source checkout test commands:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 run_broker.py --once
```

## Data and rollback

Runtime data lives in the Docker volume or platform data directory. Before an upgrade, back it up:

```bash
docker run --rm -v spool-for-plex_spoolie-data:/data -v "$PWD:/backup" alpine tar czf /backup/spoolie-data-backup.tgz -C /data .
```

To roll back, check out the previous version, rebuild, and restore the backup only if the new version cannot read the state.

## Common problems

### Setup page will not open

Confirm the container is running and the port is loopback-published:

```bash
docker compose ps
curl -I http://127.0.0.1:8787/setup
```

### Docker cannot reach Plex or Jellyfin on the same computer

`127.0.0.1` inside a container means the container itself, not the host. Use `host.docker.internal`; the included compose file maps it to the host on Linux as well as Docker Desktop platforms. Only use trusted local networks.

### The phone cannot open the screen

The default is intentionally loopback-only. Enable LAN access during setup or adjust the compose port line, then use the private URL from `WEB_URL.txt`. Prefer Tailscale for remote access.

### Recap or scene explanation does not answer

These features need all of the following:

1. text subtitles available from the media server
2. an AI endpoint and model configured
3. enough spoiler-bounded subtitle evidence

Image-based subtitles such as PGS cannot currently be read by the text subtitle lane.

### Who-is-that falls back to cast

Visual frame capture is Plex-specific and currently depends on the macOS AVFoundation helper. The safe fallback is the cast list. Jellyfin uses cast/facts rather than visual recognition in this version.

### Sensitive-content lookup says a key is missing

Add a DoesTheDogDie API key in setup or set `DOESTHEDOGDIE_API_KEY` before starting the app.

## Upgrade checklist

1. Back up runtime data.
2. Pull the new version.
3. Run tests if using a source checkout.
4. Rebuild and start.
5. Open `/api/state` or the second screen and confirm playback appears.
