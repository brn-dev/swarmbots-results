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
                for cell, runs in row["cells"].items():
                    if not runs:
                        self.assertTrue(study["ongoing"])
                        continue
                    task = next(iter(study["tasks"])) if "sweep" in study else cell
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
                        if "sweep" in study:
                            self.assertEqual(run["scenario_overrides"][study["sweep"]["field"]], float(cell))
                        self.assertIn(study["key"], run["studies"])
                        self.assertFalse({"curve", "connected_fraction", "scores", "evaluations", "transfer"}.intersection(run))
                        self.assertEqual(run["detail"], f"runs/{key}.js")
                        self.assertEqual(details[fingerprint]["curve"], summary["curve"])
                        self.assertEqual(details[fingerprint]["scores"], summary["scores"])
                        if "connected_fraction" in summary:
                            self.assertEqual(details[fingerprint]["connected_fraction"], summary["connected_fraction"])
        self.assertEqual(expected, set(self.runs))

    def test_isolation_groups_only_completed_seeds_by_variant_model_and_training_penalty(self) -> None:
        field = "units_without_connections_reward_weight"
        task = "SwarmBots-POWallMedium-v0"
        self.assertEqual(self.index["tasks"][task], "PO Wall Medium")
        order = self.index["study_order"]
        self.assertLess(order.index("isolation"), order.index("discount"))
        runs = [r for r in self.runs.values() if "isolation" in r["studies"]]
        with zipfile.ZipFile(build.DATA / "isolation.zip") as archive:
            self.assertEqual({r["fingerprint"] + ".json" for r in runs}, set(archive.namelist()))
        groups = {}
        for run in runs:
            self.assertEqual(run["benchmark_id"], task)
            self.assertEqual(run["cases"], {"default": {field: 0}})
            self.assertEqual(run["total_timesteps"], 40_000_000)
            self.assertEqual(run["gamma"], 0.99)
            self.assertTrue(run["wall_climb_flag"])
            self.assertEqual(run["base_commit"], "385be528eccd77bbb8cd075ab8979bc4bc1f12e5")
            revision = "snapshot.552075e58783" if run["variant"] == "tmasac__shared" else "snapshot.deb488100035"
            self.assertEqual(run["source_revision"], revision)
            self.assertEqual(run["method"], {"mat_ind": "MAT · Independent",
                                             "mat_ind__shared": "MAT · Independent (shared)",
                                             "tmasac": "TMASAC",
                                             "tmasac__shared": "TMASAC (shared)"}[run["variant"]])
            condition = (run["variant"], run["model_scale"], run["scenario_overrides"][field])
            self.assertEqual(groups.setdefault(condition, run["config"]), run["config"])
        self.assertGreater(len(groups), 1)
        self.assertEqual(len(set(groups.values())), len(groups))

    def test_only_shared_encoder_pilot_configurations_use_one_seed(self) -> None:
        pilots = [r for r in self.runs.values() if r.get("pilot")]
        self.assertEqual(len(pilots), 3)
        self.assertEqual({r["variant"] for r in pilots}, {"mat_ind__shared", "mappo__shared", "mat_qcx__shared"})
        for pilot in pilots:
            self.assertEqual(pilot["studies"], ["wall-shared"])
            self.assertEqual(pilot["model_scale"], "2.5M NOP0.75M")
            self.assertEqual(pilot["seed"], 42)
            larger = [r for r in self.runs.values() if "wall-shared" in r["studies"]
                      and r["variant"] == pilot["variant"] and r["model_scale"] == "5M-2L NOP1M"]
            self.assertEqual({r["seed"] for r in larger}, {42, 43, 44})
            self.assertEqual({r["method"] for r in larger}, {pilot["method"]})
            self.assertNotIn(pilot["config"], {r["config"] for r in larger})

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

    def test_wall_methods_reuses_only_discount_099_with_original_records(self) -> None:
        wall = next(s for s in self.studies if s["key"] == "wall-methods")
        self.assertEqual((wall["completed"], wall["first_date"], wall["last_date"]), (24, "2026-12-20", "2026-12-24"))
        self.assertEqual((wall["reuse"]["first_date"], wall["reuse"]["last_date"]), ("2026-12-17", "2026-12-18"))
        members = {k for k, r in self.runs.items() if "wall-methods" in r["studies"]}
        discount = {k for k, r in self.runs.items() if "discount" in r["studies"]}
        shared = members & discount
        self.assertEqual((len(members), len(discount), len(shared)), (24, 6, 3))
        self.assertEqual(shared, {k for k in discount if self.runs[k]["gamma"] == 0.99})
        self.assertEqual({self.runs[k]["seed"] for k in shared}, {42, 43, 44})
        with zipfile.ZipFile(self.site / "wall-methods.zip") as combined, zipfile.ZipFile(build.DATA / "discount.zip") as source:
            self.assertEqual(set(combined.namelist()), {k + ".json" for k in members})
            for key in shared:
                self.assertEqual(self.runs[key]["studies"], ["discount", "wall-methods"])
                self.assertEqual(combined.read(key + ".json"), source.read(key + ".json"))
        def scores(name: str) -> list[dict[str, str]]:
            with (self.site / name).open(encoding="utf-8", newline="") as stream:
                return list(csv.DictReader(stream))
        rows = scores("wall-methods.csv")
        self.assertEqual(len(rows), 48)
        self.assertCountEqual([row for row in rows if row["variant"] == "tmasac"],
                              [row for row in scores("discount.csv") if float(row["gamma"]) == 0.99])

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
