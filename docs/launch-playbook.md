# Free open-source launch playbook

This is the beginner path to releasing Spoolie as a useful free project quickly without pretending it is a giant company. It replaces the earlier paid-beta plan.

The product is now:

- **free forever** — no paid tier, checkout, license activation, account system, or feature paywall
- **open source** — MIT license
- **local-first** — users run it beside their own Plex or Jellyfin server
- **optionally supported** — an optional Ko-fi tip jar exists, but tips are never required

## New in this Spoolie preview

- Local-only QR phone setup — no external QR API sees the private link.
- One-tap catch-up from local text subtitles with an offline fallback.
- Library actor lookup using only the user’s own Plex/Jellyfin library.
- Letterboxd-compatible CSV export for the watch journal/bookmarks, with spreadsheet formula-injection neutralization.
- Faster 5-second default fast-AI timeout and clearer offline fallbacks when AI, Telegram, subtitles, or content-warning keys are not configured.

## Why free fits this launch

A paid consumer beta creates expectations around checkout reliability, refunds, taxes, support response time, and commercial polish. Spoolie is useful now, but it is still early and setup-heavy. Releasing it free lowers the promise to something honest: here is a useful local tool, please try it and report friction.

Free does not mean careless. The privacy defaults, release checksum, install guide, smoke check, and go-live checklist still matter because public users will trust the project with powerful media-server tokens.

## Fastest realistic launch

The fastest credible launch is:

1. Keep the repository private while the release candidate is reviewed.
2. Run the live media-server smoke check on the owner’s real setup.
3. Make the GitHub repository public only after explicit owner approval.
4. Publish a GitHub release with the verified zip and `.sha256` sidecar.
5. Post one careful community announcement, starting with the community most likely to tolerate a self-hosted early release.
6. Collect setup friction in GitHub issues and fix the top onboarding problems before broader promotion.

An App Store launch is not the fast path. It would require Apple developer enrollment, review, native packaging or a wrapped PWA, privacy disclosures, and a much higher support expectation. The PWA already gives users an installable phone icon without waiting for Apple review.

## Support / tip jar setup

Use at most one primary support link at launch so the project does not feel monetized.

Recommended default: Ko-fi at `https://ko-fi.com/probablyricky`.

The owner verified `https://ko-fi.com/probablyricky`. Keep tips optional and never frame them as required.

Prepared language:

> Spoolie is free and open source. If it saves your movie night and you want to support fixes, there is an optional tip link. It is never required, and nothing is paywalled.

Do not promise roadmap items, response times, feature priorities, or ongoing maintenance in exchange for tips.

## Cost picture

- source code and GitHub public repository: `$0`
- Docker/PWA path on existing hardware: `$0`
- release hosting through GitHub Releases: `$0`
- landing page: `$0` initially because the README can be the landing page
- local AI through Ollama: `$0` before the user’s own hardware/power cost
- hosted AI: depends on the user’s own provider/key, never a required app cost

Do not pay for ads or a domain before the first wave of real setup feedback.

## Launch-day order

1. Rebuild the zip after the final commit:

   ```bash
   python3 tools/build_release.py
   cd dist && sha256sum -c spoolie-0.1.0.zip.sha256
   ```

2. Run the live Plex or Jellyfin smoke check with the real server while media is playing.
3. Complete `docs/launch/go-live-checklist.md`.
4. Make the repository public only after explicit approval.
5. Create the `v0.1.0` GitHub release using `docs/launch/release-notes.md`.
6. Upload both release assets:

   - `dist/spoolie-0.1.0.zip`
   - `dist/spoolie-0.1.0.zip.sha256`

7. Post the appropriate draft from `docs/launch/reddit-drafts.md` only after checking the subreddit’s current rules.

## Community post positioning

The post should sound like a person sharing a useful project, not a company launching a product.

Use this core description:

> I built a local-first second screen for Plex/Jellyfin. It answers “who is that?”, “what just happened?”, “what did they say?”, and “how much is left?” while respecting your exact playback position so it does not spoil the ending. It runs on your own machine, has no account or analytics, and installs on your phone as a PWA. It is free and open source; I’d especially love setup feedback from people who already run a home media server.

Do not use urgency, fake scarcity, upvote requests, startup buzzwords, or claims that the app is polished beyond reality.

## Metrics that matter

For a free project, measure activation rather than sales:

1. release zip downloads
2. GitHub stars/watchers as weak interest signals
3. setup issues opened
4. time from first issue report to useful maintainer response
5. activation: user sees live playback in Spoolie
6. repeated use: user reports using it on two separate movie nights
7. optional tips as a weak appreciation signal, never a target that changes user-facing behavior

## Decision checkpoints

**After the first setup issues:** fix onboarding friction before adding features.  
**After repeated use reports:** improve artwork, subtitle handling, and release packaging.  
**If many users ask for hosted service:** treat that as a separate security/privacy design problem, not an obvious next step.  
**If almost nobody uses it:** interview people who looked but did not install; the problem may be positioning, Docker friction, token setup, or lack of demand.

## Support rules

- Ask users for redacted Docker logs and setup screenshots, never tokens or URLs containing `setup_nonce=`/`k=` values.
- Use this redaction command in support requests:

  ```bash
  docker compose logs --tail=100 spool 2>&1 | sed -E 's/(setup_nonce=)[^[:space:]&]+/\1REDACTED/g; s/([?&]k=)[^[:space:]&]+/\1REDACTED/g'
  ```

- Do not promise fixed response times.
- Rotate any real token immediately if it is accidentally posted.
- Do not let a tip influence privacy, safety, or security decisions.

## Approval boundary

The assistant can prepare code, docs, screenshots, drafts, release artifacts, checksums, and audit evidence. The owner must explicitly approve before the repository becomes public, a release is published, sponsorship/tip accounts are enabled, launch posts are made, or a service is exposed beyond localhost/trusted LAN.
