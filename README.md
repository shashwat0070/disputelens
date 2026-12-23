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
