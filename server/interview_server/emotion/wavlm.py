"""고정된 WavLM 인코더로 발화 임베딩을 만든다."""

from __future__ import annotations

import numpy as np
import torch

from .features import MIN_SAMPLES


class WavLMEncoder:
    """발화 하나를 (층, 2*차원) = 층별 [평균, 표준편차] 로 요약한다."""

    def __init__(self, name_or_path: str = "microsoft/wavlm-base-plus"):
        from transformers import WavLMModel

        self._model = WavLMModel.from_pretrained(name_or_path).eval()

    @torch.inference_mode()
    def embed(self, wave: np.ndarray) -> np.ndarray:
        """한 번에 한 클립만 처리한다.

        이 모델의 특징 추출기는 시간 축 전체로 정규화(GroupNorm)하므로 배치 패딩이 값을 바꾼다.
        학습과 서버에서 같은 값을 얻기 위해 패딩을 쓰지 않는다.
        """
        w = np.asarray(wave, dtype=np.float32)
        if w.size < MIN_SAMPLES:
            w = np.pad(w, (0, MIN_SAMPLES - w.size))
        x = torch.from_numpy((w - w.mean()) / (w.std() + 1e-7)).unsqueeze(0)
        hidden = self._model(x, output_hidden_states=True).hidden_states
        return torch.stack([torch.cat([h[0].mean(0), h[0].std(0)]) for h in hidden]).numpy()
