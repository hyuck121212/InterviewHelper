"""사전학습 음성 인코더(WavLM Base+)의 표현을 계산해 캐시한다.

인코더는 고정하고 RAVDESS로는 작은 분류기만 학습한다. 클립마다 층별 평균/표준편차를 저장한다.
변형 0은 원본, 나머지는 prepare_data.py 와 같은 증강이며 학습 배우에게만 쓴다.
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import librosa
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "ml"))
from interview_server.emotion.features import SAMPLE_RATE, trim_silence  # noqa: E402
from interview_server.emotion.labels import parse_ravdess_name  # noqa: E402
from interview_server.emotion.wavlm import WavLMEncoder  # noqa: E402
from prepare_data import augment  # noqa: E402


def load(path: Path, variant: int) -> np.ndarray:
    y = trim_silence(librosa.load(path, sr=SAMPLE_RATE, mono=True)[0])
    if variant:
        seed = int(path.stem.replace("-", "")) * 10 + variant
        y = augment(y, np.random.default_rng(seed % 2**32))
    return y[: 4 * SAMPLE_RATE]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, type=Path)
    ap.add_argument("--encoder", default="microsoft/wavlm-base-plus")
    ap.add_argument("--variant", type=int, default=0)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--out", type=Path, default=ROOT / "ml/runs/wavlm")
    args = ap.parse_args()
    if args.threads:
        torch.set_num_threads(args.threads)

    files = sorted({p.name: p for p in args.data.rglob("03-01-*.wav")}.values(), key=lambda p: p.name)
    encoder = WavLMEncoder(args.encoder)
    t = time.time()
    with ThreadPoolExecutor(2) as ex:
        waves = list(ex.map(lambda p: load(p, args.variant), files))
    print(f"load {time.time() - t:.0f}s", flush=True)
    out = []
    for i, w in enumerate(waves):
        out.append(encoder.embed(w))
        if i % 200 == 0:
            print(f"{i}/{len(waves)} {time.time() - t:.0f}s", flush=True)
    meta = np.array([parse_ravdess_name(p.name) for p in files])
    args.out.mkdir(parents=True, exist_ok=True)
    np.savez(args.out / f"v{args.variant}.npz", x=np.stack(out).astype(np.float16), emotion=meta[:, 0], gender=meta[:, 1], actor=meta[:, 2])
    print(f"variant {args.variant}: {len(files)}개, {time.time() - t:.0f}초", flush=True)


if __name__ == "__main__":
    main()
