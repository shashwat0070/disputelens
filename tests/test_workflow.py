import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from disputelens.engine import NOW, case_events, sources
from disputelens.workflow import Lab, WorkerCrash


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "case.sqlite"
        self.lab = Lab(self.path)
        self.addCleanup(self.lab.db.close)
        self.event = case_events()["1043"]
        self.key = self.event["data"]["object"]["id"]
        self.assertTrue(self.lab.intake(self.event))
        self.rev = self.lab.view(self.key)["revision"]

    def test_event_and_dispute_deduplication(self):
        self.assertFalse(self.lab.intake(self.event))
        self.assertFalse(self.lab.intake(dict(self.event, id="evt_demo_repeated")))
        self.assertEqual(len(self.lab.view(self.key)["log"]), 1)

    def test_no_approval(self):
        with self.assertRaises(ValueError):
            self.lab.dispatch(self.key)
        self.assertEqual(self.lab.view(self.key)["writes"], 0)

    def test_reject_stale_review(self):
        with self.assertRaises(ValueError):
            self.lab.approve(self.key, "old")

    def test_ambiguous_case_cannot_be_approved(self):
        event = case_events()["1044"]
        self.lab.intake(event)
        key = event["data"]["object"]["id"]
        with self.assertRaises(ValueError):
            self.lab.approve(key, self.lab.view(key)["revision"])

    def test_crash_and_restart(self):
        self.lab.approve(self.key, self.rev)
        with self.assertRaises(WorkerCrash):
            self.lab.dispatch(self.key, crash=True)
        self.lab.db.close()
        second = Lab(self.path)
        self.addCleanup(second.db.close)
        self.assertEqual(second.dispatch(self.key), "reconciled")
        self.assertEqual(second.dispatch(self.key), "already recorded")
        self.assertEqual(second.view(self.key)["writes"], 1)
        self.assertEqual(second.view(self.key)["state"], "complete")

    def test_late_note_revokes_approval(self):
        self.lab.approve(self.key, self.rev)
        self.lab.refer(self.key, late=True)
        with self.assertRaises(ValueError):
            self.lab.dispatch(self.key)
        self.assertEqual(self.lab.view(self.key)["decision"], "escalate")
        self.assertEqual(self.lab.view(self.key)["writes"], 0)

    def test_changed_source_blocks_write(self):
        self.lab.approve(self.key, self.rev)
        db = sources()
        db["support"][1]["body"] = "Additional information"
        with patch("disputelens.engine.sources", return_value=db):
            self.assertEqual(self.lab.dispatch(self.key), "blocked")
        self.assertEqual(self.lab.view(self.key)["writes"], 0)

    def test_expired_approval(self):
        self.lab.approve(self.key, self.rev)
        self.assertEqual(self.lab.dispatch(self.key, now=NOW+timedelta(days=12)), "blocked")
        self.assertEqual(self.lab.view(self.key)["writes"], 0)
