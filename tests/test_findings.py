"""Check the evidence shown in the cross-study summary."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export import Record
from findings import OPENING, WALL, isolation_rows, order_findings, transfer_summary


class FindingsTests(unittest.TestCase):
    def test_newest_evidence_first_with_stable_ties(self) -> None:
        template = """<main>
        <!-- finding: early -->$latest Overview
        <!-- finding: early followup -->$latest Comparison
        <!-- finding: other -->$latest Transfer
        <!-- end findings --></main>"""
        studies = {
            "early": {"last_date": "2026-12-17"},
            "followup": {"last_date": "2027-01-02"},
            "other": {"last_date": "2027-01-02"},
        }
        page = order_findings(template, studies)
        self.assertIn('<time datetime="2027-01-02">2 Jan 2027</time> Comparison', page)
        self.assertLess(page.index("Comparison"), page.index("Transfer"))
        self.assertLess(page.index("Transfer"), page.index("Overview"))
        studies["other"]["last_date"] = "2027-01-03"
        updated = order_findings(template, studies)
        self.assertLess(updated.index("Transfer"), updated.index("Comparison"))

    def test_unrecognised_source_cannot_silently_backdate_a_finding(self) -> None:
        studies = {"early": {"last_date": "2026-12-17"}}
        with self.assertRaisesRegex(ValueError, "missing"):
            order_findings("<!-- finding: early missing -->$latest<!-- end findings -->", studies)

    def test_isolation_counts_missing_seeds_separately_from_failures(self) -> None:
        def row(model: str, values: list[int]) -> Record:
            runs = [{"scores": {"deterministic": {"default": [1.0, value]}}} for value in values]
            return dict(model=model, variant="mat_ind__shared", gamma=0.99, cells={"0": runs, "-0.003": []})

        study = {
            "rows": [row("5M-2L NOP1M", []), row("2.5M NOP0.75M", [0, 60])],
            "seeds": [42, 43, 44],
            "sweep": {"values": [0, -0.003]},
        }
        table = isolation_rows(study)
        self.assertIn(">30.00%", table)
        self.assertIn("2 of 3 seeds", table)
        self.assertIn("Pending", table)
        self.assertNotIn(">0.00%", table)
        self.assertNotIn("0.003", table)

    def test_isolation_separates_methods_and_hides_fully_pending_groups(self) -> None:
        rows = []
        for variant, value in (("mat_ind__shared", 34), ("mat_ind", 21), ("tmasac", None), ("tmasac__shared", None)):
            for model in ("2.5M NOP0.75M", "5M-2L NOP1M"):
                runs = [] if value is None else [{"scores": {"deterministic": {"default": [1.0, value]}}}]
                rows.append(dict(model=model, variant=variant, gamma=0.99, cells={"-0.003": runs}))
        study = {"rows": rows, "seeds": [42, 43, 44], "sweep": {"values": [-0.003]}}
        table = isolation_rows(study)
        self.assertEqual(table.count("<tbody>"), 2)
        self.assertIn("shared encoder", table)
        self.assertIn("separate encoders", table)
        self.assertEqual(table.count("34.00% <small>"), 2)
        self.assertEqual(table.count("21.00% <small>"), 2)
        self.assertNotIn("TMASAC", table)
        rows[-1]["cells"]["-0.003"].append({"scores": {"deterministic": {"default": [1.0, 0]}}})
        table = isolation_rows(study)
        self.assertIn("TMASAC · shared encoder", table)
        self.assertNotIn("TMASAC · separate encoders", table)
        self.assertEqual(table.count("Pending"), 1)
        self.assertIn(">0.00% <small>(1 of 3 seeds)", table)
        rows[-3]["cells"]["-0.003"].append({"scores": {"deterministic": {"default": [1.0, 94]}}})
        table = isolation_rows(study)
        self.assertIn("TMASAC · separate encoders", table)
        self.assertEqual(table.count("<tbody>"), 4)
        self.assertIn(">94.00% <small>(1 of 3 seeds)", table)

    def test_action_sampling_uses_net_paired_gains_and_all_trials(self) -> None:
        runs = [
            dict(deterministic={"success_rate": lost / 10}, stochastic={"success_rate": gained / 10},
                 paired={"deterministic_only": lost, "stochastic_only": gained})
            for lost, gained in ((1, 4), (5, 3), (2, 2))
        ]
        points = [{"units": n, "runs": runs} for n in (10, 5)]
        result = transfer_summary({"transfer": {WALL: {"points": points}, OPENING: {"points": points}},
                                   "episodes_per_seed": 10})
        self.assertEqual((result["gain"], result["largest_gain"], result["trials"]), (1, 3, "30"))
        self.assertIn(">30.00%", result["transfer_rows"])
        self.assertIn(">26.67%", result["transfer_rows"])
