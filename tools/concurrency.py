"""Race identical HTTP requests against a disposable DisputeLens test stack."""
import argparse
import hmac
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection

from disputelens.engine import case_events

COUNTS = """SELECT (SELECT count(*) FROM sandbox_deliveries),
                   (SELECT count(*) FROM sandbox_context),
                   count(*), count(approved_at) FROM sandbox_reviews"""


def check(actual, expected):
    if actual != expected:
        raise AssertionError(f"Expected {expected}, got {actual}")


def race(size, send):
    ready = threading.Barrier(size, timeout=15)

    def worker(_):
        ready.wait()
        return send()

    with ThreadPoolExecutor(max_workers=size) as pool:
        return Counter(pool.map(worker, range(size)))


def exercise(port, counts):
    def request(method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    auth = {"Authorization": "Bearer " + os.environ["REVIEW_TOKEN"],
            "Content-Type": "application/json"}
    for attempt in range(100):
        try:
            check(request("GET", "/reviews", headers=auth), (200, []))
            break
        except OSError:
            if attempt == 99:
                raise
            time.sleep(0.1)

    event = case_events()["1043"]
    event.pop("account")
    event["id"] = "evt_race"
    dispute = event["data"]["object"]
    dispute.update(object="dispute", id="du_race")
    dispute["evidence_details"]["due_by"] = int(time.time()) + 3600
    raw = json.dumps(event).encode()
    stamp = str(int(time.time()))
    key = os.environ["STRIPE_WEBHOOK_SECRET"].encode()
    sig = hmac.digest(key, stamp.encode() + b"." + raw, "sha256").hex()
    signed = {"Stripe-Signature": f"t={stamp},v1={sig}", "Content-Type": "application/json"}

    def deliver():
        status, data = request("POST", "/stripe", raw, signed)
        check(status, 200)
        return data["status"]

    deliveries = race(16, deliver)
    check(deliveries, {"pending": 1, "duplicate_event": 15})
    check(counts(), (1, 1, 1, 0))
    print("16 identical deliveries: 1 pending, 15 duplicates, 1 case, 0 approvals")

    url = "/reviews/evt_race"
    status, report = request("GET", url, headers=auth)
    check((status, report["decision"], report["state"]), (200, "contest", "awaiting_approval"))
    body = json.dumps(dict(confirm_event=event["id"], revision=report["revision"])).encode()

    def confirm():
        return request("POST", url + "/approve", body, auth)[0]

    check(race(8, confirm), {200: 1, 409: 7})
    check(deliver(), "duplicate_event")
    check(counts(), (1, 1, 1, 1))
    check(request("GET", url, headers=auth)[1]["state"], "approved")
    print("8 confirmations: 1 approved, 7 conflicts. Replay preserved the approval.")


@contextmanager
def native():
    import psycopg
    import uvicorn
    from disputelens.api import create_app

    dsn = os.environ["DISPUTELENS_TEST_DSN"]
    schema = "dl_race_" + secrets.token_hex(12)

    def connect():
        db = psycopg.connect(dsn, autocommit=True)
        db.execute(f"SET search_path TO {schema}")
        return db

    with psycopg.connect(dsn, autocommit=True) as admin, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(connect), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        admin.execute(f"CREATE SCHEMA {schema}")
        try:
            admin.execute(f"SET search_path TO {schema}")
            thread.start()
            yield sock.getsockname()[1], lambda: admin.execute(COUNTS).fetchone()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            admin.execute(f"DROP SCHEMA {schema} CASCADE")


@contextmanager
def compose():
    project = "dl-race-" + secrets.token_hex(12)
    command = ["docker", "compose", "-f", "compose.yaml", "-p", project]
    os.environ["PGPASSWORD"] = secrets.token_hex(32)

    def counts():
        result = subprocess.check_output(command + [
            "exec", "-T", "db", "psql", "-U", "disputelens", "-d", "disputelens",
            "-At", "-c", COUNTS], text=True)
        return tuple(map(int, result.strip().split("|")))

    subprocess.run(command + ["config", "--quiet"], check=True)
    subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], check=True)
    try:
        subprocess.run(command + ["up", "--build", "--wait", "--wait-timeout", "90"], check=True)
        yield 4242, counts
    finally:
        # Only this randomly named project's containers and database volume.
        subprocess.run(command + ["down", "--volumes", "--rmi", "local"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose", action="store_true", help="use a disposable Docker Compose project")
    args = parser.parse_args()
    os.environ["STRIPE_WEBHOOK_SECRET"] = secrets.token_hex(32)
    os.environ["REVIEW_TOKEN"] = secrets.token_hex(32)
    with (compose() if args.compose else native()) as stack:
        exercise(*stack)
