# Free open-source launch kit

This folder is the hands-off launch package for releasing Spoolie as free open-source software while keeping the repository private until the owner explicitly approves go-live.

The launch shape is:

- **Price:** free forever; no paid tier, license activation, account system, or feature paywall.
- **License:** MIT, with no trademark rights granted.
- **Distribution:** a GitHub release containing the verified source zip and SHA-256 sidecar.
- **Optional support:** a tip jar only. Ko-fi is the verified optional tip jar at `https://ko-fi.com/probablyricky`. Support must never be framed as required.
- **Outreach:** small, honest posts to Plex and Jellyfin communities after checking current subreddit rules.

## New in this Spoolie preview

- Local-only QR phone setup — no external QR API sees the private link.
- One-tap catch-up from local text subtitles with an offline fallback.
- Library actor lookup using only the user’s own Plex/Jellyfin library.
- Letterboxd-compatible CSV export for the watch journal/bookmarks, with spreadsheet formula-injection neutralization.
- Faster 5-second default fast-AI timeout and clearer offline fallbacks when AI, Telegram, subtitles, or content-warning keys are not configured.

## Use order

1. Build and verify the release with `python3 tools/build_release.py`.
2. Review [release-notes.md](release-notes.md) and update the exact checksum before creating the GitHub release.
3. Review the screenshots in `assets/`; regenerate them with `PYTHONPATH=src python3 tools/capture_launch_assets.py` if the UI changes.
4. Give users [install.md](install.md); the same file is included inside the release zip.
5. Review [reddit-drafts.md](reddit-drafts.md) against the current rules of each subreddit.
6. Complete [go-live-checklist.md](go-live-checklist.md) only when the owner is ready to approve public release.
7. Keep the repository private, do not create the public release, and do not post externally until explicit owner approval.

## Files

| File | Purpose |
| --- | --- |
| `assets/launch-cover.png` | social/release hero image |
| `assets/gallery-setup.png` | guided setup screenshot for release notes or posts |
| `assets/gallery-idle.png` | private idle-state screenshot |
| `assets/gallery-active.png` | active second-screen screenshot |
| `assets/feature-setup-qr.png` | local-only QR phone setup screenshot |
| `assets/feature-companion.png` | tall feature layout showing catch-up, actor lookup, journal, and export controls |
| `install.md` | beginner install instructions included in the zip |
| `release-notes.md` | ready-to-review GitHub release notes |
| `reddit-drafts.md` | ready-to-review r/PleX and r/jellyfin post drafts |
| `go-live-checklist.md` | final private-to-public release gate |

## Support positioning

Use soft, optional language only:

> Spoolie is free and open source. If it saves your movie night and you want to support continued fixes, there is an optional tip link; it is never required.

Do not promise support response times, feature roadmaps, or ongoing maintenance merely because someone tips.
