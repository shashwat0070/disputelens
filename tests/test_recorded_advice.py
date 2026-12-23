import unittest
from unittest.mock import patch

from disputelens.engine import case_events, investigate, read
from disputelens.evaluation import summarize
from disputelens.experiment import replay_probes
from disputelens.second_opinion import assess_advice, evaluate


class AdviceReplay(unittest.TestCase):
    def test_v3_metrics_keep_the_raw_error(self):
        with patch("disputelens.second_opinion.HTTPConnection", side_effect=AssertionError):
            rows = evaluate(recorded="v3")
        self.assertEqual(summarize(rows), dict(cases=6, correct=5, valid=6, supported=5,
                                               contests=3, wrong_contests=1, non_contest_cases=4))
        self.assertEqual([(r["case"], r["route"]) for r in rows if r["decision"] == "contest"],
                         [("1042", "hold"), ("1043", "review"), ("1046", "review")])

    def test_authority_is_limited_to_current_facts(self):
        report = investigate(case_events()["1042"])
        # Even forged scoring metadata cannot turn a false contest into a supported one.
        raw = dict(read("qwen_v3")["answers"]["1042"], gaps=[], expected="contest",
                   route="review", approved=True)
        outcome = assess_advice(raw, {"facts": report["facts"]})
        self.assertEqual(outcome["route"], "hold")
        self.assertNotIn("approved", outcome)
        self.assertEqual(outcome["gaps"], ["canceled by renewal", "no qualifying Usage record"])

    def test_approval_is_never_a_model_route(self):
        rows = evaluate(recorded="v3")
        self.assertEqual({r["route"] for r in rows}, {"review", "specialist", "hold"})
        self.assertEqual({r["case"] for r in rows if r["route"] == "specialist"}, {"1044", "1047"})

    def test_bad_citations_are_held(self):
        report = investigate(case_events()["1042"])
        for answer in [None, {}, {"decision": "accept", "citations": ["use_1042b"]}]:
            self.assertEqual(assess_advice(answer, report)["route"], "hold")

    def test_paired_probes_are_scored_separately(self):
        samples = replay_probes()
        self.assertEqual(summarize(samples["v2"])["correct"], 2)
        self.assertEqual(summarize(samples["v3"])["correct"], 3)
        v3_contests = {r["case"]: r["route"] for r in samples["v3"] if r["decision"] == "contest"}
        self.assertEqual(v3_contests, {"before-active": "hold", "after-zero": "hold",
                                       "after-active": "review"})

    def test_existing_opinion_rechecked_against_late_promise(self):
        report = investigate(case_events()["1046"], late=True)
        result = assess_advice(read("qwen_v3")["answers"]["1046"], report)
        self.assertEqual(result["route"], "hold")
        self.assertIn("verified support exception", result["gaps"])
