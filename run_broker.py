#!/usr/bin/env python3
"""Wrapper used by launchd so the package can run without pip installation."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from spool_for_plex.broker import main

raise SystemExit(main())
