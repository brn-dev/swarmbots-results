"""Aggregate the original experiment directories into anonymous group curves.

Run from the historical runs directory with Python 3.11+. Only group means and
population standard deviations leave the machine. No checkpoint is loaded.
"""
import json
import math
import statistics
from collections import deque
from pathlib import Path

GROUPS = {
    "MAPPO": "mappo",
    "MAT-IND": "mat_ind",
    "MAT-QCX": "mat_qcx",
    "MAT original decoder": "mat_orig",
    "TMASAC": "tmasac_baseline",
    "TMASAC+sLSTM": "slstm_two_small_actor_state_critic",
}
TASKS = {"PO-wall": "thesis_mjw_po_wall_medium", "Find-opening": "thesis_mjw_find_opening"}
EXTRA = {
    ("PO-wall", "MAT-IND"): "mjw_po_wall_medium_1024x4_250M_cont_conn_act/mat_ind",
    ("PO-wall", "MAT-QCX"): "mjw_po_wall_medium_1024x4_250M_cont_conn_act/mat_qcx",
    ("PO-wall", "TMASAC"): "mjw_po_wall_medium_1024x1_tmasac/tmasac_lr=5e-5_bigger_mlps",
    ("Find-opening", "TMASAC"): "mjw_find_opening_tmasac/tmasac_baseline",
    ("Find-opening", "TMASAC+sLSTM"): "mjw_find_opening_tmasac/slstm_two_small_actor_state_critic",
}


def summarize(path):
    tails = [deque(maxlen=10), deque(maxlen=10)]
    points = []
    step = 0
    with path.open("rb") as f:
        names = f.readline().strip().split(b";")
        x, r, s = [names.index(k) for k in (b"timesteps", b"ep_rew_ema", b"ep_success_rate_ema")]
        for line in f:
            parts = line.split(b";", max(x, r, s) + 1)
            current = int(float(parts[x]))
            if current > 100_000_000:
                break
            if current < step:
                raise ValueError("Non-monotone training log")
            step = current
            while step > (len(points) + 1) * 1_000_000:
                points.append([statistics.fmean(a) for a in tails])
            for tail, index in zip(tails, (r, s)):
                value = float(parts[index].strip() or b"nan")
                if math.isfinite(value):
                    tail.append(value)
    if step < 99_000_000:
        raise ValueError("Incomplete run")
    points.append([statistics.fmean(a) for a in tails])
    return points


def aggregate():
    results = []
    for method, directory in GROUPS.items():
        for task, root in TASKS.items():
            folders = [Path(root) / directory]
            if (task, method) in EXTRA:
                folders.append(Path(EXTRA[task, method]))
            runs = [summarize(path) for folder in folders for path in sorted(folder.glob("*/log.csv"))]
            if len(runs) != (10 if (task, method) == ("Find-opening", "TMASAC+sLSTM") else 5):
                raise ValueError(f"Unexpected run count for {task} {method}: {len(runs)}")
            points = []
            for group in zip(*runs, strict=True):
                points.append([round(fn(metric), 5) for metric in zip(*group)
                               for fn in (statistics.fmean, statistics.pstdev)])
            results.append({"task": task, "method": method, "n": len(runs), "points": points})
    return results


if __name__ == "__main__":
    print(json.dumps(aggregate(), allow_nan=False, separators=(",", ":")))
