"""Local watch-history export helpers."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone
from typing import Any

_FORMULA_RE = re.compile(r"^\s*[=+\-@]")


def csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if _FORMULA_RE.match(text):
        return "'" + text
    return text


def iso_date(timestamp: Any) -> str:
    try:
        return datetime.fromtimestamp(float(timestamp), tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def letterboxd_csv(watch_journal: list[dict[str, Any]], bookmarks: list[dict[str, Any]]) -> str:
    """Build a Letterboxd-compatible diary CSV with spreadsheet-formula neutralization."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Letterboxd URI", "Title", "Year", "Directors", "Date", "Watched Date", "Rating10", "Rewatch", "Tags", "Review"])
    marks_by_key: dict[str, list[dict[str, Any]]] = {}
    for mark in bookmarks:
        key = str(mark.get("rating_key") or "")
        if key:
            marks_by_key.setdefault(key, []).append(mark)
    emitted: set[str] = set()
    rows = []
    for item in watch_journal:
        if str(item.get("event") or "") not in {"media_finished", "media_stopped"}:
            continue
        dedup = str(item.get("id") or "") or f"{item.get('rating_key')}:{item.get('created_at')}:{item.get('event')}"
        if dedup in emitted:
            continue
        emitted.add(dedup)
        key = str(item.get("rating_key") or "")
        marks = marks_by_key.get(key, [])
        tags = ["spoolie"]
        tags.extend(str(mark.get("reaction") or "") for mark in marks if mark.get("reaction"))
        notes = [str(mark.get("note") or mark.get("reaction_label") or "") for mark in marks]
        date = iso_date(item.get("created_at"))
        rows.append(
            [
                "",
                item.get("title") or "Unknown title",
                item.get("year") or "",
                "",
                date,
                date,
                "",
                "",
                ",".join(dict.fromkeys(tag for tag in tags if tag)),
                "\n".join(note for note in notes if note),
            ]
        )
    for row in rows:
        writer.writerow([csv_safe(value) for value in row])
    return output.getvalue()
