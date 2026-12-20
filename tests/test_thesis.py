"""Offline checks for the historical thesis tables and their downloadable CSV."""

import csv
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from thesis import read_curves, read_thesis, thesis_csv
from summarize_thesis import summarize

ROOT = Path(__file__).resolve().parents[1]


class ThesisTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.data = Path(scratch.name)
        self.site = self.data / "site"
        self.site.mkdir()
        self.source = self.data / "thesis-tables.json"
        self.source.write_bytes((ROOT / "data" / self.source.name).read_bytes())
        self.tables = json.loads(self.source.read_text(encoding="utf-8"))

    def test_published_scores_and_episode_populations(self) -> None:
        self.assertEqual(read_thesis(ROOT / "data", self.site, False), self.tables)
        with (self.site / "thesis.csv").open(encoding="utf-8") as file:
            records = list(csv.DictReader(file))
        self.assertEqual({r["table"] for r in records}, set(self.tables))
        rates = [r for r in records if r["metric"] == "success_percent"]
        recurrent = next(r for r in rates if r["method"] == "R-MAT-IND")
        self.assertEqual((recurrent["protocol"], recurrent["value"], recurrent["population_sd"]),
                         ("training_tail_ema", "0.003", "0.005"))
        sizes = [r for r in rates if r["table"] == "transfer"]
        self.assertEqual(sum(int(r["episodes"]) for r in sizes), 69120)
        self.assertTrue(all(r["protocol"] == "frozen_deterministic" for r in sizes))
        pooled = [r for r in rates if r["successes"]]
        self.assertEqual(sum(int(r["episodes"]) for r in pooled), 20480)
        hard = next(r for r in pooled if r["task"] == "PO-wall (hard)" and r["condition"] == "Enabled")
        self.assertEqual((hard["successes"], hard["value"], hard["population_sd"]), ("4210", "82.23", ""))
        changes = [r["value"] for r in records if r["metric"] == "relative_return_change_percent"]
        self.assertIn("894.7", changes)
        self.assertIn("-0.2", changes)

    def test_curves_cover_all_methods_and_match_published_endpoints(self) -> None:
        curves = read_curves(ROOT / "data", self.site, self.tables)
        with (self.site / "thesis-curves.csv").open(encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 1200)
        self.assertEqual(sum(r["transitions"] == "100000000" for r in rows), 12)
        self.assertEqual(sum(r["n"] for r in curves), 65)
        path = self.data / "thesis-curves.json"
        curves[0]["points"][-1][2] += 1
        path.write_text(json.dumps(curves), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Table 5.1"):
            read_curves(self.data, self.site, self.tables)
        path.write_text(json.dumps(curves[1:]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Missing thesis curves"):
            read_curves(self.data, self.site, self.tables)

    def test_summary_excludes_future_samples_and_uses_ten_finite_values_per_metric(self) -> None:
        log = self.data / "log.csv"
        log.write_text("timesteps;ep_rew_ema;ep_success_rate_ema\n" +
                       "".join(f"{i * 100000};{i};{i + 1}\n" for i in range(11)) +
                       "1000001;nan;41\n100000000;20;\n100000001;-200;55\n", encoding="utf-8")
        points = summarize(log)
        self.assertEqual(len(points), 100)
        self.assertEqual(points[0], [5.5, 6.5])
        self.assertEqual(points[1], [5.5, 10.4])
        self.assertEqual(points[-1], [7.4, 10.4])

    def test_stale_report_must_be_refreshed_explicitly(self) -> None:
        report = self.data / "thesis.csv"
        report.write_text("stale", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "refresh-csv"):
            read_thesis(self.data, self.site, False)
        self.assertFalse((self.site / report.name).exists())
        read_thesis(self.data, self.site, True)
        self.assertEqual(report.read_bytes(), (self.site / report.name).read_bytes())
        self.assertEqual(read_thesis(self.data, self.site, False), self.tables)

    def test_missing_and_duplicate_groups(self) -> None:
        with self.assertRaises(ValueError):
            thesis_csv({k: v for k, v in self.tables.items() if k != "extended_250m"})
        self.tables["transfer"][0] = self.tables["transfer"][1]
        with self.assertRaises(ValueError):
            thesis_csv(self.tables)

    def test_inconsistent_tables_fail_before_refresh(self) -> None:
        for table, field, value in [
            ("main_100m", "success_percent", [101, 2]), ("main_100m", "return", [float("nan"), 1]),
            ("main_100m", "n", 4), ("transfer", "success_percent", [99.84, -1]),
            ("transfer", "success_percent", [99.99, 1]), ("ablations", "standard_return", [1, 0]),
            ("ablations", "relative_change_percent", 0), ("disconnected_eval", "successes", 4959),
            ("disconnected_eval", "episodes", 5119), ("params_millions", "total", 3),
            ("parallel", "batch", "1024x8"), ("recurrence", "return", [1, 1]),
        ]:
            with self.subTest(table=table, field=field, value=value):
                tables = deepcopy(self.tables)
                tables[table][0][field] = value
                self.source.write_text(json.dumps(tables), encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_thesis(self.data, self.site, True)
                self.assertFalse((self.data / "thesis.csv").exists())
