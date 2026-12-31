"""Build the static site from the public study archives. Requires Python 3.11+."""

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
from datetime import date
from pathlib import Path

from catalogue import Catalogue
from export import MODES, SEEDS, WINDOW, Record, require
from findings import render_findings
from ppo_kl import read_ppo_kl
from thesis import read_curves, read_thesis
from transfer import read_transfer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SITE = ROOT / "_site"
RESULTS_URL = "https://results.swarmbots.dev/"
SOURCE_URL = "https://github.com/brn-dev/swarmbots"
COLUMNS = (
    "benchmark_id",
    "variant",
    "model_scale",
    "gamma",
    "seed",
    "training_steps",
    "updates",
    "episode_length",
    "first_training_date_utc",
    "completion_date_utc",
    "source_version",
    "source_revision",
    "source_sha256",
    "checkpoint_sha256",
    "fingerprint",
)
METRICS = ("episodes", "mean_return", "return_sd_eval_seeds", "success_rate", "success_sd_eval_seeds")


def aggregate(samples: list[list[Record]], limit: int) -> Record:
    """Average cases within each evaluation seed before computing seed dispersion."""
    for rows in samples:
        require([r["seed"] for r in rows] == list(SEEDS), "Missing or duplicate evaluation seed")
        for r in rows:
            require(
                len(r["returns"]) == len(r["lengths"]) == len(r["successes"]) == 256,
                "Expected 256 first episodes",
            )
            require(all(type(s) is bool for s in r["successes"]), "Invalid success")
            require(all(math.isfinite(v) for v in r["returns"]), "Invalid return")
            require(all(type(t) is int and 0 < t <= limit for t in r["lengths"]), "Invalid length")
    result: Record = {"episodes": 256 * len(SEEDS) * len(samples)}
    for name, avg, std in [
        ("returns", "mean_return", "return_sd_eval_seeds"),
        ("successes", "success_rate", "success_sd_eval_seeds"),
    ]:
        values = [statistics.fmean(v for r in group for v in r[name]) for group in zip(*samples)]
        result[avg] = statistics.fmean(values)
        result[std] = statistics.pstdev(values)
    return result


def summarize(run: Record, csv_rows: csv.DictWriter, fields: Record | None = None) -> Record:
    require(run["training_steps"] >= run["total_timesteps"], "Incomplete training")
    require(run["protocol"] == "0.1" and set(run["evaluations"]) == set(MODES), "Wrong protocol")
    require(
        run["window_steps"] == WINDOW and len(run["curve"]) == math.ceil(run["total_timesteps"] / WINDOW),
        "Wrong training window count",
    )
    for pair in run["curve"]:
        if pair is not None:
            require(len(pair) == 2 and math.isfinite(pair[0]) and 0 <= pair[1] <= 100, "Invalid curve")
    scores: Record = {}
    for mode in MODES:
        cases = run["evaluations"][mode]
        require(
            cases and cases.keys() == run["cases"].keys() and "pooled" not in cases,
            "Unexpected evaluation cases",
        )
        groups = {name: [values] for name, values in cases.items()}
        if len(groups) > 1:
            groups["pooled"] = list(cases.values())
        scores[mode] = {}
        for case, values in groups.items():
            summary = aggregate(values, run["episode_length"])
            csv_rows.writerow(
                {**{k: run[k] for k in COLUMNS}, **(fields or {}), "action_mode": mode, "case": case, **summary}
            )
            scores[mode][case] = [summary["mean_return"], 100 * summary["success_rate"]]
    result = {"fingerprint": run["fingerprint"], "seed": run["seed"], "curve": run["curve"], "scores": scores}
    if "connected_fraction" in run:
        fractions = run["connected_fraction"]
        require(len(fractions) == len(run["curve"]) and all(
            v is None or (type(v) in (float, int) and 0 <= v <= 1) for v in fractions
        ), "Invalid connected fraction")
        result["connected_fraction"] = fractions
    return result


