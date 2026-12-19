"""Offline checks for the published scores and training curves."""

import json
import math
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import aggregate, comparison_notes
from export import WINDOW, Record, curve, utc_date, verify_score


def evaluation_case(reverse: bool = False) -> list[Record]:
    rows = []
    for i, seed in enumerate(range(1000, 1005)):
        level = 4 - i if reverse else i
        rows.append(
            {
                "seed": seed,
                "returns": [level - 10, level + 10] * 128,
                "lengths": [500] * 256,
                "successes": [True] * (64 * level) + [False] * (256 - 64 * level),
            }
        )
    return rows


class StudyHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.history = {
            "reviewed_on": "2026-12-19",
            "reference": "Development",
            "included_changes": {"base": [], "base+patch": ["flag"]},
            "changes": [
                {"id": "flag", "tasks": ["wall", "hidden-wall"]},
                {"id": "gamma"},
            ],
        }
        self.end = date(2026, 12, 17)

    def test_patch_and_task_scope_determine_applicability(self) -> None:
        original = comparison_notes(self.history, "base", {"wall"}, self.end)
        patch = comparison_notes(self.history, "base+patch", {"wall"}, self.end)
        payload = comparison_notes(self.history, "base", {"payload"}, self.end)
        self.assertEqual(original["changes"][0]["tasks"], ["wall"])
        self.assertEqual([item["id"] for item in original["changes"]], ["flag", "gamma"])
        self.assertEqual([item["id"] for item in patch["changes"]], ["gamma"])
        self.assertEqual(patch["changes"], payload["changes"])

    def test_new_change_applies_to_previous_snapshots(self) -> None:
        self.history["changes"].append({"id": "new-rule"})
        for revision in self.history["included_changes"]:
            notes = comparison_notes(self.history, revision, {"wall"}, self.end)
            self.assertEqual(notes["changes"][-1]["id"], "new-rule")

    def test_unreviewed_snapshot_or_outdated_review_cannot_claim_compatibility(self) -> None:
        with self.assertRaisesRegex(ValueError, "Review changes"):
            comparison_notes(self.history, "base+unknown", {"wall"}, self.end)
        with self.assertRaisesRegex(ValueError, "predates"):
            comparison_notes(self.history, "base", {"wall"}, date(2026, 12, 20))

    def test_training_dates_use_utc(self) -> None:
        self.assertEqual(utc_date("2026-12-17T00:02:12+01:00"), "2026-12-16")
        with self.assertRaisesRegex(ValueError, "timezone"):
            utc_date("2026-12-17T00:02:12")


class EvaluationTests(unittest.TestCase):
    def test_population_sd_uses_seed_means(self) -> None:
        score = aggregate([evaluation_case()], 500)
        self.assertEqual(score["episodes"], 1280)
        self.assertEqual(score["mean_return"], 2)
        self.assertAlmostEqual(score["return_sd_eval_seeds"], math.sqrt(2))
        self.assertEqual(score["success_rate"], 0.5)
        self.assertAlmostEqual(score["success_sd_eval_seeds"], math.sqrt(2) / 4)

    def test_opposite_cases_cancel_within_each_seed(self) -> None:
        score = aggregate([evaluation_case(), evaluation_case(reverse=True)], 500)
        self.assertEqual(score["episodes"], 2560)
        self.assertEqual(score["mean_return"], 2)
        self.assertEqual(score["success_rate"], 0.5)
        self.assertEqual(score["return_sd_eval_seeds"], 0)
        self.assertEqual(score["success_sd_eval_seeds"], 0)

    def test_each_case_needs_every_seed_once(self) -> None:
        rows = evaluation_case()
        for invalid in (rows[:-1], rows[:-1] + [rows[0]]):
            with self.subTest(seeds=[r["seed"] for r in invalid]), self.assertRaises(ValueError):
                aggregate([rows, invalid], 500)

    def test_export_rejects_stale_completion_summary(self) -> None:
        rows = evaluation_case()
        summary = {"num_episodes": 1280, "mean_return": 2, "success_rate": 0.5}
        verify_score(summary, rows)
        rows[0]["successes"][0] = True
        with self.assertRaises(ValueError):
            verify_score(summary, rows)


class TrainingCurveTests(unittest.TestCase):
    def test_weight_metrics_independently_and_keep_empty_windows(self) -> None:
        rows = [
            {
                "timesteps": 100,
                "metrics": {
                    "ep_rew": {"mean": 0, "n": 9},
                    "ep_success_rate": {"mean": 0, "n": 1},
                },
            },
            {
                "timesteps": WINDOW,
                "metrics": {
                    "ep_rew": {"mean": 4, "n": 3},
                    "ep_success_rate": {"mean": 100, "n": 3},
                },
            },
            {
                "timesteps": WINDOW * 2 + 1,
                "metrics": {
                    "ep_rew": {"mean": 5, "n": 1},
                    "ep_success_rate": {"mean": 0, "n": 1},
                },
            },
        ]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "episode-windows.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            self.assertEqual(curve(path, WINDOW * 3), [[1, 75], None, [5, 0]])
            self.assertEqual(curve(path, WINDOW * 2), [[1, 75], None])
