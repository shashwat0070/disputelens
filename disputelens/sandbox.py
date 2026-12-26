"""Local test-mode Stripe intake. Approval records a review only."""
import argparse
import hashlib
import hmac
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

from .engine import TENANT, case_events, investigate, signature

LAST_UTC_SECOND = int(datetime.max.replace(tzinfo=timezone.utc, microsecond=0).timestamp())


def inbox(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        create_tables(db)
        # Preserve event IDs from databases created before the delivery ledger.
        db.execute("""INSERT OR IGNORE INTO sandbox_deliveries(event, dispute)
                      SELECT event, dispute FROM sandbox_reviews""")
    return db


def create_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS sandbox_reviews (
        event TEXT PRIMARY KEY, dispute TEXT UNIQUE NOT NULL, amount INTEGER,
        currency TEXT, reason TEXT, approved_at BIGINT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS sandbox_deliveries (
        event TEXT PRIMARY KEY NOT NULL,
        dispute TEXT NOT NULL REFERENCES sandbox_reviews(dispute)
            DEFERRABLE INITIALLY DEFERRED)""")
    db.execute("""CREATE TABLE IF NOT EXISTS sandbox_context (
        event TEXT PRIMARY KEY REFERENCES sandbox_reviews(event),
        snapshot TEXT NOT NULL, approved_revision TEXT)""")


def query(db, sql, params):
    # All queries here use fixed SQL with positional parameters.
    if not isinstance(db, sqlite3.Connection):
        sql = sql.replace("?", "%s")
    return db.execute(sql, params)


@contextmanager
def write_transaction(db, lock_event=None):
    if isinstance(db, sqlite3.Connection):
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield
    else:
        with db.transaction():
            if lock_event is not None:
                query(db, "SELECT event FROM sandbox_reviews WHERE event=? FOR UPDATE", (lock_event,))
            yield


def receive(db, raw, header, secret, now=None):
    parts = [pair.partition("=") for pair in header.split(",")]
    stamps = [v for k, _, v in parts if k.strip() == "t"]
    if len(stamps) != 1 or not stamps[0].isascii() or not stamps[0].isdigit() or not secret:
        raise ValueError("Missing signing inputs")
    stamp = stamps[0]
    if abs((time.time() if now is None else now) - int(stamp)) > 300:
        raise ValueError("Outside delivery window")
    mac = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not any(k.strip() == "v1" and hmac.compare_digest(mac, v) for k, _, v in parts):
        raise ValueError("Bad signature")
    event = json.loads(raw)
    if event["livemode"] is not False or event.get("account") not in (None, TENANT):
        raise ValueError("Sandbox only")
    if event["type"] != "charge.dispute.created":
        return "ignored"
    d = event["data"]["object"]
    if (d.get("livemode", False) is not False or d["object"] != "dispute"
            or not event["id"].startswith("evt_") or not d["id"].startswith(("du_", "dp_"))):
        raise ValueError("Expected test dispute")
    key, dispute = event["id"], d["id"]
    if (type(d["amount"]) is not int or d["amount"] <= 0 or
            not all(isinstance(d[k], str) and d[k] for k in ("currency", "reason"))):
        raise ValueError("Incomplete dispute")
    details = d.get("evidence_details") or {}
    # Keep the minimum signed fields needed for review. Never store the raw body.
    snapshot = {k: d.get(k) if isinstance(d.get(k), str) else None
                for k in ("charge", "payment_intent", "status")}
    snapshot["evidence_details"] = {k: details.get(k) if type(details.get(k)) is int else None
                                    for k in ("due_by", "submission_count")}
    with write_transaction(db):
        seen = query(db, """INSERT INTO sandbox_deliveries(event, dispute) VALUES (?,?)
                             ON CONFLICT(event) DO NOTHING""", (key, dispute))
        if not seen.rowcount:
            original, = query(db, "SELECT dispute FROM sandbox_deliveries WHERE event=?", (key,)).fetchone()
            if original != dispute:
                raise ValueError("Conflicting event ID")
            return "duplicate_event"
        created = query(db, """INSERT INTO sandbox_reviews(event,dispute,amount,currency,reason)
                                VALUES(?,?,?,?,?) ON CONFLICT(dispute) DO NOTHING""",
                             (key, dispute, d["amount"], d["currency"], d["reason"]))
        if created.rowcount:
            query(db, "INSERT INTO sandbox_context(event,snapshot) VALUES(?,?)",
                       (key, json.dumps(snapshot)))
    return "pending" if created.rowcount else "duplicate_dispute"


def investigate_snapshot(dispute, now):
    """Only a known Nova charge + intent pair may use the synthetic billing records."""
    def hold(reason):
        return dict(decision="escalate", reason=reason, facts=[])

    if dispute["reason"] != "subscription_canceled" or dispute["currency"] != "usd":
        return hold("Outside Nova's USD cancellation pilot. Route to a specialist.")
    details = dispute.get("evidence_details", {})
    due = details.get("due_by")
    if (dispute.get("status") != "needs_response" or details.get("submission_count") != 0
            or due is None or due <= now.timestamp() or due > LAST_UTC_SECOND):
        return hold("Check the response status, submission count and deadline.")
    for fixture in case_events().values():
        obj = fixture["data"]["object"]
        if (obj["charge"], obj["payment_intent"]) == (dispute["charge"], dispute["payment_intent"]):
            # The frozen engine requires fixture IDs. Keep every signed business
            # field and restore the original dispute ID in the billing citation.
            fixture["data"]["object"] = dict(dispute, id=obj["id"])
            result = investigate(fixture, now=now)
            result["facts"][0]["key"] = dispute["id"]
            return {k: result[k] for k in ("decision", "reason", "facts", "message")}
    return hold("No matching Nova charge and payment intent. Verify the merchant records.")


def review(db, event):
    row = query(db, """SELECT dispute,amount,currency,reason,snapshot,approved_revision,approved_at
                        FROM sandbox_reviews LEFT JOIN sandbox_context USING(event)
                        WHERE event=?""", (event,)).fetchone()
    if row is None:
        raise ValueError("Unknown review event")
    dispute, amount, currency, reason, snapshot, approved, stamp = row
    fields = dict(id=dispute, amount=amount, currency=currency, reason=reason,
                  **json.loads(snapshot or "{}"))
    report = investigate_snapshot(fields, datetime.now(timezone.utc))
    report.update(event=event, dispute=fields)
    report["revision"] = signature(report)
    if report["decision"] == "escalate":
        report["state"] = "specialist_required"
    elif stamp and approved == report["revision"]:
        report["state"] = "approved"
    else:
        report["state"] = "awaiting_approval"
    return report


def approve(db, event, revision):
    with write_transaction(db, lock_event=event):
        current = review(db, event)
        if current["state"] != "awaiting_approval" or revision != current["revision"]:
            return False
        query(db, "UPDATE sandbox_context SET approved_revision=? WHERE event=?", (revision, event))
        query(db, "UPDATE sandbox_reviews SET approved_at=? WHERE event=?", (int(time.time()), event))
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["listen", "list", "inspect", "approve"])
    parser.add_argument("--event")
    args = parser.parse_args()
    db = inbox("stripe-sandbox.sqlite")
    if args.action == "list":
        for event, dispute in db.execute("SELECT event,dispute FROM sandbox_reviews"):
            report = review(db, event)
            print(json.dumps([event, dispute, report["decision"], report["state"]]))
        return
    if args.action in ("inspect", "approve"):
        if not args.event:
            parser.error("--event is required")
        try:
            report = review(db, args.event)
        except ValueError as exc:
            raise SystemExit(str(exc))
        print(json.dumps(report, indent=2))
        if args.action == "inspect":
            return
        if report["state"] != "awaiting_approval":
            raise SystemExit("This case is not eligible for approval")
        if input("Type the event ID again to approve local review only: ") != args.event:
            raise SystemExit("No approval recorded")
        if not approve(db, args.event, report["revision"]):
            raise SystemExit("Review changed or already approved. Inspect again.")
        print("Local approval recorded")
        return
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET")
    if not secret:
        raise SystemExit("Set STRIPE_WEBHOOK_SECRET to the test listener signing secret")

    with HTTPServer(("127.0.0.1", 4242), handler_for(db, secret)) as server:
        server.serve_forever()


def handler_for(db, secret):
    class Handler(BaseHTTPRequestHandler):
        def log_request(self, code="-", size="-"):
            # Never log the request line, query string, headers or raw payload.
            self.log_message("Webhook HTTP %s", code)

        def do_POST(self):
            if self.path != "/stripe":
                return self.send_error(404)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1048576:
                    return self.send_error(413)
                status = receive(db, self.rfile.read(size), self.headers.get("Stripe-Signature", ""), secret)
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                return self.send_error(400)
            except sqlite3.Error:
                return self.send_error(503, "Storage unavailable")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(status.encode())

    return Handler


if __name__ == "__main__":
    main()
