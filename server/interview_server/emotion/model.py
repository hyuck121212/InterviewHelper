"""개선된 CNN-LSTM 감정 인식 모델.

원본 모델은 CNN 출력에서 `mean(-1)`로 **시간 축**을 평균 내고 남은 주파수 축을
LSTM에 넣었다. 따라서 LSTM이 시간 흐름을 전혀 볼 수 없었다. 여기서는 CNN 출력을
(배치, 시간, 채널×주파수)로 바꿔 LSTM이 실제 시간 순서를 학습하게 한다.
"""

from __future__ import annotations

import torch
from torch import nn

from .features import N_MELS
from .labels import EMOTIONS, GENDERS


def _block(c_in: int, c_out: int, dropout: float) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(c_in, c_out, 3, padding=1, bias=False),
        nn.BatchNorm2d(c_out),
        nn.ELU(),
        nn.MaxPool2d(2),
        nn.Dropout2d(dropout),
    )


class CNNLSTM(nn.Module):
    TIME_STRIDE = 8  # MaxPool2d(2) 세 번

    def __init__(self, channels=(16, 48, 96), hidden: int = 96, dropout: float = 0.2, head_dropout: float = 0.4):
        super().__init__()
        c1, c2, c3 = channels
        self.config = dict(channels=list(channels), hidden=hidden, dropout=dropout, head_dropout=head_dropout)
        self.cnn = nn.Sequential(_block(3, c1, dropout), _block(c1, c2, dropout), _block(c2, c3, dropout))
        self.project = nn.Sequential(nn.Linear(c3 * (N_MELS // 8), hidden), nn.LayerNorm(hidden), nn.ELU())
        self.lstm = nn.LSTM(hidden, hidden, batch_first=True, bidirectional=True)
        self.attention = nn.Linear(2 * hidden, 1)
        self.dropout = nn.Dropout(head_dropout)
        self.emotion = nn.Linear(4 * hidden, len(EMOTIONS))
        self.gender = nn.Linear(4 * hidden, len(GENDERS))  # 학습 보조 과제
        self.cnn.to(memory_format=torch.channels_last)  # CPU 합성곱 속도 향상

    def forward(self, x: torch.Tensor, lengths: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: (B, 3, mel, T), lengths: 패딩 전 프레임 수 (B,)."""
        h = self.cnn(x.contiguous(memory_format=torch.channels_last))  # (B, C, F, T')
        h = h.permute(0, 3, 1, 2).flatten(2)  # (B, T', C*F) — 시간 축 보존
        h = self.project(h)
        steps = torch.clamp(lengths // self.TIME_STRIDE, min=1, max=h.size(1))
        packed = nn.utils.rnn.pack_padded_sequence(h, steps.cpu(), batch_first=True, enforce_sorted=False)
        h, _ = nn.utils.rnn.pad_packed_sequence(self.lstm(packed)[0], batch_first=True, total_length=h.size(1))
        mask = torch.arange(h.size(1), device=h.device)[None, :] < steps.to(h.device)[:, None]
        w = self.attention(h).squeeze(-1).masked_fill(~mask, -1e4).softmax(1).unsqueeze(-1)
        mean = (h * w).sum(1)
        std = torch.sqrt(torch.clamp((w * (h - mean.unsqueeze(1)) ** 2).sum(1), min=1e-6))
        z = self.dropout(torch.cat([mean, std], 1))
        return self.emotion(z), self.gender(z)


class WavLMHead(nn.Module):
    """고정된 WavLM 의 층별 [평균, 표준편차] 임베딩 위에 학습하는 분류기."""

    def __init__(self, layers: int = 13, dim: int = 1536, hidden: int = 192, dropout: float = 0.5):
        super().__init__()
        self.config = dict(layers=layers, dim=dim, hidden=hidden, dropout=dropout)
        self.register_buffer("mean", torch.zeros(layers, dim))
        self.register_buffer("scale", torch.ones(layers, dim))
        self.layer_weights = nn.Parameter(torch.zeros(layers))
        self.body = nn.Sequential(nn.Dropout(0.2), nn.Linear(dim, hidden), nn.LayerNorm(hidden), nn.ELU(), nn.Dropout(dropout))
        self.emotion = nn.Linear(hidden, len(EMOTIONS))
        self.gender = nn.Linear(hidden, len(GENDERS))

    def set_normalizer(self, x: torch.Tensor) -> None:
        self.mean.copy_(x.mean(0))
        self.scale.copy_(x.std(0) + 1e-4)

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: (B, layers, dim)."""
        x = (x - self.mean) / self.scale
        z = self.body((x * self.layer_weights.softmax(0)[None, :, None]).sum(1))
        return self.emotion(z), self.gender(z)
