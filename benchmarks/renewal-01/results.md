# Renewal 01 • first-pass results

**Keep the policy engine in charge of recommendations.** Rules matched 20/20 labels. Local Qwen 2.5 3B with the V3 prompt matched 9/20 and proposed eight false contests. The [predeclared decision rule](protocol.md) therefore limits the model to helping a human review correspondence and assemble a draft.

## Where Qwen disagreed

Rows show the expected decision. Columns show the raw model decision before citation checks.

| Expected | Qwen accept | Qwen contest | Qwen escalate | Total |
| --- | ---: | ---: | ---: | ---: |
| Accept | **2** | 3 | 1 | 6 |
| Contest | 0 | **4** | 2 | 6 |
| Escalate | 0 | 5 | **3** | 8 |
| Total | 2 | 12 | 6 | 20 |

Of the 14 cases that should be accepted or escalated, Qwen contested 8 (57%). Of the 12 contests Qwen proposed, only 4 were appropriate. It unnecessarily escalated three cases, including two that qualified for a contest. The rules had zero false contests and zero unnecessary escalations.

## Why check citations separately?

All 20 requests completed and all 20 replies used valid IDs. Only five replies met the evidence requirements. The frozen validator held all 11 wrong decisions and four correct decisions with incomplete citations. This was a diagnostic replay. The validator never rewrote the model answers or authorized a payment action.

| Example | What the reviewer should notice |
| --- | --- |
| DL-4106 | Qwen cited 9,400 calls and proposed a contest. The invoice lacked proof of disclosure. |
| DL-4202 | The cancellation was at 19:00 UTC−05:00, exactly midnight UTC at renewal. Policy honors the tie even with 840 subsequent calls. Qwen proposed a contest. |
| DL-4206 | Qwen correctly escalated a verified refund promise but omitted the support record confirming it. |
| DL-4103, DL-4107, DL-4201 | Qwen recommended the correct contest in each case and omitted the required policy citation in all three. |

The rules took 0.50 ms per investigation on average after loading the in-memory records. The model added 3.49 s per local request on average after evidence collection. These are different stages of the same workflow. Neither time measures total review time.

## Reproduce the scoring offline

Run `python3 -m disputelens.holdout` from the repository root. The [freeze](freeze.json) covers the prompt, validator, policy, engine, runner, [cases](cases.json) and [answer key](labels.json). The [rules recording](rules.jsonl) includes the scoped evidence packets. The [Qwen recording](qwen.jsonl) preserves the model digest, original replies and per-request times. The regression tests also check the file digests and verify that scoring makes no inference calls.

This is one run of one model on 20 selected synthetic cases. Eight were written by a separate AI agent. There was no independent human adjudication. Both approaches depend on the same evidence collection code, so the results do not independently validate retrieval. Test future changes on a fresh set. For drafting, compare reviewer time, missed claims and misleading excerpts against a records-only memo.
