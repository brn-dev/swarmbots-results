"""Verify that planned jobs are distinct from measured results."""

import csv
import json
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build
from catalogue import Catalogue
from export import ISOLATION_WEIGHT, Record


class CoverageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.row = ("mat_ind", "2.5M", 0.99)
        self.config = dict(seeds=[42, 43, 44], tasks={"wall": []}, rows=[["Separate", *self.row]])

    def groups(self, *seeds: int) -> dict[tuple, list[Record]]:
        return {(self.row, "wall"): [{"seed": s} for s in seeds]}

    def test_partial_is_opt_in_and_counts_only_actual_seeds(self) -> None:
        with self.assertRaisesRegex(ValueError, "Wrong seeds"):
            build.training_matrix(self.config, self.groups(42, 44))
        self.config.update(ongoing=True, tasks={"wall": [], "opening": []})
        progress = build.training_matrix(self.config, self.groups(44, 42))
        self.assertTrue(progress["ongoing"])
        self.assertEqual((progress["completed"], progress["planned"]), (2, 6))
        self.assertEqual(progress["rows"][0]["cells"], {"wall": [{"seed": 42}, {"seed": 44}], "opening": []})

    def test_a_full_archive_ends_ongoing_status(self) -> None:
        study = build.training_matrix(dict(self.config, ongoing=True), self.groups(42, 43, 44))
        self.assertFalse(study["ongoing"])
        self.assertEqual(study["completed"], study["planned"])

    def test_pilot_seed_budget_applies_only_to_the_designated_size(self) -> None:
        main = ("mat_ind", "5M", 0.99)
        config = dict(self.config, rows=[["Main", *main], *self.config["rows"]],
                      pilot={"model": "2.5M", "seeds": [42]})
        groups = {**self.groups(42), (main, "wall"): [{"seed": s} for s in (42, 43, 44)]}
        study = build.training_matrix(config, groups.copy())
        self.assertEqual((study["completed"], study["planned"]), (4, 4))
        with self.assertRaisesRegex(ValueError, "Wrong seeds for Main"):
            build.training_matrix(config, {**groups, (main, "wall"): [{"seed": 42}]})
        with self.assertRaisesRegex(ValueError, "Wrong seeds for Separate"):
            build.training_matrix(config, {**groups, **self.groups(43)})

    def test_bad_seeds_and_unplanned_conditions_still_fail(self) -> None:
        config = dict(self.config, ongoing=True)
        for seeds in [(42, 42), (44, 45), ()]:
            with self.subTest(seeds=seeds), self.assertRaises(ValueError):
                build.training_matrix(config, self.groups(*seeds))
        with self.assertRaisesRegex(ValueError, "Unlisted"):
            build.training_matrix(config, {**self.groups(42), (self.row, "other"): [{"seed": 42}]})

    def test_ongoing_feed_has_a_progress_date_instead_of_an_end_date(self) -> None:
        study = dict(key="sample", name="Sample", description="Test", last_date="2026-12-28",
                     completed=2, planned=3, ongoing=True)
        event = dict(kind="study", date="2026-12-26", study="sample")
        entry = build.timeline_feed("2026-12-28", [event], [study])["events"][0]
        self.assertNotIn("end_date", entry)
        self.assertEqual((entry["updated_on"], entry["completed"], entry["planned"]), ("2026-12-28", 2, 3))


class IsolationPublicationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = next(s for s in json.loads((build.DATA / "studies.json").read_text(encoding="utf-8"))
                           if s["key"] == "isolation")
        self.history = json.loads((build.DATA / "changes.json").read_text(encoding="utf-8"))

    def test_each_published_policy_has_two_unpenalised_scores(self) -> None:
        with TemporaryDirectory() as output, patch.object(build, "SITE", Path(output)):
            study = build.read_study(self.config, self.history, False, Catalogue())
            with (Path(output) / "isolation.csv").open(encoding="utf-8", newline="") as stream:
                scores = list(csv.DictReader(stream))
        self.assertEqual(study["planned"], 72)
        self.assertEqual(study["seeds"], [42, 43, 44])
        self.assertCountEqual(
            [(row["variant"], row["model"], row["gamma"]) for row in study["rows"]],
            [(variant, model, 0.99) for variant in ("mat_ind__shared", "mat_ind", "tmasac")
             for model in ("2.5M NOP0.75M", "5M-2L NOP1M")],
        )
        for row in study["rows"]:
            self.assertEqual(list(row["cells"]), ["0", "-0.0015", "-0.003", "-0.005"])
        self.assertEqual(study["completed"] * 2, len(scores))
        self.assertEqual(study["ongoing"], study["completed"] < study["planned"])
        with zipfile.ZipFile(build.DATA / "isolation.zip") as archive:
            self.assertEqual(len(archive.namelist()), study["completed"])
            for name in archive.namelist():
                run = json.loads(archive.read(name))
                rows = [r for r in scores if r["fingerprint"] == run["fingerprint"]]
                self.assertEqual({r["action_mode"] for r in rows}, {"deterministic", "stochastic"})
                self.assertEqual(len(run["connected_fraction"]), len(run["curve"]))
                for r in rows:
                    self.assertEqual(float(r["training_" + ISOLATION_WEIGHT]), run["scenario_overrides"][ISOLATION_WEIGHT])
                    self.assertEqual(float(r["evaluation_" + ISOLATION_WEIGHT]), 0)
                    self.assertEqual(int(r["episodes"]), 1280)

    def test_undeclared_weights_or_penalised_evaluation_fail(self) -> None:
        with TemporaryDirectory() as output, patch.object(build, "SITE", Path(output)):
            for change in ({"values": [0]}, {"evaluation": -0.003}):
                config = dict(self.config, sweep={**self.config["sweep"], **change})
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "condition|override"):
                    build.read_study(config, self.history, False, Catalogue())
            self.assertFalse((build.SITE / "isolation.zip").exists())