def training_matrix(config: Record, groups: dict[tuple, list[Record]]) -> Record:
    """Keep the planned grid intact, including conditions with no completed seeds."""
    pilot = config.get("pilot")
    if pilot:
        models = {r[2] for r in config["rows"]}
        require(pilot["model"] in models and len(models) == 2, "Pilot requires two distinct model sizes")
    partial = config.get("ongoing", False)
    require(type(partial) is bool, "Invalid ongoing flag")
    sweep = config.get("sweep")
    columns = list(config["tasks"])
    if sweep:
        require(len(columns) == 1, "A scenario sweep requires one task")
        values = sweep["values"]
        require(values and all(type(v) in (int, float) and math.isfinite(v) for v in values)
                and len(values) == len(set(values)), "Invalid sweep values")
        columns = [str(v) for v in values]
    matrix, seen = [], set()
    completed = planned = 0
    for label, variant, model, gamma in config["rows"]:
        seeds = pilot["seeds"] if pilot and model == pilot["model"] else config["seeds"]
        require(seeds and seeds == sorted(set(seeds)), "Duplicate or unsorted training seeds")
        planned += len(columns) * len(seeds)
        row = (variant, model, gamma)
        require(row not in seen, "Duplicate planned configuration")
        seen.add(row)
        cells = {}
        for column in columns:
            runs = sorted(groups.pop((row, column), []), key=lambda r: r["seed"])
            actual = [r["seed"] for r in runs]
            require(actual == seeds or (partial and len(set(actual)) == len(actual) and set(actual) <= set(seeds)),
                    f"Wrong seeds for {label} on {column}")
            cells[column] = runs
            completed += len(runs)
        matrix.append(dict(label=label, variant=variant, model=model, gamma=gamma, cells=cells))
    require(not groups, "Unlisted method, model or condition")
    require(completed > 0, "Study has no completed runs")
    return dict(rows=matrix, completed=completed, planned=planned, ongoing=completed < planned)


def comparison_notes(history: Record, revision: str, tasks: set[str], completed: date) -> Record:
    """A patched snapshot can include changes absent from its base commit."""
    require(revision in history["included_changes"], f"Review changes for snapshot {revision}")
    included = set(history["included_changes"][revision])
    ids = {change["id"] for change in history["changes"]}
    require(len(ids) == len(history["changes"]), "Duplicate change ID")
    require(included <= ids, f"Unknown change in snapshot {revision}")
    require(date.fromisoformat(history["reviewed_on"]) >= completed, "Review predates study completion")
    changes = []
    for change in history["changes"]:
        if change["id"] in included:
            continue
        affected = [task for task in change.get("tasks", []) if task in tasks]
        if "tasks" in change and not affected:
            continue
        changes.append({**change, "tasks": affected})
    return {"reviewed_on": history["reviewed_on"], "reference": history["reference"], "changes": changes}


def study_archive(path: Path, config: Record) -> tuple[Path | io.BytesIO, set[str]]:
    """Include referenced records in the download while keeping one tracked copy per run."""
    reuse = config.get("reuse")
    if not reuse:
        return path, set()
    target = io.BytesIO(path.read_bytes())
    origin = reuse["study"]
    require(bool(re.fullmatch(r"[a-z0-9-]+", origin)) and origin != config["key"], "Invalid source study")
    rows = [r for r in config["rows"] if r[1] == reuse["variant"] and r[3] == reuse["gamma"]]
    require(len(rows) == 1, "Expected one referenced method")
    _, variant, model, gamma = rows[0]
    imported = set()
    with zipfile.ZipFile(DATA / f"{origin}.zip") as source, zipfile.ZipFile(target, "a") as out:
        for entry in source.infolist():
            raw = source.read(entry)
            run = json.loads(raw)
            if run["benchmark_id"] not in config["tasks"] or (
                run["variant"], run["model_scale"], run["gamma"]
            ) != (variant, model, gamma):
                continue
            require(entry.filename not in out.namelist(), "Duplicate referenced run")
            out.writestr(entry, raw)
            imported.add(entry.filename)
    require(len(imported) == len(config["seeds"]) * len(config["tasks"]), "Incomplete referenced method")
    return target, imported


