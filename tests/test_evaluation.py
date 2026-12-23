import unittest
from unittest.mock import patch

from disputelens.engine import case_events, investigate, sources
from disputelens.evaluation import evidence_gaps, summarize
from disputelens.second_opinion import evaluate, model_input, validate_output


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.events = case_events()

    def check(self, ref, decision, keys, **kwargs):
        report = investigate(self.events[ref], **kwargs)
        answer = validate_output({"decision": decision, "citations": keys}, report)
        return evidence_gaps(answer, report)

    def test_replay_is_offline_and_preserves_errors(self):
        with patch("disputelens.second_opinion.HTTPConnection", side_effect=AssertionError):
            rows = evaluate(baseline=True)
        self.assertEqual(summarize(rows), dict(cases=6, correct=2, valid=6, supported=0,
                                             contests=6, wrong_contests=4, non_contest_cases=4))
        self.assertEqual(rows[1]["gaps"], ["missing Usage citation"])
        self.assertIn("no unique invoice", rows[2]["gaps"])

    def test_valid_evidence_for_all_three_decisions(self):
        self.assertFalse(self.check("1042", "accept", ["POL-3", "in_1042", "sub_1042"]))
        self.assertFalse(self.check("1043", "contest", ["POL-3", "in_1043", "sub_1043", "use_1043"]))
        self.assertFalse(self.check("1044", "escalate", ["POL-3", "pi_1044"]))
        self.assertFalse(self.check("1047", "escalate", ["POL-3", "in_1047", "sub_1047"]))

    def test_citing_everything_does_not_fix_contradictory_evidence(self):
        report = investigate(self.events["1042"])
        keys = [r["key"] for r in report["facts"]]
        self.assertIn("canceled by renewal", self.check("1042", "contest", keys))
        self.assertIn("no qualifying Usage record", self.check("1042", "contest", keys))

    def test_verified_late_exception_blocks_contest(self):
        keys = ["POL-3", "in_1043", "sub_1043", "use_1043", "note_1043"]
        self.assertIn("verified support exception", self.check("1043", "contest", keys, late=True))

    def test_an_unrelated_zero_count_cannot_replace_positive_citation(self):
        db = sources()
        positive = next(r for r in db["usage"] if r["id"] == "use_1043")
        db["usage"].append(dict(positive, calls=0, id="use_zero"))
        gaps = self.check("1043", "contest", ["POL-3", "in_1043", "sub_1043", "use_zero"], db=db)
        self.assertEqual(gaps, ["missing Usage citation"])

    def test_malformed_response_stays_in_denominator(self):
        score = summarize(evaluate(predictor=lambda report: {"decision":"accept", "citations":["fake"]}))
        self.assertEqual((score["cases"], score["correct"], score["valid"], score["supported"]), (6,0,0,0))

    def test_no_gold_labels_sent_to_predictor(self):
        payload = model_input(investigate(self.events["1043"]))
        self.assertEqual(set(payload), {"records", "untrusted_email"})
        usage = next(item for item in payload["records"] if item["source"] == "Usage")
        self.assertEqual(usage["fields"]["calls"], 427)
        self.assertTrue(all("decision" not in f and "expected" not in f for f in payload["records"]))
