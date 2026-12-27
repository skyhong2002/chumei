"""Build a separate event-facts JSON for review. Never publish or change the site."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from public_contacts import minimize_contacts

COLUMNS = "platform,source_id,tier,scope,valid_from,valid_until,revoked_at".split(",")
FACTS = ("id", "title", "start_at", "end_at", "all_day", "venue", "school", "campus", "category")


def _grant_time(value):
    # fromisoformat silently carries overflowing offset minutes and seconds.
    if not re.search(r"(?:Z|[+-]\d{2}(?::?[0-5]\d){0,2}(?:[.,]\d+)?)\Z", value):
        raise ValueError("Invalid grant offset")
    return datetime.fromisoformat(value)


def eligible_sources(path, tiers, now):
    allowed, seen = set(), set()
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if reader.fieldnames != COLUMNS:
            raise ValueError("Expected roster columns: " + ",".join(COLUMNS))
        for row in reader:
            key = row["platform"], row["source_id"]
            if key in seen:
                allowed.discard(key)  # No precedence rule for conflicting or duplicate grants.
                continue
            seen.add(key)
            if (None in row or not all(key) or row["source_id"] == "user_submission"
                    or row["tier"] not in tiers or row["scope"] != "event_facts" or row["revoked_at"] != ""):
                continue
            try:
                start, end = (_grant_time(row[k]) for k in ("valid_from", "valid_until"))
                if start <= now < end:
                    allowed.add(key)
            except (TypeError, ValueError):
                continue  # Invalid, missing or timezone-naive grants are never active.
    return allowed


def school_events(events, allowed):
    for event in events:
        if event.get("status") != "published" or (event.get("extraction") or {}).get("needs_review"):
            continue
        alternatives = event.get("alt_posts", [])
        # Old bundles may only record an alternate URL. It cannot establish an identity.
        known_urls = {p.get("url") for p in alternatives}
        if not set(event.get("alt_sources", [])).issubset(known_urls):
            continue
        sources = [event.get("source") or {}, *alternatives]
        if all((p.get("platform"), p.get("source_id")) in allowed for p in sources):
            yield minimize_contacts({key: event[key] for key in FACTS if key in event})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Full api/events.json, not the browser index")
    parser.add_argument("roster", type=Path, help="Private, independently approved CSV")
    parser.add_argument("--tiers", nargs="+", choices=("official", "authorized"), default=["official", "authorized"])
    args = parser.parse_args()
    events = json.loads(args.bundle.read_text(encoding="utf-8"))["events"]
    now = datetime.now(timezone.utc)
    allowed = eligible_sources(args.roster, args.tiers, now)
    result = {"generated_at": now.isoformat(), "events": list(school_events(events, allowed))}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
