"""No roster or release data is read outside the synthetic fixture."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from event_curation import merge_reviewed_events
from export_school_events import eligible_sources


class SchoolExportTests(unittest.TestCase):
    def test_roster_offsets_are_checked_before_normalization(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = """platform,source_id,tier,scope,valid_from,valid_until,revoked_at
api,bad_start,official,event_facts,2026-01-01T09:00+08:60,2027-01-01T00:00Z,
api,bad_end,official,event_facts,2025-01-01T00:00Z,2026-01-01T00:00-0060,
api,bad_seconds,official,event_facts,2025-01-01T00:00+08:59:60,2027-01-01T00:00Z,
api,active,official,event_facts,2026-01-01T05:45+05:45,2025-12-31T20:31-0330,
api,expired,official,event_facts,2025-01-01T00:00Z,2026-01-01T08:00+08:00,
"""
        with tempfile.TemporaryDirectory() as tmp:
            roster = Path(tmp) / "fixture.csv"
            roster.write_text(rows)
            self.assertEqual(eligible_sources(roster, ["official"], now), {("api", "active")})

    def test_export_only_when_every_contributing_source_is_eligible(self):
        def event(sid, platform="instagram", **extra):
            return dict(id=sid, title="講座", start_at="2099-05-01T09:00:00+08:00",
                        status="published", extraction={"needs_review": False}, description="private text",
                        poster_image="/assets/posters/private.jpg",
                        source=dict(source_id=sid, platform=platform, post_id=sid, url="https://example.org/" + sid),
                        **extra)

        rows = """platform,source_id,tier,scope,valid_from,valid_until,revoked_at
api,school,official,event_facts,2020-01-01T00:00Z,2099-01-01T00:00Z,
instagram,club,authorized,event_facts,2020-01-01T00:00Z,2099-01-01T00:00Z,
instagram,expired,authorized,event_facts,2020-01-01T00:00Z,2021-01-01T00:00Z,
instagram,withdrawn,authorized,event_facts,2020-01-01T00:00Z,2099-01-01T00:00Z,2021-01-01T00:00Z
instagram,public,public_social,event_facts,2020-01-01T00:00Z,2099-01-01T00:00Z,
instagram,future,authorized,event_facts,2098-01-01T00:00Z,2099-01-01T00:00Z,
instagram,bad,authorized,event_facts,2020-01-01,2099-01-01T00:00Z,
instagram,user_submission,authorized,event_facts,2020-01-01T00:00Z,2099-01-01T00:00Z,
instagram,wrong,authorized,media,2020-01-01T00:00Z,2099-01-01T00:00Z,
"""
        school = event("school", "api")
        club = event("club")
        mixed = merge_reviewed_events([dict(club, id="mixed"), event("unknown")],
                                       [{"event_id": "unknown", "canonical_id": "mixed"}])
        events = [school, club, *mixed, event("school", "instagram"), event("missing"), event("user_submission"),
                  *[event(sid) for sid in ("expired", "withdrawn", "public", "future", "bad", "wrong")],
                  dict(school, id="legacy", alt_sources=["https://example.org/unknown"]),
                  dict(club, id="unreviewed", status="review"),
                  dict(club, id="held", extraction={"needs_review": True})]
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "events.json"
            data.write_text(json.dumps({"events": events}))
            roster = Path(tmp) / "fixture.csv"
            roster.write_text(rows)
            command = [sys.executable, str(ROOT / "scripts/export_school_events.py"), str(data), str(roster)]

            def run(*args):
                return json.loads(subprocess.check_output([*command, *args], text=True))["events"]

            result = run()
            self.assertEqual([e["id"] for e in result], ["school", "club"])
            self.assertNotIn("private", str(result))
            self.assertNotIn("example.org", str(result))
            self.assertEqual(run("--tiers", "official"), [result[0]])
            roster.write_text(rows + rows.splitlines()[2] + "\n")
            self.assertEqual(run(), [result[0]])
