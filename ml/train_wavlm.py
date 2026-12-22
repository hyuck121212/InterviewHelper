"""WavLM 임베딩 위에 작은 분류기를 학습한다. train.py 와 같은 배우 단위 6-fold 를 쓴다.

층 가중합(학습) → 선형 투영 → 감정 분류. 인코더는 고정한다.

    python ml/train_wavlm.py cv
    python ml/train_wavlm.py final
"""

from __future__ import annotations

import argparse
import json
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


# sweep_wavlm.py 의 설정 E. 깨끗한 음성과 증강 음성의 검증 점수 평균이 가장 높았다
BEST = {"lr": 3e-4, "layer_lr": 1e-3, "p_aug": 0.5}


def fit(d, tr, va, epochs, seed, lr=1e-3, wd=1e-2, batch=64, layer_lr=3e-2, hidden=192, dropout=0.5, select=True, variants=None, p_aug=None):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    x = d["x"]
    model = WavLMHead(layers=x.shape[2], dim=x.shape[3], hidden=hidden, dropout=dropout)
    variants = variants or x.shape[1]
    model.set_normalizer(x[tr, 0])
    others = [p for n, p in model.named_parameters() if n != "layer_weights"]
    opt = torch.optim.AdamW(
        [{"params": others, "weight_decay": wd}, {"params": [model.layer_weights], "lr": layer_lr, "weight_decay": 0.0}], lr=lr
    )
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    counts = torch.bincount(d["emotion"][tr], minlength=8).float()
    weight = (counts.sum() / (8 * counts)).sqrt()
    best, best_ep, state = -1.0, epochs, None
    for ep in range(1, epochs + 1):
        model.train()
        order = rng.permutation(tr)
        for b in range(0, len(order), batch):
            ids = order[b : b + batch]
            v = rng.integers(0, variants, len(ids))
            if p_aug is not None:  # 원본 비중을 높여 증강본이 분포를 지배하지 않게 한다
                v = np.where(rng.random(len(ids)) < p_aug, rng.integers(1, x.shape[1], len(ids)), 0)
            e, g = model(x[ids, v])
            loss = F.cross_entropy(e, d["emotion"][ids], weight=weight, label_smoothing=0.1) + 0.1 * F.cross_entropy(g, d["gender"][ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
        if va is not None and select:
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
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--out", type=Path, default=ROOT / "server/weights/emotion_wavlm_head.pt")
    args = ap.parse_args()
    d = load(args.embeddings)
    metrics = args.embeddings / "cv_metrics.json"
    if args.mode == "cv":
        folds, ys, ps, ids = [], [], [], []
        for k in range(N_FOLDS):
            g = actor_groups()
            te = np.flatnonzero(np.isin(d["actor"], g[k]))
            tr = np.flatnonzero(~np.isin(d["actor"], g[k] + g[(k + 1) % N_FOLDS]))
            model, _ = fit(d, tr, None, args.epochs, seed=100 + k, **BEST)
            p, y = probs(model, d["x"][te, 0]), d["emotion"][te].numpy()
            noisy = probs(model, d["x"][te, 1])
            folds.append({"fold": k, "test_actors": g[k], **scores(y, p), "accuracy_augmented": scores(y, noisy)["accuracy"]})
            print(folds[-1], flush=True)
            ys.append(y), ps.append(p), ids.append(te)
        y, p = np.concatenate(ys), np.concatenate(ps)
        acc = [f["accuracy"] for f in folds]
        report = {
            "protocol": "6-fold, speaker-independent (train 16 / val 4 / test 4 actors), settings chosen on val actors only, fixed epochs",
            "folds": folds,
            "accuracy_mean": float(np.mean(acc)),
            "accuracy_std": float(np.std(acc)),
            "pooled": scores(y, p),
            "labels": EMOTIONS,
            "confusion_matrix": confusion_matrix(y, p.argmax(1), labels=range(8)).tolist(),
            "accuracy_augmented_mean": float(np.mean([f["accuracy_augmented"] for f in folds])),
            "settings": BEST,
            "epochs": args.epochs,
        }
        metrics.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        np.savez(args.embeddings / "cv_probs.npz", y=y, p=p, idx=np.concatenate(ids))
        print({k: report[k] for k in ("accuracy_mean", "accuracy_std", "pooled", "accuracy_augmented_mean")})
        return
    cv = json.loads(metrics.read_text(encoding="utf-8"))
    model, _ = fit(d, np.arange(len(d["actor"])), None, cv["epochs"], seed=7, **BEST)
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
