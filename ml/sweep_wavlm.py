"""WavLM 분류기 설정을 비교한다. 설정은 검증 배우 점수(val)로만 고르고 시험 점수는 참고로 출력하지 않는다."""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train import N_FOLDS, actor_groups, scores  # noqa: E402
from train_wavlm import ROOT, fit, load, probs  # noqa: E402

CONFIGS = {
    # 1차: 하나씩 바꿔 본다
    "base": {},
    "no-augment": {"variants": 1},
    "slow-layer": {"layer_lr": 1e-3},
    "wd0.1": {"wd": 0.1},
    "hidden64": {"hidden": 64},
    "hidden384": {"hidden": 384},
    "drop0.3": {"dropout": 0.3},
    "lr3e-4": {"lr": 3e-4},
    "lr3e-3": {"lr": 3e-3},
    # 2차: 좋았던 설정의 조합
    "A": {"variants": 1, "layer_lr": 1e-3},
    "B": {"variants": 1, "layer_lr": 1e-3, "lr": 3e-4},
    "C": {"variants": 1, "layer_lr": 1e-3, "lr": 3e-4, "hidden": 64},
    "D": {"p_aug": 0.25, "layer_lr": 1e-3, "lr": 3e-4},
    "E": {"p_aug": 0.5, "layer_lr": 1e-3, "lr": 3e-4},
    "F": {"variants": 1, "lr": 3e-4},
    # 3차: 증강 없이는 잡음에 무너지므로(약 0.30) 증강을 유지하면서 작은 분류기를 쓴다
    "G": {"p_aug": 0.5, "layer_lr": 1e-3, "lr": 3e-4, "hidden": 64},
    "H": {"p_aug": 0.35, "layer_lr": 1e-3, "lr": 3e-4, "hidden": 64},
    "I": {"p_aug": 0.5, "lr": 3e-4, "hidden": 64},
}


def run(name: str) -> str:
    torch.set_num_threads(2)
    d = load(ROOT / "ml/runs/wavlm")
    out = []
    for k in range(N_FOLDS):
        g = actor_groups()
        va = np.flatnonzero(np.isin(d["actor"], g[(k + 1) % N_FOLDS]))
        tr = np.flatnonzero(~np.isin(d["actor"], g[k] + g[(k + 1) % N_FOLDS]))
        model, _ = fit(d, tr, va, 40, seed=100 + k, **{"select": False, **CONFIGS[name]})
        y = d["emotion"][va].numpy()
        out.append([scores(y, probs(model, d["x"][va, v]))["uar"] for v in (0, 1)])
    clean, noisy = np.mean(out, 0)
    return f"{name:12s} val_uar={clean:.4f}  augmented_val_uar={noisy:.4f}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("names", nargs="*", default=list(CONFIGS))
    args = ap.parse_args()
    with ProcessPoolExecutor(args.workers) as ex:
        for line in ex.map(run, args.names):
            print(line, flush=True)
