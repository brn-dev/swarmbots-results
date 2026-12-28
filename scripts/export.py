"""Export verified SwarmBots scheduler runs to one portable study."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import statistics
import sys
import tomllib
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

Record = dict[str, Any]
MODES = ("deterministic", "stochastic")
SEEDS = range(1000, 1005)
WINDOW = 2_000_000
ISOLATION_WEIGHT = "units_without_connections_reward_weight"


def load(path: Path) -> Record:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def check_fields(data: Record, **expected: Any) -> None:
    for key, value in expected.items():
        require(key in data and data[key] == value, f"Unexpected or missing {key}")


def training_windows(path: Path, budget: int) -> Iterator[tuple[int, Record]]:
    """Assign each logged window to the interval containing its last step."""
    previous = 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            end = row["timesteps"]
            require(end >= previous and end > 0, "Overlapping training attempts")
            previous = end
            if end <= budget:
                yield (end - 1) // WINDOW, row["metrics"]


def curve(path: Path, budget: int) -> list[list[float] | None]:
    """Pool each metric by its own episode count."""
    sums = [[0.0, 0, 0.0, 0] for _ in range(math.ceil(budget / WINDOW))]
    for index, metrics in training_windows(path, budget):
        bucket = sums[index]
        for i, name in [(0, "ep_rew"), (2, "ep_success_rate")]:
            if name in metrics:
                metric = metrics[name]
                bucket[i] += metric["mean"] * metric["n"]
                bucket[i + 1] += metric["n"]
    return [[round(r / n, 6), round(s / k, 7)] if n and k else None for r, n, s, k in sums]


def connected_fraction(path: Path, budget: int) -> list[float | None]:
    """Connected steps sum the fraction of active units with a partner at each step."""
    sums = [[0.0, 0.0] for _ in range(math.ceil(budget / WINDOW))]
    for index, metrics in training_windows(path, budget):
        connected, length = metrics["ep_task_connected_steps"], metrics["ep_len"]
        require(connected["n"] == length["n"] > 0, "Mismatched connectivity episode counts")
        require(0 <= connected["mean"] <= length["mean"] and length["mean"] > 0, "Invalid connected steps")
        sums[index][0] += connected["mean"] * connected["n"]
        sums[index][1] += length["mean"] * length["n"]
    return [round(connected / steps, 7) if steps else None for connected, steps in sums]


def evaluate(directory: Path, job: Record, completed: Record, revision: str) -> Record:
    cases = job.get("evaluation_cases", {"default": {}})
    result: Record = {}
    for mode in MODES:
        summary = completed["evaluations"][mode]
        scores: Record = {}
        for case, overrides in cases.items():
            rows = []
            for seed in SEEDS:
                parts = [
                    "evaluation",
                    "" if case == "default" else case,
                    "" if mode == "deterministic" else mode,
                    str(seed),
                ]
                report = load(directory / ("-".join(filter(None, parts)) + ".json"))
                check_fields(
                    report,
                    protocol_version="0.1",
                    seed=seed,
                    num_episodes=256,
                    benchmark_id=job["benchmark_id"],
                )
                meta = report["metadata"]
                check_fields(
                    meta,
                    action_mode=mode,
                    source_revision=revision,
                    num_envs=256,
                    episode_limit=job["episode_length"],
                    environment_overrides=job["env_kwargs"],
                    scenario_overrides={**job["scenario_kwargs"], **overrides},
                )
                check_fields(
                    meta["policy"],
                    training_seed=job["seed"],
                    variant=job["variant"],
                    fingerprint=job["fingerprint"],
                    model_scale=job["model_scale"],
                    evaluation_case=case,
                    action_sampling_seed=seed,
                    checkpoint=completed["checkpoint"],
                    training_steps=completed["training_steps"],
                )
                runtime = meta["runtime"]
                for key, value in {
                    "maturity": meta["benchmark_maturity"],
                    "runtime": {k: runtime[k] for k in ("gpu", "packages", "cuda_runtime", "python")},
                }.items():
                    require(result.setdefault(key, value) == value, f"Inconsistent {key}")
                returns = report["episode_returns"]
                lengths = report["episode_lengths"]
                success = report["episode_successes"]
                require(len(returns) == len(lengths) == len(success) == 256, "Incomplete evaluation")
                require(all(isinstance(v, bool) for v in success), "Invalid success")
                require(
                    all(type(v) is int and 0 < v <= job["episode_length"] for v in lengths),
                    "Invalid episode length",
                )
                require(all(math.isfinite(v) for v in returns), "Invalid episode return")
                require(
                    math.isclose(statistics.fmean(returns), report["mean_return"], abs_tol=1e-8)
                    and statistics.fmean(success) == report["success_rate"],
                    "Bad episode mean",
                )
                rows.append(dict(seed=seed, returns=returns, lengths=lengths, successes=success))
            scores[case] = rows
            if case != "default":
                verify_score(summary["by_case"][case], rows)
        verify_score(summary, [r for group in scores.values() for r in group])
        result.setdefault("evaluations", {})[mode] = scores
    return result


def verify_score(record: Record, rows: list[Record]) -> None:
    check_fields(record, num_episodes=256 * len(rows))
    for key, expected in (("returns", "mean_return"), ("successes", "success_rate")):
        mean = statistics.fmean(v for r in rows for v in r[key])
        require(math.isclose(mean, record[expected], abs_tol=1e-8), f"Invalid {expected}")


def utc_date(timestamp: str) -> str:
    instant = datetime.fromisoformat(timestamp)
    require(instant.tzinfo is not None, "Missing timestamp timezone")
    return instant.astimezone(UTC).date().isoformat()


def export_run(root: Path, manifest: Record, job: Record, source_version: str) -> Record:
    path = root / "jobs" / job["id"]
    done = load(path / "completion.json")
    training = load(path / "run_metadata_0.json")
    check_fields(
        done, fingerprint=job["fingerprint"], evaluation_seeds=list(SEEDS), evaluation_modes=list(MODES)
    )
    check_fields(
        training,
        training_seed=job["seed"],
        scheduler_fingerprint=job["fingerprint"],
        learning_variant=job["variant"],
        snapshot_source_sha256=manifest["source_sha256"],
        benchmark_id=job["benchmark_id"],
    )
    check_fields(training["model_scale"], name=job["model_scale"])
    check_fields(job, source_sha256=manifest["source_sha256"])
    if manifest["source_commit"].startswith("snapshot."):
        check_fields(manifest, source_commit="snapshot." + manifest["source_sha256"][:12])
    require(done["training_steps"] >= job["total_timesteps"], "Incomplete training")
    for value in (job["fingerprint"], done["checkpoint_sha256"], job["source_sha256"]):
        require(bool(re.fullmatch(r"[a-f0-9]{64}", value)), "Invalid SHA-256")
    with Path(done["checkpoint"]).open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == done["checkpoint_sha256"],
            "Checkpoint mismatch",
        )
    config = {
        k: job[k]
        for k in (
            "benchmark_id",
            "variant",
            "model_scale",
            "seed",
            "num_envs",
            "episode_length",
            "total_timesteps",
            "compile_modules",
            "compile_mode",
            "use_nop",
            "source_sha256",
        )
    }
    config["gamma"] = training["hyper_parameters"]["gamma"]
    # Older archives contain the preset alone. Preserve the measured count when available.
    parameters = training["hyper_parameters"].get("policy_num_params")
    if parameters is not None:
        require(type(parameters) is int and parameters > 0, "Invalid policy parameter count")
        config["policy_num_params"] = parameters
    if "gamma" in job.get("algorithm_kwargs", {}):
        check_fields(config, gamma=job["algorithm_kwargs"]["gamma"])
    # Keep private paths and arbitrary strings in future configurations out of public results.
    flags = {
        "include_goal_delta_obs",
        "include_payload_velocity_obs",
        "include_goal_inside_obs",
        "randomize_initial_swarm_z_rotation",
    }
    numbers = {"towards_payload_softness", "goal_hold_reward_fraction", ISOLATION_WEIGHT}
    require(
        not job["env_kwargs"]
        and all(
            (key in flags and isinstance(value, bool))
            or (key in numbers and type(value) in (float, int))
            or (key == "towards_payload_potential" and value == "pseudo_huber")
            for key, value in job["scenario_kwargs"].items()
        ),
        "Review new environment overrides before exporting",
    )
    require(
        job.get("algorithm_kwargs", {}).keys() <= {"gamma"} and not job.get("policy_kwargs"),
        "Review new method overrides before exporting",
    )
    cases = job.get("evaluation_cases", {"default": {}})
    windows = path / "episode-windows.jsonl"
    if ISOLATION_WEIGHT in job["scenario_kwargs"]:
        check_fields(training["training_configuration"], scenario_kwargs=job["scenario_kwargs"])
        check_fields(training["environment_settings"]["scenario"], **job["scenario_kwargs"])
        require(
            cases == {"default": {ISOLATION_WEIGHT: 0}}
            and type(cases["default"][ISOLATION_WEIGHT]) in (int, float),
            "Isolation evaluation must explicitly disable the training penalty",
        )
        config["connected_fraction"] = connected_fraction(windows, job["total_timesteps"])
    else:
        require(
            all(
                re.fullmatch(r"[a-z0-9_-]+", case)
                and overrides.keys() <= {"wall_height_options"}
                and all(type(h) in (int, float) for h in overrides.get("wall_height_options", []))
                for case, overrides in cases.items()
            ),
            "Review new evaluation overrides before exporting",
        )
    with windows.open(encoding="utf-8") as stream:
        first_window = json.loads(stream.readline())
    return dict(
        **config,
        fingerprint=job["fingerprint"],
        source_revision=manifest["source_commit"],
        source_version=source_version,
        first_training_date_utc=utc_date(first_window["timestamp"]),
        completion_date_utc=utc_date(done["completed_at_utc"]),
        scenario_overrides=job["scenario_kwargs"],
        cases=cases,
        protocol="0.1",
        checkpoint_sha256=done["checkpoint_sha256"],
        training_steps=done["training_steps"],
        updates=done["updates"],
        driver=training["machine_specs"]["gpus"][0]["driver_version"],
        mps=training["execution_mps_enabled"],
        window_steps=WINDOW,
        curve=curve(windows, job["total_timesteps"]),
        **evaluate(path, job, done, manifest["source_commit"]),
    )


def make_archive(roots: list[Path], *, ongoing: bool = False) -> bytes:
    output = io.BytesIO()
    seen = set()
    with zipfile.ZipFile(output, "w") as archive:
        for root in sorted(roots):
            manifest = load(root / "manifest.json")
            with (root / "source" / "pyproject.toml").open("rb") as stream:
                version = tomllib.load(stream)["project"]["version"]
            for job in sorted(manifest["jobs"], key=lambda j: j["id"]):
                try:
                    if ongoing and not (root / "jobs" / job["id"] / "completion.json").exists():
                        continue
                    record = export_run(root, manifest, job, version)
                    key = record["fingerprint"]
                    require(key not in seen, "Duplicate run")
                    seen.add(key)
                    data = json.dumps(record, sort_keys=True, allow_nan=False, separators=(",", ":"))
                    archive.writestr(zipfile.ZipInfo(key + ".json"), data + "\n", zipfile.ZIP_DEFLATED)
                except (KeyError, OSError, ValueError) as error:
                    raise ValueError(f"{job['id']}: {error}") from error
    require(bool(seen), "Empty study")
    return output.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path, help="Queue directories")
    parser.add_argument("--ongoing", action="store_true", help="Skip jobs without a completion.json marker")
    parser.add_argument("-o", "--output", help="ZIP destination (default stdout)")
    args = parser.parse_args()
    content = make_archive(args.roots, ongoing=args.ongoing)
    if args.output:
        Path(args.output).write_bytes(content)
    else:
        sys.stdout.buffer.write(content)
