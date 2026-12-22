"""감정 추론기.

- WavLMPredictor: 사전학습 WavLM + RAVDESS로 학습한 분류기 (기본값)
- CnnLstmPredictor: RAVDESS만으로 학습한 개선 CNN-LSTM (가볍고 추가 다운로드가 없는 대안)
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import torch

from .features import SAMPLE_RATE, log_mel, trim_silence
from .labels import EMOTIONS, EMOTIONS_KO
from .model import CNNLSTM, WavLMHead

log = logging.getLogger("uvicorn.error")


def _load(path: Path) -> dict:
    if not Path(path).exists():
        raise FileNotFoundError(f"감정 모델 가중치가 없습니다: {path} (ml/ 의 학습 스크립트로 생성)")
    ckpt = torch.load(path, map_location="cpu", weights_only=True)
    if ckpt["labels"] != EMOTIONS:
        raise ValueError("가중치의 라벨 순서가 코드와 다릅니다.")
    return ckpt


class EmotionPredictor:
    """긴 문장은 창으로 나눠 확률을 평균 낸다. 창 길이는 학습 때의 최대 길이에 맞춘다."""

    name = ""
    window_seconds = 3.2
    info: dict = {}

    def _window_proba(self, y: np.ndarray) -> torch.Tensor:
        raise NotImplementedError

    @torch.inference_mode()
    def predict_proba(self, y: np.ndarray) -> np.ndarray:
        y = trim_silence(np.asarray(y, dtype=np.float32))
        size = int(self.window_seconds * SAMPLE_RATE)
        if y.size <= size:
            parts = [y]
        else:  # 창 개수를 올림해 균등하게 겹치도록 놓는다
            n = int(np.ceil(y.size / size))
            starts = np.linspace(0, y.size - size, n).astype(int)
            parts = [y[s : s + size] for s in starts]
        return torch.stack([self._window_proba(p) for p in parts]).mean(0).numpy()

    def predict(self, y: np.ndarray) -> list[tuple[str, float]]:
        """(한국어 라벨, 확률)을 확률이 높은 순서로 돌려준다."""
        p = self.predict_proba(y)
        return [(EMOTIONS_KO[EMOTIONS[i]], round(float(p[i]), 4)) for i in np.argsort(-p)]


class CnnLstmPredictor(EmotionPredictor):
    name = "cnn_lstm"
    window_seconds = 3.2

    def __init__(self, weights: Path):
        ckpt = _load(weights)
        self.info = ckpt.get("info", {})
        self._model = CNNLSTM(**ckpt["config"]).eval()
        self._model.load_state_dict(ckpt["state_dict"])

    def _window_proba(self, y: np.ndarray) -> torch.Tensor:
        x = torch.from_numpy(log_mel(y)).unsqueeze(0)
        return self._model(x, torch.tensor([x.shape[-1]]))[0].softmax(1)[0]


class WavLMPredictor(EmotionPredictor):
    name = "wavlm"
    window_seconds = 4.0

    def __init__(self, weights: Path, encoder: str | None = None):
        from .wavlm import WavLMEncoder

        ckpt = _load(weights)
        self.info = ckpt.get("info", {})
        self._head = WavLMHead(**ckpt["config"]).eval()
        self._head.load_state_dict(ckpt["state_dict"])
        self._encoder = WavLMEncoder(encoder or self.info["encoder"])

    def _window_proba(self, y: np.ndarray) -> torch.Tensor:
        return self._head(torch.from_numpy(self._encoder.embed(y)).unsqueeze(0))[0].softmax(1)[0]


def create_predictor(backend: str, wavlm_weights: Path, cnn_weights: Path, encoder: str | None = None) -> EmotionPredictor:
    """backend: 'wavlm' | 'cnn_lstm' | 'auto'(WavLM을 쓸 수 없으면 CNN-LSTM)."""
    if backend == "cnn_lstm":
        return CnnLstmPredictor(cnn_weights)
    if backend not in ("wavlm", "auto"):
        raise ValueError(f"알 수 없는 감정 모델: {backend}")
    try:
        return WavLMPredictor(wavlm_weights, encoder)
    except Exception as e:
        if backend == "wavlm":
            raise
        log.warning("WavLM을 불러오지 못해 CNN-LSTM을 사용합니다: %s", e)
        return CnnLstmPredictor(cnn_weights)
