import os
import sys
import unittest
import tempfile
from unittest import mock
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import run_pipeline


class RunPipelineTests(unittest.TestCase):
    @mock.patch.dict(os.environ, CHUMEI_STORIES_ENABLED="0")
    def test_no_story_fetches_or_priority_sources_when_disabled(self):
        import fetch_stories_public
        import source_status
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(run_pipeline, "STATE", Path(td) / "pipeline.json"), \
             mock.patch.object(sys, "argv", ["run_pipeline.py"]), \
             mock.patch.object(run_pipeline, "pool_status", return_value={}), \
             mock.patch.object(run_pipeline, "recommended_interval_hours", return_value=168), \
             mock.patch.object(run_pipeline, "round_budget_usd", return_value=0), \
             mock.patch.object(run_pipeline, "run_step", return_value=True) as step:
            self.assertEqual(run_pipeline.run_pipeline(), 0)
            self.assertEqual(fetch_stories_public.main(), 0)
        self.assertNotIn("stories", [call.args[0] for call in step.call_args_list])
        kinds = {row["kind"] for row in source_status.source_registry()}
        self.assertIn("instagram_profile", kinds)
        self.assertNotIn("instagram_story", kinds)

    def test_steps_run_with_the_orchestrators_interpreter(self):
        with mock.patch.object(run_pipeline.subprocess, "run") as run, mock.patch("builtins.print"):
            run.return_value.returncode = 0
            self.assertTrue(run_pipeline.run_step("extract", ["extract_events.py", "--flag"]))
        self.assertEqual(run.call_args.args[0],
                         [sys.executable, str(run_pipeline.ROOT / "scripts" / "extract_events.py"), "--flag"])

    def test_skip_fetch_uses_atomic_publisher_after_extraction(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(run_pipeline, "STATE", Path(td) / "pipeline.json"), \
             mock.patch.object(sys, "argv", ["run_pipeline.py", "--skip-fetch"]), \
             mock.patch.object(run_pipeline, "run_step", return_value=True) as step:
            self.assertEqual(run_pipeline.run_pipeline(), 0)
        self.assertEqual(step.call_args_list, [
            mock.call("extract", ["extract_events.py"]),
            mock.call("publish", ["publish_site.py"]),
        ])

    def test_extraction_failure_does_not_publish(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(run_pipeline, "STATE", Path(td) / "pipeline.json"), \
             mock.patch.object(sys, "argv", ["run_pipeline.py", "--skip-fetch"]), \
             mock.patch.object(run_pipeline, "run_step", return_value=False) as step:
            self.assertEqual(run_pipeline.run_pipeline(), 1)
        step.assert_called_once_with("extract", ["extract_events.py"])

    def test_each_available_community_account_adds_three_instagram_slots(self):
        status = {"accounts": [
            {"label": "PRIMARY", "available": True, "exhausted": False},
            {"label": "COMMUNITY-ONE", "available": True, "exhausted": False},
            {"label": "COMMUNITY-TWO", "available": True, "exhausted": False},
            {"label": "COMMUNITY-EMPTY", "available": True, "exhausted": True},
        ]}
        self.assertEqual(run_pipeline.instagram_batch_size(status), 11)

    def test_claimed_configured_accounts_also_add_slots(self):
        status = {"accounts": [
            {"label": "PRIMARY", "community": True, "available": True, "exhausted": False},
            {"label": "SKYNTNU", "community": True, "available": True, "exhausted": False},
        ]}
        self.assertEqual(run_pipeline.instagram_batch_size(status), 11)


if __name__ == "__main__":
    unittest.main()
