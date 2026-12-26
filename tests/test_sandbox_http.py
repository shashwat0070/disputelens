"""Exercise the real loopback HTTP handler with one synthetic event and no API key."""
import hmac
import json
import secrets
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from threading import Thread

from disputelens.engine import case_events
from disputelens.sandbox import handler_for, inbox, review, approve


class SandboxHTTP(unittest.TestCase):
    def test_one_event_over_http(self):
        secret = secrets.token_hex(32)
        event = case_events()["1042"]
        event.pop("account")
        event["id"] = "evt_retry"
        dispute = event["data"]["object"]
        dispute.update(object="dispute", id="dp_retry")
        dispute["evidence_details"]["due_by"] = int(time.time()) + 3600
        raw = json.dumps(event).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite"
            with closing(inbox(path)) as db:
                db.execute("""CREATE TRIGGER fail_case BEFORE INSERT ON sandbox_reviews
                            BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")

            def post(key, offset):
                # A fresh connection and DB handle per attempt also exercise recovery.
                with closing(inbox(path)) as db, HTTPServer(("127.0.0.1", 0), handler_for(db, secret)) as server:
                    server.timeout = 3
                    stamp = str(int(time.time()) - offset)
                    sig = hmac.digest(key.encode(), stamp.encode()+b"."+raw, "sha256").hex()
                    got = []

                    def send():
                        with closing(HTTPConnection(*server.server_address, timeout=4)) as conn:
                            conn.request("POST", "/stripe", raw, {"Stripe-Signature": f"t={stamp},v1={sig}"})
                            response = conn.getresponse()
                            got.append((response.status, response.read()))

                    thread = Thread(target=send)
                    thread.start()
                    server.handle_request()
                    thread.join()
                    self.assertEqual(len(got), 1)
                    return got[0]

            def counts():
                with closing(sqlite3.connect(path)) as db:
                    return db.execute("""SELECT (SELECT count(*) FROM sandbox_deliveries),
                        count(*),count(approved_at) FROM sandbox_reviews""").fetchone()

            self.assertEqual(post("incorrect", 4)[0], 400)
            self.assertEqual(counts(), (0, 0, 0))
            self.assertEqual(post(secret, 3)[0], 503)
            self.assertEqual(counts(), (0, 0, 0))
            with closing(sqlite3.connect(path)) as db:
                db.execute("DROP TRIGGER fail_case")
            self.assertEqual(post(secret, 2), (200, b"pending"))
            self.assertEqual(post(secret, 1), (200, b"duplicate_event"))
            self.assertEqual(counts(), (1, 1, 0))

            with closing(inbox(path)) as db:
                report = review(db, "evt_retry")
                self.assertEqual(report["decision"], "accept")
                self.assertIn("sub_1042", [fact["key"] for fact in report["facts"]])
                self.assertTrue(approve(db, "evt_retry", report["revision"]))
            self.assertEqual(post(secret, 0), (200, b"duplicate_event"))
            self.assertEqual(counts(), (1, 1, 1))
