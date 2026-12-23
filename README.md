# DisputeLens

One customer. Two subscriptions. A disputed $49 renewal and 18,000 API calls on the wrong workspace.

DisputeLens is an offline engineering lab for Nova AI, a fictional subscription merchant. It traces a dispute to a paid invoice and subscription, checks the cancellation timeline, and recommends **accept**, **contest** or **escalate**. All records are synthetic. No account credentials, live Stripe calls or payment actions are involved.

Run the six local cases with Python 3.11+ from the repository root.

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
