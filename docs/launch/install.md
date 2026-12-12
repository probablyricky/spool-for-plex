# Spoolie install guide

This guide is written for users with no programming background. The goal is to get the free open-source release running beside your existing Plex or Jellyfin server, then install the second screen on your phone.

Estimated time: 10–15 minutes.

## What you need

- Plex Media Server or Jellyfin already running
- Docker Desktop or Docker Engine with Compose
- The computer that stays on during movie night
- Your Plex token or a Jellyfin API key
- A phone or tablet on the same trusted home network

## 1. Download and unzip

Download `spoolie-0.1.0.zip` from the GitHub release and unzip it. Open a terminal in the extracted `spoolie` folder.

## 2. Start Spoolie

```bash
docker compose up --build
```

Leave the terminal open. Watch for a line that begins with `First-run setup` and copy the exact full link. It will look like this, with a different random ending:

```text
http://127.0.0.1:8787/setup?setup_nonce=...
```

Open that exact link in a browser on the same computer.

If you closed the output, run this in the same folder and copy the newest full setup link:

```bash
docker compose logs spool
```

If the server has no browser, do not expose setup to the internet. Use SSH port forwarding instead:

```bash
ssh -L 8787:127.0.0.1:8787 user@your-server
```

Then open the exact setup link through that local forward.

## 3. Connect Plex or Jellyfin

The setup wizard tests the connection before saving it.

### Plex

1. Choose **Plex**.
2. For Docker on the same computer, use `http://host.docker.internal:32400`.
3. Paste the Plex token for the account that owns or administers the server.

Keep the token private. It can read and control parts of your Plex server.

### Jellyfin

1. Choose **Jellyfin**.
2. For Docker on the same computer, use `http://host.docker.internal:8096`.
3. In Jellyfin, open **Dashboard → API Keys**, create a key named `Spoolie`, and paste it into setup.

## 4. Optional: local AI recaps

Spoolie can answer many things locally without AI. Full AI recaps and scene explanations work best with text subtitles plus an AI model; built-in offline fallbacks can still show bounded subtitle excerpts when readable subtitles exist.

For the private local option, install Ollama and pull a small model:

```bash
ollama pull llama3.2:3b
```

Then use these setup values:

```text
AI endpoint: http://host.docker.internal:11434/v1
AI model: llama3.2:3b
AI API key: leave blank
```

Hosted OpenAI-compatible providers also work, but they receive limited playback metadata and spoiler-bounded subtitle excerpts. Choose that only if the privacy tradeoff is acceptable to you.

## 5. Optional: sensitive-content checks

Create a DoesTheDogDie API key and paste it into setup. Results are broad community reports, not complete guarantees, and include the required attribution: “Powered by DoesTheDogDie.com”.

## 6. Open it on your phone

After setup, print the private second-screen link:

```bash
docker compose exec spool cat /data/WEB_URL.txt
```

Open that link on your phone. If the link says `127.0.0.1`, replace that host with the LAN IP address of the computer running Docker. Then use the browser’s **Add to Home Screen** action.

The link contains a random access token. Treat it like a password and do not post it publicly.

## 7. If the phone cannot connect

The safest default is loopback-only. For phone use on your trusted home network:

1. Enable LAN access in Spoolie setup.
2. Edit `docker-compose.yml` and change the port line from `127.0.0.1:8787:8787` to `8787:8787`.
3. Restart with `docker compose up --build`.
4. Reopen the private link using the computer’s LAN IP.

For access away from home, use a private overlay network such as Tailscale. Do not port-forward Spoolie directly to the public internet.

## 8. If something does not work

Run these from the extracted folder:

```bash
docker compose ps
docker compose logs --tail=100 spool
```

Common fixes:

- **Docker cannot reach the media server:** inside Docker, `127.0.0.1` means the container. Use `host.docker.internal` as shown above.
- **Recap does not answer:** the item needs text subtitles and an AI endpoint. Image-only subtitles such as PGS are limited.
- **Sensitive-content check is missing:** add your DoesTheDogDie API key.
- **The private link stopped working:** make sure the container is still running and the phone is on the same trusted network or private overlay.

Before asking for help, first create a redacted log excerpt:

```bash
docker compose logs --tail=100 spool 2>&1 | sed -E 's/(setup_nonce=)[^[:space:]&]+/\1REDACTED/g; s/([?&]k=)[^[:space:]&]+/\1REDACTED/g'
```

Share that redacted excerpt and a screenshot of where setup stopped in a GitHub issue or support thread. Never send your Plex token, Jellyfin API key, AI key, private Spoolie access link, or an unredacted first-run setup link.
