# Launch and monetization playbook

This is the beginner path to getting first paying users quickly without pretending the product is a giant company. It is written for a tomorrow launch: small, honest, paid beta.

## Positioning

**One-sentence pitch:** Spool for Plex is a private second screen that answers “what just happened?”, “who is that?”, and “how much is left?” without spoiling the ending.

**Best first customer:** a home-theater enthusiast who already runs Plex or Jellyfin on an always-on computer, watches on a TV, and keeps a phone nearby.

**Do not lead with AI.** Lead with the painful moments:

- “Wait, who is that actor?”
- “I looked away for ten seconds — what happened?”
- “Is this safe to watch?”
- “How much of the movie is left?”
- “I don’t want the ending spoiled.”

**Trust promise:** local-first, no account, no analytics, no library upload, loopback by default.

## Trademark-safe naming

Plex’s public trademark guidance says an app may use “for Plex” after a unique product name, and may say it “works with Plex.” It says not to use Plex or derivatives as the app name itself, not to copy Plex branding, and not to imply endorsement. Source: [Plex Trademarks and Guidelines](https://www.plex.tv/about/privacy-legal/plex-trademarks-and-guidelines/).

Practical rules:

- Product name: **Spool for Plex**
- Short brand in UI: **Spool**
- Marketing sentence: “Spool for Plex works with Plex and Jellyfin.”
- Always include: “Independent software; not affiliated with or endorsed by Plex.”
- Do not copy Plex’s orange/black visual identity or play-button logo style.
- Do not register a domain containing `plex` without checking the guidance and getting legal advice.

## Fastest realistic launch: paid beta tomorrow

The fastest credible launch is not an App Store launch. It is a paid beta download sold through Gumroad or Stripe Managed Payments, with Docker-based setup and a private feedback loop.

### Why not Apple App Store tomorrow

An App Store product would require Apple developer enrollment, app review, native packaging or a wrapped PWA, privacy nutrition labels, and support for app-store purchase rules. That is not the fastest path. The PWA already gives buyers an installable phone icon without waiting for Apple review.

### Recommended offer

**Beta price:** `$7.99` one-time for personal use

**Free tier:** a separate `$0` compatibility checklist product for email capture and expectation-setting

**Future regular price:** revisit after beta evidence; do not promise ongoing updates unless support becomes a real commitment

Rationale: this is a niche power-user utility. A low-friction beta price tests demand without overpromising. Do not start with a subscription unless you commit to continuous updates and support.

## Gumroad setup, step by step

Gumroad is the recommended first checkout because it has no upfront monthly cost, acts as merchant of record for digital products, and can be set up quickly. Fees are deducted from each sale rather than paid upfront; confirm the current percentage on [Gumroad pricing](https://gumroad.com/pricing) before publishing because marketplace/processor fees can change.

Exact setup:

1. Create a Gumroad account.
2. Complete payout, tax, and identity verification. This is the part that may take longest, so do it first.
3. Create a product named **Spool for Plex — beta**.
4. Price it at `$7.99`.
5. Upload the release zip built with:

   ```bash
   python3 tools/build_release.py
   ```

6. Product description draft:

   > Turn your phone into a private, spoiler-safe second screen for Plex or Jellyfin. Ask what happened, who that actor is, what they said, or how much is left — without risking the ending. Local-first setup, no account, no analytics, no media-library upload. Beta includes Docker setup, guided browser onboarding, mobile PWA install, Plex + Jellyfin support, optional local AI recaps, and optional sensitive-content lookups.

7. Refund policy for beta: “If you cannot get it running after following the guide and one support exchange, email within 14 days for a refund.”
8. Do not create a launch coupon by default; the `$7.99` beta price is already intentionally low.
9. Test the entire checkout yourself with a real card, then refund the test order if needed.
10. Save the public checkout link.

## Stripe Managed Payments alternative

Use Stripe Managed Payments if you prefer Stripe’s checkout and operational tooling. It can be faster when you already have a verified Stripe account, but confirm eligibility, merchant-of-record coverage, payout timing, tax behavior, and current fees before choosing it. Standard Stripe online card pricing is separate from managed-payment/tax options and varies by country; use Stripe’s current pricing pages rather than copying an old fee table into launch materials.

For a first international digital product, prefer the path that clearly handles sales-tax/VAT collection and remittance for you. Do not use a plain Stripe Payment Link unless you are comfortable handling those obligations yourself or have explicitly configured the right tax product.

## Upfront cost expectation

A separate competitive/cost research report covers the full market scan. For the lean tomorrow launch, the essential cash costs are:

- `$0` to start if using existing computer, GitHub, Docker, Gumroad free-to-start plan
- domain optional: about `$10–$20/year` if you want one
- Apple Developer: `$99/year`, not needed for PWA beta launch
- Google Play Developer: `$25 one-time`, not needed for PWA beta launch
- hosted landing page: `$0` initially if Gumroad product page or GitHub Pages is enough
- paid AI: `$0` for buyers using local Ollama; hosted usage depends on buyer/provider choice

Do not pay for ads before the first 10 organic/beta sales.

## First-customer plan for the next 48 hours

### Tonight / before launch

- Finish PR review and merge only after checks pass.
- Build the release zip.
- Record a 60–90 second phone demo.
- Use the ready-to-paste copy and screenshots in `docs/gumroad/`.
- Create the paid product and separate free compatibility-checklist product but keep both private/draft until the final build is uploaded.

### Tomorrow morning

1. Merge the reviewed PR.
2. Tag/build release `0.1.0-beta.1`.
3. Upload the verified zip to Gumroad and compare the buyer-download hash with the `.sha256` file.
4. Buy it yourself end-to-end.
5. Time the setup from zip download to working second screen. If it takes over 15 minutes, simplify the guide before posting publicly.
6. Post in places where self-hosted/media-server users already gather, following each community’s self-promotion rules.

Suggested first channels:

- Plex/Jellyfin/home-theater communities that allow project posts
- self-hosted software communities
- personal networks/friends who already run Plex or Jellyfin
- Product Hunt later, not day one; polish after beta feedback

### What to say

Use a humble beta post:

> I built a local-first second screen for Plex/Jellyfin. It answers “who is that?”, “what just happened?”, “what did they say?”, and “how much is left?” while respecting your exact playback position so it does not spoil the ending. It runs on your own machine, has no account or analytics, and installs on your phone as a PWA. I’m opening a small paid beta to see whether this is worth turning into a polished consumer product. I’d especially love setup feedback from people who already run a home media server.

### What not to promise yet

- “works for every file/subtitle format”
- “AI always knows exactly who is on screen”
- “official Plex integration”
- “native iOS/Android app”
- “zero setup”
- “complete content warnings”

## Sales metrics that matter

For the first week, track only these:

1. visitors to checkout
2. checkout conversion rate
3. successful installs
4. time-to-first-working-screen
5. activation: buyer sees live playback in Spool
6. repeated use: buyer uses it on two separate movie nights
7. refund requests and reasons

A good beta outcome is not just revenue. It is proof that strangers can install it and use it twice.

## Decision gates

**After 10 sales:** improve onboarding and packaging; consider a proper landing page/domain.  
**After 25 sales:** invest in native app packaging, license activation, release signing, and support docs.  
**After 50 sales or repeated demand:** consider subscription/pro tier, but only if there is an ongoing cost or ongoing value reason.  
**If fewer than 5 sales after focused outreach:** interview people who looked but did not buy; the problem may be positioning, setup difficulty, or lack of demand.

## Support policy for beta

- One support email/thread.
- Response target: within 24 hours.
- Ask buyers for redacted Docker logs and setup screenshots, never tokens or URLs containing `setup_nonce=`/`k=` values.
- Keep a public FAQ once the same question appears twice.
- Refund quickly when the product is not a fit; reputation matters more than one beta sale.

## Immediate legal/trust tasks before public launch

- Read the Plex trademark page end to end.
- Keep the independent-software disclaimer on every public page.
- Confirm DoesTheDogDie attribution and API terms.
- Decide whether the license in `LICENSE` is final; the included commercial source-available text is a starting point, not legal advice.
- Do not make the repository public until the launch scan, secret scan, screenshot review, and license decision are complete.
