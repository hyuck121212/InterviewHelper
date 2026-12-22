"""원본 Colab 모델을 그대로 두고 배우 단위로 다시 평가한다 (비교 기준).

구조, 특징, 잡음 증강 2배, Adam(lr=0.003), batch 64는 원본과 같다. 바꾼 것은 분할 방식뿐이며,
`--split random`은 원본처럼 증강본까지 섞어 무작위로 나눈다.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import librosa
import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "ml"))
from interview_server.emotion.labels import parse_ravdess_name  # noqa: E402
from train import N_FOLDS, actor_groups, scores  # noqa: E402


def compute_mel(y, sr=16000):
    mel = librosa.feature.melspectrogram(y=y, sr=sr, n_fft=512, win_length=256, hop_length=128, n_mels=128, fmax=4000)
    return librosa.power_to_db(mel, ref=np.max)


def process(path: str) -> np.ndarray:
    rng = np.random.default_rng(int(Path(path).stem.replace("-", "")) % 2**32)
    y, _ = librosa.load(path, sr=16000, offset=0.5)
    y = librosa.util.fix_length((y - np.mean(y)) / np.std(y), size=49100)
    return np.stack([compute_mel(v) for v in [y, *(y + 0.005 * rng.normal(0, 1, (2, len(y))))]]).astype(np.float32)


class OriginalCNNLSTM(nn.Module):
    """ml/original/audio_emotion_colab_complete.py 의 CNNLSTM 과 같다."""

    def __init__(self, c):
        super().__init__()
        self.cnn = nn.Sequential(
            nn.Conv2d(1, 32, 3, 1, 1), nn.BatchNorm2d(32), nn.ELU(), nn.MaxPool2d(2), nn.Dropout(0.2),
            nn.Conv2d(32, 64, 3, 1, 1), nn.BatchNorm2d(64), nn.ELU(), nn.MaxPool2d(4), nn.Dropout(0.2),
        )
        self.lstm = nn.LSTM(64, 64, batch_first=True)
        self.fc = nn.Linear(64, c)

    def forward(self, x):
        x = self.cnn(x.contiguous(memory_format=torch.channels_last)).mean(-1).permute(0, 2, 1)
        _, (h, _) = self.lstm(x)
        return self.fc(h[-1])


@torch.no_grad()
def predict(model, X):
    model.eval()
    return torch.cat([model(X[i : i + 64]).softmax(1) for i in range(0, len(X), 64)]).numpy()


def summarize(args) -> None:
    """지금까지 끝난 fold를 모아 ml/results 에 기록한다."""
    runs = [json.loads(p.read_text()) for p in sorted(args.out.glob(f"{args.split}[0-9].json"))]
    folds = [{"fold": r["fold"], "accuracy16": r["accuracy16"], **r["emotion8"]} for r in runs]
    summary = {"model": "original CNN-LSTM", "split": args.split, "epochs": args.epochs, "folds_run": [f["fold"] for f in folds]}
    for key in ("accuracy", "uar", "macro_f1"):
        summary[f"{key}_mean"] = float(np.mean([f[key] for f in folds]))
    out = ROOT / f"ml/results/original_{args.split}_split.json"
    out.write_text(json.dumps({**summary, "folds": folds}, indent=2))
    print("저장", out, summary, flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--split", choices=["actor", "random"], default="actor")
    ap.add_argument("--folds", type=int, nargs="*", default=list(range(N_FOLDS)))
    ap.add_argument("--epochs", type=int, default=31)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--out", type=Path, default=ROOT / "ml/runs/baseline")
    args = ap.parse_args()
    if not args.folds:  # `--folds` 만 쓰면 학습 없이 저장된 결과만 모은다
        return summarize(args)
    if args.threads:
        torch.set_num_threads(args.threads)
    files = sorted({p.name: p for p in args.data.rglob("03-01-*.wav")}.values(), key=lambda p: p.name)
    with ProcessPoolExecutor(4) as ex:
        X = torch.from_numpy(np.stack(list(ex.map(process, map(str, files), chunksize=8))))  # (N, 3, 128, T)
    emo, gen, actor = (np.array(v) for v in zip(*(parse_ravdess_name(p.name) for p in files)))
    y16 = gen * 8 + emo
    args.out.mkdir(parents=True, exist_ok=True)

    for k in args.folds:
        torch.manual_seed(100 + k)
        np.random.seed(100 + k)
        flat, var = np.divmod(np.arange(len(files) * 3), 3)
        if args.split == "actor":
            g = actor_groups()
            tr = ~np.isin(actor[flat], g[k] + g[(k + 1) % N_FOLDS])
            va = np.isin(actor[flat], g[(k + 1) % N_FOLDS]) & (var == 0)
            te = np.isin(actor[flat], g[k]) & (var == 0)
        else:  # 원본: 증강본을 포함해 무작위 80/20, 검증 점수를 그대로 보고
            tr = np.zeros(len(flat), bool)
            tr[np.random.permutation(len(flat))[: int(0.8 * len(flat))]] = True
            va = te = ~tr
        get = lambda m: X[flat[m], var[m]].unsqueeze(1)  # noqa: E731
        Xva, Xte, tr_ids = get(va), get(te), np.flatnonzero(tr)
        yva, yte = y16[flat[va]], y16[flat[te]]
        model = OriginalCNNLSTM(16).to(memory_format=torch.channels_last)  # 계산은 같고 CPU에서 빠르다
        opt = torch.optim.Adam(model.parameters(), lr=0.003)
        best, state = -1.0, None
        for ep in range(1, args.epochs + 1):
            t = time.time()
            model.train()
            order = np.random.permutation(tr_ids)
            for b in range(0, len(order), 64):
                ids = order[b : b + 64]
                loss = nn.functional.cross_entropy(model(X[flat[ids], var[ids]].unsqueeze(1)), torch.from_numpy(y16[flat[ids]]).long())
                opt.zero_grad()
                loss.backward()
                opt.step()
            acc = float((predict(model, Xva).argmax(1) == yva).mean())
            if acc > best:
                best, state = acc, {n: v.clone() for n, v in model.state_dict().items()}
            print(f"[{args.split} {k}] epoch {ep} val16={acc:.3f} best={best:.3f} {time.time() - t:.0f}s", flush=True)
        model.load_state_dict(state)
        p = predict(model, Xte)
        p8 = p[:, :8] + p[:, 8:]  # 성별을 합쳐 8감정으로 비교
        res = {"split": args.split, "fold": k, "accuracy16": float((p.argmax(1) == yte).mean()), "emotion8": scores(yte % 8, p8)}
        (args.out / f"{args.split}{k}.json").write_text(json.dumps(res, indent=2))
        print("RESULT", res, flush=True)

    summarize(args)


if __name__ == "__main__":
    main()
