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
        self.assertEqual(study["planned"], 96)
        self.assertEqual(study["seeds"], [42, 43, 44])
        self.assertEqual(study["variant_revisions"], {
            "mat_ind": "snapshot.deb488100035", "mat_ind__shared": "snapshot.deb488100035",
            "tmasac": "snapshot.deb488100035", "tmasac__shared": "snapshot.552075e58783",
        })
        self.assertEqual(study["source_hashes"], {r["source_revision"]: r["source_sha256"] for r in scores})
        self.assertCountEqual(
            [(row["variant"], row["model"], row["gamma"]) for row in study["rows"]],
            [(variant, model, 0.99) for variant in study["variant_revisions"]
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

    def example_batches(self) -> tuple[Record, Record]:
        self.config["ongoing"] = True
        with zipfile.ZipFile(build.DATA / "isolation.zip") as archive:
            runs = (json.loads(archive.read(name)) for name in archive.namelist())
            original = next(run for run in runs if run["variant"] == "tmasac")
        # A future shared run can sort before every run from the original batch.
        shared = dict(original, variant="tmasac__shared", fingerprint="0" * 64,
                      source_revision="snapshot.552075e58783", source_sha256="552075e58783" + "a" * 52)
        return original, shared

    def publish_examples(self, *runs: Record) -> tuple[Record, list[Record], list[Record]]:
        with TemporaryDirectory() as output:
            data, site = Path(output), Path(output) / "site"
            site.mkdir()
            key = self.config["key"]
            with zipfile.ZipFile(data / f"{key}.zip", "w") as archive:
                for run in runs:
                    archive.writestr(run["fingerprint"] + ".json", json.dumps(run))
            catalogue = Catalogue()
            with patch.object(build, "DATA", data), patch.object(build, "SITE", site):
                study = build.read_study(self.config, self.history, True, catalogue)
            catalogue.write(site, [study], self.history)
            index = json.loads((site / "catalogue.json").read_text(encoding="utf-8"))
            with (site / f"{key}.csv").open(encoding="utf-8", newline="") as stream:
                return study, list(csv.DictReader(stream)), index["runs"]

    def test_shared_results_keep_both_sources_and_the_original_reference(self) -> None:
        original, shared = self.example_batches()
        study, scores, indexed = self.publish_examples(original, shared)
        self.assertEqual((study["completed"], study["planned"]), (2, 96))
        self.assertCountEqual([row["method"] for row in indexed], ["TMASAC", "TMASAC (shared)"])
        self.assertEqual(len({row["config"] for row in indexed}), 2)
        self.assertEqual({row["base_commit"] for row in indexed}, {study["base_commit"]})
        self.assertEqual({row["variant"]: row.get("learner_commit") for row in indexed}, {
            "tmasac": None, "tmasac__shared": "77c5478cb3093a609fd5a3c269153064785875dd",
        })
        self.assertTrue(all(row["wall_climb_flag"] for row in indexed))
        self.assertEqual(study["source_revision"], original["source_revision"])
        self.assertEqual(study["source_sha256"], original["source_sha256"])
        self.assertEqual(study["source_hashes"], {r["source_revision"]: r["source_sha256"] for r in (original, shared)})
        for run in (original, shared):
            sources = [(r["source_revision"], r["source_sha256"]) for r in scores if r["variant"] == run["variant"]]
            self.assertEqual(sources, [(run["source_revision"], run["source_sha256"])] * 2)
        self.config["ongoing"] = False
        with self.assertRaisesRegex(ValueError, "Wrong seeds"):
            self.publish_examples(original, shared)

    def test_pending_variants_need_complete_and_compatible_source_reviews(self) -> None:
        original, shared = self.example_batches()
        revision = shared["source_revision"]
        del self.history["included_changes"][revision]
        with self.assertRaisesRegex(ValueError, "Review changes"):
            self.publish_examples(original)
        self.history["included_changes"][revision] = []
        with self.assertRaisesRegex(ValueError, "comparison notes"):
            self.publish_examples(original)
        del self.config["variant_revisions"][shared["variant"]]
        with self.assertRaisesRegex(ValueError, "each isolation variant"):
            self.publish_examples(original)

    def test_learner_link_requires_a_declared_variant_and_commit(self) -> None:
        original, _ = self.example_batches()
        for variant, commit in [("unknown", "a" * 40), ("tmasac__shared", "main")]:
            self.config["learner_commits"] = {variant: commit}
            with self.subTest(variant=variant), self.assertRaisesRegex(ValueError, "learner"):
                self.publish_examples(original)

    def test_source_exceptions_do_not_extend_to_other_variants_or_settings(self) -> None:
        original, shared = self.example_batches()
        for change, error in [
            (dict(source_revision=original["source_revision"], source_sha256=original["source_sha256"]),
             "Unexpected source revision"),
            (dict(source_sha256=original["source_sha256"]), "hash does not match"),
            (dict(num_envs=original["num_envs"] + 1), "mixes num_envs"),
            (dict(episode_length=original["episode_length"] + 1), "Mismatched task settings"),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                self.publish_examples(original, dict(shared, **change))
        conflict = dict(shared, fingerprint="1" * 64, source_sha256=shared["source_sha256"][:-1] + "b")
        with self.assertRaisesRegex(ValueError, "mixes source_sha256"):
            self.publish_examples(original, shared, conflict)
        with self.assertRaisesRegex(ValueError, "Missing original"):
            self.publish_examples(shared)

    def test_other_studies_still_require_a_single_source(self) -> None:
        original, shared = self.example_batches()
        self.config["key"] = "other"
        with self.assertRaisesRegex(ValueError, "only supported for the isolation study"):
            self.publish_examples(original, shared)
        del self.config["variant_revisions"]
        del self.config["learner_commits"]
        with self.assertRaisesRegex(ValueError, "Study mixes source"):
            self.publish_examples(original, shared)
