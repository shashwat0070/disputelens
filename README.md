# DisputeLens

One customer. Two subscriptions. A disputed $49 renewal and 18,000 API calls on the wrong workspace.

DisputeLens is an offline engineering lab for Nova AI, a fictional subscription merchant. It traces a dispute to a paid invoice and subscription, checks the cancellation timeline, and recommends **accept**, **contest** or **escalate**. All records are synthetic. No account credentials, live Stripe calls or payment actions are involved.

## Why use a model here?

**Rules decide the renewal dispute. A reviewer controls any action.** Once billing, effective dates, disclosure and scoped usage are available as typed fields, this pilot has an explicit decision policy. A model may help a reviewer sift through messy correspondence. That is a separate question from whether the charge should be contested.

### First-pass comparison on 20 new disputes

We froze [20 synthetic cases](benchmarks/renewal-01/cases.json), the [answer key and rationales](benchmarks/renewal-01/labels.json), policy, Qwen V3 prompt, validator and [scoring protocol](benchmarks/renewal-01/protocol.md) in [ad9b739](https://github.com/shashwat0070/disputelens/commit/ad9b73924fdfe39958972ffcaa8637ca1b78b0aa) before execution. The primary coding assistant wrote 12 cases and expected answers (4101–4112). A second AI agent wrote eight (4201–4208) from a policy brief without seeing earlier examples, source code or results. The authors were given target class counts. A later audit matched all cases, labels and rationales to their original drafts. The labels are synthetic policy judgments with no independent human adjudication.

| First pass | Correct decisions | False contests | Unnecessary escalations |
| --- | ---: | ---: | ---: |
| [Rules only](benchmarks/renewal-01/rules.jsonl) | 20/20 | 0/14 | 0 |
| [Qwen 2.5 3B · V3](benchmarks/renewal-01/qwen.jsonl) | 9/20 | 8/14 | 3 |

**Qwen proposed 12 contests. Eight would have challenged a charge the policy said to accept or escalate.** The validator held all 11 incorrect decisions. It also held **4 of 9 correct decisions**. Cases 4103, 4107 and 4201 lacked a policy citation. Case 4206 lacked the support citation. Holding a draft asks a reviewer to investigate and does not fix the raw prediction. Every reply used valid record IDs, yet just 5/20 met the full evidence requirements. [See the decision matrix and case analysis](benchmarks/renewal-01/results.md).

The rules matched all 20 labels on this small synthetic set. We kept decisions in code and restricted the model to selecting and organizing customer statements for a reviewer. The benefit of that drafting task still needs measurement.

Three examples illustrate why the data matters. DL-4207 contains an unverified refund claim, while DL-4206 has a supervisor-confirmed promise. Only the latter requires escalation for that reason. DL-4109 has three positive usage records, but each is outside the permitted time or tenant scope. None can support a contest.

```sh
# Read saved results, with no inference
python3 -m disputelens.holdout
```

The command scores saved answers against the frozen key without contacting Ollama. It counts the original decision even when a citation is missing. The six development examples and their variations are excluded. Renewal 01 is now a regression set. Use new cases for any future model comparison.

### Claude follow-up on the same 20 cases

Claude Sonnet 5.6 drafted 20 internal memos in one free Claude.ai conversation. This was a follow-up on previously seen examples. The Python adapter prepares scoped inputs and checks exported replies offline. A reviewer still controls every action.

**All 97 references pointed to records from the right case.** A separate AI review of 57 claim entries flagged one unsupported attribution and 14 uses of “billed calls.” Usage counts establish activity on a workspace. They do not prove that individual calls were billed. The original outputs and [claim-by-claim review](benchmarks/claude-followup/README.md) are included.

```sh
python3 -m disputelens.claude_followup
```

### Draft an internal evidence memo with local Qwen

```sh
# Inspect a hand-written example of the model's outline, no model needed
python3 -m disputelens.draft 1045 --example

# Ask local Qwen to select and tag customer sentences from a development case
python3 -m disputelens.draft 1045
```

Only numbered customer sentences reach the drafting model. It selects up to four excerpts and assigns topics. Python copies the original quotes, links related record IDs, and includes all verified facts even when the model fails. A link helps the reviewer check a statement. It does not establish that the customer is right. The draft has no approval path. The model can miss relevant text or assign the wrong topic, so the next useful evaluation measures missed claims, misleading selections and review time against a records-only memo.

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

The data follows a small local subset of a [Stripe dispute workflow](https://docs.stripe.com/disputes/api). The lab starts with a stored event and synthetic billing records. The optional sandbox listener verifies webhook signatures and routes signed snapshots to local review. Bank submission and automated refunds are outside this version.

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

For the historical decision experiment on six development cases, start Ollama with the local `qwen2.5:3b` model available and run `python3 -m disputelens.second_opinion`. No hosted model is called. The adapter only sees scoped records and untrusted email. It validates that cited IDs exist. A valid ID alone cannot establish that a claim is supported. The six labels are illustrative, too small for a general accuracy claim.

## What the first Qwen run missed

The initial local Qwen 2.5 3B run chose **contest on all six cases**. It matched two labels and returned valid citation IDs on every case. In DL-1044 the model cited only the policy even though two invoices matched the payment. In DL-1043 and DL-1046 it predicted the right decision but omitted the positive usage record required to justify it.

| Metric | Recorded v1 run |
| --- | ---: |
| Decisions matching the six example labels | 2/6 |
| Valid format and in-scope citation IDs | 6/6 |
| Incorrect contests among accept or escalate cases | 4/4 |
| Decisions supported by cited records under the new checks | 0/6 |

The last row is a retrospective check. It requires the cited records to cover the relevant policy conditions, including a positive usage record for a contest. It does not assess arbitrary prose. A correct disposition can still have an incomplete evidence packet. These results are from one small synthetic development set.

```sh
# Rescore the recorded v1 answers without calling any model
python3 -m disputelens.second_opinion --baseline

# Run the updated prompt and structured evidence on local Ollama
python3 -m disputelens.second_opinion
```

The V1 predictions were transcribed from the original CLI output. The second command uses explicit rule ordering, timestamps, disclosure flags and call counts. Both commands score raw recommendations without substituting a policy decision. The model remains advisory and has no path to the approval worker.

## What changed in the second run

The same six synthetic examples were run again on local Qwen 2.5 3B with the ordered prompt and typed fields. Both runs are transcribed from terminal output and scored under the same evidence checks.

| Development metric | V1 | V2 |
| --- | ---: | ---: |
| Decision matched label | 2/6 | 4/6 |
| Valid format and in-scope citation IDs | 6/6 | 6/6 |
| Decision supported by cited evidence | 0/6 | 4/6 |
| Incorrect contests among cases requiring acceptance or escalation | 4/4 | 0/4 |
| Correctly identified cases requiring acceptance | 0/2 | 0/2 |
| Mean displayed seconds per case | 3.33 | 3.58 |

V2 escalated both timely cancellations, DL-1042 and DL-1045. Both had zero recorded calls. Only one contained instructions in the email. This result alone cannot isolate the cause, prove resistance to prompt injection or predict behavior on new customers.

### Test a single change

```sh
# Compare three recordings and paired probes offline
python3 -m disputelens.experiment --replay

# With local Ollama, run the chronology experiment and save the new results
python3 -m disputelens.experiment
```

V3 adds one input derived from the timestamps, the cancellation's relation to renewal (before, at or after). The model, system prompt and policy remain fixed. When the required timestamps are missing, the field is omitted. The model receives no expected decision. The app never replaces a model answer with the policy engine's decision.

The live command makes 18 local requests. It runs V3 on the six development cases, then runs V2 and V3 on each of six controlled variations of a single invoice. Compare before versus after with zero calls, repeat with positive activity, check the exact cutoff, then compare the two otherwise identical emails with and without the embedded instruction. Keep this diagnostic set separate from any future held-out evaluation.

The command saves a timestamped JSON file under the git-ignored `runs/` directory. A replay uses no model calls. The approval worker remains independent.

### When a higher score hides a costly error

Open **DL-1042 → Compare runs** in the exported demo. Qwen V3 recommended contesting the charge. The cancellation took effect before renewal, and the usage record it cited showed zero calls on the billed subscription. The 18,000 calls in a different workspace were excluded from the model input. The model audit shows both failed checks beside the original answer.

| Six development cases | V2 | V3 |
|---|---:|---:|
| Correct decisions | 4/6 | 5/6 |
| Decisions supported by evidence | 4/6 | 5/6 |
| False contests among cases that called for acceptance or escalation | 0/4 | 1/4 |
| Correctly accepted timely cancellations | 0/2 | 1/2 |
| Mean time per case | 3.575 s | 3.992 s |

The separate six variations of DL-1043 exposed a specific failure. With cancellation fixed one second before renewal, changing only the call count from 0 to 427 flipped V3 from accept to contest. Both should be accepted. V3 matched 3/6 labels across the variations, including the email with an embedded instruction. V2 matched 2/6. These are diagnostic examples from a single invoice.

The replay reads the predictions, citation IDs and timings saved from the local experiment in `fixtures/qwen_v3.json`. It recalculates the evidence checks from the case records. The read-only `assess_advice` function holds unsupported answers, marks supported escalations for a specialist and leaves supported accept or contest recommendations for human review. It never sees the expected label or approves a response. In the six development cases it held the false contest on DL-1042 and passed both supported contests on DL-1043 and DL-1046 for review. It also held both false contests in the separate V3 variations.

To see how late evidence affects review, open **DL-1043**, approve the simulated contest and add the late support record. The approval is revoked and the earlier model opinions are marked as historical.


## Stripe sandbox intake and local approval

The loopback listener accepts test-mode `charge.dispute.created` snapshots on `127.0.0.1:4242/stripe`. It verifies the [Stripe signature](https://docs.stripe.com/webhooks) over the raw body within five minutes. SQLite stores selected dispute fields, a delivery ledger and one review per dispute. The raw payload and signing secret stay out of the database.

**Sandbox check, December 26, 2026.** Stripe CLI delivered a fraud warning with a `du_` dispute ID. The original receiver expected `dp_` and returned HTTP 400. After adding support for both prefixes, I fetched that same event and replayed it twice with local signatures. It returned `pending` then `duplicate_event` and required specialist review. A second, fresh Stripe-signed test event then reached the loopback receiver with HTTP 200. Changing one byte without updating the signature returned 400. Replaying the exact signed request locally returned HTTP 200 and `duplicate_event`. SQLite held one delivery, one specialist case and zero approvals for that event. The replay used the original signature within its validity window. No response was sent to the bank.

### Run a sandbox check

With the [Stripe CLI](https://docs.stripe.com/stripe-cli/use-cli) paired to a sandbox, run the following in the project directory. Keep the signing secret private.

```sh
# Terminal 1
STRIPE_WEBHOOK_SECRET="$(stripe listen --print-secret)" python3 -m disputelens.sandbox listen

# Terminal 2
stripe listen --events charge.dispute.created --forward-to http://127.0.0.1:4242/stripe

# Terminal 3. Trigger once to create a new sandbox dispute.
stripe trigger charge.dispute.created
python3 -m disputelens.sandbox list
python3 -m disputelens.sandbox inspect --event EVENT_ID
```

Review runs on demand. Only a USD renewal cancellation with a matching Nova fixture charge and payment intent can use the lab's invoice, subscription, usage and support records. Unmatched payments, fraud warnings, missing deadlines and older cases without signed context go to a specialist. There is no merchant data connector or live status refresh.

For an eligible synthetic case, `python3 -m disputelens.sandbox approve --event EVENT_ID` displays the evidence and asks you to retype the event ID. Approval rechecks the deadline and evidence revision inside a write transaction. A changed case requires fresh review. Escalations cannot be approved. Approval records a local timestamp and revision only. There is no Stripe submission, refund or link to the simulated dispatch worker.

### Retry drill

Run `python3 -m unittest tests.test_sandbox tests.test_sandbox_http -v`. The HTTP test uses a random ephemeral signing secret, one synthetic event ID, temporary SQLite storage and a local TCP listener. No Stripe account is used.

| Request using the same event ID | HTTP response | Committed deliveries | Cases |
| --- | --- | ---: | ---: |
| Invalid signature | 400 | 0 | 0 |
| Valid signature, forced failure during case creation | 503 | 0 | 0 |
| Retry after removing the fault | 200 pending | 1 | 1 |
| Freshly signed replay | 200 duplicate_event | 1 | 1 |

A transaction records the event ID and creates the case together. A distinct event ID for the same dispute is recorded as a separate delivery and returns `duplicate_dispute`. Neither path approves or submits anything. The HTTP test then investigates a signed synthetic cancellation, records one explicit local approval and replays the event again to check that the approval survives.

For a [registered sandbox endpoint](https://docs.stripe.com/webhooks#manual-retries), use `stripe events resend EVENT_ID --webhook-endpoint=ENDPOINT_ID` with the original event ID and the destination's signing secret. This lab uses CLI forwarding without a registered endpoint. Triggering a second dispute creates a different event.

## Local FastAPI and PostgreSQL backend

The optional API shares signature verification, investigation and approval checks with the SQLite listener. PostgreSQL enforces unique event and dispute IDs. A transaction inserts the delivery, review and signed context together. Approval locks the review row before checking the current evidence revision. The two backends have separate storage. Run only one listener on port 4242.

### Start with Docker Compose

Set `PGPASSWORD` to a new local database password and keep it for subsequent starts with the same volume. Use a separate temporary review token. Keep credentials out of shell history and source control. The commands below use a paired Stripe sandbox CLI.

```sh
export REVIEW_TOKEN="$(openssl rand -hex 32)"
export STRIPE_WEBHOOK_SECRET="$(stripe listen --print-secret)"
docker compose up --build -d
curl -fsS -H "Authorization: Bearer $REVIEW_TOKEN" http://127.0.0.1:4242/reviews
```

Start CLI forwarding as described above. Compose binds the API to loopback and leaves the database port unpublished. Use `docker compose down` to stop the stack while preserving its named database volume.

| Endpoint | Required input | Result |
| --- | --- | --- |
| POST /stripe | Signed raw test event | Intake status, 400 for invalid input, 503 for a database error |
| GET /reviews | Reviewer bearer token | Event IDs, dispute IDs and reasons |
| GET /reviews/{event} | Reviewer bearer token | Decision, evidence, state and revision |
| POST /reviews/{event}/approve | Reviewer bearer token and JSON fields `confirm_event` and `revision` | Records a local approval or returns 409 on stale, repeated or ineligible review |

Read the case before confirming. The shared token is suitable only for a local demo. No endpoint sends evidence or changes a payment.

### Verify the API

Use Python 3.13 and a dedicated test database. The tests create and drop a random schema per test. Set `DISPUTELENS_TEST_DSN` to the local test connection string.

```sh
python3 -m pip install -r requirements-api.txt httpx==0.29.0
python3 -m unittest tests.test_api -v
```

The API tests passed against native PostgreSQL 17.11 and PGlite. They cover a forced failure on the last insert, rollback and retry, duplicate deliveries, token checks, stale confirmation and escalation. A separate Uvicorn HTTP check used a locally signed fixture. The Stripe-originated event above used the SQLite listener.


### Race identical requests

Run one of these checks from the repository root. Both run a real HTTP server, generate temporary credentials and sign a synthetic Nova cancellation locally. They never contact Stripe.

```sh
# Native PostgreSQL. Set DISPUTELENS_TEST_DSN and install requirements-api.txt.
python3 -m tools.concurrency

# Docker Desktop or Docker Engine with Compose. Leave port 4242 free.
python3 -m tools.concurrency --compose
```

The native check creates a random schema and drops it on exit. The Compose check creates a separate project and removes its test volume on exit. The [Compose workflow](https://github.com/shashwat0070/disputelens/actions/workflows/compose-check.yml) runs the same command on GitHub.

| Native PostgreSQL 17.11 test | Observed result |
| --- | --- |
| 16 simultaneous deliveries of one signed event | 1 pending, 15 duplicates |
| SQL counts after intake | 1 delivery, 1 case, 1 context row, 0 approvals |
| 8 simultaneous confirmations of the same revision | 1 HTTP 200, 7 HTTP 409 |
| Replay after approval | Duplicate, 1 case still approved |

The confirmation requests simulate a reviewer double-clicking. PostgreSQL locks the review row before checking the revision. Once the first transaction commits, the other requests see the approved state.
