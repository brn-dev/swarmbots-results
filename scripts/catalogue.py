"""Publish the searchable training index and on-demand comparison data."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from export import MODES, Record, require
from thesis import OPENING, WALL

THESIS_TASKS = {WALL: "SwarmBots-POWallMedium-v0", OPENING: "SwarmBots-FindOpening-v0"}
CONFIG_FIELDS = (
    "benchmark_id", "variant", "model_scale", "gamma", "use_nop", "num_envs", "episode_length",
    "total_timesteps", "window_steps", "scenario_overrides", "cases", "protocol", "maturity",
    "source_sha256", "source_revision", "source_version", "compile_mode", "compile_modules",
    "mps", "driver", "runtime",
)
RUN_FIELDS = (
    "fingerprint", "checkpoint_sha256", "seed", "training_steps", "updates",
    "first_training_date_utc", "completion_date_utc",
)


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def write_detail(site: Path, key: str, data: Record) -> None:
    # Classic scripts also work when index.html is opened directly from disk.
    (site / "runs" / f"{key}.js").write_text(
        f'window.receiveRunData("{key}",{encode(data)});\n', encoding="utf-8"
    )


class Catalogue:
    def __init__(self) -> None:
        self.runs: dict[str, Record] = {}
        self.details: dict[str, Record] = {}
        self.configs: dict[str, Record] = {}

    def add_run(self, study: str, run: Record, summary: Record) -> None:
        config = {k: run[k] for k in CONFIG_FIELDS}
        if "policy_num_params" in run:
            count = run["policy_num_params"]
            require(type(count) is int and count > 0, "Invalid policy parameter count")
            config["policy_num_params"] = count
        key = hashlib.sha256(encode(config).encode()).hexdigest()[:16]
        require(self.configs.setdefault(key, config) == config, "Configuration ID collision")
        fingerprint = run["fingerprint"]
        row = {**config, **{k: run[k] for k in RUN_FIELDS}, "config": key, "detail": f"runs/{key}.js"}
        detail = {**summary, **{k: run[k] for k in ("runtime", "source_sha256", "source_revision", "source_version")}}
        if fingerprint in self.runs:
            existing = self.runs[fingerprint]
            require(all(existing[k] == v for k, v in row.items()) and self.details[key][fingerprint] == detail,
                    "Conflicting records for a training run")
            require(study not in existing["studies"], "Duplicate run within study")
            existing["studies"].append(study)
            return
        self.runs[fingerprint] = {**row, "studies": [study]}
        self.details.setdefault(key, {})[fingerprint] = detail

    def _link_transfer(self, site: Path) -> None:
        # read_transfer has already checked these scores and identities against both archives.
        with (site / "transfer.csv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                fingerprint = row["fingerprint"]
                run = self.runs.get(fingerprint)
                require(run and run["checkpoint_sha256"] == row["checkpoint_sha256"], "Unknown transfer checkpoint")
                detail = self.details[run["config"]][fingerprint]
                size = int(row["units"])
                detail.setdefault("transfer", {})[size] = {
                    mode: [float(row[f"{mode}_mean_return"]), 100 * float(row[f"{mode}_success_rate"])]
                    for mode in MODES
                }

    def write(self, site: Path, studies: list[Record], history: Record) -> None:
        require(len({key[:16] for key in self.runs}) == len(self.runs), "Ambiguous short run ID")
        (site / "runs").mkdir(exist_ok=True)
        tasks, names, methods = {}, {}, {}
        base_commits, learner_commits, pilot_models = {}, {}, {}
        thesis = []
        for study in studies:
            key = study["key"]
            if key == "thesis":
                references: Record = {}
                for curve in study["curves"]:
                    task = THESIS_TASKS[curve["task"]]
                    method = curve["method"]
                    references.setdefault(task, {})[method] = curve["points"]
                    thesis.append(dict(benchmark_id=task, method=method, n=curve["n"], detail="runs/thesis.js"))
                write_detail(site, "thesis", references)
                continue
            names[key] = study["name"]
            if key == "transfer":
                self._link_transfer(site)
                continue
            if "base_commit" in study:
                revisions = set(study.get("variant_revisions", {}).values()) or {study["source_revision"]}
                for revision in revisions:
                    base_commits[revision] = study["base_commit"]
            for variant, commit in study.get("learner_commits", {}).items():
                learner_commits[study["variant_revisions"][variant], variant] = commit
            if "pilot" in study:
                pilot_models[key] = study["pilot"]["model"]
            for task, labels in study["tasks"].items():
                tasks[task] = "PO Wall Medium" if task == THESIS_TASKS[WALL] else labels[0]
            # Sweep row labels can include model sizes, while method filters span all studies.
            variants = {row["variant"] for row in study["rows"]}
            if "method_labels" in study:
                require(set(study["method_labels"]) == variants, "Mismatched method labels")
                methods.update(study["method_labels"])
            elif len(variants) > 1:
                for row in study["rows"]:
                    methods.setdefault(row["variant"], row["label"])

        wall_tasks = next((c["tasks"] for c in history["changes"] if c["id"] == "wall-climb-flag"), [])
        runs = []
        for fingerprint, item in self.runs.items():
            run = dict(item, method=methods.get(item["variant"], item["variant"]))
            if run["source_revision"] in base_commits:
                run["base_commit"] = base_commits[run["source_revision"]]
            learner = learner_commits.get((run["source_revision"], run["variant"]))
            if learner:
                run["learner_commit"] = learner
            if any(pilot_models.get(key) == run["model_scale"] for key in run["studies"]):
                run["pilot"] = True
            if run["benchmark_id"] in wall_tasks:
                run["wall_climb_flag"] = "wall-climb-flag" in history["included_changes"][run["source_revision"]]
            detail = self.details[run["config"]][fingerprint]
            if "transfer" in detail:
                run["studies"] = [*run["studies"], "transfer"]
                run["transfer_sizes"] = sorted(detail["transfer"])
            runs.append(run)
        for key, details in self.details.items():
            write_detail(site, key, details)

        order = [s["key"] for s in sorted(studies, key=lambda s: s["first_date"], reverse=True) if s["key"] in names]
        data = encode(dict(version=1, tasks=tasks, studies=names, study_order=order, runs=runs, thesis=thesis))
        (site / "catalogue.json").write_text(data + "\n", encoding="utf-8")
        (site / "catalogue.js").write_text(f"window.runCatalogue = {data};\n", encoding="utf-8")
