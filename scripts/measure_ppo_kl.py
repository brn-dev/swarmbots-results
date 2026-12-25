"""Reproduce the PO Wall Medium diagnostic with SwarmBots 0.1.0a5 and CUDA.

Run python scripts/measure_ppo_kl.py measurements.csv in the installed environment.
Each preset collects its own rollouts. KL is relative to the policy that generated
the current rollout. The second KL estimate follows the first optimizer step.
"""

import argparse
import csv
import gc
import statistics
from pathlib import Path
from typing import Any
from unittest.mock import patch

import torch
from swarmbots import __version__
from swarmbots.learn import make_training
from swarmbots.learn.algos.ppo.ppo import PPO

TASK = "SwarmBots-POWallMedium-v0"
ENVS = 1024
ROLLOUTS = 8
EPOCHS = 8
LR = 5e-5
GAMMA = 0.99
HEADER = [
    "task", "release", "variant", "model_scale", "training_seed", "device", "compiled",
    "gamma", "envs", "learning_rate", "rollout", "env_steps", "updates", "clip_fraction",
    "mean_approx_kl", *(f"approx_kl_vs_rollout_after_{i}_updates" for i in range(EPOCHS)),
]


def measure(variant: str, scale: str, seed: int) -> list[list[object]]:
    device = torch.cuda.get_device_name().removeprefix("NVIDIA GeForce ")
    trainer = make_training(
        TASK, variant, num_envs=ENVS, device="cuda", seed=seed, episode_length=500,
        use_nop=True, model_scale=scale, compile_modules=False,
        algorithm_kwargs={"gamma": GAMMA, "learning_rate": LR},
        scenario_kwargs={"compile_reward_kernel": False},
        env_kwargs={"compile_tensor_operations": False},
    )
    rows: list[list[object]] = []
    estimates: list[torch.Tensor] = []
    compute_loss = trainer.compute_loss

    def capture(*args: Any, **kwargs: Any) -> tuple[torch.Tensor, torch.Tensor, dict[str, Any]]:
        loss, kl, metrics = compute_loss(*args, **kwargs)
        estimates.append(kl.detach())
        return loss, kl, metrics

    def summarize(algo: PPO, metrics: dict[str, Any], rollout_steps: int) -> None:
        # A single full batch per epoch gives one estimate before each optimizer step.
        if len(estimates) != EPOCHS or metrics["updates"] != EPOCHS:
            raise RuntimeError("Expected eight complete PPO epochs without early stopping")
        if rollout_steps != ENVS * 4 or algo.learning_rate != LR:
            raise RuntimeError("Unexpected rollout length or learning rate")
        values = torch.stack(estimates).cpu().tolist()
        rows.append([
            TASK, __version__, variant, scale, seed, device, False, GAMMA, ENVS, LR,
            algo.n_total_iterations, algo.n_total_timesteps, metrics["updates"],
            float(metrics["clip_frac"].mean), statistics.mean(values), *values,
        ])
        estimates.clear()

    try:
        with patch.object(trainer, "compute_loss", capture):
            trainer.learn(
                max_total_timesteps=ROLLOUTS * ENVS * 4, run_dir=None, log_interval=None,
                enable_command_prompt=False, post_iteration_hooks=[summarize],
            )
    finally:
        trainer.env.close()
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New CSV file")
    args = parser.parse_args()
    if __version__ != "0.1.0a5" or not torch.cuda.is_available():
        parser.error("This experiment requires SwarmBots 0.1.0a5 and CUDA")
    torch.set_num_threads(1)
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        for variant in ("mappo__shared", "mat_ind__shared", "mat_qcx__shared"):
            for seed in (42, 43, 44):
                for scale in ("5M-2L NOP1M", "2.5M NOP0.75M"):
                    print(variant, scale, seed, flush=True)
                    writer.writerows(measure(variant, scale, seed))
                    stream.flush()
                    gc.collect()
                    torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
