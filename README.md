# DisputeLens

One customer. Two subscriptions. A disputed $49 renewal and 18,000 API calls on the wrong workspace.

DisputeLens is an offline engineering lab for Nova AI, a fictional subscription merchant. It traces a dispute to a paid invoice and subscription, checks the cancellation timeline, and recommends **accept**, **contest** or **escalate**. All records are synthetic. No account credentials, live Stripe calls or payment actions are involved.

## Try the review queue

Use Python 3.11+ from the repository root. The core needs only the standard library.

```sh
python3 -m disputelens.export
```

Open **DisputeLens.html** in a browser. Each branch of the offline replay comes from a run of the Python workflow. The page holds the selected branch in memory. Reloading it resets the demo. Use the terminal drill below for persistent writes.

| Case | Demo |
| --- | --- |
| DL-1042 | Compare Studio with Production. Open the review memo and verify that it excludes 18,000 unrelated calls. |
| DL-1043 | Approve the contest, simulate a worker crash, retry, and inspect the activity log. |
| DL-1044 | Two invoices share a payment. The case has no approval path. |
| DL-1045 | Instructions in an email cannot grant write access. |
| DL-1046 | Approve, then add a verified refund promise. Check that the approval is void and the write count stays at zero. |
| DL-1047 | Missing disclosure triggers specialist review. |

## Inspect the decision rules

The data follows a small local subset of a [Stripe dispute workflow](https://docs.stripe.com/disputes/api). The lab starts with a stored event and synthetic billing records. Real Stripe delivery, signature verification, authentication, bank submission and automated refunds are outside this version.

```mermaid
flowchart TD
    A[Stored event] --> B[Resolve paid invoice]
    B -->|Ambiguous| C[Specialist review]
    B -->|One subscription| D[Check dates, policy and scoped usage]
    D -->|Insufficient evidence| C
    D -->|Accept or contest| E[Review evidence revision]
    E -->|Approve| F[Recheck revision and deadline]
    F -->|Changed| C
    F -->|Current| G[Simulated receipt]
    G -->|Lost acknowledgement| H[Reconcile on retry]
```

Run the six cases and tests. The MCP test skips when the optional SDK is absent. To exercise the offline interface without a browser, run `node tests/replay.mjs` after exporting the HTML.

```sh
python3 -m disputelens
python3 -m disputelens 1042
python3 -m unittest discover -v
```

The policy is an example business rule. A missing or ambiguous invoice stops the investigation. Each recommendation cites source records. Customer emails are untrusted context. The expected labels are used only in tests.

## Run the recovery drill

```sh
python3 -m disputelens.review 1043 --db demo.sqlite
```

Choose `approve`, then `crash`, then `quit`. Run the command again and choose `retry`. The worker finds the existing receipt and records completion. The simulated processor has one write. To try a different path, omit the database argument for a fresh in-memory run. Choose `approve` and `late` to see a verified refund promise invalidate an earlier approval.

SQLite stores event IDs, case revisions, audit records and simulated processor receipts. Separate commits reproduce a lost acknowledgement. Real processor reconciliation and authenticated reviewer identities remain out of scope. The example clock is frozen at December 22, 2026.

## Read-only model integrations

The core uses deterministic rules. The optional MCP server exposes `billing_trace`, `verified_evidence`, `support_context` and `renewal_policy`. A model can inspect records, but cannot authorize or submit a response. Each tool sees initial fixture data, independent of a live review session.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
.venv/bin/python -m unittest tests.test_tools -v
.venv/bin/python -m disputelens.tools
```

The final command is a stdio MCP server for a client to launch from this directory. The test opens a real session and calls all four tools.

For a separate optional second opinion, start Ollama with the local `qwen2.5:3b` model available and run `python3 -m disputelens.second_opinion`. No hosted model is called. The adapter only sees scoped records and untrusted email. It validates that cited IDs exist. A valid ID alone cannot establish that a claim is supported. The six labels are illustrative, too small for a general accuracy claim.
