# Free open-source go-live checklist

Use this checklist immediately before making Spool public. Do not publish a release, post announcements, expose services, or make the repository public until every blocker is checked and the owner explicitly approves go-live.

## 1. Verify the exact candidate build

From the repository root:

```bash
python3 -m compileall -q src tools run_broker.py
PYTHONPATH=src python3 -m pytest tests/
python3 -m ruff check src tests tools
python3 tools/build_release.py
python3 tools/prelaunch_smoke.py --server-type plex --server-url http://127.0.0.1:32400 --config /path/to/config.json
```

For Jellyfin instead:

```bash
python3 tools/prelaunch_smoke.py --server-type jellyfin --server-url http://127.0.0.1:8096 --config /path/to/config.json
```

The smoke check should run while a real movie or episode is playing. If nothing is playing, either start playback or consciously use `--allow-idle` for a connectivity-only check.

Expected release outputs:

```text
dist/spool-for-plex-0.1.0.zip
dist/spool-for-plex-0.1.0.zip.sha256
```

Before upload, independently confirm the checksum:

```bash
cd dist && sha256sum -c spool-for-plex-0.1.0.zip.sha256
```

On macOS without `sha256sum`, use `shasum -a 256 dist/spool-for-plex-0.1.0.zip` from the repository root and compare the value with the `.sha256` file.

## 2. Run launch and security gates

```bash
python3 /path/to/devin-pre-ship-check/pre_ship_check.py . --fail-on high
python3 /path/to/devin-security-pack-lab/security_pack_audit.py .
python3 /path/to/devin-security-pack-lab/public_repo_guard.py --all --pr-text /tmp/spool-pr-text.txt
python3 /path/to/repo-standards-scanner/repo_standards_scan.py . --no-metadata
```

A failing critical/high launch or security finding is a blocker. The public repository guard must pass against the exact content and history before visibility changes; never make the repository public first and inspect it afterward.

## 3. Review user-facing files

- [ ] `dist/spool-for-plex-0.1.0.zip` was rebuilt after the final code change
- [ ] zip verification passed during `tools/build_release.py`
- [ ] SHA-256 output was recorded and re-checked
- [ ] `docs/launch/install.md` matches the zip contents
- [ ] `docs/launch/release-notes.md` still matches the actual feature set and limitations
- [ ] screenshots show the real current UI and contain no private token, URL, server name, email, library title, or personal media data
- [ ] support, privacy, and limitation language is realistic for a free open-source project
- [ ] no paid-store, checkout, paid beta, refund, license-activation, or feature-paywall language remains in user-facing launch material

## 4. Repository presentation

- [ ] `LICENSE` is the intended MIT text
- [ ] README says the project is free and open source
- [ ] README quick start matches the actual release zip
- [ ] `.github/FUNDING.yml` contains only accounts the owner controls
- [ ] the GitHub Sponsors page or Ko-fi page was explicitly enabled by the owner, or the optional support line is removed before posting
- [ ] repository description, topics, and social preview are ready for public viewing

## 5. GitHub release preparation

Do not publish the release yet.

- [ ] release tag is `v0.1.0`
- [ ] release title is `Spool for Plex 0.1.0`
- [ ] release notes are adapted from `docs/launch/release-notes.md`
- [ ] `spool-for-plex-0.1.0.zip` is attached
- [ ] `spool-for-plex-0.1.0.zip.sha256` is attached
- [ ] the exact checksum in the PR evidence matches the uploaded zip
- [ ] the release remains draft/private until the repository visibility decision is approved

## 6. Final controlled test

Do this only after approval to test the exact candidate, while the repository is still private:

- [ ] unzip `dist/spool-for-plex-0.1.0.zip` to a clean folder
- [ ] run `docker compose up --build`
- [ ] finish setup against the live media server
- [ ] open the phone second screen and confirm live playback appears
- [ ] test at least one local instant answer that does not require AI
- [ ] test recap/scene explanation only if an AI endpoint and text subtitles are intentionally configured
- [ ] confirm no token or private access link appears in screenshots planned for public posts

## 7. Outreach review

- [ ] read the current rules for r/PleX and r/jellyfin immediately before posting
- [ ] use mod approval or a weekly/self-promotion thread when required
- [ ] choose one community first instead of posting everywhere at once
- [ ] the post honestly says this is an early free open-source release
- [ ] the post does not promise support response times, feature dates, or maintenance obligations
- [ ] the tip jar line is optional and secondary, or omitted entirely

## 8. Rollback plan

If launch needs to be reversed:

1. Unpublish or delete the GitHub release announcement assets that are wrong.
2. Edit or delete external posts where possible; post a short correction where deletion is not possible.
3. If a bad zip was uploaded, replace the release assets with the previous verified zip/checksum or mark the release as a pre-release while fixing it.
4. If sensitive information was exposed, rotate affected tokens immediately before worrying about visibility or history cleanup.
5. Consider returning the repository to private only after understanding that forks, stars, issues, and clones may already exist.

## Owner approval boundary

The assistant may prepare the PR, docs, screenshots, smoke check, release zip, checksums, funding metadata, release drafts, Reddit drafts, and audit evidence. The owner must explicitly approve before any of these irreversible or external actions:

- making the repository public
- publishing a GitHub release
- enabling GitHub Sponsors or creating a Ko-fi account
- posting launch announcements
- merging the launch PR
- exposing Spool beyond localhost/trusted LAN
