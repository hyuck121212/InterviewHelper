"""RAVDESS 음성을 읽어 학습용 특징을 미리 계산한다.

원본 + 증강본(피치, 속도, 잡음, 음색) 특징을 캐시한다. 증강본은 학습 배우에게만 쓰고
검증/시험에는 항상 원본(변형 0)만 사용한다.

    python ml/prepare_data.py --data <Actor_01 ... Actor_24 가 있는 폴더> --out ml/runs/features.pt
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import librosa
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from interview_server.emotion.features import SAMPLE_RATE, log_mel, trim_silence  # noqa: E402
from interview_server.emotion.labels import parse_ravdess_name  # noqa: E402

N_VARIANTS = 6  # 0 = 원본, 1~5 = 증강


def augment(y: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    if rng.random() < 0.7:
        y = librosa.effects.pitch_shift(y, sr=SAMPLE_RATE, n_steps=rng.uniform(-2.5, 2.5))
    if rng.random() < 0.7:
        y = librosa.effects.time_stretch(y, rate=rng.uniform(0.85, 1.2))
    if rng.random() < 0.5:  # 마이크/공간 음색 차이를 흉내 낸 1차 필터
        a = rng.uniform(-0.4, 0.4)
        y = np.convolve(y, [1.0, a], mode="same").astype(np.float32)
    snr_db = rng.uniform(12, 40)
    noise = rng.normal(0, 1, y.size).astype(np.float32)
    y = y + noise * (np.sqrt(np.mean(y**2)) + 1e-8) * 10 ** (-snr_db / 20)
    return y.astype(np.float32)


def process(path: str) -> list[np.ndarray]:
    torch.set_num_threads(1)
    y, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True)
    y = trim_silence(y)
    rng = np.random.default_rng(abs(int(Path(path).stem.replace("-", ""))) % 2**32)
    waves = [y] + [augment(y, rng) for _ in range(N_VARIANTS - 1)]
    return [log_mel(w).astype(np.float16) for w in waves]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=Path("ml/runs/features.pt"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    files = sorted({p.name: p for p in args.data.rglob("03-01-*.wav")}.values(), key=lambda p: p.name)
    if len(files) != 1440:
        print(f"경고: 1440개가 아닌 {len(files)}개 파일을 찾았습니다.")
    t = time.time()
    with ProcessPoolExecutor(args.workers) as ex:
        feats = list(ex.map(process, map(str, files), chunksize=8))
    meta = [parse_ravdess_name(p.name) for p in files]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "features": [[torch.from_numpy(v) for v in f] for f in feats],
            "emotion": torch.tensor([m[0] for m in meta]),
            "gender": torch.tensor([m[1] for m in meta]),
            "actor": torch.tensor([m[2] for m in meta]),
            "files": [p.name for p in files],
        },
        args.out,
    )
    frames = [f[0].shape[-1] for f in feats]
    print(f"{len(files)}개 x {N_VARIANTS}변형, 프레임 {min(frames)}~{max(frames)}, {time.time() - t:.0f}초")


if __name__ == "__main__":
    main()
