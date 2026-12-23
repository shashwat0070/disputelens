"""Score advisory outputs without changing a prediction or authorizing a write."""
from .engine import parse


def evidence_gaps(answer, report):
    """Check a validated answer against typed case records, independently of labels.

    The engine emits an Invoice only after a unique, matching paid invoice is
    resolved. Only the billed workspace's usage reaches these records.
    """
    records = report["facts"]
    cited = set(answer["citations"])
    missing = []

    def require(source, predicate=None):
        matches = [r for r in records if r["source"] == source
                   and (predicate is None or predicate(r.get("fields", {})))]
        if not matches:
            missing.append(f"no qualifying {source} record")
        elif not any(r["key"] in cited for r in matches):
            missing.append(f"missing {source} citation")

    require("Policy")
    fields = {r["source"]: r.get("fields", {}) for r in records}
    invoice = fields.get("Invoice", {})
    cancel = fields.get("Subscription", {}).get("cancel_effective")
    decision = answer["decision"]
    if "Invoice links" in fields:
        require("Invoice links")
        if decision != "escalate":
            missing.append("no unique invoice")
        return missing
    if "Support" in fields:
        require("Support")
        if decision != "escalate":
            missing.append("verified support exception")
        return missing
    if not invoice:
        require("Billing")
        if decision != "escalate":
            missing.append("unresolved or ineligible charge")
        return missing

    require("Invoice")
    require("Subscription")
    if not cancel:
        if decision != "escalate":
            missing.append("unverified cancellation date")
        return missing
    canceled_in_time = parse(cancel) <= parse(invoice["renewed"])
    positive = any(r["source"] == "Usage" and r["fields"]["calls"] > 0 for r in records)
    if decision == "contest":
        if canceled_in_time:
            missing.append("canceled by renewal")
        if invoice["disclosed"] is not True:
            missing.append("renewal disclosure absent")
        require("Usage", lambda row: row.get("calls", 0) > 0)
    elif decision == "accept":
        if not canceled_in_time:
            missing.append("cancellation after renewal")
    elif canceled_in_time or (positive and invoice["disclosed"] is True):
        missing.append("no unresolved exception")
    elif invoice["disclosed"] is True and "Usage" in fields:
        require("Usage")
    return missing


def summarize(rows):
    total = len(rows)
    contests = [r for r in rows if r["decision"] == "contest"]
    return {
        "cases": total,
        "correct": sum(r["decision"] == r["expected"] for r in rows),
        "valid": sum(r["valid"] for r in rows),
        "supported": sum(r["valid"] and not r["gaps"] for r in rows),
        "contests": len(contests),
        "wrong_contests": sum(r["expected"] != "contest" for r in contests),
        "non_contest_cases": sum(r["expected"] != "contest" for r in rows),
    }
