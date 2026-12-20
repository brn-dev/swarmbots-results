"""Check the published thesis tables and export one row per reported measurement."""

import csv
import io
import json
import math
import shutil
from collections.abc import Iterable
from itertools import product
from pathlib import Path

from export import Record, require

WALL, OPENING = "PO-wall", "Find-opening"
TASK_NAMES = {WALL: "PO-wall (medium)", OPENING: OPENING}
POLICIES = {WALL: "TMASAC", OPENING: "TMASAC+sLSTM"}
METHODS = ("MAPPO", "MAT-IND", "MAT-QCX", "MAT original decoder", *POLICIES.values())
CONTROLS = ("Enabled", "Actuator-only")
BATCHES = {"1024x4": 5, "512x8": 5, "256x16": 5, "128x32": 6, "64x64": 4}
FIELDS = ("table", "protocol", "training_budget_millions", "task", "method", "condition", "robots",
          "rollout_envs", "steps_per_env", "runs", "episodes", "successes", "metric", "value", "population_sd")


def number(x: object) -> bool:
    return type(x) in (int, float) and math.isfinite(x)


def thesis_csv(tables: Record) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    remaining = set(tables)

    def rows(name: str, keys: str, expected: Iterable[tuple],
             fields: str = "n return success_percent") -> list[Record]:
        require(name in remaining, f"Missing thesis table {name}")
        remaining.remove(name)
        items = tables[name]
        schema = set(keys.split() + fields.split())
        require(all(r.keys() == schema for r in items), f"Invalid columns in {name}")
        ids = {tuple(r[k] for k in keys.split()) for r in items}
        require(len(items) == len(ids) and ids == set(expected), f"Missing or duplicate rows in {name}")
        counts = schema & {"n", "n_control", "robots", "episodes", "successes"}
        require(all(type(r[k]) is int for r in items for k in counts), f"Invalid count in {name}")
        return items

    def score(context: Record, pair: list, metric: str = "success_percent", **extra: object) -> None:
        require(type(pair) is list and len(pair) == 2 and all(map(number, pair)) and pair[1] >= 0,
                f"Invalid {metric} in {context['table']}")
        if metric == "success_percent":
            require(0 <= pair[0] <= 100 and pair[1] <= 50, "Invalid success percentage or deviation")
            episodes = extra.get("episodes")
            if episodes:
                wins = round(pair[0] * episodes / 100)
                require(round(100 * wins / episodes, 2) == pair[0], "Impossible success count")
        writer.writerow(dict(context, **extra, metric=metric, value=pair[0], population_sd=pair[1]))

    def training(table: str, row: Record, task: str, method: str, n: int, budget: int = 100, **extra: object) -> None:
        require(row["n"] == n, f"Wrong run count in {table}")
        ctx = dict(table=table, protocol="training_tail_ema", training_budget_millions=budget,
                   task=TASK_NAMES.get(task, task), method=method, runs=n, **extra)
        score(ctx, row["return"], "return")
        score(ctx, row["success_percent"])

    main = {}
    for r in rows("main_100m", "task method", product(POLICIES, METHODS)):
        task, method = r["task"], r["method"]
        main[task, method] = r
        training("main_100m", r, task, method, 10 if (task, method) == (OPENING, POLICIES[OPENING]) else 5)

    for r in rows("transfer", "task robots", product(POLICIES, range(2, 11)), "n success_percent"):
        task = r["task"]
        require(r["n"] == main[task, POLICIES[task]]["n"], "Invalid transfer group")
        score(dict(table="transfer", protocol="frozen_deterministic", training_budget_millions=100,
                   task=TASK_NAMES[task], method=POLICIES[task], robots=r["robots"], runs=r["n"]),
              r["success_percent"], episodes=512 * r["n"])

    cases = {(t, m, a) for t in POLICIES for m in ("MAT-QCX", POLICIES[t]) for a in ("nop", "smb")}
    for r in rows("ablations", "task method ablation", cases,
                  "n n_control standard_return control_return relative_change_percent"):
        task, method = r["task"], r["method"]
        ref = main[task, method]
        require(r["standard_return"] == ref["return"] and r["n"] == ref["n"] and r["n_control"] == 5,
                "Ablation does not match the main comparison")
        variant = r["ablation"].upper()
        control = "No NOP" if variant == "NOP" else ("gSDE" if method == "MAT-QCX" else "Squashed Gaussian")
        ctx = dict(table="ablations", protocol="training_tail_ema", training_budget_millions=100,
                   task=TASK_NAMES[task], method=method)
        score(ctx, r["standard_return"], "return", condition=variant, runs=r["n"])
        score(ctx, r["control_return"], "return", condition=control, runs=r["n_control"])
        a, b, change = r["standard_return"][0], r["control_return"][0], r["relative_change_percent"]
        # The thesis rounded returns to hundredths and relative gains to tenths independently.
        require(number(change) and b > 0.005, "Invalid ablation comparison")
        low = 100 * ((a - 0.005) / (b + 0.005) - 1) - 0.05
        high = 100 * ((a + 0.005) / (b - 0.005) - 1) + 0.05
        require(low <= change <= high, "Inconsistent relative change")
        writer.writerow(dict(ctx, condition=f"{variant} vs {control}", metric="relative_return_change_percent",
                             value=change))

    for r in rows("extended_250m", "method", product(METHODS[:3])):
        training("extended_250m", r, WALL, r["method"], 4, 250)
    for r in rows("recurrence", "method", product(("MAT-IND", "R-MAT-IND"))):
        training("recurrence", r, OPENING, r["method"], 5 if r["method"] == "MAT-IND" else 4)
        if r["method"] == "MAT-IND":
            require(dict(r, task=OPENING) == main[OPENING, "MAT-IND"], "Conflicting MAT-IND baseline")
    for r in rows("parallel", "batch method", product(BATCHES, ["MAT-QCX"])):
        envs, steps = map(int, r["batch"].split("x"))
        training("parallel", r, WALL, "MAT-QCX", BATCHES[r["batch"]], rollout_envs=envs, steps_per_env=steps)
        if envs == 1024:
            require(all(r[k] == main[WALL, "MAT-QCX"][k] for k in ("return", "success_percent")),
                    "Conflicting MAT-QCX baseline")

    for r in rows("disconnected_hard_train_150m", "control", product(CONTROLS)):
        training("disconnected_hard_train_150m", r, "PO-wall (hard)", "TMASAC", 5, 150, condition=r["control"])
    for r in rows("disconnected_eval", "height control", product(("Medium", "Hard"), CONTROLS),
                  "n connections_per_robot success_percent_4 success_percent_5 successes episodes success_percent"):
        ctx = dict(table="disconnected_eval", protocol="frozen_deterministic", training_budget_millions=150,
                   task=f"PO-wall ({r['height'].lower()})", method="TMASAC", condition=r["control"], runs=5)
        wins = 0
        for size in (4, 5):
            rates = r[f"success_percent_{size}"]
            score(ctx, rates, robots=size, episodes=2560)
            wins += round(rates[0] * 2560 / 100)
        require(r["n"] == 5 and r["episodes"] == 5120 and r["successes"] == wins
                and number(r["success_percent"]) and r["success_percent"] == round(100 * wins / 5120, 2),
                "Inconsistent pooled successes")
        connections = r["connections_per_robot"]
        require(number(connections) and connections >= 0 and (r["control"] == "Enabled" or connections == 0),
                "Invalid connection count")
        pooled = dict(ctx, robots="4 and 5 pooled", episodes=5120)
        writer.writerow(dict(pooled, successes=wins, metric="success_percent", value=r["success_percent"]))
        writer.writerow(dict(pooled, metric="connections_per_robot", value=connections))

    for r in rows("params_millions", "method", product((*METHODS, "R-MAT-IND")), "actor critic nop total"):
        parts = {k: v for k, v in r.items() if k != "method"}
        require(all(number(v) and v > 0 for v in parts.values()) and
                round(r["actor"] + r["critic"] + r["nop"], 3) == r["total"], "Invalid parameter counts")
        for key, value in parts.items():
            writer.writerow(dict(table="params_millions", protocol="maximum_across_tasks", method=r["method"],
                                 metric=f"{key}_parameters_millions", value=value))
    require(not remaining, "Unexpected thesis table")
    return output.getvalue()


