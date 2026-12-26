import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import process_fetch_requests as processor


class PriorityFetchProcessorTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db = Path(self.tempdir.name) / "auth.sqlite3"
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "CREATE TABLE source_priority_weights (source_id TEXT PRIMARY KEY,source_name TEXT,"
                "source_kind TEXT,weight INTEGER,status TEXT,reason TEXT DEFAULT '',"
                "next_attempt_at INTEGER DEFAULT 0,last_run_at INTEGER DEFAULT 0,"
                "created_at INTEGER,updated_at INTEGER)"
            )
            conn.execute(
                "INSERT INTO source_priority_weights VALUES "
                "('instagram:test','Test','instagram_profile',3,'processing','',0,0,1,1)"
            )

    def tearDown(self):
        self.tempdir.cleanup()

    def _status(self, source_id="instagram:test"):
        with sqlite3.connect(self.db) as conn:
            return conn.execute(
                "SELECT status,reason,next_attempt_at FROM source_priority_weights "
                "WHERE source_id=?", (source_id,)
            ).fetchone()

    def test_instagram_global_cooldown_is_never_bypassed(self):
        source = {"id": "instagram:test", "kind": "instagram_profile", "username": "test", "sourceId": "ig_test"}
        request = {"source_id": "instagram:test", "last_run_at": 0, "weight": 3}
        with patch.object(processor, "cooldown_until", return_value=2000), patch.object(processor.time, "time", return_value=1000):
            outcome = processor.process_one(self.db, request, {source["id"]: source})
        self.assertEqual(outcome, "deferred")
        status, reason, next_attempt = self._status()
        self.assertEqual(status, "deferred")
        self.assertIn("全域冷卻", reason)
        self.assertEqual(next_attempt, 2060)

    def test_apify_exhaustion_defers_without_starting_subprocess(self):
        source = {"id": "facebook:test", "kind": "facebook", "username": "test", "sourceId": "fb_test"}
        request = {"source_id": "facebook:test", "last_run_at": 0, "weight": 3}
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE source_priority_weights SET source_id='facebook:test'")
        with patch.object(processor, "apify_quota", return_value={"available": True, "exhausted": True, "cycleEnd": None}), patch.object(processor.subprocess, "run") as run:
            outcome = processor.process_one(self.db, request, {source["id"]: source})
        self.assertEqual(outcome, "deferred")
        run.assert_not_called()
        self.assertIn("Apify", self._status("facebook:test")[1])

    def test_spent_facebook_share_defers_priority_fetch(self):
        source = {"id": "facebook:test", "kind": "facebook", "username": "test", "sourceId": "fb_test"}
        request = {"source_id": "facebook:test", "last_run_at": 0, "weight": 3}
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE source_priority_weights SET source_id='facebook:test'")
        allocation = {"consumers": {"facebook": {"availableUsd": 0.001}}}
        with patch.object(processor, "apify_quota", return_value={"available": True, "exhausted": False}), \
             patch.object(processor, "apify_allocation", return_value=allocation), \
             patch.object(processor.time, "time", return_value=1000), \
             patch.object(processor.subprocess, "run") as run:
            outcome = processor.process_one(self.db, request, {source["id"]: source})
        self.assertEqual(outcome, "deferred")
        run.assert_not_called()
        status, reason, next_attempt = self._status("facebook:test")
        self.assertIn("Facebook", reason)
        self.assertEqual(next_attempt, 1000 + 3 * 3600)

    def test_fetcher_runs_with_the_current_interpreter(self):
        source = {"id": "instagram:test", "kind": "instagram_profile", "username": "test", "sourceId": "ig_test"}
        request = {"source_id": "instagram:test", "last_run_at": 0, "weight": 3}
        with patch.object(processor, "cooldown_until", return_value=0), \
             patch.object(processor, "command_for", return_value=["fetch_fixture.py", "--only", "test"]), \
             patch.object(processor.subprocess, "run") as run:
            run.return_value.returncode, run.return_value.stdout = 0, "ok"
            self.assertEqual(processor.process_one(self.db, request, {source["id"]: source}), "completed")
        self.assertEqual(run.call_args.args[0],
                         [sys.executable, str(processor.ROOT / "scripts" / "fetch_fixture.py"), "--only", "test"])

    def test_disabled_stories_keep_their_weight_without_taking_a_slot(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE source_priority_weights SET status='active'")
            conn.execute("INSERT INTO source_priority_weights VALUES "
                         "('story:test','Test','instagram_story',10,'active','',0,0,1,1)")
        with patch.dict("os.environ", CHUMEI_STORIES_ENABLED="0"):
            self.assertEqual(processor.claim(self.db)["source_id"], "instagram:test")
            self.assertIsNone(processor.claim(self.db))
        self.assertEqual(self._status("story:test"), ("active", "", 0))
        with patch.dict("os.environ", CHUMEI_STORIES_ENABLED="1"):
            self.assertEqual(processor.claim(self.db)["weight"], 10)

    def test_registry_and_claims_share_one_story_setting(self):
        with patch.object(processor, "database_path", return_value=self.db), \
             patch.object(processor, "source_registry", return_value=[]) as registry, \
             patch.object(processor, "stories_enabled", side_effect=[False, True]) as enabled, \
             patch.object(processor, "claim", return_value=None) as claim, \
             patch.object(sys, "argv", ["process_fetch_requests.py"]):
            processor.main()
        enabled.assert_called_once()
        registry.assert_called_once_with(include_stories=False)
        claim.assert_called_once_with(self.db, include_stories=False)

    def test_claim_uses_persistent_weighted_fair_order(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute(
                "UPDATE source_priority_weights SET status='active',weight=1,last_run_at=900,created_at=1"
            )
            conn.execute(
                "INSERT INTO source_priority_weights VALUES "
                "('threads:popular','Popular','threads',4,'active','',0,900,1,1)"
            )
        with patch.object(processor.time, "time", return_value=1000):
            claimed = processor.claim(self.db)
        self.assertEqual(claimed["source_id"], "threads:popular")
        self.assertEqual(claimed["weight"], 4)

    def test_completed_fetch_keeps_weight_and_sets_next_run(self):
        request = {"source_id": "instagram:test", "last_run_at": 0, "weight": 3}
        with patch.object(processor.time, "time", return_value=1000):
            processor.finish(self.db, request, "completed", "ok")
        with sqlite3.connect(self.db) as conn:
            row = conn.execute(
                "SELECT weight,status,last_run_at,next_attempt_at FROM source_priority_weights"
            ).fetchone()
        self.assertEqual(row, (3, "active", 1000, 1000 + processor.PRIORITY_MIN_INTERVAL_SECONDS))

    def test_commands_are_scoped_to_registered_source(self):
        command = processor.command_for({
            "kind": "threads", "username": "nthu_official", "sourceId": "threads_nthu_official"
        })
        self.assertEqual(command[:5], ["fetch_social.py", "--platform", "threads", "--accounts", "nthu_official"])
        self.assertIsNone(processor.command_for({"kind": "unknown", "username": "x", "sourceId": "x"}))


if __name__ == "__main__":
    unittest.main()
