#!/usr/bin/env python3
"""Manual DoesTheDogDie connectivity check.

Usage:
  PYTHONPATH=src DOESTHEDOGDIE_API_KEY=... python3 tools/check_dtdd.py "Old Yeller" 1957
"""

from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spool_for_plex.doesthedogdie import DoesTheDogDieClient, choose_best_item, summarize_topic_stats


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: check_dtdd.py <title> [year]")
        return 2
    api_key = os.environ.get("DOESTHEDOGDIE_API_KEY")
    if not api_key:
        print("DOESTHEDOGDIE_API_KEY is not set")
        return 2
    title = sys.argv[1]
    year = int(sys.argv[2]) if len(sys.argv) > 2 else None
    client = DoesTheDogDieClient(api_key)
    items = client.search_items(title)
    item = choose_best_item(items, title, year)
    if not item:
        print("No DoesTheDogDie match found")
        return 1
    details = client.get_item(item["id"])
    print(f"Match: {item.get('name')} ({item.get('releaseYear')}) — DTDD item {item.get('id')}")
    topics = summarize_topic_stats(details)
    if not topics:
        print("No strong broad warnings found in community votes")
    else:
        print("Broad community-reported warnings:")
        for topic in topics:
            print(f"- {topic['topic_name']} ({topic['confidence']}; yes {topic['yes_votes']} / no {topic['no_votes']})")
    print("Data source: DoesTheDogDie community ratings; coverage may be incomplete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
