# Reddit launch drafts

These drafts are ready for owner review, not posted. Before posting, read the current subreddit rules and recent self-promotion posts; if a community requires mod approval or a weekly thread, use that path instead. Do not post both drafts at the same time if that would look like spam.

Repository link after go-live: `https://github.com/probablyricky/spool-for-plex`  
Release link after go-live: `https://github.com/probablyricky/spool-for-plex/releases/latest`  
Optional support link: `https://ko-fi.com/probablyricky`

## New in this Spoolie preview

- Local-only QR phone setup — no external QR API sees the private link.
- One-tap catch-up from local text subtitles with an offline fallback.
- Library actor lookup using only the user’s own Plex/Jellyfin library.
- Letterboxd-compatible CSV export for the watch journal/bookmarks, with spreadsheet formula-injection neutralization.
- Faster 5-second default fast-AI timeout and clearer offline fallbacks when AI, Telegram, subtitles, or content-warning keys are not configured.

## r/PleX draft

**Title:** I made a free open-source second screen for Plex that avoids spoilers

Hi r/PleX — I built Spoolie, a free open-source local-first second screen for movie night.

It watches playback on your own Plex server and turns a phone into an installable companion web app. It can answer things like “how much is left?”, “who directed this?”, “what did they just say?”, and “what just happened?” while bounding answers to your exact playback position so it does not spoil the ending.

A few details:

- free and MIT-licensed open source
- local-first: no account, analytics, hosted service, or library catalog upload
- runs with Docker beside your existing Plex server
- installs on a phone as a PWA through the browser
- one-tap catch-up from local subtitles, local QR phone setup, actor lookup across your own library, and Letterboxd CSV export
- optional local Ollama or OpenAI-compatible recaps if you configure them
- also supports Jellyfin

Repository and install guide: `https://github.com/probablyricky/spool-for-plex`

It is an early release, so I am especially interested in setup feedback from people already running Plex at home. If you try it, please do not post tokens or private access links; the install guide explains how to redact logs.

Spoolie is free. If it is useful and you want to support fixes, there is an optional Ko-fi tip link, but it is not required and nothing is paywalled: `https://ko-fi.com/probablyricky`

Independent project; not affiliated with or endorsed by Plex.

## r/jellyfin draft

**Title:** Free open-source second screen with Jellyfin support

Hi r/jellyfin — I built Spoolie, a free open-source local-first second screen for movie night, and it includes Jellyfin support.

It watches playback on your own server and turns a phone into an installable companion web app. It can answer spoiler-safe questions like “how much is left?”, “who directed this?”, “what did they just say?”, and “what just happened?” because answers are bounded to your current playback position.

A few details:

- free and MIT-licensed open source
- local-first: no account, analytics, hosted service, or library catalog upload
- uses a Jellyfin API key you create yourself
- runs with Docker beside your existing server
- installs on a phone as a PWA through the browser
- one-tap catch-up from local subtitles, local QR phone setup, actor lookup across your own library, and Letterboxd CSV export
- optional local Ollama or OpenAI-compatible recaps if you configure them

Repository and install guide: `https://github.com/probablyricky/spool-for-plex`

Jellyfin support is verified against the official Jellyfin Docker image, but setup feedback would be especially useful. If you share logs, please redact tokens and private access links first; the install guide includes the exact command.

Spoolie is free. If it is useful and you want to support fixes, there is an optional Ko-fi tip link, but it is not required and nothing is paywalled: `https://ko-fi.com/probablyricky`

Independent project; not affiliated with or endorsed by Jellyfin.

## Optional image note

If the subreddit allows image posts, use `assets/launch-cover.png` as the post image and keep the text above as the body or first comment according to that community’s norm.
