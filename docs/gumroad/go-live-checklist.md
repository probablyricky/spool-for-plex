# Gumroad go-live checklist

Use this checklist immediately before publishing the Gumroad products. Do not publish, deploy, expose, or make the repository public until every blocker is checked and the owner explicitly approves go-live.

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

A failing critical/high launch or security finding is a blocker. The public repository guard is run as a privacy rehearsal even though this repository stays private; do not make the repository public.

## 3. Review buyer-facing files

- [ ] `dist/spool-for-plex-0.1.0.zip` was rebuilt after the final code change
- [ ] zip verification passed during `tools/build_release.py`
- [ ] SHA-256 output was recorded and re-checked
- [ ] `docs/gumroad/customer-install.md` matches the zip contents
- [ ] `docs/gumroad/listing-copy.md` still matches the actual feature set and limitations
- [ ] screenshots show the real current UI and contain no private token, URL, server name, email, library title, or personal media data
- [ ] refund, support, privacy, and limitation language is something the seller is willing to honor

## 4. Gumroad paid product

- [ ] product name is `Spool for Plex`
- [ ] price is `$7.99` one-time
- [ ] product is still draft/private
- [ ] release zip uploaded
- [ ] cover image uploaded from `docs/gumroad/assets/gumroad-cover.png`
- [ ] gallery images uploaded from `docs/gumroad/assets/`
- [ ] listing copy pasted from `docs/gumroad/listing-copy.md`
- [ ] buyer message pasted from the checkout confirmation section
- [ ] payout, tax, and identity verification completed
- [ ] no launch coupon is needed for the chosen `$7.99` price unless the owner explicitly creates one

## 5. Gumroad free compatibility checklist

- [ ] product name is `Spool compatibility checklist`
- [ ] price is `$0`
- [ ] product is still draft/private
- [ ] `free-compatibility-checklist.md` uploaded as the free download
- [ ] copy honestly says it is a checklist/preview, not a trial app
- [ ] upgrade copy points to the `$7.99` paid product without promising discounts

## 6. Final controlled test

Do this only after approval to test checkout, while the products can still be private or password-protected:

- [ ] open the paid product page in a private browser window
- [ ] confirm the price, images, limitations, and independent-software disclaimer render correctly
- [ ] complete a real test purchase if Gumroad/account settings allow it safely
- [ ] download the zip from the buyer view
- [ ] compare the buyer zip hash with `dist/spool-for-plex-0.1.0.zip.sha256`
- [ ] unzip to a clean folder and run `docker compose up --build`
- [ ] finish setup against the live media server
- [ ] open the phone second screen and confirm live playback appears
- [ ] refund/cancel the test order if appropriate

## 7. Rollback plan

If launch needs to be reversed:

1. Set both Gumroad products back to draft/private.
2. Stop sales and keep the exact uploaded zip/checksum for comparison.
3. If a bad file was uploaded, replace it with the previous verified zip or remove the product content entirely.
4. Message buyers with a plain explanation and refund anyone affected.
5. Because no hosted service is deployed, there is no server-side rollback beyond Gumroad product visibility and uploaded files.

## Owner approval boundary

The assistant may prepare the PR, docs, screenshots, smoke check, release zip, checksums, and audit evidence. The owner must explicitly approve before any of these irreversible or external actions:

- publishing a Gumroad product
- making the repository public
- posting launch announcements
- merging the launch PR
- exposing Spool beyond localhost/trusted LAN
