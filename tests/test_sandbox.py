import hmac
import json
import unittest
from unittest.mock import patch
from disputelens.engine import NOW, case_events, sources
from disputelens.sandbox import inbox, receive, review, approve, main


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.db = inbox(":memory:")
        self.addCleanup(self.db.close)
        clock = patch("disputelens.sandbox.datetime")
        clock.start().now.return_value = NOW
        self.addCleanup(clock.stop)
        self.event = case_events()["1043"]
        self.event.pop("account")
        self.event["id"] = "evt_local"
        self.dispute = self.event["data"]["object"]
        self.dispute.update(id="dp_local", object="dispute")

    def signed(self):
        payload = json.dumps(self.event).encode()
        sig = hmac.digest(b"test", b"1000." + payload, "sha256").hex()
        return payload, "t=1000,v1=bad,v1=" + sig

    def test_requires_explicit_review(self):
        self.assertEqual(receive(self.db, *self.signed(), "test", 1001), "pending")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1002), "duplicate_event")
        self.assertIsNone(self.db.execute("SELECT approved_at FROM sandbox_reviews").fetchone()[0])
        report = review(self.db, "evt_local")
        self.assertEqual((report["decision"], report["state"]), ("contest", "awaiting_approval"))
        self.assertEqual(report["facts"][0]["key"], "dp_local")
        self.assertIn("in_1043", [f["key"] for f in report["facts"]])
        self.assertTrue(approve(self.db, "evt_local", report["revision"]))
        self.assertFalse(approve(self.db, "evt_local", report["revision"]))
        self.assertEqual(review(self.db, "evt_local")["state"], "approved")
        self.event["id"] = "evt_redelivery"
        self.assertEqual(receive(self.db, *self.signed(), "test", 1003), "duplicate_dispute")
        self.assertEqual(self.db.execute("SELECT count(approved_at) FROM sandbox_reviews").fetchone()[0], 1)

    def test_rejects_bad_deliveries(self):
        body, header = self.signed()
        for raw, sig, now in [(body+b" ", header, 1000), (body, "", 1000), (body, header, 1301),
                              (body, header, 699), (body, header.replace("v1=", "v0="), 1000)]:
            with self.assertRaises(ValueError):
                receive(self.db, raw, sig, "test", now)
        self.event["livemode"] = True
        with self.assertRaises(ValueError):
            receive(self.db, *self.signed(), "test", 1000)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sandbox_reviews").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sandbox_deliveries").fetchone()[0], 0)

    def test_conflicting_id_and_duplicate_dispute(self):
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "pending")
        self.event["data"]["object"]["id"] = "dp_conflict"
        with self.assertRaises(ValueError):
            receive(self.db, *self.signed(), "test", 1000)
        self.event["data"]["object"]["id"] = "dp_local"
        self.event["id"] = "evt_later"
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "duplicate_dispute")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "duplicate_event")
        self.assertEqual(self.db.execute("SELECT count(*) FROM sandbox_deliveries").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sandbox_reviews").fetchone()[0], 1)

    def test_transaction_rolls_back_before_retry(self):
        self.db.execute("""CREATE TEMP TRIGGER fail_case BEFORE INSERT ON sandbox_reviews
            WHEN EXISTS (SELECT 1 FROM sandbox_deliveries WHERE event=NEW.event)
            BEGIN SELECT RAISE(ABORT,'fail after delivery insert'); END""")
        import sqlite3
        with self.assertRaisesRegex(sqlite3.IntegrityError, "fail after delivery insert"):
            receive(self.db, *self.signed(), "test", 1000)
        self.assertFalse(self.db.in_transaction)
        for table in ("sandbox_deliveries", "sandbox_reviews"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
        self.db.execute("DROP TRIGGER fail_case")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "pending")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "duplicate_event")

    def test_changed_evidence_requires_fresh_confirmation(self):
        receive(self.db, *self.signed(), "test", 1001)
        old = review(self.db, "evt_local")
        data = sources()
        data["policy"]["text"] += " Updated."
        with patch("disputelens.engine.sources", return_value=data):
            self.assertFalse(approve(self.db, "evt_local", old["revision"]))
            fresh = review(self.db, "evt_local")
            self.assertTrue(approve(self.db, "evt_local", fresh["revision"]))
        self.assertEqual(review(self.db, "evt_local")["state"], "awaiting_approval")

    def test_expiry_during_review(self):
        receive(self.db, *self.signed(), "test", 1000)
        old = review(self.db, "evt_local")
        with patch("disputelens.sandbox.datetime") as clock:
            clock.now.return_value.timestamp.return_value = self.dispute["evidence_details"]["due_by"]
            self.assertFalse(approve(self.db, "evt_local", old["revision"]))
        self.assertIsNone(self.db.execute("SELECT approved_at FROM sandbox_reviews").fetchone()[0])

    def test_unsupported_cases_cannot_be_approved(self):
        for i, changes in enumerate([dict(reason="fraudulent"), dict(currency="eur"),
                                     dict(payment_intent="pi_unknown"), dict(charge="ch_other"),
                                     dict(status="won"), dict(evidence_details={}), dict(amount=10),
                                     dict(evidence_details=dict(due_by=1798761600, submission_count=1))]):
            key = self.event["id"] = f"evt_{i}"
            self.event["data"]["object"] = dict(self.dispute, id=f"dp_{i}", **changes)
            receive(self.db, *self.signed(), "test", 1000)
            report = review(self.db, key)
            self.assertEqual(report["state"], "specialist_required", changes)
            self.assertFalse(approve(self.db, key, report["revision"]))

    def test_legacy_case_without_snapshot_fails_closed(self):
        with self.db:
            self.db.execute("INSERT INTO sandbox_reviews VALUES('evt_old','dp_old',100,'usd','subscription_canceled',1)")
        self.assertEqual(review(self.db, "evt_old")["state"], "specialist_required")

    def test_cli_requires_correct_confirmation(self):
        receive(self.db, *self.signed(), "test", 1000)
        with patch("sys.argv", ["sandbox", "approve", "--event", "evt_local"]), \
                patch("disputelens.sandbox.inbox", return_value=self.db), patch("builtins.print") as output:
            with patch("builtins.input", return_value="evt_wrong"), self.assertRaises(SystemExit):
                main()
            self.assertIn("in_1043", output.call_args.args[0])
            self.assertEqual(review(self.db, "evt_local")["state"], "awaiting_approval")
            with patch("builtins.input", return_value="evt_local"):
                main()
            self.assertEqual(review(self.db, "evt_local")["state"], "approved")

    def test_no_raw_payload_or_cross_account_link(self):
        self.event["account"] = "acct_other"
        with self.assertRaises(ValueError):
            receive(self.db, *self.signed(), "test", 1000)
        self.event.pop("account")
        self.dispute["metadata"] = {"email": "private@example.invalid"}
        receive(self.db, *self.signed(), "test", 1000)
        self.assertNotIn("private@example.invalid", "".join(self.db.iterdump()))

    def test_stripe_warning_enters_specialist_queue_once(self):
        self.dispute.update(id="du_sandbox", reason="fraudulent", status="warning_needs_response",
                            charge="ch_sandbox", payment_intent="pi_sandbox")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1000), "pending")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1001), "duplicate_event")
        report = review(self.db, "evt_local")
        self.assertEqual(report["state"], "specialist_required")
        self.assertFalse(approve(self.db, "evt_local", report["revision"]))
