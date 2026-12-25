"""Check the scope and completeness of the fixed-rate PPO measurements."""

import csv
import statistics
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from ppo_kl import read_ppo_kl


class FirstStepKLTests(unittest.TestCase):
    def setUp(self) -> None:
        with (ROOT / "data/po-wall-medium-fixed-lr-kl.csv").open(encoding="utf-8", newline="") as stream:
            self.rows = list(csv.DictReader(stream))
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "probe.csv"

    def write_rows(self) -> None:
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.rows[0].keys())
            writer.writeheader()
            writer.writerows(self.rows)

    def test_seed_means_use_first_step_of_each_rollout_in_any_order(self) -> None:
        self.rows.reverse()
        self.write_rows()
        results = read_ppo_kl(self.path)
        self.assertEqual([r["label"] for r in results], ["MAPPO", "MAT-IND", "MAT-QCX"])
        for result, ratio in zip(results, (2.446, 2.083, 2.319)):
            self.assertAlmostEqual(
                statistics.mean(result["large"]) / statistics.mean(result["small"]), ratio, places=3
            )
        for seed, actual in zip(("42", "43", "44"), results[0]["small"], strict=True):
            samples = [
                float(row["approx_kl_vs_rollout_after_1_updates"])
                for row in self.rows
                if row["training_seed"] == seed
                and row["variant"] == "mappo__shared"
                and row["model_scale"] == "2.5M NOP0.75M"
            ]
            self.assertEqual(actual, statistics.mean(samples))

    def test_rollout_comparison_includes_exceptions_to_the_mean_trend(self) -> None:
        groups = {}
        for row in self.rows:
            key = row["variant"], row["training_seed"], row["rollout"]
            groups.setdefault(key, {})[row["model_scale"]] = float(row["approx_kl_vs_rollout_after_1_updates"])
        self.assertEqual(len(groups), 72)
        self.assertEqual(sum(pair["5M-2L NOP1M"] > pair["2.5M NOP0.75M"] for pair in groups.values()), 69)

    def test_duplicate_cannot_replace_missing_rollout(self) -> None:
        self.rows[0] = self.rows[1]
        self.write_rows()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            read_ppo_kl(self.path)

    def test_missing_rollout(self) -> None:
        self.rows.pop()
        self.write_rows()
        with self.assertRaisesRegex(ValueError, "Missing"):
            read_ppo_kl(self.path)

    def test_mixed_settings_and_inconsistent_measurements(self) -> None:
        for field, value in (("learning_rate", "1e-4"), ("mean_approx_kl", "0"), ("clip_fraction", "nan")):
            with self.subTest(field=field):
                original = self.rows[0][field]
                self.rows[0][field] = value
                self.write_rows()
                with self.assertRaises(ValueError):
                    read_ppo_kl(self.path)
                self.rows[0][field] = original
