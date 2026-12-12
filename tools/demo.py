#!/usr/bin/env python3
"""Print a small local demo using the bundled example Plex session.

No media server, Telegram account, webhook, or credentials are required.
"""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spool_for_plex.plex import parse_sessions_xml
from spool_for_plex.transitions import PlaybackTransitionDetector

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sessions = parse_sessions_xml((ROOT / "examples" / "plex-session.xml").read_bytes(), observed_at=1000.0)
    session = sessions[0]
    print("Detected playback")
    print(f"  title:    {session.display_title}")
    print(f"  state:    {session.state}")
    print(f"  position: {session.position_label}")
    print(f"  progress: {session.percent_complete:.1f}%")

    detector = PlaybackTransitionDetector()
    events = detector.observe(session)
    print("\nTransition event that would be evaluated locally")
    print(json.dumps(events[0], indent=2) if events else "  none")
    print("\nCost-saving note: media_started is detected locally but is not forwarded by default.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
