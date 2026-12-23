"""Investigate synthetic subscription disputes. Read-only by design."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 18, tzinfo=timezone.utc)
TENANT = "nova"


def read(name):
    return json.loads((ROOT / "fixtures" / (name + ".json")).read_text(encoding="utf8"))


def sources():
    return {k: read(k) for k in ("payments", "invoices", "subscriptions", "usage", "support", "policy")}


def case_events():
    return {e["data"]["object"]["id"].split("_")[-1]: e for e in read("events")}


def signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def parse(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timezone required")
    return value


def day(text):
    return parse(text).astimezone(timezone.utc).strftime("%b %d, %Y")


def validate(event):
    if (event.get("type") != "charge.dispute.created" or event.get("livemode") is not False
            or event.get("account") != TENANT or not event["id"].startswith("evt_demo_")):
        raise ValueError("Only local Nova AI fixture events are allowed")
    d = event["data"]["object"]
    if not d["id"].startswith("dp_demo_") or d["currency"] != "usd" or d["amount"] <= 0:
        raise ValueError("Unsupported fixture")
    return d


def investigate(event, db=None, *, late=False, now=NOW):
    d = validate(event)
    db = sources() if db is None else db
    policy = db["policy"]
    ref = d["id"].split("_")[-1]
    details = d["evidence_details"]
    facts = []
    out = dict(id=ref, dispute=d["id"], amount=d["amount"], name="Unresolved account",
               due=datetime.fromtimestamp(details["due_by"], timezone.utc).strftime("%b %d, %Y · %H:%M UTC"),
               late=late, facts=facts, workspaces=[], trace=[], message=None)

    def fact(source, title, text, key, **fields):
        record = dict(source=source, title=title, text=text, key=key)
        if fields:
            record["fields"] = fields
        facts.append(record)

    def finish(decision, title, reason):
        fact("Policy", "Nova AI · Renewal terms", policy["text"], policy["id"])
        out.update(decision=decision, title=title, reason=reason)
        # The fingerprint covers the actual recommendation, cited evidence and event.
        out["revision"] = signature([event, out])
        return out

    def hold(title, reason):
        return finish("escalate", title, reason)

    def scoped(table, **where):
        return [row for row in db[table] if row["account"] == TENANT and
                all(row[k] == v for k, v in where.items())]

    fact("Billing", "Renewal disputed", f"${d['amount']/100:,.2f} USD · {d['reason'].replace('_',' ')}", d["id"])
    if (d["status"] != "needs_response" or details["submission_count"] or
            details["due_by"] <= now.timestamp() or d["reason"] != "subscription_canceled"):
        return hold("Outside the pilot rules", "The deadline, prior submission, status or reason rules out an automatic recommendation.")
    intent = d.get("payment_intent")
    if not intent:
        return hold("Missing payment link", "A specialist must identify the payment before using activity records.")
    payments = scoped("payments", intent=intent, status="paid")
    out["trace"] = [d["charge"], intent]
    if len(payments) != 1:
        fact("Invoice links", "No unique invoice", f"{len(payments)} paid invoice links found. Usage lookup stopped.", intent,
             paid_links=len(payments))
        return hold("No unique invoice", "Resolve the payment to one invoice before attaching any subscription evidence.")
    link = payments[0]
    customer = link["customer"]
    invoices = scoped("invoices", id=link["invoice"], customer=customer)
    if len(invoices) != 1 or (invoices[0]["amount"], invoices[0]["currency"]) != (d["amount"], d["currency"]):
        return hold("Check the invoice", "The invoice is missing, ambiguous or does not match the disputed amount.")
    inv = invoices[0]
    sub_id = inv["subscription"]
    subscriptions = scoped("subscriptions", id=sub_id, customer=customer)
    if len(subscriptions) != 1:
        return hold("Subscription unresolved", "No unique subscription belongs to the billed customer.")
    sub = subscriptions[0]
    out.update(name=sub["name"], workspace=sub["workspace"])
    out["trace"].extend([inv["id"], sub_id])
    renewed = parse(inv["renewed"])
    fact("Invoice", f"{sub['workspace']} renewed on {day(inv['renewed'])}",
         "Renewal disclosure recorded." if inv["disclosed"] else "No proof of renewal disclosure.", inv["id"],
         renewed=inv["renewed"], disclosed=inv["disclosed"])
    cancel = sub["cancel_effective"]
    fact("Subscription", "Cancellation record", "Effective " + day(cancel) if cancel else "No verified effective date.",
         sub_id, cancel_effective=cancel)
    # Only this subscription's usage in the disputed period can be cited.
    # The other workspace count is a synthetic teaching aid, excluded from the packet.
    for space in [sub] + [s for s in scoped("subscriptions",customer=customer) if s["id"] != sub_id]:
        matched = space["id"] == sub_id
        rows = scoped("usage", customer=customer, subscription=space["id"], workspace=space["workspace"])
        rows = [u for u in rows if renewed <= parse(u["at"]) <= now]
        count = sum(u["calls"] for u in rows)
        out["workspaces"].append(dict(workspace=space["workspace"], calls=count, included=matched, id=space["id"]))
        if matched:
            for row in rows:
                fact("Usage", f"{row['calls']:,} calls on {day(row['at'])}",
                     f"Linked to {space['workspace']} during the disputed period. Activity alone cannot prove authorization.",
                     row["id"], calls=row["calls"])
            matched_calls = count
    messages = scoped("support", customer=customer, subscription=sub_id)
    # No customer text is interpreted as a command, a verified cancellation or a promise.
    out["message"] = [m for m in messages if parse(m["at"]) <= now]
    if late:
        fact("Support", "Refund commitment confirmed", "A supervisor verified a prior refund promise. Any earlier approval is void.", "note_"+ref)
        return hold("New evidence needs review", "A verified refund promise changes the case. Ask a specialist to reconcile it before taking action.")
    if not cancel:
        return hold("Missing cancellation record", "The effective cancellation time could not be verified.")
    if parse(cancel) <= renewed:
        return finish("accept", "Cancellation preceded renewal" if parse(cancel)<renewed else "Cancellation effective at renewal",
                      f"{sub['workspace']} was canceled effective {day(cancel)}. Nova AI renewed it on {day(inv['renewed'])}. The disputed renewal conflicts with policy.")
    if not inv["disclosed"] or not matched_calls:
        return hold("More evidence required", "The record lacks renewal disclosure or activity for this subscription. Request both before contesting.")
    return finish("contest", "Renewal preceded cancellation",
                  f"The disclosed renewal was on {day(inv['renewed'])}. Cancellation took effect on {day(cancel)}. Matching activity supports the timeline.")
