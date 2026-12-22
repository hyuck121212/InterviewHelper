"""배우 단위로 분리해 CNN-LSTM을 학습하고 평가한다.

프로토콜 (`cv`)
  24명을 남녀 2명씩 6개 그룹으로 나눈다. fold k의 시험 배우는 그룹 k, 검증 배우는 그룹 k+1,
  나머지 16명은 학습에 쓴다. epoch 선택은 검증 배우로만 하고, 시험 배우는 마지막에 한 번만 평가한다.

최종 가중치 (`final`)
  CV에서 정해진 epoch 수의 중앙값으로 24명 전체를 학습한다. 이 가중치의 기대 성능은 CV 시험 점수다.

    python ml/train.py cv    --features ml/runs/features.pt
    python ml/train.py final --features ml/runs/features.pt
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import confusion_matrix, f1_score, recall_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from interview_server.emotion.labels import EMOTIONS  # noqa: E402
from interview_server.emotion.model import CNNLSTM  # noqa: E402

N_FOLDS = 6
MAX_FRAMES = 320


def actor_groups() -> list[list[int]]:
    """그룹마다 남자(홀수) 2명, 여자(짝수) 2명."""
    return [[4 * k + 1, 4 * k + 2, 4 * k + 3, 4 * k + 4] for k in range(N_FOLDS)]


def collate(feats: list[torch.Tensor], train: bool) -> tuple[torch.Tensor, torch.Tensor]:
    out, lengths = [], []
    for f in feats:
        f = f.float()
        if f.shape[-1] > MAX_FRAMES:
            s = int(torch.randint(0, f.shape[-1] - MAX_FRAMES + 1, (1,))) if train else (f.shape[-1] - MAX_FRAMES) // 2
            f = f[..., s : s + MAX_FRAMES]
        if train:  # SpecAugment
            f = f.clone()
            for _ in range(1):
                w = int(torch.randint(0, 9, (1,)))
                m = int(torch.randint(0, f.shape[1] - w, (1,)))
                f[:, m : m + w] = 0
                w = int(torch.randint(0, min(20, f.shape[-1] // 5), (1,)))
                t = int(torch.randint(0, f.shape[-1] - w, (1,)))
                f[..., t : t + w] = 0
        out.append(f)
        lengths.append(f.shape[-1])
    n = max(lengths) + -max(lengths) % 8
    return torch.stack([F.pad(f, (0, n - f.shape[-1])) for f in out]), torch.tensor(lengths)


def bucketed_batches(idx: np.ndarray, feats: list, batch: int) -> list[np.ndarray]:
    """길이가 비슷한 표본끼리 묶어 패딩 계산을 줄인다. 묶음 구성과 순서는 매번 무작위다."""
    order = np.random.permutation(idx)[: len(idx) // batch * batch]
    out = []
    for pool in np.array_split(order, max(1, len(order) // (batch * 8))):
        pool = pool[np.argsort([feats[i][0].shape[-1] for i in pool], kind="stable")]
        out += [pool[i : i + batch] for i in range(0, len(pool), batch)]
    out = [b for b in out if len(b) == batch]
    return [out[i] for i in np.random.permutation(len(out))]


@torch.no_grad()
def predict(model: CNNLSTM, data: dict, idx: np.ndarray) -> np.ndarray:
    model.eval()
    probs = []
    for b in range(0, len(idx), 64):
        x, n = collate([data["features"][i][0] for i in idx[b : b + 64]], train=False)
        probs.append(model(x, n)[0].softmax(1))
    return torch.cat(probs).numpy()


def scores(y: np.ndarray, p: np.ndarray) -> dict:
    pred = p.argmax(1)
    return {
        "accuracy": float((pred == y).mean()),
        "uar": float(recall_score(y, pred, average="macro", zero_division=0)),
        "macro_f1": float(f1_score(y, pred, average="macro", zero_division=0)),
    }


def fit(data, train_idx, val_idx, epochs, seed, lr=3e-3, batch=24, log=print):
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = CNNLSTM()
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-2)
    steps = epochs * (len(train_idx) // batch) + 1
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps, pct_start=0.15)
    emo, gen = data["emotion"], data["gender"]
    counts = torch.bincount(emo[train_idx], minlength=len(EMOTIONS)).float()
    weight = (counts.sum() / (len(EMOTIONS) * counts)).sqrt()  # neutral은 표본이 절반이다
    best, best_epoch, best_state, history = -1.0, 0, None, []
    for ep in range(1, epochs + 1):
        model.train()
        t, tot, hit = time.time(), 0.0, 0
        order = bucketed_batches(train_idx, data["features"], batch)
        for ids in order:
            variants = data["features"]
            x, n = collate([variants[i][np.random.randint(len(variants[i]))] for i in ids], train=True)
            e, g = model(x, n)
            loss = F.cross_entropy(e, emo[ids], weight=weight, label_smoothing=0.05) + 0.1 * F.cross_entropy(g, gen[ids])
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
            sched.step()
            tot += loss.item() * len(ids)
            hit += int((e.argmax(1) == emo[ids]).sum())
        row = {"epoch": ep, "loss": tot / (len(order) * batch), "train_acc": hit / (len(order) * batch)}
        if val_idx is not None:
            row["val_uar"] = scores(emo[val_idx].numpy(), predict(model, data, val_idx))["uar"]
            if row["val_uar"] > best:
                best, best_epoch = row["val_uar"], ep
                best_state = {k: v.clone() for k, v in model.state_dict().items()}
        history.append(row)
        if ep % 5 == 0 or ep == 1:
            log(" ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()), f"{time.time() - t:.1f}s")
    if best_state is not None:
        model.load_state_dict(best_state)
    return model, best_epoch or epochs, history


def run_fold(args, data, k):
    groups, actor = actor_groups(), data["actor"].numpy()
    test_a, val_a = groups[k], groups[(k + 1) % N_FOLDS]
    test_idx = np.flatnonzero(np.isin(actor, test_a))
    val_idx = np.flatnonzero(np.isin(actor, val_a))
    train_idx = np.flatnonzero(~np.isin(actor, test_a + val_a))
    assert not set(actor[train_idx]) & set(test_a + val_a)
    tag = f"[fold {k}]"
    model, ep, hist = fit(data, train_idx, val_idx, args.epochs, seed=100 + k, log=lambda *a: print(tag, *a, flush=True))
    y, p = data["emotion"][test_idx].numpy(), predict(model, data, test_idx)
    res = {"fold": k, "test_actors": test_a, "val_actors": val_a, "best_epoch": ep, **scores(y, p)}
    print(tag, "TEST", res, flush=True)
    args.runs.mkdir(parents=True, exist_ok=True)
    torch.save({"result": res, "history": hist, "y": y, "p": p, "idx": test_idx, "state": model.state_dict()}, args.runs / f"fold{k}.pt")


def summarize(args):
    folds = [torch.load(args.runs / f"fold{k}.pt", weights_only=False) for k in range(N_FOLDS)]
    y = np.concatenate([f["y"] for f in folds])
    p = np.concatenate([f["p"] for f in folds])
    acc = [f["result"]["accuracy"] for f in folds]
    report = {
        "protocol": "6-fold, speaker-independent (train 16 / val 4 / test 4 actors), epoch chosen on val actors only",
        "folds": [f["result"] for f in folds],
        "accuracy_mean": float(np.mean(acc)),
        "accuracy_std": float(np.std(acc)),
        "pooled": scores(y, p),
        "labels": EMOTIONS,
        "confusion_matrix": confusion_matrix(y, p.argmax(1), labels=range(len(EMOTIONS))).tolist(),
        "median_best_epoch": int(statistics.median(f["result"]["best_epoch"] for f in folds)),
        "epochs": args.epochs,
    }
    (args.runs / "cv_metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "folds"}, ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["cv", "summary", "final"])
    ap.add_argument("--features", type=Path, default=ROOT / "ml/runs/features.pt")
    ap.add_argument("--runs", type=Path, default=ROOT / "ml/runs/cv")
    ap.add_argument("--epochs", type=int, default=45)
    ap.add_argument("--folds", type=int, nargs="*", default=list(range(N_FOLDS)))
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--out", type=Path, default=ROOT / "server/weights/emotion_cnn_lstm.pt")
    args = ap.parse_args()
    if args.threads:
        torch.set_num_threads(args.threads)
    if args.mode == "summary":
        return summarize(args)
    data = torch.load(args.features, weights_only=False, mmap=True)
    if args.mode == "cv":
        for k in args.folds:
            run_fold(args, data, k)
        if len(args.folds) == N_FOLDS:
            summarize(args)
        return
    cv = json.loads((args.runs / "cv_metrics.json").read_text(encoding="utf-8"))
    # 학습률 일정은 CV와 같게 두기 위해 전체 epoch 수를 CV의 최적 epoch 중앙값으로 맞춘다
    epochs = cv["median_best_epoch"]
    model, _, hist = fit(data, np.arange(len(data["actor"])), None, epochs, seed=7, log=lambda *a: print("[final]", *a, flush=True))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "state_dict": model.state_dict(),
            "config": model.config,
            "labels": EMOTIONS,
            "info": {
                "dataset": "RAVDESS speech (24 actors, 1440 clips), CC BY-NC-SA 4.0",
                "epochs": epochs,
                "cv_accuracy_mean": cv["accuracy_mean"],
                "cv_uar": cv["pooled"]["uar"],
            },
        },
        args.out,
    )
    print(f"저장: {args.out} ({args.out.stat().st_size / 1e6:.2f} MB), 마지막 학습 정확도 {hist[-1]['train_acc']:.3f}")


if __name__ == "__main__":
    main()
