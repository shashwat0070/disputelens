"""SQLite simulation. The receipts table stands in for an external processor."""
import json
import sqlite3

from .engine import investigate, validate, NOW


class WorkerCrash(Exception):
    """Fault injected between the processor commit and local acknowledgement."""


class Lab:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS cases (
            id TEXT PRIMARY KEY, event TEXT, state TEXT, revision TEXT, late INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS deliveries (event TEXT PRIMARY KEY, dispute TEXT);
        CREATE TABLE IF NOT EXISTS receipts (dispute TEXT PRIMARY KEY, revision TEXT, action TEXT);
        CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, dispute TEXT, note TEXT);
        """)

    def log(self, key, note):
        self.db.execute("INSERT INTO audit(dispute,note) VALUES (?,?)", (key, note))

    def intake(self, event):
        key = validate(event)["id"]
        with self.db:
            seen = self.db.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?)", (event["id"], key))
            if not seen.rowcount:
                return False
            added = self.db.execute("INSERT OR IGNORE INTO cases(id,event,state) VALUES (?,?,'review')",
                                    (key, json.dumps(event)))
            if added.rowcount:
                self.log(key, "Received a synthetic dispute event. No action authorized.")
            return bool(added.rowcount)

    def _case(self, key):
        row = self.db.execute("SELECT * FROM cases WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError(key)
        return row

    def _receipt(self, key):
        return self.db.execute("SELECT * FROM receipts WHERE dispute=?", (key,)).fetchone()

    def view(self, key, now=NOW):
        case = self._case(key)
        result = investigate(json.loads(case["event"]), late=bool(case["late"]), now=now)
        result["state"] = case["state"]
        result["writes"] = int(self._receipt(key) is not None)
        result["log"] = [r[0] for r in self.db.execute(
            "SELECT note FROM audit WHERE dispute=? ORDER BY seq", (key,))]
        return result

    def approve(self, key, revision):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            view = self.view(key)
            if view["state"] != "review" or view["decision"] == "escalate" or view["revision"] != revision:
                raise ValueError("Approval requires a current actionable recommendation")
            self.db.execute("UPDATE cases SET state='approved',revision=? WHERE id=?", (revision, key))
            self.log(key, f"Reviewer approved {view['decision']} for evidence revision {revision[:8]}.")

    def refer(self, key, *, late=False):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self._case(key)["state"] not in ("review", "approved") or self._receipt(key):
                raise ValueError("Cannot change an already processed case")
            self.db.execute("UPDATE cases SET state='referred',revision=NULL,late=? WHERE id=?", (late, key))
            self.log(key, "New refund commitment. Approval voided and case referred." if late else
                     "Reviewer referred the case. No processor action authorized.")

    def dispatch(self, key, *, crash=False, now=NOW):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self._case(key)
            if row["state"] == "complete":
                return "already recorded"
            if row["state"] != "approved":
                raise ValueError("No active approval")
            receipt = self._receipt(key)
            if receipt:
                if receipt["revision"] != row["revision"]:
                    raise ValueError("Conflicting receipt. Investigate manually.")
                self.log(key, "Recovered the existing receipt. No second write.")
            else:
                current = self.view(key, now)
                if current["revision"] != row["revision"] or current["decision"] == "escalate":
                    self.db.execute("UPDATE cases SET state='referred',revision=NULL WHERE id=?", (key,))
                    self.log(key, "Eligibility changed. Stale approval blocked.")
                    return "blocked"
                self.log(key, "Worker attempted an approved action in the simulator.")
                self.db.execute("INSERT INTO receipts VALUES (?,?,?)",
                                (key, row["revision"], current["decision"]))
        if crash and not receipt:
            raise WorkerCrash("Receipt committed. Local acknowledgement missing.")
        # An independent commit simulates the worker acknowledging a successful call.
        with self.db:
            saved = self.db.execute("UPDATE cases SET state='complete' WHERE id=? AND state='approved'", (key,))
            if saved.rowcount:
                self.log(key, "Simulation complete. One processor receipt recorded.")
        return "reconciled" if receipt else "recorded"