def read_study(config: Record, history: Record, refresh_csv: bool, catalogue: Catalogue) -> Record:
    key = config["key"]
    if key == "thesis":
        tables = read_thesis(DATA, SITE, refresh_csv)
        curves = read_curves(DATA, SITE, tables)
        return {**config, "tables": tables, "curves": curves,
                "first_date": config["archive_date"], "last_date": config["archive_date"]}
    if key == "transfer":
        data = read_transfer(DATA, SITE, refresh_csv)
        tasks = set(config["tasks"])
        require(tasks == set(data["transfer"]), "Incomplete transfer task set")
        notes = comparison_notes(history, data["source_revision"], tasks, date.fromisoformat(data["last_date"]))
        (SITE / "transfer.json").write_text(
            json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8"
        )
        return {**config, **data, "history": notes}
    require(bool(re.fullmatch(r"[a-z0-9-]+", key)), "Bad study key")
    path = DATA / f"{key}.zip"
    sweep = config.get("sweep")
    sweep_columns = {v: str(v) for v in sweep["values"]} if sweep else {}
    extra = ["training_" + sweep["field"], "evaluation_" + sweep["field"]] if sweep else []
    out = io.StringIO()
    writer = csv.DictWriter(
        out, fieldnames=[*COLUMNS, *extra, "action_mode", "case", *METRICS], lineterminator="\n"
    )
    writer.writeheader()
    groups: dict[tuple, list[Record]] = {}
    common: Record = {}
    tasks: Record = {}
    seen = set()
    starts, ends = [], []
    records, imported = study_archive(path, config)
    reuse = dict(config.get("reuse", {}))
    revisions = config.get("variant_revisions", {})
    source_hashes: dict[str, str] = {}
    if key == "isolation":
        require(not reuse and isinstance(revisions, dict) and set(revisions) == {row[1] for row in config["rows"]},
                "Expected a source revision for each isolation variant")
    else:
        require(not revisions, "Variant revisions are only supported for the isolation study")
    for variant, commit in config.get("learner_commits", {}).items():
        require(variant in revisions and variant in config["method_labels"], "Unknown learner variant")
        require(bool(re.fullmatch(r"[0-9a-f]{40,64}", commit)), "Invalid learner commit")
    if "environment_commit" in config:
        require(bool(re.fullmatch(r"[0-9a-f]{40,64}", config["environment_commit"])), "Invalid environment commit")
    with zipfile.ZipFile(records) as archive:
        for entry in sorted(archive.infolist(), key=lambda e: e.filename):
            require(entry.filename not in seen, "Duplicate run")
            seen.add(entry.filename)
            run = json.loads(archive.read(entry))
            start = date.fromisoformat(run["first_training_date_utc"])
            end = date.fromisoformat(run["completion_date_utc"])
            require(start <= end, "Training date follows completion")
            if entry.filename in imported:
                reuse["first_date"] = min(reuse.get("first_date", start.isoformat()), start.isoformat())
                reuse["last_date"] = max(reuse.get("last_date", end.isoformat()), end.isoformat())
                source = reuse
            else:
                starts.append(start)
                ends.append(end)
                source = common
            require(entry.filename == run["fingerprint"] + ".json", "Unexpected filename")
            for field in ("fingerprint", "checkpoint_sha256", "source_sha256"):
                require(bool(re.fullmatch(r"[0-9a-f]{64}", run[field])), f"Invalid {field}")
            if revisions:
                revision, digest = run["source_revision"], run["source_sha256"]
                require(revision == revisions.get(run["variant"]), f"Unexpected source revision for {run['variant']}")
                require(revision == "snapshot." + digest[:12], "Source hash does not match snapshot")
                require(source_hashes.setdefault(revision, digest) == digest, f"Snapshot {revision} mixes source_sha256")
            else:
                for field in ("source_sha256", "source_revision"):
                    require(source.setdefault(field, run[field]) == run[field], f"Study mixes {field}")
            for field in (
                "source_version",
                "num_envs",
                "use_nop",
                "total_timesteps",
                "runtime",
                "driver",
                "mps",
                "compile_mode",
                "compile_modules",
                "window_steps",
            ):
                require(common.setdefault(field, run[field]) == run[field], f"Study mixes {field}")
            task = run["benchmark_id"]
            settings = {k: run[k] for k in ("scenario_overrides", "episode_length", "maturity", "cases")}
            column = task
            fields = {}
            if sweep:
                field = sweep["field"]
                overrides = dict(run["scenario_overrides"])
                value = overrides.pop(field, None)
                require(type(value) in (int, float) and value in sweep_columns, "Unknown training condition")
                require(run["cases"] == {"default": {field: sweep["evaluation"]}}, "Unexpected evaluation override")
                settings["scenario_overrides"] = overrides
                column = sweep_columns[value]
                fields = dict(zip(extra, (value, sweep["evaluation"]), strict=True))
            require(tasks.setdefault(task, settings) == settings, "Mismatched task settings")
            row = (run["variant"], run["model_scale"], run["gamma"])
            summary = summarize(run, writer, fields)
            catalogue.add_run(key, run, summary)
            if config.get("pilot"):
                summary.update(first_date=run["first_training_date_utc"], last_date=run["completion_date_utc"])
            groups.setdefault((row, column), []).append(summary)

    require(set(tasks) == set(config["tasks"]) or (config.get("ongoing") and set(tasks) < set(config["tasks"])),
            "Incomplete task set")
    matrix = training_matrix(config, groups)
    if reuse:
        require(starts and reuse["last_date"] <= min(starts).isoformat(), "Expected an earlier source study")
        reuse["count"] = len(imported)
        common["reuse"] = reuse
    variants = {row["variant"] for row in matrix["rows"]}
    if len(variants) == 1:
        common["variant"] = variants.pop()
    if revisions:
        # Keep the original batch as the study reference regardless of archive order.
        original = revisions[matrix["rows"][0]["variant"]]
        require(original in source_hashes, "Missing original isolation batch")
        common.update(source_revision=original, source_sha256=source_hashes[original], source_hashes=source_hashes)
    notes = comparison_notes(history, common["source_revision"], set(config["tasks"]), max(ends))
    for revision in set(revisions.values()) - {common["source_revision"]}:
        require(comparison_notes(history, revision, set(config["tasks"]), max(ends)) == notes,
                "Isolation snapshots require different comparison notes")
    report = path.with_suffix(".csv")
    if refresh_csv:
        report.write_text(out.getvalue(), encoding="utf-8", newline="\n")
    require(report.read_text(encoding="utf-8") == out.getvalue(), f"Stale {report.name}, run --refresh-csv")
    shutil.copyfile(report, SITE / report.name)
    if isinstance(records, io.BytesIO):
        (SITE / path.name).write_bytes(records.getbuffer())
    else:
        shutil.copyfile(records, SITE / path.name)
    return {
        **config,
        **common,
        "settings": tasks,
        **matrix,
        "history": notes,
        "first_date": min(starts).isoformat(),
        "last_date": max(ends).isoformat(),
    }