def read_thesis(data: Path, site: Path, refresh_csv: bool) -> dict:
    tables = json.loads((data / "thesis-tables.json").read_text(encoding="utf-8"))
    content = thesis_csv(tables)
    report = data / "thesis.csv"
    if refresh_csv:
        report.write_text(content, encoding="utf-8", newline="\n")
    require(report.read_text(encoding="utf-8") == content, "Stale thesis.csv, run --refresh-csv")
    shutil.copyfile(report, site / report.name)
    return tables


def read_curves(data: Path, site: Path, tables: Record) -> list[Record]:
    """Cross-check the anonymous reconstructions against Table 5.1."""
    path = data / "thesis-curves.json"
    curves = json.loads(path.read_text(encoding="utf-8"))
    expected = {(r["task"], r["method"]): r for r in tables["main_100m"]}
    with (site / "thesis-curves.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["task", "method", "runs", "transitions", "mean_return_ema", "sd_return_ema",
                         "mean_success_ema_percent", "sd_success_ema_pp"])
        for curve in curves:
            require(set(curve) == {"task", "method", "n", "points"}, "Unexpected curve fields")
            ref = expected.pop((curve["task"], curve["method"]), None)
            require(ref and curve["n"] == ref["n"] and len(curve["points"]) == 100, "Invalid curve group")
            for step, point in enumerate(curve["points"], 1):
                require(len(point) == 4 and all(map(number, point)) and point[1] >= 0
                        and 0 <= point[2] <= 100 and 0 <= point[3] <= 50, "Invalid curve value")
                writer.writerow([TASK_NAMES[curve["task"]], curve["method"], curve["n"], step * 1_000_000, *point])
            # Two published return SDs round up to 0.10 from just below 0.095.
            for i, (actual, reported) in enumerate(zip(curve["points"][-1], ref["return"] + ref["success_percent"])):
                require(abs(actual - reported) <= (0.0055 if i == 1 else 0.00501), "Curve differs from Table 5.1")
    require(not expected, "Missing thesis curves")
    return curves
