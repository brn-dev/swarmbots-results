"""Verify that partial queues only publish fully evaluated checkpoints."""

import hashlib
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from export import ISOLATION_WEIGHT, MODES, SEEDS, WINDOW, Record, load, make_archive


def save(path: Path, data: Record) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def window(step: int, n: int, connected: int, length: int) -> str:
    metrics = {
        "ep_rew": {"mean": 1, "n": n},
        "ep_success_rate": {"mean": 50, "n": n},
        "ep_task_connected_steps": {"mean": connected, "n": n},
        "ep_len": {"mean": length, "n": n},
    }
    return json.dumps(dict(timestamp="2026-12-27T13:00:00Z", timesteps=step, metrics=metrics))


class OngoingExportTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        self.job = path = root / "jobs" / "finished"
        path.mkdir(parents=True)
        (root / "source").mkdir()
        (root / "source" / "pyproject.toml").write_text('[project]\nversion = "0.1.0a5"\n', encoding="utf-8")
        checkpoint = path / "private-model.pt"
        checkpoint.write_bytes(b"checkpoint")
        revision = "snapshot.deb488100035"
        sha = "deb488100035" + "0" * 52
        weight = {ISOLATION_WEIGHT: -0.003}
        task = "SwarmBots-POWallMedium-v0"
        fingerprint = "1" * 64
        model = "5M-2L NOP1M"
        variant = "mat_ind__shared"
        finished = dict(
            id="finished", fingerprint=fingerprint, source_sha256=sha, benchmark_id=task,
            variant=variant, model_scale=model, seed=42, episode_length=500, num_envs=1024,
            compile_modules=True, compile_mode="default", use_nop=True, total_timesteps=2 * WINDOW,
            env_kwargs={}, scenario_kwargs=weight, evaluation_cases={"default": {ISOLATION_WEIGHT: 0}},
        )
        save(root / "manifest.json", dict(
            source_commit=revision, source_sha256=sha, jobs=[finished, {"id": "pending"}],
        ))
        save(path / "run_metadata_0.json", dict(
            training_seed=42, scheduler_fingerprint=fingerprint, snapshot_source_sha256=sha,
            benchmark_id=task, learning_variant=variant, model_scale={"name": model},
            machine_specs={"gpus": [{"driver_version": "100"}]}, execution_mps_enabled=True,
            hyper_parameters={"gamma": 0.99}, training_configuration={"scenario_kwargs": weight},
            environment_settings={"scenario": weight},
        ))
        self.windows = path / "episode-windows.jsonl"
        self.windows.write_text("\n".join([
            window(10, 4, 1, 2), window(WINDOW, 1, 0, 8), window(2 * WINDOW + 1, 1, 1, 1),
        ]), encoding="utf-8")
        policy = dict(
            training_seed=42, variant=variant, fingerprint=fingerprint, model_scale=model,
            evaluation_case="default", checkpoint=str(checkpoint), training_steps=2 * WINDOW + 1,
        )
        summary = dict(num_episodes=1280, mean_return=1, success_rate=0.5)
        save(path / "completion.json", dict(
            fingerprint=fingerprint, evaluation_modes=MODES, evaluation_seeds=list(SEEDS),
            completed_at_utc="2026-12-28T12:00:00Z", updates=10, training_steps=policy["training_steps"],
            checkpoint=str(checkpoint), checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            evaluations={mode: summary for mode in MODES},
        ))
        for mode in MODES:
            prefix = "evaluation" if mode == "deterministic" else "evaluation-stochastic"
            for seed in SEEDS:
                metadata = dict(
                    action_mode=mode, source_revision=revision, num_envs=256, episode_limit=500,
                    environment_overrides={}, scenario_overrides={ISOLATION_WEIGHT: 0},
                    policy=dict(policy, action_sampling_seed=seed), benchmark_maturity="alpha",
                    runtime=dict(gpu="GPU", packages={}, cuda_runtime="13", python="3.13", host="private-host"),
                )
                save(path / f"{prefix}-{seed}.json", dict(
                    protocol_version="0.1", seed=seed, num_episodes=256, benchmark_id=task,
                    metadata=metadata, episode_returns=[1] * 256, episode_lengths=[1] * 256,
                    episode_successes=[False, True] * 128, mean_return=1, success_rate=0.5,
                ))

    def test_strict_by_default_and_ongoing_skips_only_pending_jobs(self) -> None:
        with self.assertRaisesRegex(ValueError, "pending"):
            make_archive([self.root])
        with zipfile.ZipFile(io.BytesIO(make_archive([self.root], ongoing=True))) as archive:
            self.assertEqual(archive.namelist(), ["1" * 64 + ".json"])
            raw = archive.read(archive.namelist()[0])
        self.assertNotIn(b"private-", raw)
        run = json.loads(raw)
        self.assertEqual(run["source_revision"], "snapshot.deb488100035")
        self.assertEqual(run["scenario_overrides"], {ISOLATION_WEIGHT: -0.003})
        self.assertEqual(run["cases"], {"default": {ISOLATION_WEIGHT: 0}})
        self.assertEqual(run["connected_fraction"], [4 / 16, None])
        self.assertEqual(run["curve"], [[1, 50], None])

    def test_missing_evaluation_after_completion_is_an_error(self) -> None:
        (self.job / "evaluation-stochastic-1004.json").unlink()
        with self.assertRaisesRegex(ValueError, "evaluation-stochastic-1004"):
            make_archive([self.root], ongoing=True)

    def test_snapshot_revision_must_identify_the_recorded_source(self) -> None:
        path = self.root / "manifest.json"
        data = load(path)
        data["source_commit"] = "snapshot.ffffffffffff"
        save(path, data)
        with self.assertRaisesRegex(ValueError, "source_commit"):
            make_archive([self.root], ongoing=True)

    def test_training_penalty_must_match_the_actual_scenario(self) -> None:
        path = self.job / "run_metadata_0.json"
        data = load(path)
        data["environment_settings"]["scenario"][ISOLATION_WEIGHT] = 0
        save(path, data)
        with self.assertRaisesRegex(ValueError, ISOLATION_WEIGHT):
            make_archive([self.root], ongoing=True)

    def test_evaluation_report_must_confirm_zero_penalty(self) -> None:
        path = self.job / "evaluation-1000.json"
        data = load(path)
        data["metadata"]["scenario_overrides"][ISOLATION_WEIGHT] = -0.003
        save(path, data)
        with self.assertRaisesRegex(ValueError, "scenario_overrides"):
            make_archive([self.root], ongoing=True)

    def test_reject_undeclared_or_nonzero_evaluation_overrides(self) -> None:
        path = self.root / "manifest.json"
        data = load(path)
        for override in ({}, {ISOLATION_WEIGHT: -0.003}, {ISOLATION_WEIGHT: 0, "private": "path"}):
            with self.subTest(override=override):
                data["jobs"][0]["evaluation_cases"]["default"] = override
                save(path, data)
                with self.assertRaisesRegex(ValueError, "disable the training penalty"):
                    make_archive([self.root], ongoing=True)

    def test_reject_mismatched_episode_populations(self) -> None:
        data = json.loads(window(10, 4, 1, 2))
        data["metrics"]["ep_len"]["n"] = 5
        save(self.windows, data)
        with self.assertRaisesRegex(ValueError, "episode counts"):
            make_archive([self.root], ongoing=True)
