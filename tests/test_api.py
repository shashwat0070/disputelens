"""Opt-in HTTP tests. Each run creates and drops an isolated PostgreSQL schema."""
import hmac
import json
import os
import secrets
import time
import unittest
from unittest.mock import patch

from disputelens.engine import case_events


@unittest.skipUnless(os.getenv("DISPUTELENS_TEST_DSN"), "requires a local PostgreSQL test database")
class SandboxAPI(unittest.TestCase):
    def setUp(self):
        import psycopg
        from fastapi.testclient import TestClient
        from disputelens.api import create_app

        schema = "dl_test_" + secrets.token_hex(8)
        dsn = os.environ["DISPUTELENS_TEST_DSN"]
        admin = psycopg.connect(dsn, autocommit=True)
        self.addCleanup(admin.close)
        admin.execute(f"CREATE SCHEMA {schema}")
        self.addCleanup(admin.execute, f"DROP SCHEMA {schema} CASCADE")

        def connect():
            db = psycopg.connect(dsn, autocommit=True)
            db.execute(f"SET search_path TO {schema}")
            return db

        self.connect = connect
        self.secret = secrets.token_hex(32)
        token = secrets.token_hex(32)
        self.auth = {"Authorization": "Bearer " + token}
        self.enterContext(patch.dict(os.environ, STRIPE_WEBHOOK_SECRET=self.secret, REVIEW_TOKEN=token))
        self.client = self.enterContext(TestClient(create_app(connect)))
        self.event = case_events()["1043"]
        self.event.pop("account")
        self.event["id"] = "evt_api"
        self.dispute = self.event["data"]["object"]
        self.dispute.update(object="dispute", id="du_api")
        self.dispute["evidence_details"]["due_by"] = int(time.time()) + 3600

    def post(self, tamper=False):
        raw = json.dumps(self.event).encode()
        stamp = str(int(time.time()))
        sig = hmac.digest(self.secret.encode(), stamp.encode() + b"." + raw, "sha256").hex()
        return self.client.post("/stripe", content=raw + (b" " if tamper else b""),
                                headers={"Stripe-Signature": f"t={stamp},v1={sig}"})

    def test_approval_bound_to_revision(self):
        self.assertEqual(self.client.get("/reviews").status_code, 401)
        self.assertEqual(self.post(tamper=True).status_code, 400)
        self.assertEqual(self.post().json()["status"], "pending")
        self.assertEqual(self.post().json()["status"], "duplicate_event")
        self.event["id"] = "evt_second"
        self.assertEqual(self.post().json()["status"], "duplicate_dispute")
        self.assertEqual(len(self.client.get("/reviews", headers=self.auth).json()), 1)
        url = "/reviews/evt_api"
        report = self.client.get(url, headers=self.auth).json()
        self.assertEqual(report["decision"], "contest")
        body = dict(confirm_event="evt_api", revision=report["revision"])
        self.assertEqual(self.client.post(url + "/approve", json=body).status_code, 401)

        def confirm(**changes):
            return self.client.post(url + "/approve", json=dict(body, **changes), headers=self.auth)

        self.assertEqual(confirm(confirm_event="evt_other").status_code, 400)
        self.assertEqual(confirm(revision="stale").status_code, 409)
        self.assertEqual(confirm().status_code, 200)
        self.assertEqual(confirm().status_code, 409)
        self.assertEqual(self.client.get(url, headers=self.auth).json()["state"], "approved")

    def test_rollback_retry_and_specialist(self):
        self.dispute.update(reason="fraudulent", status="warning_needs_response")
        with self.connect() as db:
            db.execute("ALTER TABLE sandbox_context ADD CONSTRAINT fail_write CHECK(event <> 'evt_api')")
        self.assertEqual(self.post().status_code, 503)
        with self.connect() as db:
            for table in ("sandbox_deliveries", "sandbox_reviews", "sandbox_context"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
            db.execute("ALTER TABLE sandbox_context DROP CONSTRAINT fail_write")
        self.assertEqual(self.post().json()["status"], "pending")
        report = self.client.get("/reviews/evt_api", headers=self.auth).json()
        self.assertEqual(report["state"], "specialist_required")
        body = dict(confirm_event="evt_api", revision=report["revision"])
        response = self.client.post("/reviews/evt_api/approve", json=body, headers=self.auth)
        self.assertEqual(response.status_code, 409)
