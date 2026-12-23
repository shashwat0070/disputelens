import unittest
from disputelens.engine import case_events
from disputelens.export import build, make_graph


class ReplayTests(unittest.TestCase):
    def test_no_approval_branch_for_ambiguous_case(self):
        self.assertEqual(set(make_graph(case_events()["1044"])["states"]), {"review", "refer"})

    def test_recovery_and_late_evidence(self):
        states = make_graph(case_events()["1043"])["states"]
        self.assertEqual(states["crash"]["writes"], 1)
        self.assertEqual(states["recovered"]["writes"], 1)
        self.assertEqual(states["late"]["writes"], 0)
        self.assertEqual(states["late"]["amendment"]["decision"], "escalate")

    def test_embedded_data(self):
        html = build()
        self.assertNotIn("/*DATA*/", html)
        self.assertNotIn("foreign_record", html)
        self.assertIn("sub_1042", html)
