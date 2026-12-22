"""WavLM 임베딩 위에 작은 분류기를 학습한다. train.py 와 같은 배우 단위 6-fold 를 쓴다.

층 가중합(학습) → 선형 투영 → 감정 분류. 인코더는 고정한다.

    python ml/train_wavlm.py cv
    python ml/train_wavlm.py final
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import confusion_matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "ml"))
from interview_server.emotion.labels import EMOTIONS  # noqa: E402
from interview_server.emotion.model import WavLMHead  # noqa: E402
from train import N_FOLDS, actor_groups, scores  # noqa: E402


def load(runs: Path) -> dict:
    parts = [np.load(p) for p in sorted(runs.glob("v*.npz"))]
    return {
        "x": torch.from_numpy(np.stack([p["x"] for p in parts], 1).astype(np.float32)),  # (N, 변형, 층, D)
        "emotion": torch.from_numpy(parts[0]["emotion"]).long(),
        "gender": torch.from_numpy(parts[0]["gender"]).long(),
        "actor": parts[0]["actor"],
    }


def probs(model, x) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return model(x)[0].softmax(1).numpy()


def fit(d, tr, va, epochs, seed, lr=1e-3, wd=1e-2, batch=64):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    x = d["x"]
    model = WavLMHead(layers=x.shape[2], dim=x.shape[3])
    model.set_normalizer(x[tr].reshape(-1, *x.shape[2:]))
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    counts = torch.bincount(d["emotion"][tr], minlength=8).float()
    weight = (counts.sum() / (8 * counts)).sqrt()
    best, best_ep, state = -1.0, epochs, None
    for ep in range(1, epochs + 1):
        model.train()
        order = rng.permutation(tr)
        for b in range(0, len(order), batch):
            ids = order[b : b + batch]
            v = rng.integers(0, x.shape[1], len(ids))
            e, g = model(x[ids, v])
            loss = F.cross_entropy(e, d["emotion"][ids], weight=weight, label_smoothing=0.1) + 0.1 * F.cross_entropy(g, d["gender"][ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
        if va is not None:
            s = scores(d["emotion"][va].numpy(), probs(model, x[va, 0]))["uar"]
            if s > best:
                best, best_ep, state = s, ep, {k: t.clone() for k, t in model.state_dict().items()}
    if state:
        model.load_state_dict(state)
    return model, best_ep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["cv", "final"])
    ap.add_argument("--embeddings", type=Path, default=ROOT / "ml/runs/wavlm")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--out", type=Path, default=ROOT / "server/weights/emotion_wavlm_head.pt")
    args = ap.parse_args()
    d = load(args.embeddings)
    metrics = args.embeddings / "cv_metrics.json"
    if args.mode == "cv":
        folds, ys, ps, ids = [], [], [], []
        for k in range(N_FOLDS):
            g = actor_groups()
            te, va = (np.flatnonzero(np.isin(d["actor"], g[j % N_FOLDS])) for j in (k, k + 1))
            tr = np.flatnonzero(~np.isin(d["actor"], g[k] + g[(k + 1) % N_FOLDS]))
            model, ep = fit(d, tr, va, args.epochs, seed=100 + k)
            p, y = probs(model, d["x"][te, 0]), d["emotion"][te].numpy()
            folds.append({"fold": k, "test_actors": g[k], "best_epoch": ep, **scores(y, p)})
            print(folds[-1], flush=True)
            ys.append(y), ps.append(p), ids.append(te)
        y, p = np.concatenate(ys), np.concatenate(ps)
        acc = [f["accuracy"] for f in folds]
        report = {
            "folds": folds,
            "accuracy_mean": float(np.mean(acc)),
            "accuracy_std": float(np.std(acc)),
            "pooled": scores(y, p),
            "labels": EMOTIONS,
            "confusion_matrix": confusion_matrix(y, p.argmax(1), labels=range(8)).tolist(),
            "median_best_epoch": int(statistics.median(f["best_epoch"] for f in folds)),
            "epochs": args.epochs,
        }
        metrics.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        np.savez(args.embeddings / "cv_probs.npz", y=y, p=p, idx=np.concatenate(ids))
        print({k: report[k] for k in ("accuracy_mean", "accuracy_std", "pooled", "median_best_epoch")})
        return
    cv = json.loads(metrics.read_text(encoding="utf-8"))
    model, _ = fit(d, np.arange(len(d["actor"])), None, cv["median_best_epoch"], seed=7)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "kind": "wavlm",
            "state_dict": model.state_dict(),
            "config": model.config,
            "labels": EMOTIONS,
            "info": {
                "encoder": "microsoft/wavlm-base-plus",
                "dataset": "RAVDESS speech (24 actors, 1440 clips), CC BY-NC-SA 4.0",
                "cv_accuracy_mean": cv["accuracy_mean"],
                "cv_uar": cv["pooled"]["uar"],
            },
        },
        args.out,
    )
    print(f"저장: {args.out} ({args.out.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
