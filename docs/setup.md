# User setup guide

This guide assumes no programming experience. The goal is simple: get Spool running on the computer that already runs Plex or Jellyfin, then open it on a phone.

## 1. Install Docker

Install Docker Desktop or Docker Engine on the computer that stays on during movie night.

- macOS/Windows: install Docker Desktop
- Linux: install Docker Engine and the Compose plugin

Check that it works:

```bash
docker --version
docker compose version
```

## 2. Download and start Spool

Download `spool-for-plex-0.1.0.zip` from the GitHub release, then:

```bash
unzip spool-for-plex-0.1.0.zip
cd spool-for-plex
docker compose up --build
```

Leave this window running. In that window, copy the exact `First-run setup` link printed by Spool and open it on the same computer. It contains a one-time security nonce and looks like:

```text
http://127.0.0.1:8787/setup?setup_nonce=...
```

If you already closed the startup output, run `docker compose logs spool` in another terminal and copy the newest full setup link.

If the computer is a server without a browser, use SSH port forwarding instead of exposing setup publicly:

```bash
ssh -L 8787:127.0.0.1:8787 user@your-server
```

Then open the exact printed setup link on your own computer, replacing the host/port only if your SSH forward uses different values.

## 3. Choose Plex or Jellyfin

The setup page tests the connection before saving it.

### Plex token

Use the Plex account that owns or administers the server. A common way to find the token is:

1. Open Plex Web in a browser.
2. Open a movie or episode details page.
3. Choose the XML/info view if your Plex version exposes it.
4. Copy the `X-Plex-Token` value from the local XML URL or server token source.

Keep the token private. It can read and control parts of your Plex server.

### Jellyfin API key

1. Open the Jellyfin Dashboard.
2. Go to **Dashboard → API Keys**.
3. Create a new key named `Spool`.
4. Paste that key into setup.

For the normal Docker install with Jellyfin running directly on the same computer, use `http://host.docker.internal:8096`. The included compose file already maps that hostname to the host. If Spool is installed directly without Docker, use `http://127.0.0.1:8096` instead.

## 4. Optional: local AI for recaps and scene explanations

The private recommended path is Ollama because subtitle excerpts stay on your machine.

1. Install Ollama.
2. Start it.
3. Pull a small model, for example:

```bash
ollama pull llama3.2:3b
```

4. In Spool setup, use:

```text
AI endpoint: http://host.docker.internal:11434/v1
AI model: llama3.2:3b
AI API key: leave blank
```

If Spool is installed directly without Docker, use `http://127.0.0.1:11434/v1` instead.

Hosted OpenAI-compatible providers also work, but they receive limited playback metadata and spoiler-bounded subtitle excerpts. Only choose that if the privacy tradeoff is acceptable.

## 5. Optional: sensitive-content warnings

1. Create a DoesTheDogDie API key.
2. Paste it into the optional setup field.
3. Ask “Sensitive content?” while something plays.

Answers are broad community reports, not guarantees, and display the required attribution: “Powered by DoesTheDogDie.com”.

## 6. Put it on your phone

After setup, find the private link in `WEB_URL.txt`. With Docker, print it with:

```bash
docker compose exec spool cat /data/WEB_URL.txt
```

Open the network link on the phone. In Docker, replace `127.0.0.1` in that link with the host computer’s LAN IP because the container cannot know the host’s LAN address. Then use the browser’s **Add to Home Screen** action.

The link contains a random local access token. Treat it like a password and do not post it publicly.

## 7. Change settings later

Open `http://127.0.0.1:8787/setup` on the machine running Spool. After first-run setup, the page asks for the private access token. Saved secret fields can be left blank to keep their current values.

## 8. LAN access decision

The safest default is loopback-only. Phone access usually needs LAN access or a private overlay network.

- Same trusted home network: enable LAN access in setup and, for Docker, edit the compose port mapping intentionally from `127.0.0.1:8787:8787` to `8787:8787`.
- Away from home: prefer Tailscale or another private network. Do not port-forward Spool directly to the internet.
