# Gumroad launch kit

This folder is the hands-off launch package for selling Spool for Plex on Gumroad while keeping the repository private.

Use it in this order:

1. Run the verification commands in [go-live-checklist.md](go-live-checklist.md).
2. Capture or refresh the product images in [assets/](assets/).
3. Copy the product text from [listing-copy.md](listing-copy.md) into Gumroad.
4. Upload the verified release zip and keep the `.sha256` file for upload verification.
5. Give buyers [customer-install.md](customer-install.md); the same file is included inside the release zip.
6. Keep every Gumroad product unpublished until the owner explicitly approves go-live.

Nothing in this kit requires publishing the repository, creating a public landing page, or exposing a media server.

## Product structure

- **Paid product:** `Spool for Plex` — `$7.99` one-time personal-use digital download.
- **Free lead product:** `Spool compatibility checklist` — `$0` digital download/email capture with a short compatibility checklist, privacy note, and upgrade path to the paid app.

Gumroad does not need any custom code or hosted service for this launch. The buyer downloads the zip and runs it locally.

## Included assets

| File | Use |
| --- | --- |
| `assets/gumroad-cover.png` | Gumroad product cover |
| `assets/gallery-setup.png` | Guided first-run setup gallery image |
| `assets/gallery-idle.png` | Private idle/install-state gallery image |
| `assets/gallery-active.png` | Active second-screen gallery image |
| `customer-install.md` | Beginner buyer instructions |
| `free-compatibility-checklist.md` | Free lead-product download |
| `listing-copy.md` | Ready-to-paste paid and free product copy |
| `go-live-checklist.md` | Final approval checklist |

The screenshots are captures of the real embedded web UI, not mockups. They use fictional demo metadata and can be regenerated with:

```bash
PYTHONPATH=src python3 tools/capture_launch_assets.py
```
