"""Verify the comparison index and lazy data against the published archives."""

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
from export import MODES, Record


class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.site = Path(temp.name)
        data = build.DATA
        history = json.loads((data / "changes.json").read_text(encoding="utf-8"))
        configs = json.loads((data / "studies.json").read_text(encoding="utf-8"))
        catalogue = Catalogue()
        with patch.object(build, "SITE", cls.site):
            cls.studies = [build.read_study(c, history, False, catalogue) for c in configs]
            catalogue.write(cls.site, cls.studies, history)
        cls.index = json.loads((cls.site / "catalogue.json").read_text(encoding="utf-8"))
        cls.runs = {run["fingerprint"]: run for run in cls.index["runs"]}

    def detail(self, key: str) -> Record:
        script = (self.site / "runs" / f"{key}.js").read_text(encoding="utf-8").strip()
        return json.loads(script.removeprefix(f'window.receiveRunData("{key}",').removesuffix(");"))

    def test_metadata_only_with_stable_identity_and_exact_scores(self) -> None:
        offline = (self.site / "catalogue.js").read_text(encoding="utf-8").strip()
        self.assertEqual(self.index, json.loads(offline.removeprefix("window.runCatalogue = ").removesuffix(";")))
        self.assertEqual(len(self.runs), len(self.index["runs"]))
        expected = set()
        for study in self.studies:
            for row in study.get("rows", []):
                for task, runs in row["cells"].items():
                    keys = {self.runs[r["fingerprint"]]["config"] for r in runs}
                    self.assertEqual(len(keys), 1)
                    key = keys.pop()
                    details = self.detail(key)
                    for summary in runs:
                        fingerprint = summary["fingerprint"]
                        expected.add(fingerprint)
                        run = self.runs[fingerprint]
                        self.assertEqual((task, row["variant"], summary["seed"]),
                                         (run["benchmark_id"], run["variant"], run["seed"]))
                        self.assertIn(study["key"], run["studies"])
                        self.assertFalse({"curve", "scores", "evaluations", "transfer"}.intersection(run))
                        self.assertEqual(run["detail"], f"runs/{key}.js")
                        self.assertEqual(details[fingerprint]["curve"], summary["curve"])
                        self.assertEqual(details[fingerprint]["scores"], summary["scores"])
        self.assertEqual(expected, set(self.runs))

    def test_shared_checkpoint_keeps_both_studies_and_both_action_modes(self) -> None:
        members = {r["fingerprint"] for r in self.runs.values() if "transfer" in r["studies"]}
        with (build.DATA / "transfer.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(members, {r["fingerprint"] for r in rows})
        for row in rows:
            run = self.runs[row["fingerprint"]]
            self.assertEqual(run["studies"][0], "mini")
            self.assertEqual(run["checkpoint_sha256"], row["checkpoint_sha256"])
            self.assertIn(int(row["units"]), run["transfer_sizes"])
            scores = self.detail(run["config"])[row["fingerprint"]]["transfer"][row["units"]]
            for mode in MODES:
                self.assertEqual(scores[mode], [float(row[f"{mode}_mean_return"]), 100 * float(row[f"{mode}_success_rate"])])

    def test_same_variant_and_discount_keep_different_critic_inputs_separate(self) -> None:
        rows = [r for r in self.runs.values() if r["benchmark_id"] == "SwarmBots-POWallMedium-v0"
                and r["variant"] == "tmasac" and r["gamma"] == 0.995]
        old = next(r for r in rows if "mini" in r["studies"])
        new = next(r for r in rows if "discount" in r["studies"])
        self.assertFalse(old["wall_climb_flag"])
        self.assertTrue(new["wall_climb_flag"])
        self.assertNotEqual(old["config"], new["config"])
        self.assertEqual(old["method"], new["method"])

    def test_historical_references_are_aggregates_only(self) -> None:
        self.assertNotIn("thesis", self.index["studies"])
        groups = self.index["thesis"]
        refs = self.detail("thesis")
        self.assertEqual(len(groups), 12)
        for entry in groups:
            self.assertEqual(entry["detail"], "runs/thesis.js")
            self.assertNotIn("seed", entry)
            self.assertIn(entry["n"], (5, 10))
            self.assertEqual(len(refs[entry["benchmark_id"]][entry["method"]]), 100)

    def test_repeated_fingerprint_must_match_and_overrides_split_groups(self) -> None:
        with zipfile.ZipFile(build.DATA / "mini.zip") as archive:
            data = json.loads(archive.read(archive.namelist()[0]))
        catalogue = Catalogue()
        catalogue.add_run("original", data, {})
        catalogue.add_run("reuse", data, {})
        run = catalogue.runs[data["fingerprint"]]
        self.assertEqual(run["studies"], ["original", "reuse"])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            catalogue.add_run("conflict", dict(data, checkpoint_sha256="b" * 64), {})
        modified = dict(data, fingerprint="a" * 64, scenario_overrides={"isolation": -0.003})
        catalogue.add_run("adjusted", modified, {})
        self.assertNotEqual(catalogue.runs[modified["fingerprint"]]["config"], run["config"])
        self.assertNotIn("policy_num_params", run)
        measured = dict(data, fingerprint="b" * 64, policy_num_params=123456)
        catalogue.add_run("measured", measured, {})
        self.assertEqual(catalogue.runs[measured["fingerprint"]]["policy_num_params"], 123456)
