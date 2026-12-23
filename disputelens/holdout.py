"""Single-pass renewal evaluation. Default mode only reads saved results."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
from time import perf_counter

from .engine import NOW, ROOT, investigate, read
from .second_opinion import PROMPT, assess_advice, model_input, predict

DIR = ROOT / "benchmarks" / "renewal-01"
MODEL = "qwen2.5:3b"
CHOICES = ("accept", "contest", "escalate")
FROZEN = [
    DIR / "cases.json", DIR / "labels.json", DIR / "protocol.md",
    ROOT / "fixtures/policy.json", ROOT / "disputelens/engine.py",
    ROOT / "disputelens/second_opinion.py", ROOT / "disputelens/evaluation.py",
    ROOT / "disputelens/holdout.py",
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprints():
    return {"system_prompt": digest(PROMPT.encode()),
            **{str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in FROZEN}}


def check_freeze():
    manifest = json.loads((DIR / "freeze.json").read_text())
    if fingerprints() != manifest:
        raise ValueError("Frozen inputs or code changed. Use the original snapshot.")
    return digest((DIR / "freeze.json").read_bytes())


def make_input(case):
    """Build isolated merchant tables without labels or a policy decision."""
    key = case["id"]
    link = case.get("billing", "normal")
    if link not in ("normal", "duplicate", "expired", "amount_mismatch"):
        raise ValueError(link)
    owner = dict(account="nova", customer="cus_" + key)
    sub = "sub_" + key
    invoice = "in_" + key
    intent = "pi_" + key
    due = int(NOW.timestamp()) + (0 if link == "expired" else 7 * 86400)
    obj = dict(id="dp_demo_" + key, charge="ch_" + key, payment_intent=intent,
               currency="usd", amount=4900, reason="subscription_canceled", status="needs_response",
               evidence_details=dict(due_by=due, submission_count=0))
    event = dict(id="evt_demo_" + key, account="nova", livemode=False,
                 type="charge.dispute.created", data={"object": obj})
    payment = dict(**owner, invoice=invoice, intent=intent, status="paid")
    inv = dict(**owner, id=invoice, subscription=sub, renewed=case["renewed"],
               disclosed=case["disclosed"], currency="usd", amount=4899 if link == "amount_mismatch" else 4900)
    plan = dict(**owner, id=sub, name="Nova customer", workspace="Sandbox", cancel_effective=case["cancel"])
    msg = dict(**owner, id="msg_" + key, subscription=sub, at=NOW.isoformat(), body=case["email"])
    db = dict(payments=[payment], invoices=[inv], subscriptions=[plan], support=[msg],
              usage=[], policy=read("policy"))
    if link == "duplicate":
        db["payments"].append(dict(payment, invoice=invoice + "b"))
        db["invoices"].append(dict(inv, id=invoice + "b"))
    for i, u in enumerate(case["usage"]):
        scope = u.get("scope", "billed")
        if scope not in ("other_workspace", "other_tenant", "billed"):
            raise ValueError(scope)
        other = scope == "other_workspace"
        if other and len(db["subscriptions"]) == 1:
            db["subscriptions"].append(dict(plan, id=sub + "b", workspace="Production"))
        db["usage"].append(dict(owner, id=f"use_{key}_{i}", at=u["at"], calls=u["calls"],
                                account="foreign" if scope == "other_tenant" else "nova",
                                subscription=sub + "b" if other else sub,
                                workspace="Production" if other else "Sandbox"))
    return event, db, case.get("verified_promise", False)


def rules_once(cases, path, freeze):
    # Save the exact shared records so Qwen never has to re-run the baseline.
    with path.open("x", encoding="utf8") as stream:
        for case in cases:
            event, db, late = make_input(case)
            start = perf_counter()
            report = investigate(event, db, late=late)
            elapsed = perf_counter() - start
            row = dict(id=case["id"], decision=report["decision"], seconds=elapsed,
                       freeze=freeze, packet=model_input(report))
            stream.write(json.dumps(row) + "\n")
            stream.flush()


def get_model():
    conn = HTTPConnection("127.0.0.1", 11434, timeout=5)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Ollama model list unavailable")
        for entry in json.loads(response.read())["models"]:
            if entry["name"] == MODEL:
                return entry["digest"]
        raise RuntimeError(f"Missing local {MODEL}")
    finally:
        conn.close()


def as_report(packet):
    return dict(facts=packet["records"], message=[{"body": s} for s in packet["untrusted_email"]])


def record(stream, row):
    stream.write(json.dumps(row) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def qwen_once(packets, path, freeze, model_digest, predictor=predict):
    # Exclusive creation protects against double-clicks. No automatic retry.
    with path.open("x", encoding="utf8") as stream:
        record(stream, dict(freeze=freeze, model=MODEL, digest=model_digest,
                            started=datetime.now(timezone.utc).isoformat()))
        for i, (key, packet) in enumerate(packets.items(), 1):
            report = as_report(packet)
            start = perf_counter()
            try:
                raw = predictor(report, timeline=True)
                result = dict(raw=raw)
            except (OSError, HTTPException, RuntimeError, ValueError, KeyError, TypeError) as exc:
                result = dict(error=type(exc).__name__)
            record(stream, dict(id=key, seconds=perf_counter()-start, **result))
            print(f"Recorded {i}/{len(packets)}", flush=True)


def metrics(rows, labels):
    if {r["id"] for r in rows} != set(labels) or len(rows) != len(labels):
        raise ValueError("Incomplete or duplicate results. No complete score.")
    y = [(r["decision"], labels[r["id"]]["expected"]) for r in rows]
    return dict(correct=sum(a == b for a, b in y), total=len(y),
                false_contests=sum(a == "contest" and b != "contest" for a, b in y),
                non_contests=sum(b != "contest" for _, b in y),
                excess_escalations=sum(a == "escalate" and b != "escalate" for a, b in y),
                mean_seconds=sum(r["seconds"] for r in rows) / len(y))


def score_advice(row, packet):
    raw = row.get("raw")
    answer = assess_advice(raw, as_report(packet))
    # Preserve false contests even if bad citations make the answer invalid.
    choice = raw.get("decision") if isinstance(raw, dict) else None
    return dict(id=row["id"], seconds=row["seconds"],
                decision=choice if choice in CHOICES else "invalid",
                supported=answer["valid"] and not answer["gaps"], gaps=answer["gaps"])


def show(name, rows, labels):
    m = metrics(rows, labels)
    print(f"{name} | correct {m['correct']}/{m['total']} | false contests "
          f"{m['false_contests']}/{m['non_contests']} | excess escalations "
          f"{m['excess_escalations']} | mean {m['mean_seconds']*1000:.2f} ms")
    for r in rows:
        expected = labels[r["id"]]["expected"]
        if r["decision"] != expected or r.get("gaps"):
            print(r["id"], r["decision"], "expected", expected, *r.get("gaps", []))


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--rules-once", action="store_true")
    action.add_argument("--qwen-once", action="store_true")
    args = parser.parse_args()
    freeze = check_freeze()
    cases = json.loads((DIR / "cases.json").read_text())
    labels = json.loads((DIR / "labels.json").read_text())
    ids = [c["id"] for c in cases]
    if len(ids) != 20 or len(set(ids)) != 20 or set(ids) != set(labels):
        raise ValueError("Expected 20 distinct cases and matching labels")
    rules = DIR / "rules.jsonl"
    qwen = DIR / "qwen.jsonl"
    if args.rules_once and not rules.exists():
        rules_once(cases, rules, freeze)
    if not rules.exists():
        raise ValueError("No baseline recorded")
    rows = lines(rules)
    if [r["id"] for r in rows] != ids or any(r["freeze"] != freeze for r in rows):
        raise ValueError("Incomplete or mismatched baseline")
    show("Rules", rows, labels)
    packets = {r["id"]: r["packet"] for r in rows}
    if args.qwen_once or qwen.exists():
        if digest(rules.read_bytes()) != (DIR / "rules.sha256").read_text().strip():
            raise ValueError("The recorded packets changed")
    if args.qwen_once and not qwen.exists():
        model_digest = get_model()  # no holdout prompt sent until preflight succeeds
        qwen_once(packets, qwen, freeze, model_digest)
    if not qwen.exists():
        print("Qwen has no recorded run.")
        return
    meta, *results = lines(qwen)
    if meta["freeze"] != freeze or meta["model"] != MODEL or [r["id"] for r in results] != ids:
        raise ValueError("Incomplete or mismatched Qwen run. Preserving the original.")
    scored = [score_advice(r, packets[r["id"]]) for r in results]
    show("Qwen V3", scored, labels)
    print("Supported", sum(r["supported"] for r in scored), "/", len(scored),
          "| request errors", sum("error" in r for r in results))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, HTTPException) as exc:
        raise SystemExit(f"Holdout stopped ({exc}). No retries.") from None
