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
