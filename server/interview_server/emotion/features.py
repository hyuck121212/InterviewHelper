"""Log-Mel 특징 추출. 학습과 추론이 반드시 같은 함수를 사용한다."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import torch
from scipy.signal import savgol_filter

SAMPLE_RATE = 16_000
N_FFT = 512
WIN_LENGTH = 400  # 25 ms
HOP_LENGTH = 160  # 10 ms
N_MELS = 64
FMIN = 50
FMAX = 8_000
MIN_SAMPLES = SAMPLE_RATE // 2  # 0.5초보다 짧은 구간은 0으로 채운다


@lru_cache(maxsize=1)
def _mel_basis() -> torch.Tensor:
    import librosa

    basis = librosa.filters.mel(sr=SAMPLE_RATE, n_fft=N_FFT, n_mels=N_MELS, fmin=FMIN, fmax=FMAX)
    return torch.from_numpy(basis).float()


@lru_cache(maxsize=1)
def _window() -> torch.Tensor:
    return torch.hann_window(WIN_LENGTH)


def trim_silence(y: np.ndarray, top_db: float = 35.0) -> np.ndarray:
    """앞뒤 무음을 에너지 기준으로 제거한다.

    원본 코드는 앞 0.5초를 무조건 버렸다. RAVDESS에서는 무음이지만 실제 녹음이나
    문장 단위 구간에서는 말의 첫머리가 잘리므로 에너지 기준으로 바꿨다.
    """
    if y.size == 0 or float(np.abs(y).max()) < 1e-4:
        return y
    # librosa.effects.trim 과 같은 계산. 첫 요청에서 numba 컴파일로 수십 초 멈추지 않도록 직접 구현했다
    frame, hop = 512, 128
    power = np.concatenate([[0.0], np.cumsum(np.pad(y.astype(np.float64), frame // 2) ** 2)])
    starts = np.arange(0, power.size - frame, hop)
    rms2 = np.maximum(power[starts + frame] - power[starts], 0) / frame
    voiced = np.flatnonzero(10 * np.log10(np.maximum(rms2, 1e-10) / max(rms2.max(), 1e-10)) > -top_db)
    return y[voiced[0] * hop : min(y.size, (voiced[-1] + 1) * hop)]


def log_mel(y: np.ndarray) -> np.ndarray:
    """파형 -> (3, N_MELS, T) = [정규화 log-mel, delta, delta-delta]."""
    y = np.asarray(y, dtype=np.float32)
    if y.size < MIN_SAMPLES:
        y = np.pad(y, (0, MIN_SAMPLES - y.size))
    x = torch.from_numpy(y - y.mean())
    x = x / (x.std() + 1e-6)  # 마이크 음량 차이 제거
    spec = torch.stft(x, N_FFT, HOP_LENGTH, WIN_LENGTH, _window(), return_complex=True).abs().pow(2)
    mel = torch.log10(torch.clamp(_mel_basis() @ spec, min=1e-6)).numpy()
    # 대역별 평균만 제거하고 전체 표준편차로 나눈다: 마이크 음색 차이는 줄이고 억양은 남긴다
    mel = (mel - mel.mean(axis=1, keepdims=True)) / (mel.std() + 1e-6)
    d1 = savgol_filter(mel, 9, polyorder=1, deriv=1, axis=-1, mode="nearest")
    d2 = savgol_filter(mel, 9, polyorder=2, deriv=2, axis=-1, mode="nearest")
    return np.stack([mel, d1, d2]).astype(np.float32)
