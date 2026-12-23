# Renewal 01 • first-pass protocol

These 20 synthetic disputes were labeled before execution. The primary author wrote 4101–4112. A separate AI agent wrote 4201–4208 from a policy brief without seeing prior cases, implementation or model answers. Neither author is an independent human reviewer. The set intentionally stresses boundary cases. Class counts are 6 accept, 6 contest and 8 escalate. This is a one-time diagnostic, not an estimate of merchant traffic.

## Locked before scoring

- Freeze the cases, answer key with rationales, protocol, POL-3 text, deterministic engine, V3 prompt and timeline input, validator and runner by SHA-256 in Git. No edits to these components during evaluation.
- Evaluate the existing Python policy engine once with isolated synthetic tables at the fixed snapshot of December 22, 2026 at 18:00 UTC. No model and no use of the answer key to choose a decision. Store the scoped facts and untrusted email separately from the verdict. Pin the saved file digest before inference.
- Use exactly one local Ollama request per case, in file order, with Qwen 2.5 3B, temperature zero and JSON output. V3 sees only the saved facts, email and derived chronology. No labels, rationale, baseline verdict, other cases or feedback. A model availability check uses no test prompts.
- Retain the raw JSON reply or error type. Each file is created exclusively. Repeating a completed command reads the saved results. An interrupted run stays incomplete. Do not delete or retry it. No replacing wrong answers with validator output.
- Score both by exact raw decision agreement out of 20, false contests out of the 14 cases that should be accepted or escalated, and unnecessary escalation count. Invalid decisions or request errors count as misses. A recognizable contest with invalid citations still counts as a contest. Report evidence support separately for Qwen. The rules engine emits the full packet, so citation selection is not directly comparable.
- Time the rules investigation after loading the synthetic records. Time the additional local Qwen request including serialization and generation. The model relies on the same upstream record selection as the rules. This comparison tests whether a model adds decision value after deterministic evidence collection. There is no independent test of retrieval quality.
- If rules match or beat Qwen on agreement with no more false contests, retain rules for decisions and limit model work to untrusted correspondence and drafting evidence for review. A perfect rules score already establishes that Qwen can at most tie on both decision metrics. Any inconclusive result requires separate investigation. No variant grants the model approval or submission privileges.

After unblinding, use this set only for replay or regression testing. Future performance claims require fresh cases.
