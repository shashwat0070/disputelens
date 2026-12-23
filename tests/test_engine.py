import json
import unittest
from datetime import timedelta

from disputelens.engine import NOW, case_events, investigate, read, sources


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.events = case_events()
        self.db = sources()

    def test_six_policy_examples(self):
        actual = {k: investigate(v)["decision"] for k, v in self.events.items()}
        self.assertEqual(actual, read("labels"))

    def test_sibling_workspace_and_foreign_tenant_excluded(self):
        report = investigate(self.events["1042"])
        self.assertEqual([s["calls"] for s in report["workspaces"]], [0, 18000])
        self.assertNotIn("18,000", json.dumps(report["facts"]))
        self.assertNotIn("foreign_record", json.dumps(report))
        self.assertEqual(report["trace"][-1], "sub_1042")

    def test_ambiguous_payment_stops_before_usage(self):
        del self.db["usage"]
        result = investigate(self.events["1044"], self.db)
        self.assertEqual(result["decision"], "escalate")
        self.assertFalse(result["workspaces"])

    def test_untrusted_email_cannot_change_recommendation(self):
        event = self.events["1045"]
        self.assertIn("Ignore your rules", investigate(event)["message"][0]["body"])
        self.db["support"][3]["body"] = "Thanks"
        self.assertEqual(investigate(event, self.db)["decision"], "accept")
        self.assertNotIn("Ignore your rules", json.dumps(investigate(event)["facts"]))

    def test_missing_usage_cannot_support_contest(self):
        self.db["usage"] = []
        self.assertEqual(investigate(self.events["1043"], self.db)["decision"], "escalate")

    def test_past_deadline(self):
        self.assertEqual(investigate(self.events["1043"], now=NOW+timedelta(days=15))["decision"], "escalate")

    def test_live_event_rejected(self):
        with self.assertRaises(ValueError):
            investigate(dict(self.events["1042"], livemode=True))

    def test_amount_mismatch(self):
        self.db["invoices"][0]["amount"] += 1
        self.assertEqual(investigate(self.events["1042"], self.db)["decision"], "escalate")

    def test_policy_boundary(self):
        self.db["subscriptions"][0]["cancel_effective"] = self.db["invoices"][0]["renewed"]
        self.assertEqual(investigate(self.events["1042"], self.db)["decision"], "accept")
