# Gumroad listing copy

Ready-to-paste copy for the paid product and the free compatibility lead product. Keep both products private or draft until final approval.

## Paid product settings

- **Name:** Spool for Plex
- **Price:** `$7.99` one-time
- **Product type:** digital download
- **File to upload:** `dist/spool-for-plex-0.1.0.zip`
- **Checksum file:** keep `dist/spool-for-plex-0.1.0.zip.sha256` for seller verification; buyers do not need it
- **License:** personal use, one household media server
- **Refund policy:** 14 days if setup cannot be completed after following the guide and one support exchange

### Gumroad summary

Turn your phone into a private, spoiler-safe second screen for Plex or Jellyfin.

### Short description

Ask “what just happened?”, “who is that?”, “what did they say?”, or “how much is left?” without risking the ending. Spool runs locally beside your own Plex or Jellyfin server and installs on your phone as a progressive web app — no account, no analytics, and no media-library upload.

### Full product description

```markdown
# Spool for Plex

**A private second screen for movie night.**

Spool watches playback on your own Plex or Jellyfin server and turns your phone into a spoiler-safe companion. It answers the questions people actually whisper during a movie:

- What just happened?
- Who is that actor?
- What did they say?
- Who directed this?
- How much time is left?
- Is there sensitive content I should know about?

The important part: answers are bounded to your exact playback position. Spool is built so a recap or explanation does not use plot information past the moment you have watched.

## What you get

- Docker-based local installer
- Guided browser setup for Plex or Jellyfin
- Mobile-first second screen that can be added to your phone home screen
- Local instant answers for progress, time left, cast, director, release year, recent dialogue, bookmarks, and viewing facts
- Optional local AI recaps and scene explanations through Ollama
- Optional OpenAI-compatible AI provider support if you choose that privacy tradeoff
- Optional DoesTheDogDie sensitive-content lookups with your own API key
- Local reaction bookmarks and watch journal
- Customer setup guide and troubleshooting documentation

## Privacy posture

Spool is local-first:

- no Spool cloud account
- no analytics
- no media-library catalog upload
- media-server tokens stay on your machine
- loopback-only network binding by default
- token-protected local access when you intentionally enable LAN phone access

## Requirements

- A computer running Plex Media Server or Jellyfin
- Docker Desktop or Docker Engine with Compose
- A phone or tablet on the same trusted network for the second-screen experience
- Optional: Ollama for local AI recaps
- Optional: DoesTheDogDie API key for sensitive-content checks

## Honest limitations

This is a beta-quality consumer utility, not an official Plex product.

- Text recap features need text subtitles; image-only subtitles such as PGS are limited.
- Visual who-is-that recognition is Plex-specific and platform-dependent; the safe fallback is cast context.
- Sensitive-content warnings are community reports, not complete guarantees.
- AI answers can be wrong, even when spoiler-bounded.
- Setup requires Docker and a media-server token or API key.

## License and support

Personal-use license for one household media server. Beta support is by email/message within 24 hours when possible. If you cannot get Spool running after following the guide and one support exchange, request a refund within 14 days.

Independent software; not affiliated with, endorsed by, or sponsored by Plex. Plex compatibility is descriptive only. Jellyfin is similarly independent third-party software.
```

### Feature bullets for Gumroad

```text
• Spoiler-safe answers bounded to your exact playback position
• Works with Plex or Jellyfin on your own machine
• Mobile installable second screen — no app-store download needed
• Local-first privacy: no account, analytics, or library upload
• Optional local Ollama AI recaps and scene explanations
• Bookmarks, reactions, watch journal, cast, director, dialogue, and time-left cards
• Docker setup and beginner install guide included
```

### Tags/search keywords

```text
plex, jellyfin, home theater, second screen, media server, movie night, self-hosted, privacy, pwa, docker
```

## Free product settings

Use this as a separate `$0` Gumroad product for people who are curious but not ready to buy. It is not a trial of the application; it is a compatibility checklist and launch preview that collects interest honestly.

- **Name:** Spool compatibility checklist
- **Price:** `$0`
- **Product type:** digital download
- **File to upload:** `docs/gumroad/free-compatibility-checklist.md` as the free download
- **Goal:** email capture plus expectation-setting before purchase

### Free product copy

```markdown
# Spool compatibility checklist

A free two-minute checklist for deciding whether Spool for Plex fits your home theater setup before you buy.

Spool is a private second screen for Plex or Jellyfin. It lets your phone answer “who is that?”, “what just happened?”, “what did they say?”, and “how much is left?” without using plot information beyond your current playback position.

## You are a good fit if

- you already run Plex Media Server or Jellyfin
- you have a computer that stays on during movie night
- you can install or already use Docker
- you watch on a TV while keeping a phone nearby
- you prefer local software over another cloud account

## You may want to wait if

- you do not run Plex or Jellyfin
- you cannot run Docker on the server computer
- you expect a native iOS/Android app today
- most of your media uses image-only subtitles and you specifically want recaps
- you want official Plex support or endorsement

## Privacy snapshot

Spool has no account system, no analytics, and no media-library upload. Media-server tokens stay on your machine. The app binds to localhost by default and requires a private access token when you intentionally enable LAN phone access.

If this sounds like your setup, the paid beta is a one-time `$7.99` download with guided setup and a 14-day setup-fit refund policy.

Independent software; not affiliated with, endorsed by, or sponsored by Plex.
```

### Checkout confirmation / buyer message

```markdown
Thanks for trying the Spool beta.

Start with `docs/gumroad/customer-install.md` inside the zip. The short path is: unzip, run `docker compose up --build`, copy the exact first-run setup link printed in the local logs, connect Plex or Jellyfin, then open the private phone link from `WEB_URL.txt`.

Do not share the private link, first-run setup link, or your media-server token. If setup stalls, send redacted Docker logs and a screenshot of the setup step — never tokens or URLs containing `setup_nonce=` or `k=` values.
```
