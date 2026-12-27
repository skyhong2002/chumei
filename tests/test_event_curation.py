import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_site as b
from event_curation import is_period_event, merge_reviewed_events, write_merged_event_pages


def event(eid, start="2026-09-02T00:00:00+08:00", end="2026-09-07T23:59:59+08:00", **fields):
    return {"id": eid, "title": eid, "start_at": start, "end_at": end, "all_day": True,
            "school": "nthu", "source": {"source_id": "ig_test", "post_id": eid, "platform": "instagram", "url": "https://example.com/" + eid},
            "extraction": {"confidence": .9}, **fields}


class CurationTests(unittest.TestCase):
    def test_explicit_rejection_holds_old_pages_and_redirects_without_pruning_history(self):
        missing = "evt_nyculife_demo123abc45"
        current, alias, redirect, kept, restored = [f"evt_{i:012x}" for i in range(5)]
        rows = [{"event_id": eid, "field": "status", "value": "rejected"}
                for eid in (missing, current, alias, restored)]
        rows.append({"event_id": restored, "field": "status", "value": "published"})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(b, "SITE", Path(tmp)), \
                mock.patch.object(b, "read_sources_csv", return_value=rows), \
                mock.patch("chumei_lib.legacy_report_urls", return_value={}):
            for eid in (missing, current, alias, redirect, kept, restored):
                directory = b.SITE / "event" / eid
                directory.mkdir(parents=True)
                for name in ("index.html", "event.ics"):
                    (directory / name).write_text("old-event")
            write_merged_event_pages([event(missing, merged_event_ids=[redirect])], b.SITE, b.BASE_URL)
            held = set()
            events = b.apply_overrides([event(current), event(restored, merged_event_ids=[alias])], held=held)
            ids = {e["id"] for e in events}
            self.assertEqual(ids, {restored})
            urls = b.mask_legacy_reports(held, ids)
            b.refresh_legacy_event_seo(ids, urls, held)
            write_merged_event_pages(events, b.SITE, b.BASE_URL)
            for eid in (missing, current, alias, redirect):
                directory = b.SITE / "event" / eid
                self.assertIn("活動暫停顯示", (directory / "index.html").read_text())
                self.assertNotIn("old-event", (directory / "event.ics").read_text())
            for eid in (kept, restored):
                self.assertEqual((b.SITE / "event" / eid / "index.html").read_text(), "old-event")

    def test_only_explicit_ids_merge_and_every_source_survives(self):
        events = [event("a"), event("b"), event("other-session")]
        rows = [{"event_id": "b", "canonical_id": "a"}]
        out = merge_reviewed_events(events, rows)
        self.assertEqual([e["id"] for e in out], ["a", "other-session"])
        self.assertEqual(out[0]["alt_posts"][0]["post_id"], "b")
        self.assertEqual(out[0]["merged_event_ids"], ["b"])
        self.assertEqual(merge_reviewed_events(out, rows), out)

    def test_missing_target_keeps_original(self):
        self.assertEqual(len(merge_reviewed_events([event("a")], [{"event_id": "a", "canonical_id": "absent"}])), 1)

    def test_known_curation_keeps_camp_and_interview_separate(self):
        rows = b.read_sources_csv("event_merges.csv")
        rows = [r for r in rows if r["canonical_id"] in {"evt_35390d3f3ad1", "evt_4d6a96e3fe86"}]
        ids = sorted({r[k] for r in rows for k in ("event_id", "canonical_id")})
        out = merge_reviewed_events([event(eid) for eid in ids], rows)
        self.assertEqual(len(out), 2)
        self.assertEqual(sorted(1 + len(e["alt_posts"]) for e in out), [5, 11])

    def test_alias_page_points_to_canonical_and_preserves_source(self):
        out = merge_reviewed_events([event("a"), event("b")], [{"event_id": "b", "canonical_id": "a"}])
        with tempfile.TemporaryDirectory() as tmp:
            write_merged_event_pages(out, Path(tmp), "https://chumei.observe.tw")
            page = (Path(tmp) / "event/b/index.html").read_text()
            self.assertIn('rel="canonical" href="https://chumei.observe.tw/event/a/"', page)
            self.assertIn('content="0;url=/event/a/"', page)
            self.assertEqual(out[0]["alt_sources"], ["https://example.com/b"])

    def test_period_and_overnight_sessions(self):
        self.assertTrue(is_period_event(event("period")))
        self.assertTrue(is_period_event(event("expo", all_day=False)))
        self.assertFalse(is_period_event(event("night", "2026-09-02T22:00:00+08:00", "2026-09-03T02:00:00+08:00", all_day=False)))
        self.assertFalse(is_period_event(event("single", end=None)))
        self.assertFalse(is_period_event(event("day", end="2026-09-02T23:59:59+08:00")))

    def test_ssr_keeps_ongoing_period_and_removes_finished_period(self):
        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 9, 6, 12, tzinfo=b.TZ_TAIPEI)
        events = [event("interview"), event("camp", end="2026-09-05T23:59:59+08:00"),
                  event("exhibition", "2026-08-01T00:00:00+08:00", "2026-10-10T23:59:59+08:00"),
                  event("talk", "2026-09-06T19:00:00+08:00", "2026-09-06T21:00:00+08:00", all_day=False)]
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp)
            for path, marker in (("events", "ssr-events"), ("calendar", "ssr-cal")):
                (site / path).mkdir()
                (site / path / "index.html").write_text(f'<!-- {marker} --><!-- /{marker} -->')
            with mock.patch.object(b, "SITE", site), mock.patch.object(b, "datetime", FixedDateTime):
                b.prerender_events(copy.deepcopy(events))
                b.prerender_calendar(copy.deepcopy(events))
            listing = (site / "events/index.html").read_text()
            calendar = (site / "calendar/index.html").read_text()
            self.assertIn("期間活動", listing)
            self.assertIn("定時活動", listing)
            self.assertIn('/event/interview/', listing)
            self.assertNotIn('/event/camp/', listing)
            self.assertIn('9/2–9/7', listing)
            self.assertEqual(calendar.count('/event/exhibition/'), 2)  # 跨月每月一次
            self.assertEqual(calendar.count('/event/interview/'), 1)
            self.assertNotIn('/event/camp/', calendar)

    def test_event_crossing_midnight_keeps_its_start_time(self):
        late = event("late", "2026-09-17T19:00:00+08:00", "2026-09-18T02:00:00+08:00", all_day=False)
        self.assertFalse(b.spans_days(late))
        self.assertIn("19:00", b.event_when(late))
        show = event("show", "2026-09-17T09:00:00+08:00", "2026-09-20T17:00:00+08:00", all_day=False)
        self.assertTrue(b.spans_days(show))
        self.assertIn("9/20", b.event_when(show))

    def test_day_groups_stay_in_date_order(self):
        now = datetime(2026, 9, 17, 10, tzinfo=b.TZ_TAIPEI)
        tomorrow = event("tomorrow", "2026-09-18T07:00:00+08:00", "2026-09-18T08:00:00+08:00", all_day=False)
        today = event("today", "2026-09-17T09:00:00+08:00", "2026-09-18T08:30:00+08:00", all_day=False)
        ongoing = event("ongoing", "2026-09-15T09:00:00+08:00", "2026-09-19T08:00:00+08:00", all_day=False)
        titles = [title for title, _ in b.event_day_groups([tomorrow, today, ongoing], now)]
        self.assertEqual([t.split("</strong>")[0] for t in titles], ["<strong>進行中", "<strong>今天", "<strong>明天"])

    def test_date_only_event_is_labelled_not_midnight(self):
        start = datetime(2026, 9, 17, tzinfo=b.TZ_TAIPEI)
        self.assertEqual(b.clock_label({"all_day": False}, start), "未註明時間")
        self.assertEqual(b.clock_label({"all_day": False}, start.replace(hour=9)), "09:00")


if __name__ == "__main__":
    unittest.main()
