"""Export and build the paired, fixed-size zero-shot study. Requires Python 3.11+."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import shutil
import statistics
import zipfile
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from typing import Any

from export import MODES, Record, require

TASKS = {"po-wall-medium": "SwarmBots-POWallMedium-v0", "find-opening": "SwarmBots-FindOpening-v0"}
SEEDS = (42, 43, 44)
SIZES = tuple(range(2, 11))
POOL = list(range(1_000_000, 1_000_050))
EVAL_SEED = 2_000_000
EPISODES = 512
LIMIT = 500
TRAINING = dict(
    variant="tmasac__slstm", model_scale="5M-2L NOP1M", gamma=0.995, training_steps=100_000_768,
    source_version="0.1.0a3", source_revision="ff55338a2167e712e5d997c195e0e6e549044b2d",
    source_sha256="127d00a5aab16529e578a496b8559b211c67eaaa5917521ceb7b30a49411e611",
)
PROTOCOL = dict(
    training_units=[4, 5], evaluation_seed=EVAL_SEED, episode_length=LIMIT, population_seeds=[POOL[0], POOL[-1]],
    starts="connected", spawn="grounded", unconnected_prob=0.0, connector_actions=True,
    distribution="predicted_std_gaussian",
)
CASES = tuple(product(TASKS, SIZES, SEEDS, MODES))
OUTCOMES = ("both", "deterministic_only", "stochastic_only", "neither")
Cell = tuple[str, int, int, str]
Sources = dict[tuple[str, int], Record]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def parse(payload: bytes) -> Record:
    def unique(fields: list[tuple[str, Any]]) -> Record:
        record = dict(fields)
        require(len(record) == len(fields), "Duplicate JSON field")
        return record

    return json.loads(payload, object_pairs_hook=unique)


def expect(record: Record, **fields: Any) -> None:
    # Equality alone admits True as a seed, count, or numeric result.
    for key, value in fields.items():
        require(key in record and canonical(record[key]) == canonical(value), f"Invalid or missing {key}")


def digest(value: str) -> str:
    require(isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value)), "Invalid SHA-256")
    return value


def job(task: str, seed: int) -> str:
    return f"{task}--tmasac__slstm--seed{seed}"


def filename(task: str, units: int, seed: int, mode: str) -> str:
    return f"{job(task, seed)}--n{units}--{mode}.json"


def mini_sources(path: Path) -> Sources:
    sources: Sources = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            row = parse(archive.read(info))
            key = row["benchmark_id"], row["seed"]
            if row["variant"] != TRAINING["variant"] or key[0] not in TASKS.values():
                continue
            expect(row, **TRAINING, use_nop=True, episode_length=LIMIT, scenario_overrides={}, protocol="0.1")
            require(type(row["seed"]) is int and key not in sources, "Duplicate or invalid mini run")
            require(info.filename == digest(row["fingerprint"]) + ".json", "Invalid mini fingerprint")
            digest(row["checkpoint_sha256"])
            sources[key] = row
    require(set(sources) == set(product(TASKS.values(), SEEDS)), "Missing or unexpected mini checkpoint")
    require(len({r["checkpoint_sha256"] for r in sources.values()}) == len(sources), "Duplicate checkpoint")
    require(len({canonical(r["runtime"]) for r in sources.values()}) == 1, "Mixed reference runtimes")
    return sources


def population(n: int) -> Record:
    return dict(
        type="MJWPreConnectedUnitLocationsConfig", num_units=n, num_unit_probs=None, unconnected_prob=0.0,
        max_radius=1.5, z_pos=None, center=True, pool_seeds=POOL, active_pool_size=50, ground_clearance=0.001,
    )


def raw_cell(raw: Record, key: Cell, source: Record) -> Record:
    """Keep only scalar measurements, typed episode arrays and audited identifiers."""
    task, n, seed, mode = key
    expect(raw, protocol_version="0.1", benchmark_id=TASKS[task], units=n, seed=EVAL_SEED, num_episodes=EPISODES)
    meta = raw["metadata"]
    expect(
        meta, action_mode=mode, source_revision=source["source_revision"], num_envs=EPISODES, episode_limit=LIMIT,
        canonical_scenario=False, canonical_evaluation=False, benchmark_maturity=source["maturity"],
        environment_overrides={"compile_tensor_operations": False},
        scenario_overrides={"compile_reward_kernel": False, "unit_start_locations": population(n)},
    )
    expect(meta["runtime"], **source["runtime"])
    policy = meta["policy"]
    expect(
        policy, training_seed=seed, variant=source["variant"], model_scale=source["model_scale"],
        training_steps=source["training_steps"], checkpoint_sha256=source["checkpoint_sha256"],
        action_sampling_seed=EVAL_SEED,
    )
    settings = meta["resolved_settings"]
    expect(settings, episode_length=LIMIT, compile_tensor_operations=False,
           swarm_pool={"pool_size": 50, "active_pool_size": 50})
    scenario = settings["scenario"]
    expect(scenario, seed=EVAL_SEED, continuous_connector_actions=True, compile_reward_kernel=False)
    expect(scenario["swarm"], unit_start_locations=population(n))
    expect(scenario["swarm"]["config"], num_units=n)
    if task == "po-wall-medium":
        expect(scenario, wall_height=0.3)
    else:
        expect(scenario, scenario_type="find_opening", opening_width=1.0)
    instant = datetime.fromisoformat(raw["evaluated_utc"])
    require(instant.tzinfo is not None, "Missing evaluation timezone")
    return {
        "evaluated_utc": instant.astimezone(UTC).isoformat(),
        "initial_obs_sha256": raw["initial_obs_sha256"],
        "normalization_sha256": policy["normalization_sha256"],
        "returns": raw["episode_returns"], "successes": raw["episode_successes"], "lengths": raw["episode_lengths"],
        **{k: raw[k] for k in ("mean_return", "mean_episode_length", "success_rate", "return_std")},
    }


def identity(key: Cell, source: Record) -> Record:
    task, n, seed, mode = key
    return dict(
        **TRAINING, **PROTOCOL, benchmark_id=TASKS[task], seed=seed, units=n, action_mode=mode,
        episodes_per_seed=EPISODES, protocol="0.1", episode_order="first episode per lane, ascending lane index",
        checkpoint_sha256=source["checkpoint_sha256"], fingerprint=source["fingerprint"],
        max_radius=1.5, ground_clearance=0.001, compile_modules=False, compile_reward_kernel=False,
        compile_tensor_operations=False,
    )


def validate(row: Record, key: Cell, source: Record) -> None:
    known = identity(key, source)
    expect(row, **known)
    measured = {
        "evaluated_utc", "initial_obs_sha256", "normalization_sha256", "returns", "lengths", "successes",
        "mean_return", "mean_episode_length", "success_rate", "return_std",
    }
    require(row.keys() == known.keys() | measured, "Unexpected public schema")
    digest(row["initial_obs_sha256"])
    digest(row["normalization_sha256"])
    instant = datetime.fromisoformat(row["evaluated_utc"])
    require(instant.tzinfo is not None and instant.astimezone(UTC).isoformat() == row["evaluated_utc"],
            "Invalid UTC timestamp")
    require(instant.date().isoformat() >= source["completion_date_utc"], "Evaluation predates checkpoint")
    values, lengths, wins = row["returns"], row["lengths"], row["successes"]
    require(all(type(v) is list and len(v) == EPISODES for v in (values, lengths, wins)), "Expected 512 first episodes")
    require(all(type(r) in (float, int) and math.isfinite(r) for r in values), "Invalid return")
    require(all(type(t) is int and 0 < t <= LIMIT for t in lengths), "Invalid length")
    require(all(type(s) is bool for s in wins), "Invalid success")
    expect(row, success_rate=statistics.fmean(wins), mean_episode_length=statistics.fmean(lengths))
    for field, score in (("mean_return", statistics.fmean(values)), ("return_std", statistics.pstdev(values))):
        require(type(row[field]) is float and math.isclose(score, row[field], rel_tol=1e-12, abs_tol=1e-12),
                f"Invalid {field}")


def outcomes(deterministic: list[bool], stochastic: list[bool]) -> Record:
    counts = dict.fromkeys(OUTCOMES, 0)
    for d, s in zip(deterministic, stochastic, strict=True):
        if d:
            counts["both" if s else "deterministic_only"] += 1
        else:
            counts["stochastic_only" if s else "neither"] += 1
    return counts


def score(runs: list[Record], mode: str) -> Record:
    rates = [run[mode]["success_rate"] for run in runs]
    returns = [run[mode]["mean_return"] for run in runs]
    return dict(success_rate=statistics.fmean(rates), success_sd=statistics.pstdev(rates),
                mean_return=statistics.fmean(returns), return_sd=statistics.pstdev(returns))


def study(cells: dict[Cell, Record], sources: Sources) -> tuple[Record, str]:
    starts, norms, tasks, table = {}, {}, {}, []
    for key in CASES:
        task, n, seed, mode = key
        row = cells[key]
        validate(row, key, sources[TASKS[task], seed])
        initial = row["initial_obs_sha256"]
        norm = row["normalization_sha256"]
        require(starts.setdefault((task, n), initial) == initial, "Unpaired initial observations")
        require(norms.setdefault((task, seed), norm) == norm, "Changed checkpoint normalization")

    for task, benchmark in TASKS.items():
        dates = [v["evaluated_utc"][:10] for v in cells.values() if v["benchmark_id"] == benchmark]
        points = []
        for n in SIZES:
            runs = []
            for seed in SEEDS:
                modes = {m: cells[task, n, seed, m] for m in MODES}
                paired = outcomes(modes["deterministic"]["successes"], modes["stochastic"]["successes"])
                scores = {m: {k: row[k] for k in ("success_rate", "mean_return")} for m, row in modes.items()}
                runs.append(dict(seed=seed, paired=paired, **scores))
                fields = ("benchmark_id", "units", "seed", "episode_length", "evaluation_seed", "episodes_per_seed",
                          "fingerprint", "checkpoint_sha256", "normalization_sha256", "initial_obs_sha256")
                flat = {key: modes["deterministic"][key] for key in fields}
                for mode, row in modes.items():
                    for field in ("evaluated_utc", "success_rate", "mean_return", "mean_episode_length"):
                        flat[f"{mode}_{field}"] = row[field]
                table.append({**TRAINING, **flat, **paired})
            totals = {k: sum(r["paired"][k] for r in runs) for k in OUTCOMES}
            points.append(dict(units=n, paired=totals, runs=runs, **{m: score(runs, m) for m in MODES}))
        tasks[benchmark] = dict(first_date=min(dates), last_date=max(dates), points=points)
    summary = dict(
        **TRAINING, **PROTOCOL, key="transfer", episodes_per_seed=EPISODES, seeds=list(SEEDS), sizes=list(SIZES),
        first_date=min(t["first_date"] for t in tasks.values()), last_date=max(t["last_date"] for t in tasks.values()),
        transfer=tasks, runtime=next(iter(sources.values()))["runtime"],
    )
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(table[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return summary, output.getvalue()


def export_transfer(root: Path, data: Path) -> None:
    """Only replace the public archive after all raw cells pass the same checks as the build."""
    sources = mini_sources(data / "mini.zip")
    report = parse((root / "summary.json").read_bytes())
    expect(report, cells_completed=len(CASES), total_cells=len(CASES))
    checkpoints = {job(task, s): sources[bench, s]["checkpoint_sha256"] for task, bench in TASKS.items() for s in SEEDS}
    expect(
        report["protocol"], **PROTOCOL, checkpoints=checkpoints, source_sha256=TRAINING["source_sha256"],
        source_commit=TRAINING["source_revision"], variant=TRAINING["variant"], model_scale=TRAINING["model_scale"],
        training_steps=TRAINING["training_steps"], training_seeds=list(SEEDS), sizes=list(SIZES),
        modes=list(MODES), episodes_per_checkpoint_per_size_per_mode=EPISODES,
    )
    folder = root / "cells"
    require({p.name for p in folder.glob("*.json")} == {filename(*k) for k in CASES}, "Wrong cell set")
    cells = {}
    settings = {}
    for key in CASES:
        source = sources[TASKS[key[0]], key[2]]
        raw = parse((folder / filename(*key)).read_bytes())
        cells[key] = {**identity(key, source), **raw_cell(raw, key, source)}
        # Matching public observations alone cannot detect different hidden obstacle settings.
        resolved = raw["metadata"]["resolved_settings"]
        require(settings.setdefault(key[:2], resolved) == resolved, "Unpaired task settings")
    summary, _ = study(cells, sources)
    runs = {(r["task"], r["units"], r["training_seed"], r["mode"]): r for r in report["runs"]}
    require(len(report["runs"]) == len(CASES) and runs.keys() == cells.keys(), "Incorrect run index")
    for key, row in cells.items():
        expect(runs[key], successes=sum(row["successes"]), success_rate=row["success_rate"],
               mean_return=row["mean_return"], mean_length=row["mean_episode_length"],
               initial_obs_sha256=row["initial_obs_sha256"])
    groups = {(r["task"], r["units"], r["mode"]): r for r in report["aggregate"]}
    require(len(report["aggregate"]) == len(groups) == len(CASES) // len(SEEDS), "Incorrect aggregate index")
    for task, benchmark in TASKS.items():
        for point, mode in product(summary["transfer"][benchmark]["points"], MODES):
            expect(groups[task, point["units"], mode], episodes=EPISODES * len(SEEDS),
                   mean_success_rate=point[mode]["success_rate"], sd_success_rate=point[mode]["success_sd"],
                   mean_return=point[mode]["mean_return"],
                   success_rates_by_training_seed=[r[mode]["success_rate"] for r in point["runs"]])
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for key, row in cells.items():
            archive.writestr(zipfile.ZipInfo(filename(*key)), canonical(row) + "\n", zipfile.ZIP_DEFLATED)
    (data / "transfer.zip").write_bytes(output.getvalue())


def read_transfer(data: Path, site: Path, refresh_csv: bool) -> Record:
    path = data / "transfer.zip"
    with zipfile.ZipFile(path) as archive:
        require(sorted(archive.namelist()) == sorted(filename(*key) for key in CASES), "Wrong transfer archive members")
        cells = {key: parse(archive.read(filename(*key))) for key in CASES}
    summary, table = study(cells, mini_sources(data / "mini.zip"))
    report = data / "transfer.csv"
    if refresh_csv:
        report.write_text(table, encoding="utf-8", newline="\n")
    require(report.read_text(encoding="utf-8") == table, "Stale transfer.csv, run --refresh-csv")
    for source in (path, report):
        shutil.copyfile(source, site / source.name)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory containing summary.json and cells/")
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = parser.parse_args()
    export_transfer(args.root, args.data)
