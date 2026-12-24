"""Create a synthetic Claude.ai drafting batch, or audit its saved JSONL offline."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .holdout import DIR, check_freeze, digest, lines

OUT = DIR.parent / "claude-followup"


def packets():
    freeze = check_freeze()
    src = DIR / "rules.jsonl"
    if digest(src.read_bytes()) != (DIR / "rules.sha256").read_text().strip():
        raise ValueError("Evidence snapshot changed")
    batch = {}
    for row in lines(src):
        key, packet = row["id"], row["packet"]
        if row["freeze"] != freeze or key in batch:
            raise ValueError("Inconsistent snapshot")
        facts = {f["key"]: f.get("fields", f["text"]) for f in packet["records"]
                 if f["source"] != "Policy"}
        # Give emails local reference IDs, never authority as billing facts.
        for i, body in enumerate(packet["untrusted_email"]):
            facts[f"msg_{key}_{i}"] = body
        batch[key] = facts
    return batch


def prompt():
    data = [json.dumps(dict(id=k, records=v), ensure_ascii=False, separators=(",", ":"))
            for k, v in packets().items()]
    return (OUT / "instructions.txt").read_text().strip() + "\n\n" + "\n".join(data) + "\n"


def audit(rows, batch):
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "claims"}:
            raise ValueError("Unexpected fields in draft")
        key, claims = row["id"], row["claims"]
        if not isinstance(key, str) or key not in batch or key in by_id:
            raise ValueError("Unknown or repeated case")
        if not isinstance(claims, list) or not 1 <= len(claims) <= 3:
            raise ValueError(f"Invalid number of claims in {key}")
        issues = []
        for n, claim in enumerate(claims, 1):
            if (not isinstance(claim, dict) or set(claim) != {"text", "refs"} or
                    not isinstance(claim["text"], str) or not claim["text"].strip()):
                raise ValueError(f"Invalid claim in {key}")
            refs = claim["refs"]
            if not isinstance(refs, list) or not refs or not all(isinstance(r, str) for r in refs):
                issues.append((n, "missing or malformed citation"))
            else:
                issues.extend((n, r) for r in refs if r not in batch[key])
        by_id[key] = issues
    if set(batch) != set(by_id):
        raise ValueError("Missing drafts")
    return by_id


def review_counts(rows, saved):
    """Summarize the recorded AI review, never assign semantic grades to new replies."""
    by_id = saved["review"]
    if set(by_id) != {row["id"] for row in rows}:
        raise ValueError("Review coverage differs from drafts")
    totals = Counter()
    for row in rows:
        grades = by_id[row["id"]]
        if (len(grades) != len(row["claims"]) or
                set(grades) - {"ok", "packet_gap", "billing_wording", "attribution"}):
            raise ValueError("Missing or unknown claim grade")
        totals.update(grades)
    return dict(totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", action="store_true")
    parser.add_argument("--drafts", type=Path, default=OUT / "drafts.jsonl")
    args = parser.parse_args()
    if args.prompt:
        print(prompt(), end="")
        return
    rows = lines(args.drafts)
    issues = audit(rows, packets())
    print(len(rows), "drafts,", sum(len(r["claims"]) for r in rows), "claims")
    print("Cases with missing or foreign IDs:", {k: v for k, v in issues.items() if v})
    print("Citation references:", sum(len(c["refs"]) for row in rows for c in row["claims"]))
    saved = json.loads((OUT / "review.json").read_text())
    if (digest(args.drafts.read_bytes()) == saved["drafts_sha256"] and
            digest(prompt().encode()) == saved["prompt_sha256"]):
        print("Recorded AI review:", review_counts(rows, saved))
    else:
        print("Unreviewed batch. Check each claim against its citations separately.")
    if any(issues.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
