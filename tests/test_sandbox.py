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
        self.assertEqual(receive(self.db, *self.signed(), "test", 1002), "duplicate")
        self.assertIsNone(self.db.execute("SELECT approved_at FROM sandbox_reviews").fetchone()[0])
        self.assertTrue(approve(self.db, "evt_local"))
        self.assertFalse(approve(self.db, "evt_local"))
        self.event["id"] = "evt_redelivery"
        self.assertEqual(receive(self.db, *self.signed(), "test", 1003), "duplicate")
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