def timeline_events(history: Record, studies: list[Record]) -> list[Record]:
    """Keep changelog, snapshot and run dates distinct, even when they overlap."""
    events = []
    for item in history["milestones"]:
        require(("commit" in item) != ("release" in item), "Milestone needs one commit or release")
        if "release" in item:
            require(bool(re.fullmatch(r"[0-9][0-9a-z.]*", item["release"])), "Invalid version")
            events.append({**item, "kind": "release"})
        else:
            require(bool(re.fullmatch(r"[0-9a-f]{40,64}", item["commit"])), "Invalid commit")
            events.append({**item, "kind": "change"})
    releases = {event["release"] for event in events if event["kind"] == "release"}
    for change in history["changes"]:
        require(bool(change.get("evidence")), "Explain the date of each development change")
        if "released_in" in change:
            require(change["released_in"] in releases, f"Unknown release {change['released_in']}")
        events.append({**change, "kind": "change"})
    keys = set()
    for study in studies:
        key = study["key"]
        require(key not in {"timeline", "research"} and key not in keys, f"Reserved or duplicate study key {key}")
        keys.add(key)
        events.append({"kind": "study", "date": study["first_date"], "study": key})
    reviewed = date.fromisoformat(history["reviewed_on"])
    for event in events:
        day = date.fromisoformat(event["date"])
        require(event["date"] == day.isoformat() and day <= reviewed, "Invalid timeline date")
    return sorted(events, key=lambda event: event["date"], reverse=True)


def timeline_feed(reviewed_on: str, events: list[Record], studies: list[Record]) -> Record:
    """Publish the dashboard timeline without embedding the study result matrices."""
    by_key = {study["key"]: study for study in studies}
    entries = []
    for event in events:
        kind = event["kind"]
        if kind == "study":
            source = by_key[event["study"]]
            entry = {
                "study": source["key"],
                "title": source["name"],
                "detail": source["description"],
                "url": RESULTS_URL + "#" + source["key"],
            }
            if source.get("ongoing"):
                entry.update(ongoing=True, updated_on=source["last_date"], completed=source["completed"],
                             planned=source["planned"], detail="Ongoing study. " + source["description"])
            else:
                entry["end_date"] = source["last_date"]
        else:
            source = event
            entry = {"title": event["title"], "detail": event["detail"], "url": RESULTS_URL + "#timeline"}
            if kind == "release" or "released_in" in event:
                field = "release" if kind == "release" else "released_in"
                entry[field] = event[field]
                entry["url"] = f"{SOURCE_URL}/blob/v{event[field]}/CHANGELOG.md"
            elif "commit" in event:
                entry["commit"] = event["commit"]
                entry["url"] = f"{SOURCE_URL}/commit/{event['commit']}"
        featured = source.get("featured", kind in ("study", "release"))
        require(isinstance(featured, bool), "Timeline featured must be a boolean")
        entries.append({"date": event["date"], "kind": kind, **entry, "featured": featured})
    return {"version": 1, "reviewed_on": reviewed_on, "events": entries}


