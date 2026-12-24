"""Local test-mode Stripe intake. Approval records a review only."""
import argparse
import hashlib
import hmac
import json
import os
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


def inbox(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS sandbox_reviews (
        event TEXT PRIMARY KEY, dispute TEXT UNIQUE NOT NULL, amount INTEGER,
        currency TEXT, reason TEXT, approved_at INTEGER)""")
    db.execute("PRAGMA foreign_keys=ON")
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS sandbox_deliveries (
            event TEXT PRIMARY KEY NOT NULL,
            dispute TEXT NOT NULL REFERENCES sandbox_reviews(dispute)
                DEFERRABLE INITIALLY DEFERRED)""")
        # Preserve event IDs from databases created before the delivery ledger.
        db.execute("""INSERT OR IGNORE INTO sandbox_deliveries(event, dispute)
                      SELECT event, dispute FROM sandbox_reviews""")
    return db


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
    if event["livemode"] is not False:
        raise ValueError("Sandbox only")
    if event["type"] != "charge.dispute.created":
        return "ignored"
    d = event["data"]["object"]
    if (d.get("livemode", False) is not False or d["object"] != "dispute"
            or not event["id"].startswith("evt_") or not d["id"].startswith("dp_")):
        raise ValueError("Expected test dispute")
    key, dispute = event["id"], d["id"]
    if (type(d["amount"]) is not int or d["amount"] <= 0 or
            not all(isinstance(d[k], str) and d[k] for k in ("currency", "reason"))):
        raise ValueError("Incomplete dispute")
    with db:
        db.execute("BEGIN IMMEDIATE")
        seen = db.execute("""INSERT INTO sandbox_deliveries(event, dispute) VALUES (?,?)
                             ON CONFLICT(event) DO NOTHING""", (key, dispute))
        if not seen.rowcount:
            original, = db.execute("SELECT dispute FROM sandbox_deliveries WHERE event=?", (key,)).fetchone()
            if original != dispute:
                raise ValueError("Conflicting event ID")
            return "duplicate_event"
        created = db.execute("""INSERT INTO sandbox_reviews(event,dispute,amount,currency,reason)
                                VALUES(?,?,?,?,?) ON CONFLICT(dispute) DO NOTHING""",
                             (key, dispute, d["amount"], d["currency"], d["reason"]))
    return "pending" if created.rowcount else "duplicate_dispute"


def approve(db, event):
    with db:
        return db.execute("UPDATE sandbox_reviews SET approved_at=? WHERE event=? AND approved_at IS NULL",
                          (int(time.time()), event)).rowcount == 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["listen", "list", "approve"])
    parser.add_argument("--event")
    args = parser.parse_args()
    db = inbox("stripe-sandbox.sqlite")
    if args.action == "list":
        for row in db.execute("SELECT * FROM sandbox_reviews"):
            print(json.dumps(row[:-1]), "approved" if row[-1] else "pending")
        return
    if args.action == "approve":
        if not args.event or input("Type the event ID again to approve local review only: ") != args.event:
            raise SystemExit("No approval recorded")
        print("Review approved" if approve(db, args.event) else "No pending match")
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
