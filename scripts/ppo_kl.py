"""First-step PPO divergence in the fixed learning rate experiment."""

import csv
import math
import statistics
from itertools import product
from pathlib import Path

from export import Record, check_fields, require

METHODS = {"mappo__shared": "MAPPO", "mat_ind__shared": "MAT-IND", "mat_qcx__shared": "MAT-QCX"}
SCALES = {"small": "2.5M NOP0.75M", "large": "5M-2L NOP1M"}
TRAINING_SEEDS = (42, 43, 44)
ROLLOUTS = range(1, 9)


def read_ppo_kl(path: Path) -> list[Record]:
    """Return each seed's mean KL after the first optimizer step of each rollout."""
    first_steps = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            rollout = int(row["rollout"])
            key = row["variant"], row["model_scale"], int(row["training_seed"]), rollout
            require(key not in first_steps, f"Duplicate PPO measurement {key}")
            check_fields(
                row,
                task="SwarmBots-POWallMedium-v0",
                release="0.1.0a5",
                device="RTX 5070 Ti",
                compiled="False",
                envs="1024",
                updates="8",
                env_steps=str(4096 * rollout),
            )
            require(
                float(row["gamma"]) == 0.99 and float(row["learning_rate"]) == 5e-5,
                f"Unexpected PPO settings {key}",
            )
            require(0 <= float(row["clip_fraction"]) <= 1, f"Invalid clip fraction {key}")
            kl = [float(row[f"approx_kl_vs_rollout_after_{i}_updates"]) for i in range(8)]
            require(all(math.isfinite(x) and x >= 0 for x in kl), f"Invalid KL {key}")
            require(
                math.isclose(statistics.mean(kl), float(row["mean_approx_kl"]), rel_tol=1e-12),
                f"Incorrect KL mean {key}",
            )
            # Each measurement precedes an update. Index zero compares the rollout policy with itself.
            require(kl[0] < 1e-8, f"Nonzero KL before the first update {key}")
            first_steps[key] = kl[1]

    expected = set(product(METHODS, SCALES.values(), TRAINING_SEEDS, ROLLOUTS))
    require(first_steps.keys() == expected, "Missing or unexpected PPO measurements")
    results = []
    for variant, label in METHODS.items():
        result: Record = {"label": label, "variant": variant}
        for size, scale in SCALES.items():
            result[size] = [
                statistics.mean(first_steps[variant, scale, seed, i] for i in ROLLOUTS)
                for seed in TRAINING_SEEDS
            ]
        results.append(result)
    return results
