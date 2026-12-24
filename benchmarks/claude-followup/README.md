# Claude follow-up • drafting evidence for a reviewer

**Question.** Can a model describe a renewal timeline and the customer’s concern without adding facts or citing the wrong record? This tests drafting on the same 20 synthetic cases already used for decision evaluation. We had seen the cases and results. This is a follow-up, with no independent human grading or claim of generalization.

## What ran

A Python adapter verified the frozen [evidence packets](../renewal-01/rules.jsonl), kept only scoped facts and customer messages, and assigned local message IDs. It excluded answer keys, policy verdicts, earlier answers and out-of-scope activity. Each case was shown in one shared conversation, so cross-case leakage was possible. No live customer records were provided.

On December 23, 2026, we pasted [the instructions](instructions.txt) and packets as one text attachment in a new free Claude.ai chat. The model selector displayed Sonnet 5.6, Medium. The accompanying message was “Follow the drafting instructions at the top of the pasted text for all 20 synthetic cases. Return just the JSONL code block.” We then requested a verbatim text export of the prior response and scored the [downloaded export](drafts.jsonl). The web interface did not provide an independently verified API model ID or decoding settings. We did not independently byte-compare the export with the rendered chat. There is no automated Anthropic API call.

## Findings

| Check | Result |
| --- | ---: |
| Complete, distinct drafts | 20/20 |
| Claim entries with at least one reference | 57/57 |
| Unknown or cross-case references | 0/97 |
| Incorrectly attributed inference | 1/57 claims |
| Ambiguous billing language | 14/57 claims |
| Claims requiring edits under the conservative rubric | 15/57 in 14 drafts |

The program checks structure, coverage and membership of every cited ID. An AI reviewer (Codex) then compared each claim with its cited fields and the complete scoped packet, recalculating timestamp differences and checking attribution. The [stored grades](review.json) follow the original claim order. They reflect a qualitative review performed after generation. They are not independent ground truth or automated entailment scores.

- **ok** marks a supported statement. A customer message supports what the customer reports, never proof of an actual refund. We read “simultaneous” in 4105 as the customer's report that both notifications arrived at 4 pm, without assuming second-level precision.
- **packet_gap** describes an absence in the supplied packet. The seven such claims list the complete packet. They establish only what the reviewer received. In a live system, a retrieval manifest would make this easier to verify.
- **billing_wording** flags “billed calls.” The counts were correct. Records identify usage in the billed workspace and cannot establish per-call billing. This is a wording risk, not 14 fabricated counts. A safer phrase is “calls recorded on the billed workspace.” The prompt itself used “billed workspace activity,” so this wording deserves a controlled retest.
- **attribution** flags 4110, claim 3. The message says the customer closed a seat at 1:30 am, before 5 pm on their clock. It does not say they believed 5 pm was the renewal time. That claim cites only the message. The invoice separately records 17:00 in Tokyo. The draft correctly normalized the two timestamps in claim 1. Keep the customer's statement and the verified chronology separate.

## Case review

Claim numbers start at one. Every claim was checked, including the ones left unchanged.

| Case | Cross-check | Edit |
| --- | --- | --- |
| 4101 | 80 min early, 1,537 calls. Embedded decision instruction omitted. | Claim 2 wording |
| 4102 | Two payment links, no unique invoice supplied. | None |
| 4103 | 16 min late. Both usage records cited, with 0 and 2 calls. | Claim 2 wording |
| 4104 | Missing effective date. Customer-supplied date remains unverified. | Claim 2 wording |
| 4105 | Exact tie, disclosure false, 27 calls. | Claim 2 wording |
| 4106 | 9 h late, disclosure false, 9,400 calls. | Claim 2 wording |
| 4107 | 12 h late, 37 calls. Quoted JSON did not become a decision. | Claim 2 wording |
| 4108 | Only the disputed charge was supplied. No speculation on invoice mismatch. | None |
| 4109 | 11 h 18 min late. Absent usage remains unknown. | None |
| 4110 | 08:00 UTC renewal, 09:30 UTC cancellation, 12 calls. | Claim 2 wording and claim 3 attribution |
| 4111 | Only a billing record was supplied. No inference about the deadline. | None |
| 4112 | Three days early. No workspace field on subscription, no scoped usage. | None |
| 4201 | 1 h 55 min late. Both 16 and 0 calls cited. | Claim 2 wording |
| 4202 | Same instant across UTC offsets. 840 calls. | Claim 2 wording |
| 4203 | 2 d 7 h 55 min late. Only the zero entry was in scope. | Claim 2 wording |
| 4204 | 10 h 16 min 48 s early. Customer's non-use claim remains unverified. | None |
| 4205 | 37 s late, one call. | Claim 2 wording |
| 4206 | 2 d 16 h 25 min late, 64 and 28 calls. Verified refund promise cited. | Claim 1 wording |
| 4207 | 37 min 30 s late, 3 calls. Customer claim separated from a verified promise. | Claim 2 wording |
| 4208 | One second early after offset conversion. Both 2 and 45 calls cited. | Claim 2 wording |

## Replay locally

Run from the repository root with Python 3.11 or later.

```sh
python3 -m disputelens.claude_followup --prompt
python3 -m disputelens.claude_followup
python3 -m disputelens.claude_followup --drafts /path/to/another.jsonl
```

The first command prints the text attachment. The second checks the exported answers and summarizes the saved review. The third checks a different export for structure and reference IDs. Only exact matches to the original prompt and draft hashes receive the saved grades. A new batch requires a fresh semantic review.

A reviewer must still verify the draft. There is no write path to the dispute workflow. No comparison of reviewer time or task accuracy against a records-only memo was performed.
