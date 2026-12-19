"""Offline tests for fixed-size, paired policy transfer results."""

import csv
import hashlib
import json
import math
import statistics
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transfer as study


def sha(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def fixture(root: Path) -> None:
    """Three distinct policies and deliberately different paired outcomes with the same lane count."""
    cells = root / "cells"
    cells.mkdir()
    checkpoints, runs, aggregates = {}, [], []
    with zipfile.ZipFile(root / "mini.zip", "w") as archive:
        for task, benchmark in study.TASKS.items():
            for seed in range(42, 45):
                job = study.job(task, seed)
                checkpoints[job] = sha(job)
                run = dict(**study.TRAINING, seed=seed, benchmark_id=benchmark, checkpoint_sha256=sha(job),
                           fingerprint=sha(job + "training"), completion_date_utc="2026-12-01",
                           maturity="beta", runtime={"python": "3.13"}, use_nop=True, episode_length=500,
                           scenario_overrides={}, protocol="0.1")
                archive.writestr(run["fingerprint"] + ".json", json.dumps(run))

    for task, benchmark in study.TASKS.items():
        wall = task == "po-wall-medium"
        timestamp = "2026-12-19T01:00:00+00:00" if wall else "2026-12-19T23:00:00-03:00"
        for units in range(2, 11):
            pool = study.population(units)
            scenario = dict(seed=2_000_000, continuous_connector_actions=True, compile_reward_kernel=False,
                            swarm=dict(unit_start_locations=pool, config=dict(num_units=units)))
            scenario.update({"wall_height": 0.3} if wall else {"scenario_type": "find_opening", "opening_width": 1.0})
            for mode in ("deterministic", "stochastic"):
                rates, means = [], []
                for seed, (both, d, s, neither) in enumerate(
                    [(64, 64, 128, 256), (128, 128, 128, 128), (224, 160, 64, 64)], 42
                ):
                    job = study.job(task, seed)
                    det = mode == "deterministic"
                    wins = [True] * both + [det] * d + [not det] * s + [False] * neither
                    avg = seed - 43.0 + (0 if det else 0.25)
                    meta = dict(
                        policy=dict(variant="tmasac__slstm", model_scale="5M-2L NOP1M", training_seed=seed,
                                    training_steps=100_000_768, action_sampling_seed=2_000_000,
                                    checkpoint_sha256=checkpoints[job], normalization_sha256=sha(job + "norm"),
                                    checkpoint="/home/private-path/model.pt"),
                        runtime={"python": "3.13", "host": "private-path"}, benchmark_maturity="beta",
                        source_revision=study.TRAINING["source_revision"], num_envs=512, episode_limit=500,
                        environment_overrides={"compile_tensor_operations": False},
                        scenario_overrides={"compile_reward_kernel": False, "unit_start_locations": pool},
                        resolved_settings=dict(episode_length=500, compile_tensor_operations=False, scenario=scenario,
                                               swarm_pool={"pool_size": 50, "active_pool_size": 50}),
                        canonical_scenario=False, canonical_evaluation=False, action_mode=mode,
                    )
                    initial = sha(f"{task}-{units}")
                    rate = sum(wins) / 512
                    raw = dict(protocol_version="0.1", benchmark_id=benchmark, units=units, seed=2_000_000, num_episodes=512,
                               metadata=meta, evaluated_utc=timestamp, initial_obs_sha256=initial,
                               episode_successes=wins, success_rate=rate, episode_returns=[avg] * 512, mean_return=avg,
                               return_std=0.0, episode_lengths=[300, 500] * 256, mean_episode_length=400.0)
                    path = cells / f"{job}--n{units}--{mode}.json"
                    path.write_text(json.dumps(raw), encoding="utf-8")
                    runs.append(dict(task=task, units=units, mode=mode, training_seed=seed, successes=sum(wins),
                                     success_rate=rate, mean_return=avg, mean_length=400.0, initial_obs_sha256=initial))
                    rates.append(rate)
                    means.append(avg)
                aggregates.append(dict(task=task, units=units, mode=mode, episodes=1536,
                                       mean_success_rate=statistics.fmean(rates), sd_success_rate=statistics.pstdev(rates),
                                       mean_return=statistics.fmean(means), success_rates_by_training_seed=rates))
    protocol = dict(**study.PROTOCOL, checkpoints=checkpoints, source_commit=study.TRAINING["source_revision"],
                    source_sha256=study.TRAINING["source_sha256"], training_seeds=[42, 43, 44],
                    training_steps=100_000_768, variant="tmasac__slstm", model_scale="5M-2L NOP1M",
                    sizes=list(range(2, 11)), modes=["deterministic", "stochastic"], episodes_per_checkpoint_per_size_per_mode=512)
    report = dict(protocol=protocol, runs=runs, aggregate=aggregates, cells_completed=108, total_cells=108)
    (root / "summary.json").write_text(json.dumps(report), encoding="utf-8")


class TransferTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.site = self.root / "site"
        self.site.mkdir()
        fixture(self.root)
        self.cell = self.root / "cells" / "po-wall-medium--tmasac__slstm--seed42--n2--deterministic.json"

    def test_roundtrip_paired_scores_provenance_and_dates(self) -> None:
        study.export_transfer(self.root, self.root)
        path = self.root / "transfer.zip"
        original = path.read_bytes()
        study.export_transfer(self.root, self.root)
        self.assertEqual(original, path.read_bytes())
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(len(archive.namelist()), 108)
            self.assertNotIn(b"private-path", b"".join(archive.read(k) for k in archive.namelist()))
        summary = study.read_transfer(self.root, self.site, True)
        self.assertEqual((summary["first_date"], summary["last_date"]), ("2026-12-19", "2026-12-20"))
        wall = summary["transfer"]["SwarmBots-POWallMedium-v0"]
        self.assertEqual(wall["last_date"], "2026-12-19")
        self.assertEqual(summary["transfer"]["SwarmBots-FindOpening-v0"]["first_date"], "2026-12-20")
        self.assertEqual([p["units"] for p in wall["points"]], list(range(2, 11)))
        point = wall["points"][0]
        self.assertEqual([r["seed"] for r in point["runs"]], [42, 43, 44])
        self.assertEqual(point["paired"], dict(both=416, deterministic_only=352, stochastic_only=320, neither=448))
        self.assertEqual(point["runs"][0]["paired"], dict(both=64, deterministic_only=64, stochastic_only=128, neither=256))
        self.assertEqual(point["deterministic"]["success_rate"], 0.5)
        self.assertAlmostEqual(point["deterministic"]["success_sd"], math.sqrt(1 / 24))
        self.assertEqual(point["stochastic"]["mean_return"], 0.25)
        self.assertAlmostEqual(point["stochastic"]["return_sd"], math.sqrt(2 / 3))
        self.assertEqual((self.site / path.name).read_bytes(), original)
        with (self.site / "transfer.csv").open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 54)
        self.assertEqual(rows[0]["deterministic_only"], "64")
        self.assertEqual(rows[0]["checkpoint_sha256"], sha("po-wall-medium--tmasac__slstm--seed42"))
        self.assertEqual(study.read_transfer(self.root, self.site, False), summary)
        (self.root / "transfer.csv").write_text("stale", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Stale"):
            study.read_transfer(self.root, self.site, False)

    def test_reject_incomplete_or_unpaired_raw_input_before_replacing_archive(self) -> None:
        path = self.root / "transfer.zip"
        path.write_bytes(b"prior result")
        original = self.cell.read_bytes()
        for keys, value in [
            (("episode_successes", 0), 1), (("episode_lengths", 0), True), (("episode_returns", 0), math.inf),
            (("mean_return",), 0.123), (("episode_lengths",), [1] * 511),
            (("metadata", "action_mode"), "stochastic"), (("metadata", "policy", "checkpoint_sha256"), sha("wrong")),
            (("metadata", "policy", "normalization_sha256"), sha("wrong")), (("initial_obs_sha256",), sha("wrong")),
            (("metadata", "resolved_settings", "scenario", "wall_height"), 0.4),
            (("metadata", "resolved_settings", "scenario", "wall_distance"), 2.0),
            (("metadata", "scenario_overrides", "unit_start_locations", "pool_seeds", 0), 42_000),
            (("evaluated_utc",), "2026-12-19T10:00:00"),
        ]:
            with self.subTest(keys=keys):
                row = target = json.loads(original)
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.cell.write_text(json.dumps(row), encoding="utf-8")
                with self.assertRaises(ValueError):
                    study.export_transfer(self.root, self.root)
        self.cell.write_bytes(b'{"metadata": {"secret": true},' + original[1:])
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            study.export_transfer(self.root, self.root)
        self.cell.unlink()
        with self.assertRaisesRegex(ValueError, "cell set"):
            study.export_transfer(self.root, self.root)
        self.assertEqual(path.read_bytes(), b"prior result")

    def test_recheck_public_archive_and_summary(self) -> None:
        study.export_transfer(self.root, self.root)
        path = self.root / "transfer.zip"
        with zipfile.ZipFile(path) as archive:
            files = {k: archive.read(k) for k in archive.namelist()}
        row = json.loads(files[self.cell.name])
        for update in ({"checkpoint_sha256": sha("other")}, {"path": "private"}, {"successes": [False] * 512}):
            with self.subTest(fields=update.keys()):
                files[self.cell.name] = json.dumps(row | update).encode()
                with zipfile.ZipFile(path, "w") as archive:
                    for name, payload in files.items():
                        archive.writestr(name, payload)
                with self.assertRaises(ValueError):
                    study.read_transfer(self.root, self.site, True)
        report = self.root / "summary.json"
        data = json.loads(report.read_bytes())
        data["aggregate"][0]["mean_return"] += 1
        report.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "mean_return"):
            study.export_transfer(self.root, self.root)