def research_notes(notes: list[Record], study_keys: set[str]) -> list[Record]:
    """Keep short observations separate from the training and evaluation studies."""
    require(bool(notes), "The research page needs at least one note")
    seen = set()
    for note in notes:
        key = note["key"]
        require(bool(re.fullmatch(r"[a-z0-9-]+", key)) and key not in seen, f"Invalid or duplicate note key {key}")
        seen.add(key)
        published = date.fromisoformat(note["date"])
        if "updated" in note:
            require(date.fromisoformat(note["updated"]) >= published, f"Update predates note {key}")
        require(bool(re.fullmatch(r"[0-9a-f]{40,64}", note["revision"])), f"Invalid source revision for {key}")
        if "related" in note:
            require(note["related"] in study_keys, f"Unknown related study for {key}")
        for field in ("title", "version", "status", "observation", "evidence", "interpretation", "limitations"):
            require(bool(note.get(field, "").strip()), f"Missing {field} for {key}")
        require(bool(note.get("setup")) and bool(note.get("method")), f"Missing methods for {key}")
        require(bool(re.fullmatch(r"[a-z0-9_-]+\.csv", note["csv"])), f"Invalid data filename for {key}")
        if "script" in note:
            require(bool(re.fullmatch(r"[a-z0-9_]+\.py", note["script"])), f"Invalid script name for {key}")
        if key == "ppo-model-size":
            note["kl"] = read_ppo_kl(DATA / note["csv"])
    return sorted(notes, key=lambda note: note["date"], reverse=True)


def build(refresh_csv: bool) -> None:
    SITE.mkdir(exist_ok=True)
    web = ROOT / "web"
    configs = json.loads((DATA / "studies.json").read_text(encoding="utf-8"))
    history = json.loads((DATA / "changes.json").read_text(encoding="utf-8"))
    catalogue = Catalogue()
    studies = [read_study(config, history, refresh_csv, catalogue) for config in configs]
    header = (web / "header.html").read_text(encoding="utf-8").rstrip()
    marker = "  <!-- site header -->"
    for page in ("index.html", "compare.html", "findings.html"):
        template = (web / page).read_text(encoding="utf-8")
        require(template.count(marker) == 1, f"Expected one site header in {page}")
        if page == "findings.html":
            template = render_findings(template, studies)
        # The dashboard selects its active link from the current URL fragment.
        page_header = header
        if page != "index.html":
            link = f'href="{page}"'
            require(header.count(link) == 1, f"Expected one navigation link for {page}")
            page_header = header.replace(link, f'{link} aria-current="page"')
        (SITE / page).write_text(template.replace(marker, page_header), encoding="utf-8")
    for name in (
        "styles.css", "dashboard.js", "timeline.js", "research.js", "transfer.js", "thesis.js", "swarmbots.svg",
        "compare.css", "compare.js", "comparison-plot.js", "method-links.js", "findings.css",
    ):
        shutil.copyfile(web / name, SITE / name)
    payload = json.dumps(studies, allow_nan=False, separators=(",", ":"))
    events = timeline_events(history, studies)
    catalogue.write(SITE, studies, history)
    timeline = json.dumps(events, allow_nan=False, separators=(",", ":"))
    notes = research_notes(json.loads((DATA / "notes.json").read_text(encoding="utf-8")), {s["key"] for s in studies})
    for note in notes:
        shutil.copyfile(DATA / note["csv"], SITE / note["csv"])
        if "script" in note:
            shutil.copyfile(ROOT / "scripts" / note["script"], SITE / note["script"])
    research = json.dumps(notes, allow_nan=False, separators=(",", ":"))
    (SITE / "studies.js").write_text(
        f"const studies = {payload};\nconst timelineEvents = {timeline};\nconst researchNotes = {research};\n", encoding="utf-8"
    )
    feed = timeline_feed(history["reviewed_on"], events, studies)
    (SITE / "timeline.json").write_text(
        json.dumps(feed, allow_nan=False, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Built {len(studies)} studies and {len(notes)} research note{'s' if len(notes) != 1 else ''} in {SITE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-csv", action="store_true", help="Update tracked training-seed tables")
    build(parser.parse_args().refresh_csv)
