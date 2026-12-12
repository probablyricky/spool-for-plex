# Spoolie

Spoiler-safe Plex and Jellyfin viewing companion: a local-first second-screen PWA with guided browser setup, optional local AI answers, and optional automation forwarding. Python 3.9+.

## Commands
- `python3 -m pip install .` — install the package
- `python3 -m pip install pytest` — install the test runner
- `PYTHONPATH=src python3 -m pytest tests/` — verification: must pass before committing
- `python3 -m ruff check src tests tools` — lint
- `spoolie` — run the local app (`spool-for-plex` remains a compatibility alias)
- `docker compose up --build` — run the customer Docker setup

## Conventions
- `src/` library code, `tests/` tests, `tools/` release utilities, `docs/` customer and launch documentation
- Config via `config.example.json` or guided setup — never commit real config or tokens
- Spoiler-safety is a core design constraint: content lookups must respect playback position
- Security defaults matter: loopback binding unless LAN is explicitly enabled, token-protected playback APIs, no secrets in the repository
