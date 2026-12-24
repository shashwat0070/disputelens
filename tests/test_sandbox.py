import hmac
import json
import unittest
from disputelens.sandbox import inbox, receive, approve


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.db = inbox(":memory:")
        self.addCleanup(self.db.close)
        self.event = dict(id="evt_local", livemode=False, type="charge.dispute.created",
                          data={"object": dict(id="dp_local", object="dispute", amount=4900,
                                               currency="usd", reason="subscription_canceled")})

    def signed(self):
        payload = json.dumps(self.event).encode()
        sig = hmac.digest(b"test", b"1000." + payload, "sha256").hex()
        return payload, "t=1000,v1=bad,v1=" + sig

    def test_requires_explicit_review(self):
        self.assertEqual(receive(self.db, *self.signed(), "test", 1001), "pending")
        self.assertEqual(receive(self.db, *self.signed(), "test", 1002), "duplicate_event")
        self.assertIsNone(self.db.execute("SELECT approved_at FROM sandbox_reviews").fetchone()[0])
        self.assertTrue(approve(self.db, "evt_local"))
        self.assertFalse(approve(self.db, "evt_local"))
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
